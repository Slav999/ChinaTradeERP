from decimal import Decimal

from rest_framework.test import APITestCase

from counterparties.models import Counterparty
from products.models import CompanySettings, Product, ProductCategory
from supplier_orders.models import SupplierOrder, SupplierOrderStatus
from users.company_setup import (
    DEFAULT_COUNTERPARTY_STATUSES, DEFAULT_CUSTOMER_ORDER_STATUSES,
    DEFAULT_SUPPLIER_ORDER_STATUSES, ensure_default_company_directories,
)
from users.models import Company, CompanyMembership, CustomUser


class SetupExplanationTests(APITestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Setup explanations', china_warehouse_address='Old warehouse')
        ensure_default_company_directories(self.company)
        self.user = CustomUser.objects.create_user(
            username='setup-explanations', email='setup-explanations@example.com',
            company=self.company, is_company_admin=True, is_email_verified=True,
        )
        CompanyMembership.objects.get_or_create(user=self.user, company=self.company, defaults={'status': 'active'})
        self.client.force_authenticate(self.user)

    def test_new_default_address_does_not_rewrite_shipped_or_received_orders(self):
        supplier = Counterparty.objects.create(company=self.company, name='Factory', is_supplier=True, type='china')
        orders = [SupplierOrder.objects.create(
            company=self.company, supplier=supplier, shipping_address='Old warehouse',
            status=SupplierOrderStatus.objects.get(company=self.company, code=code),
        ) for code in ['awaiting_proforma', 'shipped', 'received']]
        response = self.client.post('/api/settings/', {'company_china_warehouse_address': 'New warehouse'})
        self.assertEqual(response.status_code, 200, response.data)
        self.company.refresh_from_db()
        self.assertEqual(self.company.china_warehouse_address, 'New warehouse')
        for order in orders:
            order.refresh_from_db()
            self.assertEqual(order.shipping_address, 'Old warehouse')

    def test_all_standard_statuses_use_the_selected_language_in_api(self):
        endpoints = [
            ('/api/supplier-order-statuses/', DEFAULT_SUPPLIER_ORDER_STATUSES),
            ('/api/customer-order-statuses/', DEFAULT_CUSTOMER_ORDER_STATUSES),
            ('/api/counterparty-statuses/', DEFAULT_COUNTERPARTY_STATUSES),
        ]
        for language, position in [('ru', 2), ('en', 1)]:
            self.user.notification_language = language
            self.user.save(update_fields=['notification_language'])
            for url, defaults in endpoints:
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200, response.data)
                rows = response.data['results'] if isinstance(response.data, dict) else response.data
                by_code = {row['code']: row['display_name'] for row in rows}
                for row in defaults:
                    self.assertEqual(by_code[row[0]], row[position], (url, language, row[0]))

    def test_zero_packaging_and_category_markup_are_valid(self):
        settings, _ = CompanySettings.objects.get_or_create(company=self.company)
        for field, value in {
            'cny_to_local_rate': '10', 'usd_to_local_rate': '500',
            'logistics_cost_per_kg_usd': '2', 'internal_logistics_pct': '0.1',
            'packaging_pct': '0', 'retail_tax_pct': '0', 'acquiring_pct': '0', 'margin_pct': '0.5',
        }.items():
            setattr(settings, field, Decimal(value))
        supplier = Counterparty.objects.create(company=self.company, name='Pricing factory', is_supplier=True, type='china')
        product = Product(company=self.company, supplier=supplier, purchase_price=Decimal('10'), weight_kg=Decimal('1'))
        self.assertEqual(product.calculate_cost_price(settings), Decimal('1210.00'))
        self.assertEqual(product.calculate_sale_price(settings), Decimal('1815'))
        product.category = ProductCategory.objects.create(company=self.company, name='No markup', margin_pct=Decimal('0'))
        self.assertEqual(product.calculate_sale_price(settings), Decimal('1210'))
        product.category.margin_pct = None
        self.assertEqual(product.calculate_sale_price(settings), Decimal('1815'))
