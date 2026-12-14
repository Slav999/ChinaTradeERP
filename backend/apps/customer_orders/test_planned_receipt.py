from datetime import date
import io

from django.core.management import call_command

from rest_framework.test import APITestCase

from counterparties.models import Counterparty
from customer_orders.models import CustomerOrder, CustomerOrderStatus
from customer_orders.services.planned_receipt import sync_customer_planned_receipt
from supplier_orders.models import SupplierOrder, SupplierOrderStatus
from users.models import Company, CustomUser, AccessRole, AccessPermission


class PlannedReceiptTests(APITestCase):
    def setUp(self):
        self.company = Company.objects.create(name='ETA company')
        self.user = CustomUser.objects.create_user(username='eta-manager', email='eta@example.com',
            company=self.company, is_company_admin=True)
        self.client.force_authenticate(self.user)
        customer = Counterparty.objects.create(company=self.company, name='Buyer', is_customer=True, type='local')
        self.factory = Counterparty.objects.create(company=self.company, name='Factory', is_supplier=True, type='china')
        customer_status = CustomerOrderStatus.objects.create(company=self.company, name='New', code='new')
        self.status = SupplierOrderStatus.objects.create(company=self.company, name='Production', code='in_production')
        self.cancelled = SupplierOrderStatus.objects.create(company=self.company, name='Cancelled', code='cancelled')
        self.customer = CustomerOrder.objects.create(company=self.company, customer=customer, status=customer_status)
        self.supplier = SupplierOrder.objects.create(company=self.company, supplier=self.factory,
            customer_order=self.customer, status=self.status)

    def update(self, supplier=None, **values):
        supplier = supplier or self.supplier
        response = self.client.patch(f'/api/supplier-order/{supplier.pk}/', values, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.customer.refresh_from_db()

    def test_supplier_date_syncs_and_is_visible_without_supplier_access(self):
        self.update(planned_receipt_date='2026-12-10', production_due_date='2026-12-01')
        self.assertEqual(self.customer.planned_receipt_date, date(2026, 12, 10))
        self.assertEqual(self.customer.production_due_date, date(2026, 12, 1))
        self.assertEqual(self.customer.history.get(field_name='planned_receipt_date').new_value, '2026-12-10')
        role = AccessRole.objects.create(company=self.company, name='Customer orders only')
        permission, _ = AccessPermission.objects.get_or_create(code='orders.customer.view', defaults={'name':'View customer orders'})
        role.permissions.add(permission)
        salesperson = CustomUser.objects.create_user(username='sales-eta', email='sales-eta@example.com',
            company=self.company, access_role=role, role='viewer')
        self.client.force_authenticate(salesperson)
        detail = self.client.get(f'/api/customer-order/{self.customer.pk}/')
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data['planned_receipt_date'], '2026-12-10')
        self.assertEqual(detail.data['production_due_date'], '2026-12-01')
        self.assertTrue(detail.data['planned_receipt_date_from_suppliers'])
        self.assertEqual(self.client.get(f'/api/supplier-order/{self.supplier.pk}/').status_code, 403)

    def test_latest_date_and_clearing_are_synchronized(self):
        other = SupplierOrder.objects.create(company=self.company, supplier=self.factory, customer_order=self.customer, status=self.status)
        self.update(planned_receipt_date='2026-12-10')
        self.update(other, planned_receipt_date='2026-12-20')
        self.assertEqual(self.customer.planned_receipt_date, date(2026, 12, 20))
        self.update(planned_receipt_date='2026-12-01')
        self.assertEqual(self.customer.planned_receipt_date, date(2026, 12, 20))
        self.update(other, planned_receipt_date=None)
        self.assertEqual(self.customer.planned_receipt_date, date(2026, 12, 1))
        response = self.client.patch(f'/api/supplier-order/{self.supplier.pk}/', {'planned_receipt_date':''}, format='multipart')
        self.assertEqual(response.status_code, 200, response.data)
        self.customer.refresh_from_db()
        self.assertIsNone(self.customer.planned_receipt_date)

    def test_cancellation_and_deletion_recalculate_date(self):
        other = SupplierOrder.objects.create(company=self.company, supplier=self.factory, customer_order=self.customer, status=self.status)
        self.update(planned_receipt_date='2026-12-10')
        self.update(other, planned_receipt_date='2026-12-20')
        self.update(other, status_id=self.cancelled.pk)
        self.assertEqual(self.customer.planned_receipt_date, date(2026, 12, 10))
        self.update(other, status_id=self.status.pk)
        self.assertEqual(self.customer.planned_receipt_date, date(2026, 12, 20))
        self.assertEqual(self.client.delete(f'/api/supplier-order/{other.pk}/').status_code, 204)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.planned_receipt_date, date(2026, 12, 10))
        self.assertEqual(self.client.delete(f'/api/supplier-order/{self.supplier.pk}/').status_code, 204)
        self.customer.refresh_from_db()
        self.assertIsNone(self.customer.planned_receipt_date)

    def test_customer_edit_cannot_override_supplier_date(self):
        self.update(planned_receipt_date='2026-12-10')
        response = self.client.patch(f'/api/customer-order/{self.customer.pk}/',
            {'planned_receipt_date':'2027-01-01','internal_comment':'Reviewed'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.planned_receipt_date, date(2026, 12, 10))
        self.assertEqual(self.customer.internal_comment, 'Reviewed')

    def test_unlinked_customer_order_date_remains_editable(self):
        self.supplier.delete()
        response = self.client.patch(f'/api/customer-order/{self.customer.pk}/', {'planned_receipt_date':'2026-12-10'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data['planned_receipt_date_from_suppliers'])
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.planned_receipt_date, date(2026, 12, 10))

    def test_production_deadline_uses_latest_active_date_and_clears(self):
        other = SupplierOrder.objects.create(company=self.company, supplier=self.factory,
            customer_order=self.customer, status=self.status)
        self.update(production_due_date='2026-12-05')
        self.update(other, production_due_date='2026-12-15')
        self.assertEqual(self.customer.production_due_date, date(2026, 12, 15))
        self.update(other, status_id=self.cancelled.pk)
        self.assertEqual(self.customer.production_due_date, date(2026, 12, 5))
        self.update(other, status_id=self.status.pk)
        self.assertEqual(self.customer.production_due_date, date(2026, 12, 15))
        response = self.client.patch(f'/api/supplier-order/{other.pk}/', {'production_due_date':''}, format='multipart')
        self.assertEqual(response.status_code, 200, response.data)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.production_due_date, date(2026, 12, 5))
        self.assertEqual(self.client.delete(f'/api/supplier-order/{self.supplier.pk}/').status_code, 204)
        self.customer.refresh_from_db()
        self.assertIsNone(self.customer.production_due_date)

    def test_customer_cannot_overwrite_supplier_production_deadline(self):
        self.update(production_due_date='2026-12-05')
        response = self.client.patch(f'/api/customer-order/{self.customer.pk}/',
            {'production_due_date':'2027-01-01', 'internal_comment':'Checked deadline'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.production_due_date, date(2026, 12, 5))
        self.assertEqual(self.customer.internal_comment, 'Checked deadline')
        self.assertEqual(self.customer.history.get(field_name='production_due_date').new_value, '2026-12-05')

    def test_sync_cannot_write_into_another_company(self):
        other_company = Company.objects.create(name='Other ETA company')
        sync_customer_planned_receipt(self.customer.pk, other_company.pk, self.user)
        self.customer.refresh_from_db()
        self.assertIsNone(self.customer.planned_receipt_date)

    def test_existing_linked_dates_are_backfilled_without_duplicate_history(self):
        self.supplier.planned_receipt_date = date(2026, 12, 30)
        self.supplier.production_due_date = date(2026, 12, 10)
        self.supplier.save()
        call_command('sync_customer_receipt_dates', stdout=io.StringIO())
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.planned_receipt_date, date(2026, 12, 30))
        self.assertEqual(self.customer.production_due_date, date(2026, 12, 10))
        call_command('sync_customer_receipt_dates', stdout=io.StringIO())
        self.assertEqual(self.customer.history.filter(field_name='planned_receipt_date').count(), 1)
        self.assertEqual(self.customer.history.filter(field_name='production_due_date').count(), 1)
