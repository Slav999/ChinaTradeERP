"""Durable, attachment-free supplier notices for confirmed deposit allocations."""
import smtplib
from decimal import Decimal
from html import escape

from django.conf import settings
from django.core.mail import EmailMultiAlternatives as EmailMessage, get_connection
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import SupplierDepositEmail
from .payment_cards import payment_amount
from .payment_plan import settled_amount, stage_completed
from .supplier_portal import supplier_form_url


TRACKING_LINK_MARKER = '[[SUPPLIER_TRACKING_LINK]]'


def create_deposit_email(entry, order, balance):
    total = payment_amount(order)
    remaining = max(total - settled_amount(order), Decimal('0'))
    shipping = ''
    if remaining == 0:
        instruction = (
            'This order is fully paid. Please arrange shipment to the address below and submit '
            'tracking number(s) and shipment date using the link below.\n'
            '本订单已付清，请按下方地址安排发货，并通过下方链接填写快递单号和发货日期。'
        )
        shipping = (
            f'\n\n{TRACKING_LINK_MARKER}\n'
            f'\nShipping address / 收货地址:\n{order.shipping_address or "—"}'
        )
    elif entry.purpose == 'prepayment' and stage_completed(order, 'prepayment'):
        instruction = 'The prepayment is settled. Please start production.\n预付款已付清，请安排生产。'
    else:
        instruction = 'This is a partial payment from our deposit.\n本次使用余额支付部分订单款项。'
    remaining_line = f'Remaining order payment / 订单待付金额: {order.currency_code} {remaining:,.2f}\n' if remaining > 0 else ''
    body = (
        f'Order / 订单 #{order.order_number} · {order.supplier.name}\n'
        f'Order amount / 订单金额: {order.currency_code} {total:,.2f}\n'
        f'Payment from deposit / 本次余额支付: {order.currency_code} {-entry.amount:,.2f}\n'
        f'{remaining_line}'
        f'Deposit balance after this payment / 本次支付后余额: {order.currency_code} {balance:,.2f}\n\n'
        f'{instruction}{shipping}\n\nThank you! / 谢谢！'
    )
    return SupplierDepositEmail.objects.create(entry=entry, recipient_email=order.supplier.email,
        subject=f'Payment from deposit / 余额支付 — Order #{order.order_number}', body=body)


def deliver_deposit_email(email_id):
    with transaction.atomic():
        notice = SupplierDepositEmail.objects.select_for_update(of=('self',)).select_related('entry__order__status').get(pk=email_id)
        if notice.email_status not in {'pending', 'failed'}:
            return
        if notice.entry.order.status.code == 'cancelled' or hasattr(notice.entry, 'reversal'):
            notice.email_status = 'cancelled'
            notice.save(update_fields=['email_status'])
            return
        notice.email_status = 'sending'
        notice.email_attempts += 1
        notice.email_started_at = timezone.now()
        notice.email_error = ''
        notice.save(update_fields=['email_status', 'email_attempts', 'email_started_at', 'email_error'])
    try:
        company = notice.entry.order.company
        body = notice.body
        tracking_url = None
        if TRACKING_LINK_MARKER in body:
            # Generate the capability at delivery time; never persist its raw token in the outbox.
            tracking_url = supplier_form_url(notice.entry.order, notice.entry.created_by)
            body = body.replace(TRACKING_LINK_MARKER, tracking_url)
        email = EmailMessage(subject=notice.subject, body=body, from_email=settings.DEFAULT_FROM_EMAIL,
            to=[notice.recipient_email], reply_to=[company.work_email] if company.work_email else None,
            connection=get_connection(timeout=15))
        html_body = escape(body)
        if tracking_url:
            html_body = html_body.replace(escape(tracking_url),
                f'<a href="{escape(tracking_url, quote=True)}">Add tracking / 填写快递单号</a>')
        html_body = html_body.replace('\n', '<br>\n')
        email.attach_alternative(f'<html><body>{html_body}</body></html>', 'text/html')
        if email.send(fail_silently=False) != 1:
            raise smtplib.SMTPRecipientsRefused({notice.recipient_email: (550, b'Not accepted')})
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPAuthenticationError, smtplib.SMTPDataError, ValidationError) as error:
        SupplierDepositEmail.objects.filter(pk=email_id, email_status='sending').update(email_status='failed', email_error=type(error).__name__)
    except Exception as error:
        SupplierDepositEmail.objects.filter(pk=email_id, email_status='sending').update(email_status='uncertain', email_error=type(error).__name__)
    else:
        SupplierDepositEmail.objects.filter(pk=email_id, email_status='sending').update(email_status='sent', email_sent_at=timezone.now(), email_error='')


class DepositEmailRetryView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, email_id):
        from .payment_portal import staff_order
        order = staff_order(request, pk)
        with transaction.atomic():
            notice = SupplierDepositEmail.objects.select_for_update(of=('self',)).filter(pk=email_id, entry__order=order).first()
            if not notice:
                from rest_framework.exceptions import NotFound
                raise NotFound()
            if order.status.code == 'cancelled' or hasattr(notice.entry, 'reversal'):
                raise ValidationError({'detail': 'Order is cancelled or deposit has been returned.'})
            if notice.email_status == 'sent':
                return Response({'email_status': 'sent'})
            if notice.email_status in {'sending', 'cancelled'}:
                raise ValidationError({'detail': 'This message cannot be retried now.'})
            if notice.email_status == 'uncertain' and request.data.get('confirm_resend') is not True:
                raise ValidationError({'detail': 'Delivery is uncertain. Confirm resend to avoid an accidental duplicate.'})
            notice.email_status = 'pending'
            notice.save(update_fields=['email_status'])
        deliver_deposit_email(notice.pk)
        notice.refresh_from_db()
        return Response({'email_status': notice.email_status})
