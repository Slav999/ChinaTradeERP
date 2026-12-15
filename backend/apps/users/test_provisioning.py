import os
import re
from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Subscription, Tariff, Renewal
from .models import Company, CustomUser, Invitation


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                   FRONTEND_URL='https://erp.example.test')
class ProvisioningTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        rates = patch('products.currency.refresh_company_rates')
        rates.start()
        self.addCleanup(rates.stop)
        self.root = CustomUser.objects.create_user(username='root',email='root@example.test',
                                                   is_staff=True,is_superuser=True)
        self.client.force_login(self.root)
        self.url = reverse('admin:create_company')
        self.data = dict(name='Sample',email='owner@example.test',country='KZ',
                         language='ru',access_kind='trial',days=30)
        self.api = APIClient()

    def token(self):
        return re.search(r'accept-invite[?]token=([a-zA-Z0-9_-]+)',mail.outbox[-1].body).group(1)

    def accept(self, token):
        return self.api.post('/api/auth/invitations/accept/',dict(token=token, username='newowner',
                             password='Example4901', password2='Example4901'))

    def create(self, **kwargs):
        response = self.client.post(self.url,{**self.data, **kwargs})
        self.assertEqual(response.status_code,302)
        return Company.objects.get(name=kwargs.get('name','Sample'))

    def test_end_to_end(self):
        self.assertContains(self.client.get(reverse('admin:users_company_changelist')), self.url)
        self.assertContains(self.client.get(self.url),'Создать и пригласить')
        c = self.create()
        self.assertIsNone(c.created_by_id)
        self.assertEqual(c.subscription.until,timezone.localdate()+timedelta(days=29))
        self.assertEqual(c.product_settings.company,c)
        self.assertTrue(c.customer_order_statuses.exists())
        self.assertEqual(mail.outbox[-1].to,[self.data['email']])
        url = reverse('admin:resend_owner',args=[c.pk])
        self.assertContains(self.client.get(reverse('admin:users_company_change',args=[c.pk])),url)
        old = self.token()
        self.assertEqual(self.client.post(url).status_code,302)
        token = self.token()
        self.assertNotEqual(old,token)
        self.assertEqual(self.accept(old).status_code,400)
        response = self.accept(token)
        self.assertEqual(response.status_code,201,response.data)
        c.refresh_from_db()
        self.assertEqual(c.created_by.email,self.data['email'])
        self.assertTrue(c.created_by.is_company_admin and c.created_by.is_email_verified)
        self.assertTrue(c.memberships.get().is_company_admin)
        self.assertEqual(self.accept(token).status_code,400)
        self.assertEqual(self.client.post(url).status_code,404)
        login = self.api.post('/api/auth/login/',dict(email=self.data['email'],password='Example4901'))
        self.assertEqual(login.status_code,200,login.data)

    def test_existing_account(self):
        user = CustomUser.objects.create_user(username='member',email=self.data['email'],is_email_verified=True)
        c = self.create(access_kind='free')
        self.assertIsNone(c.subscription.until)
        token = self.token()
        self.assertEqual(self.accept(token).status_code,400)
        self.api.force_authenticate(self.root)
        self.assertEqual(self.accept(token).status_code,400)
        self.api.force_authenticate(user)
        self.assertEqual(self.accept(token).status_code,201)
        c.refresh_from_db()
        self.assertEqual(c.created_by,user)

    def test_access_validation(self):
        for extra in [dict(access_kind='paid'),dict(days=0),dict(access_kind='custom',until='2000-01-01')]:
            self.assertEqual(self.client.post(self.url,{**self.data,**extra}).status_code,200)
        self.assertFalse(Company.objects.exists())
        tariff = Tariff.objects.create(name='Pro',days=10,amount=100,currency='KZT')
        c = self.create(access_kind='paid',tariff=tariff.pk)
        self.assertEqual(c.subscription.until,timezone.localdate()+timedelta(days=9))
        self.assertFalse(Renewal.objects.exists())
        date = timezone.localdate()+timedelta(days=12)
        new = self.create(name='Other',access_kind='custom',until=date.isoformat())
        self.assertEqual(new.subscription.until,date)
        self.assertEqual(self.client.post(self.url,self.data).status_code,200)
        self.assertEqual(len(mail.outbox),2)

    @patch('users.provisioning.send_mail',return_value=0)
    def test_failed_email(self, send):
        self.assertEqual(self.client.post(self.url,self.data).status_code,200)
        self.assertFalse(Company.objects.exists())
        self.assertFalse(Invitation.objects.exists())
        self.assertFalse(Subscription.objects.exists())

    def test_permission(self):
        self.root.is_superuser=False
        self.root.save()
        self.assertEqual(self.client.post(self.url,self.data).status_code,403)
        self.assertFalse(Company.objects.exists())

    @patch.dict(os.environ,{'ERP_REGISTRATION_TRIAL_DAYS':'14'})
    def test_registration_with_trial(self):
        response = self.api.post('/api/auth/register/',dict(username='person',email='person@example.test',
            password='Example4901',password2='Example4901',company_name='Auto',business_country='KZ'))
        self.assertEqual(response.status_code,201,response.data)
        self.assertEqual(Subscription.objects.get().until,timezone.localdate()+timedelta(days=13))

    @override_settings(FRONTEND_URL='http://localhost:5173')
    def test_local_warning(self):
        self.assertContains(self.client.get(self.url),'FRONTEND_URL')

    def test_expired_access(self):
        c = self.create()
        Subscription.objects.filter(company=c).update(until=timezone.localdate()-timedelta(days=1))
        self.assertEqual(self.accept(self.token()).status_code,400)
        self.assertFalse(CustomUser.objects.filter(email=self.data['email']).exists())

    def test_plan_admin(self):
        c = self.create()
        url = reverse('admin:core_subscription_change',args=[c.subscription.pk])
        response = self.client.post(url,{'access_kind':'free','plan':'Demo','grace':0,'trial':'on',
                                         'enforce_expiry':'on','until':'2030-01-01'})
        self.assertEqual(response.status_code,302)
        c.subscription.refresh_from_db()
        self.assertFalse(c.subscription.trial)
        self.assertFalse(c.subscription.enforce_expiry)
        self.assertIsNone(c.subscription.until)

    def test_create_shortcut(self):
        self.assertContains(self.client.get(reverse('admin:users_customuser_changelist')), self.url)
        self.root.is_superuser = False
        self.root.save()
        self.assertNotContains(self.client.get('/admin/'), self.url)
