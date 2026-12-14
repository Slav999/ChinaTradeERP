import uuid
from datetime import timedelta
from unittest.mock import patch

from django.contrib.admin.sites import AdminSite
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from users.models import Company, CompanyMembership, CustomUser
from users.serializers import UserSerializer
from .admin import SupportMessageAdmin
from .models import HelpProgress, SupportMessage


class HelpTests(APITestCase):
    def test_owner_flag_is_read_only_and_scoped_to_current_company(self):
        self.assertTrue(UserSerializer(self.owner).data['is_company_owner'])
        self.assertFalse(UserSerializer(self.admin).data['is_company_owner'])
        self.assertFalse(UserSerializer(self.manager).data['is_company_owner'])
        serializer = UserSerializer(self.manager, data={'is_company_owner': True}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertNotIn('is_company_owner', serializer.validated_data)
        self.owner.company = self.other
        self.assertFalse(UserSerializer(self.owner).data['is_company_owner'])

    def setUp(self):
        cache.clear()
        self.company = Company.objects.create(name='Help company')
        self.other = Company.objects.create(name='Other help company')
        self.manager = self.employee('help-manager', self.company)
        self.admin = self.employee('help-admin', self.company, True)
        self.owner = self.employee('help-owner', self.company)
        self.company.created_by = self.owner
        self.company.save(update_fields=['created_by'])
        self.outsider = self.employee('help-outsider', self.other, True)
        self.client.force_authenticate(self.manager)

    def employee(self, name, company, admin=False):
        user = CustomUser.objects.create_user(username=name, email=f'{name}@example.com', company=company,
                                               is_company_admin=admin, is_email_verified=True)
        CompanyMembership.objects.get_or_create(user=user, company=company, defaults={'status': 'active'})
        return user

    def action(self, action):
        return self.client.post('/api/help/progress/', {'action': action}, format='json')

    def send(self, **values):
        return self.client.post('/api/help/support/', {'body': 'How does it work?', 'request_id': str(uuid.uuid4()), **values}, format='json')

    def test_manager_can_use_help_but_cannot_read_or_send_support(self):
        response = self.client.get('/api/help/progress/')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data['can_contact_support'])
        self.assertEqual(self.client.get('/api/help/support/').status_code, 403)
        self.assertEqual(self.send().status_code, 403)
        self.assertEqual(SupportMessage.objects.count(), 0)

    def test_admin_and_creator_can_send_and_other_company_cannot_read(self):
        for user in [self.admin, self.owner]:
            self.client.force_authenticate(user)
            self.assertTrue(self.client.get('/api/help/progress/').data['can_contact_support'])
            response = self.send(company=self.other.pk, author=self.outsider.pk, is_reply=True)
            self.assertEqual(response.status_code, 201, response.data)
            message = SupportMessage.objects.get(pk=response.data['id'])
            self.assertEqual(message.company_id, self.company.pk)
            self.assertEqual(message.author_id, user.pk)
            self.assertFalse(message.is_reply)
        self.assertEqual(len(self.client.get('/api/help/support/').data['results']), 2)
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.client.get('/api/help/support/').data['results'], [])

    def test_disabled_members_and_anonymous_users_are_rejected(self):
        self.client.force_authenticate(self.admin)
        CompanyMembership.objects.filter(user=self.admin, company=self.company).update(status='disabled')
        self.assertEqual(self.client.get('/api/help/progress/').status_code, 403)
        self.assertEqual(self.send().status_code, 403)
        self.client.force_authenticate(None)
        self.assertIn(self.client.get('/api/help/progress/').status_code, [401, 403])
        self.assertIn(self.send().status_code, [401, 403])

    def test_weekly_limit_four_shows_and_month_expiry(self):
        self.client.get('/api/help/progress/')
        progress = HelpProgress.objects.get(user=self.manager)
        start = progress.started_at
        for day in [0, 7, 14, 21]:
            with patch('core.help.timezone.now', return_value=start + timedelta(days=day, seconds=1)):
                self.assertTrue(self.action('shown').data['accepted'])
                self.assertFalse(self.action('shown').data['accepted'])
        with patch('core.help.timezone.now', return_value=start + timedelta(days=28)):
            self.assertFalse(self.client.get('/api/help/progress/').data['reminder_due'])
        HelpProgress.objects.filter(pk=progress.pk).update(shows=0, last_shown_at=None)
        with patch('core.help.timezone.now', return_value=start + timedelta(days=30)):
            self.assertFalse(self.action('shown').data['accepted'])

    def test_open_and_dismiss_persist_and_are_scoped_to_user_company(self):
        self.assertEqual(self.action('opened').status_code, 200)
        self.assertFalse(self.client.get('/api/help/progress/').data['reminder_due'])
        self.client.force_authenticate(self.admin)
        self.assertTrue(self.client.get('/api/help/progress/').data['reminder_due'])
        self.action('dismiss')
        self.assertFalse(self.action('shown').data['accepted'])
        self.assertEqual(self.action('invalid').status_code, 400)
        CompanyMembership.objects.get_or_create(user=self.admin, company=self.other, defaults={'status': 'active'})
        self.admin.company = self.other
        self.admin.save(update_fields=['company'])
        self.assertTrue(self.client.get('/api/help/progress/').data['reminder_due'])

    def test_message_retry_validation_and_read_only_history(self):
        self.client.force_authenticate(self.admin)
        key = str(uuid.uuid4())
        self.assertEqual(self.send(request_id=key).status_code, 201)
        self.assertEqual(self.send(request_id=key).status_code, 200)
        self.assertEqual(SupportMessage.objects.count(), 1)
        self.assertEqual(self.send(request_id=key, body='Different').status_code, 400)
        self.assertEqual(self.send(body='  ').status_code, 400)
        self.assertEqual(self.send(body='x' * 4001).status_code, 400)
        self.assertEqual(self.send(request_id='bad').status_code, 400)
        self.assertEqual(self.client.delete('/api/help/support/').status_code, 405)
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.send(request_id=key).status_code, 403)

    def test_support_rate_limit(self):
        self.client.force_authenticate(self.admin)
        for _ in range(10):
            self.assertEqual(self.send().status_code, 201)
        self.assertEqual(self.send().status_code, 429)
        self.assertEqual(self.client.get('/api/help/support/').status_code, 200)

    def test_history_pagination_and_support_reply(self):
        for index in range(55):
            SupportMessage.objects.create(company=self.company, author=self.admin, body=str(index), request_id=uuid.uuid4())
        SupportMessage.objects.create(company=self.company, author=self.outsider, body='Support reply', is_reply=True, request_id=uuid.uuid4())
        self.client.force_authenticate(self.admin)
        first = self.client.get('/api/help/support/').data
        self.assertEqual(len(first['results']), 50)
        self.assertTrue(first['results'][-1]['is_reply'])
        second = self.client.get('/api/help/support/', {'before': first['before']}).data
        self.assertEqual(len(second['results']), 6)
        self.assertIsNone(second['before'])
        self.assertFalse({m['id'] for m in first['results']} & {m['id'] for m in second['results']})
        self.assertEqual(self.client.get('/api/help/support/', {'before': 'bad'}).status_code, 400)

    def test_only_platform_superuser_can_handle_support_in_admin(self):
        model_admin = SupportMessageAdmin(SupportMessage, AdminSite())
        request = type('Request', (), {'user': self.admin})()
        self.assertFalse(model_admin.has_view_permission(request))
        self.assertFalse(model_admin.has_add_permission(request))
        self.admin.is_superuser = True
        self.assertTrue(model_admin.has_view_permission(request))
        self.assertTrue(model_admin.has_add_permission(request))
        self.assertFalse(model_admin.has_change_permission(request))
        obj = SupportMessage(company=self.company, body='Reply')
        model_admin.save_model(request, obj, None, False)
        self.assertTrue(obj.is_reply)
        self.assertEqual(obj.author_id, self.admin.pk)
