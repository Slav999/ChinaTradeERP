from importlib import import_module
from django.apps import apps
from rest_framework.test import APITestCase

from counterparties.models import Counterparty
from users.models import Company, CustomUser
from users.company_setup import ensure_default_company_directories, ensure_supplier_workflow_statuses
from .models import SupplierOrderStatus


class SupplierWorkflowDefaultsTests(APITestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Workflow company')
        self.user = CustomUser.objects.create_user(username='workflow-admin', email='workflow@example.com',
            company=self.company, is_company_admin=True)
        self.client.force_authenticate(self.user)
        self.supplier = Counterparty.objects.create(company=self.company, name='Factory', is_supplier=True, type='china')

    def test_standard_and_sample_orders_start_waiting_for_proforma(self):
        ensure_default_company_directories(self.company)
        for is_sample, expected in [(False, 'awaiting_proforma'), (True, 'awaiting_proforma')]:
            response = self.client.post('/api/supplier-order/', {'supplier_id': self.supplier.pk, 'is_sample': is_sample}, format='json')
            self.assertEqual(response.status_code, 201, response.data)
            self.assertEqual(response.data['status']['code'], expected)
        production = SupplierOrderStatus.objects.get(company=self.company, code='in_production')
        response = self.client.post('/api/supplier-order/', {'supplier_id': self.supplier.pk, 'status_id': production.pk}, format='json')
        self.assertEqual(response.data['status']['code'], 'in_production')

    def test_customer_generated_supplier_orders_start_waiting_for_proforma(self):
        from customer_orders.models import CustomerOrder, CustomerOrderItem, CustomerOrderStatus
        from customer_orders.services.create_supplier_orders import create_supplier_orders_for_customer_order
        from products.models import Product
        ensure_default_company_directories(self.company)
        customer = Counterparty.objects.create(company=self.company, name='Buyer', is_customer=True, type='local')
        order = CustomerOrder.objects.create(company=self.company, customer=customer,
            status=CustomerOrderStatus.objects.get(company=self.company, code='new'))
        product = Product.objects.create(company=self.company, supplier=self.supplier, name='Fabric', sku='WF-FABRIC')
        CustomerOrderItem.objects.create(order=order, product=product, quantity=10)
        create_supplier_orders_for_customer_order(order, self.user)
        self.assertEqual(order.supplier_orders.get().status.code, 'awaiting_proforma')

    def test_workflow_seeding_adopts_legacy_statuses_without_renaming_or_duplicates(self):
        waiting = SupplierOrderStatus.objects.create(company=self.company, name='Waiting for Invoice',
            translations={'ru': 'Мой запрос проформы', 'en': 'My proforma request'}, color='#123456')
        proforma = SupplierOrderStatus.objects.create(company=self.company, name='Proforma from Factory')
        payment = SupplierOrderStatus.objects.create(company=self.company, name='Payment Pending', code='')
        migration = import_module('supplier_orders.migrations.0028_supplier_workflow_statuses')
        migration.seed_workflow_statuses(apps, None)
        ensure_supplier_workflow_statuses(self.company)
        self.assertEqual(SupplierOrderStatus.objects.filter(company=self.company).count(), 3)
        waiting.refresh_from_db()
        proforma.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(waiting.code, 'awaiting_proforma')
        self.assertEqual(waiting.name, 'Waiting for Invoice')
        self.assertEqual(waiting.translations['ru'], 'Мой запрос проформы')
        self.assertEqual(waiting.color, '#123456')
        self.assertEqual(proforma.code, 'proforma_received')
        self.assertEqual(payment.code, 'payment_pending')
