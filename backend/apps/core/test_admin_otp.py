from unittest import skipUnless

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase


@skipUnless(apps.is_installed('django_otp.plugins.otp_totp'), 'Run with secure_admin settings')
class TwoFactorTests(TestCase):
    def test_requires_token_for_admin(self):
        from django_otp.plugins.otp_totp.models import TOTPDevice
        from django_otp.oath import totp
        staff = get_user_model().objects.create_superuser(
            username='staff', email='staff@example.com', password='test-password')
        device = TOTPDevice.objects.create(user=staff, name='Test')
        data = {'username':staff.email, 'password':'test-password', 'next':'/admin/'}
        self.client.post('/admin/login/', data)
        self.assertEqual(self.client.get('/admin/').status_code, 302)
        data['otp_token'] = str(totp(device.bin_key)).zfill(6)
        self.client.post('/admin/login/', data)
        self.assertEqual(self.client.get('/admin/').status_code, 200)
