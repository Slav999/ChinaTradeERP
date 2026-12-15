"""Write a new private backup and parse the entire dump without modifying any database."""
import os
from pathlib import Path
import subprocess
from zipfile import ZipFile

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.monitoring import record


class Command(BaseCommand):
    help = 'Backup PostgreSQL and local media to a new directory, or verify an existing backup.'

    def add_arguments(self, parser):
        parser.add_argument('directory', type=Path)
        parser.add_argument('--verify-only', action='store_true')
        parser.add_argument('--docker', help='PostgreSQL container name, e.g. china_trade_postgres')

    def handle(self, directory, verify_only, docker, **options):
        directory = directory.resolve()
        if directory.is_relative_to(settings.BASE_DIR.parent.resolve()):
            raise CommandError('Select a private location outside the project.')
        db = settings.DATABASES['default']
        env = os.environ.copy()
        prefix = []
        if docker:
            if docker.startswith('-'):
                raise CommandError('Invalid container name')
            prefix = ['docker', 'exec', '-i', docker]
        else:
            env.update(PGPASSWORD=str(db['PASSWORD']), PGHOST=str(db['HOST']), PGPORT=str(db['PORT']))
        dump = directory / 'database.dump'
        files = directory / 'files.zip'
        if not verify_only:
            directory.mkdir(mode=0o700, exist_ok=False)
            with dump.open('xb') as fh:
                subprocess.run(prefix + ['pg_dump', '-Fc', '--no-password', '-U', db['USER'], '-d', db['NAME']],
                               env=env, stdout=fh, check=True)
            roots = [Path(settings.MEDIA_ROOT), settings.BASE_DIR / 'private_chat_files',
                     settings.BASE_DIR / 'private_supplier_files']
            with ZipFile(files, 'x') as archive:
                for root in roots:
                    if root.is_symlink():
                        raise CommandError('Verify storage paths. Symlinked root detected.')
                    root = root.resolve()
                    for path in root.rglob('*'):
                        if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root):
                            archive.write(path, path.relative_to(root.parent))
        with dump.open('rb') as fh:
            subprocess.run(prefix + ['pg_restore', '--file=-'], stdin=fh, stdout=subprocess.DEVNULL,
                           env=env, check=True)
        with ZipFile(files) as archive:
            if archive.testzip() is not None:
                raise CommandError('File archive integrity check failed.')
        record('Проверка архива' if verify_only else 'Резервная копия')
        self.stdout.write('Archive verified. Test restore separately on an isolated host.')
