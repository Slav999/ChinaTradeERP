DEFAULT_PRODUCT_UNITS = (
    ('pcs', 'Pieces'),
    ('kg', 'Kilograms'),
    ('g', 'Grams'),
    ('m', 'Meters'),
    ('m2', 'Square meters'),
    ('m3', 'Cubic meters'),
    ('box', 'Boxes'),
    ('set', 'Sets'),
)

DEFAULT_PRODUCT_CATEGORIES = (
    ('General', None),
)

DEFAULT_COUNTERPARTY_STATUSES = (
    ('new', 'New', 'Новый', '#6c757d'),
    ('active', 'Active', 'Активный', '#198754'),
    ('blocked', 'Blocked', 'Заблокирован', '#dc3545'),
)

DEFAULT_CUSTOMER_ORDER_STATUSES = (
    ('new', 'New', 'Новый', '#0d6efd'),
    ('in_progress', 'In progress', 'В работе', '#ffc107'),
    ('shipped', 'Shipped', 'Отгружен', '#0dcaf0'),
    ('completed', 'Completed', 'Завершён', '#198754'),
    ('cancelled', 'Cancelled', 'Отменён', '#dc3545'),
)

DEFAULT_SUPPLIER_ORDER_STATUSES = (
    ('awaiting_proforma', 'Awaiting proforma', 'Ждём проформу', '#0d6efd'),
    ('proforma_received', 'Proforma from factory', 'Проформа от фабрики', '#20c997'),
    ('payment_pending', 'Payment pending', 'Заказ на оплате', '#fd7e14'),
    ('in_production', 'In production', 'В производстве', '#ffc107'),
    ('awaiting_shipment', 'Awaiting shipment', 'Отправлен на отгрузку', '#6f42c1'),
    ('shipped', 'Shipped', 'Отгружен', '#0dcaf0'),
    ('departed_china', 'Departed from China', 'Вышел из Китая', '#20c997'),
    ('received', 'Received', 'Получен', '#198754'),
    ('cancelled', 'Cancelled', 'Отменён', '#dc3545'),
)


SUPPLIER_WORKFLOW_ALIASES = {
    'awaiting_proforma': ('Awaiting proforma', 'Waiting for proforma', 'Waiting for Invoice', 'Ждём проформу', 'Ждем проформу', 'Ждём счёт', 'Ждем счет'),
    'proforma_received': ('Proforma from factory', 'Proforma received', 'Проформа от фабрики'),
    'payment_pending': ('Payment pending', 'Awaiting payment', 'Заказ на оплате', 'На оплате'),
}


def ensure_supplier_workflow_statuses(company):
    from django.db.models import Q
    from supplier_orders.models import SupplierOrderStatus
    for code, en, ru, color in DEFAULT_SUPPLIER_ORDER_STATUSES:
        if code not in SUPPLIER_WORKFLOW_ALIASES:
            continue
        if SupplierOrderStatus.objects.filter(company=company, code=code).exists():
            continue
        rows = list(SupplierOrderStatus.objects.filter(company=company).filter(Q(code__isnull=True) | Q(code='')).order_by('pk'))
        aliases = SUPPLIER_WORKFLOW_ALIASES[code]
        status = next((row for alias in aliases for row in rows if row.name.casefold() == alias.casefold()), None)
        if status is None:
            SupplierOrderStatus.objects.create(company=company, code=code, name=en,
                translations={'en': en, 'ru': ru}, is_system=True, color=color)
        else:
            status.code = code
            status.is_system = True
            translations = dict(status.translations or {})
            if not translations.get('en'):
                translations['en'] = en
            if not translations.get('ru'):
                translations['ru'] = ru
            status.translations = translations
            status.save(update_fields=['code', 'is_system', 'translations'])


def ensure_default_company_directories(company, *, starting_values=None):
    from .start_defaults import initial, status_rows
    from decimal import Decimal
    from .departments import seed_departments
    from .models import Department
    from counterparties.models import CounterpartyStatus
    from customer_orders.models import CustomerOrderStatus, ShippingAddress as CustomerShippingAddress
    from products.models import ProductCategory, Unit
    from supplier_orders.models import SupplierOrderStatus, ShippingAddress as SupplierShippingAddress

    values = starting_values or {}
    if 'departments' not in values:
        seed_departments(Department, company.pk)
    else:
        for row in values['departments']:
            Department.objects.create(company=company, name=row['ru'],
                                      translations={'ru':row['ru'], 'en':row['en'] or row['ru']})

    for row in values.get('categories', initial('categories')):
        margin = row.get('margin_pct')
        ProductCategory.objects.get_or_create(company=company, name=row['name'],
            defaults={'margin_pct': None if margin is None else Decimal(margin)/100})
    for row in values.get('units', initial('units')):
        Unit.objects.get_or_create(company=company, name=row['name'])

    for section, model in [('partners', CounterpartyStatus), ('sales', CustomerOrderStatus),
                           ('purchases', SupplierOrderStatus)]:
        if section == 'purchases' and starting_values is None:
            ensure_supplier_workflow_statuses(company)
        for row in status_rows(section, values):
            en = row['en'] or row['ru']
            fields = dict(name=en, translations={'en':en,'ru':row['ru']}, color=row['color'])
            if row.get('code'):
                model.objects.get_or_create(company=company, code=row['code'],
                                            defaults=dict(fields, is_system=True))
            else:
                model.objects.create(company=company, is_system=False, **fields)

    CustomerShippingAddress.objects.get_or_create(company=company)
    SupplierShippingAddress.objects.get_or_create(company=company)


def initialize_company(company_name, business_country, language_code, user=None, *, starting_values=None):
    from .start_defaults import snapshot, settings_for
    if starting_values is None:
        starting_values = snapshot()
    from .models import Company
    from .access import ensure_default_access_structure
    from .company_defaults import company_defaults_for_country
    company_defaults = company_defaults_for_country(business_country)
    company = Company(name=company_name, created_by=user, language_code=language_code)
    company.apply_country_defaults(company_defaults['business_country'])
    company.save()
    roles = ensure_default_access_structure(company)
    ensure_default_company_directories(company, starting_values=starting_values)
    from products.currency import refresh_company_rates
    from products.models import CompanySettings
    settings = CompanySettings.objects.create(
        company=company,
        **settings_for(company.business_country, starting_values),
    )
    refresh_company_rates(company, settings)
    return company, roles
