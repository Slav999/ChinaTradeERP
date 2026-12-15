from django.db import transaction
from django.db.models import Max, Q

from customer_orders.models import CustomerOrder, CustomerOrderChangeLog
from supplier_orders.models import SupplierOrder


@transaction.atomic
def sync_customer_planned_receipt(customer_order_id, company_id, user=None):
    """Synchronize the latest active supplier production and receipt dates."""
    customer = CustomerOrder.objects.select_for_update().filter(pk=customer_order_id, company_id=company_id).first()
    if customer is None:
        return False
    suppliers = SupplierOrder.objects.filter(customer_order_id=customer.pk, company_id=company_id)
    cancelled = Q(status__code='cancelled') | (
        (Q(status__code__isnull=True) | Q(status__code='')) & Q(status__name__iexact='Cancelled')
    )
    dates = suppliers.exclude(cancelled).aggregate(
        planned_receipt_date=Max('planned_receipt_date'), production_due_date=Max('production_due_date'))
    changes = [(field, getattr(customer, field), value) for field, value in dates.items()
               if getattr(customer, field) != value]
    if not changes:
        return False
    for field, previous, value in changes:
        setattr(customer, field, value)
    customer.updated_by = user
    customer.save(update_fields=[*[field for field, _, _ in changes], 'updated_by', 'updated_at'])
    for field, previous, value in changes:
        CustomerOrderChangeLog.objects.create(customer_order=customer, field_name=field,
            old_value=previous.isoformat() if previous else '', new_value=value.isoformat() if value else '',
            changed_by=user)
    return True
