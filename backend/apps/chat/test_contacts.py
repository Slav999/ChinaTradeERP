import uuid

from rest_framework.test import APITestCase
from users.models import CompanyMembership
from .models import ChatAvailability, Conversation, Message, Participant
from .tests import ChatTests


class ContactSearchTests(APITestCase):
    setUp = ChatTests.setUp
    employee = ChatTests.employee
    url = ChatTests.url
    create_room = ChatTests.create_room
    send = ChatTests.send

    def contact_url(self, user=None):
        return self.url(f'contacts/{(user or self.bob).pk}/')

    def test_opening_a_contact_does_not_create_a_conversation_or_membership(self):
        for _ in range(2):
            response = self.client.get(self.contact_url())
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.data['is_contact'])
            self.assertEqual(response.data['peer_id'], self.bob.pk)
        self.assertFalse(Conversation.objects.exists())
        self.assertFalse(Participant.objects.exists())
        self.assertFalse(Message.objects.exists())
        self.assertEqual(self.client.get(self.url()).data['results'], [])

    def test_existing_history_and_archive_are_resolved_without_creating_a_duplicate(self):
        room_id = self.create_room().data['id']
        message = self.send(room_id).data
        Participant.objects.filter(conversation_id=room_id, user=self.alice).update(is_archived=True)
        response = self.client.get(self.contact_url())
        self.assertEqual(response.data['id'], room_id)
        self.assertEqual(response.data['last_message_id'], message['id'])
        self.assertTrue(response.data['is_archived'])
        self.assertEqual(Conversation.objects.count(), 1)

    def test_first_send_creates_room_and_retries_use_the_same_message(self):
        payload = {'text': 'First message', 'client_id': str(uuid.uuid4())}
        first = self.client.post(self.contact_url(), payload, format='json')
        self.assertEqual(first.status_code, 201)
        room_id = first.data['conversation_id']
        second = self.client.post(self.contact_url(), payload, format='json')
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.data['id'], first.data['id'])
        self.assertEqual(Conversation.objects.count(), 1)
        self.assertEqual(Message.objects.count(), 1)
        self.assertEqual(Participant.objects.count(), 2)
        self.assertEqual(self.client.get(self.contact_url()).data['id'], room_id)
        self.client.force_authenticate(self.bob)
        self.assertEqual(self.client.get(self.url()).data['results'][0]['unread_count'], 1)

    def test_invalid_send_rolls_back_empty_room(self):
        for payload in [{'text': '', 'client_id': str(uuid.uuid4())}, {'text': 'No UUID'},
                        {'text': 'Invalid reference', 'client_id':str(uuid.uuid4()), 'reference_type':'product', 'reference_id':999999}]:
            response = self.client.post(self.contact_url(), payload, format='json')
            self.assertIn(response.status_code, (400, 404))
            self.assertFalse(Conversation.objects.exists())
            self.assertFalse(Participant.objects.exists())

    def test_leave_redirect_is_visible_without_creating_room_and_send_stays_blocked(self):
        ChatAvailability.objects.create(company=self.company, user=self.bob, on_leave=True, substitute=self.carol)
        response = self.client.get(self.contact_url())
        self.assertEqual(response.data['unavailable']['substitute']['id'], self.carol.pk)
        response = self.client.post(self.contact_url(), {'text':'Hello','client_id':str(uuid.uuid4())}, format='json')
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['code'], 'employee_on_leave')
        self.assertFalse(Conversation.objects.exists())

    def test_contact_lookup_and_send_are_scoped_to_active_company_members(self):
        CompanyMembership.objects.filter(user=self.carol).update(status='disabled')
        for user in [self.alice, self.carol, self.outsider]:
            self.assertEqual(self.client.get(self.contact_url(user)).status_code, 404)
            self.assertEqual(self.client.post(self.contact_url(user), {'text':'Hi','client_id':str(uuid.uuid4())}, format='json').status_code, 404)
        self.assertFalse(Conversation.objects.exists())

    def test_full_name_search_finds_people_without_prior_chat(self):
        self.bob.first_name = 'Иван'
        self.bob.last_name = 'Иванов'
        self.bob.save(update_fields=['first_name', 'last_name'])
        response = self.client.get(self.url('employees/') + '&q=Иванов Иван&limit=5')
        self.assertEqual([person['id'] for person in response.data], [self.bob.pk])
        self.assertFalse(Conversation.objects.exists())
