import uuid
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from django.test import override_settings
from openpyxl import load_workbook
from rest_framework.test import APITestCase
from users.models import Company, CustomUser, AccessRole, AccessPermission
from products.models import Product, CompanySettings
from counterparties.models import Counterparty, DepositEntry, DepositOffset
from supplier_orders.models import SupplierOrder, SupplierOrderItem, SupplierOrderStatus
from supplier_orders.payment_plan import payment_plan
from supplier_orders.currency import product_purchase_amount
from customer_orders.models import CustomerOrder, CustomerOrderStatus, CustomerOrderItem


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class CurrencyOffsetExportTests(APITestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Currency company', base_currency_code='RUB', language_code='en')
        self.user = CustomUser.objects.create_user(username='currency-admin', email='admin@example.com', company=self.company, role='admin', is_company_admin=True, notification_language='en')
        self.client.force_authenticate(self.user)
        self.settings, _ = CompanySettings.objects.get_or_create(company=self.company)
        self.settings.cny_to_local_rate = Decimal('10'); self.settings.save()
        self.party = Counterparty.objects.create(company=self.company, name='Local partner', type='local', is_supplier=True, is_customer=True, email='partner@example.com')
        self.factory = Counterparty.objects.create(company=self.company, name='Factory', type='china', is_supplier=True, email='factory@example.com')
        self.status = SupplierOrderStatus.objects.create(company=self.company, name='New purchase', code='awaiting_proforma')
        self.order = SupplierOrder.objects.create(company=self.company, supplier=self.party, status=self.status, amount_cny=Decimal('1000'), created_by=self.user)
        self.url = f'/api/counterparties/{self.party.pk}/deposit-offsets/'

    def credit(self, account, amount='300', currency='RUB'):
        return DepositEntry.objects.create(counterparty=self.party, account=account, amount=amount, currency_code=currency, request_id=uuid.uuid4())

    def offset(self, amount='100', currency='RUB', request_id=None):
        return self.client.post(self.url, {'amount':amount,'currency_code':currency,'comment':'Agreement 1','request_id':str(request_id or uuid.uuid4())}, format='json')

    def workbook(self, path, params=None):
        response = self.client.get(path, params or {})
        self.assertEqual(response.status_code, 200, getattr(response,'data',None))
        return load_workbook(BytesIO(b''.join(response.streaming_content)), data_only=False).active

    def test_new_local_and_chinese_orders_freeze_currency_and_rate(self):
        self.assertEqual(self.order.currency_code, 'RUB')
        self.assertEqual(self.order.purchase_to_local_rate, 1)
        chinese = SupplierOrder.objects.create(company=self.company, supplier=self.factory, status=self.status)
        self.assertEqual(chinese.currency_code, 'CNY')
        self.assertEqual(chinese.purchase_to_local_rate, 10)
        self.company.base_currency_code='USD'; self.company.save()
        self.order.amount_cny=900; self.order.save(); self.order.refresh_from_db()
        self.assertEqual(self.order.currency_code,'RUB')
        self.assertEqual(self.order.company_currency_code,'RUB')

    def test_legacy_order_currency_is_not_changed_when_saved(self):
        SupplierOrder.objects.filter(pk=self.order.pk).update(currency_code='CNY')
        self.order.refresh_from_db(); self.order.save(); self.order.refresh_from_db()
        self.assertEqual(self.order.currency_code,'CNY')

    def test_local_order_line_defaults_convert_product_cny_once(self):
        product=Product.objects.create(company=self.company, supplier=self.party, name='Part', sku='P', purchase_price=5)
        line=SupplierOrderItem.objects.create(order=self.order,product=product,quantity=2)
        self.assertEqual(line.unit_price_cny,Decimal('50'))
        self.assertEqual(product_purchase_amount(product,self.order),Decimal('50'))

    def test_local_deposit_uses_only_order_currency_and_refunds_it(self):
        self.credit('supplier','300'); self.credit('supplier','999','CNY')
        result=self.client.post(f'/api/supplier-order/{self.order.pk}/deposit/',{'amount_cny':'100','purpose':'full','request_id':str(uuid.uuid4())},format='json')
        self.assertEqual(result.status_code,200,result.data)
        self.assertEqual(self.party.deposit_balance('RUB','supplier'),Decimal('200'))
        self.assertEqual(self.party.deposit_balance_cny,Decimal('999'))
        self.assertEqual(payment_plan(self.order)['currency_code'],'RUB')
        self.assertEqual(payment_plan(self.order)['deposit_balance_cny'],'200.00')
        self.assertIn('RUB 100.00',self.order.deposit_entries.first().supplier_email.body)
        cancelled=SupplierOrderStatus.objects.create(company=self.company,name='Cancelled purchase',code='cancelled')
        self.order.status=cancelled;self.order.save()
        refund=self.client.post(f'/api/supplier-order/{self.order.pk}/deposit/refund/',{'comment':'Cancelled'},format='json')
        self.assertEqual(refund.status_code,200,refund.data)
        self.assertEqual(self.party.deposit_balance('RUB','supplier'),Decimal('300'))

    def test_local_default_deposit_and_legacy_cny_selector(self):
        self.credit('supplier','20','CNY')
        response=self.client.get(f'/api/counterparties/{self.party.pk}/deposit/')
        self.assertEqual(response.data['currency_code'],'RUB')
        response=self.client.get(f'/api/counterparties/{self.party.pk}/deposit/',{'currency_code':'CNY'})
        self.assertEqual(response.data['balance'],'20.00')

    def test_offset_reduces_both_balances_and_is_idempotent(self):
        self.credit('supplier');self.credit('customer','200')
        key=uuid.uuid4()
        for _ in range(2):
            response=self.offset(request_id=key);self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(self.party.deposit_balance('RUB','supplier'),Decimal('200'))
        self.assertEqual(self.party.deposit_balance('RUB','customer'),Decimal('100'))
        self.assertEqual(DepositOffset.objects.count(),1)
        self.assertEqual(self.party.deposit_entries.filter(purpose='offset').count(),2)
        self.assertEqual(self.offset('99',request_id=key).status_code,400)

    def test_offset_requires_positive_amount_reason_and_same_currency_balances(self):
        self.credit('supplier');self.credit('customer','200','CNY')
        for amount in ['100','-1','0','NaN']:
            self.assertEqual(self.offset(amount).status_code,400)
        self.assertEqual(DepositOffset.objects.count(),0)
        self.credit('customer','30')
        self.assertEqual(self.offset('31').status_code,400)
        response=self.client.post(self.url,{'amount':'1','currency_code':'RUB','comment':'','request_id':str(uuid.uuid4())},format='json')
        self.assertEqual(response.status_code,400)

    def test_offset_reversal_restores_both_balances_once_and_keeps_history(self):
        self.credit('supplier');self.credit('customer')
        self.assertEqual(self.offset().status_code,200)
        entry=DepositOffset.objects.get()
        for _ in range(2):
            response=self.client.post(f'{self.url}{entry.pk}/reverse/',{'comment':'Correction'},format='json')
            self.assertEqual(response.status_code,200,response.data)
        for account in ['supplier','customer']:self.assertEqual(self.party.deposit_balance('RUB',account),Decimal('300'))
        self.assertEqual(entry.entries.count(),4)
        entry.refresh_from_db();self.assertIsNotNone(entry.reversed_at)

    def test_offset_requires_both_roles_and_both_financial_permissions(self):
        self.party.is_customer=False;self.party.save()
        self.assertEqual(self.offset().status_code,400)
        self.party.is_customer=True;self.party.save()
        limited=CustomUser.objects.create_user(username='currency-limited',company=self.company,role='sales')
        self.client.force_authenticate(limited)
        self.assertEqual(self.offset().status_code,403)

    def test_offset_rejects_other_company(self):
        other=Company.objects.create(name='Other')
        user=CustomUser.objects.create_user(username='other-currency-admin',company=other,role='admin',is_company_admin=True)
        self.client.force_authenticate(user)
        self.assertEqual(self.offset().status_code,404)

    def test_counterparty_export_filters_company_and_keeps_formula_text_literal(self):
        self.party.name='=1+1';self.party.save()
        other=Company.objects.create(name='Other export')
        Counterparty.objects.create(company=other,name='Foreign',type='local',is_customer=True)
        sheet=self.workbook('/api/counterparties/export/',{'role':'customer'})
        cells=[cell for row in sheet.iter_rows() for cell in row]
        self.assertFalse(any(cell.value=='Foreign' for cell in cells))
        literal=next(cell for cell in cells if cell.value=='=1+1');self.assertEqual(literal.data_type,'s')
        self.assertEqual(sheet['A1'].fill.fgColor.rgb, '002E465D')
        self.assertIn('A1:J1', {str(value) for value in sheet.merged_cells.ranges})

    def test_product_export_honours_archive_and_price_permissions(self):
        Product.objects.create(company=self.company,supplier=self.factory,name='Active part',sku='A',purchase_price=5)
        Product.objects.create(company=self.company,supplier=self.factory,name='Archived part',sku='B',is_archived=True)
        sheet=self.workbook('/api/products/export/')
        text=[cell.value for row in sheet.iter_rows() for cell in row]
        self.assertIn('Active part',text);self.assertNotIn('Archived part',text)
        sheet=self.workbook('/api/products/export/',{'archive_status':'archived'})
        text=[cell.value for row in sheet.iter_rows() for cell in row]
        self.assertIn('Archived part',text);self.assertNotIn('Active part',text)
        role=AccessRole.objects.create(company=self.company,name='Products only')
        permission,_=AccessPermission.objects.get_or_create(code='products.view',defaults={'name':'View products'})
        role.permissions.add(permission)
        user=CustomUser.objects.create_user(username='export-reader',company=self.company,role='viewer',access_role=role)
        self.client.force_authenticate(user)
        sheet=self.workbook('/api/products/export/')
        text=[cell.value for row in sheet.iter_rows() for cell in row]
        self.assertNotIn('Purchase price, CNY',text);self.assertNotIn('Sale price',text);self.assertNotIn('Cost price',text)

    def test_local_purchase_report_converts_to_cny_equivalent_without_double_conversion(self):
        product=Product.objects.create(company=self.company,supplier=self.party,name='Local product',sku='L',purchase_price=5)
        SupplierOrderItem.objects.create(order=self.order,product=product,quantity=2,unit_price_cny=50)
        sheet=self.workbook('/api/supplier-order/export/')
        header=[cell.value for cell in sheet[6]]
        row=[cell.value for cell in sheet[7]]
        self.assertEqual(row[header.index('Unit price, CNY equivalent')],5)
        self.assertEqual(row[header.index('Total, CNY equivalent')],10)
        self.assertEqual(row[header.index('Total, local')],100)

    def test_customer_purchase_creation_converts_local_lines_once(self):
        status=CustomerOrderStatus.objects.create(company=self.company,name='New sale',code='new')
        sale=CustomerOrder.objects.create(company=self.company,customer=self.party,status=status)
        product=Product.objects.create(company=self.company,supplier=self.party,name='Local sale part',sku='LS',purchase_price=5)
        CustomerOrderItem.objects.create(order=sale,product=product,quantity=2)
        response=self.client.post(f'/api/customer-order/{sale.pk}/create-supplier-orders/')
        self.assertEqual(response.status_code,201,response.data)
        purchase=sale.supplier_orders.get()
        self.assertEqual(purchase.currency_code,'RUB')
        self.assertEqual(purchase.amount_cny,Decimal('100'))
        self.assertEqual(purchase.items.get().unit_price_cny,Decimal('50'))

    def test_offset_cannot_be_relabelled_as_a_manual_adjustment(self):
        self.credit('supplier');self.credit('customer')
        self.assertEqual(self.offset().status_code,200)
        entry=DepositEntry.objects.filter(purpose='offset',account='supplier').get()
        response=self.client.post(f'/api/counterparties/{self.party.pk}/deposit/', {'amount':str(entry.amount),'comment':entry.comment,'request_id':str(entry.request_id)}, format='json')
        self.assertEqual(response.status_code,400)

    def test_saved_rate_preserves_six_decimal_places(self):
        self.settings.cny_to_local_rate=Decimal('0.137625');self.settings.save()
        purchase=SupplierOrder.objects.create(company=self.company,supplier=self.party,status=self.status)
        purchase.refresh_from_db()
        self.assertEqual(purchase.cny_to_local_rate,Decimal('0.137625'))

    def test_full_local_deposit_settles_in_local_currency_and_keeps_cny_balance(self):
        SupplierOrderStatus.objects.create(company=self.company,name='Ready',code='awaiting_shipment')
        self.credit('supplier','1000');self.credit('supplier','500','CNY')
        response=self.client.post(f'/api/supplier-order/{self.order.pk}/deposit/',{'amount_cny':'1000','purpose':'full','request_id':str(uuid.uuid4())},format='json')
        self.assertEqual(response.status_code,200,response.data)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status.code,'awaiting_shipment')
        self.assertEqual(self.party.deposit_balance('RUB','supplier'),0)
        self.assertEqual(self.party.deposit_balance_cny,500)
        self.assertTrue(payment_plan(self.order)['completed']['full'])
        self.assertIn('RUB 1,000.00', self.order.deposit_entries.get().supplier_email.body)

    def test_offset_history_prevents_removing_role_until_reversed(self):
        self.credit('supplier');self.credit('customer')
        self.assertEqual(self.offset('300').status_code,200)
        response=self.client.patch(f'/api/counterparties/{self.party.pk}/',{'is_supplier':False},format='json')
        self.assertEqual(response.status_code,400)

    def test_export_contains_all_matching_records_regardless_of_page(self):
        for n in range(3): Product.objects.create(company=self.company,supplier=self.factory,name=f'Export {n}',sku=f'EX{n}')
        sheet=self.workbook('/api/products/export/',{'page':2,'page_size':1})
        text=[cell.value for row in sheet.iter_rows() for cell in row]
        for n in range(3):self.assertIn(f'Export {n}',text)

    def test_exchange_rate_api_keeps_small_positive_rates_and_rejects_invalid_values(self):
        from products.currency import decimal_rate
        self.assertEqual(decimal_rate('0.137625'),Decimal('0.137625'))
        for value in ['0','-1','NaN','Infinity','broken']:
            self.assertIsNone(decimal_rate(value))

    def test_settings_reject_zero_and_negative_exchange_rates(self):
        for value in ['0','-1']:
            response=self.client.patch(f'/api/settings/{self.settings.pk}/',{'cny_to_local_rate':value},format='json')
            self.assertEqual(response.status_code,400,response.data)

    def test_procurement_can_load_purchase_defaults_without_company_settings_access(self):
        role=AccessRole.objects.create(company=self.company,name='Procurement defaults')
        for code in ['orders.supplier.view','orders.supplier.manage','pricing.purchase.view','pricing.purchase.manage']:
            permission,_=AccessPermission.objects.get_or_create(code=code,defaults={'name':code})
            role.permissions.add(permission)
        user=CustomUser.objects.create_user(username='procurement-defaults',company=self.company,role='viewer',access_role=role)
        self.client.force_authenticate(user)
        response=self.client.get('/api/supplier-order/purchase-defaults/')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(Decimal(response.data['cny_to_local_rate']),Decimal('10'))
        role.permissions.remove(AccessPermission.objects.get(code='pricing.purchase.manage'))
        self.client.force_authenticate(CustomUser.objects.get(pk=user.pk))
        self.assertEqual(self.client.get('/api/supplier-order/purchase-defaults/').status_code,403)

    def test_local_purchase_cannot_be_created_with_an_invalid_legacy_rate(self):
        self.settings.cny_to_local_rate=0;self.settings.save()
        response=self.client.post('/api/supplier-order/',{'supplier_id':self.party.pk,'status_id':self.status.pk,'amount_cny':'100'},format='json')
        self.assertEqual(response.status_code,400,response.data)
        self.assertIn('positive CNY exchange rate',str(response.data))


from rest_framework.test import APITransactionTestCase, APIClient


class OffsetConcurrencyTests(APITransactionTestCase):
    def setUp(self):
        self.company=Company.objects.create(name='Offset concurrency',base_currency_code='RUB')
        self.user=CustomUser.objects.create_user(username='offset-concurrent',company=self.company,is_company_admin=True)
        self.party=Counterparty.objects.create(company=self.company,name='Both roles',type='local',is_supplier=True,is_customer=True)
        for account in ('supplier','customer'):
            DepositEntry.objects.create(counterparty=self.party,account=account,currency_code='RUB',amount=100,request_id=uuid.uuid4())

    def run_parallel(self, keys):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections
        barrier=Barrier(2)
        def submit(key):
            try:
                client=APIClient();client.force_authenticate(CustomUser.objects.get(pk=self.user.pk))
                barrier.wait(timeout=10)
                response=client.post(f'/api/counterparties/{self.party.pk}/deposit-offsets/',{'amount':'80','currency_code':'RUB','comment':'Agreement','request_id':str(key)},format='json')
                return response.status_code
            finally: connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as executor:
            return list(executor.map(submit,keys))

    def test_concurrent_offsets_cannot_overdraw_either_deposit(self):
        self.assertEqual(sorted(self.run_parallel([uuid.uuid4(),uuid.uuid4()])),[200,400])
        for account in ('supplier','customer'):self.assertEqual(self.party.deposit_balance('RUB',account),20)
        self.assertEqual(DepositOffset.objects.count(),1)

    def test_concurrent_retries_record_only_one_pair(self):
        key=uuid.uuid4()
        self.assertEqual(self.run_parallel([key,key]),[200,200])
        self.assertEqual(DepositOffset.objects.count(),1)
        self.assertEqual(DepositEntry.objects.filter(purpose='offset').count(),2)
