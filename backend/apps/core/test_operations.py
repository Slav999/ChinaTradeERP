import os
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from core.models import PlatformEvent


class OperationsTests(TestCase):
    def test_health(self):
        call_command('platform_health', min_gb=0)
        with self.assertRaises(CommandError):
            call_command('platform_health', backup=True)
        self.assertTrue(PlatformEvent.objects.filter(detail='backup').exists())

    @patch.dict(os.environ, {}, clear=True)
    def test_missing_config(self):
        for cmd in ['platform_vault', 'platform_payments']:
            with self.assertRaises(CommandError):
                call_command(cmd)

    @patch.dict(os.environ, {'RESTIC_REPOSITORY': 'test', 'RESTIC_PASSWORD_FILE': 'test'})
    @patch('core.management.commands.platform_vault.call_command')
    @patch('core.management.commands.platform_vault.subprocess.run')
    def test_vault(self, run, command):
        call_command('platform_vault')
        self.assertEqual(run.call_args.args[0][:3], ['restic', 'backup', 'erp'])
        call_command('platform_vault', verify_only=True)
        self.assertTrue(command.call_args.kwargs['verify_only'])
        self.assertEqual(run.call_args.args[0][:3], ['restic', 'restore', 'latest'])

    @patch.dict(os.environ, {'ERP_BILLING_PROVIDER': 'demo.provider'})
    @patch('core.management.commands.platform_payments.import_string')
    @patch('core.management.commands.platform_payments.apply_payment')
    def test_only_settled(self, apply, adapter):
        adapter.return_value.return_value = [
            {'status': 'pending'},
            dict(status='settled', subscription_id=1, tariff_id=2, amount='10', reference='ref', currency='USD')]
        call_command('platform_payments')
        apply.assert_called_once_with(1, 'ref', 10, 'USD', 2)
