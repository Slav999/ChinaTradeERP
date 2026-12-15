"""List projection of the existing cash/deposit settlement rules, without per-row queries."""
from decimal import Decimal
from django.db.models import Case, DecimalField, Exists, ExpressionWrapper, F, OuterRef, Q, Subquery, Sum, Value, When, BooleanField
from django.db.models.functions import Coalesce, Greatest
from counterparties.models import DepositEntry
from .models import SupplierOrderItem, SupplierPaymentReceipt, SupplierPaymentRequest


def with_payment_balance(queryset):
    money = DecimalField(max_digits=20, decimal_places=4)
    zero = Value(Decimal('0'), output_field=money)
    def summed(qs, expression):
        return Coalesce(Subquery(qs.order_by().values('order_id').annotate(total=Sum(expression)).values('total')[:1], output_field=money), zero)
    latest_receipt = SupplierPaymentReceipt.objects.filter(payment_request_id=OuterRef('pk')).order_by('-uploaded_at','-pk').values('amount_cny')[:1]
    payments = SupplierPaymentRequest.objects.filter(order_id=OuterRef('pk'), completed_at__isnull=False)
    cash = Coalesce(Subquery(latest_receipt, output_field=money), F('amount_cny'), output_field=money)
    credits = DepositEntry.objects.filter(order_id=OuterRef('pk'), amount__lt=0, currency_code=OuterRef('currency_code'), account='supplier', reversal__isnull=True)
    items = SupplierOrderItem.objects.filter(order_id=OuterRef('pk'))
    fallback_price = Case(When(order__currency_code='CNY', then=F('product__purchase_price')),
        default=F('product__purchase_price') * F('order__cny_to_local_rate'), output_field=money)
    line = ExpressionWrapper(F('quantity') * Coalesce('unit_price_cny', fallback_price, zero), output_field=money)
    queryset = queryset.annotate(
        _order_amount=Coalesce('amount_cny', summed(items,line), output_field=money),
        _cash_paid=summed(payments,cash), _credit_paid=-summed(credits,F('amount')),
        _advance_cash=summed(payments.filter(purpose='prepayment'),cash),
        _advance_credit=-summed(credits.filter(purpose='prepayment'),F('amount')),
        _advance_receipt=Exists(payments.filter(purpose='prepayment')),
        _deposit_refunded=Exists(DepositEntry.objects.filter(order_id=OuterRef('pk'),purpose='refund')))
    queryset = queryset.annotate(_advance_paid=F('_advance_cash')+F('_advance_credit'),
        balance_to_pay_cny=Greatest(F('_order_amount')-F('_cash_paid')-F('_credit_paid'),zero),
        _advance_expected=Coalesce('prepayment_amount_cny',zero,output_field=money))
    return queryset.annotate(has_received_prepayment=Case(
        When(Q(_deposit_refunded=True)&Q(_advance_paid__gt=0)&Q(_advance_paid__gte=F('_advance_expected')),then=Value(True)),
        When(Q(_deposit_refunded=False)&(Q(_advance_receipt=True)|(Q(_advance_credit__gt=0)&Q(_advance_credit__gte=F('_advance_expected')))),then=Value(True)),
        default=Value(False),output_field=BooleanField()))
