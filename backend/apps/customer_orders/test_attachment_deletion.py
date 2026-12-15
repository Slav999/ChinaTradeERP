from unittest.mock import patch

from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.test import override_settings
from rest_framework.test import APITestCase

from . import test_payments as fixtures
from .models import CustomerOrderAttachment, CustomerOrder, CustomerOrderPayment
from users.models import Company, CustomUser


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', DEFAULT_FROM_EMAIL='erp@example.test')
class CustomerAttachmentDeletionTests(APITestCase):
    setUp = fixtures.CustomerPaymentTests.setUp
    post = fixtures.CustomerPaymentTests.post
    file = fixtures.CustomerPaymentTests.file

    def delete_url(self, attachment):
        return f'/api/customer-order/{self.order.pk}/attachments/{attachment.pk}/'

    def test_payment_file_can_be_deleted_without_changing_settlements(self):
        self.post(method='bank',files=[self.file()])
        attachment=self.order.attachments.get()
        summary=self.client.get(self.url).data['summary']
        storage,name=attachment.private_file.storage,attachment.private_file.name
        url=self.delete_url(attachment)
        with self.captureOnCommitCallbacks(execute=True):
            response=self.client.delete(url)
        self.assertEqual(response.status_code,204,response.data)
        self.assertFalse(storage.exists(name))
        self.assertEqual(self.order.payments.count(),1)
        self.assertEqual(self.client.get(self.url).data['summary'],summary)
        self.assertEqual(self.client.delete(url).status_code,404)
        self.assertEqual(self.order.history.get(field_name='payment_attachment').old_value,'payment.png')

    def test_sent_pdf_can_be_deleted_while_send_history_and_date_remain(self):
        self.assertEqual(self.client.post(f'/api/customer-order/{self.order.pk}/send/').status_code,200)
        attachment=self.order.attachments.get(category='sent_pdf')
        storage,name=attachment.private_file.storage,attachment.private_file.name
        self.order.refresh_from_db();sent_at=self.order.sent_at
        with self.captureOnCommitCallbacks(execute=True):
            response=self.client.delete(self.delete_url(attachment))
        self.assertEqual(response.status_code,204,response.data)
        self.assertFalse(storage.exists(name))
        self.order.refresh_from_db();self.assertEqual(self.order.sent_at,sent_at)
        self.assertTrue(self.order.history.filter(field_name='sent_pdf').exists())
        self.assertTrue(self.order.history.filter(field_name='payment_attachment').exists())

    def test_ordinary_file_deletion_keeps_standard_history(self):
        field=CustomerOrderAttachment._meta.get_field('file')
        with patch.object(field,'storage',FileSystemStorage(location=self.temp.name)):
            attachment=CustomerOrderAttachment.objects.create(order=self.order,file=ContentFile(b'catalog',name='catalog.pdf'))
            storage,name=attachment.file.storage,attachment.file.name
            with self.captureOnCommitCallbacks(execute=True):
                response=self.client.delete(self.delete_url(attachment))
            self.assertEqual(response.status_code,204,response.data)
            self.assertFalse(storage.exists(name))
            self.assertTrue(self.order.history.filter(field_name='attachment').exists())

    def test_file_of_another_order_cannot_be_deleted(self):
        self.post(method='bank',files=[self.file()])
        attachment=self.order.attachments.get()
        another=CustomerOrder.objects.create(company=self.company,customer=self.customer,status=self.status,created_by=self.user)
        self.assertEqual(self.client.delete(f'/api/customer-order/{another.pk}/attachments/{attachment.pk}/').status_code,404)
        self.assertTrue(self.order.attachments.filter(pk=attachment.pk).exists())

    def test_other_company_cannot_delete_customer_files(self):
        self.post(method='bank',files=[self.file()])
        attachment=self.order.attachments.get()
        company=Company.objects.create(name='Unrelated')
        outsider=CustomUser.objects.create_user(username='file-outsider',email='file-outsider@example.test',company=company,is_company_admin=True)
        self.client.force_authenticate(outsider)
        self.assertEqual(self.client.delete(self.delete_url(attachment)).status_code,404)
        self.assertTrue(CustomerOrderPayment.objects.filter(order=self.order).exists())
