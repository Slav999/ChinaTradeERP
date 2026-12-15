"""Anonymised reproduction of customer order 15's actual settlement history.

All writes run against Django's isolated test database, never the original order.
"""
import uuid
from decimal import Decimal

from rest_framework.test import APITestCase

from . import test_payments as payment_fixtures
from .models import CustomerOrder, CustomerOrderItem, CustomerOrderPayment
from counterparties.models import DepositEntry


class Order15RegressionTests(APITestCase):
    setUp_base = payment_fixtures.CustomerPaymentTests.setUp
    post = payment_fixtures.CustomerPaymentTests.post
    file = payment_fixtures.CustomerPaymentTests.file

    def topup(self, amount):
        return DepositEntry.objects.create(counterparty=self.customer,amount=amount,currency_code='KZT',account='customer',
            comment='Test top-up',request_id=uuid.uuid4(),created_by=self.user)

    def setUp(self):
        self.setUp_base()
        self.company.base_currency_code='KZT';self.company.save(update_fields=['base_currency_code'])
        self.status.code='completed';self.status.save(update_fields=['code'])
        self.order.order_number='15';self.order.save(update_fields=['order_number'])
        self.line.quantity=Decimal('3');self.line.unit_sale_price=Decimal('3426.54');self.line.save()
        deposits={}
        for old_id,amount,original in [(13,'720.38',None),(14,'-720.38',13),(15,'720.38',None),(16,'-720.38',15)]:
            deposits[old_id]=DepositEntry.objects.create(counterparty=self.customer,customer_order=self.order,
                currency_code='KZT',account='customer',amount=amount,purpose='reversal' if original else 'refund',
                reversal_of=deposits.get(original),comment='Imported regression history',request_id=uuid.uuid4(),created_by=self.user)
        self.historical={}
        for old_id,kind,method,amount,reversal,auto_credit,deposit in [
            (6,'payment','cash','11000.00',None,None,None),
            (7,'to_deposit','deposit','-720.38',None,6,13),
            (8,'reversal','deposit','720.38',7,None,14),
            (9,'to_deposit','deposit','-720.38',None,None,15),
            (10,'reversal','deposit','720.38',9,None,16),
            (11,'reversal','cash','-11000.00',6,None,None),
            (12,'payment','cash','3999.98',None,None,None),
        ]:
            self.historical[old_id]=CustomerOrderPayment.objects.create(order=self.order,kind=kind,method=method,
                amount=amount,currency_code='KZT',payment_date='2026-11-24',request_id=uuid.uuid4(),
                request_signature='regression-snapshot',reversal_of=self.historical.get(reversal),
                auto_credit_for=self.historical.get(auto_credit),deposit_entry=deposits.get(deposit),created_by=self.user)

    def summary(self):
        response=self.client.get(self.url)
        self.assertEqual(response.status_code,200,response.data)
        return response.data['summary']

    def settle(self, excess='0.00', **kwargs):
        response=self.post(amount=str(Decimal('6279.64')+Decimal(excess)),**kwargs)
        self.assertEqual(response.status_code,200,response.data)
        return response

    def second_order_use_deposit(self, amount='500.00'):
        second=CustomerOrder.objects.create(company=self.company,customer=self.customer,status=self.status,created_by=self.user)
        CustomerOrderItem.objects.create(order=second,product=self.product,quantity=1,unit_sale_price=amount)
        response=self.client.post(f'/api/customer-order/{second.pk}/payments/',{'action':'deposit','amount':amount,'request_id':str(uuid.uuid4())})
        self.assertEqual(response.status_code,200,response.data)
        return second

    def test_actual_baseline_and_completed_status_are_consistent_across_apis(self):
        summary=self.summary()
        self.assertEqual(summary['original_total'],'10279.62')
        self.assertEqual(summary['paid'],'3999.98')
        self.assertEqual(summary['balance'],'6279.64')
        self.assertEqual(summary['deposit_balance'],'0.00')
        self.assertEqual(summary['status'],'partial')
        detail=self.client.get(f'/api/customer-order/{self.order.pk}/').data
        self.assertEqual(detail['status']['code'],'completed')
        self.assertEqual(Decimal(str(detail['total_after_discount'])),Decimal('10279.62'))
        listed=self.client.get('/api/customer-order/').data['results'][0]
        self.assertEqual(Decimal(str(listed['total_after_discount'])),Decimal('10279.62'))

    def test_exact_balance_settles_without_one_cent_residual(self):
        response=self.settle()
        self.assertEqual(response.data['summary']['paid'],'10279.62')
        self.assertEqual(response.data['summary']['balance'],'0.00')
        self.assertEqual(response.data['summary']['status'],'paid')
        self.assertEqual(response.data['summary']['deposit_balance'],'0.00')

    def test_overpayment_opt_out_and_retry_respect_the_historical_reversals(self):
        request_id=str(uuid.uuid4())
        response=self.settle('500',request_id=request_id)
        self.assertEqual(response.data['summary']['deposit_balance'],'500.00')
        credit=self.order.payments.get(auto_credit_for__request_id=request_id)
        response=self.post('reverse',None,original_id=credit.pk,comment='Do not credit')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['overpayment'],'500.00')
        response=self.settle('500',request_id=request_id)
        self.assertEqual(response.data['summary']['deposit_balance'],'0.00')
        self.assertEqual(response.data['summary']['overpayment'],'500.00')

    def test_new_overpayment_uses_net_paid_not_gross_historical_receipts(self):
        response=self.post(amount='11000')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['paid'],'10279.62')
        self.assertEqual(response.data['summary']['deposit_balance'],'4720.36')

    def test_latest_payment_can_be_reversed_without_resurrecting_old_credits(self):
        response=self.post('reverse',None,original_id=self.historical[12].pk,comment='Incorrect payment')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['paid'],'0.00')
        self.assertEqual(response.data['summary']['deposit_balance'],'0.00')
        self.assertEqual(response.data['summary']['balance'],'10279.62')

    def test_already_reversed_rows_and_reversals_cannot_be_reversed_again(self):
        for old_id in [6,7,8,9,10,11]:
            with self.subTest(old_id=old_id):
                self.assertEqual(self.post('reverse',None,original_id=self.historical[old_id].pk,comment='Again').status_code,400)
        self.assertEqual(self.summary()['paid'],'3999.98')

    def test_compensation_on_partial_payment_does_not_increase_existing_debt(self):
        response=self.post('compensation','999.98',comment='Defect')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['original_total'],'10279.62')
        self.assertEqual(response.data['summary']['total'],'9279.64')
        self.assertEqual(response.data['summary']['paid'],'3000.00')
        self.assertEqual(response.data['summary']['balance'],'6279.64')

    def test_compensation_after_settlement_keeps_no_debt(self):
        self.settle()
        response=self.post('compensation','500',comment='Defect')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['total'],'9779.62')
        self.assertEqual(response.data['summary']['paid'],'9779.62')
        self.assertEqual(response.data['summary']['balance'],'0.00')
        self.assertEqual(self.order.payments.get(kind='compensation').order_total_snapshot,Decimal('10279.62'))

    def test_used_overpayment_does_not_block_later_defect_compensation(self):
        self.settle('500')
        second=self.second_order_use_deposit()
        response=self.post('compensation','1000',comment='Defect after deposit was used')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['paid'],'9279.62')
        self.assertEqual(response.data['summary']['balance'],'0.00')
        self.assertEqual(self.client.get(f'/api/customer-order/{second.pk}/payments/').data['summary']['paid'],'500.00')

    def test_compensation_credit_can_be_used_in_another_order_and_cannot_be_undone_afterwards(self):
        self.settle()
        response=self.post('compensation','500',method='deposit',comment='Defect')
        self.assertEqual(response.status_code,200,response.data)
        operation=self.order.payments.get(kind='compensation')
        second=self.second_order_use_deposit()
        self.assertEqual(self.post('reverse',None,original_id=operation.pk,comment='Error').status_code,400)
        self.assertEqual(self.summary()['compensation_total'],'500.00')
        self.assertEqual(self.client.get(f'/api/customer-order/{second.pk}/payments/').data['summary']['paid'],'500.00')

    def test_ordinary_refund_differs_from_defect_compensation(self):
        response=self.post('refund','999.98',comment='Return advance')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['original_total'],'10279.62')
        self.assertEqual(response.data['summary']['paid'],'3000.00')
        self.assertEqual(response.data['summary']['balance'],'7279.62')

    def test_bank_payment_requires_proof_and_saves_it_on_test_storage(self):
        self.assertEqual(self.post(amount='6279.64',method='bank').status_code,400)
        response=self.settle(method='bank',files=[self.file()])
        self.assertEqual(response.data['summary']['balance'],'0.00')
        self.assertEqual(self.order.attachments.count(),1)

    def test_empty_deposit_cannot_be_used_but_topup_and_return_work(self):
        self.assertEqual(self.post('deposit','500').status_code,400)
        self.topup('500')
        response=self.post('deposit','500')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['balance'],'5779.64')
        operation=self.order.payments.get(kind='deposit')
        response=self.post('reverse',None,original_id=operation.pk,comment='Return deposit')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['balance'],'6279.64')
        self.assertEqual(response.data['summary']['deposit_balance'],'500.00')

    def test_cancel_and_restore_do_not_require_a_new_order(self):
        url=f'/api/customer-order/{self.order.pk}/'
        self.assertEqual(self.client.patch(url,{'status_id':self.cancelled.pk}).status_code,200)
        self.assertEqual(self.post(amount='100').status_code,400)
        self.assertEqual(self.client.patch(url,{'status_id':self.status.pk}).status_code,200)
        self.assertEqual(self.settle().data['summary']['balance'],'0.00')
