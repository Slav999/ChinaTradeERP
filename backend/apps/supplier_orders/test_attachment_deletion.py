from django.core.files.base import ContentFile
from rest_framework.test import APITestCase

from . import test_supplier_portal as fixtures
from .models import SupplierOrder, SupplierOrderAttachment


class SampleAttachmentDeletionTests(APITestCase):
    setUp = fixtures.SupplierPortalTests.setUp

    def sample_file(self):
        sample=SupplierOrder.objects.create(company=self.company,supplier=self.supplier,status=self.status,
            is_sample=True,trip_name='Test trip',created_by=self.manager)
        attachment=SupplierOrderAttachment(order=sample,source='supplier',original_name='sample.pdf')
        attachment.private_file.save('sample.pdf',ContentFile(b'test attachment'))
        return sample,attachment

    def test_sample_and_trip_files_can_be_deleted_without_changing_the_order(self):
        sample,attachment=self.sample_file()
        storage,name=attachment.private_file.storage,attachment.private_file.name
        response=self.staff.delete(f'/api/supplier-order/{sample.pk}/attachments/{attachment.pk}/')
        self.assertEqual(response.status_code,204,response.data)
        self.assertFalse(storage.exists(name))
        sample.refresh_from_db();self.assertTrue(sample.is_sample)
        self.assertEqual(sample.trip_name,'Test trip')
        self.assertEqual(sample.history.get(field_name='attachment').old_value,'sample.pdf')

    def test_sample_file_deletion_requires_manage_permission_and_company_access(self):
        sample,attachment=self.sample_file()
        url=f'/api/supplier-order/{sample.pk}/attachments/{attachment.pk}/'
        self.staff.force_authenticate(self.viewer)
        self.assertEqual(self.staff.delete(url).status_code,403)
        self.staff.force_authenticate(self.other_user)
        self.assertEqual(self.staff.delete(url).status_code,404)
        self.assertTrue(SupplierOrderAttachment.objects.filter(pk=attachment.pk).exists())
