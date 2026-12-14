from datetime import timedelta
from unittest.mock import patch
from django.utils import timezone
from rest_framework.test import APITestCase
from users.models import AccessRole, AccessPermission, CustomUser
from supplier_orders.models import SupplierOrder
from counterparties.models import Counterparty
from .models import OrderAssignmentNotice, OrderDeadlineNotice
from .order_assignments import assignment_items
from .order_deadlines import order_deadline_items, update_deadline_notice
from .test_order_deadlines import OrderDeadlineTests


class AssignmentAndReceiptTests(APITestCase):
    setUp = OrderDeadlineTests.setUp
    sync = OrderDeadlineTests.sync

    def receipt_order(self, date='2026-11-22'):
        return SupplierOrder.objects.create(company=self.company,supplier=self.factory,status=self.production,
            created_by=self.buyer,customer_order=self.customer,planned_receipt_date=date)

    def prepare_receipts(self):
        self.order.production_due_date=None
        self.order.planned_receipt_date='2026-11-22'
        self.order.save()
        return self.receipt_order()

    def test_reassignment_notifies_only_after_save_and_once_and_opens_correct_order(self):
        url=f'/api/supplier-order/{self.order.pk}/'
        self.assertEqual(OrderAssignmentNotice.objects.count(),0)
        response=self.client.patch(url,{'responsible_id':self.seller.pk})
        self.assertEqual(response.status_code,200,response.data)
        notice=OrderAssignmentNotice.objects.get()
        self.assertEqual(notice.user_id,self.seller.pk)
        self.assertEqual(assignment_items(self.seller)[0]['action']['path'],f'/supplier-orders/{self.order.pk}')
        self.assertEqual(self.client.patch(url,{'responsible_id':self.seller.pk}).status_code,200)
        self.assertEqual(OrderAssignmentNotice.objects.count(),1)
        self.assertEqual(assignment_items(self.buyer),[])
        self.client.force_authenticate(self.seller)
        self.assertEqual(self.client.post('/api/notifications/read/',{'kind':'order_assignment','source_id':notice.pk}).status_code,200)
        self.assertTrue(assignment_items(self.seller)[0]['is_read'])
        self.assertEqual(self.client.post('/api/notifications/hide/',{'kind':'order_assignment','source_id':notice.pk}).status_code,200)
        self.assertEqual(assignment_items(self.seller),[])

    def test_self_assignment_and_old_responsibility_do_not_leave_stale_notifications(self):
        url=f'/api/supplier-order/{self.order.pk}/'
        self.client.patch(url,{'responsible_id':self.seller.pk})
        self.client.patch(url,{'responsible_id':self.buyer.pk})
        self.assertEqual(OrderAssignmentNotice.objects.filter(resolved_at__isnull=True).count(),0)
        self.assertEqual(assignment_items(self.seller),[])

    def test_candidates_are_limited_searchable_and_match_the_order_permissions(self):
        role=AccessRole.objects.create(company=self.company,name='Sales manager only')
        for code in ('orders.customer.view','orders.customer.manage'):
            permission,_=AccessPermission.objects.get_or_create(code=code,defaults={'name':code})
            role.permissions.add(permission)
        self.seller.access_role=role; self.seller.last_name='Иванов'; self.seller.first_name='Иван'
        self.seller.save(update_fields=['access_role','last_name','first_name'])
        for index in range(7): CustomUser.objects.create_user(username=f'candidate{index}',email=f'candidate{index}@group.test',company=self.company,role='manager')
        people=self.client.get('/api/order-responsibles/?kind=supplier').data
        self.assertLessEqual(len(people),5)
        self.assertEqual(self.client.get('/api/order-responsibles/?kind=supplier&q=Иван').data,[])
        self.assertEqual(self.client.get('/api/order-responsibles/?kind=customer&q=Иванов Иван').data[0]['id'],self.seller.pk)
        self.assertEqual(self.client.patch(f'/api/supplier-order/{self.order.pk}/',{'responsible_id':self.seller.pk}).status_code,400)

    def test_customer_assignment_has_customer_link_and_no_supplier_access_required(self):
        self.customer.customer=Counterparty.objects.create(company=self.company,name='Buyer',type='local',is_customer=True)
        self.customer.save()
        self.client.force_authenticate(self.seller)
        result=self.client.patch(f'/api/customer-order/{self.customer.pk}/',{'responsible_id':self.buyer.pk})
        self.assertEqual(result.status_code,200,result.data)
        notice=assignment_items(self.buyer)[0]
        self.assertEqual(notice['action']['path'],f'/customer-orders/{self.customer.pk}')

    def test_same_receipt_date_is_one_notice_and_read_hide_apply_to_all_members(self):
        self.prepare_receipts(); self.sync()
        with patch('core.order_deadlines.timezone.now',return_value=self.instant): items=order_deadline_items(self.buyer)
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]['payload']['order_count'],2)
        self.assertEqual(items[0]['action'],{'path':'/supplier-orders','query':{'planned_receipt_date':'2026-11-22'}})
        update_deadline_notice(self.buyer,items[0]['source_id'])
        notices=OrderDeadlineNotice.objects.filter(user=self.buyer,kind='receipt_late')
        self.assertEqual(notices.filter(read_at__isnull=True).count(),0)
        update_deadline_notice(self.buyer,items[0]['source_id'],hide=True)
        self.assertEqual(notices.filter(hidden_at__isnull=True).count(),0)
        self.sync()
        with patch('core.order_deadlines.timezone.now',return_value=self.instant): self.assertEqual(order_deadline_items(self.buyer),[])

    def test_group_key_survives_membership_changes_and_long_lists_are_abbreviated(self):
        self.prepare_receipts()
        for _ in range(30): self.receipt_order()
        self.sync()
        with patch('core.order_deadlines.timezone.now',return_value=self.instant): item=order_deadline_items(self.buyer)[0]
        self.assertEqual(item['payload']['order_count'],32)
        self.assertEqual(item['message'].count('№'),3)
        self.assertIn('…',item['message'])
        self.order.planned_receipt_date='2026-12-20';self.order.save();self.sync()
        with patch('core.order_deadlines.timezone.now',return_value=self.instant): next_item=order_deadline_items(self.buyer)[0]
        self.assertEqual(item['key'],next_item['key'])
        self.assertEqual(next_item['payload']['order_count'],31)

    def test_dates_filter_all_supplier_orders_and_distinct_linked_customer_orders(self):
        other=self.prepare_receipts()
        third=self.receipt_order('2026-11-21')
        response=self.client.get('/api/supplier-order/?planned_receipt_date=2026-11-22&page_size=1')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['count'],2)
        self.assertEqual(response.data['results'][0]['planned_receipt_date'],'2026-11-22')
        response=self.client.get('/api/customer-order/?supplier_receipt_date=2026-11-22')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['count'],1)
        self.assertEqual(response.data['results'][0]['id'],self.customer.pk)
        self.assertEqual(self.client.get('/api/supplier-order/?planned_receipt_date=wrong').status_code,400)
        self.assertEqual(self.client.get('/api/customer-order/?supplier_receipt_date=wrong').status_code,400)

    def test_receipt_date_range_is_inclusive_and_applies_before_pagination(self):
        self.prepare_receipts()
        self.receipt_order('2026-11-21')
        self.receipt_order('2026-11-25')
        response=self.client.get('/api/supplier-order/?planned_receipt_from=2026-11-21&planned_receipt_to=2026-11-22&page_size=1')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['count'],3)
        self.assertEqual(self.client.get('/api/supplier-order/?planned_receipt_from=2026-11-25').data['count'],1)
        self.assertEqual(self.client.get('/api/supplier-order/?planned_receipt_to=2026-11-21').data['count'],1)
        self.assertEqual(self.client.get('/api/supplier-order/?planned_receipt_from=2026-11-25&planned_receipt_to=2026-11-21').status_code,400)
        self.assertEqual(self.client.get('/api/supplier-order/?planned_receipt_from=invalid').status_code,400)
