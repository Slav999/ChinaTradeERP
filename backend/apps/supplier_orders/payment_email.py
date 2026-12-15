"""Receipt email outbox. Ambiguous SMTP outcomes require an explicit retry."""
import smtplib
from html import escape

from django.conf import settings
from django.core.mail import EmailMultiAlternatives as EmailMessage, get_connection
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import SupplierPaymentReceipt
from .supplier_portal import supplier_form_url


def supplier_tracking_url(payment):
    try:
        return supplier_form_url(payment.order, payment.created_by)
    except ValidationError:
        raise FileNotFoundError('Supplier upload access is closed.') from None


def deliver_payment_receipt(receipt_id):
    with transaction.atomic():
        receipt = SupplierPaymentReceipt.objects.select_for_update().get(pk=receipt_id)
        if receipt.email_status not in {'pending', 'failed'}:
            return
        receipt.email_status = 'sending'
        receipt.email_attempts += 1
        receipt.email_started_at = timezone.now()
        receipt.email_error = ''
        receipt.save(update_fields=['email_status', 'email_attempts', 'email_error', 'email_started_at'])
    receipt = SupplierPaymentReceipt.objects.select_related('payment_request__order__company', 'attachment').get(pk=receipt_id)
    payment = receipt.payment_request
    order = payment.order
    if payment.order.status.code == 'cancelled':
        SupplierPaymentReceipt.objects.filter(pk=receipt_id, email_status='sending').update(
            email_status='failed', email_error='OrderCancelled')
        return
    try:
        if not receipt.attachment or not receipt.attachment.private_file:
            raise FileNotFoundError('Receipt file is unavailable.')
        attachments = [receipt.attachment, *receipt.additional_attachments.order_by('pk')]
        documents = []
        for attachment in attachments:
            if not attachment.private_file:
                raise FileNotFoundError('Receipt file is unavailable.')
            with attachment.private_file.open('rb') as source:
                documents.append((attachment, source.read()))
        tracking_url = supplier_tracking_url(payment)
        subject = f'Payment confirmation / 付款凭证 — Order #{payment.order_number}'
        amount = receipt.amount_cny if receipt.amount_cny is not None else payment.amount_cny
        total = receipt.order_total_cny if receipt.order_total_cny is not None else amount
        purpose_label = {'prepayment':'Prepayment / 预付款', 'balance':'Final payment / 尾款'}.get(payment.purpose)
        instruction = (
            'Prepayment receipt attached. Please start production. Thank you!\n'
            '预付款凭证见附件。请安排生产，谢谢！\n'
            if payment.purpose == 'prepayment' else
            'Payment receipt attached. Please ship promptly and submit tracking number(s) and shipment date below. Thank you!\n'
            '付款凭证见附件。请尽快发货，并通过下方链接填写快递单号和发货日期。谢谢！\n'
        )
        from .payment_plan import deposit_at_payment
        credit = deposit_at_payment(payment)
        body = (
            f'Order #{payment.order_number} · {payment.supplier_name}\n'
            f'Order amount / 订单金额: {order.currency_code} {total:,.2f}\n'
            + (f'{purpose_label}: {order.currency_code} {amount:,.2f}\n' if purpose_label else '')
            + (f'Deposit applied / 已抵扣余额: {order.currency_code} {credit:,.2f}\nTransfer / 转账金额: {order.currency_code} {amount:,.2f}\n' if credit else '') + '\n'
            + instruction + '\n' + f'{tracking_url}\n'
            f'\nShipping address / 收货地址:\n{payment.order.shipping_address or "—"}\n'
        )
        email = EmailMessage(subject=subject, body=body, from_email=settings.DEFAULT_FROM_EMAIL,
            to=[payment.recipient_email],
            connection=get_connection(timeout=15),
            reply_to=[payment.order.company.work_email] if payment.order.company.work_email else None)
        html_body = escape(body).replace(escape(tracking_url),
            f'<a href="{escape(tracking_url, quote=True)}">Add tracking / 填写快递单号</a>').replace('\n', '<br>\n')
        email.attach_alternative(f'<html><body>{html_body}</body></html>', 'text/html')
        for attachment, document in documents:
            suffix = attachment.original_name.rsplit('.', 1)[-1].lower()
            mime = {'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'pdf': 'application/pdf'}[suffix]
            email.attach(attachment.original_name, document, mime)
        if email.send(fail_silently=False) != 1:
            raise smtplib.SMTPRecipientsRefused({payment.recipient_email: (550, b'Not accepted')})
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPAuthenticationError,
            smtplib.SMTPDataError, FileNotFoundError, KeyError) as error:
        # These failures occur before a successful SMTP acceptance; a retry is safe.
        SupplierPaymentReceipt.objects.filter(pk=receipt_id, email_status='sending').update(
            email_status='failed', email_error=type(error).__name__)
    except Exception as error:
        # A timeout/disconnect can occur after SMTP acceptance. Do not resend automatically.
        SupplierPaymentReceipt.objects.filter(pk=receipt_id, email_status='sending').update(
            email_status='uncertain', email_error=type(error).__name__)
    else:
        SupplierPaymentReceipt.objects.filter(pk=receipt_id, email_status='sending').update(
            email_status='sent', email_sent_at=timezone.now(), email_error='')
