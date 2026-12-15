"""Visibility policy; source documents and notification records remain intact."""
from datetime import timedelta
from django.db.models import Q
from django.utils import timezone


def recent_notices(queryset, event_field, now=None):
    now = now or timezone.now()
    return queryset.filter(
        Q(read_at__gte=now - timedelta(days=7)) |
        Q(read_at__isnull=True, **{event_field + '__gte': now - timedelta(days=14)})
    )


def visible_event(created_at, read_at=None, now=None):
    now = now or timezone.now()
    return (read_at >= now - timedelta(days=7)) if read_at else (created_at >= now - timedelta(days=14))
