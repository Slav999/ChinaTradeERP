from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock
import base64
import re
import zlib

from django.test import SimpleTestCase
from PIL import Image as PILImage

from .order_documents import _product_thumbnail, build_customer_order_pdf, build_supplier_order_pdf


def sample_order():
    buffer = BytesIO()
    PILImage.new('RGB', (480, 180), '#537da1').save(buffer, 'PNG')
    photo = Mock()
    photo.open.side_effect = lambda mode: BytesIO(buffer.getvalue())
    company = SimpleNamespace(name='Example company', logo=None, work_email='example@example.com',
                              phone='', address='', bank_details='Example bank', base_currency_code='KZT')
    items = []
    for index, image in enumerate([photo, None]):
        product = SimpleNamespace(image=image, sku=f'DCD16-{index + 1}', name='Fabric sample with a longer product name',
                                  unit=SimpleNamespace(name='m'), sale_price=Decimal('1250.00'))
        items.append(SimpleNamespace(product=product, quantity=Decimal('57.80'), unit='m', discount_pct=Decimal('0.05')))
    manager = Mock()
    manager.select_related.return_value.all.return_value = items
    return SimpleNamespace(company=company, order_number='27', supplier=SimpleNamespace(name='Example factory'),
                           customer=SimpleNamespace(name='Example customer'), shipping_address='Example warehouse',
                           supplier_comment='', customer_comment='', discount_pct=Decimal('0'), items=manager)


class OrderDocumentPhotoTests(SimpleTestCase):
    def test_supplier_pdf_has_clickable_copyable_form_url(self):
        target = 'https://erp.example.com/supplier-upload#token=' + 'A' * 43
        pdf = build_supplier_order_pdf(sample_order(), supplier_url=target)
        self.assertIn(target.encode(), pdf)
        self.assertIn(b'/Subtype /Link', pdf)
        self.assertIn(b'/URI', pdf)

    def test_recipient_comments_are_in_generated_pdfs_as_plain_text(self):
        order = sample_order()
        order.supplier_comment = 'COMMENT_FOR_SUPPLIER_123 <fragile> & thanks'
        order.customer_comment = 'COMMENT_FOR_CUSTOMER_456 <fragile> & thanks'
        for builder, marker in [(build_supplier_order_pdf, b'COMMENT_FOR_SUPPLIER_123'),
                                (build_customer_order_pdf, b'COMMENT_FOR_CUSTOMER_456')]:
            with self.subTest(builder=builder.__name__):
                pdf = builder(order)
                streams = []
                for match in re.finditer(rb'stream\r?\n(.*?)endstream', pdf, re.S):
                    data = match.group(1).strip()
                    try:
                        if data.endswith(b'~>'):
                            data = base64.a85decode(data, adobe=True)
                        data = zlib.decompress(data)
                    except (ValueError, zlib.error):
                        continue
                    streams.append(data)
                contents = b'\n'.join(stream for stream in streams if marker in stream)
                # ReportLab can split escaped XML entities across separate PDF text operators.
                text = b''.join(re.findall(rb'\(((?:\\.|[^\\)])*)\)\s*Tj', contents))
                self.assertTrue(marker in text, 'The recipient comment must be present in the PDF text.')
                self.assertTrue(b'<fragile> & thanks' in text, 'Comment markup must render as literal text.')

    def test_both_documents_embed_product_photo(self):
        for builder in (build_supplier_order_pdf, build_customer_order_pdf):
            with self.subTest(builder=builder.__name__):
                pdf = builder(sample_order())
                self.assertTrue(pdf.startswith(b'%PDF'))
                self.assertIn(b'/Subtype /Image', pdf)

    def test_missing_or_corrupt_photo_does_not_block_documents(self):
        order = sample_order()
        product = order.items.select_related().all()[0].product
        for contents in (b'broken image', None):
            if contents is None:
                product.image.open.side_effect = FileNotFoundError('Missing photo')
            else:
                product.image.open.side_effect = lambda mode: BytesIO(contents)
            self.assertEqual(_product_thumbnail(product), '')
            for builder in (build_supplier_order_pdf, build_customer_order_pdf):
                self.assertTrue(builder(order).startswith(b'%PDF'))

    def test_thumbnail_is_small_square(self):
        image = _product_thumbnail(sample_order().items.select_related().all()[0].product)
        self.assertEqual((image.imageWidth, image.imageHeight), (240, 240))
        self.assertEqual(image.drawWidth, image.drawHeight)
