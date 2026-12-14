from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('users', '0017_seed_company_departments')]
    operations = [migrations.AddField(model_name='customuser', name='table_preferences', field=models.JSONField(blank=True, default=dict))]
