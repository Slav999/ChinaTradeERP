from datetime import timedelta
from shutil import disk_usage

from django.conf import settings
from django.core.mail import get_connection
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone

from core.models import PlatformEvent
from core.monitoring import record


class Command(BaseCommand):
    help = 'Check database, storage, recent errors and optional SMTP and backup freshness.'

    def add_arguments(self, parser):
        parser.add_argument('--storage', action='store_true')
        parser.add_argument('--smtp', action='store_true')
        parser.add_argument('--backup', action='store_true')
        parser.add_argument('--min-gb', type=float, default=2)

    def handle(self, smtp, backup, min_gb, **options):
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
        issues = []
        if options['storage']:
            from core.usage import file_bytes
            record('Размер файлов', detail=str(file_bytes()))
        if disk_usage(settings.BASE_DIR).free < min_gb * 1024**3:
            issues.append('disk')
        now = timezone.now()
        if PlatformEvent.objects.filter(kind='Ошибка сервера', created__gte=now-timedelta(minutes=5)).exists():
            issues.append('server')
        if backup and not PlatformEvent.objects.filter(
                kind='Зашифрованная копия', created__gte=now-timedelta(hours=26)).exists():
            issues.append('backup')
        if smtp:
            try:
                with get_connection(timeout=8) as mail:
                    if not getattr(mail, 'connection', None):
                        issues.append('smtp')
            except Exception:
                issues.append('smtp')
        if issues:
            record('Ошибка проверки', detail=', '.join(issues))
            raise CommandError(', '.join(issues))
        record('Проверка платформы')
        self.stdout.write('OK')
