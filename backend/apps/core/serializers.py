from rest_framework import serializers
from django.utils import timezone


class AuditActorField(serializers.StringRelatedField):
    """Use profile names for people without changing the account's technical identity."""

    def to_representation(self, value):
        name = ' '.join(part.strip() for part in (value.last_name, value.first_name) if part and part.strip())
        return name or value.username.strip() or value.get_username()


class AuditFieldsMixinSerializer(serializers.Serializer):
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)
    created_by = AuditActorField(read_only=True)
    updated_by = AuditActorField(read_only=True)


class ChangeLogBaseSerializer(serializers.ModelSerializer):
    changed_by = AuditActorField()
    changed_at = serializers.SerializerMethodField()

    class Meta:
        fields = ['field_name', 'old_value', 'new_value', 'changed_by', 'changed_at']

    def get_changed_at(self, obj):
        return timezone.localtime(obj.changed_at).strftime("%Y-%m-%d %H:%M")
