from django.core.management.base import BaseCommand
from users.models import Company
from core.order_deadlines import sync_company_deadlines
import logging
import time

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Generate order deadline notifications. Run hourly with the server scheduler.'

    def add_arguments(self, parser):
        parser.add_argument('--company', type=int)
        parser.add_argument('--watch', action='store_true', help='Run as a background worker until stopped.')
        parser.add_argument('--interval', type=int, default=300)

    def handle(self, *args, **options):
        try:
            while True:
                companies = Company.objects.all()
                if options['company']: companies = companies.filter(pk=options['company'])
                failed = False
                for company in companies.iterator():
                    try:
                        count = sync_company_deadlines(company)
                        self.stdout.write(f'{company.pk}: {count} active deadline notices')
                        self.stdout.flush()
                    except Exception:
                        failed = True
                        if not options['watch']: raise
                        logger.exception('Deadline check failed for company %s', company.pk)
                if not options['company']:
                    from core.monitoring import record
                    record('Ошибка проверки сроков' if failed else 'Проверка сроков')
                if not options['watch']: break
                time.sleep(max(options['interval'], 30))
        except KeyboardInterrupt:
            pass
