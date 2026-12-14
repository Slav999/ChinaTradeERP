from datetime import timedelta
from unittest.mock import patch
from django.utils import timezone
from django.test import SimpleTestCase
from .notification_retention import visible_event
from rest_framework.test import APITestCase
from . import test_order_deadlines as fixtures
from .models import OrderAssignmentNotice


class RetentionBoundaryTests(SimpleTestCase):
    def test_unread_fourteen_days_and_read_seven_days(self):
        now = timezone.now()
        self.assertTrue(visible_event(now - timedelta(days=14), now=now))
        self.assertFalse(visible_event(now - timedelta(days=14, seconds=1), now=now))
        self.assertTrue(visible_event(now - timedelta(days=40), now - timedelta(days=7), now))
        self.assertFalse(visible_event(now, now - timedelta(days=7, seconds=1), now))


class NotificationRetentionTests(APITestCase):
    setUp = fixtures.OrderDeadlineTests.setUp
    sync = fixtures.OrderDeadlineTests.sync
    def test_event_expiry_and_unread_filter_are_applied_before_pagination(self):
        self.order.production_due_date = None
        self.order.save()
        now = timezone.now()
        def notice(age, read_age=None):
            row = OrderAssignmentNotice.objects.create(company=self.company, user=self.buyer, supplier_order=self.order)
            OrderAssignmentNotice.objects.filter(pk=row.pk).update(created_at=now-timedelta(days=age), read_at=None if read_age is None else now-timedelta(days=read_age))
            return row
        recent = notice(13)
        expired = notice(15)
        read_recently = notice(40, 6)
        read_old = notice(10, 8)
        response = self.client.get('/api/notifications/').data
        keys = {row['key'] for row in response['results']}
        self.assertEqual(keys, {f'order_assignment:{recent.pk}', f'order_assignment:{read_recently.pk}'})
        self.assertEqual(response['unread_count'], 1)
        filtered = self.client.get('/api/notifications/', {'unread_only': 'true', 'limit': 1}).data
        self.assertEqual(filtered['total_count'], 1)
        self.assertEqual(filtered['results'][0]['source_id'], recent.pk)
        self.assertFalse(filtered['has_more'])
        self.assertTrue(OrderAssignmentNotice.objects.filter(pk=expired.pk).exists())
        self.assertTrue(OrderAssignmentNotice.objects.filter(pk=read_old.pk).exists())

    def test_read_active_deadline_remains_visible_without_age_limit(self):
        rows = self.sync()
        now = timezone.now()
        rows.update(created_at=now-timedelta(days=60), read_at=now-timedelta(days=40))
        with patch('core.order_deadlines.sync_company_deadlines'):
            response = self.client.get('/api/notifications/').data
        self.assertTrue(any(row['kind'] == 'order_deadline' and row['is_read'] for row in response['results']))
