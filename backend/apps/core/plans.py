"""Opt-in subscription controls shared by the app and public portals."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from .models import Subscription, Renewal


def blocked(plan):
    return bool(plan and (plan.suspended or (
        plan.enforce_expiry and plan.until and (timezone.localdate() - plan.until).days > plan.grace)))


def check_link(order_company_id):
    plan = Subscription.objects.filter(company_id=order_company_id, suspend_links=True).first()
    if blocked(plan):
        raise NotFound('This link is unavailable.')


def check_limit(company_id, kind):
    from users.models import Company, CompanyMembership
    from products.models import Product
    plan = Subscription.objects.select_related('tariff').filter(company_id=company_id).first()
    if not plan or not plan.tariff_id:
        return
    limit = getattr(plan.tariff, kind)
    if not limit:
        return
    Company.objects.select_for_update().get(pk=company_id)
    qs = Product.objects.all() if kind == 'products' else CompanyMembership.objects.filter(status='active')
    if qs.filter(company_id=company_id).count() >= limit:
        raise ValidationError('Достигнут лимит тарифа. Обратитесь к владельцу компании.')


@transaction.atomic
def apply_payment(subscription_id, reference, amount, currency, tariff_id):
    """Only for verified payment provider events. Never accept browser payment claims."""
    plan = Subscription.objects.select_for_update().get(pk=subscription_id)
    existing = Renewal.objects.filter(reference=reference).first()
    if existing:
        if (existing.subscription_id, existing.amount, existing.currency) != (plan.pk, amount, currency):
            raise ValueError('Conflicting payment')
        return existing
    if not reference or not plan.tariff_id or plan.tariff_id != tariff_id or (
            plan.tariff.amount != amount or plan.tariff.currency != currency or amount <= 0):
        raise ValueError('Payment does not match tariff')
    yesterday = timezone.localdate() - timedelta(days=1)
    plan.until = max(plan.until or yesterday, yesterday) + timedelta(days=plan.tariff.days)
    plan.trial = False
    plan.access_kind = 'paid'
    plan.save(update_fields=['until', 'trial', 'access_kind', 'updated'])
    return Renewal.objects.create(reference=reference, subscription=plan, amount=amount,
                                  currency=currency, until=plan.until)
