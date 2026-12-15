from getpass import getpass

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Enrol an administrator locally in a private interactive terminal.'

    def add_arguments(self, parser):
        parser.add_argument('email')

    def handle(self, email, **options):
        if not apps.is_installed('django_otp.plugins.otp_totp'):
            raise CommandError('Use --settings=china_trade_erp.secure_admin')
        from django_otp.plugins.otp_totp.models import TOTPDevice
        import sys
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            raise CommandError('Use a private interactive terminal.')
        import qrcode
        user = get_user_model().objects.filter(email=email.lower(), is_staff=True, is_active=True).first()
        if not user:
            raise CommandError('Active staff account required')
        device = TOTPDevice(name='ChinaTradeERP', user=user, confirmed=False)
        qr = qrcode.QRCode(border=2)
        qr.add_data(device.config_url)
        qr.print_ascii(invert=True)
        code = getpass('OTP: ')
        from django.db import transaction
        with transaction.atomic():
            device.save()
            if not device.verify_token(code):
                raise CommandError('Incorrect code. No device added.')
            device.confirmed = True
            device.save()
        self.stdout.write('Device enrolled')
