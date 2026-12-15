from django.core.management.base import BaseCommand
from django.db.models import F

from customer_orders.services.planned_receipt import sync_customer_planned_receipt
from supplier_orders.models import SupplierOrder


class Command(BaseCommand):
    help = 'Synchronize production/receipt dates for existing linked orders within each company.'

    def handle(self, *args, **options):
        pairs = SupplierOrder.objects.filter(customer_order__isnull=False,
            customer_order__company_id=F('company_id')).values_list('customer_order_id', 'company_id').distinct()
        changed = sum(sync_customer_planned_receipt(customer_id, company_id) for customer_id, company_id in list(pairs))
        self.stdout.write(f'Updated supplier schedule dates in {changed} customer orders.')
