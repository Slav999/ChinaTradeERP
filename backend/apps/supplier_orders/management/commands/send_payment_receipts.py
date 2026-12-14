from django.core.management.base import BaseCommand

from supplier_orders.models import SupplierPaymentReceipt
from supplier_orders.payment_email import deliver_payment_receipt
from supplier_orders.models import SupplierDepositEmail
from supplier_orders.deposit_email import deliver_deposit_email


class Command(BaseCommand):
    help = 'Send pending payment receipt emails (ambiguous or in-flight deliveries are never retried).'

    def handle(self, *args, **options):
        receipt_ids = list(SupplierPaymentReceipt.objects.filter(email_status='pending').values_list('pk', flat=True)[:100])
        for receipt_id in receipt_ids:
            deliver_payment_receipt(receipt_id)
        deposit_ids = list(SupplierDepositEmail.objects.filter(email_status='pending').values_list('pk', flat=True)[:100])
        for email_id in deposit_ids:
            deliver_deposit_email(email_id)
        self.stdout.write(f'Processed {len(receipt_ids)} pending payment emails.')
        self.stdout.write(f'Processed {len(deposit_ids)} pending deposit emails.')
