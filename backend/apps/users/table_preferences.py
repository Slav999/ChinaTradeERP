from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import permissions, serializers
from rest_framework.response import Response
from rest_framework.views import APIView


TABLE_KEYS = ('supplier_orders', 'sample_orders', 'customer_orders', 'warehouse', 'products', 'counterparties')


class TableLayoutSerializer(serializers.Serializer):
    order = serializers.ListField(child=serializers.RegexField(r'^[a-z][a-z0-9_]{0,63}$'), max_length=64)
    hidden = serializers.ListField(child=serializers.RegexField(r'^[a-z][a-z0-9_]{0,63}$'), max_length=64)

    def validate(self, attrs):
        for field in ('order', 'hidden'):
            if len(attrs[field]) != len(set(attrs[field])):
                raise serializers.ValidationError({field: 'Duplicate columns are not allowed.'})
        return attrs


class TablePreferencesView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'put', 'options', 'head']

    def get(self, request, table):
        preferences = get_user_model().objects.values_list('table_preferences', flat=True).get(pk=request.user.pk)
        return Response((preferences or {}).get(table))

    def put(self, request, table):
        serializer = TableLayoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Merge only this table while holding the user row lock; other tabs' settings survive.
        with transaction.atomic():
            user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
            preferences = dict(user.table_preferences or {})
            preferences[table] = serializer.validated_data
            user.table_preferences = preferences
            user.save(update_fields=['table_preferences'])
        return Response(serializer.validated_data)
