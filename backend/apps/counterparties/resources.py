from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from users.access import user_has_permission
from core.serializers import AuditActorField
from supplier_orders.uploads import validate_proforma
from .models import Counterparty, CounterpartyDocument, DepositEntry, CounterpartyChangeLog


def log_resource_change(counterparty, user, field, old, new):
    CounterpartyChangeLog.objects.create(counterparty=counterparty, changed_by=user,
        field_name=field, old_value=str(old), new_value=str(new))
    counterparty.updated_at = timezone.now()
    counterparty.updated_by = user
    Counterparty.objects.filter(pk=counterparty.pk).update(updated_at=counterparty.updated_at, updated_by=user)


def log_deposit_change(counterparty, user, currency, account, old_balance):
    log_resource_change(counterparty, user, f'deposit_{account}', f'{old_balance:.2f} {currency}',
        f'{counterparty.deposit_balance(currency,account):.2f} {currency}')


def require_deposit_access(user, manage=False, counterparty=None, account=None):
    supplier = account == 'supplier' if account else counterparty is None or counterparty.is_supplier
    view_permission = 'pricing.purchase.view' if supplier else 'pricing.sale.view'
    manage_permission = 'pricing.purchase.manage' if supplier else 'counterparties.manage'
    if not user_has_permission(user, view_permission) or (manage and not user_has_permission(user, manage_permission)):
        raise PermissionDenied()


class DocumentSerializer(serializers.ModelSerializer):
    uploaded_by = AuditActorField()
    class Meta:
        model = CounterpartyDocument
        fields = ['id', 'title', 'comment', 'original_name', 'uploaded_at', 'uploaded_by']


class DepositEntrySerializer(serializers.ModelSerializer):
    created_by = AuditActorField()
    order_number = serializers.SerializerMethodField()

    def get_order_number(self, obj):
        order = obj.customer_order if obj.customer_order_id else obj.order
        return order.order_number if order else None

    class Meta:
        model = DepositEntry
        fields = ['id', 'amount', 'currency_code', 'account', 'comment', 'order', 'customer_order', 'order_number', 'purpose', 'created_at', 'created_by', 'reversal_of']


class DepositAdjustmentSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    comment = serializers.CharField(max_length=500)
    request_id = serializers.UUIDField()


class CounterpartyResourcesMixin:
    @action(detail=True, methods=['get', 'post'])
    def documents(self, request, pk=None):
        counterparty = self.get_object()
        if request.method == 'GET':
            return Response(DocumentSerializer(counterparty.documents.select_related('uploaded_by').order_by('-uploaded_at', '-id'), many=True).data)
        upload = request.FILES.get('file')
        if not upload or len(request.FILES.getlist('file')) != 1:
            raise ValidationError({'file': 'Choose one document.'})
        title = serializers.CharField(max_length=255).run_validation(request.data.get('title') or upload.name)
        comment = serializers.CharField(allow_blank=True, max_length=2000).run_validation(request.data.get('comment', ''))
        document = validate_proforma(upload)
        stored = CounterpartyDocument(counterparty=counterparty, title=title, comment=comment,
            original_name=document.name, uploaded_by=request.user)
        try:
            stored.file.save(document.name, document, save=False)
            with transaction.atomic():
                stored.save()
                log_resource_change(counterparty, request.user, 'document_added', '', stored.original_name)
        except Exception:
            if stored.file:
                stored.file.delete(save=False)
            raise
        return Response(DocumentSerializer(stored).data, status=201)

    @action(detail=True, methods=['get', 'delete'], url_path=r'documents/(?P<document_id>\d+)')
    def document(self, request, pk=None, document_id=None):
        counterparty = self.get_object()
        document = get_object_or_404(counterparty.documents, pk=document_id)
        if request.method == 'DELETE':
            file = document.file
            with transaction.atomic():
                log_resource_change(counterparty, request.user, 'document_removed', document.original_name, '')
                document.delete()
                transaction.on_commit(lambda: file.delete(save=False))
            return Response(status=204)
        response = FileResponse(document.file.open('rb'), as_attachment=True, filename=document.original_name)
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'private, no-store'
        return response

    @action(detail=True, methods=['get', 'post'])
    @transaction.atomic
    def deposit(self, request, pk=None):
        counterparty = self.get_object()
        counterparty = Counterparty.objects.select_for_update().get(pk=counterparty.pk)
        account = request.query_params.get('account') or ('supplier' if counterparty.is_supplier else 'customer')
        if account not in {'supplier', 'customer'} or not getattr(counterparty, f'is_{account}'):
            raise ValidationError({'account': 'Select an available counterparty account.'})
        require_deposit_access(request.user, request.method == 'POST', counterparty, account)
        currency = counterparty.supplier_currency_code if account == 'supplier' else counterparty.company.base_currency_code
        requested_currency = request.query_params.get('currency_code')
        allowed_currencies = {currency} | set(counterparty.deposit_entries.filter(account=account).values_list('currency_code', flat=True))
        if account == 'supplier':
            allowed_currencies.add('CNY')
        if requested_currency:
            if requested_currency not in allowed_currencies:
                raise ValidationError({'currency_code': 'Select an available deposit currency.'})
            currency = requested_currency
        if not currency:
            raise ValidationError({'detail': 'Set the company currency before using deposits.'})
        if request.method == 'POST':
            data = request.data.copy()
            # Compatibility for existing supplier clients; customer amounts are currency-neutral.
            if account == 'supplier' and 'amount' not in data and 'amount_cny' in data:
                data['amount'] = data['amount_cny']
            serializer = DepositAdjustmentSerializer(data=data)
            serializer.is_valid(raise_exception=True)
            values = serializer.validated_data
            existing = counterparty.deposit_entries.filter(request_id=values['request_id']).first()
            if existing:
                if existing.purpose or existing.order_id or existing.customer_order_id or existing.amount != values['amount'] or existing.comment != values['comment'] or existing.currency_code != currency or existing.account != account:
                    raise ValidationError({'detail': 'Request already used with different data.'})
            else:
                old_balance = counterparty.deposit_balance(currency, account)
                if values['amount'] == 0 or old_balance + values['amount'] < Decimal('0'):
                    raise ValidationError({'amount': 'Use a nonzero amount; the balance cannot be negative.'})
                DepositEntry.objects.create(counterparty=counterparty, created_by=request.user, currency_code=currency, account=account, **values)
                log_deposit_change(counterparty, request.user, currency, account, old_balance)
        entries = counterparty.deposit_entries.filter(account=account).select_related('order', 'customer_order', 'created_by')
        other_balances = {row['currency_code']: str(row['total']) for row in entries.exclude(currency_code=currency)
            .values('currency_code').annotate(total=Sum('amount')) if row['total']}
        return Response({'balance': str(counterparty.deposit_balance(currency, account)), 'currency_code': currency,
            'balance_cny': str(counterparty.deposit_balance_cny) if counterparty.is_supplier else None,
            'available_currencies': sorted(allowed_currencies), 'other_balances': other_balances,
            'entries': DepositEntrySerializer(entries, many=True).data})
