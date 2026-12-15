import os
from unittest.mock import patch as patch_env
import uuid
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase
from users.models import Company, CustomUser, CompanyMembership
from .models import AppSession, SupportMessage, SupportThread, KnowledgeArticle, Subscription


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PlatformTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        # TransactionTestCase flushes seed rows on subsequent --keepdb runs.
        from importlib import import_module
        from django.apps import apps
        from django.db import connection
        with connection.schema_editor() as editor:
            import_module('core.migrations.0007_articles').seed(apps, editor)

    def setUp(self):
        cache.clear()
        self.company = Company.objects.create(name='Test office')
        self.user = CustomUser.objects.create_user(
            username='desk', email='desk@example.com', password='example', is_email_verified=True,
            company=self.company, is_company_admin=True)
        CompanyMembership.objects.get_or_create(user=self.user, company=self.company, defaults={'status':'active'})
        self.operator = CustomUser.objects.create_user(username='operator', email='op@example.com', is_staff=True)
        self.client.force_authenticate(self.user)

    def test_quick_history(self):
        url = '/api/help/quick/'
        self.assertEqual(len(self.client.get(url).data), 2)
        value = {'slug':'pricing', 'locale':'en', 'request_id':str(uuid.uuid4())}
        self.assertEqual(self.client.post(url, value).status_code, 201)
        self.assertEqual(self.client.post(url, value).status_code, 200)
        history = self.client.get('/api/help/support/').data['results']
        self.assertEqual(len(history), 2)
        self.assertTrue(history[-1]['bot'])
        self.assertFalse(SupportThread.objects.exists())
        self.assertFalse(self.client.get('/api/help/summary/').data['unread'])
        self.user.is_company_admin = False
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.get('/api/help/summary/').status_code, 403)

    def test_draft_not_live(self):
        article = KnowledgeArticle.objects.get(slug='pricing')
        article.title = 'Draft'
        article.save()
        articles = self.client.get('/api/help/articles/').data
        self.assertEqual(len(articles), 21)
        self.assertNotIn('Draft', [a['title'] for a in articles])
        self.client.force_login(self.operator)
        self.operator.is_superuser = True
        self.operator.save()
        self.assertContains(self.client.get('/admin/'), 'Компании')
        self.assertEqual(self.client.get(reverse('admin:users_company_change', args=[self.company.pk])).status_code, 200)
        result = self.client.post(reverse('admin:core_knowledgearticle_changelist'),
                                  {'action':'publish','_selected_action':article.pk})
        self.assertEqual(result.status_code, 302)
        self.assertIn('Draft', [a['title'] for a in self.client.get('/api/help/articles/').data])

    def test_operator_and_read(self):
        self.client.post('/api/help/support/', {'body':'Need help','request_id':str(uuid.uuid4())})
        thread = SupportThread.objects.get()
        dialog = reverse('admin:support_dialog', args=[thread.pk])
        self.client.force_login(self.operator)
        self.assertEqual(self.client.get(dialog).status_code, 403)
        self.assertEqual(self.client.get(reverse('admin:support_latest')).status_code, 403)
        self.operator.user_permissions.add(Permission.objects.get(codename='answer_support'))
        self.assertContains(self.client.get(dialog), 'Need help')
        self.assertEqual(self.client.get(reverse('admin:support_latest')).json()['latest'], SupportMessage.objects.get().pk)
        self.assertContains(self.client.get(reverse('admin:core_supportthread_changelist')), self.company.name)
        self.assertEqual(self.client.get(reverse('admin:users_company_changelist')).status_code, 403)
        self.client.post(dialog, {'action':'reply','seen':SupportMessage.objects.get().pk,'body':'Done','company':999})
        summary = '/api/help/summary/'
        self.assertEqual(self.client.get(summary).data['unread'], 1)
        self.client.post(summary, {'id':SupportMessage.objects.get(body='Done').pk})
        self.assertEqual(self.client.get(summary).data['unread'], 0)

    def test_session_revocation_and_suspension(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post('/api/auth/login/', {'email':self.user.email,'password':'example'}).status_code, 200)
        session = AppSession.objects.get()
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 200)
        plan = Subscription.objects.create(company=self.company, suspended=True, plan='Trial')
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)
        plan.suspended = False
        plan.save()
        self.assertEqual(self.client.post('/api/auth/refresh/').status_code, 200)
        session.revoked = True
        session.save(update_fields=['revoked'])
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)
        self.assertEqual(self.client.post('/api/auth/refresh/').status_code, 401)

    def test_restricted_group_and_company_switch(self):
        from django.core.management import call_command
        from django.contrib.auth.models import Group
        from io import StringIO
        call_command('platform_roles', stdout=StringIO())
        self.operator.groups.add(Group.objects.get(name='Платформа · Поддержка'))
        self.assertTrue(self.operator.has_perm('core.answer_support'))
        self.assertFalse(self.operator.has_perm('users.view_company'))
        other = Company.objects.create(name='Second')
        CompanyMembership.objects.create(user=self.user, company=other, status='active')
        self.client.force_authenticate(None)
        self.client.post('/api/auth/login/', {'email':self.user.email, 'password':'example'})
        Subscription.objects.create(company=self.company, suspended=True, plan='Trial')
        login = self.client.post('/api/auth/login/', {'email':self.user.email, 'password':'example'})
        self.assertEqual([v['company_id'] for v in login.data['available_companies']], [other.pk])
        switch = '/api/auth/switch-company/'
        self.assertEqual(self.client.post(switch, {'company_id':other.pk}).status_code, 200)
        self.assertEqual(self.client.post(switch, {'company_id':self.company.pk}).status_code, 400)

    def test_screenshot_and_internal_note_isolation(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        from io import BytesIO
        buffer = BytesIO()
        Image.new('RGB', (12, 12)).save(buffer, 'PNG')
        upload = SimpleUploadedFile('screen.png', buffer.getvalue(), content_type='image/png')
        response = self.client.post('/api/help/support/', {'request_id':str(uuid.uuid4()),
                                    'body':'Screen','screenshot':upload}, format='multipart')
        self.assertTrue(response.data['screenshot'])
        pk = response.data['id']
        url = f'/api/help/support/{pk}/screenshot/'
        self.assertEqual(self.client.get(url)['Content-Type'], 'image/jpeg')
        thread = SupportThread.objects.get()
        self.operator.user_permissions.add(Permission.objects.get(codename='answer_support'))
        self.client.force_login(self.operator)
        self.client.post(reverse('admin:support_dialog', args=[thread.pk]),
                         {'action':'note', 'seen':pk, 'note':'Private'})
        self.assertEqual(thread.supportnote_set.count(), 1)
        self.assertEqual(len(self.client.get('/api/help/support/').data['results']), 1)
        other = Company.objects.create(name='Other')
        CompanyMembership.objects.create(user=self.user, company=other, status='active')
        self.user.company = other
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_saved_version_restore_and_withdraw(self):
        from .models import ArticleRevision
        self.operator.is_superuser = True
        self.operator.save()
        self.client.force_login(self.operator)
        article = KnowledgeArticle.objects.get(slug='pricing')
        original = article.title
        data = article.snapshot()
        data['title'] = 'New question'
        change = reverse('admin:core_knowledgearticle_change', args=[article.pk])
        self.assertEqual(self.client.post(change, data).status_code, 302)
        version = ArticleRevision.objects.get(article=article)
        self.assertEqual(version.content['title'], original)
        listing = reverse('admin:core_knowledgearticle_changelist')
        self.client.post(listing, {'action':'publish','_selected_action':article.pk})
        restore = reverse('admin:core_articlerevision_changelist')
        self.client.post(restore, {'action':'restore','_selected_action':version.pk})
        article.refresh_from_db()
        self.assertEqual(article.title, original)
        self.assertEqual(article.published['title'], 'New question')
        self.client.post(listing, {'action':'withdraw','_selected_action':article.pk})
        self.assertNotIn('pricing', [a['id'] for a in self.client.get('/api/help/articles/').data])
        self.assertEqual(len(self.client.get('/api/help/quick/').data), 1)

    @patch_env.dict(os.environ, {'ERP_ADMIN_DIAGNOSTICS':'1'})
    def test_admin_readonly_and_search(self):
        self.operator.is_superuser = True
        self.operator.save()
        self.client.force_login(self.operator)
        for model in ['customer_orders_customerorder', 'supplier_orders_supplierorder',
                      'warehouse_stockmovement', 'warehouse_warehousestock', 'products_product']:
            self.assertEqual(self.client.get(reverse('admin:'+model+'_add')).status_code, 403)
            self.assertEqual(self.client.get(reverse('admin:'+model+'_changelist'), {'q':'sample'}).status_code, 200)

    def test_backup_layout_and_check(self):
        from django.core.management import call_command
        from io import StringIO
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from zipfile import ZipFile
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / 'app' / 'backend' / 'media'
            media.mkdir(parents=True)
            (media / 'sample.txt').write_text('ok')
            with override_settings(BASE_DIR=media.parent, MEDIA_ROOT=media), patch(
                    'core.management.commands.platform_backup.subprocess.run') as run:
                target = root / 'backup'
                call_command('platform_backup', str(target), stdout=StringIO())
                self.assertEqual(run.call_args_list[0].args[0][0], 'pg_dump')
                self.assertEqual(run.call_args_list[1].args[0], ['pg_restore','--file=-'])
                with ZipFile(target/'files.zip') as archive:
                    self.assertEqual(archive.read('media/sample.txt'), b'ok')
                call_command('platform_backup', str(target), verify_only=True, stdout=StringIO())
                self.assertEqual(run.call_count, 3)

    def test_closure_once_per_request(self):
        self.operator.user_permissions.add(Permission.objects.get(codename='answer_support'))
        self.client.force_login(self.operator)
        for i in (1, 2):
            sent = self.client.post('/api/help/support/', {'body':'Question','request_id':str(uuid.uuid4())})
            number = sent.data['id']
            thread = SupportThread.objects.get(company=self.company)
            self.assertEqual(thread.state, 'new')
            dialog = reverse('admin:support_dialog', args=[thread.pk])
            self.client.post(dialog, {'action':'close','seen':number})
            notice = SupportMessage.objects.get(closed_request=number)
            self.assertContains(self.client.get(dialog), notice.body)
            self.client.post(dialog, {'action':'close','seen':notice.pk})
            self.assertEqual(SupportMessage.objects.filter(closed_request__isnull=False).count(), i)
            self.assertEqual(self.client.get('/api/help/summary/').data['closed_request'], number)
            self.assertEqual(self.client.get('/api/help/support/').data['results'][-1]['closed_request'], number)

    @patch_env.dict(os.environ, {'ERP_ADMIN_DIAGNOSTICS':'1'})
    def test_admin_lists_render(self):
        from django.contrib import admin
        self.operator.is_superuser = True
        self.operator.save()
        self.client.force_login(self.operator)
        for model in admin.site._registry:
            key = model._meta.label_lower.replace('.', '_')
            with self.subTest(model=key):
                url = reverse('admin:'+key+'_changelist')
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_owner_scoped_access_and_revocation(self):
        from .models import Assistance
        self.company.created_by=self.user
        self.company.save()
        self.operator.user_permissions.add(Permission.objects.get(codename='diagnose_company'))
        self.client.force_login(self.operator)
        request_url=reverse('ask_owner',args=[self.company.pk])
        self.assertEqual(self.client.get(request_url).status_code,403)
        SupportThread.objects.create(company=self.company,state='working',assigned=self.operator)
        self.client.post(request_url,{'reason':'Check inventory'})
        g=Assistance.objects.get()
        url=reverse('diagnostic',args=[g.pk])
        self.assertEqual(self.client.get(url).status_code,403)
        self.assertEqual(self.client.post('/api/help/assistance/',{'action':'allow','id':g.pk}).status_code,204)
        self.assertContains(self.client.get(url),'Только просмотр')
        self.client.post('/api/help/assistance/',{'action':'end','id':g.pk})
        self.assertEqual(self.client.get(url).status_code,404)

    def test_admin_menu_cards_and_locale(self):
        self.operator.is_superuser=True
        self.operator.save()
        self.client.force_login(self.operator)
        self.assertContains(self.client.get('/admin/'),'Требует внимания')
        self.assertContains(self.client.get(reverse('admin:users_customuser_change',args=[self.user.pk])),'Компании и роли')
        self.client.post('/admin/language/',{'lang':'en'})
        self.assertContains(self.client.get('/admin/'),'Needs attention')
        self.assertNotContains(self.client.get('/admin/'),'Cross-company diagnostics')

    def test_import_round_trip(self):
        from openpyxl import load_workbook
        from django.core.files.uploadedfile import SimpleUploadedFile
        from io import BytesIO
        from products.models import Unit
        from users.company_setup import ensure_default_company_directories
        ensure_default_company_directories(self.company)
        Unit.objects.get_or_create(company=self.company,name='pcs')
        for kind,rows in [('counterparties',[('P1','Party','china','both')]),
                          ('products',[('SKU','Product','P1','pcs')]),
                          ('customer',[('A','P1','SKU',2)]),('supplier',[('B','P1','SKU',2)])]:
            with self.subTest(kind=kind):
                url='/api/imports/'+kind+'/'
                book=load_workbook(BytesIO(self.client.get(url).content))
                for row in rows:
                    book.active.append(row)
                data=BytesIO()
                book.save(data)
                def send(**kw):
                    return self.client.post(url,{'file':SimpleUploadedFile('test.xlsx',data.getvalue()),**kw},format='multipart')
                preview=send()
                self.assertEqual(preview.status_code,200,preview.data)
                result=send(confirmation=preview.data['confirmation'])
                self.assertEqual(result.status_code,201,result.data)
                self.assertEqual(send().status_code,400)

        from core.company_admin import route
        from supplier_orders.models import SupplierOrder
        from customer_orders.models import CustomerOrder
        from products.models import Product
        from warehouse.models import StockMovement
        self.operator.is_superuser = True
        self.operator.save()
        self.client.force_login(self.operator)
        product = Product.objects.get(company=self.company, sku='SKU')
        for model in (SupplierOrder, CustomerOrder):
            order = model.objects.get(company=self.company)
            page = self.client.get(route(model,self.company.pk), {'q':'SKU'})
            self.assertEqual(page.context['cl'].result_count,1)
            detail = self.client.get(route(model,self.company.pk,order.pk))
            self.assertContains(detail,route(Product,self.company.pk,product.pk))
            self.assertContains(detail,'Позиции заказа')
            self.assertNotContains(detail,'name="_save"')
        movement = StockMovement.objects.create(company=self.company, product=product, quantity=1,
            source_type='customer_order', source_id=order.pk, movement_type='in', source_key='admin-test')
        self.assertContains(self.client.get(route(StockMovement,self.company.pk,movement.pk)),
                            route(CustomerOrder,self.company.pk,order.pk))

    def test_grace_and_renewal(self):
        from .models import Tariff,Renewal
        from .plans import blocked,apply_payment,check_link
        from django.utils import timezone
        from datetime import timedelta
        from rest_framework.exceptions import NotFound
        tariff=Tariff.objects.create(name='Test',amount=100,currency='KZT')
        plan=Subscription.objects.create(company=self.company,tariff=tariff,plan='Test',
            enforce_expiry=True,suspend_links=True,until=timezone.localdate()-timedelta(days=2),grace=2)
        self.assertFalse(blocked(plan))
        plan.grace=1
        plan.save()
        with self.assertRaises(NotFound):
            check_link(self.company.pk)
        for _ in range(2):
            apply_payment(plan.pk,'reference',100,'KZT',tariff.pk)
        plan.refresh_from_db()
        self.assertEqual(Renewal.objects.count(),1)
        self.assertFalse(blocked(plan))

    def test_local_ai_opt_in(self):
        import os
        from unittest.mock import patch
        payload={'request_id':str(uuid.uuid4()), 'body':'Как рассчитывается цена товара?'}
        url='/api/help/assistant/'
        with patch.dict(os.environ,{'ERP_LOCAL_MODEL':''}):
            self.assertEqual(self.client.post(url,payload).status_code,404)
        with patch.dict(os.environ,{'ERP_LOCAL_MODEL':'test'}),patch('core.assistant.HTTPConnection') as conn:
            conn.return_value.getresponse.return_value.status=200
            conn.return_value.getresponse.return_value.read.return_value=b'{"response":"test", "done":true}'
            self.assertEqual(self.client.post(url,payload).status_code,200)
            self.assertTrue(SupportMessage.objects.filter(bot=True,body__contains='test').exists())
            self.assertFalse(SupportThread.objects.exists())

    def test_operator_screenshot(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        from io import BytesIO
        image=BytesIO()
        Image.new('RGB',(8,8)).save(image,'PNG')
        question=self.client.post('/api/help/support/',{'body':'Need help','request_id':str(uuid.uuid4())})
        self.operator.user_permissions.add(Permission.objects.get(codename='answer_support'))
        self.client.force_login(self.operator)
        pk=SupportThread.objects.get().pk
        self.client.post(reverse('admin:support_dialog',args=[pk]),{'seen':question.data['id'],'body':'See image',
            'action':'reply','screenshot':SimpleUploadedFile('s.png',image.getvalue())},format='multipart')
        result=self.client.get(reverse('admin:support_live',args=[pk]),{'after':question.data['id']}).json()
        self.assertTrue(result['rows'][0]['image'])
        self.assertTrue(self.client.get('/api/help/support/').data['results'][-1]['screenshot'])

    def test_suspicious_login_counter(self):
        from .monitoring import failed
        from .models import PlatformEvent
        for _ in range(6):
            failed(None,credentials={'email':'sample@example.com'})
        alert=PlatformEvent.objects.get(kind='Подозрительные входы')
        self.assertNotIn('sample',alert.detail)
