from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('products', '0025_alter_companysettings_margin_pct_and_more')]
    operations = [
        migrations.AlterField(model_name='companysettings', name='cny_to_local_rate', field=models.DecimalField(max_digits=18, decimal_places=6, default=Decimal('1.00'), verbose_name='CNY → Local Rate', help_text='Local currency units per 1 CNY')),
        migrations.AlterField(model_name='companysettings', name='usd_to_local_rate', field=models.DecimalField(max_digits=18, decimal_places=6, default=Decimal('1.00'), verbose_name='USD → Local Rate', help_text='Local currency units per 1 USD')),
    ]
