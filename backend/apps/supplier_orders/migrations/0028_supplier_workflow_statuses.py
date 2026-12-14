from django.db import migrations


WORKFLOW = (
    ('awaiting_proforma', 'Awaiting proforma', 'Ждём проформу', '#0d6efd',
     ('Awaiting proforma', 'Waiting for proforma', 'Waiting for Invoice', 'Ждём проформу', 'Ждем проформу', 'Ждём счёт', 'Ждем счет')),
    ('proforma_received', 'Proforma from factory', 'Проформа от фабрики', '#20c997',
     ('Proforma from factory', 'Proforma received', 'Проформа от фабрики')),
    ('payment_pending', 'Payment pending', 'Заказ на оплате', '#fd7e14',
     ('Payment pending', 'Awaiting payment', 'Заказ на оплате', 'На оплате')),
)


def seed_workflow_statuses(apps, schema_editor):
    Status = apps.get_model('supplier_orders', 'SupplierOrderStatus')
    Company = apps.get_model('users', 'Company')
    for company_id in Company.objects.values_list('pk', flat=True).iterator():
        for code, en, ru, color, aliases in WORKFLOW:
            if Status.objects.filter(company_id=company_id, code=code).exists():
                continue
            rows = [row for row in Status.objects.filter(company_id=company_id).order_by('pk') if not row.code]
            status = next((row for alias in aliases for row in rows if row.name.casefold() == alias.casefold()), None)
            if status is None:
                Status.objects.create(company_id=company_id, code=code, name=en,
                    translations={'en': en, 'ru': ru}, color=color, is_system=True)
                continue
            translations = dict(status.translations or {})
            if not translations.get('en'):
                translations['en'] = en
            if not translations.get('ru'):
                translations['ru'] = ru
            status.code = code
            status.is_system = True
            status.translations = translations
            status.save(update_fields=['code', 'is_system', 'translations'])


class Migration(migrations.Migration):
    dependencies = [('supplier_orders', '0027_suppliersubmission_proforma_status_applied')]
    operations = [migrations.RunPython(seed_workflow_statuses, migrations.RunPython.noop)]
