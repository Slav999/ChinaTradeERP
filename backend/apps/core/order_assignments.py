from .notification_retention import recent_notices
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from users.access import user_has_permission
from .models import OrderAssignmentNotice
from .notification_recipients import work_recipient


def record_assignment(order, actor):
    kind = 'supplier' if order._meta.app_label == 'supplier_orders' else 'customer'
    related = {f'{kind}_order': order}
    OrderAssignmentNotice.objects.filter(**related, resolved_at__isnull=True).update(resolved_at=timezone.now())
    if order.responsible_id and order.responsible_id != actor.pk:
        recipient = work_recipient(order.company_id, order.responsible_id, (f'orders.{kind}.view', f'orders.{kind}.manage'))
        if recipient:
            OrderAssignmentNotice.objects.create(company_id=order.company_id, user=recipient, **related)


def assignment_notices_for(user):
    qs = OrderAssignmentNotice.objects.filter(company_id=user.company_id, user=user, resolved_at__isnull=True)
    for kind in ('supplier', 'customer'):
        if not all(user_has_permission(user, f'orders.{kind}.{action}') for action in ('view', 'manage')):
            qs = qs.filter(**{f'{kind}_order__isnull': True})
    return recent_notices(qs, 'created_at')


def assignment_items(user):
    en = (user.notification_language or user.company.language_code or 'ru').lower().startswith('en')
    items = []
    for notice in assignment_notices_for(user).filter(hidden_at__isnull=True).select_related('supplier_order', 'customer_order').order_by('-created_at'):
        order = notice.supplier_order or notice.customer_order
        supplier = notice.supplier_order_id is not None
        label = ('Supplier order' if supplier else 'Customer order') if en else ('Заказ поставщику' if supplier else 'Заказ покупателя')
        substitute = order.responsible_id != user.pk
        title = ('Order assigned to your absent colleague' if en else 'Назначен заказ замещаемому коллеге') if substitute else ('You are now responsible' if en else 'Вы назначены ответственным')
        items.append({'key':f'order_assignment:{notice.pk}', 'kind':'order_assignment', 'source_id':notice.pk,
            'severity':'info','title':title,
            'message':f'{label} №{order.order_number}', 'created_at':notice.created_at,
            'is_read':notice.read_at is not None,'is_resolved':False,
            'action':{'path':f'/{"supplier" if supplier else "customer"}-orders/{order.pk}'},'payload':{}})
    return items


def update_assignment_notice(user, source_id, hide=False):
    source_id = serializers.IntegerField(min_value=1).run_validation(source_id)
    notice = assignment_notices_for(user).filter(pk=source_id).first()
    if not notice: raise NotFound('Notification was not found.')
    notice.read_at = notice.read_at or timezone.now()
    if hide: notice.hidden_at = timezone.now()
    notice.save(update_fields=['read_at', 'hidden_at'])
