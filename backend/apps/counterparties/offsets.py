"""Explicit same-currency settlement of the two separate deposit liabilities/claims."""
import uuid
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from core.serializers import AuditActorField
from .models import Counterparty, DepositEntry, DepositOffset
from .resources import require_deposit_access, log_deposit_change


class OffsetInput(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))
    currency_code = serializers.CharField(min_length=3, max_length=3)
    comment = serializers.CharField(max_length=500)
    request_id = serializers.UUIDField()


class OffsetSerializer(serializers.ModelSerializer):
    created_by = AuditActorField()
    reversed_by = AuditActorField()
    class Meta:
        model = DepositOffset
        fields = ['id','currency_code','amount','comment','created_at','created_by','reversed_at','reversed_by','reversal_comment']


def check_access(user, party):
    require_deposit_access(user, True, party, 'supplier')
    require_deposit_access(user, True, party, 'customer')
    if not party.is_supplier or not party.is_customer:
        raise ValidationError({'detail': 'Both supplier and customer roles are required.'})


def record_pair(offset, user, reverse=False):
    party = offset.counterparty
    for account in ('supplier', 'customer'):
        old = party.deposit_balance(offset.currency_code, account)
        original = offset.entries.filter(account=account, purpose='offset').first() if reverse else None
        DepositEntry.objects.create(counterparty=party, offset=offset, currency_code=offset.currency_code,
            account=account, amount=offset.amount if reverse else -offset.amount, request_id=uuid.uuid4(),
            purpose='offset_reversal' if reverse else 'offset', reversal_of=original,
            comment=offset.reversal_comment if reverse else offset.comment, created_by=user)
        log_deposit_change(party, user, offset.currency_code, account, old)


class DepositOffsetsMixin:
    @action(detail=True, methods=['get','post'], url_path='deposit-offsets')
    @transaction.atomic
    def deposit_offsets(self, request, pk=None):
        party = self.get_object()
        party = Counterparty.objects.select_for_update().select_related('company').get(pk=party.pk)
        check_access(request.user, party)
        if request.method == 'POST':
            serializer = OffsetInput(data=request.data); serializer.is_valid(raise_exception=True)
            values = serializer.validated_data
            existing = party.deposit_offsets.filter(request_id=values['request_id']).first()
            if existing:
                if any(getattr(existing, field) != values[field] for field in ('amount','currency_code','comment')):
                    raise ValidationError({'detail': 'Request already used with different data.'})
            else:
                balances = [party.deposit_balance(values['currency_code'], account) for account in ('supplier','customer')]
                if values['amount'] > min(balances):
                    raise ValidationError({'amount': 'Amount exceeds one of the deposit balances in this currency.'})
                offset = DepositOffset.objects.create(counterparty=party, created_by=request.user, **values)
                record_pair(offset, request.user)
        currencies = sorted(set(party.deposit_entries.values_list('currency_code', flat=True)))
        balances = [{'currency_code': code, 'supplier': str(party.deposit_balance(code,'supplier')),
                     'customer': str(party.deposit_balance(code,'customer'))} for code in currencies]
        return Response({'balances': balances, 'entries': OffsetSerializer(party.deposit_offsets.select_related('created_by','reversed_by').order_by('-pk'), many=True).data})

    @action(detail=True, methods=['post'], url_path=r'deposit-offsets/(?P<offset_id>\d+)/reverse')
    @transaction.atomic
    def reverse_deposit_offset(self, request, pk=None, offset_id=None):
        party = self.get_object()
        party = Counterparty.objects.select_for_update().get(pk=party.pk)
        check_access(request.user, party)
        from django.shortcuts import get_object_or_404
        offset = get_object_or_404(DepositOffset.objects.select_for_update(), pk=offset_id, counterparty=party)
        comment = serializers.CharField(max_length=500).run_validation(request.data.get('comment'))
        if not offset.reversed_at:
            offset.reversed_at = timezone.now(); offset.reversed_by = request.user; offset.reversal_comment = comment
            offset.save(update_fields=['reversed_at','reversed_by','reversal_comment'])
            record_pair(offset, request.user, reverse=True)
        elif offset.reversal_comment != comment:
            raise ValidationError({'detail': 'This offset was already reversed with a different reason.'})
        return Response(OffsetSerializer(offset).data)
