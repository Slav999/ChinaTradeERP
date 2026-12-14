import io
import tempfile
import uuid
from decimal import Decimal
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

from django.core import mail
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase, APITransactionTestCase, APIClient
from django.db import connections

from counterparties.models import Counterparty, DepositEntry
from products.models import Product
from users.models import Company, CustomUser, AccessRole, AccessPermission
from .models import CustomerOrder, CustomerOrderStatus, CustomerOrderItem, CustomerOrderPayment, CustomerOrderAttachment


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', DEFAULT_FROM_EMAIL='erp@example.test')
class CustomerPaymentTests(APITestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Buyer payments', base_currency_code='RUB')
        self.user = CustomUser.objects.create_user(username='payments', email='payments@example.test', company=self.company, is_company_admin=True, first_name='Ivan', last_name='Petrov')
        self.client.force_authenticate(self.user)
        self.customer = Counterparty.objects.create(company=self.company, name='Buyer', is_customer=True, email='buyer@example.test')
        factory = Counterparty.objects.create(company=self.company, name='Factory', is_supplier=True)
        self.product = Product.objects.create(name='Product', sku='PAY-1', supplier=factory)
        self.status = CustomerOrderStatus.objects.create(company=self.company, name='New', code='new')
        self.cancelled = CustomerOrderStatus.objects.create(company=self.company, name='Cancelled', code='cancelled')
        self.order = CustomerOrder.objects.create(company=self.company, customer=self.customer, status=self.status, created_by=self.user, updated_by=self.user)
        self.line = CustomerOrderItem.objects.create(order=self.order, product=self.product, quantity=2, unit_sale_price=250)
        self.url = f'/api/customer-order/{self.order.pk}/payments/'
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        storage = patch.object(CustomerOrderAttachment._meta.get_field('private_file'), 'storage', FileSystemStorage(location=self.temp.name))
        storage.start(); self.addCleanup(storage.stop)
        scanner = patch('supplier_orders.uploads.scan_file')
        scanner.start(); self.addCleanup(scanner.stop)

    def file(self, name='payment.png'):
        buffer = io.BytesIO(); Image.new('RGB', (10,10), 'white').save(buffer, format='PNG')
        return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/png')

    def post(self, action='payment', amount='100.00', **extra):
        data = {'action':action, 'request_id':str(uuid.uuid4()), 'method':'cash', **extra}
        if amount is not None: data['amount'] = amount
        return self.client.post(self.url, data, format='multipart')

    def topup(self, amount='300.00'):
        return DepositEntry.objects.create(counterparty=self.customer, amount=amount, currency_code='RUB', account='customer', comment='Top-up', request_id=uuid.uuid4(), created_by=self.user)

    def test_bank_requires_document_and_cash_does_not(self):
        self.assertEqual(self.post(method='bank').status_code,400)
        self.assertEqual(self.post().status_code,200)
        response=self.post(method='bank',files=[self.file(),self.file('receipt.png')])
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['paid'],'200.00')
        self.assertEqual(response.data['summary']['balance'],'300.00')
        self.assertEqual(response.data['summary']['status'],'partial')
        self.assertEqual(self.order.attachments.filter(category='payment').count(),2)
        self.assertEqual(CustomerOrderPayment.objects.count(),2)

    def test_deposit_plus_cash_settles_order_without_new_cash_for_deposit(self):
        self.topup()
        response=self.post('deposit','300.00')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(self.customer.deposit_balance('RUB','customer'),Decimal('0'))
        response=self.post(amount='200.00')
        self.assertEqual(response.data['summary']['status'],'paid')
        self.assertEqual(response.data['summary']['balance'],'0.00')
        self.assertEqual(self.order.payments.filter(kind='payment').count(),1)
        self.assertEqual(self.order.deposit_entries.get().amount,Decimal('-300'))
        self.assertTrue(self.order.history.filter(field_name='customer_payment').exists())
        self.assertTrue(self.customer.history.filter(field_name='deposit_customer').exists())

    def test_duplicate_requests_do_not_charge_again_and_changed_payload_rejected(self):
        request_id=str(uuid.uuid4()); self.topup()
        self.assertEqual(self.post('deposit','100',request_id=request_id).status_code,200)
        self.assertEqual(self.post('deposit','100.00',request_id=request_id).status_code,200)
        self.assertEqual(self.post('deposit','120',request_id=request_id).status_code,400)
        self.assertEqual(self.order.payments.count(),1)
        self.assertEqual(self.customer.deposit_balance('RUB','customer'),Decimal('200'))

    def test_insufficient_deposit_and_amount_above_order_balance_are_rejected(self):
        self.topup('700')
        self.assertEqual(self.post('deposit','501').status_code,400)
        self.assertEqual(self.post('deposit','500').status_code,200)
        self.assertEqual(self.post('deposit','1').status_code,400)

    def test_overpayment_is_automatically_transferred_and_used_credit_cannot_be_reversed(self):
        response=self.post(amount='600')
        self.assertEqual(response.status_code,200,response.data)
        operation=response.data['operations'][0]['id']
        self.assertEqual(response.data['summary']['overpayment'],'0.00')
        self.assertEqual(self.customer.deposit_balance('RUB','customer'),Decimal('100'))
        self.customer.deposit_entries.create(amount='-100',currency_code='RUB',account='customer',comment='Used',request_id=uuid.uuid4())
        self.assertEqual(self.post('reverse',None,original_id=operation,comment='Error').status_code,400)

    def test_overpayment_retries_do_not_duplicate_deposit(self):
        request_id=str(uuid.uuid4())
        first=self.post(amount='600',request_id=request_id)
        second=self.post(amount='600.00',request_id=request_id)
        self.assertEqual(second.status_code,200,second.data)
        self.assertEqual(first.data['summary'],second.data['summary'])
        self.assertEqual(self.order.payments.count(),2)
        self.assertEqual(self.customer.deposit_balance('RUB','customer'),Decimal('100'))
        self.assertEqual(self.order.payments.get(kind='to_deposit').auto_credit_for_id,self.order.payments.get(kind='payment').pk)

    def test_automatic_credit_can_be_opted_out_without_reallocating_on_refresh_or_retry(self):
        request_id=str(uuid.uuid4())
        response=self.post(amount='600',request_id=request_id)
        credit=response.data['operations'][0]['id']
        response=self.post('reverse',None,original_id=credit,comment='Do not credit')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['overpayment'],'100.00')
        self.assertEqual(self.customer.deposit_balance('RUB','customer'),Decimal('0'))
        self.assertEqual(self.client.get(self.url).data['summary']['overpayment'],'100.00')
        self.assertEqual(self.post(amount='600',request_id=request_id).data['summary']['overpayment'],'100.00')
        self.assertEqual(self.customer.deposit_balance('RUB','customer'),Decimal('0'))
        # A later payment allocates only the new excess, respecting the opt-out.
        response=self.post(amount='25')
        self.assertEqual(response.data['summary']['overpayment'],'100.00')
        self.assertEqual(self.customer.deposit_balance('RUB','customer'),Decimal('25'))

    def test_reversing_original_payment_reverses_its_unspent_automatic_credit_atomically(self):
        self.post(amount='600')
        original=self.order.payments.get(kind='payment')
        response=self.post('reverse',None,original_id=original.pk,comment='Incorrect payment')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['paid'],'0.00')
        self.assertEqual(self.customer.deposit_balance('RUB','customer'),Decimal('0'))
        self.assertEqual(self.order.payments.filter(kind='reversal').count(),2)

    def test_used_automatic_credit_blocks_original_reversal_without_partial_updates(self):
        self.post(amount='600')
        original=self.order.payments.get(kind='payment')
        self.customer.deposit_entries.create(amount='-100',currency_code='RUB',account='customer',comment='Used elsewhere',request_id=uuid.uuid4())
        response=self.post('reverse',None,original_id=original.pk,comment='Incorrect payment')
        self.assertEqual(response.status_code,400)
        self.assertEqual(self.order.payments.filter(kind='reversal').count(),0)
        self.assertEqual(self.client.get(self.url).data['summary']['paid'],'500.00')

    def test_partial_cash_plus_deposit_then_bank_overpayment_allocates_only_excess(self):
        self.topup('100')
        self.post('deposit','100')
        self.post(amount='100')
        response=self.post(amount='350',method='bank',files=[self.file()])
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['paid'],'500.00')
        self.assertEqual(response.data['summary']['deposit_balance'],'50.00')
        self.assertEqual(response.data['summary']['status'],'paid')

    def test_partial_refund_prevents_original_reversal_and_keeps_auto_credit_unchanged(self):
        self.post(amount='600')
        original=self.order.payments.get(kind='payment')
        self.post('refund','100',comment='Partial refund')
        response=self.post('reverse',None,original_id=original.pk,comment='Incorrect payment')
        self.assertEqual(response.status_code,400)
        self.assertEqual(self.order.payments.filter(kind='reversal').count(),0)
        self.assertEqual(self.customer.deposit_balance('RUB','customer'),Decimal('100'))

    def test_reversal_is_typed_correctly_and_cannot_itself_be_reversed(self):
        response=self.post(amount='100')
        original=self.order.payments.get(kind='payment')
        response=self.post('reverse',None,original_id=original.pk,comment='Mistake')
        self.assertEqual(response.status_code,200,response.data)
        operation=response.data['operations'][0]
        self.assertEqual(operation['kind'],'reversal')
        self.assertEqual(self.post('reverse',None,original_id=operation['id'],comment='Reverse reversal').status_code,400)

    def test_cancel_restore_and_deposit_return_preserve_history(self):
        self.topup()
        response=self.post('deposit','300')
        operation=response.data['operations'][0]['id']
        response=self.client.patch(f'/api/customer-order/{self.order.pk}/',{'status_id':self.cancelled.pk})
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(self.post().status_code,400)
        response=self.post('reverse',None,original_id=operation,comment='Cancelled order')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(self.customer.deposit_balance('RUB','customer'),Decimal('300'))
        self.assertEqual(response.data['summary']['paid'],'0.00')
        self.assertEqual(self.post('reverse',None,original_id=operation,comment='Again').status_code,400)
        self.assertEqual(self.client.patch(f'/api/customer-order/{self.order.pk}/',{'status_id':self.status.pk}).status_code,200)
        self.assertEqual(self.post('deposit','300').status_code,200)

    def test_refund_and_reversal_require_reason_and_cannot_make_paid_negative(self):
        response=self.post(amount='100')
        original=response.data['operations'][0]['id']
        self.assertEqual(self.post('refund','100').status_code,400)
        self.assertEqual(self.post('refund','101',comment='Return').status_code,400)
        response=self.post('refund','100',comment='Return')
        refund=response.data['operations'][0]['id']
        self.assertEqual(response.data['summary']['paid'],'0.00')
        self.assertEqual(self.post('reverse',None,original_id=original,comment='Mistake').status_code,400)
        self.assertEqual(self.post('reverse',None,original_id=refund,comment='Refund cancelled').status_code,200)
        self.assertEqual(self.post('reverse',None,original_id=original,comment='Mistake').status_code,200)

    def test_order_discount_and_item_changes_recalculate_balance(self):
        self.post(amount='100')
        self.order.discount_pct=Decimal('.10');self.order.save()
        self.assertEqual(self.client.get(self.url).data['summary']['balance'],'350.00')
        self.line.quantity=4;self.line.save()
        self.assertEqual(self.client.get(self.url).data['summary']['balance'],'800.00')

    def test_other_company_cannot_access_or_reverse_payments(self):
        self.post()
        company=Company.objects.create(name='Other',base_currency_code='RUB')
        outsider=CustomUser.objects.create_user(username='outsider',email='outsider@example.test',company=company,is_company_admin=True)
        self.client.force_authenticate(outsider)
        self.assertEqual(self.client.get(self.url).status_code,404)
        self.assertEqual(self.post().status_code,404)

    def test_financial_permissions_and_private_payment_files(self):
        self.post(method='bank',files=[self.file()])
        file=CustomerOrderAttachment.objects.get()
        download=f'/api/customer-order/{self.order.pk}/attachments/{file.pk}/download/'
        response=self.client.get(download)
        self.assertEqual(response.status_code,200)
        # Close streaming resources without request_finished closing APITestCase's
        # outer database transaction. Middleware may wrap file_to_stream.
        for close in response._resource_closers:
            close()
        response._resource_closers.clear()
        role=AccessRole.objects.create(company=self.company,name='Without amounts')
        role.permissions.set([AccessPermission.objects.get_or_create(code=code,defaults={'name':code})[0] for code in ['orders.customer.view','orders.customer.manage']])
        self.user.is_company_admin=False;self.user.access_role=role;self.user.save()
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(self.url).status_code,403)
        self.assertEqual(self.client.get(download).status_code,403)
        self.assertEqual(self.client.delete(f'/api/customer-order/{self.order.pk}/attachments/{file.pk}/').status_code,403)
        self.assertEqual(self.client.get(f'/api/customer-order/{self.order.pk}/').data['attachments'],[])
        self.assertFalse(any(row['field_name']=='customer_payment' for row in self.client.get(f'/api/customer-order/{self.order.pk}/history/').data))

    def test_customer_change_and_order_deletion_are_blocked_after_payment(self):
        self.post()
        customer=Counterparty.objects.create(company=self.company,name='Another',is_customer=True)
        self.assertEqual(self.client.patch(f'/api/customer-order/{self.order.pk}/',{'customer_id':customer.pk}).status_code,400)
        self.assertEqual(self.client.delete(f'/api/customer-order/{self.order.pk}/').status_code,400)

    def test_sent_pdf_is_exact_email_attachment_and_retained_after_order_changes(self):
        response=self.client.post(f'/api/customer-order/{self.order.pk}/send/')
        self.assertEqual(response.status_code,200,response.data)
        snapshot=CustomerOrderAttachment.objects.get(category='sent_pdf')
        self.assertEqual(snapshot.delivery_status,'sent')
        with snapshot.private_file.open('rb') as file: original=file.read()
        self.assertEqual(mail.outbox[0].attachments[0][1],original)
        self.assertEqual(snapshot.document_amount,Decimal('500'))
        self.line.unit_sale_price=400;self.line.save()
        self.assertEqual(self.client.post(f'/api/customer-order/{self.order.pk}/send/').status_code,200)
        self.assertEqual(self.order.attachments.filter(category='sent_pdf').count(),2)
        with snapshot.private_file.open('rb') as file:self.assertEqual(file.read(),original)

    def test_failed_send_retains_pdf_without_setting_sent_date(self):
        with patch('customer_orders.views.EmailMessage.send',side_effect=RuntimeError('Offline')):
            response=self.client.post(f'/api/customer-order/{self.order.pk}/send/')
        self.assertEqual(response.status_code,502)
        snapshot=CustomerOrderAttachment.objects.get()
        self.assertEqual(snapshot.delivery_status,'failed')
        self.order.refresh_from_db();self.assertIsNone(self.order.sent_at)

    def test_customer_deposit_available_when_counterparty_also_supplier(self):
        self.customer.is_supplier=True;self.customer.save()
        self.topup()
        response=self.client.get(f'/api/counterparties/{self.customer.pk}/deposit/?account=customer')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['currency_code'],'RUB')
        self.assertEqual(response.data['balance'],'300.00')
        self.assertEqual(self.post('deposit','100').status_code,200)


class CustomerCompensationTests(APITestCase):
    setUp = CustomerPaymentTests.setUp
    post = CustomerPaymentTests.post
    file = CustomerPaymentTests.file
    topup = CustomerPaymentTests.topup

    def test_cash_compensation_preserves_original_order_and_does_not_create_debt(self):
        self.post(amount='500')
        response=self.post('compensation','100',comment='Defective goods')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['original_total'],'500.00')
        self.assertEqual(response.data['summary']['compensation_total'],'100.00')
        self.assertEqual(response.data['summary']['total'],'400.00')
        self.assertEqual(response.data['summary']['paid'],'400.00')
        self.assertEqual(response.data['summary']['balance'],'0.00')
        self.assertEqual(response.data['summary']['status'],'paid')
        operation=self.order.payments.get(kind='compensation')
        self.assertEqual(operation.amount,Decimal('-100'))
        self.assertEqual(operation.adjustment_amount,Decimal('100'))
        self.assertEqual(operation.order_total_snapshot,Decimal('500'))
        self.line.refresh_from_db();self.assertEqual(self.line.unit_sale_price,Decimal('250'))

    def test_compensation_works_after_original_overpayment_was_used_in_another_order(self):
        self.post(amount='550')
        second=CustomerOrder.objects.create(company=self.company,customer=self.customer,status=self.status,created_by=self.user)
        CustomerOrderItem.objects.create(order=second,product=self.product,quantity=2,unit_sale_price=250)
        response=self.client.post(f'/api/customer-order/{second.pk}/payments/',{'action':'deposit','amount':'50','request_id':str(uuid.uuid4())})
        self.assertEqual(response.status_code,200,response.data)
        response=self.post('compensation','100',comment='Defect found later')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['balance'],'0.00')
        self.assertEqual(response.data['summary']['paid'],'400.00')
        self.assertEqual(self.customer.deposit_balance('RUB','customer'),Decimal('0'))
        self.assertEqual(self.client.get(f'/api/customer-order/{second.pk}/payments/').data['summary']['paid'],'50.00')
        self.assertFalse(hasattr(self.order.payments.get(kind='to_deposit'),'reversal'))

    def test_compensation_to_deposit_is_separate_from_existing_deposit(self):
        self.post(amount='500')
        response=self.post('compensation','100',method='deposit',comment='Agreed compensation')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['deposit_balance'],'100.00')
        self.assertEqual(response.data['summary']['balance'],'0.00')
        entry=self.customer.deposit_entries.get()
        self.assertEqual(entry.purpose,'compensation')
        self.assertEqual(entry.customer_order_id,self.order.pk)

    def test_compensation_requires_reason_and_bank_document(self):
        self.post(amount='500')
        self.assertEqual(self.post('compensation','100').status_code,400)
        self.assertEqual(self.post('compensation','100',method='bank',comment='Defect').status_code,400)
        response=self.post('compensation','100',method='bank',comment='Defect',files=[self.file()])
        self.assertEqual(response.status_code,200,response.data)
        attachment=self.order.attachments.get()
        self.assertEqual(attachment.payment.kind,'compensation')
        self.assertEqual(attachment.document_amount,Decimal('-100'))

    def test_repeated_compensation_request_does_not_reduce_value_or_credit_twice(self):
        self.post(amount='500')
        request_id=str(uuid.uuid4())
        for _ in range(2):
            response=self.post('compensation','100',method='deposit',comment='Defect',request_id=request_id)
            self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(self.order.payments.filter(kind='compensation').count(),1)
        self.assertEqual(response.data['summary']['compensation_total'],'100.00')
        self.assertEqual(self.customer.deposit_balance('RUB','customer'),Decimal('100'))

    def test_compensation_cannot_exceed_paid_or_remaining_order_value(self):
        self.post(amount='100')
        self.assertEqual(self.post('compensation','101',comment='Defect').status_code,400)
        response=self.post('compensation','100',comment='Defect')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['balance'],'400.00')
        self.assertEqual(self.post('compensation','1',comment='Defect').status_code,400)

    def test_full_compensation_leaves_no_debt_and_remains_settled(self):
        self.post(amount='500')
        response=self.post('compensation','500',comment='Full refund for defect')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['total'],'0.00')
        self.assertEqual(response.data['summary']['paid'],'0.00')
        self.assertEqual(response.data['summary']['status'],'paid')
        self.assertEqual(self.post('compensation','1',comment='Another claim').status_code,400)

    def test_reversing_compensation_restores_value_and_settlement(self):
        self.post(amount='500')
        self.post('compensation','100',comment='Defect')
        original=self.order.payments.get(kind='compensation')
        response=self.post('reverse',None,original_id=original.pk,comment='Incorrect compensation')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['compensation_total'],'0.00')
        self.assertEqual(response.data['summary']['total'],'500.00')
        self.assertEqual(response.data['summary']['paid'],'500.00')
        self.assertEqual(response.data['summary']['balance'],'0.00')

    def test_spent_compensation_credit_prevents_reversal_without_partial_changes(self):
        self.post(amount='500')
        self.post('compensation','100',method='deposit',comment='Defect')
        operation=self.order.payments.get(kind='compensation')
        self.customer.deposit_entries.create(amount='-100',currency_code='RUB',account='customer',comment='Used later',request_id=uuid.uuid4())
        response=self.post('reverse',None,original_id=operation.pk,comment='Mistake')
        self.assertEqual(response.status_code,400)
        self.assertEqual(self.client.get(self.url).data['summary']['compensation_total'],'100.00')

    def test_compensation_for_deposit_paid_order_does_not_block_later_cash_correction(self):
        self.topup('500')
        self.post('deposit','500')
        self.assertEqual(self.post('compensation','100',comment='Defect').status_code,200)
        self.post(amount='10')
        original=self.order.payments.get(kind='payment')
        response=self.post('reverse',None,original_id=original.pk,comment='Mistake')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['summary']['paid'],'400.00')
        self.assertEqual(response.data['summary']['balance'],'0.00')

    def test_deposit_method_cannot_bypass_payment_or_refund_rules(self):
        self.assertEqual(self.post('payment','100',method='deposit').status_code,400)
        self.assertEqual(self.post('refund','100',method='deposit',comment='Refund').status_code,400)


class ConcurrentCustomerPaymentTests(APITransactionTestCase):
    setUp = CustomerPaymentTests.setUp

    def parallel_payments(self, request_ids):
        def submit(request_id):
            try:
                client=APIClient();client.force_authenticate(self.user)
                response=client.post(self.url,{'action':'payment','method':'cash','amount':'600','request_id':str(request_id)},format='json')
                return response.status_code, response.data
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as executor:
            results=list(executor.map(submit,request_ids))
        for status,data in results:self.assertEqual(status,200,data)

    def test_simultaneous_duplicate_payment_credits_deposit_once(self):
        request_id=uuid.uuid4()
        self.parallel_payments([request_id,request_id])
        self.assertEqual(self.order.payments.filter(kind='payment').count(),1)
        self.assertEqual(self.order.payments.filter(kind='to_deposit').count(),1)
        self.assertEqual(self.customer.deposit_balance('RUB','customer'),Decimal('100'))

    def test_simultaneous_distinct_payments_allocate_only_the_actual_total_excess(self):
        self.parallel_payments([uuid.uuid4(),uuid.uuid4()])
        self.assertEqual(self.order.payments.filter(kind='payment').count(),2)
        self.assertEqual(self.customer.deposit_balance('RUB','customer'),Decimal('700'))
        from .payments import payment_summary
        self.assertEqual(payment_summary(self.order)['paid'],'500.00')
