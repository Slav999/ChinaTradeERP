from django.db import migrations


def seed_statuses(apps, schema_editor):
    Company = apps.get_model('users', 'Company')
    Status = apps.get_model('supplier_orders', 'SupplierOrderStatus')
    for company_id in Company.objects.values_list('pk', flat=True).iterator():
        for code, en, ru, zh, color in [
            ('shipped', 'Shipped', 'Отгружен', '已发货', '#0dcaf0'),
            ('departed_china', 'Departed from China', 'Вышел из Китая', '已离开中国', '#20c997'),
        ]:
            status = Status.objects.filter(company_id=company_id, code=code).first()
            if status is None:
                status = Status.objects.filter(company_id=company_id, name__iexact=en).first()
            if status is None:
                status = Status.objects.filter(company_id=company_id, name=ru).first()
            if status is None:
                status = Status(company_id=company_id, name=en, color=color)
            if status.code and status.code != code:
                continue
            status.code = code
            status.is_system = True
            status.translations = {'en': en, 'ru': ru, 'zh': zh, **(status.translations or {})}
            status.save()


class Migration(migrations.Migration):
    dependencies = [('supplier_orders', '0022_suppliersubmission_amount_changed_after_payment_and_more')]
    operations = [migrations.RunPython(seed_statuses, migrations.RunPython.noop)]
