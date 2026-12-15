import os
from unittest.mock import patch as patch_env
from django.apps import apps
from django.contrib.auth.models import Permission
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from users.company_sections import GROUPS
from users.models import Company, CompanyMembership, CustomUser, Department
from .company_admin import card, route
from .models import Subscription, SupportThread


class NavigationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = CustomUser.objects.create_user(username='root', email='root@example.test',
                                                  is_staff=True, is_superuser=True)
        cls.operator = CustomUser.objects.create_user(username='agent', email='op@example.test', is_staff=True)
        cls.a = Company.objects.create(name='Alpha', created_by=cls.root)
        cls.b = Company.objects.create(name='Bravo')
        cls.first = Department.objects.create(company=cls.a, name='Blue')
        cls.other = Department.objects.create(company=cls.b, name='Blueberry')
        CompanyMembership.objects.create(company=cls.a, user=cls.root, department=cls.first)
        CompanyMembership.objects.create(company=cls.b, user=cls.root, is_company_admin=True)
        Subscription.objects.create(company=cls.a, plan='Trial')
        cls.thread = SupportThread.objects.create(company=cls.a)

    def setUp(self):
        self.client.force_login(self.root)

    def test_all_company_sections(self):
        page = self.client.get(card(self.a.pk))
        self.assertContains(page, 'Trial')
        for _, _, rows in GROUPS:
            for key, _, _ in rows:
                with self.subTest(key=key):
                    model = apps.get_model(key)
                    url = route(model, self.a.pk)
                    self.assertContains(page, url)
                    response = self.client.get(url)
                    self.assertContains(response, card(self.a.pk))
                    self.assertEqual(self.client.get(url, {'q':'example'}).status_code, 200)

    @patch_env.dict(os.environ, {'ERP_ADMIN_DIAGNOSTICS':'1'})
    def test_filter_and_detail(self):
        url = route(Department, self.a.pk)
        page = self.client.get(url, {'q':'Blue'})
        self.assertContains(page, 'Blue')
        self.assertNotContains(page, 'Blueberry')
        self.assertContains(page, '_changelist_filters=q%3DBlue')
        detail = route(Department, self.a.pk, self.first.pk)
        self.assertContains(self.client.get(detail, {'_changelist_filters':'q=Blue'}), url+'?q=Blue')
        self.assertEqual(self.client.post(detail, {'name':'Changed'}).status_code, 403)
        wrong = self.client.get(route(Department, self.a.pk, self.other.pk))
        self.assertNotEqual(wrong.status_code, 200)
        page = self.client.get(reverse('admin:users_department_changelist'), {'organization':'Alpha'})
        self.assertNotContains(page, 'Blueberry')
        self.assertContains(page, 'Blue')
        for value in ['yes', 'no']:
            self.assertEqual(self.client.get(route(CompanyMembership, self.a.pk), {'owner':value}).status_code, 200)
            self.assertEqual(self.client.get(reverse('admin:users_customuser_changelist'), {'owner':value}).status_code, 200)

    def test_operator_has_no_global_lists(self):
        self.operator.user_permissions.add(*Permission.objects.filter(
            codename__in=['answer_support','view_department','change_department','view_company','view_product']))
        self.client.force_login(self.operator)
        self.assertNotContains(self.client.get('/admin/'), 'Расширенные инструменты')
        dialog = self.client.get(reverse('admin:support_dialog',args=[self.thread.pk]))
        self.assertContains(dialog, 'Доступ к ERP')
        self.assertNotContains(dialog, card(self.a.pk))
        for url in [route(Department,self.a.pk), card(self.a.pk), reverse('admin:users_department_changelist'),
                    reverse('admin:users_department_change',args=[self.first.pk])]:
            self.assertEqual(self.client.get(url).status_code,403)

    def test_department_queries_do_not_scale_per_row(self):
        url = route(Department,self.a.pk)
        self.client.get(url)
        with CaptureQueriesContext(connection) as one:
            self.client.get(url)
        Department.objects.bulk_create([Department(company=self.a,name=f'Section {n}') for n in range(48)])
        with CaptureQueriesContext(connection) as many:
            self.client.get(url)
        self.assertLessEqual(len(many),len(one)+1)
        page = self.client.get(url, {'p':2})
        self.assertNotContains(page,'Blueberry')
        self.assertEqual(page.context['cl'].result_count,49)
        self.assertContains(page, '_changelist_filters=p%3D2')

    def test_scoped_status_options(self):
        from customer_orders.models import CustomerOrderStatus, CustomerOrder
        CustomerOrderStatus.objects.create(company=self.a, name='LocalStage', code='stage_a')
        other = CustomerOrderStatus.objects.create(company=self.b, name='ForeignStage', code='stage_b')
        url = route(CustomerOrder, self.a.pk)
        page = self.client.get(url)
        self.assertContains(page,'LocalStage')
        self.assertNotContains(page,'ForeignStage')
        self.assertEqual(self.client.get(url,{'stage_id':other.pk}).context['cl'].result_count,0)


    def test_dates_and_company_search(self):
        from django.utils import timezone
        today = timezone.localdate().isoformat()
        url = reverse('admin:users_company_changelist')
        for params in [{'since':today,'through':today}, {'period_days':'7'}, {'period_days':'30'}]:
            page = self.client.get(url, {'q':self.root.email, **params})
            self.assertEqual(page.context['cl'].result_count, 1)
            self.assertContains(page, card(self.a.pk))
            self.assertContains(page, 'name="since"')
        self.assertEqual(self.client.get(url,{'through':'2001-01-01'}).context['cl'].result_count,0)
        self.assertEqual(self.client.get(url,{'since':'junk'}).context['cl'].result_count,0)

    def test_company_list_does_not_fetch_plans_per_row(self):
        url = reverse('admin:users_company_changelist')
        self.client.get(url)
        with CaptureQueriesContext(connection) as one:
            self.client.get(url)
        Company.objects.bulk_create([Company(name=f'Company {i}') for i in range(20)])
        with CaptureQueriesContext(connection) as many:
            self.client.get(url)
        self.assertLessEqual(len(many),len(one)+1)

    def test_all_directories_reject_writes(self):
        for _, _, rows in GROUPS:
            for key, _, _ in rows:
                model = apps.get_model(key)
                prefix = 'admin:'+model._meta.label_lower.replace('.', '_')
                self.assertEqual(self.client.post(reverse(prefix+'_add'),{}).status_code,403)
        for action in ('delete','change'):
            url = reverse('admin:users_department_'+action,args=[self.first.pk])
            self.assertEqual(self.client.post(url, {'post':'yes'}).status_code,403)
        self.assertTrue(Department.objects.filter(pk=self.first.pk).exists())
