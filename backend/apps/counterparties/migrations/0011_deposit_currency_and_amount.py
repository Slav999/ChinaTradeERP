from django.db import migrations, models


def classify_customer_entries(apps, schema_editor):
    Entry = apps.get_model('counterparties', 'DepositEntry')
    Entry.objects.filter(counterparty__is_supplier=False).update(account='customer')


class Migration(migrations.Migration):
    dependencies = [('counterparties', '0010_counterpartydocument_depositentry')]
    operations = [
        migrations.RemoveConstraint(model_name='depositentry', name='deposit_entry_nonzero'),
        migrations.RenameField(model_name='depositentry', old_name='amount_cny', new_name='amount'),
        migrations.AddField(model_name='depositentry', name='currency_code', field=models.CharField(max_length=3, default='CNY')),
        migrations.AddField(model_name='depositentry', name='account', field=models.CharField(max_length=8, default='supplier', choices=[('supplier', 'Supplier'), ('customer', 'Customer')])),
        migrations.RunPython(classify_customer_entries, migrations.RunPython.noop),
        migrations.AddConstraint(model_name='depositentry', constraint=models.CheckConstraint(condition=~models.Q(amount=0), name='deposit_entry_nonzero')),
    ]
