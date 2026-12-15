import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from chat.models import ChatAvailability
from users.models import AccessRole, AccessPermission, CustomUser, Company, CompanyMembership
from supplier_orders.models import SupplierOrderLink, SupplierSubmission, SupplierSubmissionNotice
from supplier_orders.supplier_portal import notify_procurement, procurement_recipients
from . import test_order_deadlines as fixtures
from .models import OrderAssignmentNotice
from .notification_recipients import work_recipient
from .order_assignments import assignment_items, record_assignment
from .order_deadlines import deadline_events


class WorkNotificationTests(APITestCase):
    setUp = fixtures.OrderDeadlineTests.setUp
    sync = fixtures.OrderDeadlineTests.sync

    def leave(self):
        return ChatAvailability.objects.create(company=self.company,user=self.buyer,on_leave=True,substitute=self.seller)

    def test_supplier_reply_prefers_current_owner_over_creator_and_link_author(self):
        self.order.responsible=self.seller;self.order.save()
        link=SupplierOrderLink.objects.create(order=self.order,token_hash='a'*64,created_by=self.buyer)
        submission=SupplierSubmission.objects.create(link=link,request_id=uuid.uuid4())
        notify_procurement(submission)
        self.assertEqual(list(submission.notices.values_list('user_id',flat=True)),[self.seller.pk])

    def test_deadline_and_supplier_reply_are_routed_to_eligible_substitute(self):
        self.leave()
        active=self.sync()
        self.assertEqual(set(active.values_list('user_id',flat=True)),{self.seller.pk})
        link=SupplierOrderLink.objects.create(order=self.order,token_hash='b'*64,created_by=self.buyer)
        submission=SupplierSubmission.objects.create(link=link,request_id=uuid.uuid4())
        notify_procurement(submission)
        self.assertEqual(list(submission.notices.values_list('user_id',flat=True)),[self.seller.pk])

    def test_substitute_cannot_receive_data_without_required_financial_permission(self):
        self.leave()
        role=AccessRole.objects.create(company=self.company,name='Buyer with amounts')
        codes=['orders.supplier.view','orders.supplier.manage','pricing.purchase.view']
        role.permissions.set([AccessPermission.objects.get_or_create(code=code,defaults={'name':code})[0] for code in codes])
        self.buyer.access_role=role;self.buyer.save()
        self.assertEqual(procurement_recipients(self.company.pk,[self.buyer.pk],tuple(codes)),{self.buyer.pk})
        role.permissions.remove(AccessPermission.objects.get(code='pricing.purchase.view'))
        self.assertIsNone(work_recipient(self.company.pk,self.buyer.pk,tuple(codes)))

    def test_substitute_in_another_company_or_on_leave_is_not_used(self):
        row=self.leave()
        other=Company.objects.create(name='Other')
        outsider=CustomUser.objects.create_user(username='other-worker',email='other@worker.test',company=other,is_company_admin=True)
        row.substitute=outsider;row.save()
        required=('orders.supplier.view','orders.supplier.manage')
        self.assertEqual(work_recipient(self.company.pk,self.buyer.pk,required),self.buyer)
        row.substitute=self.seller;row.save()
        ChatAvailability.objects.create(company=self.company,user=self.seller,on_leave=True,substitute=self.buyer)
        self.assertEqual(work_recipient(self.company.pk,self.buyer.pk,required),self.buyer)

    def test_assignment_to_absent_manager_informs_substitute_with_correct_title(self):
        self.leave()
        record_assignment(self.order,self.seller)
        self.assertEqual(OrderAssignmentNotice.objects.get().user_id,self.seller.pk)
        item=assignment_items(self.seller)[0]
        self.assertIn('замещаемому',item['title'])
        self.assertEqual(item['action']['path'],f'/supplier-orders/{self.order.pk}')

    def test_return_from_leave_resolves_delegated_deadline(self):
        row=self.leave();self.sync()
        row.on_leave=False;row.save()
        self.assertEqual(set(self.sync().values_list('user_id',flat=True)),{self.buyer.pk})

    def test_receipt_warning_stays_active_during_one_day_grace_period(self):
        self.order.production_due_date=None
        self.order.planned_receipt_date=self.instant.date()
        self.order.save()
        first=self.sync().get()
        next_day=self.sync(1).get()
        self.assertEqual(next_day.pk,first.pk)
        self.assertEqual(next_day.kind,'receipt_check')
        self.assertEqual(set(self.sync(2).values_list('kind',flat=True)),{'receipt_late'})

    def test_pagination_counts_all_unread_and_reaches_older_items(self):
        self.order.production_due_date=None;self.order.save()
        OrderAssignmentNotice.objects.bulk_create([OrderAssignmentNotice(company=self.company,user=self.buyer,supplier_order=self.order) for _ in range(65)])
        first=self.client.get('/api/notifications/').data
        self.assertEqual(first['unread_count'],65)
        self.assertEqual(len(first['results']),50)
        self.assertTrue(first['has_more'])
        second=self.client.get('/api/notifications/',{'offset':first['next_offset']}).data
        self.assertEqual(len(second['results']),15)
        self.assertFalse(second['has_more'])
        self.assertFalse(set(row['key'] for row in first['results']) & set(row['key'] for row in second['results']))
        oldest=second['results'][-1]
        self.assertEqual(self.client.post('/api/notifications/read/',{'kind':oldest['kind'],'source_id':oldest['source_id']}).status_code,200)
        self.assertEqual(self.client.get('/api/notifications/').data['unread_count'],64)
        self.assertEqual(self.client.post('/api/notifications/read-all/').status_code,200)
        self.assertEqual(self.client.get('/api/notifications/').data['unread_count'],0)

    def test_pagination_rejects_invalid_offset_or_limit(self):
        for params in [{'offset':-1},{'limit':0},{'limit':101},{'offset':'bad'}]:
            self.assertEqual(self.client.get('/api/notifications/',params).status_code,400)
