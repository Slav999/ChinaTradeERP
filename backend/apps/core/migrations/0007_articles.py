import json
from pathlib import Path

from django.db import migrations


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    articles = apps.get_model('core', 'KnowledgeArticle').objects.using(alias)
    for row in json.loads(Path(__file__).with_name('articles_0007.json').read_text(encoding='utf8')):
        slug = row.pop('slug')
        articles.get_or_create(slug=slug, defaults={**row, 'published': row})
    history = apps.get_model('core', 'SupportMessage').objects.using(alias)
    threads = apps.get_model('core', 'SupportThread').objects.using(alias)
    for company in history.order_by().values_list('company_id', flat=True).distinct():
        last = history.filter(company_id=company).order_by('-id').first()
        threads.get_or_create(company_id=company, defaults={'state': 'waiting' if last.is_reply else 'new'})


class Migration(migrations.Migration):
    dependencies = [('core', '0006_platform')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
