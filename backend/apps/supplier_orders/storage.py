import uuid

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateSupplierStorage(FileSystemStorage):
    def __init__(self):
        super().__init__(location=settings.BASE_DIR / 'private_supplier_files')

    def url(self, name):
        raise ValueError('Supplier uploads require an authenticated download.')


def supplier_upload_path(instance, filename):
    return f'{instance.order.company_id}/{instance.order_id}/{uuid.uuid4().hex}'


def logistics_upload_path(instance, filename):
    return f'{instance.batch.link.company_id}/logistics/{instance.batch_id}/{uuid.uuid4().hex}'
