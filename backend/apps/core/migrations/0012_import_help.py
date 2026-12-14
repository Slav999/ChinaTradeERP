from django.db import migrations


def update(apps, schema_editor):
    article = apps.get_model('core','KnowledgeArticle').objects.using(schema_editor.connection.alias).filter(slug='start').first()
    if not article:
        return
    for field, (old, new) in zip(('body','body_en'), [('Кнопки импорта пока открывают выбор файла; загрузка данных в систему недоступна.', 'Для импорта скачайте шаблон XLSX в нужном разделе, заполните его и нажмите «Проверить», затем «Импортировать».'), ('Import buttons currently open a file picker; importing data into the system is unavailable.', 'Download the XLSX template in the section, fill it in, choose “Validate”, then “Import”.')]):
        setattr(article, field, getattr(article,field).replace(old,new))
        if article.published:
            article.published[field] = article.published[field].replace(old,new)
    article.save()


class Migration(migrations.Migration):
    dependencies = [('core','0011_import_references')]
    operations = [migrations.RunPython(update, migrations.RunPython.noop)]
