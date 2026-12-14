import io
import uuid
import smtplib
from decimal import Decimal
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models.deletion import ProtectedError
from django.test import override_settings
from django.core import mail
from rest_framework.test import APITestCase, APIClient, APITransactionTestCase

from counterparties.models import CounterpartyDocument, DepositEntry
from .models import SupplierOrder, SupplierPaymentRequest, SupplierOrderStatus
from .payment_plan import payment_plan
from . import test_payment_portal as payment_tests


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', DEFAULT_FROM_EMAIL='erp@example.com')
class DepositTests(APITestCase):
    setUp = payment_tests.PaymentPortalTests.setUp
    picture = staticmethod(payment_tests.PaymentPortalTests.picture)
    submit = payment_tests.PaymentPortalTests.submit

    def top_up(self, amount='1000'):
        return self.staff.post(f'/api/counterparties/{self.supplier.pk}/deposit/',
            {'amount_cny': amount, 'comment': 'Opening balance', 'request_id': str(uuid.uuid4())}, format='json')

    def apply(self, amount='300', purpose='full', request_id=None):
        return self.staff.post(f'/api/supplier-order/{self.order.pk}/deposit/',
            {'amount_cny': amount, 'purpose': purpose, 'request_id': str(request_id or uuid.uuid4())}, format='json')

    def prepare(self, purpose='full'):
        response = self.staff.post(self.url, {'purpose': purpose}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.client.credentials(HTTP_AUTHORIZATION='Payment ' + response.data['fragment'].split('=', 1)[1])
        return SupplierPaymentRequest.objects.get(pk=response.data['payment_id'])

    def test_partial_deposit_reduces_transfer_and_revokes_old_link(self):
        self.assertEqual(self.top_up('300').status_code, 200)
        self.assertEqual(self.apply().status_code, 200)
        self.assertEqual(self.supplier.deposit_balance_cny, Decimal('0'))
        self.assertEqual(self.client.get(self.public_url).status_code, 404)
        payment = self.prepare()
        self.assertEqual(payment.amount_cny, Decimal('1700'))
        self.assertEqual(self.submit(execute_email=False).status_code, 201)
        self.assertEqual(self.apply('1').status_code, 400)

    def test_deposit_and_cash_prepayment_count_as_whole_stage(self):
        self.order.prepayment_amount_cny = Decimal('300')
        self.order.save()
        self.top_up('200')
        self.assertEqual(self.apply('200', 'prepayment').status_code, 200)
        self.assertEqual(self.prepare('prepayment').amount_cny, Decimal('100'))
        self.assertEqual(self.submit(execute_email=False).status_code, 201)
        self.order.refresh_from_db()
        plan = payment_plan(self.order)
        self.assertEqual(Decimal(plan['received_prepayment_cny']), Decimal('300'))
        self.assertEqual(self.prepare('balance').amount_cny, Decimal('1700'))

    def test_deposit_only_prepayment_and_balance_without_receipts(self):
        self.order.prepayment_amount_cny = Decimal('300')
        self.order.save()
        self.top_up('2500')
        self.assertEqual(self.apply('300', 'prepayment').status_code, 200)
        self.order.refresh_from_db()
        self.assertIsNotNone(self.order.prepayment_date)
        self.assertEqual(self.order.status.code, 'in_production')
        self.assertEqual(self.apply('1700', 'balance').status_code, 200)
        self.order.refresh_from_db()
        self.assertIsNotNone(self.order.payment_date)
        self.assertEqual(self.order.status.code, 'awaiting_shipment')
        self.assertEqual(self.supplier.deposit_balance_cny, Decimal('500'))
        self.assertEqual(self.staff.post(self.url, {'purpose':'balance'}, format='json').status_code, 400)

    def test_deposit_only_full_payment_and_idempotency(self):
        self.top_up('2000')
        request_id = uuid.uuid4()
        self.assertEqual(self.apply('2000', request_id=request_id).status_code, 200)
        self.assertEqual(self.apply('2000', request_id=request_id).status_code, 200)
        self.assertEqual(self.order.deposit_entries.count(), 1)
        self.order.refresh_from_db()
        self.assertIsNotNone(self.order.payment_date)
        self.assertEqual(self.staff.post(self.url).status_code, 400)

    def test_partial_deposit_for_balance_after_deposit_only_advance(self):
        self.order.prepayment_amount_cny = Decimal('300')
        self.order.save()
        self.top_up('500')
        self.assertEqual(self.apply('300', 'prepayment').status_code, 200)
        self.assertEqual(self.apply('200', 'balance').status_code, 200)
        payment = self.prepare('balance')
        self.assertEqual(payment.amount_cny, Decimal('1500'))
        self.assertEqual(self.submit(execute_email=False).status_code, 201)
        self.order.refresh_from_db()
        from .payment_plan import settled_amount
        self.assertEqual(settled_amount(self.order), Decimal('2000'))
        self.assertEqual(self.staff.patch(f'/api/supplier-order/{self.order.pk}/', {'amount_cny':'1999'}, format='json').status_code, 400)

    def test_overdraw_and_overpayment_are_rejected(self):
        self.top_up('100')
        for amount in ['0', '-1', '101', 'NaN', '1.001']:
            self.assertEqual(self.apply(amount).status_code, 400, amount)
        self.top_up('5000')
        self.assertEqual(self.apply('2001').status_code, 400)
        self.assertEqual(self.apply('10', 'balance').status_code, 400)

    def test_adjustment_is_idempotent_and_requires_reason(self):
        url = f'/api/counterparties/{self.supplier.pk}/deposit/'
        payload = {'amount_cny':'100', 'comment':'Refund for defects', 'request_id': str(uuid.uuid4())}
        self.assertEqual(self.staff.post(url, payload, format='json').status_code, 200)
        self.assertEqual(self.staff.post(url, payload, format='json').status_code, 200)
        self.assertEqual(self.supplier.deposit_balance_cny, Decimal('100'))
        payload['amount_cny'] = '200'
        self.assertEqual(self.staff.post(url, payload, format='json').status_code, 400)
        self.assertEqual(self.top_up('-101').status_code, 400)

    def test_supplier_prepayment_and_settled_total_are_protected(self):
        self.top_up()
        self.apply()
        url = f'/api/supplier-order/{self.order.pk}/'
        for values in [{'supplier_id':self.supplier.pk + 1000}, {'prepayment_amount_cny':'100'}, {'amount_cny':'299'}]:
            self.assertEqual(self.staff.patch(url, values, format='json').status_code, 400)

    def test_cancelled_order_refund_is_explicit_and_idempotent(self):
        self.top_up()
        self.apply()
        url = f'/api/supplier-order/{self.order.pk}/deposit/refund/'
        self.assertEqual(self.staff.post(url, {'comment':'Agreed'}, format='json').status_code, 400)
        cancelled = SupplierOrderStatus.objects.create(company=self.company, name='Cancelled', code='cancelled')
        self.order.status = cancelled
        self.order.save()
        self.assertEqual(self.supplier.deposit_balance_cny, Decimal('700'))
        self.assertEqual(self.staff.post(url, {'comment':'Agreed'}, format='json').status_code, 200)
        self.assertEqual(self.staff.post(url, {'comment':'Agreed'}, format='json').status_code, 200)
        self.assertEqual(self.supplier.deposit_balance_cny, Decimal('1000'))
        self.assertEqual(self.staff.patch(f'/api/supplier-order/{self.order.pk}/', {'status_id':self.status.pk}, format='json').status_code, 200)
        self.assertEqual(self.apply('300').status_code, 200)
        self.assertEqual(self.supplier.deposit_balance_cny, Decimal('700'))

    def test_other_company_and_viewer_cannot_access_or_spend_deposit(self):
        client = APIClient()
        client.force_authenticate(self.other)
        self.assertEqual(client.get(f'/api/counterparties/{self.supplier.pk}/deposit/').status_code, 404)
        self.assertEqual(client.post(f'/api/supplier-order/{self.order.pk}/deposit/', {}).status_code, 404)
        client.force_authenticate(self.viewer)
        self.assertEqual(client.post(f'/api/counterparties/{self.supplier.pk}/deposit/', {}).status_code, 403)

    def cancel_refund_reopen(self):
        cancelled, _ = SupplierOrderStatus.objects.get_or_create(company=self.company, code='cancelled', defaults={'name':'Cancelled'})
        url = f'/api/supplier-order/{self.order.pk}/'
        self.assertEqual(self.staff.patch(url, {'status_id':cancelled.pk}, format='json').status_code, 200)
        self.assertEqual(self.staff.post(url + 'deposit/refund/', {'comment':'Supplier confirmed'}, format='json').status_code, 200)
        self.assertEqual(self.staff.patch(url, {'status_id':self.status.pk}, format='json').status_code, 200)
        self.order.refresh_from_db()

    def test_full_deposit_order_can_be_cancelled_and_restored_repeatedly(self):
        self.top_up('2000')
        for _ in range(3):
            self.assertEqual(self.apply('2000').status_code, 200)
            self.order.refresh_from_db()
            self.assertIsNotNone(self.order.payment_date)
            self.assertEqual(payment_plan(self.order)['deposit_used']['full'], '2000.00')
            self.cancel_refund_reopen()
            self.assertIsNone(self.order.payment_date)
            self.assertEqual(self.supplier.deposit_balance_cny, Decimal('2000'))
            self.assertEqual(Decimal(payment_plan(self.order)['deposit_used']['full']), Decimal('0'))
            self.assertEqual(Decimal(payment_plan(self.order)['stage_due']['full']), Decimal('2000'))
        self.assertEqual(self.order.deposit_entries.filter(purpose='refund').count(), 3)
        self.assertEqual(self.prepare().amount_cny, Decimal('2000'))

    def test_refund_does_not_erase_cash_and_new_transfer_settles_reopened_order(self):
        self.top_up('300')
        self.apply('300')
        first_payment = self.prepare()
        self.assertEqual(self.submit(execute_email=False).status_code, 201)
        old_token = self.client._credentials['HTTP_AUTHORIZATION']
        self.cancel_refund_reopen()
        from .payment_plan import deposit_at_payment
        self.assertEqual(deposit_at_payment(first_payment), Decimal('300'))
        self.assertEqual(self.client.get(self.public_url).status_code, 404)
        self.assertIsNone(self.order.payment_date)
        next_payment = self.prepare()
        self.assertEqual(next_payment.amount_cny, Decimal('300'))
        self.assertEqual(deposit_at_payment(next_payment), Decimal('0'))
        self.assertNotEqual(self.client._credentials['HTTP_AUTHORIZATION'], old_token)
        self.assertEqual(self.submit(execute_email=False).status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status.code, 'awaiting_shipment')
        from .payment_plan import settled_amount
        self.assertEqual(settled_amount(self.order), Decimal('2000'))

    def test_mixed_prepayment_can_be_refunded_and_paid_from_deposit_again(self):
        self.order.prepayment_amount_cny = Decimal('300')
        self.order.save()
        self.top_up('200')
        self.apply('200', 'prepayment')
        self.assertEqual(self.prepare('prepayment').amount_cny, Decimal('100'))
        self.assertEqual(self.submit(execute_email=False).status_code, 201)
        self.cancel_refund_reopen()
        self.assertIsNone(self.order.prepayment_date)
        self.assertFalse(payment_plan(self.order)['prepayment_received'])
        self.assertEqual(Decimal(payment_plan(self.order)['stage_due']['prepayment']), Decimal('200'))
        self.assertEqual(self.apply('200', 'prepayment').status_code, 200)
        self.order.refresh_from_db()
        self.assertTrue(payment_plan(self.order)['prepayment_received'])
        self.assertEqual(self.prepare('balance').amount_cny, Decimal('1700'))

    def test_deposit_changes_update_card_audit_once_per_operation(self):
        request_id = str(uuid.uuid4())
        url = f'/api/counterparties/{self.supplier.pk}/deposit/'
        payload = {'amount':'100', 'comment':'Opening', 'request_id':request_id}
        self.assertEqual(self.staff.post(url, payload, format='json').status_code, 200)
        self.assertEqual(self.staff.post(url, payload, format='json').status_code, 200)
        log = self.supplier.history.get(field_name='deposit_supplier')
        self.assertEqual(log.old_value, '0.00 CNY')
        self.assertEqual(log.new_value, '100.00 CNY')
        self.supplier.refresh_from_db()
        self.assertEqual(self.supplier.updated_by_id, self.manager.pk)
        self.assertEqual(self.apply('100').status_code, 200)
        self.assertEqual(self.supplier.history.filter(field_name='deposit_supplier').count(), 2)

    def test_full_deposit_sends_one_plain_email_with_frozen_balance(self):
        from .models import SupplierDepositEmail, SupplierOrderLink
        from .supplier_portal import token_for_link
        self.order.shipping_address = 'Shanghai warehouse, building 12'
        self.order.save(update_fields=['shipping_address'])
        self.assertFalse(SupplierOrderLink.objects.filter(order=self.order).exists())
        self.top_up('2500')
        request_id = uuid.uuid4()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.apply('2000', request_id=request_id)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, [self.supplier.email])
        self.assertEqual(email.attachments, [])
        self.assertIn(f'#{self.order.order_number}', email.body)
        self.assertIn('Payment from deposit / 本次余额支付: CNY 2,000.00', email.body)
        self.assertIn('Deposit balance after this payment / 本次支付后余额: CNY 500.00', email.body)
        self.assertIn('Please arrange shipment', email.body)
        self.assertNotIn('Remaining order payment', email.body)
        self.assertIn('Shipping address / 收货地址:\nShanghai warehouse, building 12', email.body)
        link = SupplierOrderLink.objects.get(order=self.order, revoked_at__isnull=True)
        token = token_for_link(link)
        self.assertIn(f'/supplier-upload#token={token}', email.body)
        self.assertIn('tracking number(s) and shipment date', email.body)
        self.assertIn('text/html', email.alternatives[0])
        self.assertIn(f'/supplier-upload#token={token}', email.alternatives[0][0])
        self.assertNotIn(token, SupplierDepositEmail.objects.get().body)
        self.client.credentials(HTTP_AUTHORIZATION='Supplier ' + token)
        self.assertEqual(self.client.get('/api/public/supplier-upload/').status_code, 200)
        response = self.client.post('/api/public/supplier-upload/', {
            'request_id':str(uuid.uuid4()), 'track_number':'DEPOSIT-TRACK-23',
            'shipment_date':'2026-11-20', 'is_fully_shipped':'false',
        }, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        self.order.refresh_from_db()
        self.assertIn('DEPOSIT-TRACK-23', self.order.track_number)
        self.assertEqual(SupplierDepositEmail.objects.get().email_status, 'sent')
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.apply('2000', request_id=request_id).status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(SupplierDepositEmail.objects.count(), 1)
        self.top_up('100')
        self.assertIn('CNY 500.00', SupplierDepositEmail.objects.get().body)

    def test_partial_deposit_email_does_not_claim_full_payment(self):
        self.top_up('1000')
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.apply('300').status_code, 200)
        self.assertIn('partial payment', mail.outbox[0].body)
        self.assertIn('CNY 1,700.00', mail.outbox[0].body)
        self.assertIn('CNY 700.00', mail.outbox[0].body)
        self.assertIn('Remaining order payment', mail.outbox[0].body)
        self.assertNotIn('Please arrange shipment', mail.outbox[0].body)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status_id, self.status.pk)

    def test_full_deposit_email_reuses_existing_supplier_link(self):
        response = self.staff.post(f'/api/supplier-order/{self.order.pk}/supplier-link/')
        token = response.data['fragment'].split('=', 1)[1]
        self.top_up('2000')
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.apply('2000').status_code, 200)
        self.assertIn(f'/supplier-upload#token={token}', mail.outbox[0].body)
        self.assertEqual(self.order.supplier_links.filter(revoked_at__isnull=True).count(), 1)

    def test_deposit_prepayment_email_requests_production(self):
        self.order.prepayment_amount_cny = Decimal('300')
        self.order.save()
        self.top_up('500')
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.apply('300', 'prepayment').status_code, 200)
        self.assertIn('Please start production', mail.outbox[0].body)
        self.assertNotIn('Please arrange shipment', mail.outbox[0].body)

    def test_failed_email_is_visible_and_retry_does_not_spend_deposit(self):
        from .models import SupplierDepositEmail
        self.top_up('1000')
        with patch('supplier_orders.deposit_email.EmailMessage.send', side_effect=smtplib.SMTPRecipientsRefused('refused')):
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self.apply('300').status_code, 200)
        notice = SupplierDepositEmail.objects.get()
        self.assertEqual(notice.email_status, 'failed')
        plan = self.staff.get(f'/api/supplier-order/{self.order.pk}/').data['payment_plan']
        self.assertEqual(plan['deposit_email']['status'], 'failed')
        response = self.staff.post(f'/api/supplier-order/{self.order.pk}/deposit-email/{notice.pk}/retry/', {}, format='json')
        self.assertEqual(response.data['email_status'], 'sent')
        self.assertEqual(self.supplier.deposit_balance_cny, Decimal('700'))
        self.assertEqual(self.order.deposit_entries.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_cancelled_and_refunded_deposit_notice_is_not_sent_later(self):
        from .models import SupplierDepositEmail
        from .deposit_email import deliver_deposit_email
        self.top_up('1000')
        self.apply('300')
        notice = SupplierDepositEmail.objects.get()
        self.cancel_refund_reopen()
        deliver_deposit_email(notice.pk)
        notice.refresh_from_db()
        self.assertEqual(notice.email_status, 'cancelled')
        self.assertEqual(len(mail.outbox), 0)

    def test_uncertain_email_requires_confirmation_and_preserves_company_isolation(self):
        from .models import SupplierDepositEmail
        self.top_up('1000')
        with patch('supplier_orders.deposit_email.EmailMessage.send', side_effect=TimeoutError):
            with self.captureOnCommitCallbacks(execute=True):
                self.apply('300')
        notice = SupplierDepositEmail.objects.get()
        self.assertEqual(notice.email_status, 'uncertain')
        url = f'/api/supplier-order/{self.order.pk}/deposit-email/{notice.pk}/retry/'
        self.assertEqual(self.staff.post(url, {}, format='json').status_code, 400)
        other = APIClient()
        other.force_authenticate(self.other)
        self.assertEqual(other.post(url, {}, format='json').status_code, 404)
        self.assertEqual(self.staff.post(url, {'confirm_resend':True}, format='json').data['email_status'], 'sent')
        self.assertEqual(self.supplier.deposit_balance_cny, Decimal('700'))

    def test_missing_supplier_email_does_not_spend_deposit(self):
        self.top_up('1000')
        self.supplier.email = ''
        self.supplier.save()
        self.assertEqual(self.apply('300').status_code, 400)
        self.assertEqual(self.supplier.deposit_balance_cny, Decimal('1000'))

    def test_deposit_history_prevents_deletion(self):
        self.top_up()
        self.apply()
        with self.assertRaises(ProtectedError):
            self.order.delete()
        self.assertEqual(self.staff.delete(f'/api/counterparties/{self.supplier.pk}/').status_code, 400)

    def test_documents_are_private_and_support_excel_pdf(self):
        from openpyxl import Workbook
        storage = self.order._meta.apps.get_model('supplier_orders', 'SupplierOrderAttachment')._meta.get_field('private_file').storage
        with patch.object(CounterpartyDocument._meta.get_field('file'), 'storage', storage):
            url = f'/api/counterparties/{self.supplier.pk}/documents/'
            workbook = io.BytesIO()
            Workbook().save(workbook)
            for name, data in [('price.xlsx', workbook.getvalue()), ('catalog.pdf', b'%PDF-1.4\n%%EOF')]:
                response = self.staff.post(url, {'file':SimpleUploadedFile(name, data), 'title':'Price', 'comment':'Original'}, format='multipart')
                self.assertEqual(response.status_code, 201, response.data)
                self.assertNotIn('file', response.data)
                file_url = f'{url}{response.data["id"]}/'
                downloaded = self.staff.get(file_url)
                self.assertEqual(downloaded.status_code, 200)
                self.assertEqual(b''.join(downloaded.streaming_content), data)
                for closer in downloaded._resource_closers:
                    closer()
                other = APIClient()
                other.force_authenticate(self.other)
                self.assertEqual(other.get(file_url).status_code, 404)
                self.assertEqual(self.client.get(file_url).status_code, 401)
                self.assertEqual(self.staff.delete(file_url).status_code, 204)
                self.assertTrue(self.supplier.history.filter(field_name='document_added', new_value=name).exists())
                self.assertTrue(self.supplier.history.filter(field_name='document_removed', old_value=name).exists())
            response = self.staff.post(url, {'file':SimpleUploadedFile('bad.exe', b'bad')}, format='multipart')
            self.assertEqual(response.status_code, 400)
            self.supplier.refresh_from_db()
            self.assertTrue(self.supplier.qr_code_image)

    def test_customer_documents_deposit_and_edit_with_sales_permissions(self):
        from counterparties.models import Counterparty
        from users.models import CustomUser
        from users.access import ensure_default_access_structure

        roles = ensure_default_access_structure(self.company)
        sales = CustomUser.objects.create_user(username='deposit-sales', email='sales@example.com',
            company=self.company, access_role=roles['Sales manager'])
        client = APIClient()
        client.force_authenticate(sales)
        customer = Counterparty.objects.create(company=self.company, name='Customer', type='local', is_customer=True)
        base = f'/api/counterparties/{customer.pk}/'
        self.company.base_currency_code = 'RUB'
        self.company.save(update_fields=['base_currency_code'])
        response = client.post(base + 'deposit/',
            {'amount':'500', 'comment':'Customer advance', 'request_id':str(uuid.uuid4())}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['currency_code'], 'RUB')
        self.assertEqual(Decimal(response.data['balance']), Decimal('500'))
        self.assertEqual(customer.deposit_balance('RUB', 'customer'), Decimal('500'))
        self.assertEqual(customer.deposit_balance_cny, Decimal('0'))
        self.assertEqual(client.get(base + 'deposit/').status_code, 200)
        self.assertEqual(client.patch(base, {'phone':'123456'}, format='json').status_code, 200)
        storage = self.order._meta.apps.get_model('supplier_orders', 'SupplierOrderAttachment')._meta.get_field('private_file').storage
        with patch.object(CounterpartyDocument._meta.get_field('file'), 'storage', storage):
            response = client.post(base + 'documents/',
                {'file':SimpleUploadedFile('customer.pdf', b'%PDF-1.4\n%%EOF')}, format='multipart')
            self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(client.get(f'/api/counterparties/{self.supplier.pk}/deposit/').status_code, 403)

    def test_customer_currency_change_preserves_previous_balance(self):
        from counterparties.models import Counterparty
        customer = Counterparty.objects.create(company=self.company, name='Local customer', type='local', is_customer=True)
        url = f'/api/counterparties/{customer.pk}/deposit/'
        for currency in ('RUB', 'KZT'):
            self.company.base_currency_code = currency
            self.company.save(update_fields=['base_currency_code'])
            response = self.staff.post(url, {'amount':'100', 'comment':'Advance', 'request_id':str(uuid.uuid4())}, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data['currency_code'], currency)
            self.assertEqual(Decimal(response.data['balance']), Decimal('100'))
        self.assertEqual(response.data['other_balances'], {'RUB':'100.00'})
        self.assertEqual(customer.deposit_balance('RUB', 'customer'), Decimal('100'))
        self.assertEqual(customer.deposit_balance('KZT', 'customer'), Decimal('100'))
        self.assertEqual(customer.deposit_balance_cny, Decimal('0'))


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', DEFAULT_FROM_EMAIL='erp@example.com')
class DepositConcurrencyTests(APITransactionTestCase):
    def test_two_orders_cannot_spend_the_same_balance(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connection, connections
        from counterparties.models import Counterparty
        from users.models import Company, CustomUser

        if connection.vendor != 'postgresql':
            self.skipTest('Row locking requires PostgreSQL.')
        company = Company.objects.create(name='Concurrent deposits')
        user = CustomUser.objects.create_user(username='deposit-concurrency', email='deposit@example.com', company=company, is_company_admin=True)
        supplier = Counterparty.objects.create(company=company, name='Factory', type='china', is_supplier=True, email='factory@example.com')
        status = SupplierOrderStatus.objects.create(company=company, name='Production', code='in_production')
        orders = [SupplierOrder.objects.create(company=company, supplier=supplier, status=status, amount_cny=500) for _ in range(2)]
        DepositEntry.objects.create(counterparty=supplier, amount=300, comment='Opening', request_id=uuid.uuid4())
        barrier = Barrier(2)

        def spend(order_id):
            try:
                client = APIClient()
                client.force_authenticate(CustomUser.objects.get(pk=user.pk))
                barrier.wait(timeout=10)
                return client.post(f'/api/supplier-order/{order_id}/deposit/',
                    {'purpose':'full', 'amount_cny':'300', 'request_id':str(uuid.uuid4())}, format='json').status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(spend, [order.pk for order in orders]))
        self.assertEqual(sorted(results), [200, 400])
        self.assertEqual(supplier.deposit_balance_cny, Decimal('0'))
