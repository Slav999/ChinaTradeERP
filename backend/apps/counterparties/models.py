from django.db import models
from django.utils.crypto import get_random_string
from core.models import BaseModel, ChangeLog
from users.models import Company, CustomUser
from django.conf import settings
from django.db.models import Sum
from decimal import Decimal
from supplier_orders.storage import PrivateSupplierStorage
import uuid


def counterparty_document_path(instance, filename):
    return f'{instance.counterparty.company_id}/counterparties/{instance.counterparty_id}/{uuid.uuid4().hex}'


class CounterpartyStatus(models.Model):
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='counterparty_statuses',
    )
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=50, null=True, blank=True)
    translations = models.JSONField(default=dict, blank=True)
    is_system = models.BooleanField(default=False)
    color = models.CharField(max_length=7, default='#999999')

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['company', 'name'], name='unique_counterparty_status_per_company'),
            models.UniqueConstraint(fields=['company', 'code'], name='unique_counterparty_status_code_per_company'),
        ]

    def display_name(self, language=None):
        from core.statuses import status_display_name
        return status_display_name(self, language)

    def __str__(self):
        return self.name


class Counterparty(BaseModel):
    @property
    def supplier_currency_code(self):
        return self.company.base_currency_code if self.type == 'local' else 'CNY'

    @property
    def deposit_balance_cny(self):
        return self.deposit_balance('CNY', 'supplier')

    def deposit_balance(self, currency_code, account):
        return self.deposit_entries.filter(currency_code=currency_code, account=account).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='counterparties'
    )
    name = models.CharField(max_length=255)
    type = models.CharField(max_length=20, choices=[('china', 'Chinese'), ('local', 'Local')])
    is_supplier = models.BooleanField(default=False)
    is_customer = models.BooleanField(default=False)
    unique_code = models.CharField(max_length=50, blank=True)
    address = models.TextField(blank=True, null=True)
    qr_code_image = models.ImageField(upload_to='qr_codes/', blank=True, null=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    source = models.CharField(max_length=255, blank=True)
    status = models.ForeignKey(CounterpartyStatus, on_delete=models.SET_NULL, null=True, blank=True)

    def save(self, *args, **kwargs):
        if not self.unique_code:
            prefix = 'CN' if self.type == 'china' else 'LC'
            random_part = get_random_string(6).upper()
            self.unique_code = f'{prefix}-{random_part}'
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.get_type_display()})"

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['company', 'unique_code'], name='unique_counterparty_code_per_company'),
        ]


class CounterpartyChangeLog(ChangeLog):
    counterparty = models.ForeignKey(
        'Counterparty',
        on_delete=models.CASCADE,
        related_name='history'
    )

    def __str__(self):
        return f"{self.counterparty.name}: {self.field_name} changed"


class CounterpartyDocument(models.Model):
    counterparty = models.ForeignKey(Counterparty, on_delete=models.CASCADE, related_name='documents')
    file = models.FileField(storage=PrivateSupplierStorage(), upload_to=counterparty_document_path)
    original_name = models.CharField(max_length=255)
    title = models.CharField(max_length=255)
    comment = models.TextField(blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)


class DepositEntry(models.Model):
    counterparty = models.ForeignKey(Counterparty, on_delete=models.PROTECT, related_name='deposit_entries')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency_code = models.CharField(max_length=3, default='CNY')
    account = models.CharField(max_length=8, choices=[('supplier', 'Supplier'), ('customer', 'Customer')], default='supplier')
    comment = models.CharField(max_length=500)
    order = models.ForeignKey('supplier_orders.SupplierOrder', null=True, blank=True, on_delete=models.PROTECT, related_name='deposit_entries')
    customer_order = models.ForeignKey('customer_orders.CustomerOrder', null=True, blank=True, on_delete=models.PROTECT, related_name='deposit_entries')
    offset = models.ForeignKey('DepositOffset', null=True, blank=True, on_delete=models.PROTECT, related_name='entries')
    purpose = models.CharField(max_length=16, blank=True)
    request_id = models.UUIDField()
    reversal_of = models.OneToOneField('self', null=True, blank=True, on_delete=models.PROTECT, related_name='reversal')
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['counterparty', 'request_id'], name='unique_counterparty_deposit_request'),
            models.CheckConstraint(condition=~models.Q(amount=0), name='deposit_entry_nonzero'),
        ]


class DepositOffset(models.Model):
    counterparty = models.ForeignKey(Counterparty, on_delete=models.PROTECT, related_name='deposit_offsets')
    currency_code = models.CharField(max_length=3)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    comment = models.CharField(max_length=500)
    request_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    reversed_at = models.DateTimeField(null=True, blank=True)
    reversed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    reversal_comment = models.CharField(max_length=500, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['counterparty','request_id'], name='unique_deposit_offset_request'),
                       models.CheckConstraint(condition=models.Q(amount__gt=0), name='deposit_offset_positive')]
