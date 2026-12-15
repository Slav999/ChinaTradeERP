from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from users.models import Company, CustomUser
from .serializers import AuditActorField


class AuditActorFieldTests(SimpleTestCase):
    def test_profile_name_order_whitespace_and_legacy_fallback(self):
        field = AuditActorField()
        cases = [
            (' Иван ', ' Петров ', 'Петров Иван'),
            ('Иван', '', 'Иван'),
            ('', 'Петров', 'Петров'),
            (' ', '', 'technical-login'),
        ]
        for first, last, expected in cases:
            with self.subTest(first=first, last=last):
                user = CustomUser(username='technical-login', first_name=first, last_name=last, email='login@example.com')
                self.assertEqual(field.to_representation(user), expected)


class AuditActorApiTests(APITestCase):
    def setUp(self):
        from counterparties.models import Counterparty, CounterpartyChangeLog
        from products.models import Product, ProductChangeLog
        from supplier_orders.models import SupplierOrder, SupplierOrderChangeLog, SupplierOrderStatus
        from customer_orders.models import CustomerOrder, CustomerOrderChangeLog, CustomerOrderStatus
        from users.company_setup import ensure_default_company_directories

        self.company = Company.objects.create(name='Audit display company')
        ensure_default_company_directories(self.company)
        self.actor = CustomUser.objects.create_user(username='technical-login', email='audit@example.com',
            first_name='Иван', last_name='Петров', company=self.company, is_company_admin=True)
        self.client.force_authenticate(self.actor)
        audit = {'created_by':self.actor, 'updated_by':self.actor}
        counterparty = Counterparty.objects.create(company=self.company, name='Factory and buyer', type='china',
            is_supplier=True, is_customer=True, **audit)
        product = Product.objects.create(company=self.company, supplier=counterparty, sku='AUDIT-001', name='Test product', **audit)
        supplier_order = SupplierOrder.objects.create(company=self.company, supplier=counterparty,
            status=SupplierOrderStatus.objects.filter(company=self.company).first(), amount_cny=100, **audit)
        customer_order = CustomerOrder.objects.create(company=self.company, customer=counterparty,
            status=CustomerOrderStatus.objects.filter(company=self.company).first(), **audit)
        self.records = [
            ('counterparties', counterparty, CounterpartyChangeLog, 'counterparty'),
            ('products', product, ProductChangeLog, 'product'),
            ('supplier-order', supplier_order, SupplierOrderChangeLog, 'supplier_order'),
            ('customer-order', customer_order, CustomerOrderChangeLog, 'customer_order'),
        ]
        for _, record, log_model, relation in self.records:
            log_model.objects.create(**{relation:record}, field_name='internal_comment',
                old_value='before', new_value='after', changed_by=self.actor)

    def test_all_history_endpoints_and_card_headers_use_profile_names(self):
        for route, record, _, _ in self.records:
            with self.subTest(route=route):
                response = self.client.get(f'/api/{route}/{record.pk}/history/')
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data[0]['changed_by'], 'Петров Иван')
                response = self.client.get(f'/api/{route}/{record.pk}/')
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data['created_by'], 'Петров Иван')
                self.assertEqual(response.data['updated_by'], 'Петров Иван')

    def test_existing_history_uses_updated_profile_and_null_actor_stays_null(self):
        self.actor.last_name = 'Сидоров'
        self.actor.save(update_fields=['last_name'])
        for route, record, log_model, relation in self.records:
            with self.subTest(route=route):
                response = self.client.get(f'/api/{route}/{record.pk}/history/')
                self.assertEqual(response.data[0]['changed_by'], 'Сидоров Иван')
                log_model.objects.create(**{relation:record}, field_name='internal_comment', old_value='', new_value='System', changed_by=None)
                response = self.client.get(f'/api/{route}/{record.pk}/history/')
                self.assertIsNone(response.data[0]['changed_by'])

    def test_document_deposit_archive_and_stock_authors_use_the_same_name_format(self):
        from counterparties.resources import DocumentSerializer, DepositEntrySerializer
        from products.serializers import ProductListSerializer
        from warehouse.serializers import StockMovementSerializer
        for serializer, field in [(DocumentSerializer, 'uploaded_by'), (DepositEntrySerializer, 'created_by'),
                                  (ProductListSerializer, 'archived_by'), (StockMovementSerializer, 'created_by')]:
            with self.subTest(serializer=serializer.__name__):
                self.assertEqual(serializer().fields[field].to_representation(self.actor), 'Петров Иван')
