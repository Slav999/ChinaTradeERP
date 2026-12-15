from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('supplier_orders', '0033_supplierorder_currency_code_and_more')]
    operations = [migrations.AlterField(
        model_name='supplierorder', name='cny_to_local_rate',
        field=models.DecimalField(max_digits=18, decimal_places=6, default=Decimal('1.00'), editable=False, verbose_name='CNY to local rate at order creation'),
    )]
