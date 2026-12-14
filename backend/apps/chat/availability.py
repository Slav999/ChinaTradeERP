from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import APIException
from rest_framework.response import Response

from users.models import Company
from .models import ChatAvailability
from .serializers import employee_data
from .services import active_member


def availability_map(company_id):
    return {row.user_id: row for row in ChatAvailability.objects.filter(company_id=company_id, on_leave=True).select_related('user', 'substitute')}


def away_data(row):
    substitute = row.substitute
    valid = substitute and substitute.is_active and active_member(row.company_id, substitute.pk)
    if valid and ChatAvailability.objects.filter(company_id=row.company_id, user=substitute, on_leave=True).exists():
        valid = False
    return {'on_leave': True, 'user': employee_data(row.user), 'substitute': employee_data(substitute) if valid else None}


class EmployeeOnLeave(APIException):
    status_code = 409

    def __init__(self, row):
        super().__init__('Сотрудник в отпуске. Напишите заместителю.')
        self.detail = {'detail': 'Сотрудник в отпуске. Напишите заместителю.', 'code': 'employee_on_leave', **away_data(row)}


def ensure_recipient_available(company_id, user_id):
    row = ChatAvailability.objects.filter(company_id=company_id, user_id=user_id, on_leave=True).select_related('user', 'substitute').first()
    if row:
        raise EmployeeOnLeave(row)


class AvailabilityInput(serializers.Serializer):
    on_leave = serializers.BooleanField()
    substitute_id = serializers.IntegerField(min_value=1, allow_null=True, required=False)


def get_availability(user):
    row = ChatAvailability.objects.filter(company_id=user.company_id, user=user, on_leave=True).select_related('user', 'substitute').first()
    return away_data(row) if row else {'on_leave': False, 'substitute': None}


@transaction.atomic
def set_availability(user, data):
    Company.objects.select_for_update().get(pk=user.company_id)
    serializer = AvailabilityInput(data=data)
    serializer.is_valid(raise_exception=True)
    values = serializer.validated_data
    substitute_id = values.get('substitute_id')
    if values['on_leave']:
        if not substitute_id or substitute_id == user.pk or not active_member(user.company_id, substitute_id):
            raise serializers.ValidationError({'substitute_id': 'Выберите другого действующего сотрудника вашей компании.'})
        if ChatAvailability.objects.filter(company_id=user.company_id, user_id=substitute_id, on_leave=True).exists():
            raise serializers.ValidationError({'substitute_id': 'Заместитель тоже в отпуске. Выберите другого сотрудника.'})
        if ChatAvailability.objects.filter(company_id=user.company_id, substitute=user, on_leave=True).exists():
            raise serializers.ValidationError({'on_leave': 'Вы сейчас замещаете коллегу. Сначала назначьте ему другого заместителя.'})
    else:
        substitute_id = None
    ChatAvailability.objects.update_or_create(company_id=user.company_id, user=user,
        defaults={'on_leave':values['on_leave'], 'substitute_id':substitute_id})
    from django.core.cache import cache
    cache.delete(f'order-deadlines:{user.company_id}')
    return get_availability(user)
