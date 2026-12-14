from types import SimpleNamespace
from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import permissions, serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from users.access import user_has_permission
from users.models import CompanyMembership
from .serializers import AuditActorField


def responsible_candidates(company_id, kind):
    required = (f'orders.{kind}.view', f'orders.{kind}.manage')
    members = list(CompanyMembership.objects.filter(company_id=company_id).select_related('user', 'access_role'))
    candidates = {}
    member_ids = {member.user_id for member in members}
    for member in members:
        actor = SimpleNamespace(is_authenticated=True, company_id=company_id, role=member.role,
            access_role=member.access_role, is_company_admin=member.is_company_admin, is_superuser=member.user.is_superuser)
        if member.status == 'active' and member.user.is_active and all(user_has_permission(actor, code) for code in required):
            candidates[member.user_id] = member.user
    for user in get_user_model().objects.filter(company_id=company_id, is_active=True).exclude(pk__in=member_ids).select_related('access_role'):
        if all(user_has_permission(user, code) for code in required):
            candidates[user.pk] = user
    return candidates


def responsible_data(user):
    return {'id': user.pk, 'name': AuditActorField().to_representation(user)} if user else None


class ResponsibleOrderMixin(serializers.Serializer):
    responsible_id = serializers.PrimaryKeyRelatedField(source='responsible', queryset=get_user_model().objects.none(), required=False)
    responsible = serializers.SerializerMethodField()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get('request')
        company_id = getattr(getattr(request, 'user', None), 'company_id', None)
        kind = 'supplier' if self.Meta.model._meta.app_label == 'supplier_orders' else 'customer'
        if request and getattr(request, 'method', 'GET') not in ('GET', 'HEAD', 'OPTIONS') and company_id:
            ids = responsible_candidates(company_id, kind)
            if self.instance and self.instance.responsible_id:
                ids[self.instance.responsible_id] = self.instance.responsible
            self.fields['responsible_id'].queryset = get_user_model().objects.filter(pk__in=ids)

    def get_responsible(self, obj):
        return responsible_data(obj.responsible)

    @transaction.atomic
    def save(self, **kwargs):
        previous_id = self.instance.responsible_id if self.instance else None
        order = super().save(**kwargs)
        request = self.context.get('request')
        if request and previous_id != order.responsible_id:
            from .order_assignments import record_assignment
            record_assignment(order, request.user)
        from django.core.cache import cache
        cache.delete(f'order-deadlines:{order.company_id}')
        return order


class OrderResponsiblesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        kind = request.query_params.get('kind', 'supplier')
        if kind not in {'supplier', 'customer'}:
            raise serializers.ValidationError({'kind': 'Invalid order kind.'})
        if not user_has_permission(request.user, f'orders.{kind}.view'):
            self.permission_denied(request)
        query = request.query_params.get('q', '').strip().casefold()
        people = [responsible_data(user) for user in responsible_candidates(request.user.company_id, kind).values()]
        return Response(sorted([person for person in people if all(term in person['name'].casefold() for term in query.split())], key=lambda person: person['name'])[:5])
