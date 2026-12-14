from django.core.management.base import BaseCommand

from core.event_catalog import expired_events


class Command(BaseCommand):
    help = 'Preview expired platform events. Use --apply for scheduled cleanup.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    def handle(self, apply, **options):
        rows = expired_events()
        if not apply:
            self.stdout.write(f'Would remove {rows.count()} events')
            return
        total = 0
        while ids := list(rows.order_by('pk').values_list('pk', flat=True)[:1000]):
            total += rows.filter(pk__in=ids).delete()[0]
        self.stdout.write(f'Removed {total} expired events')
