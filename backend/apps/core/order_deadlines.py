from datetime import timedelta
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound
from rest_framework import serializers
from users.access import user_has_permission
from users.models import Company
from warehouse.stock_control import company_local_date, company_stock_settings
from supplier_orders.models import SupplierOrder
from .models import OrderDeadlineNotice
from .responsibility import responsible_candidates
from .notification_recipients import work_recipient


SHIPPED = {'shipped', 'in_transit', 'departed_china', 'received', 'cancelled'}


def deadline_events(order, today, settings, instant=None):
    if order.is_sample or order.status.code in {'received', 'cancelled'} or order.status.closes_supplier_access or order.delivery_date:
        return []
    events = []
    if order.production_due_date and order.status.code not in SHIPPED:
        delta = (order.production_due_date - today).days
        if delta in (0, 1, 2):
            events.append(('production_due', order.production_due_date, str(delta), False))
        elif delta <= -2:
            events.append(('production_late', order.production_due_date, 'late', True))
    if order.planned_receipt_date:
        delta = (order.planned_receipt_date - today).days
        if -1 <= delta <= 7:
            events.append(('receipt_check', order.planned_receipt_date, 'check', False))
        elif delta <= -2:
            events.append(('receipt_late', order.planned_receipt_date, 'late', True))
    if order.customer_order_id and order.status.code == 'proforma_received':
        entered = company_local_date(settings, order.status_entered_at)
        if ((instant or timezone.now()) - order.status_entered_at) >= timedelta(days=3):
            events.append(('proforma_stalled', entered, order.status_entered_at.isoformat(), True))
    return events


@transaction.atomic
def sync_company_deadlines(company, instant=None):
    instant = instant or timezone.now()
    Company.objects.select_for_update().get(pk=company.pk)
    settings = company_stock_settings(company)
    today = company_local_date(settings, instant)
    procurement = responsible_candidates(company.pk, 'supplier')
    sales = responsible_candidates(company.pk, 'customer')
    def recipient(order, candidates):
        return candidates.get(order.responsible_id) or candidates.get(order.created_by_id) or next((user for user in candidates.values() if user.is_company_admin), None)
    active_ids = []
    orders = SupplierOrder.objects.filter(company=company, is_sample=False).select_related('status', 'customer_order__status')
    for order in orders.iterator(chunk_size=200):
        for kind, planned, phase, notify_sales in deadline_events(order, today, settings, instant):
            audience = {}
            buyer = recipient(order, procurement)
            if buyer:
                buyer = work_recipient(company.pk, buyer.pk, ('orders.supplier.view', 'orders.supplier.manage'))
            if buyer:
                audience[buyer.pk] = ('supplier', buyer)
            customer_order = order.customer_order
            if notify_sales and customer_order and customer_order.status.code != 'cancelled':
                seller = recipient(customer_order, sales)
                if seller:
                    seller = work_recipient(company.pk, seller.pk, ('orders.customer.view', 'orders.customer.manage'))
                if seller and seller.pk not in audience:
                    audience[seller.pk] = ('customer', seller)
            for user_id, (role, user) in audience.items():
                key = f'{kind}:{planned.isoformat()}:{phase}'
                notice, _ = OrderDeadlineNotice.objects.get_or_create(order=order, user_id=user_id, event_key=key,
                    defaults={'company':company,'kind':kind,'planned_date':planned,'audience':role,
                              'customer_order':customer_order if role == 'customer' else None})
                changes = {}
                target = customer_order.pk if role == 'customer' else None
                if notice.resolved_at: changes['resolved_at'] = None
                if notice.audience != role: changes['audience'] = role
                if notice.customer_order_id != target: changes['customer_order_id'] = target
                if changes: OrderDeadlineNotice.objects.filter(pk=notice.pk).update(**changes)
                active_ids.append(notice.pk)
    OrderDeadlineNotice.objects.filter(company=company, resolved_at__isnull=True).exclude(pk__in=active_ids).update(resolved_at=instant)
    return len(active_ids)


def deadline_notices_for(user):
    qs = OrderDeadlineNotice.objects.filter(company_id=user.company_id, user=user, resolved_at__isnull=True)
    supplier = all(user_has_permission(user, code) for code in ('orders.supplier.view', 'orders.supplier.manage'))
    customer = all(user_has_permission(user, code) for code in ('orders.customer.view', 'orders.customer.manage'))
    if not supplier: qs = qs.exclude(audience='supplier')
    if not customer: qs = qs.exclude(audience='customer')
    return qs


def receipt_group_item(notices, en):
    notices = sorted(notices, key=lambda notice: notice.pk)
    first = notices[0]
    date = first.planned_date.strftime('%d.%m.%Y')
    numbers = ', '.join(f'№{notice.order.order_number}' for notice in notices[:3])
    if len(notices) > 3: numbers += '…'
    count = len(notices)
    late = first.kind == 'receipt_late'
    if en:
        title = 'Receipt overdue' if late else 'Check cargo location'
        message = f'{count} order(s) · Arrival {date}: {numbers}. ' + ('Check the delay.' if late else 'Check with logistics.')
    else:
        title = 'Задержка приёмки' if late else 'Уточните, где груз'
        message = f'Заказов: {count} · Приёмка {date}: {numbers}. ' + ('Проверьте задержку.' if late else 'Уточните срок.')
    supplier = first.audience == 'supplier'
    return {'key':f'receipt_group:{first.company_id}:{first.user_id}:{first.audience}:{first.kind}:{first.planned_date.isoformat()}',
        'kind':'order_deadline','source_id':first.pk,'severity':'warning' if late else 'info','title':title,'message':message,
        'created_at':max(notice.created_at for notice in notices),'is_read':all(notice.read_at is not None for notice in notices),'is_resolved':False,
        'action':{'path':'/supplier-orders' if supplier else '/customer-orders',
                  'query':{('planned_receipt_date' if supplier else 'supplier_receipt_date'):first.planned_date.isoformat()}},
        'payload':{'order_count':count}}


def order_deadline_items(user):
    if not user.company_id: return []
    key = f'order-deadlines:{user.company_id}'
    if cache.add(key, True, 60):
        try: sync_company_deadlines(user.company)
        except Exception:
            cache.delete(key)
            raise
    en = (user.notification_language or user.company.language_code or 'ru').lower().startswith('en')
    items = []
    titles = {
        'production_due': ('Production deadline', 'Срок производства'),
        'production_late': ('Check production delay', 'Проверьте производство'),
        'receipt_check': ('Check cargo location', 'Уточните, где груз'),
        'receipt_late': ('Receipt overdue', 'Задержка приёмки'),
        'proforma_stalled': ('Proforma needs attention', 'Проверьте проформу'),
    }
    receipt_groups = {}
    for notice in deadline_notices_for(user).filter(hidden_at__isnull=True).select_related('order', 'customer_order').order_by('-created_at'):
        if notice.kind in {'receipt_check','receipt_late'}:
            receipt_groups.setdefault((notice.audience,notice.kind,notice.planned_date),[]).append(notice)
            continue
        date = notice.planned_date.strftime('%d.%m.%Y')
        number = notice.order.order_number
        texts = {
            'production_due': (f'#{number} · Production due {date}. Check readiness.', f'№{number} · Производство до {date}. Уточните готовность.'),
            'production_late': (f'#{number} · Production due {date}. Shipment not confirmed.', f'№{number} · Срок производства {date} прошёл. Проверьте готовность.'),
            'receipt_check': (f'#{number} · Arrival {date}. Check with logistics.', f'№{number} · Приёмка {date}. Уточните срок у логистов.'),
            'receipt_late': (f'#{number} · Arrival due {date}. Receipt not confirmed.', f'№{number} · Приёмка ожидалась {date}. Получение не подтверждено.'),
            'proforma_stalled': (f'#{number} · Proforma unchanged for 3+ days. Check order.', f'№{number} · «Проформа от фабрики» — 3+ дня. Проверьте заказ.'),
        }
        message = texts[notice.kind][0 if en else 1]
        if notice.audience == 'customer':
            message = (f'Customer #{notice.customer_order.order_number} · ' if en else f'Покупатель №{notice.customer_order.order_number} · ') + message
        items.append({'key':f'order_deadline:{notice.pk}', 'kind':'order_deadline', 'source_id':notice.pk,
            'severity':'warning' if notice.kind in {'production_late','receipt_late','proforma_stalled'} else 'info',
            'title':titles[notice.kind][0 if en else 1], 'message':message, 'created_at':notice.created_at,
            'is_read':notice.read_at is not None, 'is_resolved':False,
            'action':{'path':f'/customer-orders/{notice.customer_order_id}' if notice.audience == 'customer' else f'/supplier-orders/{notice.order_id}'},
            'payload':{}})
    items.extend(receipt_group_item(notices,en) for notices in receipt_groups.values())
    return items


def update_deadline_notice(user, source_id, hide=False):
    source_id = serializers.IntegerField(min_value=1).run_validation(source_id)
    notice = deadline_notices_for(user).filter(pk=source_id).first()
    if not notice: raise NotFound('Notification was not found.')
    queryset = deadline_notices_for(user).filter(pk=notice.pk)
    if notice.kind in {'receipt_check','receipt_late'}:
        queryset = deadline_notices_for(user).filter(kind=notice.kind, planned_date=notice.planned_date, audience=notice.audience)
    now = timezone.now()
    queryset.filter(read_at__isnull=True).update(read_at=now)
    if hide: queryset.update(hidden_at=now)
