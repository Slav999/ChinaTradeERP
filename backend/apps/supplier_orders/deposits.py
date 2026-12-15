import uuid
from decimal import Decimal

from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.utils import timezone
from django.core.validators import validate_email
from django.core.exceptions import ValidationError as DjangoValidationError

from counterparties.models import Counterparty, DepositEntry
from counterparties.resources import require_deposit_access, log_deposit_change
from warehouse.services import sync_supplier_order
from warehouse.stock_control import company_local_date, company_stock_settings
from .models import SupplierOrderChangeLog, SupplierOrderStatus
from .payment_plan import stage_amount, stage_completed, deposit_was_refunded
from .payment_portal import staff_order, ensure_payment_open
from .payment_cards import payment_amount
from .deposit_email import create_deposit_email, deliver_deposit_email


class DepositUseInput(serializers.Serializer):
    purpose = serializers.ChoiceField(choices=['full', 'prepayment', 'balance'])
    amount_cny = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))
    request_id = serializers.UUIDField()


def clear_unsettled_payment_dates(order, user):
    if not deposit_was_refunded(order):
        return
    changed = []
    for field, settled in [('prepayment_date', stage_completed(order, 'prepayment')),
                           ('payment_date', stage_completed(order, 'balance' if order.prepayment_amount_cny else 'full'))]:
        old = getattr(order, field)
        if old and not settled:
            setattr(order, field, None)
            changed.append(field)
            SupplierOrderChangeLog.objects.create(supplier_order=order, field_name=field,
                old_value=str(old), new_value='', changed_by=user)
    if changed:
        order.updated_by = user
        order.save(update_fields=[*changed, 'updated_at', 'updated_by'])


class OrderDepositView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, pk):
        order = staff_order(request, pk, lock=True)
        require_deposit_access(request.user, True)
        ensure_payment_open(order)
        serializer = DepositUseInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        purpose, amount = values['purpose'], values['amount_cny']
        supplier = Counterparty.objects.select_for_update().get(pk=order.supplier_id)
        if not supplier.is_supplier:
            raise ValidationError({'detail': 'Select a supplier.'})
        existing = supplier.deposit_entries.filter(request_id=values['request_id']).first()
        if existing:
            if existing.order_id != order.pk or existing.purpose != purpose or existing.amount != -amount or existing.currency_code != order.currency_code or existing.account != 'supplier':
                raise ValidationError({'detail': 'Request already used with different data.'})
        else:
            try:
                validate_email(supplier.email)
            except DjangoValidationError:
                raise ValidationError({'detail': 'Set a valid supplier email before using the deposit.'}) from None
            if stage_completed(order, purpose):
                raise ValidationError({'detail': 'This payment stage is already settled.'})
            due = stage_amount(order, purpose)
            if amount > due or amount > supplier.deposit_balance(order.currency_code, 'supplier'):
                raise ValidationError({'amount_cny': 'Amount exceeds the deposit balance or the amount due.'})
            if order.amount_cny is None:
                order.amount_cny = payment_amount(order)
                order.updated_by = request.user
                order.save(update_fields=['amount_cny', 'updated_at', 'updated_by'])
                SupplierOrderChangeLog.objects.create(supplier_order=order, field_name='amount_cny',
                    old_value='', new_value=str(order.amount_cny), changed_by=request.user)
            old_balance = supplier.deposit_balance(order.currency_code, 'supplier')
            entry = DepositEntry.objects.create(counterparty=supplier, order=order, purpose=purpose,
                amount=-amount, currency_code=order.currency_code, request_id=values['request_id'], created_by=request.user,
                comment=f'Order #{order.order_number}: {purpose}')
            log_deposit_change(supplier, request.user, order.currency_code, 'supplier', old_balance)
            order.payment_requests.filter(purpose=purpose, completed_at__isnull=True, revoked_at__isnull=True).update(revoked_at=timezone.now())
            SupplierOrderChangeLog.objects.create(supplier_order=order, field_name='deposit_applied',
                old_value='', new_value=f'{purpose}: {order.currency_code} {amount}', changed_by=request.user)
            order.updated_by = request.user
            order.save(update_fields=['updated_at', 'updated_by'])
            if amount == due:
                target_code = 'in_production' if purpose == 'prepayment' else 'awaiting_shipment'
                target = SupplierOrderStatus.objects.filter(company=order.company, code=target_code, is_retired=False).first()
                if not target:
                    raise ValidationError({'detail': 'Payment status is not configured.'})
                date_field = 'prepayment_date' if purpose == 'prepayment' else 'payment_date'
                today = company_local_date(company_stock_settings(order.company))
                for field, value in [('status_id', target.pk), (date_field, getattr(order, date_field) or today)]:
                    old = getattr(order, field)
                    setattr(order, field, value)
                    if old != value:
                        SupplierOrderChangeLog.objects.create(supplier_order=order, field_name=field,
                            old_value=str(old or ''), new_value=str(value), changed_by=request.user)
                order.updated_by = request.user
                order.save(update_fields=['status', date_field, 'updated_at', 'updated_by'])
                sync_supplier_order(order, request.user)
            notice = create_deposit_email(entry, order, supplier.deposit_balance(order.currency_code, 'supplier'))
            transaction.on_commit(lambda: deliver_deposit_email(notice.pk), robust=True)
        from .serializers import SupplierOrderSerializer
        return Response(SupplierOrderSerializer(order, context={'request': request}).data)


class OrderDepositRefundView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, pk):
        order = staff_order(request, pk, lock=True)
        require_deposit_access(request.user, True)
        if order.status.code != 'cancelled':
            raise ValidationError({'detail': 'Cancel the order before returning its deposit.'})
        comment = serializers.CharField(max_length=500).run_validation(request.data.get('comment'))
        supplier = Counterparty.objects.select_for_update().get(pk=order.supplier_id)
        old_balance = supplier.deposit_balance(order.currency_code, 'supplier')
        entries = order.deposit_entries.filter(amount__lt=0, currency_code=order.currency_code, account='supplier', reversal__isnull=True)
        refunded = Decimal('0')
        for entry in entries:
            DepositEntry.objects.create(counterparty=supplier, order=order, purpose='refund',
                amount=-entry.amount, currency_code=entry.currency_code, account=entry.account, request_id=uuid.uuid4(), reversal_of=entry,
                comment=comment, created_by=request.user)
            refunded -= entry.amount
        if refunded:
            log_deposit_change(supplier, request.user, order.currency_code, 'supplier', old_balance)
            SupplierOrderChangeLog.objects.create(supplier_order=order, field_name='deposit_refunded',
                old_value='', new_value=f'{order.currency_code} {refunded}: {comment}', changed_by=request.user)
            clear_unsettled_payment_dates(order, request.user)
        return Response({'refunded_cny': str(refunded), 'balance_cny': str(supplier.deposit_balance(order.currency_code, 'supplier'))})
