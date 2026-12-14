import io
import smtplib
import tempfile
import uuid
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from PIL import Image, ImageDraw
from rest_framework.test import APIClient, APITestCase

from counterparties.models import Counterparty
from users.models import Company, CustomUser
from .models import (SupplierOrder, SupplierOrderAttachment, SupplierOrderStatus, SupplierPaymentRequest,
                     SupplierPaymentReceipt, SupplierPaymentNotice)
from .uploads import ScannerUnavailable


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', DEFAULT_FROM_EMAIL='erp@example.com')
class PaymentPortalTests(APITestCase):
    def test_payment_portal_does_not_disclose_supplier_identity(self):
        response = self.client.get(self.public_url)
        self.assertEqual(response.status_code,200)
        self.assertNotIn('supplier', response.data)
        self.assertNotIn(self.supplier.name, str(response.data))

    def test_payment_card_pixels_do_not_depend_on_factory_name(self):
        from .payment_cards import build_payment_card, payment_qr_bytes
        qr = payment_qr_bytes(self.order)
        first = build_payment_card(self.order.order_number, 'Confidential factory', self.order.amount_cny, qr)
        second = build_payment_card(self.order.order_number, '完全不同的工厂', self.order.amount_cny, qr)
        self.assertEqual(first, second)

    def setUp(self):
        cache.clear()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        media = override_settings(MEDIA_ROOT=Path(directory.name) / 'media')
        media.enable()
        self.addCleanup(media.disable)
        storage = FileSystemStorage(location=Path(directory.name) / 'private')
        for model, field in [(SupplierOrderAttachment, 'private_file'), (SupplierPaymentRequest, 'qr_image'), (SupplierPaymentRequest, 'card_image')]:
            patcher = patch.object(model._meta.get_field(field), 'storage', storage)
            patcher.start()
            self.addCleanup(patcher.stop)
        scanner = patch('supplier_orders.uploads.scan_file')
        self.scan = scanner.start()
        self.addCleanup(scanner.stop)
        self.company = Company.objects.create(name='Payment company', work_email='buyer@example.com')
        self.manager = CustomUser.objects.create_user(username='payment-manager', email='manager@example.com',
            company=self.company, is_company_admin=True)
        self.viewer = CustomUser.objects.create_user(username='payment-viewer', email='viewer@example.com',
            company=self.company, role='viewer')
        self.other_company = Company.objects.create(name='Other payment company')
        self.other = CustomUser.objects.create_user(username='other-payment-manager', email='other@example.com',
            company=self.other_company, is_company_admin=True)
        self.supplier = Counterparty.objects.create(company=self.company, name='Example factory', type='china',
            is_supplier=True, email='factory@example.com', qr_code_image=self.picture('factory-qr.png'))
        self.status = SupplierOrderStatus.objects.create(company=self.company, name='Production', code='in_production')
        self.ready = SupplierOrderStatus.objects.create(company=self.company, name='Awaiting shipment', code='awaiting_shipment',
            translations={'en':'Awaiting shipment','ru':'Отправлен на отгрузку'})
        self.order = SupplierOrder.objects.create(company=self.company, supplier=self.supplier, status=self.status,
            amount_cny=Decimal('2000'), created_by=self.manager)
        self.staff = APIClient()
        self.staff.force_authenticate(self.manager)
        self.url = f'/api/supplier-order/{self.order.pk}/payment-link/'
        response = self.staff.post(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.payment = SupplierPaymentRequest.objects.get()
        self.client.credentials(HTTP_AUTHORIZATION='Payment ' + response.data['fragment'].split('=',1)[1])
        self.public_url = '/api/public/payment-upload/'

    @staticmethod
    def picture(name='receipt.png', color='white'):
        picture = Image.new('RGB', (256, 256), color)
        draw = ImageDraw.Draw(picture)
        for row in range(0, 256, 16):
            for col in range(0, 256, 16):
                if (row + col) % 32 == 0:
                    draw.rectangle((col, row, col+15, row+15), fill='black')
        output = io.BytesIO()
        picture.save(output, format='PNG')
        return SimpleUploadedFile(name, output.getvalue(), content_type='image/png')

    def submit(self, execute_email=True, **values):
        data = {'request_id':str(uuid.uuid4()), 'receipt':self.picture(), **values}
        with self.captureOnCommitCallbacks(execute=execute_email):
            return self.client.post(self.public_url, data, format='multipart')

    def test_full_order_cycle_from_proforma_to_manual_warehouse_receipt(self):
        from datetime import date
        from openpyxl import Workbook
        from products.models import Product
        from users.company_setup import ensure_default_company_directories
        from warehouse.models import WarehouseStock
        from .models import SupplierOrderItem, SupplierSubmissionNotice, LogisticsFile, LogisticsNotice
        ensure_default_company_directories(self.company)
        self.order.status = SupplierOrderStatus.objects.get(company=self.company, code='awaiting_proforma')
        self.order.save()
        product = Product.objects.create(company=self.company, supplier=self.supplier, sku='FULL-CYCLE',
            name='Fabric', is_stock_item=True)
        SupplierOrderItem.objects.create(order=self.order, product=product, quantity=10)
        response = self.staff.post(f'/api/supplier-order/{self.order.pk}/send/')
        self.assertEqual(response.status_code, 200, response.data)
        supplier_token = self.staff.post(f'/api/supplier-order/{self.order.pk}/supplier-link/').data['fragment'].split('=', 1)[1]
        factory = APIClient()
        factory.credentials(HTTP_AUTHORIZATION='Supplier ' + supplier_token)
        response = factory.post('/api/public/supplier-upload/', {'request_id':str(uuid.uuid4()),
            'proforma':self.picture('proforma.png'), 'amount_cny':'2000'}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status.code, 'proforma_received')
        pending = SupplierOrderStatus.objects.get(company=self.company, code='payment_pending')
        self.assertEqual(self.staff.patch(f'/api/supplier-order/{self.order.pk}/', {'status_id': pending.pk}, format='json').status_code, 200)
        with patch('supplier_orders.payment_portal.company_local_date', return_value=date(2026, 10, 1)):
            response = self.submit(receipt=[self.picture('part1.png'), self.picture('part2.png')])
        self.assertEqual(response.status_code, 201, response.data)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status.code, 'awaiting_shipment')
        self.assertEqual(self.order.payment_date, date(2026, 10, 1))
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(len(mail.outbox[-1].attachments), 2)
        response = factory.post('/api/public/supplier-upload/', {'request_id':str(uuid.uuid4()),
            'track_number':'FULL123', 'shipment_date':'2026-10-02', 'is_fully_shipped':'true'}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status.code, 'shipped')
        token = self.staff.post(f'/api/supplier-order/{self.order.pk}/logistics-link/').data['fragment'].split('=', 1)[1]
        logistics = APIClient()
        logistics.credentials(HTTP_AUTHORIZATION='Logistics ' + token)
        book = Workbook()
        book.active.append(['Tracking number'])
        book.active.append(['FULL123'])
        stream = io.BytesIO()
        book.save(stream)
        storage = SupplierOrderAttachment._meta.get_field('private_file').storage
        with patch.object(LogisticsFile._meta.get_field('private_file'), 'storage', storage):
            response = logistics.post('/api/public/logistics-upload/', {'request_id':str(uuid.uuid4()),
                'waybill':'CYCLE-001', 'departure_date':'2026-10-03', 'kind':'tracks',
                'document':SimpleUploadedFile('tracks.xlsx', stream.getvalue())}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status.code, 'departed_china')
        self.assertEqual(self.order.shipment_date, date(2026, 10, 2))
        self.assertEqual(self.order.china_exit_date, date(2026, 10, 3))
        self.assertEqual(self.order.planned_receipt_date, date(2026, 11, 2))
        stock = WarehouseStock.objects.get(product=product)
        self.assertEqual(stock.quantity_on_hand, 0)
        received = SupplierOrderStatus.objects.get(company=self.company, code='received')
        response = self.staff.patch(f'/api/supplier-order/{self.order.pk}/',
            {'status_id':received.pk, 'delivery_date':'2026-11-02'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        stock.refresh_from_db()
        self.assertEqual(stock.quantity_on_hand, 10)
        self.assertEqual(factory.get('/api/public/supplier-upload/').status_code, 404)
        self.assertEqual(SupplierSubmissionNotice.objects.count(), 2)
        self.assertEqual(SupplierPaymentNotice.objects.count(), 1)
        self.assertEqual(LogisticsNotice.objects.count(), 1)

    def configure_prepayment(self):
        response=self.staff.patch(f'/api/supplier-order/{self.order.pk}/', {'prepayment_amount_cny':'300'},format='json')
        self.assertEqual(response.status_code,200,response.data)
        response=self.staff.post(self.url,{'purpose':'prepayment'},format='json')
        self.assertEqual(response.status_code,200,response.data)
        self.payment=SupplierPaymentRequest.objects.get(pk=response.data['payment_id'])
        self.client.credentials(HTTP_AUTHORIZATION='Payment '+response.data['fragment'].split('=',1)[1])
        return response.data['fragment'].split('=',1)[1]

    def test_prepayment_and_balance_cycle_with_multiple_receipts(self):
        pending=SupplierOrderStatus.objects.create(company=self.company,name='Payment pending',code='payment_pending')
        self.order.status=pending
        self.order.save()
        advance_token=self.configure_prepayment()
        self.assertEqual(self.client.get(self.public_url).data['amount_cny'],'300.00')
        self.assertEqual(self.client.get(self.public_url).data['purpose'],'prepayment')
        self.assertEqual(self.submit().status_code,201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status.code,'in_production')
        self.assertIsNotNone(self.order.prepayment_date)
        self.assertIsNone(self.order.payment_date)
        self.assertIn('Prepayment / 预付款: CNY 300.00',mail.outbox[-1].body)
        self.assertIn('Please start production',mail.outbox[-1].body)
        self.assertNotIn('Please ship',mail.outbox[-1].body)
        self.assertEqual(self.submit(receipt=[self.picture('second.png'),self.picture('third.png')]).status_code,201)
        self.assertEqual(self.staff.post(self.url,{'purpose':'prepayment'},format='json').data['payment_id'],self.payment.pk)
        response=self.staff.post(self.url,{'purpose':'balance'},format='json')
        self.assertEqual(response.status_code,200,response.data)
        self.client.credentials(HTTP_AUTHORIZATION='Payment '+response.data['fragment'].split('=',1)[1])
        self.assertEqual(self.client.get(self.public_url).data['amount_cny'],'1700.00')
        self.assertEqual(self.submit().status_code,201)
        self.order.refresh_from_db()
        final_date=self.order.payment_date
        self.assertIsNotNone(final_date)
        self.assertEqual(self.order.status.code,'awaiting_shipment')
        self.assertIn('Final payment / 尾款: CNY 1,700.00',mail.outbox[-1].body)
        self.assertIn('Please ship',mail.outbox[-1].body)
        self.client.credentials(HTTP_AUTHORIZATION='Payment '+advance_token)
        self.assertEqual(self.submit().status_code,201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status.code,'awaiting_shipment')
        self.assertEqual(self.order.payment_date,final_date)
        self.assertEqual(self.client.get(self.public_url).data['amount_cny'],'300.00')
        self.assertEqual(SupplierPaymentNotice.objects.count(),4)

    def test_prepayment_validation_and_explicit_payment_purpose(self):
        url=f'/api/supplier-order/{self.order.pk}/'
        for value in ['-1','2000','2500']:
            self.assertEqual(self.staff.patch(url,{'prepayment_amount_cny':value},format='json').status_code,400)
        self.configure_prepayment()
        self.assertEqual(self.staff.post(self.url,{'purpose':'balance'},format='json').status_code,400)
        self.assertEqual(self.staff.post(self.url,{'purpose':'full'},format='json').status_code,400)
        self.assertEqual(self.submit().status_code,201)
        self.assertEqual(self.staff.patch(url,{'prepayment_amount_cny':'400'},format='json').status_code,400)
        self.assertEqual(self.staff.patch(url,{'prepayment_amount_cny':None},format='json').status_code,400)
        self.assertEqual(self.staff.patch(url,{'prepayment_amount_cny':'300'},format='json').status_code,200)
        self.assertEqual(self.staff.patch(url,{'amount_cny':'2300'},format='json').status_code,200)
        response=self.staff.post(self.url,{'purpose':'balance'},format='json')
        self.assertEqual(response.status_code,200,response.data)
        balance=SupplierPaymentRequest.objects.get(pk=response.data['payment_id'])
        self.assertEqual(balance.amount_cny,Decimal('2000'))
        receipt=SupplierPaymentReceipt.objects.get()
        self.assertEqual(receipt.order_total_cny,Decimal('2000'))

    def test_supplier_change_after_advance_blocks_balance(self):
        self.configure_prepayment()
        self.assertEqual(self.submit().status_code,201)
        another=Counterparty.objects.create(company=self.company,name='Another factory',type='china',is_supplier=True,
            email='another@example.com',qr_code_image=self.picture('another.png'))
        self.order.supplier=another
        self.order.save()
        self.assertEqual(self.staff.post(self.url,{'purpose':'balance'},format='json').status_code,400)
        self.assertEqual(self.client.get(self.public_url).status_code,404)

    def test_card_is_snapshot_png_and_same_payment_link_is_reused(self):
        with self.payment.card_image.open('rb') as stream:
            image = Image.open(stream)
            self.assertEqual(image.format, 'PNG')
            self.assertEqual(image.width, 860)
            self.assertLess(image.height, 1900)
        second = self.staff.post(self.url)
        self.assertEqual(second.data['payment_id'], self.payment.pk)
        self.assertEqual(SupplierPaymentRequest.objects.count(), 1)
        data = self.client.get(self.public_url).data
        self.assertEqual(set(data), {'order_number','amount_cny','completed','purpose','currency_code'})
        self.assertEqual(data['amount_cny'], '2000.00')
        card = self.client.get('/api/public/payment-upload/card/')
        self.assertEqual(card.status_code, 200)
        self.assertEqual(card['Content-Type'], 'image/png')
        self.assertIn('no-store', card['Cache-Control'])

    def test_public_payment_and_supplier_capabilities_are_separate(self):
        supplier_link = self.staff.post(f'/api/supplier-order/{self.order.pk}/supplier-link/').data['fragment'].split('=',1)[1]
        payment_token = self.staff.post(self.url).data['fragment'].split('=',1)[1]
        self.client.credentials(HTTP_AUTHORIZATION='Payment ' + supplier_link)
        self.assertEqual(self.client.get(self.public_url).status_code, 404)
        self.client.credentials(HTTP_AUTHORIZATION='Supplier ' + payment_token)
        self.assertEqual(self.client.get('/api/public/supplier-upload/').status_code, 404)
        self.client.credentials()
        self.assertEqual(self.client.get('/api/public/payment-upload/card/').status_code, 404)

    def test_existing_link_renders_large_qr_from_frozen_source(self):
        # An old/small cached card must not keep the previous layout on an existing link.
        self.payment.card_image.save('old-card.png', self.picture('old-card.png'))
        response = self.client.get('/api/public/payment-upload/card/')
        self.assertEqual(response.status_code, 200)
        image = Image.open(io.BytesIO(response.content)).convert('L')
        qr_bounds = image.point(lambda value: 255 if value == 0 else 0).getbbox()
        self.assertIsNotNone(qr_bounds)
        self.assertEqual(qr_bounds[2] - qr_bounds[0], 700)
        self.assertEqual(qr_bounds[3] - qr_bounds[1], 700)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.amount_cny, Decimal('2000'))
        self.assertEqual(SupplierPaymentRequest.objects.count(), 1)

    def test_staff_permissions_and_company_isolation(self):
        self.staff.force_authenticate(self.viewer)
        self.assertEqual(self.staff.post(self.url).status_code, 403)
        self.staff.force_authenticate(self.other)
        self.assertEqual(self.staff.post(self.url).status_code, 404)
        self.assertEqual(self.staff.get(f'/api/supplier-order/{self.order.pk}/payment-card/{self.payment.pk}/').status_code, 404)

    def test_receipt_moves_status_sends_bilingual_email_and_keeps_supplier_link_working(self):
        self.order.shipping_address = 'Shanghai warehouse, building 12'
        self.order.shipping_code = 'WH-24'
        self.order.save(update_fields=['shipping_address', 'shipping_code'])
        supplier_link = self.staff.post(f'/api/supplier-order/{self.order.pk}/supplier-link/').data['fragment'].split('=',1)[1]
        response = self.submit()
        self.assertEqual(response.status_code, 201, response.data)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status_id, self.ready.pk)
        self.assertIsNotNone(self.order.payment_date)
        self.assertEqual(self.order.amount_cny, Decimal('2000'))
        receipt = SupplierPaymentReceipt.objects.get()
        self.assertEqual(receipt.email_status, 'sent')
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, ['factory@example.com'])
        self.assertEqual(email.reply_to, ['buyer@example.com'])
        self.assertIn('Please ship promptly', email.body)
        self.assertIn('请尽快发货', email.body)
        self.assertIn('Shanghai warehouse, building 12', email.body)
        self.assertNotIn('Shipping code', email.body)
        self.assertNotIn('WH-24', email.body)
        self.assertIn(f'/supplier-upload#token={supplier_link}', email.body)
        self.assertIn('shipment date', email.body)
        self.assertIn('text/html', email.alternatives[0])
        self.assertIn(f'href="http://localhost:5173/supplier-upload#token={supplier_link}"', email.alternatives[0][0])
        self.assertEqual(len(email.attachments), 1)
        self.assertEqual(SupplierOrderAttachment.objects.get().source, 'payment')
        self.assertEqual(SupplierPaymentNotice.objects.get().user_id, self.manager.pk)
        history = self.order.history.filter(field_name='status_id').get()
        self.assertEqual(history.new_value, str(self.ready.pk))
        self.client.credentials(HTTP_AUTHORIZATION='Supplier ' + supplier_link)
        tracking = self.client.post('/api/public/supplier-upload/', {'request_id':str(uuid.uuid4()),'track_number':'AFTER-PAYMENT', 'shipment_date':'2026-11-10', 'is_fully_shipped': 'false'}, format='multipart')
        self.assertEqual(tracking.status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status_id, self.ready.pk)
        self.assertEqual(self.order.track_number, 'AFTER-PAYMENT')

    @override_settings(FRONTEND_URL='https://erp.example.com/')
    def test_payment_email_creates_a_working_supplier_link_when_none_was_copied(self):
        from .models import SupplierOrderLink
        from .supplier_portal import token_for_link
        self.assertFalse(SupplierOrderLink.objects.exists())
        self.assertEqual(self.submit().status_code, 201)
        link = SupplierOrderLink.objects.get(order=self.order)
        token = token_for_link(link)
        self.assertIn(f'https://erp.example.com/supplier-upload#token={token}', mail.outbox[0].body)
        self.assertEqual(self.staff.post(f'/api/supplier-order/{self.order.pk}/supplier-link/').data['fragment'], f'token={token}')
        self.client.credentials(HTTP_AUTHORIZATION='Supplier ' + token)
        self.assertEqual(self.client.get('/api/public/supplier-upload/').status_code, 200)

    def test_supplier_amount_change_after_payment_notifies_without_resending_email(self):
        supplier_link = self.staff.post(f'/api/supplier-order/{self.order.pk}/supplier-link/').data['fragment'].split('=', 1)[1]
        self.assertEqual(self.submit().status_code, 201)
        self.client.credentials(HTTP_AUTHORIZATION='Supplier ' + supplier_link)
        response = self.client.post('/api/public/supplier-upload/',
            {'request_id': str(uuid.uuid4()), 'amount_cny': '2300'}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        self.order.refresh_from_db()
        self.assertEqual(self.order.amount_cny, Decimal('2300'))
        self.assertEqual(self.order.status, self.ready)
        self.assertEqual(len(mail.outbox), 1)
        notice = next(item for item in self.staff.get('/api/notifications/').data['results'] if item['kind'] == 'supplier_submission')
        self.assertIn('2000.00 → 2300.00 CNY', notice['message'])
        self.assertIn('после загрузки чека', notice['title'])

    def test_duplicate_upload_sends_one_email_and_saves_one_receipt(self):
        request_id = str(uuid.uuid4())
        self.assertEqual(self.submit(request_id=request_id).status_code, 201)
        self.assertEqual(self.submit(request_id=request_id).status_code, 200)
        self.assertEqual(SupplierPaymentReceipt.objects.count(), 1)
        self.assertEqual(SupplierOrderAttachment.objects.count(), 1)
        self.assertEqual(SupplierPaymentNotice.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.scan.assert_called_once()
        self.assertTrue(self.client.get(self.public_url).data['completed'])
        response = self.staff.post(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['payment_id'], self.payment.pk)

    def test_payment_notice_prefers_current_responsible_over_creator_and_link_creator(self):
        author=CustomUser.objects.create_user(username='payment-order-author',email='payment-order-author@example.com',
            company=self.company,is_company_admin=True)
        self.order.created_by=author
        self.order.save(update_fields=['created_by'])
        self.assertEqual(self.submit().status_code,201)
        self.assertEqual(SupplierPaymentNotice.objects.get().user_id,self.order.responsible_id)

    def test_payment_notice_routes_responsible_to_authorised_substitute(self):
        from chat.models import ChatAvailability
        substitute=CustomUser.objects.create_user(username='payment-substitute',email='substitute@example.com',
            company=self.company,is_company_admin=True)
        ChatAvailability.objects.create(company=self.company,user_id=self.order.responsible_id,on_leave=True,substitute=substitute)
        self.assertEqual(self.submit().status_code,201)
        self.assertEqual(SupplierPaymentNotice.objects.get().user_id,substitute.pk)

    def test_three_screenshots_saved_and_emailed_together_idempotently(self):
        request_id = str(uuid.uuid4())
        def files():
            return [self.picture(f'payment-{number}.png') for number in range(3)]
        response = self.submit(request_id=request_id, receipt=files())
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(SupplierPaymentReceipt.objects.count(), 1)
        receipt = SupplierPaymentReceipt.objects.get()
        self.assertEqual(receipt.additional_attachments.count(), 2)
        self.assertEqual(SupplierOrderAttachment.objects.filter(source='payment').count(), 3)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(len(mail.outbox[0].attachments), 3)
        self.assertEqual(self.scan.call_count, 3)
        self.assertEqual(self.submit(request_id=request_id, receipt=files()).status_code, 200)
        self.assertEqual(SupplierOrderAttachment.objects.count(), 3)
        self.assertEqual(len(mail.outbox), 1)

    def test_invalid_second_file_does_not_save_first_file_or_change_status(self):
        response = self.submit(receipt=[self.picture(), SimpleUploadedFile('bad.png', b'MZ bad')])
        self.assertEqual(response.status_code, 400)
        self.assertFalse(SupplierOrderAttachment.objects.exists())
        self.assertFalse(SupplierPaymentReceipt.objects.exists())
        self.assertEqual(len(mail.outbox), 0)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.status)

    def test_multiple_receipt_limits_and_pending_extra_attachment_protection(self):
        self.assertEqual(self.submit(receipt=[self.picture() for _ in range(6)]).status_code, 400)
        self.assertEqual(self.submit(receipt=[self.picture(), self.picture('second.png')], execute_email=False).status_code, 201)
        receipt = SupplierPaymentReceipt.objects.get()
        extra = receipt.additional_attachments.get()
        self.assertEqual(self.staff.delete(f'/api/supplier-order/{self.order.pk}/attachments/{extra.pk}/').status_code, 400)
        call_command('send_payment_receipts', stdout=io.StringIO())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(len(mail.outbox[0].attachments), 2)

    def test_multiple_receipts_same_link_send_independent_emails_without_resetting_status(self):
        self.assertEqual(self.submit().status_code, 201)
        self.order.refresh_from_db()
        first_date = self.order.payment_date
        self.order.status = self.status
        self.order.amount_cny = Decimal('2300')
        self.order.save()
        self.assertEqual(self.client.get(self.public_url).data['amount_cny'], '2300.00')
        self.assertEqual(self.staff.post(self.url).data['payment_id'], self.payment.pk)
        self.assertEqual(self.submit().status_code, 201)
        self.assertEqual(SupplierPaymentReceipt.objects.count(), 2)
        self.assertEqual(SupplierPaymentNotice.objects.count(), 2)
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn('2,300.00', mail.outbox[1].body)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.status)
        self.assertEqual(self.order.payment_date, first_date)
        self.assertEqual(list(SupplierPaymentReceipt.objects.order_by('pk').values_list('amount_cny', flat=True)),
                         [Decimal('2000'), Decimal('2300')])

    def test_completed_link_closes_at_shipped_and_does_not_revive_after_reopening(self):
        self.assertEqual(self.submit().status_code, 201)
        self.order.status = SupplierOrderStatus.objects.create(company=self.company, name='Shipped', code='shipped')
        self.order.save()
        self.assertEqual(self.client.get(self.public_url).status_code, 404)
        self.assertEqual(self.submit().status_code, 404)
        self.assertEqual(self.client.get('/api/public/payment-upload/card/').status_code, 404)
        self.order.status = self.status
        self.order.save()
        self.assertEqual(self.client.get(self.public_url).status_code, 404)

    def test_supplier_full_shipment_closes_payment_link_but_keeps_supplier_link(self):
        shipped = SupplierOrderStatus.objects.create(company=self.company, name='Shipped', code='shipped')
        fragment = self.staff.post(f'/api/supplier-order/{self.order.pk}/supplier-link/').data['fragment']
        supplier_token = fragment.split('=', 1)[1]
        self.assertEqual(self.submit().status_code, 201)
        payer_token = self.client._credentials['HTTP_AUTHORIZATION']
        self.client.credentials(HTTP_AUTHORIZATION='Supplier ' + supplier_token)
        response = self.client.post('/api/public/supplier-upload/', {'request_id':str(uuid.uuid4()),
            'track_number':'FACTORY-SHIPPED', 'shipment_date':'2026-11-10', 'is_fully_shipped':'true'}, format='multipart')
        self.assertEqual(response.status_code, 201, response.data)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, shipped)
        self.assertEqual(self.client.get('/api/public/supplier-upload/').status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=payer_token)
        self.assertEqual(self.client.get(self.public_url).status_code, 404)

    def test_amount_change_invalidates_old_request_and_rebuilds_snapshot(self):
        self.order.amount_cny = Decimal('2100')
        self.order.save()
        self.assertEqual(self.client.get(self.public_url).status_code, 404)
        self.assertEqual(self.submit().status_code, 404)
        response = self.staff.post(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.data['payment_id'], self.payment.pk)
        self.assertEqual(SupplierPaymentRequest.objects.get(pk=response.data['payment_id']).amount_cny, Decimal('2100'))
        self.payment.refresh_from_db()
        self.assertIsNotNone(self.payment.revoked_at)

    def test_qr_and_email_changes_invalidate_pending_request(self):
        self.supplier.email = 'new-factory@example.com'
        self.supplier.save()
        self.assertEqual(self.client.get(self.public_url).status_code, 404)
        response = self.staff.post(self.url)
        self.client.credentials(HTTP_AUTHORIZATION='Payment ' + response.data['fragment'].split('=',1)[1])
        self.supplier.qr_code_image = self.picture('new-qr.png', 'yellow')
        self.supplier.save()
        self.assertEqual(self.client.get(self.public_url).status_code, 404)

    def test_closed_and_in_transit_orders_cannot_receive_payment(self):
        for code in ['cancelled', 'received', 'in_transit', 'shipped', 'departed_china']:
            with self.subTest(code=code):
                self.order.status = SupplierOrderStatus.objects.create(company=self.company, name=code, code=code)
                self.order.save()
                self.assertEqual(self.staff.post(self.url).status_code, 400)
                self.assertEqual(self.submit().status_code, 404)
        self.assertFalse(SupplierPaymentReceipt.objects.exists())

    def test_wrong_file_and_extra_fields_do_not_change_order(self):
        for values in [{'receipt':SimpleUploadedFile('receipt.exe',b'MZ')},
                       {'status_id':str(self.ready.pk)}, {'amount_cny':'1'}]:
            self.assertEqual(self.submit(**values).status_code, 400)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status_id, self.status.pk)
        self.assertFalse(SupplierPaymentReceipt.objects.exists())

    def test_unavailable_scanner_does_not_mark_order_paid(self):
        self.scan.side_effect = ScannerUnavailable()
        self.assertEqual(self.submit().status_code, 503)
        self.assertFalse(SupplierPaymentReceipt.objects.exists())
        self.order.refresh_from_db()
        self.assertEqual(self.order.status_id, self.status.pk)

    def test_receipt_download_requires_purchase_permission_and_session(self):
        self.submit()
        attachment = SupplierOrderAttachment.objects.get()
        url = f'/api/supplier-order/{self.order.pk}/supplier-files/{attachment.pk}/'
        self.assertIn(self.client.get(url).status_code, (401,403))
        response = self.staff.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(b''.join(response.streaming_content).startswith(b'\x89PNG'))
        self.staff.force_authenticate(self.viewer)
        self.assertEqual(self.staff.get(url).status_code, 403)
        detail = self.staff.get(f'/api/supplier-order/{self.order.pk}/').data
        self.assertEqual(detail['attachments'], [])
        self.assertNotIn('payment_state', detail)

    def test_failed_email_keeps_receipt_status_and_supports_staff_retry(self):
        with patch('supplier_orders.payment_email.EmailMessage.send', side_effect=smtplib.SMTPRecipientsRefused({'factory@example.com':(550,b'Refused')})):
            self.assertEqual(self.submit().status_code, 201)
        receipt = SupplierPaymentReceipt.objects.get()
        self.assertEqual(receipt.email_status, 'failed')
        self.order.refresh_from_db()
        self.assertEqual(self.order.status_id, self.ready.pk)
        self.assertTrue(receipt.attachment.private_file)
        response = self.staff.post(f'/api/supplier-order/{self.order.pk}/payment-email/{receipt.pk}/retry/')
        self.assertEqual(response.status_code, 200)
        receipt.refresh_from_db()
        self.assertEqual(receipt.email_status, 'sent')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(receipt.email_attempts, 2)

    def test_ambiguous_smtp_delivery_is_not_automatically_repeated(self):
        request_id = str(uuid.uuid4())
        with patch('supplier_orders.payment_email.EmailMessage.send', side_effect=TimeoutError):
            self.assertEqual(self.submit(request_id=request_id).status_code, 201)
        receipt = SupplierPaymentReceipt.objects.get()
        self.assertEqual(receipt.email_status, 'uncertain')
        self.assertEqual(self.submit(request_id=request_id).status_code, 200)
        url = f'/api/supplier-order/{self.order.pk}/payment-email/{receipt.pk}/retry/'
        self.assertEqual(self.staff.post(url).status_code, 400)
        response = self.staff.post(url, {'confirm_resend':True}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)

    def test_earlier_failed_email_remains_visible_and_retains_original_amount(self):
        with patch('supplier_orders.payment_email.EmailMessage.send', side_effect=smtplib.SMTPRecipientsRefused({})):
            self.assertEqual(self.submit().status_code, 201)
        first = SupplierPaymentReceipt.objects.get()
        self.order.amount_cny = Decimal('2300')
        self.order.save(update_fields=['amount_cny'])
        self.assertEqual(self.submit().status_code, 201)
        detail = self.staff.get(f'/api/supplier-order/{self.order.pk}/')
        self.assertEqual(detail.data['payment_state']['receipt_id'], first.pk)
        response = self.staff.post(f'/api/supplier-order/{self.order.pk}/payment-email/{first.pk}/retry/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('2,000.00', mail.outbox[-1].body)

    def test_pending_outbox_can_be_processed_without_resending_sent_email(self):
        self.assertEqual(self.submit(execute_email=False).status_code, 201)
        receipt = SupplierPaymentReceipt.objects.get()
        self.assertEqual(receipt.email_status, 'pending')
        call_command('send_payment_receipts', stdout=io.StringIO())
        call_command('send_payment_receipts', stdout=io.StringIO())
        self.assertEqual(len(mail.outbox), 1)

    def test_manager_can_correct_supplier_email_before_explicit_retry(self):
        self.submit(execute_email=False)
        receipt = SupplierPaymentReceipt.objects.get()
        self.supplier.email = 'correct-factory@example.com'
        self.supplier.save()
        response = self.staff.post(f'/api/supplier-order/{self.order.pk}/payment-email/{receipt.pk}/retry/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mail.outbox[0].to, ['correct-factory@example.com'])

    def test_fresh_inflight_email_cannot_be_retried_but_stale_one_requires_confirmation(self):
        self.submit(execute_email=False)
        receipt = SupplierPaymentReceipt.objects.get()
        receipt.email_status = 'sending'
        receipt.email_started_at = timezone.now()
        receipt.save()
        url = f'/api/supplier-order/{self.order.pk}/payment-email/{receipt.pk}/retry/'
        self.assertEqual(self.staff.post(url, {'confirm_resend':True}, format='json').status_code, 400)
        receipt.email_started_at -= timedelta(minutes=10)
        receipt.save()
        self.assertEqual(self.staff.post(url).status_code, 400)
        self.assertEqual(self.staff.post(url, {'confirm_resend':True}, format='json').status_code, 200)
        self.assertEqual(len(mail.outbox), 1)

    def test_payment_notification_read_and_hide_are_user_scoped(self):
        self.submit()
        response = self.staff.get('/api/notifications/')
        item = next(item for item in response.data['results'] if item['kind'] == 'payment_receipt')
        self.assertFalse(item['is_read'])
        payload = {'kind':'payment_receipt','source_id':item['source_id']}
        self.assertEqual(self.staff.post('/api/notifications/read/', payload).status_code, 200)
        self.assertEqual(self.staff.post('/api/notifications/hide/', payload).status_code, 200)
        self.assertFalse(self.staff.get('/api/notifications/').data['results'])
        self.staff.force_authenticate(self.other)
        self.assertEqual(self.staff.post('/api/notifications/read/', payload).status_code, 404)

    def test_missing_email_or_qr_prevents_creation(self):
        self.supplier.email = ''
        self.supplier.save()
        self.assertEqual(self.staff.post(self.url).status_code, 400)
        self.supplier.email = 'factory@example.com'
        self.supplier.qr_code_image = ''
        self.supplier.save()
        self.order.payment_details_qr = ''
        self.order.save()
        self.assertEqual(self.staff.post(self.url).status_code, 400)

    def test_receipt_cannot_be_deleted_before_email_is_sent(self):
        self.submit(execute_email=False)
        attachment = SupplierOrderAttachment.objects.get()
        url = f'/api/supplier-order/{self.order.pk}/attachments/{attachment.pk}/'
        self.assertEqual(self.staff.delete(url).status_code, 400)

    def test_cancelling_order_blocks_pending_shipping_email_and_retry(self):
        self.submit(execute_email=False)
        self.order.status = SupplierOrderStatus.objects.create(company=self.company, name='Cancelled', code='cancelled')
        self.order.save()
        call_command('send_payment_receipts', stdout=io.StringIO())
        receipt = SupplierPaymentReceipt.objects.get()
        self.assertEqual(receipt.email_status, 'failed')
        self.assertEqual(receipt.email_error, 'OrderCancelled')
        self.assertEqual(len(getattr(mail, 'outbox', [])), 0)
        url = f'/api/supplier-order/{self.order.pk}/payment-email/{receipt.pk}/retry/'
        self.assertEqual(self.staff.post(url).status_code, 400)

