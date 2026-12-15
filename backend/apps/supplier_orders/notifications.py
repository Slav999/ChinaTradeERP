from core.notification_retention import recent_notices

from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from users.access import user_has_permission
from .models import SupplierSubmissionNotice, SupplierPaymentNotice, LogisticsNotice


def notices_for(user):
    if not all(user_has_permission(user, code) for code in ('orders.supplier.view', 'orders.supplier.manage')):
        return SupplierSubmissionNotice.objects.none()
    return recent_notices(SupplierSubmissionNotice.objects.filter(user=user,
        submission__link__order__company=user.company), 'submission__created_at')


def payment_notices_for(user):
    if not all(user_has_permission(user, code) for code in ('orders.supplier.view', 'orders.supplier.manage', 'pricing.purchase.view')):
        return SupplierPaymentNotice.objects.none()
    return recent_notices(SupplierPaymentNotice.objects.filter(user=user, receipt__payment_request__order__company=user.company), 'receipt__uploaded_at')


def payment_notification_items(user):
    language = user.notification_language or user.company.language_code or 'ru'
    items = []
    for notice in payment_notices_for(user).filter(hidden_at__isnull=True).select_related(
            'receipt__payment_request__order').order_by('-receipt__uploaded_at'):
        payment = notice.receipt.payment_request
        title = 'Payment confirmation received' if language == 'en' else 'Получен чек оплаты'
        if payment.purpose == 'prepayment':
            title = 'Prepayment receipt received' if language == 'en' else 'Получен чек предоплаты'
        elif payment.purpose == 'balance':
            title = 'Final payment receipt received' if language == 'en' else 'Получен чек оплаты остатка'
        message = (f'Order #{payment.order_number} · {payment.supplier_name}' if language == 'en'
                   else f'Заказ №{payment.order_number} · {payment.supplier_name}')
        if notice.receipt.email_status in {'failed', 'uncertain'}:
            message += '. Check the supplier email delivery.' if language == 'en' else '. Проверьте доставку письма поставщику.'
        items.append({'key': f'payment_receipt:{notice.pk}', 'kind': 'payment_receipt', 'source_id': notice.pk,
            'severity': 'info', 'title': title, 'message': message, 'created_at': notice.receipt.uploaded_at,
            'is_read': notice.read_at is not None, 'is_resolved': False,
            'action': {'path': f'/supplier-orders/{payment.order_id}', 'query': {'supplierData': f'payment-{notice.pk}', 'tab': 'files'}},
            'payload': {}})
    return items


def supplier_notification_items(user):
    language = user.notification_language or user.company.language_code or 'ru'
    items = []
    for notice in notices_for(user).filter(hidden_at__isnull=True).select_related(
        'submission__link__order__supplier', 'submission__attachment').order_by('-submission__created_at'):
        submission = notice.submission
        order = submission.link.order
        if language == 'en':
            title = 'Supplier data received'
            parts = []
            if submission.attachment_id:
                parts.append('proforma')
            if submission.amount_cny is not None:
                parts.append('proforma amount')
            if submission.track_number:
                parts.append('shipment details')
            message = f'Order #{order.order_number} · {order.supplier.name}: ' + ', '.join(parts or ['data']) + '.'
        else:
            title = 'Получены данные от поставщика'
            parts = []
            if submission.attachment_id:
                parts.append('проформа')
            if submission.amount_cny is not None:
                parts.append('сумма по проформе')
            if submission.track_number:
                parts.append('данные отгрузки')
            message = f'Заказ №{order.order_number} · {order.supplier.name}: ' + ', '.join(parts or ['данные']) + '.'
        if submission.proforma_status_applied:
            message += ' Status changed to Proforma from factory.' if language == 'en' else ' Статус изменён на «Проформа от фабрики».'
        if submission.track_number and submission.is_fully_shipped is not None:
            if submission.is_fully_shipped:
                message += ' Supplier confirmed full shipment.' if language == 'en' else ' Поставщик подтвердил полную отгрузку.'
            else:
                message += ' Partial shipment; order status unchanged.' if language == 'en' else ' Частичная отгрузка; статус заказа сохранён.'
            if submission.shipment_status_applied:
                message += ' Status changed to Shipped.' if language == 'en' else ' Статус изменён на «Отгружен».'
            elif submission.is_fully_shipped:
                message += ' Order status unchanged; review if needed.' if language == 'en' else ' Статус заказа сохранён; при необходимости проверьте его.'
        if submission.amount_changed_after_payment and user_has_permission(user, 'pricing.purchase.view'):
            title = 'Supplier changed amount after receipt upload' if language == 'en' else 'Поставщик изменил сумму после загрузки чека'
            before = submission.paid_amount_before
            before = f'{before:.2f}' if before is not None else '—'
            message += f' {before} → {submission.amount_cny:.2f} {submission.link.order.currency_code}.'
        items.append({'key': f'supplier_submission:{notice.pk}', 'kind': 'supplier_submission',
            'source_id': notice.pk, 'severity': 'info', 'title': title, 'message': message,
            'created_at': submission.created_at, 'is_read': notice.read_at is not None,
            'is_resolved': False, 'action': {'path': f'/supplier-orders/{order.pk}', 'query': {'supplierData': str(submission.pk), 'tab': 'files' if submission.attachment_id else 'order'}},
            'payload': {}})
    return items


def update_supplier_notice(user, source_id, hide=False, kind='supplier_submission'):
    try:
        source_id = int(source_id)
    except (ValueError, TypeError):
        raise ValidationError({'source_id': 'Invalid notification.'}) from None
    queryset = logistics_notices_for(user) if kind == 'logistics_upload' else payment_notices_for(user) if kind == 'payment_receipt' else notices_for(user)
    notice = queryset.filter(pk=source_id).first()
    if not notice:
        raise NotFound('Notification was not found.')
    notice.read_at = notice.read_at or timezone.now()
    fields = ['read_at']
    if hide:
        notice.hidden_at = timezone.now()
        fields.append('hidden_at')
    notice.save(update_fields=fields)


def logistics_notices_for(user):
    if not all(user_has_permission(user, code) for code in ('orders.supplier.view', 'orders.supplier.manage')):
        return LogisticsNotice.objects.none()
    return recent_notices(LogisticsNotice.objects.filter(user=user, document__batch__link__company=user.company), 'document__created_at')


def logistics_notification_items(user, request=None):
    language = user.notification_language or user.company.language_code or 'ru'
    items = []
    for notice in logistics_notices_for(user).filter(hidden_at__isnull=True).select_related('document__batch').order_by('-document__created_at'):
        batch = notice.document.batch
        result = notice.results
        en = language == 'en'
        title = 'Logistics documents' if en else 'Документы логистов'
        message = f'Waybill {batch.waybill}.' if en else f'Накладная {batch.waybill}.'
        if result.get('unmatched'):
            message += (' Tracks not found: ' if en else ' Не найдены треки: ') + ', '.join(result['unmatched']) + '.'
        order = batch.orders.order_by('pk').first()
        items.append({'key': f'logistics_upload:{notice.pk}', 'kind': 'logistics_upload', 'source_id': notice.pk,
            'severity': 'warning' if result.get('unmatched') else 'info',
            'title': title, 'message': message, 'created_at': notice.document.created_at,
            'is_read': notice.read_at is not None, 'is_resolved': False,
            'action': {'path': f'/supplier-orders/{order.pk}', 'query': {'tab': 'files'}} if order else {'path': '/supplier-orders', 'query': {}},
            'payload': {'waybill': batch.waybill, **({'document_url': request.build_absolute_uri(f'/api/logistics-files/{notice.document_id}/') if request else f'/api/logistics-files/{notice.document_id}/'} if user_has_permission(user, 'pricing.purchase.view') else {})}})
    return items
