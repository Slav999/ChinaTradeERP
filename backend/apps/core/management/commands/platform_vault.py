import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from core.monitoring import record


class Command(BaseCommand):
    help = 'Create an encrypted restic snapshot or check and extract the latest tagged snapshot.'

    def add_arguments(self, parser):
        parser.add_argument('--docker')
        parser.add_argument('--verify-only', action='store_true')

    def handle(self, docker, verify_only, **options):
        if not all(os.getenv(k) for k in ('RESTIC_REPOSITORY', 'RESTIC_PASSWORD_FILE')):
            raise CommandError('Set RESTIC_REPOSITORY and RESTIC_PASSWORD_FILE first.')
        with TemporaryDirectory() as directory:
            target = Path(directory) / 'erp'
            if verify_only:
                subprocess.run(['restic', 'check'], check=True)
                subprocess.run(['restic', 'restore', 'latest', '--tag', 'chinatrade',
                                '--target', directory], check=True)
            call_command('platform_backup', target, docker=docker, verify_only=verify_only,
                         stdout=self.stdout)
            if not verify_only:
                subprocess.run(['restic', 'backup', 'erp', '--tag', 'chinatrade'],
                               cwd=directory, check=True)
            record('Проверка хранилища' if verify_only else 'Зашифрованная копия')
