"""Customer settlements in the order currency, independent of fulfilment status."""
import hashlib
import json
import uuid
from decimal import Decimal
from pathlib import Path

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from core.serializers import AuditActorField
from counterparties.models import Counterparty, DepositEntry
from counterparties.resources import log_deposit_change
from supplier_orders.uploads import validate_proforma, MAX_FILE_SIZE
from users.access import user_has_permission
from .models import CustomerOrder, CustomerOrderPayment, CustomerOrderAttachment, CustomerOrderChangeLog


ZERO = Decimal('0.00')


def order_total(order):
    from .serializers import customer_order_items_subtotal
    return (customer_order_items_subtotal(order) * (Decimal('1') - order.discount_pct)).quantize(Decimal('.01'))


def payment_summary(order):
    rows = list(order.payments.all())
    paid = sum((row.amount for row in rows), ZERO)
    original_total = order_total(order)
    compensation = sum((row.adjustment_amount for row in rows), ZERO)
    total = max(ZERO, original_total - compensation)
    currency = rows[0].currency_code if rows else order.company.base_currency_code
    return {'total': str(total), 'original_total':str(original_total), 'compensation_total':str(compensation),
            'paid': str(paid), 'balance': str(max(ZERO, total - paid)),
            'overpayment': str(max(ZERO, paid - total)), 'currency_code': currency,
            'deposit_balance': str(order.customer.deposit_balance(currency, 'customer')) if order.customer_id else '0.00',
            'status': 'paid' if (total > 0 or compensation > 0) and paid >= total else 'partial' if paid > 0 else 'unpaid'}


class PaymentInput(serializers.Serializer):
    action = serializers.ChoiceField(choices=['payment', 'deposit', 'refund', 'to_deposit', 'reverse', 'compensation'])
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal('.01'), required=False)
    method = serializers.ChoiceField(choices=['bank', 'cash', 'deposit'], default='bank')
    payment_date = serializers.DateField(required=False)
    comment = serializers.CharField(max_length=500, allow_blank=True, default='')
    original_id = serializers.IntegerField(min_value=1, required=False)
    request_id = serializers.UUIDField()

    def validate(self, data):
        if data['action'] == 'reverse':
            if not data.get('original_id') or not data['comment'].strip():
                raise ValidationError('Select an operation and specify a reversal reason.')
        elif not data.get('amount'):
            raise ValidationError({'amount': 'Enter an amount.'})
        if data['action'] in {'refund', 'to_deposit', 'compensation'} and not data['comment'].strip():
            raise ValidationError({'comment': 'Specify a reason.'})
        if data['action'] in {'payment', 'refund'} and data['method'] == 'deposit':
            raise ValidationError({'method':'Choose cash or bank transfer.'})
        return data


class PaymentSerializer(serializers.ModelSerializer):
    created_by = AuditActorField(read_only=True)
    reversed = serializers.SerializerMethodField()

    class Meta:
        model = CustomerOrderPayment
        fields = ['id', 'kind', 'method', 'amount', 'adjustment_amount', 'order_total_snapshot', 'currency_code', 'payment_date', 'comment', 'created_at', 'created_by', 'reversal_of', 'reversed', 'auto_credit_for']

    def get_reversed(self, obj):
        return hasattr(obj, 'reversal')


def log_payment(order, user, payment):
    CustomerOrderChangeLog.objects.create(customer_order=order, changed_by=user, field_name='customer_payment',
        old_value='', new_value=f'{payment.get_kind_display()}: {payment.amount:.2f} {payment.currency_code}; {payment.comment}')
    CustomerOrder.objects.filter(pk=order.pk).update(updated_by=user, updated_at=timezone.now())


def payment_access(user, manage=False):
    required = ['orders.customer.view', 'pricing.sale.view']
    if manage:
        required.append('orders.customer.manage')
    if not all(user_has_permission(user, code) for code in required):
        raise PermissionDenied()


def prepare_files(request, values):
    files = request.FILES.getlist('files')
    if len(files) > 5 or sum(f.size for f in files) > 5 * MAX_FILE_SIZE:
        raise ValidationError({'files': 'Upload up to 5 files, up to 5 MB each.'})
    if values['action'] in {'payment', 'refund', 'compensation'} and values['method'] == 'bank' and not files:
        raise ValidationError({'files': 'Attach a bank payment document.'})
    result = []
    for upload in files:
        if Path(upload.name).suffix.lower() not in {'.pdf', '.png', '.jpg', '.jpeg'}:
            raise ValidationError({'files': 'Use PDF, PNG or JPEG, up to 5 MB.'})
        result.append(validate_proforma(upload))
    return result


@transaction.atomic
def record_payment(order_id, user, values, files):
    # Serialise all order settlements and customer deposit changes.
    order = CustomerOrder.objects.select_for_update(of=('self',)).select_related('company', 'status').get(pk=order_id, company_id=user.company_id)
    if not order.customer_id:
        raise ValidationError('Select a customer.')
    customer = Counterparty.objects.select_for_update().get(pk=order.customer_id, company_id=user.company_id)
    order.customer = customer
    digest_files = []
    for f in files:
        digest_files.append([f.name, hashlib.sha256(f.read()).hexdigest()])
        f.seek(0)
    signature = hashlib.sha256(json.dumps([values, digest_files], sort_keys=True, default=str).encode()).hexdigest()
    existing = order.payments.filter(request_id=values['request_id']).first()
    if existing:
        if existing.request_signature != signature:
            raise ValidationError('Request already used with different data.')
        return existing
    if customer.deposit_entries.filter(request_id=values['request_id']).exists():
        raise ValidationError('Request already used with different data.')
    currency = order.company.base_currency_code
    if not currency or order.payments.exclude(currency_code=currency).exists():
        raise ValidationError('The order payment currency must match the company currency.')
    kind = 'reversal' if values['action'] == 'reverse' else values['action']
    if order.status.code == 'cancelled' and kind in {'payment', 'deposit'}:
        raise ValidationError('Restore the order before adding a payment.')
    summary = payment_summary(order)
    paid = Decimal(summary['paid'])
    amount = values.get('amount', ZERO)
    method = values['method'] if kind in {'payment', 'refund', 'compensation'} else 'deposit'
    adjustment = ZERO
    original = None
    entry = None
    if kind == 'reversal':
        original = order.payments.select_related('deposit_entry').filter(pk=values['original_id']).first()
        if not original or original.kind in {'reversal', 'reverse'} or hasattr(original, 'reversal'):
            raise ValidationError('This operation cannot be reversed.')
        automatic = order.payments.filter(auto_credit_for=original, reversal__isnull=True).first()
        if automatic:
            reversal_values = {'action':'reverse', 'method':'bank', 'original_id':automatic.pk,
                'request_id':uuid.uuid5(values['request_id'], 'reverse-auto-credit'), 'comment':values['comment']}
            if 'payment_date' in values:
                reversal_values['payment_date'] = values['payment_date']
            record_payment(order.pk, user, reversal_values, [])
            paid = Decimal(payment_summary(order)['paid'])
        amount, method = -original.amount, original.method
        adjustment = -original.adjustment_amount
        if paid + amount < 0:
            raise ValidationError('Reverse related refunds or deposit transfers first.')
        if method in {'bank', 'cash'} and not original.adjustment_amount:
            cash = order.payments.filter(method__in=['bank', 'cash'], adjustment_amount=ZERO).aggregate(total=Sum('amount'))['total'] or ZERO
            if cash + amount < 0:
                raise ValidationError('Reverse related refunds or deposit transfers first.')
        if original.deposit_entry_id:
            old_balance = customer.deposit_balance(currency, 'customer')
            if old_balance - original.deposit_entry.amount < 0:
                raise ValidationError('The deposit has already been used. Return it first.')
            entry = DepositEntry.objects.create(counterparty=customer, customer_order=order, account='customer',
                currency_code=currency, amount=-original.deposit_entry.amount, purpose='reversal',
                reversal_of=original.deposit_entry, comment=values['comment'], request_id=values['request_id'], created_by=user)
            log_deposit_change(customer, user, currency, 'customer', old_balance)
    elif kind == 'deposit':
        old_balance = customer.deposit_balance(currency, 'customer')
        if amount > old_balance or amount > Decimal(summary['balance']):
            raise ValidationError('The amount exceeds the deposit or order balance.')
        entry = DepositEntry.objects.create(counterparty=customer, customer_order=order, account='customer',
            currency_code=currency, amount=-amount, purpose='payment', comment=values['comment'] or f'Order №{order.order_number}',
            request_id=values['request_id'], created_by=user)
        log_deposit_change(customer, user, currency, 'customer', old_balance)
    elif kind == 'compensation':
        if amount > paid or amount > Decimal(summary['total']):
            raise ValidationError('Compensation cannot exceed the paid amount or the remaining order value.')
        adjustment = amount
        if method == 'deposit':
            old_balance = customer.deposit_balance(currency, 'customer')
            entry = DepositEntry.objects.create(counterparty=customer, customer_order=order, account='customer',
                currency_code=currency, amount=amount, purpose='compensation', comment=values['comment'],
                request_id=values['request_id'], created_by=user)
            log_deposit_change(customer, user, currency, 'customer', old_balance)
        amount = -amount
    elif kind in {'refund', 'to_deposit'}:
        if amount > paid:
            raise ValidationError('The amount exceeds the paid order amount.')
        if kind == 'refund':
            cash = order.payments.filter(method__in=['cash', 'bank'], adjustment_amount=ZERO).aggregate(total=Sum('amount'))['total'] or ZERO
            if amount > cash:
                raise ValidationError('Return the deposit by reversing its original operation.')
        else:
            old_balance = customer.deposit_balance(currency, 'customer')
            entry = DepositEntry.objects.create(counterparty=customer, customer_order=order, account='customer',
                currency_code=currency, amount=amount, purpose='refund', comment=values['comment'],
                request_id=values['request_id'], created_by=user)
            log_deposit_change(customer, user, currency, 'customer', old_balance)
        amount = -amount
    payment = CustomerOrderPayment.objects.create(order=order, kind=kind, method=method, amount=amount,
        adjustment_amount=adjustment, order_total_snapshot=Decimal(summary['original_total']),
        currency_code=currency, payment_date=values.get('payment_date') or timezone.localdate(), comment=values['comment'],
        request_id=values['request_id'], request_signature=signature, reversal_of=original, deposit_entry=entry, created_by=user)
    stored = []
    try:
        for f in files:
            att = CustomerOrderAttachment(order=order, payment=payment, category='payment', original_name=f.name,
                currency_code=currency, document_amount=amount)
            att.private_file.save(f.name, f, save=False)
            stored.append(att)
            att.save()
        log_payment(order, user, payment)
        if kind == 'payment':
            # Only newly received excess is allocated: an explicit opt-out for
            # earlier money must survive retries and unrelated later payments.
            extra = max(ZERO, paid + amount - Decimal(summary['total'])) - Decimal(summary['overpayment'])
            if extra > 0:
                credit_values = {'action':'to_deposit', 'method':'bank', 'amount':extra,
                    'request_id':uuid.uuid5(values['request_id'], 'auto-overpayment'),
                    'comment':f'Overpayment on order №{order.order_number}', 'payment_date':payment.payment_date}
                credit = record_payment(order.pk, user, credit_values, [])
                credit.auto_credit_for = payment
                credit.save(update_fields=['auto_credit_for'])
    except Exception:
        for att in stored:
            att.private_file.delete(save=False)
        raise
    return payment


class CustomerPaymentsMixin:
    @action(detail=True, methods=['get', 'post'])
    def payments(self, request, pk=None):
        payment_access(request.user, request.method == 'POST')
        order = self.get_object()
        if request.method == 'POST':
            serializer = PaymentInput(data=request.data)
            serializer.is_valid(raise_exception=True)
            values = serializer.validated_data
            files = prepare_files(request, values)
            record_payment(order.pk, request.user, values, files)
            order.refresh_from_db()
        return Response({'summary': payment_summary(order),
            'operations': PaymentSerializer(order.payments.select_related('created_by', 'reversal'), many=True).data})
