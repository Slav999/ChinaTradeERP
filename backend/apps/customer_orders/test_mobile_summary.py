from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from rest_framework.test import APITestCase
from counterparties.models import Counterparty
from customer_orders.models import CustomerOrder, CustomerOrderItem, CustomerOrderStatus
from customer_orders.serializers import CustomerOrderListSerializer, CustomerOrderSerializer
from products.models import Product
from users.models import Company, CustomUser


class CustomerOrderMobileSummaryTests(APITestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Mobile cards', base_currency_code='RUB')
        self.user = CustomUser.objects.create_user(username='cards', email='cards@example.com', company=self.company, is_company_admin=True)
        self.client.force_authenticate(self.user)
        supplier = Counterparty.objects.create(company=self.company, name='Factory', type='china', is_supplier=True)
        self.product = Product.objects.create(name='Product', sku='MOBILE-1', supplier=supplier)
        status = CustomerOrderStatus.objects.create(company=self.company, name='New', color='#123456')
        self.order = CustomerOrder.objects.create(company=self.company, status=status, created_by=self.user, updated_by=self.user)
        self.line = CustomerOrderItem.objects.create(order=self.order, product=self.product, quantity=Decimal('2'), unit_sale_price=Decimal('125.55'), discount_pct=Decimal('0.10'))

    def test_list_total_matches_detail_total_with_line_or_order_discount(self):
        for line_discount, order_discount in [('0.10', '0'), ('0', '0.05')]:
            self.line.discount_pct = Decimal(line_discount)
            self.line.save(update_fields=['discount_pct'])
            self.order.discount_pct = Decimal(order_discount)
            self.order.save(update_fields=['discount_pct'])
            data = self.client.get('/api/customer-order/').data['results'][0]
            detail = CustomerOrderSerializer(self.order, context={'request': SimpleNamespace(user=self.user)}).get_total_after_discount(self.order)
            self.assertEqual(Decimal(str(data['total_after_discount'])), detail)
            self.assertEqual(data['currency_code'], 'RUB')

    def test_list_hides_total_without_sale_price_permission(self):
        with patch('customer_orders.serializers.user_has_permission', return_value=False):
            data = CustomerOrderListSerializer(self.order, context={'request': SimpleNamespace(user=self.user)}).data
        self.assertNotIn('total_after_discount', data)

    def test_prefetch_avoids_per_order_total_queries(self):
        orders = list(CustomerOrder.objects.select_related('company', 'customer', 'status__company').prefetch_related('items__product'))
        with self.assertNumQueries(0):
            data = CustomerOrderListSerializer(orders, many=True, context={'request': SimpleNamespace(user=self.user)}).data
            self.assertEqual(Decimal(str(data[0]['total_after_discount'])), Decimal('225.99'))

    def test_missing_price_uses_existing_product_sale_price_and_empty_order_is_zero(self):
        Product.objects.filter(pk=self.product.pk).update(sale_price=Decimal('80.00'))
        self.line.unit_sale_price = None
        self.line.save(update_fields=['unit_sale_price'])
        self.assertEqual(CustomerOrderListSerializer().get_total_after_discount(self.order), Decimal('144.00'))
        self.line.delete()
        self.assertEqual(CustomerOrderListSerializer().get_total_after_discount(self.order), Decimal('0.00'))
