from decimal import Decimal
from django.core import mail
from django.test import override_settings
from rest_framework.test import APITestCase, APIClient

from counterparties.models import Counterparty
from products.models import Product
from users.models import Company, CustomUser
from .models import SupplierOrder, SupplierOrderItem, SupplierOrderLink, SupplierOrderStatus
from .supplier_portal import token_for_link


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                   DEFAULT_FROM_EMAIL='erp@example.com', FRONTEND_URL='https://erp.example.com/')
class SupplierSendTests(APITestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Order sender', work_email='buyer@example.com')
        self.manager = CustomUser.objects.create_user(username='order-sender', email='sender@example.com',
            company=self.company, is_company_admin=True)
        self.client.force_authenticate(self.manager)
        self.factory = Counterparty.objects.create(company=self.company, name='Factory', type='china',
            is_supplier=True, email='factory@example.com')
        self.status = SupplierOrderStatus.objects.create(company=self.company, name='Waiting for proforma')
        self.order = SupplierOrder.objects.create(company=self.company, supplier=self.factory, status=self.status)
        product = Product.objects.create(company=self.company, supplier=self.factory, sku='FABRIC-001', name='Fabric')
        SupplierOrderItem.objects.create(order=self.order, product=product, quantity=Decimal('57.80'))
        self.url = f'/api/supplier-order/{self.order.pk}/send/'

    def test_first_order_email_and_pdf_contain_the_same_working_supplier_link(self):
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        link = SupplierOrderLink.objects.get(order=self.order)
        token = token_for_link(link)
        target = f'https://erp.example.com/supplier-upload#token={token}'
        email = mail.outbox[0]
        self.assertEqual(email.to, ['factory@example.com'])
        self.assertIn('proforma', email.body)
        self.assertIn('形式发票', email.body)
        self.assertIn(target, email.body)
        self.assertIn(f'href="{target}"', email.alternatives[0][0])
        self.assertEqual(len(email.attachments), 1)
        pdf = email.attachments[0][1]
        self.assertTrue(pdf.startswith(b'%PDF'))
        self.assertIn(target.encode(), pdf)
        self.assertIn(b'/URI', pdf)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.status)
        self.assertIsNotNone(self.order.sent_at)
        public = APIClient()
        public.credentials(HTTP_AUTHORIZATION='Supplier ' + token)
        self.assertEqual(public.get('/api/public/supplier-upload/').status_code, 200)
        fragment = self.client.post(f'/api/supplier-order/{self.order.pk}/supplier-link/').data['fragment']
        self.assertEqual(fragment, f'token={token}')

    def test_resending_order_reuses_existing_supplier_link(self):
        self.client.post(f'/api/supplier-order/{self.order.pk}/supplier-link/')
        token = token_for_link(SupplierOrderLink.objects.get())
        self.assertEqual(self.client.post(self.url).status_code, 200)
        self.assertEqual(self.client.post(self.url).status_code, 200)
        self.assertEqual(SupplierOrderLink.objects.count(), 1)
        for email in mail.outbox:
            self.assertIn(f'#token={token}', email.body)

    def test_missing_email_and_closed_order_do_not_send_or_create_link(self):
        self.factory.email = ''
        self.factory.save(update_fields=['email'])
        self.assertEqual(self.client.post(self.url).status_code, 400)
        self.assertFalse(SupplierOrderLink.objects.exists())
        self.factory.email = 'factory@example.com'
        self.factory.save(update_fields=['email'])
        self.order.status = SupplierOrderStatus.objects.create(company=self.company, name='Cancelled', code='cancelled')
        self.order.save()
        self.assertEqual(self.client.post(self.url).status_code, 400)
        self.assertFalse(SupplierOrderLink.objects.exists())
        self.assertEqual(len(mail.outbox), 0)
