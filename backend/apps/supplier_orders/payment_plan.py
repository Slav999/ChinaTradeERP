"""Payment stages are explicit: another prepayment screenshot is never the balance."""
from decimal import Decimal
from types import SimpleNamespace
from django.db.models import Sum, Q
from rest_framework.exceptions import ValidationError
from .payment_cards import payment_amount


def received_prepayment(order):
    payment = order.payment_requests.filter(purpose='prepayment',completed_at__isnull=False).order_by('completed_at','pk').first()
    credit = deposit_used(order, 'prepayment')
    if deposit_was_refunded(order):
        paid = cash_paid(order, 'prepayment') + credit
        if paid > 0 and paid >= (order.prepayment_amount_cny or Decimal('0')):
            return SimpleNamespace(amount_cny=paid, supplier_id_snapshot=payment.supplier_id_snapshot if payment else order.supplier_id)
        return None
    if payment:
        return SimpleNamespace(amount_cny=payment.amount_cny + credit, supplier_id_snapshot=payment.supplier_id_snapshot)
    if credit > 0 and credit >= (order.prepayment_amount_cny or Decimal('0')):
        return SimpleNamespace(amount_cny=credit, supplier_id_snapshot=order.supplier_id)


def deposit_used(order, purpose):
    total = order.deposit_entries.filter(purpose=purpose, amount__lt=0, currency_code=order.currency_code, account='supplier', reversal__isnull=True).aggregate(total=Sum('amount'))['total']
    return -(total or Decimal('0'))


def deposit_was_refunded(order):
    return order.deposit_entries.filter(purpose='refund').exists()


def deposit_at_payment(payment):
    entries = payment.order.deposit_entries.filter(purpose=payment.purpose, amount__lt=0,
        currency_code=payment.order.currency_code, account='supplier', created_at__lte=payment.created_at)
    entries = entries.filter(Q(reversal__isnull=True) | Q(reversal__created_at__gt=payment.created_at))
    return -(entries.aggregate(total=Sum('amount'))['total'] or Decimal('0'))


def cash_paid(order, purpose):
    total = Decimal('0')
    for payment in order.payment_requests.filter(purpose=purpose, completed_at__isnull=False):
        receipt = payment.receipts.order_by('-uploaded_at', '-pk').first()
        total += receipt.amount_cny if receipt and receipt.amount_cny is not None else payment.amount_cny
    return total


def settled_amount(order):
    total = Decimal('0')
    for purpose in ('full', 'prepayment', 'balance'):
        total += deposit_used(order, purpose) + cash_paid(order, purpose)
    return total


def stage_completed(order, purpose):
    if purpose == 'prepayment':
        return received_prepayment(order) is not None
    if deposit_was_refunded(order):
        advance = received_prepayment(order) if purpose == 'balance' else None
        due = payment_amount(order) - (advance.amount_cny if advance else Decimal('0'))
        return cash_paid(order, purpose) + deposit_used(order, purpose) >= due
    if order.payment_requests.filter(purpose=purpose, completed_at__isnull=False).exists():
        return True
    total = payment_amount(order)
    advance = received_prepayment(order) if purpose == 'balance' else None
    due = total - (advance.amount_cny if advance else Decimal('0'))
    return deposit_used(order, purpose) > 0 and deposit_used(order, purpose) >= due


def stage_amount(order, purpose, payment=None):
    total = payment_amount(order)
    refunded = deposit_was_refunded(order)
    if refunded and payment and payment.completed_at:
        return payment.amount_cny
    cash = cash_paid(order, purpose) if refunded else Decimal('0')
    if purpose == 'full':
        if order.prepayment_amount_cny:
            raise ValidationError({'detail':'Select prepayment or final payment for this order.'})
        return max(total - deposit_used(order, purpose) - cash, Decimal('0'))
    if purpose == 'prepayment':
        received = received_prepayment(order)
        if received and received.supplier_id_snapshot!=order.supplier_id:
            raise ValidationError({'detail':'The supplier changed after prepayment. Review the payment.'})
        amount = received.amount_cny if received else order.prepayment_amount_cny
        if amount is None or amount <= 0 or (not received and amount >= total):
            raise ValidationError({'detail':'Prepayment must be greater than zero and less than the order total.'})
        return max(amount - deposit_used(order, purpose) - cash, Decimal('0'))
    if purpose == 'balance':
        received = received_prepayment(order)
        if received is None:
            raise ValidationError({'detail':'Upload the prepayment receipt before preparing the final payment.'})
        if received.supplier_id_snapshot!=order.supplier_id:
            raise ValidationError({'detail':'The supplier changed after prepayment. Review the payment.'})
        amount = total - received.amount_cny - deposit_used(order, purpose) - cash
        if amount == 0 and (deposit_used(order, purpose) > 0 or cash > 0):
            return amount
        if amount <= 0:
            raise ValidationError({'detail':'No final payment is due. Review the order total.'})
        return amount
    raise ValidationError({'detail':'Invalid payment purpose.'})


def stage_due(order, purpose):
    try:
        return stage_amount(order, purpose)
    except ValidationError:
        return Decimal('0')


def payment_plan(order):
    advance = received_prepayment(order)
    active = order.payment_requests.filter(revoked_at__isnull=True).order_by('-created_at','-pk').first()
    purpose = active.purpose if active else 'prepayment' if order.prepayment_amount_cny else 'full'
    if order.prepayment_amount_cny and purpose == 'full':
        purpose = 'prepayment'
    from .models import SupplierDepositEmail
    notice = SupplierDepositEmail.objects.filter(entry__order=order).order_by('-pk').first()
    return {'currency_code':order.currency_code, 'active_purpose':purpose, 'prepayment_received':advance is not None,
            'received_prepayment_cny':str(advance.amount_cny) if advance else None,
            'balance_amount_cny':str(max(payment_amount(order)-(advance.amount_cny if advance else Decimal('0'))-deposit_used(order,'balance')-(cash_paid(order,'balance') if deposit_was_refunded(order) else Decimal('0')),Decimal('0'))),
            'stage_due':{p:str(stage_due(order,p)) for p in ('full','prepayment','balance')},
            'cash_received':{p:str(cash_paid(order,p)) for p in ('full','prepayment','balance')},
            'deposit_email':{'id':notice.pk, 'status':notice.email_status, 'recipient':notice.recipient_email} if notice else None,
            'deposit_balance_cny':str(order.supplier.deposit_balance(order.currency_code, 'supplier')),
            'deposit_used':{p:str(deposit_used(order,p)) for p in ('full','prepayment','balance')},
            'completed':{p:stage_completed(order,p) for p in ('full','prepayment','balance')},
            'deposit_refunded':deposit_was_refunded(order)}
