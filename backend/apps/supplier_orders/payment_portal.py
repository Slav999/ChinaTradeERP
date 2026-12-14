import base64
import hashlib
import io
import re
import secrets
from datetime import timedelta

from django.core.files.base import ContentFile
from django.core.validators import validate_email
from django.db import transaction
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from users.access import user_has_permission
from warehouse.services import sync_supplier_order
from warehouse.stock_control import company_local_date, company_stock_settings
from .models import (SupplierOrder, SupplierOrderAttachment, SupplierOrderChangeLog, SupplierOrderStatus,
                     SupplierPaymentRequest, SupplierPaymentReceipt, SupplierPaymentNotice)
from .payment_cards import build_payment_card, payment_amount, payment_qr_bytes
from .payment_email import deliver_payment_receipt
from .payment_plan import stage_amount, stage_completed, deposit_used, deposit_was_refunded, deposit_at_payment
from .supplier_portal import (SupplierPortalView, PortalIPThrottle, PortalWriteThrottle,
                             order_is_closed, procurement_recipients, token_hash)
from .uploads import validate_payment_receipt


PAYMENT_PERMISSIONS = ('orders.supplier.view', 'orders.supplier.manage', 'pricing.purchase.view', 'pricing.purchase.manage')


def payment_token(payment):
    digest = salted_hmac('supplier-payment-link-v1',
        f'{payment.pk}:{payment.order_id}:{payment.created_at.isoformat()}', algorithm='sha256').digest()
    return base64.urlsafe_b64encode(digest).decode('ascii').rstrip('=')


def staff_order(request, pk, lock=False):
    if not all(user_has_permission(request.user, permission) for permission in PAYMENT_PERMISSIONS):
        raise PermissionDenied()
    orders = SupplierOrder.objects.filter(company=request.user.company).select_related('supplier', 'status', 'company')
    if lock:
        orders = orders.select_for_update(of=('self',))
    return get_object_or_404(orders, pk=pk)


def ensure_payment_open(order):
    if order_is_closed(order) or order.status.code in {'in_transit', 'departed_china', 'shipped'}:
        raise ValidationError({'detail': 'Payment access is unavailable for this order status.'})


def payment_matches(payment, order, qr_hash=None, ignore_amount=False):
    try:
        amount = stage_amount(order,payment.purpose,payment)
    except ValidationError:
        return False
    if (not ignore_amount and payment.amount_cny != amount) or payment.supplier_id_snapshot != order.supplier_id:
        return False
    if payment.supplier_name != order.supplier.name or payment.recipient_email != order.supplier.email:
        return False
    current_hash = qr_hash or hashlib.sha256(payment_qr_bytes(order)).hexdigest()
    return constant_time_compare(payment.qr_hash, current_hash)


@transaction.atomic
def prepare_payment(request, pk):
    order = staff_order(request, pk, lock=True)
    ensure_payment_open(order)
    total = payment_amount(order)
    if not total.is_finite() or total <= 0:
        raise ValidationError({'detail': 'Enter a positive order amount before preparing payment.'})
    current=order.payment_requests.filter(revoked_at__isnull=True).order_by('-created_at','-pk').first()
    default_purpose=current.purpose if current else 'prepayment' if order.prepayment_amount_cny else 'full'
    if order.prepayment_amount_cny and default_purpose=='full':
        default_purpose='prepayment'
    if not order.prepayment_amount_cny:
        default_purpose='full'
    purpose=serializers.ChoiceField(choices=['full','prepayment','balance']).run_validation(request.data.get('purpose',default_purpose))
    amount=stage_amount(order,purpose)
    if stage_completed(order, purpose) and not order.payment_requests.filter(purpose=purpose, completed_at__isnull=False).exists():
        raise ValidationError({'detail': 'This payment stage is fully covered by deposit.'})
    if not order.supplier.email:
        raise ValidationError({'detail': 'Set the supplier email before preparing payment.'})
    try:
        validate_email(order.supplier.email)
    except Exception:
        raise ValidationError({'detail': 'Set a valid supplier email before preparing payment.'}) from None
    qr = payment_qr_bytes(order)
    digest = hashlib.sha256(qr).hexdigest()
    active = order.payment_requests.filter(revoked_at__isnull=True,purpose=purpose).order_by('-created_at','-pk').first()
    if active and (not active.completed_at or not deposit_was_refunded(order) or stage_completed(order,purpose)) and payment_matches(active, order, digest, ignore_amount=bool(active.completed_at)):
        return active
    if amount <= 0:
        raise ValidationError({'detail': 'This payment stage is already settled.'})
    png = build_payment_card(order.order_number, order.supplier.name, amount, qr, purpose=purpose,
        deposit_cny=deposit_used(order,purpose), order_total_cny=total, currency_code=order.currency_code)
    order.payment_requests.filter(revoked_at__isnull=True,purpose=purpose).update(revoked_at=timezone.now())
    payment = SupplierPaymentRequest.objects.create(order=order, created_by=request.user,
        token_hash=secrets.token_hex(32), order_number=order.order_number, amount_cny=amount, purpose=purpose,
        supplier_name=order.supplier.name, supplier_id_snapshot=order.supplier_id,
        recipient_email=order.supplier.email, qr_hash=digest)
    try:
        payment.qr_image.save('qr.png', ContentFile(qr), save=False)
        payment.card_image.save('payment.png', ContentFile(png), save=False)
        payment.token_hash = token_hash(payment_token(payment))
        payment.save(update_fields=['qr_image', 'card_image', 'token_hash'])
    except Exception:
        for field in (payment.qr_image, payment.card_image):
            if field:
                field.delete(save=False)
        raise
    return payment


class PaymentLinkView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        payment = prepare_payment(request, pk)
        response = Response({'fragment': f'token={payment_token(payment)}', 'payment_id': payment.pk, 'purpose':payment.purpose,
            'card_url': f'/api/supplier-order/{pk}/payment-card/{payment.pk}/'})
        response['Cache-Control'] = 'private, no-store'
        return response

    @transaction.atomic
    def delete(self, request, pk):
        order = staff_order(request, pk, lock=True)
        order.payment_requests.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())
        return Response(status=204)


class PaymentCardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk, payment_id):
        order = staff_order(request, pk)
        payment = get_object_or_404(SupplierPaymentRequest, pk=payment_id, order=order)
        response = FileResponse(io.BytesIO(current_payment_card(payment)), as_attachment=True,
            filename=f'payment_order_{payment.order_number}.png', content_type='image/png')
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response


def current_payment_card(payment):
    # Use the current layout for existing links, keeping the original payment data/QR.
    with payment.qr_image.open('rb') as source:
        amount = stage_amount(payment.order,payment.purpose,payment) if payment.completed_at else payment.amount_cny
        return build_payment_card(payment.order_number, payment.supplier_name, amount, source.read(),purpose=payment.purpose,
            deposit_cny=deposit_at_payment(payment), order_total_cny=payment_amount(payment.order), currency_code=payment.order.currency_code)


class PaymentIPThrottle(PortalIPThrottle):
    scope = 'payment_portal_ip'


class PaymentWriteThrottle(PortalWriteThrottle):
    scope = 'payment_portal_write'


class PaymentPortalView(SupplierPortalView):
    upload_max_files = 5
    upload_max_total = 15 * 1024 * 1024
    parser_classes = [MultiPartParser]
    throttle_classes = [PaymentIPThrottle, PaymentWriteThrottle]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method == 'POST':
            request._request.upload_handlers[0].error_field = 'receipt'

    def resolve_payment(self, request, lock=False):
        match = re.fullmatch(r'Payment ([A-Za-z0-9_-]{43})', request.META.get('HTTP_AUTHORIZATION', ''))
        if not match:
            raise NotFound('This payment link is unavailable.')
        payment = SupplierPaymentRequest.objects.filter(token_hash=token_hash(match.group(1)), revoked_at__isnull=True).first()
        if not payment:
            raise NotFound('This payment link is unavailable.')
        orders = SupplierOrder.objects.select_related('supplier', 'status', 'company')
        if lock:
            orders = orders.select_for_update(of=('self',))
        order = get_object_or_404(orders, pk=payment.order_id)
        payments = SupplierPaymentRequest.objects
        if lock:
            payments = payments.select_for_update()
        payment = payments.filter(pk=payment.pk, revoked_at__isnull=True).first()
        if not payment or order_is_closed(order):
            raise NotFound('This payment link is unavailable.')
        from core.plans import check_link
        check_link(order.company_id)
        payment.order = order
        if order.status.code in {'shipped', 'in_transit', 'departed_china'} or not payment_matches(payment, order, ignore_amount=bool(payment.completed_at)):
            raise NotFound('This payment request has changed. Please contact the manager.')
        return payment

    def get(self, request):
        payment = self.resolve_payment(request)
        return Response({'order_number': payment.order_number,
            'currency_code': payment.order.currency_code, 'amount_cny': str(stage_amount(payment.order,payment.purpose,payment) if payment.completed_at else payment.amount_cny),
            'purpose':payment.purpose, 'completed': payment.completed_at is not None})

    def post(self, request):
        payment = self.resolve_payment(request)
        if set(request.data) - {'receipt', 'request_id'} or set(request.FILES) != {'receipt'}:
            raise ValidationError({'receipt': 'Upload payment confirmation files.'})
        request_id = serializers.UUIDField().run_validation(request.data.get('request_id'))
        if payment.receipts.filter(request_id=request_id).exists():
            return Response({'received': True})
        uploads = request.FILES.getlist('receipt')
        if not 1 <= len(uploads) <= self.upload_max_files or sum(upload.size for upload in uploads) > self.upload_max_total:
            raise ValidationError({'receipt': 'Use up to 5 files, 5 MB each and 15 MB total.'})
        documents = [validate_payment_receipt(upload) for upload in uploads]
        stored_files = []
        try:
            with transaction.atomic():
                payment = self.resolve_payment(request, lock=True)
                if payment.receipts.filter(request_id=request_id).exists():
                    return Response({'received': True})
                order = payment.order
                first_receipt = not SupplierPaymentReceipt.objects.filter(payment_request__order=order).exists()
                first_stage = not SupplierPaymentReceipt.objects.filter(payment_request__order=order,payment_request__purpose=payment.purpose).exists()
                if order.attachments.filter(source='payment').count() + len(documents) > 50:
                    raise ValidationError({'receipt': 'Upload limit reached. Contact the manager.'})
                target_code='in_production' if payment.purpose=='prepayment' else 'awaiting_shipment'
                ready = SupplierOrderStatus.objects.filter(company=order.company, code=target_code,is_retired=False).first()
                if not ready:
                    raise ValidationError({'detail': 'The awaiting-shipment status is not configured. Contact the manager.'})
                for document in documents:
                    stored = SupplierOrderAttachment(order=order, file='', source='payment', original_name=document.name)
                    stored_files.append(stored)
                    stored.private_file.save(document.name, document, save=False)
                    stored.save()
                receipt = SupplierPaymentReceipt.objects.create(payment_request=payment, attachment=stored_files[0], request_id=request_id,
                    amount_cny=stage_amount(order,payment.purpose,payment),order_total_cny=payment_amount(order))
                receipt.additional_attachments.set(stored_files[1:])
                old_status, old_date = order.status_id, order.payment_date
                old_advance_date=order.prepayment_date
                if (payment.purpose=='full' and first_receipt) or (payment.purpose!='full' and first_stage) or (deposit_was_refunded(order) and not payment.completed_at):
                    order.status = ready
                today=company_local_date(company_stock_settings(order.company))
                if payment.purpose=='prepayment':
                    order.prepayment_date=old_advance_date or today
                else:
                    order.payment_date = old_date or today
                order.updated_by = None
                order.save(update_fields=['status', 'payment_date', 'prepayment_date','updated_at', 'updated_by'])
                for field, old, new in [('status_id', old_status, order.status_id), ('payment_date', old_date, order.payment_date),
                                        ('prepayment_date',old_advance_date,order.prepayment_date),
                                        ('payment_receipt', '', ', '.join(stored.original_name for stored in stored_files))]:
                    if old != new:
                        SupplierOrderChangeLog.objects.create(supplier_order=order, field_name=field,
                            old_value=str(old or ''), new_value=str(new), changed_by=None, external_source=True, external_kind='payment')
                if not payment.completed_at:
                    payment.completed_at = timezone.now()
                    payment.save(update_fields=['completed_at'])
                sync_supplier_order(order, None)
                recipients = procurement_recipients(order.company_id, (order.responsible_id, order.created_by_id, payment.created_by_id),
                    required_permissions=('orders.supplier.view', 'orders.supplier.manage', 'pricing.purchase.view'))
                SupplierPaymentNotice.objects.bulk_create([SupplierPaymentNotice(receipt=receipt, user_id=user_id) for user_id in recipients])
                transaction.on_commit(lambda: deliver_payment_receipt(receipt.pk), robust=True)
        except Exception:
            for stored in stored_files:
                if stored.private_file:
                    stored.private_file.delete(save=False)
            raise
        return Response({'received': True}, status=201)


class PublicPaymentCardView(PaymentPortalView):
    http_method_names = ['get', 'head', 'options']

    def get(self, request):
        payment = self.resolve_payment(request)
        data = current_payment_card(payment)
        return HttpResponse(data, content_type='image/png', headers={
            'Content-Disposition': f'inline; filename="payment_{payment.pk}.png"'})


class PaymentEmailRetryView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, receipt_id):
        order = staff_order(request, pk)
        if order.status.code == 'cancelled':
            raise ValidationError({'detail': 'Payment access is unavailable for this order status.'})
        receipt = get_object_or_404(SupplierPaymentReceipt, pk=receipt_id, payment_request__order=order)
        with transaction.atomic():
            receipt = SupplierPaymentReceipt.objects.select_for_update().get(pk=receipt.pk)
            if receipt.email_status == 'sent':
                return Response({'sent': True})
            if receipt.email_status == 'sending':
                if not receipt.email_started_at or receipt.email_started_at > timezone.now() - timedelta(minutes=5):
                    raise ValidationError({'detail': 'The payment email is being sent.'})
                if request.data.get('confirm_resend') is not True:
                    raise ValidationError({'detail': 'Check delivery before confirming a resend.'})
            if receipt.email_status == 'uncertain' and request.data.get('confirm_resend') is not True:
                raise ValidationError({'detail': 'Check delivery before confirming a resend.'})
            payment = receipt.payment_request
            if payment.supplier_id_snapshot != order.supplier_id:
                raise ValidationError({'detail': 'The order supplier has changed. Review the payment before resending.'})
            try:
                validate_email(order.supplier.email)
            except Exception:
                raise ValidationError({'detail': 'Set a valid supplier email before preparing payment.'}) from None
            # A manager may fix a mistyped address and explicitly retry the failed letter.
            if payment.recipient_email != order.supplier.email:
                payment.recipient_email = order.supplier.email
                payment.save(update_fields=['recipient_email'])
            receipt.email_status = 'pending'
            receipt.save(update_fields=['email_status'])
        deliver_payment_receipt(receipt.pk)
        receipt.refresh_from_db()
        return Response({'email_status': receipt.email_status})
