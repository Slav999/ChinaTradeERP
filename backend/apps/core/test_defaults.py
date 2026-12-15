from datetime import timedelta, time
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from users.company_setup import initialize_company
from users.models import Company, CustomUser
from users.start_defaults import initial, STATUS_ROWS
from .defaults_admin import SECTIONS
from .models import PlatformDefaults


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class DefaultsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        patcher = patch('products.currency.refresh_company_rates')
        self.rates = patcher.start()
        self.addCleanup(patcher.stop)
        self.root = CustomUser.objects.create_user(username='root',email='root@example.test',
                                                  is_staff=True,is_superuser=True)
        self.client.force_login(self.root)
        self.url = reverse('admin:core_platformdefaults_changelist')

    def save(self, section, data, revision=0, expected=302):
        response = self.client.post(self.url+'?section='+section, {
            'section':section,'revision':revision,**data})
        self.assertEqual(response.status_code,expected,section)
        return response

    def rows(self, section, custom):
        result = {'rows-TOTAL_FORMS':len(custom),'rows-INITIAL_FORMS':0}
        for i, row in enumerate(custom):
            for k,v in row.items():
                result[f'rows-{i}-{k}']=v
        if section in STATUS_ROWS:
            for item in initial(section):
                for key in ('ru','en','color'):
                    result[item['code']+'-'+key] = item[key]
        return result

    def test_all_tabs_and_permissions(self):
        self.assertContains(self.client.get('/admin/'),self.url)
        for key in SECTIONS:
            self.assertContains(self.client.get(self.url,{'section':key}), 'Сохранить')
        self.root.is_superuser=False
        self.root.save()
        self.assertEqual(self.client.get(self.url).status_code,403)
        self.save('trial',{'manual_days':3,'public_days':2},expected=403)
        self.assertFalse(PlatformDefaults.objects.exists())

    def test_snapshot_on_both_paths(self):
        old,_ = initialize_company('Existing','KZ','ru')
        def state(c):
            return [list(manager.order_by('id').values()) for manager in (
                c.product_units,c.product_categories,c.departments,c.supplier_order_statuses,
                c.customer_order_statuses,c.counterparty_statuses)] + [
                    type(c.product_settings).objects.filter(company=c).values().get()]
        before = state(old)
        self.save('units',self.rows('units',[{'name':'pair'}]))
        self.save('categories',self.rows('categories',[{'name':'Hardware','margin_pct':'12.75'}]))
        self.save('departments',self.rows('departments',[{'ru':'Сервис','en':'Service'}]))
        for section in STATUS_ROWS:
            first = initial(section)[0]['code']
            rows = self.rows(section,[dict(ru='Проверка',en='Review',color='#224466')])
            rows.update({first+'-ru':'Начало',first+'-en':'Start',first+'-color':'#113355',
                         first+'-code':'invalid',first+'-DELETE':'on'})
            self.save(section,rows)
        self.save('pricing',dict(logistics_cost_per_kg_usd='3.40',internal_logistics_pct='1.25',
                                  retail_tax_pct='9',acquiring_pct='1',packaging_pct='0',margin_pct='38'))
        self.save('stock',dict(stock_consumption_history_days=180,stock_delivery_lead_days=17,
                               stock_timezone='Europe/Moscow',stock_notification_weekday=4,
                               stock_notification_time='13:45'))
        self.save('trial',dict(public_days=12,manual_days=18))
        url = reverse('admin:create_company')
        self.assertEqual(self.client.get(url).context['form']['days'].value(),18)
        response = self.client.post(url,dict(name='Manual',email='fresh@example.test',country='KZ',
                                             language='ru',access_kind='trial',days=18))
        self.assertEqual(response.status_code,302)
        response = APIClient().post('/api/auth/register/',dict(username='fresh',email='fresh2@example.test',
            password='Example4901',password2='Example4901',company_name='Public',business_country='KZ'))
        self.assertEqual(response.status_code,201,response.data)
        for name,days in [('Public',12),('Manual',18)]:
            c = Company.objects.get(name=name)
            self.assertEqual(c.subscription.until,timezone.localdate()+timedelta(days=days-1))
            self.assertEqual(c.product_units.get().name,'pair')
            self.assertEqual(c.product_categories.get().margin_pct,Decimal('0.1275'))
            self.assertEqual(c.departments.get().translations['en'],'Service')
            self.assertEqual(c.product_settings.stock_notification_time,time(13,45))
            self.assertFalse(c.product_settings.stock_weekly_control_enabled)
            self.assertEqual(c.product_settings.margin_pct,Decimal('0.38'))
            self.assertEqual(c.product_settings.internal_logistics_pct,Decimal('0.0125'))
            for manager, code in [(c.supplier_order_statuses,'awaiting_proforma'),
                                  (c.customer_order_statuses,'new'),(c.counterparty_statuses,'new')]:
                row = manager.get(code=code)
                self.assertTrue(row.is_system)
                self.assertEqual(row.translations['ru'],'Начало')
                self.assertEqual(row.color,'#113355')
                self.assertFalse(manager.get(name='Review').is_system)
        self.assertEqual(state(old),before)
        self.assertEqual(self.rates.call_count,3)
        self.save('units',self.rows('units',[dict(name='roll')]),1)
        self.assertEqual(c.product_units.get().name,'pair')

    def test_invalid_templates(self):
        self.save('units',self.rows('units',[{'name':'box'},{'name':'BOX'}]),expected=200)
        self.save('units',self.rows('units',[]),expected=200)
        self.save('sales',self.rows('units',[]),expected=200)
        self.save('pricing',dict(logistics_cost_per_kg_usd=1,internal_logistics_pct=1,
                                  retail_tax_pct=99,acquiring_pct=1,packaging_pct=1,margin_pct=30),expected=200)
        self.assertFalse(PlatformDefaults.objects.exists())
        self.save('trial',dict(public_days=0,manual_days=30))
        self.save('trial',dict(public_days=20,manual_days=20),expected=200)
        self.assertEqual(PlatformDefaults.objects.get().data['public_days'],0)

    def test_form_round_trip_and_automatic_settings(self):
        self.save('pricing',dict(logistics_cost_per_kg_usd='0.00',internal_logistics_pct=0,
                                  retail_tax_pct='',acquiring_pct=1,packaging_pct=1,margin_pct=50))
        self.save('stock',dict(stock_consumption_history_days=90,stock_delivery_lead_days=30,
                               stock_timezone='',stock_weekly_control_enabled='on',stock_notification_weekday=0,
                               stock_notification_time='10:00'))
        for key in ['pricing','stock']:
            response = self.client.get(self.url,{'section':key})
            self.assertContains(response,'value="1"')
            self.assertEqual(response.context['revision'],1)
        from products.models import CompanySettings
        for country in ['KZ','RU']:
            c,_ = initialize_company(country,country,'ru')
            expected = CompanySettings.default_values(country)
            self.assertEqual(c.product_settings.stock_timezone,expected['stock_timezone'])
            self.assertEqual(c.product_settings.retail_tax_pct,expected['retail_tax_pct'])
            self.assertTrue(c.product_settings.stock_weekly_control_enabled)
            self.assertEqual(c.product_settings.margin_pct,Decimal('0.50'))

    def test_custom_status_can_be_removed_without_losing_system_rows(self):
        rows = self.rows('sales',[dict(ru='Особый',en='Special',color='#336699')])
        self.save('sales',rows)
        response = self.client.get(self.url,{'section':'sales'})
        self.assertContains(response,'Special')
        rows['rows-INITIAL_FORMS'] = 1
        rows['rows-0-DELETE'] = 'on'
        self.save('sales',rows,1)
        self.assertEqual(PlatformDefaults.objects.get().data,initial('sales'))
