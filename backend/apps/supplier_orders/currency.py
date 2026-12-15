from decimal import Decimal


def product_purchase_amount(product, order):
    """Product purchase prices remain CNY; order line prices use the frozen purchase currency."""
    price = product.purchase_price or Decimal('0')
    if order.currency_code != 'CNY':
        price *= order.cny_to_local_rate
    return price.quantize(Decimal('0.01'))


def amount_in_cny(amount, order):
    if order.currency_code == 'CNY':
        return amount
    if order.cny_to_local_rate <= 0:
        from rest_framework.exceptions import ValidationError
        raise ValidationError({'detail': 'The saved purchase exchange rate is invalid.'})
    return amount / order.cny_to_local_rate


def validate_local_purchase_rate(company, supplier):
    if supplier.type != 'local':
        return
    from products.models import CompanySettings
    from rest_framework.exceptions import ValidationError
    rate = CompanySettings.objects.filter(company=company).values_list('cny_to_local_rate', flat=True).first()
    if rate is not None and rate <= 0:
        raise ValidationError({'detail': 'Set a positive CNY exchange rate before creating a local purchase.'})
