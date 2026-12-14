import os
from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from users.models import Company, CustomUser, Department
from .company_admin import route
from .models import PlatformEvent, SupportMessage
from .usage import tickets_today


@patch.dict(os.environ, {'ERP_ADMIN_DIAGNOSTICS':'0'})
class OverviewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.root = CustomUser.objects.create_user(username='root',email='root@example.test',
                                                    is_staff=True,is_superuser=True)
        self.client.force_login(self.root)
        self.company = Company.objects.create(name='Office')
        self.url = reverse('admin:core_platformevent_changelist')

    def test_visibility(self):
        page = self.client.get('/admin/')
        self.assertContains(page,'Использование платформы')
        self.assertContains(page,'Состояние системы')
        self.assertNotContains(page,'?category=checks')
        self.assertContains(page,'История оплат')
        url = reverse('admin:users_department_changelist')
        self.assertNotContains(page,url)
        self.assertEqual(self.client.get(url).status_code,403)
        self.assertEqual(self.client.get(route(Department,self.company.pk)).status_code,200)
        with patch.dict(os.environ,{'ERP_ADMIN_DIAGNOSTICS':'1'}):
            self.assertContains(self.client.get('/admin/'),'Диагностика всех компаний')
            self.assertEqual(self.client.get(url).status_code,200)

    def test_categories(self):
        for kind in ('Вход Django','Ошибка проверки','Резервная копия','Проверка платформы'):
            PlatformEvent.objects.create(kind=kind)
        for category, expected in [(None,'Ошибка проверки'),('backups','Резервная копия'),
                                   ('checks','Проверка платформы'),('security','Вход Django')]:
            response = self.client.get(self.url, {'category':category} if category else {})
            kinds = [row.kind for row in response.context['cl'].result_list]
            self.assertIn(expected,kinds)
            if category is None:
                self.assertNotIn('Проверка платформы',kinds)

    def test_retention(self):
        for kind, days in [('Админка',30),('Проверка платформы',14),('Ошибка проверки',90),
                           ('Вход Django',180),('Просмотр данных',365),('Ошибка сервера',90)]:
            for delta in (-1,1):
                row = PlatformEvent.objects.create(kind=kind,detail='retention')
                PlatformEvent.objects.filter(pk=row.pk).update(created=timezone.now()-timedelta(days=days+delta))
        rows = PlatformEvent.objects.filter(detail='retention')
        call_command('platform_prune_events',stdout=StringIO())
        self.assertEqual(rows.count(),12)
        call_command('platform_prune_events',apply=True,stdout=StringIO())
        self.assertEqual(rows.count(),6)

    def test_ticket_count(self):
        for reply, closed, auto in [(False,None,True),(False,None,False),(False,None,False),
                                    (True,None,False),(True,1,False),(False,None,False)]:
            SupportMessage.objects.create(company=self.company,request_id=uuid4(),body='x',is_reply=reply,
                                          closed_request=closed,automatic=auto)
        self.assertEqual(tickets_today(timezone.localdate()),2)

    def test_ordinary_operator(self):
        from django.contrib.auth.models import Permission
        operator = CustomUser.objects.create_user(username='op',email='op@example.test',is_staff=True)
        operator.user_permissions.add(Permission.objects.get(codename='answer_support'))
        self.client.force_login(operator)
        with patch.dict(os.environ, {'ERP_ADMIN_DIAGNOSTICS':'1'}):
            self.assertNotContains(self.client.get('/admin/'),'Использование платформы')
            self.assertEqual(self.client.get(self.url).status_code,403)
            self.assertEqual(self.client.get(reverse('admin:users_department_changelist')).status_code,403)

    def test_storage_sample(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from .usage import file_bytes
        with TemporaryDirectory() as folder:
            base = Path(folder)
            for name in ('media','private_chat_files','private_supplier_files'):
                (base/name).mkdir()
                (base/name/'sample').write_bytes(b'abc')
            with self.settings(BASE_DIR=base,MEDIA_ROOT=base/'media'):
                self.assertEqual(file_bytes(),9)
