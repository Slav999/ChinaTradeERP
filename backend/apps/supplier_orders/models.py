from django.db import models
from django.core.exceptions import ObjectDoesNotExist
from core.models import BaseModel, ChangeLog, AnnualOrderModel
from counterparties.models import Counterparty
from products.models import Product
from users.models import Company
from decimal import Decimal
from django.conf import settings
from django.utils import timezone
from .storage import PrivateSupplierStorage, supplier_upload_path, logistics_upload_path


def get_default_shipping_address(company=None):
    """
    Возвращает дефолтный адрес из единственной записи ShippingAddress (если есть).
    """
    return company.china_warehouse_address if company and company.china_warehouse_address else ''


class SupplierOrderStatus(models.Model):
    """Статусы заказа поставщику (админ может добавлять/редактировать)"""
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='supplier_order_statuses',
    )
    name = models.CharField("Name", max_length=100)
    code = models.CharField(max_length=50, null=True, blank=True)
    translations = models.JSONField(default=dict, blank=True)
    is_system = models.BooleanField(default=False)
    is_retired = models.BooleanField(default=False)
    closes_supplier_access = models.BooleanField(default=False)
    color = models.CharField("Цвет (hex)", max_length=7, default="#007bff")

    class Meta:
        verbose_name = "Статус заказа поставщику"
        constraints = [
            models.UniqueConstraint(fields=['company', 'name'], name='unique_supplier_order_status_per_company'),
            models.UniqueConstraint(fields=['company', 'code'], name='unique_supplier_order_status_code_per_company'),
        ]
        verbose_name_plural = "Статусы заказа поставщику"

    def __str__(self):
        return self.name

    def display_name(self, language=None):
        from core.statuses import status_display_name
        return status_display_name(self, language)



class ShippingAddress(models.Model):
    """Default supplier shipping address settings."""
    company = models.OneToOneField(
        Company,
        on_delete=models.CASCADE,
        related_name='supplier_shipping_address',
    )
    default_shipping_address = models.TextField(
        "Default Shipping Address", blank=True
    )

    def __str__(self):
        return self.default_shipping_address or '-'


class SupplierOrder(AnnualOrderModel):
    """Supplier order"""
    status_entered_at = models.DateTimeField(default=timezone.now, editable=False)
    responsible = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='assigned_supplier_orders')
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='supplier_orders',
    )
    is_sample = models.BooleanField('Sample order', default=False, db_index=True)
    trip_name = models.CharField('Trip / exhibition / meeting', max_length=255, blank=True, default='')
    has_defects = models.BooleanField('Has defects', default=False)
    order_number = models.CharField(
        "Order Number", max_length=50
    )
    created_at = models.DateTimeField(
        "Дата создания", auto_now_add=True
    )
    status = models.ForeignKey(
        SupplierOrderStatus,
        verbose_name="Статус",
        on_delete=models.PROTECT,
        related_name="supplier_orders",
    )
    supplier = models.ForeignKey(
        Counterparty,
        verbose_name="Поставщик",
        on_delete=models.PROTECT,
        related_name="purchase_orders",
    )
    customer = models.ForeignKey(
        Counterparty,
        verbose_name="Покупатель",
        on_delete=models.PROTECT,
        related_name="sales_orders",
        blank=True,
        null=True,
    )
    customer_order = models.ForeignKey(
        'customer_orders.CustomerOrder',
        verbose_name='Customer Order',
        on_delete=models.SET_NULL,
        related_name='supplier_orders',
        blank=True,
        null=True,
    )
    planned_receipt_date = models.DateField(
        "План. дата приёмки", blank=True, null=True
    )
    shipping_address = models.TextField(
        "Адрес отгрузки",
        blank=True,
    )
    shipping_code = models.CharField(
        "Код точки отгрузки", max_length=100, blank=True
    )
    shipment_date = models.DateField(
        "Дата отгрузки", blank=True, null=True
    )
    sent_at = models.DateTimeField(
        "Дата отправки письма", blank=True, null=True
    )
    china_exit_date = models.DateField(
        "Дата выхода из Китая", blank=True, null=True
    )
    supplier_comment = models.TextField(
        "Комментарий для поставщика", blank=True
    )
    internal_comment = models.TextField(
        "Внутренний комментарий", blank=True
    )
    # Legacy *_cny amount names are retained in the API; currency_code defines their currency.
    currency_code = models.CharField(max_length=3, default="CNY", editable=False)
    amount_cny = models.DecimalField(
        "Сумма в валюте закупки",
        max_digits=12,
        decimal_places=2,
        blank=True,
        null=True,
    )
    prepayment_amount_cny = models.DecimalField('Prepayment, CNY', max_digits=12, decimal_places=2, null=True, blank=True)
    prepayment_date = models.DateField('Prepayment date', null=True, blank=True)
    cny_to_local_rate = models.DecimalField(
        "CNY to local rate at order creation",
        max_digits=18,
        decimal_places=6,
        default=Decimal('1.00'),
        editable=False,
    )
    company_currency_code = models.CharField(
        "Company currency at order creation",
        max_length=3,
        blank=True,
        default='',
        editable=False,
    )
    company_currency_symbol = models.CharField(
        "Company currency symbol at order creation",
        max_length=12,
        blank=True,
        default='',
        editable=False,
    )
    track_number = models.TextField("Трек-номер", blank=True)
    delivery_date = models.DateField(
        "Дата получения", blank=True, null=True
    )
    logistic_invoice_no = models.CharField(
        "Номер накладной логистов", max_length=200, blank=True
    )
    production_due_date = models.DateField(
        "Срок производства до", blank=True, null=True
    )
    payment_date = models.DateField(
        "Дата оплаты", blank=True, null=True
    )
    payment_details_qr = models.ImageField(
        "QR для оплаты",
        upload_to='qr_codes/',
        blank=True,
        help_text="Подгружается из карточки поставщика",
    )

    class Meta:
        verbose_name = "Заказ поставщику"
        verbose_name_plural = "Заказы поставщику"
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['customer_order', 'supplier']),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'order_year', 'is_sample', 'order_number'], name='unique_supplier_order_number_per_kind_year'),
        ]

    @property
    def purchase_to_local_rate(self):
        return self.cny_to_local_rate if self.currency_code == 'CNY' else Decimal('1')

    def number_sequence_kind(self):
        return 'sampleorder' if self.is_sample else super().number_sequence_kind()

    def number_sequence_orders(self):
        return super().number_sequence_orders().filter(is_sample=self.is_sample)

    def save(self, *args, **kwargs):
        if self._state.adding and not self.responsible_id:
            self.responsible_id = self.created_by_id
        if not self._state.adding and (kwargs.get('update_fields') is None or {'status', 'status_id'} & set(kwargs['update_fields'])):
            previous_status = type(self).objects.filter(pk=self.pk).values_list('status_id', flat=True).first()
            if previous_status != self.status_id:
                self.status_entered_at = timezone.now()
                if kwargs.get('update_fields') is not None:
                    kwargs['update_fields'] = set(kwargs['update_fields']) | {'status_entered_at'}
        if not self.company_id:
            if self.supplier_id:
                self.company = self.supplier.company
            elif self.customer_id:
                self.company = self.customer.company
        if self._state.adding and not self.shipping_address:
            self.shipping_address = get_default_shipping_address(self.company if self.company_id else None)
        if self._state.adding and self.company_id:
            try:
                from products.models import CompanySettings
                self.cny_to_local_rate = CompanySettings.objects.get(company_id=self.company_id).cny_to_local_rate
            except ObjectDoesNotExist:
                self.cny_to_local_rate = Decimal('1.00')
            self.currency_code = self.company.base_currency_code if self.supplier.type == 'local' else 'CNY'
            self.company_currency_code = self.company.base_currency_code or ''
            self.company_currency_symbol = (
                self.company.base_currency_symbol or self.company_currency_code
            )
        # Подставляем QR из поставщика если не указан
        if self.supplier and not self.payment_details_qr:
            self.payment_details_qr = self.supplier.qr_code_image
        super().save(*args, **kwargs)
        from django.core.cache import cache
        cache.delete(f'order-deadlines:{self.company_id}')

        # Revocation is permanent: reopening an order must not revive an old URL.
        if self.status_id and (
            self.status.code in {'received', 'cancelled'} or self.status.closes_supplier_access
        ):
            self.supplier_links.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())
            self.payment_requests.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())
        elif self.status_id and self.status.code in {'shipped', 'in_transit', 'departed_china'}:
            self.payment_requests.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())

    def __str__(self):
        return f"№{self.order_number} — {self.supplier.name}"


class SupplierOrderItem(models.Model):
    """Товары/позиции в заказе поставщику"""
    order = models.ForeignKey(
        SupplierOrder,
        verbose_name="Заказ",
        on_delete=models.CASCADE,
        related_name='items'
    )
    product = models.ForeignKey(
        Product,
        verbose_name="Товар",
        on_delete=models.PROTECT,
        related_name='supplier_order_items'
    )
    quantity = models.DecimalField(
        "Количество",
        max_digits=10,
        decimal_places=2,
        default=0,
    )
    defective_quantity = models.DecimalField(
        "Defective quantity",
        max_digits=10,
        decimal_places=2,
        default=0,
    )
    unit_price_cny = models.DecimalField(
        "Purchase price per unit at order creation",
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        default=None,
    )
    unit = models.CharField(
        "Единица измерения", max_length=20, blank=True
    )
    comment = models.TextField(
        "Комментарий к позиции", blank=True
    )
    receipt_comment = models.TextField('Receipt inspection note', blank=True, default='')

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(defective_quantity__gte=0),
                name='supplier_item_defective_quantity_nonnegative',
            ),
            models.CheckConstraint(
                condition=models.Q(defective_quantity__lte=models.F('quantity')),
                name='supplier_item_defective_quantity_lte_quantity',
            ),
        ]

    def save(self, *args, **kwargs):
        if self._state.adding and self.product_id and self.unit_price_cny is None:
            from .currency import product_purchase_amount
            self.unit_price_cny = product_purchase_amount(self.product, self.order)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product.name} — {self.quantity} {self.unit}"


class SupplierOrderAttachment(models.Model):
    order = models.ForeignKey(
        SupplierOrder,
        related_name='attachments',
        on_delete=models.CASCADE,
        verbose_name='Order'
    )
    file = models.FileField(
        upload_to='supplier_order_attachments/',
        verbose_name='Attachment'
    )
    uploaded_at = models.DateTimeField(
        'Uploaded at', auto_now_add=True
    )
    private_file = models.FileField(storage=PrivateSupplierStorage(), upload_to=supplier_upload_path, blank=True)
    original_name = models.CharField(max_length=200, blank=True)
    source = models.CharField(max_length=24, default='internal')

    class Meta:
        verbose_name = 'Order Attachment'
        verbose_name_plural = 'Order Attachments'

    def __str__(self):
        return f"Order #{self.order.order_number} – {self.file.name}"


class SupplierOrderChangeLog(ChangeLog):
    external_source = models.BooleanField(default=False)
    external_kind = models.CharField(max_length=16, blank=True, default='')
    supplier_order = models.ForeignKey(
        'SupplierOrder',
        on_delete=models.CASCADE,
        related_name='history'
    )

    def __str__(self):
        return f"{self.supplier_order.order_number}: {self.field_name} changed"


class SupplierOrderLink(models.Model):
    order = models.ForeignKey(SupplierOrder, on_delete=models.CASCADE, related_name='supplier_links')
    token_hash = models.CharField(max_length=64, unique=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)


class SupplierSubmission(models.Model):
    link = models.ForeignKey(SupplierOrderLink, on_delete=models.CASCADE, related_name='submissions')
    request_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)
    amount_cny = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    track_number = models.CharField(max_length=200, blank=True)
    shipment_date = models.DateField(null=True, blank=True)
    track_applied = models.BooleanField(default=False)
    is_fully_shipped = models.BooleanField(null=True, blank=True, default=None)
    shipment_status_applied = models.BooleanField(default=False)
    proforma_status_applied = models.BooleanField(default=False)
    paid_amount_before = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    amount_changed_after_payment = models.BooleanField(default=False)
    attachment = models.ForeignKey(SupplierOrderAttachment, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['link', 'request_id'], name='unique_supplier_submission_request')]
        ordering = ['-created_at', '-id']


class SupplierSubmissionNotice(models.Model):
    submission = models.ForeignKey(SupplierSubmission, on_delete=models.CASCADE, related_name='notices')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    read_at = models.DateTimeField(null=True, blank=True)
    hidden_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['submission', 'user'], name='unique_supplier_submission_notice')]

    def __str__(self):
        return f'Supplier submission {self.submission_id} for user {self.user_id}'


class SupplierPaymentRequest(models.Model):
    purpose = models.CharField(max_length=16, default='full', choices=[('full','Full payment'),('prepayment','Prepayment'),('balance','Final payment')])
    order = models.ForeignKey(SupplierOrder, on_delete=models.CASCADE, related_name='payment_requests')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    token_hash = models.CharField(max_length=64, unique=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    amount_cny = models.DecimalField(max_digits=12, decimal_places=2)
    order_number = models.CharField(max_length=50)
    supplier_name = models.CharField(max_length=255)
    supplier_id_snapshot = models.PositiveBigIntegerField()
    recipient_email = models.EmailField()
    qr_hash = models.CharField(max_length=64)
    qr_image = models.FileField(storage=PrivateSupplierStorage(), upload_to=supplier_upload_path)
    card_image = models.FileField(storage=PrivateSupplierStorage(), upload_to=supplier_upload_path)


class SupplierPaymentReceipt(models.Model):
    order_total_cny = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    payment_request = models.ForeignKey(SupplierPaymentRequest, on_delete=models.CASCADE, related_name='receipts')
    amount_cny = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    attachment = models.ForeignKey(SupplierOrderAttachment, null=True, on_delete=models.SET_NULL, related_name='payment_receipts')
    additional_attachments = models.ManyToManyField(SupplierOrderAttachment, blank=True, related_name='additional_payment_receipts')
    uploaded_at = models.DateTimeField(auto_now_add=True)
    request_id = models.UUIDField()
    email_status = models.CharField(max_length=16, default='pending', choices=[
        ('pending', 'Pending'), ('sending', 'Sending'), ('sent', 'Sent'),
        ('failed', 'Failed'), ('uncertain', 'Delivery uncertain'),
    ])
    email_sent_at = models.DateTimeField(null=True, blank=True)
    email_started_at = models.DateTimeField(null=True, blank=True)
    email_attempts = models.PositiveIntegerField(default=0)
    email_error = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['payment_request', 'request_id'], name='unique_payment_receipt_request')]


class SupplierPaymentNotice(models.Model):
    receipt = models.ForeignKey(SupplierPaymentReceipt, on_delete=models.CASCADE, related_name='notices')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    read_at = models.DateTimeField(null=True, blank=True)
    hidden_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['receipt', 'user'], name='unique_supplier_payment_notice')]


class LogisticsLink(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    token_hash = models.CharField(max_length=64, unique=True)


class LogisticsBatch(models.Model):
    link = models.ForeignKey(LogisticsLink, on_delete=models.CASCADE, related_name='batches')
    waybill = models.CharField(max_length=100)
    departure_date = models.DateField()
    tracks = models.JSONField(default=list)
    results = models.JSONField(default=dict)
    orders = models.ManyToManyField(SupplierOrder, related_name='logistics_batches')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['link', 'waybill'], name='unique_logistics_waybill')]


class LogisticsFile(models.Model):
    batch = models.ForeignKey(LogisticsBatch, on_delete=models.CASCADE, related_name='files')
    request_id = models.UUIDField()
    digest = models.CharField(max_length=64)
    kind = models.CharField(max_length=16)
    private_file = models.FileField(storage=PrivateSupplierStorage(), upload_to=logistics_upload_path)
    original_name = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['batch', 'request_id'], name='unique_logistics_request'),
            models.UniqueConstraint(fields=['batch', 'digest', 'kind'], name='unique_logistics_document'),
        ]


class LogisticsNotice(models.Model):
    document = models.ForeignKey(LogisticsFile, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    results = models.JSONField(default=dict)
    read_at = models.DateTimeField(null=True, blank=True)
    hidden_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['document', 'user'], name='unique_logistics_notice')]


class SupplierDepositEmail(models.Model):
    entry = models.OneToOneField('counterparties.DepositEntry', on_delete=models.PROTECT, related_name='supplier_email')
    recipient_email = models.EmailField()
    subject = models.CharField(max_length=500)
    body = models.TextField()
    email_status = models.CharField(max_length=16, default='pending', choices=[
        ('pending', 'Pending'), ('sending', 'Sending'), ('sent', 'Sent'),
        ('failed', 'Failed'), ('uncertain', 'Delivery uncertain'), ('cancelled', 'Cancelled'),
    ])
    email_error = models.CharField(max_length=255, blank=True)
    email_attempts = models.PositiveIntegerField(default=0)
    email_started_at = models.DateTimeField(null=True, blank=True)
    email_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
