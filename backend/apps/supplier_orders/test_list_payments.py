import uuid
from decimal import Decimal
from django.utils import timezone
from rest_framework.test import APITestCase
from users.models import Company, CustomUser
from counterparties.models import Counterparty, DepositEntry
from products.models import Product
from .models import SupplierOrder, SupplierOrderStatus, SupplierPaymentRequest, SupplierPaymentReceipt, SupplierOrderItem
from .payment_plan import settled_amount, received_prepayment
from .payment_cards import payment_amount
from .list_payments import with_payment_balance


class ListPaymentBalanceTests(APITestCase):
    def setUp(self):
        self.company=Company.objects.create(name='Balance list')
        self.user=CustomUser.objects.create_user(username='money',email='money@list.test',company=self.company,is_company_admin=True)
        self.factory=Counterparty.objects.create(company=self.company,name='Factory',is_supplier=True,type='china')
        self.status=SupplierOrderStatus.objects.create(company=self.company,name='Production',code='in_production')
        self.order=SupplierOrder.objects.create(company=self.company,supplier=self.factory,status=self.status,amount_cny=Decimal('500'),prepayment_amount_cny=Decimal('100'),created_by=self.user)
        self.client.force_authenticate(self.user)

    def credit(self,amount,purpose='prepayment',**extra):
        return DepositEntry.objects.create(counterparty=self.factory,order=self.order,amount=Decimal(amount),purpose=purpose,request_id=uuid.uuid4(),comment='test',**extra)

    def pay(self,amount,purpose,receipt_amount=None):
        payment=SupplierPaymentRequest.objects.create(order=self.order,purpose=purpose,amount_cny=amount,completed_at=timezone.now(),token_hash=uuid.uuid4().hex,order_number=self.order.order_number,supplier_name=self.factory.name,supplier_id_snapshot=self.factory.pk,recipient_email='factory@test.test')
        if receipt_amount is not None: SupplierPaymentReceipt.objects.create(payment_request=payment,amount_cny=receipt_amount,request_id=uuid.uuid4())
        return payment

    def assert_projection(self):
        row=with_payment_balance(SupplierOrder.objects.filter(pk=self.order.pk)).get()
        self.assertEqual(row.balance_to_pay_cny,max(payment_amount(self.order)-settled_amount(self.order),Decimal('0')))
        self.assertEqual(row.has_received_prepayment,received_prepayment(self.order) is not None)
        return row

    def test_cash_deposit_final_payment_and_reversal_match_existing_calculation(self):
        self.assert_projection()
        advance=self.credit('-40')
        self.pay('60','prepayment')
        self.assertEqual(self.assert_projection().balance_to_pay_cny,Decimal('400'))
        balance=self.credit('-100','balance')
        self.pay('300','balance')
        self.assertEqual(self.assert_projection().balance_to_pay_cny,Decimal('0'))
        self.credit('100','refund',reversal_of=balance)
        self.assertEqual(self.assert_projection().balance_to_pay_cny,Decimal('100'))

    def test_latest_receipt_amount_and_fallback_item_total(self):
        self.order.amount_cny=None; self.order.save()
        product=Product.objects.create(name='Test',sku='B-1',supplier=self.factory,purchase_price=Decimal('250'))
        SupplierOrderItem.objects.create(order=self.order,product=product,quantity=2,unit_price_cny=Decimal('250'))
        self.pay('100','prepayment',receipt_amount=Decimal('90'))
        self.assertEqual(self.assert_projection().balance_to_pay_cny,Decimal('410'))

    def test_filter_is_server_side_and_prices_remain_private(self):
        self.credit('-100')
        data=self.client.get('/api/supplier-order/?prepaid_balance=1').data
        self.assertEqual(data['count'],1)
        self.assertEqual(Decimal(data['results'][0]['balance_to_pay_cny']),Decimal('400'))
        self.pay('400','balance')
        self.assertEqual(self.client.get('/api/supplier-order/?prepaid_balance=1').data['count'],0)
        viewer=CustomUser.objects.create_user(username='viewer-money',email='viewer@list.test',company=self.company,role='viewer')
        self.client.force_authenticate(viewer)
        self.assertEqual(self.client.get('/api/supplier-order/?prepaid_balance=1').status_code,403)
        row=self.client.get('/api/supplier-order/').data['results'][0]
        self.assertNotIn('balance_to_pay_cny',row)
