from datetime import datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase
from users.models import Company, CustomUser, AccessRole, AccessPermission, CompanyMembership
from products.models import CompanySettings
from counterparties.models import Counterparty
from supplier_orders.models import SupplierOrder, SupplierOrderStatus
from customer_orders.models import CustomerOrder, CustomerOrderStatus
from core.models import OrderDeadlineNotice
from core.order_deadlines import sync_company_deadlines, order_deadline_items


class OrderDeadlineTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.company = Company.objects.create(name='Deadlines')
        CompanySettings.objects.create(company=self.company, stock_timezone='Asia/Almaty')
        self.buyer = CustomUser.objects.create_user(username='buyer', email='buyer@deadline.test', company=self.company, role='manager')
        self.seller = CustomUser.objects.create_user(username='seller', email='seller@deadline.test', company=self.company, role='manager')
        self.factory = Counterparty.objects.create(company=self.company, name='Factory', type='china', is_supplier=True)
        self.production = SupplierOrderStatus.objects.create(company=self.company, name='Production', code='in_production')
        self.proforma = SupplierOrderStatus.objects.create(company=self.company, name='Proforma', code='proforma_received')
        self.received = SupplierOrderStatus.objects.create(company=self.company, name='Received', code='received')
        customer_status = CustomerOrderStatus.objects.create(company=self.company, name='New', code='new')
        self.customer = CustomerOrder.objects.create(company=self.company, status=customer_status, created_by=self.seller)
        self.instant = datetime(2026,11,24,6,tzinfo=dt_timezone.utc)
        self.order = SupplierOrder.objects.create(company=self.company, status=self.production, supplier=self.factory,
            customer_order=self.customer, created_by=self.buyer, production_due_date='2026-11-26')
        self.client.force_authenticate(self.buyer)

    def sync(self, days=0):
        sync_company_deadlines(self.company,self.instant+timedelta(days=days))
        return OrderDeadlineNotice.objects.filter(resolved_at__isnull=True)

    def test_two_days_one_day_and_due_day_are_separate_once_only_events(self):
        ids=[]
        for day in (0,1,2):
            active=self.sync(day)
            self.assertEqual(active.count(),1)
            self.assertEqual(active.get().kind,'production_due')
            ids.append(active.get().pk)
            self.sync(day)
            self.assertEqual(OrderDeadlineNotice.objects.filter(resolved_at__isnull=True).count(),1)
        self.assertEqual(len(set(ids)),3)
        self.assertEqual(self.sync(3).count(),0)

    def test_late_production_notifies_buyer_and_linked_sales_owner_on_second_day(self):
        self.assertEqual(self.sync(3).count(),0)
        active=self.sync(4)
        self.assertEqual(set(active.values_list('user_id',flat=True)),{self.buyer.pk,self.seller.pk})
        self.assertEqual(set(active.values_list('kind',flat=True)),{'production_late'})
        with patch('core.order_deadlines.timezone.now',return_value=self.instant+timedelta(days=4)):
            items=order_deadline_items(self.seller)
        self.assertEqual(items[0]['action']['path'],f'/customer-orders/{self.customer.pk}')

    def test_receipt_warning_and_two_day_grace_period(self):
        self.order.production_due_date=None
        self.order.planned_receipt_date='2026-12-01'
        self.order.save()
        self.assertEqual(self.sync().get().kind,'receipt_check')
        self.assertEqual(self.sync(8).get().kind,'receipt_check')
        self.assertEqual(self.sync(9).count(),2)
        self.assertEqual(set(self.sync(9).values_list('kind',flat=True)),{'receipt_late'})

    def test_proforma_age_survives_comment_edits_and_resets_on_reentry(self):
        self.order.production_due_date=None
        self.order.status=self.proforma
        with patch('supplier_orders.models.timezone.now',return_value=self.instant): self.order.save()
        self.assertEqual(self.sync(2).count(),0)
        self.assertEqual(self.sync(3).count(),2)
        entered=self.order.status_entered_at
        self.order.internal_comment='Checked'
        self.order.save(update_fields=['internal_comment'])
        self.order.refresh_from_db()
        self.assertEqual(self.order.status_entered_at,entered)
        self.order.status=self.production; self.order.save(update_fields=['status'])
        self.assertEqual(self.sync(3).count(),0)
        self.order.status=self.proforma
        with patch('supplier_orders.models.timezone.now',return_value=self.instant+timedelta(days=3)): self.order.save(update_fields=['status'])
        self.assertEqual(self.sync(3).count(),0)

    def test_reschedule_completion_and_no_link_cancel_stale_notices(self):
        self.sync()
        self.order.production_due_date='2026-12-10'; self.order.save()
        self.assertEqual(self.sync().count(),0)
        self.order.production_due_date='2026-11-22'; self.order.save()
        self.assertEqual(self.sync().count(),2)
        self.order.status=self.received; self.order.save()
        self.assertEqual(self.sync().count(),0)

    def test_read_hide_read_all_and_company_isolation(self):
        self.sync()
        notice=OrderDeadlineNotice.objects.get()
        response=self.client.post('/api/notifications/read/',{'kind':'order_deadline','source_id':notice.pk})
        self.assertEqual(response.status_code,200)
        self.sync()
        notice.refresh_from_db(); self.assertIsNotNone(notice.read_at)
        self.client.force_authenticate(self.seller)
        self.assertEqual(self.client.post('/api/notifications/hide/',{'kind':'order_deadline','source_id':notice.pk}).status_code,404)
        self.client.force_authenticate(self.buyer)
        self.assertEqual(self.client.post('/api/notifications/hide/',{'kind':'order_deadline','source_id':notice.pk}).status_code,200)
        self.sync()
        notice.refresh_from_db(); self.assertIsNotNone(notice.hidden_at)

    def test_worker_and_feed_work_without_warehouse_access(self):
        from django.core.management import call_command
        from io import StringIO
        role=AccessRole.objects.create(company=self.company,name='Purchasing only')
        for code in ('orders.supplier.view','orders.supplier.manage'):
            permission,_=AccessPermission.objects.get_or_create(code=code,defaults={'name':code})
            role.permissions.add(permission)
        self.buyer.access_role=role; self.buyer.save(update_fields=['access_role'])
        with patch('core.order_deadlines.timezone.now',return_value=self.instant):
            call_command('check_order_deadlines',company=self.company.pk,stdout=StringIO())
            response=self.client.get('/api/notifications/')
        self.assertEqual(response.status_code,200,response.data)
        deadlines=[item for item in response.data['results'] if item['kind']=='order_deadline']
        self.assertEqual(len(deadlines),1)
        self.assertLess(len(deadlines[0]['message']),110)
        self.assertEqual(self.client.post('/api/notifications/read-all/',{}).status_code,200)
        self.assertIsNotNone(OrderDeadlineNotice.objects.get(user=self.buyer).read_at)

    def test_assignment_is_scoped_and_audited_and_new_orders_default_to_author(self):
        other_company=Company.objects.create(name='Other')
        outsider=CustomUser.objects.create_user(username='outsider',email='outsider@deadline.test',company=other_company,role='manager')
        url=f'/api/supplier-order/{self.order.pk}/'
        self.assertEqual(self.client.patch(url,{'responsible_id':outsider.pk}).status_code,400)
        result=self.client.patch(url,{'responsible_id':self.seller.pk})
        self.assertEqual(result.status_code,200,result.data)
        self.assertEqual(result.data['responsible']['id'],self.seller.pk)
        self.assertTrue(self.order.history.filter(field_name='responsible').exists())
        self.assertEqual(self.customer.responsible_id,self.seller.pk)
        options=self.client.get('/api/order-responsibles/?kind=supplier').data
        self.assertNotIn(outsider.pk,[item['id'] for item in options])

    def test_inactive_member_is_not_a_recipient_and_same_owner_receives_one_notice(self):
        self.customer.responsible=self.buyer; self.customer.save()
        self.assertEqual(self.sync(4).count(),1)
        CompanyMembership.objects.create(user=self.buyer,company=self.company,status='disabled')
        self.assertNotIn(self.buyer.pk, self.sync(4).values_list('user_id',flat=True))
