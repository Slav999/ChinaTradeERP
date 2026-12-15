from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase


class TablePreferencesTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='layout', email='layout@example.com', password='test-password')
        self.other = get_user_model().objects.create_user(username='other-layout', email='other-layout@example.com', password='test-password')
        self.url = '/api/auth/table-preferences/supplier_orders/'
        self.client.force_authenticate(self.user)

    def test_layout_round_trip_and_independent_tables(self):
        layout = {'order': ['status', 'number'], 'hidden': ['supplier']}
        self.assertEqual(self.client.put(self.url, layout, format='json').status_code, 200)
        self.assertEqual(self.client.get(self.url).data, layout)
        other_url = '/api/auth/table-preferences/warehouse/'
        other_layout = {'order': ['sku', 'product'], 'hidden': []}
        self.assertEqual(self.client.put(other_url, other_layout, format='json').status_code, 200)
        self.assertEqual(self.client.get(self.url).data, layout)

    def test_layout_is_private_and_survives_a_new_session(self):
        layout = {'order': ['status', 'number'], 'hidden': []}
        self.client.put(self.url, layout, format='json')
        self.client.force_authenticate(self.other)
        self.assertIsNone(self.client.get(self.url).data)
        self.client.force_authenticate(get_user_model().objects.get(pk=self.user.pk))
        self.assertEqual(self.client.get(self.url).data, layout)

    def test_authentication_required_and_unknown_tables_rejected(self):
        self.assertEqual(self.client.get('/api/auth/table-preferences/unknown/').status_code, 404)
        self.client.force_authenticate(None)
        self.assertIn(self.client.get(self.url).status_code, (401, 403))
        self.assertIn(self.client.put(self.url, {'order': [], 'hidden': []}, format='json').status_code, (401, 403))

    def test_invalid_or_oversized_layout_is_rejected_without_changing_saved_value(self):
        good = {'order': ['number'], 'hidden': []}
        self.client.put(self.url, good, format='json')
        for bad in [
            {'order': ['number', 'number'], 'hidden': []},
            {'order': ['<script>'], 'hidden': []},
            {'order': [f'column_{index}' for index in range(65)], 'hidden': []},
            {'order': [], 'hidden': ['number', 'number']},
            {'hidden': []},
        ]:
            self.assertEqual(self.client.put(self.url, bad, format='json').status_code, 400)
        self.assertEqual(self.client.get(self.url).data, good)
