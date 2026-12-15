from .models import SupplierOrderStatus


def initial_supplier_status(company, is_sample=False):
    statuses = SupplierOrderStatus.objects.filter(company=company, is_retired=False)
    initial = statuses.filter(code='awaiting_proforma').first()
    if initial:
        return initial
    return statuses.filter(code='new').first() or statuses.order_by('pk').first()
