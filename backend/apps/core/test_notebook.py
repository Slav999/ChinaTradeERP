from datetime import timedelta
from unittest.mock import patch

from django.utils import timezone
from rest_framework.test import APITestCase

from users.models import Company, CompanyMembership, CustomUser
from .models import PersonalNote, NoteReminder


class NotebookTests(APITestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Notebook company')
        self.other_company = Company.objects.create(name='Other notebook company')
        self.user = self.employee('notebook-user',self.company)
        self.colleague = self.employee('notebook-admin',self.company, admin=True)
        self.outsider = self.employee('notebook-outsider',self.other_company)
        self.client.force_authenticate(self.user)
        self.now = timezone.now()

    def employee(self, name, company, admin=False):
        user = CustomUser.objects.create_user(username=name,email=f'{name}@example.com',company=company,
            is_email_verified=True,is_company_admin=admin)
        CompanyMembership.objects.get_or_create(user=user,company=company,defaults={'status':'active'})
        return user

    def create(self, **values):
        response = self.client.post('/api/personal-notes/', {'body':'Call the supplier',**values},format='json')
        self.assertEqual(response.status_code,201,response.data)
        return response.data

    def reminder(self, **values):
        return self.create(**{'remind_at':(self.now+timedelta(minutes=1)).isoformat(),**values})

    def feed(self):
        response = self.client.get('/api/notifications/')
        self.assertEqual(response.status_code,200,response.data)
        return [item for item in response.data['results'] if item['kind']=='note_reminder']

    def test_notes_and_snippets_preserve_exact_text_and_persist(self):
        text = '  Bank details\nAccount 123\n'
        first = self.create(body=text,title='Template',kind='snippet',user=self.colleague.pk,company=self.other_company.pk)
        self.create(kind='note')
        note = PersonalNote.objects.get(pk=first['id'])
        self.assertEqual(note.user_id,self.user.pk)
        self.assertEqual(note.company_id,self.company.pk)
        self.assertEqual(note.body,text)
        response = self.client.get('/api/personal-notes/')
        self.assertEqual(len(response.data),2)
        self.assertEqual({item['kind'] for item in response.data},{'note','snippet'})
        self.assertEqual(self.client.patch(f'/api/personal-notes/{note.pk}/',{'title':'Updated'},format='json').status_code,200)
        self.assertEqual(self.client.get(f'/api/personal-notes/{note.pk}/').data['title'],'Updated')

    def test_other_users_even_admins_cannot_read_edit_or_delete_private_notes(self):
        note = self.reminder()
        for user in [self.colleague,self.outsider]:
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get('/api/personal-notes/').data,[])
            url = f'/api/personal-notes/{note["id"]}/'
            self.assertEqual(self.client.get(url).status_code,404)
            self.assertEqual(self.client.patch(url,{'body':'Changed'},format='json').status_code,404)
            self.assertEqual(self.client.delete(url).status_code,404)
            with patch('core.notebook.timezone.now',return_value=self.now+timedelta(minutes=2)):
                self.assertEqual(self.feed(),[])

    def test_reminder_becomes_one_notification_when_due_and_can_be_read(self):
        note = self.reminder(title='Call',body='Call Alice at noon')
        self.assertEqual(self.feed(),[])
        with patch('core.notebook.timezone.now',return_value=self.now+timedelta(minutes=2)):
            first = self.feed()
            self.assertEqual(len(first),1)
            self.assertEqual(first[0]['title'],'Call')
            self.assertEqual(first[0]['message'],'Call Alice at noon')
            self.assertEqual(first[0]['payload'],{'note_id':note['id'],'company_id':self.company.pk})
            self.assertEqual(first[0]['key'],self.feed()[0]['key'])
            self.assertEqual(NoteReminder.objects.count(),1)
            response = self.client.post('/api/notifications/read/',{'kind':'note_reminder','source_id':first[0]['source_id']},format='json')
            self.assertEqual(response.status_code,200)
            self.assertTrue(self.feed()[0]['is_read'])

    def test_rescheduling_cancels_old_notification_and_creates_a_new_key(self):
        note = self.reminder()
        old = NoteReminder.objects.get()
        response = self.client.patch(f'/api/personal-notes/{note["id"]}/',{'remind_at':(self.now+timedelta(hours=1)).isoformat()},format='json')
        self.assertEqual(response.status_code,200,response.data)
        old.refresh_from_db()
        self.assertIsNotNone(old.cancelled_at)
        with patch('core.notebook.timezone.now',return_value=self.now+timedelta(minutes=2)):
            self.assertEqual(self.feed(),[])
        with patch('core.notebook.timezone.now',return_value=self.now+timedelta(hours=2)):
            self.assertEqual(len(self.feed()),1)
            self.assertNotEqual(self.feed()[0]['source_id'],old.pk)

    def test_editing_due_note_text_does_not_duplicate_or_rearm_reminder(self):
        note = self.reminder()
        reminder = NoteReminder.objects.get()
        with patch('core.notebook.timezone.now',return_value=self.now+timedelta(minutes=2)):
            self.client.post('/api/notifications/read/',{'kind':'note_reminder','source_id':reminder.pk},format='json')
            response = self.client.patch(f'/api/personal-notes/{note["id"]}/',{'body':'Updated text','remind_at':note['remind_at']},format='json')
            self.assertEqual(response.status_code,200,response.data)
            self.assertEqual(NoteReminder.objects.count(),1)
            self.assertEqual(self.feed()[0]['message'],'Updated text')
            self.assertTrue(self.feed()[0]['is_read'])

    def test_completing_disabling_and_deleting_notes_cancel_reminders(self):
        notes = [self.reminder() for _ in range(3)]
        self.client.patch(f'/api/personal-notes/{notes[0]["id"]}/',{'is_done':True},format='json')
        self.client.patch(f'/api/personal-notes/{notes[1]["id"]}/',{'remind_at':None},format='json')
        self.assertEqual(self.client.delete(f'/api/personal-notes/{notes[2]["id"]}/').status_code,204)
        with patch('core.notebook.timezone.now',return_value=self.now+timedelta(minutes=2)):
            self.assertEqual(self.feed(),[])
            self.client.patch(f'/api/personal-notes/{notes[0]["id"]}/',{'is_done':False},format='json')
            self.assertEqual(self.feed(),[])

    def test_hide_and_read_all_are_private_and_do_not_read_future_reminders(self):
        self.reminder()
        self.reminder(remind_at=(self.now+timedelta(hours=1)).isoformat())
        with patch('core.notebook.timezone.now',return_value=self.now+timedelta(minutes=2)):
            notice = self.feed()[0]
            self.client.force_authenticate(self.colleague)
            self.assertEqual(self.client.post('/api/notifications/hide/',{'kind':'note_reminder','source_id':notice['source_id']},format='json').status_code,404)
            self.client.force_authenticate(self.user)
            self.assertEqual(self.client.post('/api/notifications/read-all/',{},format='json').status_code,200)
            self.assertTrue(self.feed()[0]['is_read'])
            self.assertEqual(self.client.post('/api/notifications/hide/',{'kind':'note_reminder','source_id':notice['source_id']},format='json').status_code,200)
            self.assertEqual(self.feed(),[])
        with patch('core.notebook.timezone.now',return_value=self.now+timedelta(hours=2)):
            self.assertFalse(self.feed()[0]['is_read'])

    def test_company_switch_does_not_expose_previous_company_notes(self):
        self.reminder()
        CompanyMembership.objects.create(user=self.user,company=self.other_company,status='active')
        self.user.company = self.other_company
        self.user.save(update_fields=['company'])
        self.assertEqual(self.client.get('/api/personal-notes/').data,[])
        with patch('core.notebook.timezone.now',return_value=self.now+timedelta(minutes=2)):
            self.assertEqual(self.feed(),[])

    def test_validation_rejects_empty_text_past_reminders_and_inactive_membership(self):
        self.assertEqual(self.client.post('/api/personal-notes/',{'body':'   '},format='json').status_code,400)
        self.assertEqual(self.client.post('/api/personal-notes/',{'body':'Task','remind_at':(self.now-timedelta(minutes=1)).isoformat()},format='json').status_code,400)
        CompanyMembership.objects.filter(user=self.user,company=self.company).update(status='disabled')
        self.assertEqual(self.client.get('/api/personal-notes/').status_code,403)
