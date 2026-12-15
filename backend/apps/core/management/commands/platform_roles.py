from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    help = 'Create restricted platform groups without assigning users or modifying existing roles.'

    @transaction.atomic
    def handle(self, **options):
        roles = {
            'Платформа · Поддержка': ['answer_support'],
            'Платформа · Редактор': ['view_knowledgearticle', 'add_knowledgearticle',
                                      'change_knowledgearticle', 'view_articlerevision'],
            'Платформа · Диагностика': ['view_platformevent'],
            'Платформа · Технический доступ': ['diagnose_company', 'view_assistance'],
        }
        for name, codes in roles.items():
            group, created = Group.objects.get_or_create(name=name)
            if created:
                group.permissions.set([Permission.objects.get(content_type__app_label='core', codename=code)
                                       for code in codes])
            self.stdout.write(f'{name} — {"создана" if created else "уже существует"}')
