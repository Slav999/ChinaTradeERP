import os
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.utils.module_loading import import_string

from core.plans import apply_payment


class Command(BaseCommand):
    help = 'Synchronize settled payments from a trusted server adapter.'

    def handle(self, **options):
        provider = os.getenv('ERP_BILLING_PROVIDER')
        if not provider:
            raise CommandError('Configure ERP_BILLING_PROVIDER first.')
        for item in import_string(provider)():
            if item.get('status') != 'settled':
                continue
            apply_payment(item['subscription_id'], item['reference'], Decimal(str(item['amount'])),
                          item['currency'], item['tariff_id'])
