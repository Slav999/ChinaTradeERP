from copy import deepcopy
from datetime import date
from decimal import Decimal
from importlib import import_module

from django.apps import apps
from django.utils import timezone
from rest_framework.test import APITestCase

from counterparties.models import Counterparty
from customer_orders.models import CustomerOrderStatus
from products.models import Product
from users.access import ensure_default_access_structure
from users.company_setup import ensure_default_company_directories
from users.models import Company, CustomUser
from warehouse.models import WarehouseStock, StockMovement
from .models import SupplierOrder, SupplierOrderItem, SupplierOrderStatus, SupplierOrderChangeLog


class SupplierReceivingTests(APITestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Warehouse receipt company')
        ensure_default_company_directories(self.company)
        roles = ensure_default_access_structure(self.company)
        self.manager = CustomUser.objects.create_user(username='receipt-manager', email='receipt-manager@example.com',
            company=self.company, access_role=roles['WED manager'])
        self.worker = CustomUser.objects.create_user(username='warehouse-worker', email='warehouse-worker@example.com',
            company=self.company, access_role=roles['Warehouse manager'])
        self.viewer = CustomUser.objects.create_user(username='receipt-viewer', email='receipt-viewer@example.com',
            company=self.company, access_role=roles['Viewer'])
        self.factory = Counterparty.objects.create(company=self.company, name='Factory', type='china', is_supplier=True)
        self.product = Product.objects.create(company=self.company, supplier=self.factory, sku='RECEIPT-001', name='Fabric', is_stock_item=True)
        self.order = SupplierOrder.objects.create(company=self.company, supplier=self.factory,
            status=SupplierOrderStatus.objects.get(company=self.company, code='departed_china'),
            created_by=self.manager, amount_cny=100)
        self.item = SupplierOrderItem.objects.create(order=self.order, product=self.product, quantity=10, unit_price_cny=10)
        self.url = f'/api/supplier-order/{self.order.pk}/'
        self.client.force_authenticate(self.worker)

    def payload(self):
        received=SupplierOrderStatus.objects.get(company=self.company,code='received')
        return {'delivery_date':'2026-01-10','status_id':received.pk,
                'items':[{'id':self.item.pk,'defective_quantity':'2.00'}]}

    def test_existing_fields_receive_order_without_price_access(self):
        response=self.client.patch(self.url,self.payload(),format='json')
        self.assertEqual(response.status_code,200,response.data)
        self.order.refresh_from_db(); self.item.refresh_from_db()
        self.assertEqual(self.order.status.code,'received')
        self.assertEqual(self.order.delivery_date,date(2026,1,10))
        self.assertEqual(self.item.defective_quantity,Decimal('2'))
        self.assertTrue(self.order.has_defects)
        self.assertNotIn('amount_cny',response.data)
        self.assertNotIn('prepayment_amount_cny',response.data)
        self.assertNotIn('prepayment_date',response.data)
        self.assertNotIn('payment_plan',response.data)
        self.assertNotIn('unit_price_cny',response.data['items'][0])
        stock=WarehouseStock.objects.get(product=self.product)
        self.assertEqual(stock.quantity_on_hand,Decimal('8'))
        self.assertEqual(stock.quantity_defective,Decimal('2'))
        self.assertEqual(stock.quantity_expected,Decimal('0'))

    def test_date_and_defects_can_be_saved_before_received_status(self):
        data=self.payload(); data.pop('status_id')
        self.assertEqual(self.client.patch(self.url,data,format='json').status_code,200)
        self.order.refresh_from_db(); self.item.refresh_from_db()
        self.assertEqual(self.order.status.code,'departed_china')
        self.assertEqual(self.item.defective_quantity,Decimal('2'))
        self.assertEqual(WarehouseStock.objects.get(product=self.product).quantity_on_hand,0)

    def test_prices_other_fields_delete_and_arbitrary_status_are_forbidden(self):
        for data in [{'amount_cny':'1'},{'prepayment_amount_cny':'10'},{'shipping_code':'CHANGED'},
                     {'status_id':SupplierOrderStatus.objects.get(company=self.company,code='in_production').pk}]:
            self.assertEqual(self.client.patch(self.url,data,format='json').status_code,403)
        self.assertEqual(self.client.delete(self.url).status_code,403)
        self.assertEqual(self.client.put(self.url,self.payload(),format='json').status_code,403)
        self.assertEqual(self.client.patch(f'/api/supplier-order-items/{self.item.pk}/',{'unit_price_cny':'1'},format='json').status_code,403)
        self.assertEqual(self.client.post(f'/api/supplier-order/{self.order.pk}/supplier-link/').status_code,403)

    def test_duplicate_save_and_later_defect_correction_do_not_double_stock(self):
        self.assertEqual(self.client.patch(self.url,self.payload(),format='json').status_code,200)
        count=self.order.history.count()
        movements=StockMovement.objects.count()
        self.assertEqual(self.client.patch(self.url,self.payload(),format='json').status_code,200)
        self.assertEqual(self.order.history.count(),count)
        self.assertEqual(StockMovement.objects.count(),movements)
        data=self.payload(); data['items'][0]['defective_quantity']='1'
        self.assertEqual(self.client.patch(self.url,data,format='json').status_code,200)
        stock=WarehouseStock.objects.get(product=self.product)
        self.assertEqual(stock.quantity_on_hand,Decimal('9'))
        self.assertEqual(stock.quantity_defective,Decimal('1'))

    def test_invalid_defects_duplicate_items_and_quantity_edit_are_rejected(self):
        for key,value in [('defective_quantity','11'),('defective_quantity','-1'),('quantity','1')]:
            data=self.payload(); data['items'][0][key]=value
            self.assertEqual(self.client.patch(self.url,data,format='json').status_code,400)
        data=self.payload(); data['items'].append(deepcopy(data['items'][0]))
        self.assertEqual(self.client.patch(self.url,data,format='json').status_code,400)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status.code,'departed_china')

    def test_received_requires_date_and_cancelled_order_cannot_change(self):
        data=self.payload(); data['delivery_date']=None
        self.assertEqual(self.client.patch(self.url,data,format='json').status_code,400)
        data=self.payload(); data['delivery_date']='2099-01-01'
        self.assertEqual(self.client.patch(self.url,data,format='json').status_code,400)
        self.order.status=SupplierOrderStatus.objects.get(company=self.company,code='cancelled'); self.order.save()
        self.assertEqual(self.client.patch(self.url,self.payload(),format='json').status_code,400)

    def test_viewer_anonymous_foreign_order_and_foreign_item_are_rejected(self):
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.patch(self.url,self.payload(),format='json').status_code,403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.patch(self.url,self.payload(),format='json').status_code,401)
        self.client.force_authenticate(self.worker)
        other=SupplierOrder.objects.create(company=self.company,supplier=self.factory,status=self.order.status)
        line=SupplierOrderItem.objects.create(order=other,product=self.product,quantity=10)
        data=self.payload(); data['items'][0]['id']=line.pk
        self.assertEqual(self.client.patch(self.url,data,format='json').status_code,400)
        another=Company.objects.create(name='Other receipt company')
        admin=CustomUser.objects.create_user(username='foreign-receiver',email='foreign-receiver@example.com',company=another,is_company_admin=True)
        self.client.force_authenticate(admin)
        self.assertEqual(self.client.patch(self.url,self.payload(),format='json').status_code,404)

    def test_old_separate_receipt_endpoint_is_removed(self):
        self.assertEqual(self.client.post(f'/api/supplier-order/{self.order.pk}/receive/',self.payload(),format='json').status_code,404)


class SupplierStatusCleanupTests(APITestCase):
    def test_old_statuses_move_orders_but_preserve_history_and_customer_new(self):
        company=Company.objects.create(name='Status merge company')
        ensure_default_company_directories(company)
        supplier=Counterparty.objects.create(company=company,name='Factory',type='china',is_supplier=True)
        old_new=SupplierOrderStatus.objects.create(company=company,name='New',code='new')
        old_transit=SupplierOrderStatus.objects.create(company=company,name='In transit',code='in_transit')
        first=SupplierOrder.objects.create(company=company,supplier=supplier,status=old_new)
        second=SupplierOrder.objects.create(company=company,supplier=supplier,status=old_transit)
        migration=import_module('supplier_orders.migrations.0029_supplierorderitem_receipt_comment_and_more')
        migration.simplify_statuses_and_enable_receiving(apps,None)
        first.refresh_from_db(); second.refresh_from_db(); old_new.refresh_from_db()
        self.assertEqual(first.status.code,'awaiting_proforma')
        self.assertEqual(second.status.code,'departed_china')
        self.assertTrue(old_new.is_retired)
        self.assertTrue(SupplierOrderStatus.objects.filter(pk=old_new.pk).exists())
        self.assertTrue(first.history.filter(old_value=str(old_new.pk),new_value=str(first.status_id)).exists())
        self.assertTrue(CustomerOrderStatus.objects.filter(company=company,code='new').exists())
        admin=CustomUser.objects.create_user(username='status-cleanup-admin',email='status-cleanup@example.com',company=company,is_company_admin=True)
        self.client.force_authenticate(admin)
        active=self.client.get('/api/supplier-order-statuses/').data
        self.assertFalse(any(row['code'] in {'new','in_transit'} for row in active))
        all_statuses=self.client.get('/api/supplier-order-statuses/',{'include_retired':'1'}).data
        self.assertTrue(any(row['id']==old_new.pk for row in all_statuses))
        self.assertEqual(self.client.patch(f'/api/supplier-order/{first.pk}/',{'status_id':old_new.pk},format='json').status_code,400)
