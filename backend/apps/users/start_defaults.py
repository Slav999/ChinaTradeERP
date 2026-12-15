"""Read a snapshot only when provisioning a new company."""
import os
from datetime import time
from decimal import Decimal

from core.models import PlatformDefaults
from .company_setup import (DEFAULT_PRODUCT_UNITS, DEFAULT_PRODUCT_CATEGORIES,
                            DEFAULT_COUNTERPARTY_STATUSES, DEFAULT_CUSTOMER_ORDER_STATUSES,
                            DEFAULT_SUPPLIER_ORDER_STATUSES)
from .departments import DEFAULT_DEPARTMENTS


STATUS_ROWS = {'partners':DEFAULT_COUNTERPARTY_STATUSES, 'sales':DEFAULT_CUSTOMER_ORDER_STATUSES,
               'purchases':DEFAULT_SUPPLIER_ORDER_STATUSES}


def initial(section):
    if section in STATUS_ROWS:
        return [{'code':code, 'en':en, 'ru':ru, 'color':color}
                for code, en, ru, color in STATUS_ROWS[section]]
    if section == 'departments':
        return [{'ru':ru, 'en':en} for ru, en, _ in DEFAULT_DEPARTMENTS]
    if section == 'units':
        return [{'name':name} for name, _ in DEFAULT_PRODUCT_UNITS]
    if section == 'categories':
        return [{'name':name, 'margin_pct':margin} for name, margin in DEFAULT_PRODUCT_CATEGORIES]
    if section == 'trial':
        value = os.getenv('ERP_REGISTRATION_TRIAL_DAYS', '')
        days = int(value) if value.isdecimal() and len(value) <= 4 and 1 <= int(value) <= 3650 else 0
        return {'public_days':days, 'manual_days':30}
    from products.models import CompanySettings
    if section == 'pricing':
        values = CompanySettings.default_values()
        return {key: (None if key == 'retail_tax_pct' else
                      str(values[key]*100 if key.endswith('_pct') else values[key]))
                for key in ('logistics_cost_per_kg_usd','internal_logistics_pct','retail_tax_pct',
                            'acquiring_pct','packaging_pct','margin_pct')}
    if section == 'stock':
        return {field.name: ('' if field.name == 'stock_timezone' else
                             str(field.default) if field.name == 'stock_notification_time' else field.default)
                for field in CompanySettings._meta.fields if field.name.startswith('stock_')}
    raise KeyError(section)


def snapshot():
    return dict(PlatformDefaults.objects.values_list('section','data'))


def trial_config(values=None):
    if values is None:
        values = snapshot()
    return values.get('trial') or initial('trial')


def settings_for(country, values):
    from products.models import CompanySettings
    result = CompanySettings.default_values(country)
    for key, value in values.get('pricing', {}).items():
        if value is not None:
            result[key] = Decimal(value) / 100 if key.endswith('_pct') else Decimal(value)
    for key, value in values.get('stock', {}).items():
        if key == 'stock_timezone' and not value:
            continue
        result[key] = time.fromisoformat(value) if key == 'stock_notification_time' else value
    return result


def status_rows(section, values):
    configured = values.get(section, [])
    by_code = {item['code']:item for item in configured if item.get('code')}
    for original in initial(section):
        yield by_code.get(original['code'], original)
    yield from (row for row in configured if not row.get('code'))
