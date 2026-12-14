from supplier_orders.currency import product_purchase_amount, validate_local_purchase_rate
from core.responsibility import ResponsibleOrderMixin
from rest_framework import serializers
from decimal import Decimal
from django.db.models import Q
from .models import (
    SupplierOrder,
    SupplierOrderStatus,
    SupplierOrderChangeLog,
    SupplierOrderItem,
    ShippingAddress,
    SupplierOrderAttachment
)
from counterparties.models import Counterparty
from products.models import Product
from core.serializers import AuditFieldsMixinSerializer, ChangeLogBaseSerializer
from core.statuses import TranslatableStatusSerializerMixin
from counterparties.serializers import CounterpartySerializer
from products.serializers import ProductSerializer, UnitSerializer
from users.access import user_has_permission
from .supplier_portal import can_view_procurement_files
from .models import LogisticsFile


def _supplier_order_items_total_cny(order):
    total = Decimal('0.00')
    for item in order.items.select_related('product'):
        unit_price = item.unit_price_cny
        if unit_price is None:
            unit_price = product_purchase_amount(item.product, order)
        total += (item.quantity or Decimal('0.00')) * (unit_price or Decimal('0.00'))
    return total.quantize(Decimal('0.01'))


def _file_url(file_field, request, version_source=None):
    if not file_field:
        return None
    try:
        url = file_field.url
    except ValueError:
        return None
    if version_source and getattr(version_source, 'updated_at', None):
        separator = '&' if '?' in url else '?'
        url = f'{url}{separator}v={int(version_source.updated_at.timestamp())}'
    return request.build_absolute_uri(url) if request else url


def _supplier_order_qr_url(order, request):
    return _file_url(
        order.supplier.qr_code_image if order.supplier_id else None,
        request,
        order.supplier if order.supplier_id else None,
    ) or _file_url(
        order.payment_details_qr,
        request,
        order,
    )


class LinkedCustomerOrderSerializer(serializers.ModelSerializer):
    class Meta:
        from customer_orders.models import CustomerOrder
        model = CustomerOrder
        fields = ('id', 'order_number')


class SupplierOrderStatusSerializer(TranslatableStatusSerializerMixin, serializers.ModelSerializer):
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = SupplierOrderStatus
        fields = '__all__'
        read_only_fields = ('company', 'code', 'is_system', 'is_retired')
        extra_kwargs = {'name': {'required': False}}

    def validate_name(self, value):
        name = value.strip()
        request = self.context.get('request')
        queryset = SupplierOrderStatus.objects.filter(name__iexact=name)
        if request and request.user.is_authenticated:
            queryset = queryset.filter(company=request.user.company)
        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError('Status already exists.')
        return name


class ShippingAddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = ShippingAddress
        fields = ('id', 'default_shipping_address')


class SupplierOrderItemSerializer(serializers.ModelSerializer):
    product = ProductSerializer(read_only=True)
    unit = serializers.CharField(source='product.unit.name', read_only=True)

    product_id = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.all(),
        source='product',
        write_only=True
    )

    order = serializers.PrimaryKeyRelatedField(
        queryset=SupplierOrder.objects.all(),
        write_only=True)

    class Meta:
        model = SupplierOrderItem
        fields = (
            'id', 'order', 'product', 'product_id', 'quantity', 'defective_quantity', 'unit',
            'unit_price_cny', 'comment', 'receipt_comment',
        )
        extra_kwargs = {
            'unit_price_cny': {'required': False, 'allow_null': False},
        }
        read_only_fields = ('receipt_comment',)

    def validate_unit_price_cny(self, value):
        if value < 0:
            raise serializers.ValidationError('Purchase price cannot be negative.')
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        request = self.context.get('request')
        if 'unit_price_cny' in attrs and not user_has_permission(
            getattr(request, 'user', None), 'pricing.purchase.manage'
        ):
            raise serializers.ValidationError({
                'unit_price_cny': 'You do not have permission to change the purchase price.'
            })
        quantity = attrs.get('quantity', getattr(self.instance, 'quantity', Decimal('0.00')))
        defective = attrs.get(
            'defective_quantity',
            getattr(self.instance, 'defective_quantity', Decimal('0.00')),
        )
        if defective < 0:
            raise serializers.ValidationError({'defective_quantity': 'Defective quantity cannot be negative.'})
        if defective > quantity:
            raise serializers.ValidationError({'defective_quantity': 'Defective quantity cannot exceed quantity.'})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        if request and not user_has_permission(request.user, 'pricing.purchase.view'):
            data.pop('unit_price_cny', None)
        return data

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get('request')
        if request and not user_has_permission(request.user, 'pricing.purchase.view'):
            self.fields.pop('unit_price_cny', None)
        if request and request.user.is_authenticated:
            company = request.user.company
            self.fields['order'].queryset = SupplierOrder.objects.filter(
                company=company
            )
            self.fields['product_id'].queryset = Product.objects.filter(
                company=company,
                is_archived=False,
            )


class SupplierOrderAttachmentSerializer(serializers.ModelSerializer):
    file_name = serializers.SerializerMethodField()
    file = serializers.SerializerMethodField()

    class Meta:
        model = SupplierOrderAttachment
        fields = ('id', 'file', 'file_name', 'uploaded_at', 'source')

    def get_file(self, obj):
        request = self.context.get('request')
        if obj.source in {'supplier', 'payment', 'manager_proforma'}:
            path = f'/api/supplier-order/{obj.order_id}/supplier-files/{obj.pk}/'
            return request.build_absolute_uri(path) if request else path
        if not obj.file:
            return None
        return request.build_absolute_uri(obj.file.url) if request else obj.file.url

    def get_file_name(self, obj):
        return obj.original_name or obj.file.name.rsplit('/', 1)[-1]


class OrderCounterpartySummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Counterparty
        fields = ('id', 'name')


class SupplierOrderListSerializer(serializers.ModelSerializer):
    balance_to_pay_cny = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)

    supplier = OrderCounterpartySummarySerializer(read_only=True)
    customer = OrderCounterpartySummarySerializer(read_only=True)
    status = SupplierOrderStatusSerializer(read_only=True)
    payment_details_qr = serializers.ImageField(read_only=True)

    class Meta:
        model = SupplierOrder
        fields = (
            'is_sample', 'trip_name', 'id', 'order_number', 'order_year', 'is_previous_year', 'created_at', 'supplier', 'customer',
            'planned_receipt_date', 'shipment_date', 'delivery_date',
            'currency_code', 'amount_cny', 'balance_to_pay_cny', 'status', 'payment_details_qr', 'track_number', 'sent_at',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get('request')
        if request and not user_has_permission(request.user, 'pricing.purchase.view'):
            self.fields.pop('amount_cny', None)
            self.fields.pop('balance_to_pay_cny', None)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        if request and not user_has_permission(request.user, 'pricing.purchase.view'):
            data.pop('amount_cny', None)
        if 'amount_cny' in data and instance.amount_cny is None:
            data['amount_cny'] = str(_supplier_order_items_total_cny(instance))
        qr_url = _supplier_order_qr_url(instance, self.context.get('request'))
        if qr_url:
            data['payment_details_qr'] = qr_url
        return data


class SupplierOrderSerializer(ResponsibleOrderMixin, AuditFieldsMixinSerializer, serializers.ModelSerializer):
    payment_plan = serializers.SerializerMethodField()
    order_number = serializers.CharField(read_only=True)
    field_sources = serializers.SerializerMethodField()
    payment_state = serializers.SerializerMethodField()
    supplier = CounterpartySerializer(read_only=True)
    status = SupplierOrderStatusSerializer(read_only=True)

    supplier_id = serializers.PrimaryKeyRelatedField(
        queryset=Counterparty.objects.all(),
        source='supplier', write_only=True
    )
    status_id = serializers.PrimaryKeyRelatedField(
        queryset=SupplierOrderStatus.objects.all(),
        source='status', write_only=True,
        required=False, allow_null=True
    )

    customer = CounterpartySerializer(read_only=True)
    customer_id = serializers.PrimaryKeyRelatedField(
        queryset=Counterparty.objects.all(),
        source='customer', write_only=True,
        required=False, allow_null=True
    )
    customer_order = LinkedCustomerOrderSerializer(read_only=True)

    payment_details_qr = serializers.ImageField(read_only=True)
    items = SupplierOrderItemSerializer(many=True, required=False)
    attachments = SupplierOrderAttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = SupplierOrder
        fields = (
            'is_sample', 'trip_name', 'id', 'order_number', 'order_year', 'is_previous_year', 'created_at', 'updated_at', 'created_by', 'updated_by',
            'responsible', 'responsible_id', 'status', 'status_id', 'supplier_id', 'supplier', 'customer_id', 'customer',
            'customer_order',
            'planned_receipt_date', 'shipment_date', 'sent_at', 'china_exit_date', 'delivery_date',
            'shipping_address', 'shipping_code', 'supplier_comment', 'internal_comment',
            'amount_cny', 'prepayment_amount_cny', 'prepayment_date', 'payment_plan', 'track_number', 'logistic_invoice_no', 'production_due_date', 'payment_date',
            'currency_code', 'cny_to_local_rate', 'company_currency_code', 'company_currency_symbol',
            'payment_details_qr',
            'items', 'attachments', 'field_sources', 'payment_state',
        )
        read_only_fields = (
            'currency_code', 'cny_to_local_rate', 'company_currency_code', 'company_currency_symbol', 'prepayment_date',
        )

    def get_payment_state(self, instance):
        request = self.context.get('request')
        if request and not user_has_permission(request.user, 'pricing.purchase.view'):
            return None
        from .models import SupplierPaymentReceipt
        receipts = SupplierPaymentReceipt.objects.filter(payment_request__order=instance).select_related('payment_request')
        receipt = receipts.exclude(email_status='sent').order_by('uploaded_at').first() or receipts.order_by('-uploaded_at').first()
        if not receipt:
            return None
        return {'receipt_id': receipt.pk, 'email_status': receipt.email_status, 'received_at': receipt.uploaded_at,
                'email_started_at': receipt.email_started_at, 'recipient_email': receipt.payment_request.recipient_email,
                'purpose':receipt.payment_request.purpose}

    def get_payment_plan(self, instance):
        request=self.context.get('request')
        if request and not user_has_permission(request.user,'pricing.purchase.view'):
            return None
        from .payment_plan import payment_plan
        return payment_plan(instance)

    def get_field_sources(self, instance):
        fields = {'track_number'}
        request = self.context.get('request')
        if request is None or user_has_permission(request.user, 'pricing.purchase.view'):
            fields.add('amount_cny')
        sources = {}
        logs = instance.history.filter(field_name__in=fields).order_by('-changed_at', '-id')
        for field, external in logs.values_list('field_name', 'external_source'):
            if field not in sources:
                sources[field] = 'supplier' if external else 'staff'
            if len(sources) == len(fields):
                break
        return sources

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        if request and not user_has_permission(request.user, 'pricing.purchase.view'):
            data.pop('amount_cny', None)
            data.pop('prepayment_amount_cny', None)
            data.pop('prepayment_date', None)
            data.pop('payment_plan', None)
            data.pop('payment_state', None)
        if request and not can_view_procurement_files(request.user):
            data['attachments'] = [attachment for attachment in data['attachments'] if attachment['source'] not in {'supplier', 'payment', 'manager_proforma'}]
        else:
            for document in LogisticsFile.objects.filter(batch__orders=instance, batch__link__company=instance.company).select_related('batch').order_by('created_at'):
                path = f'/api/supplier-order/{instance.pk}/logistics-files/{document.pk}/'
                data['attachments'].append({'id': f'logistics-{document.pk}', 'file': request.build_absolute_uri(path) if request else path,
                    'file_name': document.original_name, 'uploaded_at': document.created_at,
                    'source': 'logistics', 'document_kind': document.kind, 'waybill': document.batch.waybill})
        if request and not user_has_permission(request.user, 'company.settings.manage'):
            data.pop('cny_to_local_rate', None)
        if 'amount_cny' in data and instance.amount_cny is None:
            data['amount_cny'] = str(_supplier_order_items_total_cny(instance))
        qr_url = _supplier_order_qr_url(instance, self.context.get('request'))
        if qr_url:
            data['payment_details_qr'] = qr_url
        return data

    def validate(self, attrs):
        if self.instance and attrs.get('is_sample', self.instance.is_sample) != self.instance.is_sample:
            raise serializers.ValidationError({'is_sample': 'Order type cannot be changed after creation.'})
        request = self.context.get('request')
        if (
            ('amount_cny' in attrs or 'prepayment_amount_cny' in attrs)
            and not user_has_permission(getattr(request, 'user', None), 'pricing.purchase.manage')
        ):
            raise serializers.ValidationError({
                'amount_cny': 'You do not have permission to change the purchase amount.'
            })
        if self.instance and self.instance.deposit_entries.exists():
            for field in ('supplier', 'prepayment_amount_cny'):
                if field in attrs and attrs[field] != getattr(self.instance, field):
                    raise serializers.ValidationError({field: 'Cannot change after deposit was applied.'})
            from .payment_plan import settled_amount
            covered = settled_amount(self.instance)
            total_after = attrs.get('amount_cny', self.instance.amount_cny)
            if total_after is None or total_after < covered:
                raise serializers.ValidationError({'amount_cny': 'Order total cannot be less than the settled amount.'})
        if 'prepayment_amount_cny' in attrs:
            amount=attrs['prepayment_amount_cny']
            if amount is not None and amount<0:
                raise serializers.ValidationError({'prepayment_amount_cny':'Prepayment must not be negative.'})
            attrs['prepayment_amount_cny']=amount or None
            if self.instance and attrs['prepayment_amount_cny']!=self.instance.prepayment_amount_cny and self.instance.payment_requests.filter(completed_at__isnull=False).exists():
                raise serializers.ValidationError({'prepayment_amount_cny':'Prepayment cannot be changed after payment receipts were uploaded.'})
        advance=attrs.get('prepayment_amount_cny',getattr(self.instance,'prepayment_amount_cny',None))
        total=attrs.get('amount_cny',getattr(self.instance,'amount_cny',None))
        if advance and total is not None and advance>=total:
            raise serializers.ValidationError({'prepayment_amount_cny':'Prepayment must be less than the order total.'})
        supplier = attrs.get('supplier', getattr(self.instance, 'supplier', None))
        customer = attrs.get('customer', getattr(self.instance, 'customer', None))
        status = attrs.get('status', getattr(self.instance, 'status', None))
        company = request.user.company if request and request.user.is_authenticated else None

        if self.instance is None and company and supplier:
            validate_local_purchase_rate(company, supplier)

        if company and supplier and supplier.company_id != company.id:
            raise serializers.ValidationError({'supplier_id': 'Selected supplier is not available for your company.'})
        if company and customer and customer.company_id != company.id:
            raise serializers.ValidationError({'customer_id': 'Selected customer is not available for your company.'})
        if company and status and status.company_id != company.id:
            raise serializers.ValidationError({'status_id': 'Selected status is not available for your company.'})
        if supplier and not supplier.is_supplier:
            raise serializers.ValidationError({'supplier_id': 'Selected counterparty is not marked as a supplier.'})
        if customer and not customer.is_customer:
            raise serializers.ValidationError({'customer_id': 'Selected counterparty is not marked as a customer.'})
        return attrs

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if request and not user_has_permission(user, 'pricing.purchase.view'):
            self.fields.pop('amount_cny', None)
            self.fields.pop('prepayment_amount_cny', None)
        if request and not user_has_permission(user, 'company.settings.manage'):
            self.fields.pop('cny_to_local_rate', None)
        if request and request.user.is_authenticated:
            company = request.user.company
            self.fields['status_id'].queryset = SupplierOrderStatus.objects.filter(company=company, is_retired=False)
            self.fields['supplier_id'].queryset = Counterparty.objects.filter(company=company, is_supplier=True)
            self.fields['customer_id'].queryset = Counterparty.objects.filter(company=company, is_customer=True)

    def create(self, validated_data):
        items_data = validated_data.pop('items', [])
        supplier = validated_data.pop('supplier')
        status = validated_data.pop('status', None)
        customer = validated_data.pop('customer', None)

        order = SupplierOrder(**validated_data)
        order.supplier = supplier
        if status is not None:
            order.status = status
        else:
            from .workflow import initial_supplier_status
            order.status = initial_supplier_status(order.company, order.is_sample)
        if customer is not None:
            order.customer = customer
        order.save()

        for item_data in items_data:
            SupplierOrderItem.objects.create(order=order, **item_data)

        self.save_attachments(order)
        return order

    def update(self, instance, validated_data):
        items_data = validated_data.pop('items', None)
        old_values = {k: getattr(instance, k) for k in validated_data.keys()}

        if 'supplier' in validated_data:
            instance.supplier = validated_data.pop('supplier')
        if 'status' in validated_data:
            instance.status = validated_data.pop('status')
        if 'customer' in validated_data:
            instance.customer = validated_data.pop('customer')

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        user = self.context['request'].user
        for field, old in old_values.items():
            new = getattr(instance, field)
            # если не изменилось — пропускаем
            if str(old) == str(new):
                continue

            # если старого значения нет — сохраняем пустую строку
            old_val = '' if old is None or old == '' else str(old)
            # для нового тоже можно аналогично, но, как правило, new всегда есть
            new_val = '' if new is None or new == '' else str(new)

            SupplierOrderChangeLog.objects.create(
                supplier_order=instance,
                field_name=field,
                old_value=old_val,
                new_value=new_val,
                changed_by=user,
            )

        if items_data is not None:
            instance.items.all().delete()
            for item_data in items_data:
                SupplierOrderItem.objects.create(order=instance, **item_data)

        self.save_attachments(instance)
        return instance

    def save_attachments(self, order):
        request = self.context['request']
        for document in request.FILES.getlist('attachments'):
            attachment = SupplierOrderAttachment.objects.create(order=order, file=document)
            SupplierOrderChangeLog.objects.create(supplier_order=order, field_name='attachment', old_value='',
                new_value=attachment.file.name, changed_by=request.user)


class SupplierOrderChangeLogSerializer(ChangeLogBaseSerializer):
    class Meta(ChangeLogBaseSerializer.Meta):
        model = SupplierOrderChangeLog
        fields = [*ChangeLogBaseSerializer.Meta.fields, 'external_source', 'external_kind']
