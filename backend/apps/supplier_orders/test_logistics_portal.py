import io
import tempfile
import uuid
from datetime import date, timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook
from rest_framework.test import APIClient, APITestCase

from counterparties.models import Counterparty
from users.models import Company, CustomUser
from warehouse.stock_control import company_stock_settings
from .models import (SupplierOrder, SupplierOrderStatus, LogisticsLink, LogisticsBatch,
                     LogisticsFile, LogisticsNotice)


class LogisticsPortalTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.company = Company.objects.create(name='Logistics company')
        self.manager = CustomUser.objects.create_user(username='logistics-manager', email='logistics-manager@example.com', company=self.company, is_company_admin=True)
        self.viewer = CustomUser.objects.create_user(username='logistics-viewer', email='logistics-viewer@example.com', company=self.company, role='viewer')
        self.supplier = Counterparty.objects.create(company=self.company, name='Factory', type='china', is_supplier=True)
        self.shipped = SupplierOrderStatus.objects.create(company=self.company, name='Shipped', code='shipped')
        self.departed = SupplierOrderStatus.objects.create(company=self.company, name='Departed from China', code='departed_china')
        self.production = SupplierOrderStatus.objects.create(company=self.company, name='Production', code='in_production')
        self.order = SupplierOrder.objects.create(company=self.company, supplier=self.supplier, status=self.shipped,
            track_number='AB123 CD456', shipment_date=date(2026, 1, 1), created_by=self.manager)
        settings = company_stock_settings(self.company)
        settings.stock_delivery_lead_days = 30
        settings.save()
        self.staff = APIClient()
        self.staff.force_authenticate(self.manager)
        self.link_url = f'/api/supplier-order/{self.order.pk}/logistics-link/'
        response = self.staff.post(self.link_url)
        self.assertEqual(response.status_code, 200, response.data)
        self.token = response.data['fragment'].split('=', 1)[1]
        self.client.credentials(HTTP_AUTHORIZATION=f'Logistics {self.token}')
        self.url = '/api/public/logistics-upload/'
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        storage = patch.object(LogisticsFile._meta.get_field('private_file'), 'storage', FileSystemStorage(location=directory.name))
        storage.start()
        self.addCleanup(storage.stop)
        scanner = patch('supplier_orders.uploads.scan_file')
        self.scan = scanner.start()
        self.addCleanup(scanner.stop)

    def spreadsheet(self, tracks=None, extra=None):
        book = Workbook()
        sheet = book.active
        sheet.append(['运单号 / Трек-номер / Tracking number', 'Amount'])
        for value in tracks or ['AB123', 'CD456']:
            sheet.append([value, extra or 500])
        stream = io.BytesIO()
        book.save(stream)
        return SimpleUploadedFile('tracks.xlsx', stream.getvalue())

    def submit(self, tracks=None, **kwargs):
        data = {'request_id': str(uuid.uuid4()), 'waybill': 'CN-105', 'departure_date': '2026-01-10',
                'kind': 'tracks', 'document': self.spreadsheet(tracks), **kwargs}
        return self.client.post(self.url, data, format='multipart')

    def test_full_match_dates_status_and_shared_file(self):
        second = SupplierOrder.objects.create(company=self.company, supplier=self.supplier, status=self.shipped,
            track_number='AB123')
        response = self.submit()
        self.assertEqual(response.status_code, 201, response.data)
        for order in [self.order, second]:
            order.refresh_from_db()
            self.assertEqual(order.status, self.departed)
            self.assertEqual(order.china_exit_date, date(2026, 1, 10))
            self.assertEqual(order.planned_receipt_date, date(2026, 2, 9))
            self.assertEqual(order.shipping_code, 'CN-105')
            attachments = self.staff.get(f'/api/supplier-order/{order.pk}/').data['attachments']
            self.assertEqual(attachments[-1]['source'], 'logistics')
            self.assertEqual(attachments[-1]['document_kind'], 'tracks')
        self.assertEqual(self.order.shipment_date, date(2026, 1, 1))
        self.assertEqual(LogisticsFile.objects.count(), 1)
        self.assertEqual(LogisticsBatch.objects.get().orders.count(), 2)
        self.assertEqual(self.order.history.filter(external_kind='logistics', field_name='status_id').count(), 1)
        search = self.staff.get('/api/supplier-order/', {'search': 'CN-105'})
        self.assertEqual(search.status_code, 200)
        self.assertEqual({row['id'] for row in search.data['results']}, {self.order.pk, second.pk})

    def test_partial_then_remaining_tracks_complete_order(self):
        self.assertEqual(self.submit(['AB123']).status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.shipped)
        self.assertEqual(LogisticsNotice.objects.get().results['partial'], [self.order.order_number])
        self.assertEqual(self.submit(['CD456'], waybill='CN-106', departure_date='2026-01-12').status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.departed)
        self.assertEqual(self.order.china_exit_date, date(2026, 1, 12))
        self.assertEqual(self.order.shipping_code, 'CN-105 CN-106')

    def test_all_working_statuses_advance_after_full_match(self):
        statuses = [self.production,
            SupplierOrderStatus.objects.create(company=self.company, name='New', code='new'),
            SupplierOrderStatus.objects.create(company=self.company, name='Awaiting shipment', code='awaiting_shipment'),
            SupplierOrderStatus.objects.create(company=self.company, name='Waiting for invoice', translations={'ru': 'Ждём счёт'}),
        ]
        for index, status in enumerate(statuses):
            with self.subTest(status=status.name):
                self.order.status = status
                self.order.save()
                response = self.submit(waybill=f'WORK-{index}')
                self.assertEqual(response.status_code, 201, response.data)
                self.order.refresh_from_db()
                self.assertEqual(self.order.status, self.departed)
                self.assertEqual(self.order.china_exit_date, date(2026, 1, 10))
                self.assertTrue(self.order.history.filter(field_name='status_id', old_value=str(status.pk),
                    new_value=str(self.departed.pk), external_kind='logistics').exists())
        notice = next(item for item in self.staff.get('/api/notifications/').data['results'] if item['kind'] == 'logistics_upload')
        self.assertEqual(notice['message'], 'Накладная WORK-3.')
        self.assertEqual(notice['payload']['waybill'], 'WORK-3')

    def test_partial_match_preserves_early_working_status(self):
        waiting = SupplierOrderStatus.objects.create(company=self.company, name='Waiting for invoice')
        self.order.status = waiting
        self.order.save()
        self.assertEqual(self.submit(['AB123']).status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, waiting)
        self.assertEqual(LogisticsBatch.objects.get().results['status_changed'], [])

    def test_already_departed_order_does_not_create_another_status_transition(self):
        self.order.status = self.departed
        self.order.save()
        self.assertEqual(self.submit().status_code, 201)
        self.assertFalse(self.order.history.filter(field_name='status_id', external_kind='logistics').exists())
        self.assertEqual(LogisticsBatch.objects.get().results['status_changed'], [])

    def test_cancelled_and_custom_closed_orders_are_not_updated(self):
        statuses = [SupplierOrderStatus.objects.create(company=self.company, name='Cancelled', code='cancelled'),
            SupplierOrderStatus.objects.create(company=self.company, name='Archived', closes_supplier_access=True)]
        for index, status in enumerate(statuses):
            self.order.status = status
            self.order.save()
            self.assertEqual(self.submit(waybill=f'CLOSED-{index}').status_code, 201)
            self.order.refresh_from_db()
            self.assertEqual(self.order.status, status)
            self.assertIsNone(self.order.china_exit_date)
            self.assertIsNone(self.order.planned_receipt_date)
            self.assertEqual(self.order.shipping_code, '')

    def test_planned_receipt_syncs_to_linked_customer_order(self):
        from customer_orders.models import CustomerOrder, CustomerOrderStatus
        customer = Counterparty.objects.create(company=self.company, name='Buyer', type='local', is_customer=True)
        status = CustomerOrderStatus.objects.create(company=self.company, name='New', code='new')
        customer_order = CustomerOrder.objects.create(company=self.company, customer=customer, status=status)
        self.order.customer_order = customer_order
        self.order.save(update_fields=['customer_order'])
        self.assertEqual(self.submit().status_code, 201)
        customer_order.refresh_from_db()
        self.assertEqual(customer_order.planned_receipt_date, date(2026, 2, 9))

    def test_security_failure_rolls_back_without_changing_orders(self):
        from rest_framework.exceptions import ValidationError
        self.scan.side_effect = ValidationError({'document': 'Rejected'})
        self.assertEqual(self.submit().status_code, 400)
        self.order.refresh_from_db()
        self.assertIsNone(self.order.china_exit_date)
        self.assertFalse(LogisticsBatch.objects.exists())
        self.assertFalse(LogisticsFile.objects.exists())

    def test_row_limit_and_unexpected_fields_rejected(self):
        self.assertEqual(self.submit([f'TRACK{index}' for index in range(501)]).status_code, 400)
        self.assertEqual(self.submit(status=self.departed.pk).status_code, 400)

    def test_exact_match_and_only_first_column(self):
        response = self.submit(['AB12', 'UNKNOWN'], document=self.spreadsheet(['AB12', 'UNKNOWN'], extra='AB123'))
        self.assertEqual(response.status_code, 201, response.data)
        self.order.refresh_from_db()
        self.assertIsNone(self.order.china_exit_date)
        self.assertEqual(LogisticsNotice.objects.get().results['unmatched'], ['AB12', 'UNKNOWN'])

    def test_casefold_duplicates_and_numeric_tracks(self):
        self.order.track_number = 'AB123 1234567'
        self.order.save()
        self.assertEqual(self.submit(['ab123', 'AB123', 1234567]).status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.departed)
        self.assertEqual(len(LogisticsBatch.objects.get().tracks), 2)

    def test_cross_company_orders_are_never_changed(self):
        other_company = Company.objects.create(name='Other logistics company')
        other_supplier = Counterparty.objects.create(company=other_company, name='Other', type='china')
        other_status = SupplierOrderStatus.objects.create(company=other_company, name='Shipped', code='shipped')
        other = SupplierOrder.objects.create(company=other_company, supplier=other_supplier, status=other_status, track_number='AB123')
        self.submit()
        other.refresh_from_db()
        self.assertIsNone(other.china_exit_date)

    def test_closed_order_is_skipped(self):
        self.order.status = SupplierOrderStatus.objects.create(company=self.company, name='Received', code='received')
        self.order.save()
        self.assertEqual(self.submit().status_code, 201)
        self.order.refresh_from_db()
        self.assertIsNone(self.order.china_exit_date)
        self.assertEqual(LogisticsNotice.objects.get().results['closed'], [self.order.order_number])

    def test_repeat_upload_does_not_undo_manager_correction(self):
        first = self.spreadsheet()
        content = first.read()
        self.assertEqual(self.submit(document=SimpleUploadedFile('a.xlsx', content)).status_code, 201)
        self.order.china_exit_date = date(2026, 1, 11)
        self.order.save(update_fields=['china_exit_date'])
        self.assertEqual(self.submit(document=SimpleUploadedFile('a.xlsx', content)).status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.china_exit_date, date(2026, 1, 11))
        self.assertEqual(LogisticsFile.objects.count(), 1)
        self.assertEqual(LogisticsNotice.objects.count(), 1)

    def test_reupload_old_batch_applies_previously_skipped_status_without_copying_file(self):
        self.assertEqual(self.submit().status_code, 201)
        batch = LogisticsBatch.objects.get()
        # Simulate results written by the original importer that kept early statuses.
        batch.results = {key: value for key, value in batch.results.items()
                         if key not in {'status_changed', 'status_applied_order_ids'}}
        batch.save(update_fields=['results'])
        self.order.status = SupplierOrderStatus.objects.create(company=self.company, name='Waiting for Invoice')
        self.order.china_exit_date = date(2026, 1, 11)
        self.order.planned_receipt_date = date(2026, 3, 1)
        self.order.shipping_code = 'MANAGER-CODE'
        self.order.save()
        self.order.history.filter(field_name='status_id', external_kind='logistics').delete()
        self.assertEqual(self.submit().status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.departed)
        self.assertEqual(self.order.china_exit_date, date(2026, 1, 11))
        self.assertEqual(self.order.planned_receipt_date, date(2026, 3, 1))
        self.assertEqual(self.order.shipping_code, 'MANAGER-CODE')
        self.assertEqual(LogisticsFile.objects.count(), 1)
        self.assertEqual(LogisticsNotice.objects.count(), 1)
        self.assertEqual(self.order.history.filter(field_name='status_id', external_kind='logistics').count(), 1)
        self.assertEqual(self.order.history.filter(field_name='logistics_document').count(), 1)
        self.assertEqual(LogisticsNotice.objects.get().results['status_changed'], [self.order.order_number])
        self.order.status = self.production
        self.order.save(update_fields=['status'])
        self.assertEqual(self.submit().status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.production)
        self.assertEqual(self.order.history.filter(field_name='status_id', external_kind='logistics').count(), 1)

    def test_reupload_finds_track_added_after_initial_import(self):
        self.assertEqual(self.submit(['LATER123']).status_code, 201)
        self.assertEqual(LogisticsNotice.objects.get().results['unmatched'], ['LATER123'])
        self.order.track_number = 'LATER123'
        self.order.status = self.production
        self.order.save()
        self.assertEqual(self.submit(['LATER123']).status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.departed)
        self.assertEqual(self.order.china_exit_date, date(2026, 1, 10))
        self.assertEqual(LogisticsFile.objects.count(), 1)
        self.assertEqual(LogisticsNotice.objects.get().results['unmatched'], [])
        self.assertEqual(self.order.logistics_batches.count(), 1)

    def test_same_request_retry_does_not_reprocess_orders(self):
        request_id = str(uuid.uuid4())
        self.assertEqual(self.submit(request_id=request_id).status_code, 201)
        with patch('supplier_orders.logistics_portal.apply_batch') as apply:
            self.assertEqual(self.submit(request_id=request_id).status_code, 200)
            apply.assert_not_called()

    def test_invoice_later_reuses_shared_file_and_does_not_reapply(self):
        self.submit()
        self.order.china_exit_date = date(2026, 1, 11)
        self.order.save(update_fields=['china_exit_date'])
        response = self.submit(kind='invoice')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(LogisticsBatch.objects.count(), 1)
        self.assertEqual(LogisticsFile.objects.count(), 2)
        files = self.staff.get(f'/api/supplier-order/{self.order.pk}/').data['attachments']
        self.assertEqual([item['document_kind'] for item in files], ['tracks', 'invoice'])
        self.order.refresh_from_db()
        self.assertEqual(self.order.china_exit_date, date(2026, 1, 11))

    def test_unknown_waybill_invoice_and_conflicting_details_rejected(self):
        self.assertEqual(self.submit(kind='invoice').status_code, 400)
        self.submit()
        self.assertEqual(self.submit(['OTHER']).status_code, 400)
        self.assertEqual(self.submit(departure_date='2026-01-11').status_code, 400)

    def test_formula_and_large_numeric_track_rejected(self):
        for values in [['=1+1'], [12345678901234567]]:
            self.assertEqual(self.submit(values).status_code, 400)
        self.assertFalse(LogisticsBatch.objects.exists())

    def test_invalid_token_and_permission_download(self):
        self.submit()
        document = LogisticsFile.objects.get()
        path = f'/api/logistics-files/{document.pk}/'
        response = self.staff.get(path)
        self.assertEqual(response.status_code, 200)
        b''.join(response.streaming_content)
        self.staff.force_authenticate(self.viewer)
        self.assertEqual(self.staff.get(path).status_code, 403)
        self.assertEqual(self.staff.post(self.link_url).status_code, 403)
        self.client.credentials(HTTP_AUTHORIZATION='Supplier ' + self.token)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.get(path).status_code, 401)

    def test_notification_read_hide_and_download_without_matched_orders(self):
        self.submit(['MISSING'])
        notification = next(item for item in self.staff.get('/api/notifications/').data['results'] if item['kind'] == 'logistics_upload')
        self.assertIn('MISSING', notification['message'])
        response = self.staff.get(notification['payload']['document_url'])
        self.assertEqual(response.status_code, 200)
        b''.join(response.streaming_content)
        data = {'kind': 'logistics_upload', 'source_id': notification['source_id']}
        self.assertEqual(self.staff.post('/api/notifications/read/', data).status_code, 200)
        self.assertEqual(self.staff.post('/api/notifications/hide/', data).status_code, 200)

    def test_notification_only_contains_waybill_and_unmatched_tracks_in_both_languages(self):
        self.assertEqual(self.submit(['AB123', 'CD456', 'MISSING']).status_code, 201)
        item = next(row for row in self.staff.get('/api/notifications/').data['results'] if row['kind'] == 'logistics_upload')
        self.assertEqual(item['message'], 'Накладная CN-105. Не найдены треки: MISSING.')
        self.assertEqual(item['payload']['waybill'], 'CN-105')
        self.assertIn('document_url', item['payload'])
        self.manager.notification_language = 'en'
        self.manager.save(update_fields=['notification_language'])
        item = next(row for row in self.staff.get('/api/notifications/').data['results'] if row['kind'] == 'logistics_upload')
        self.assertEqual(item['message'], 'Waybill CN-105. Tracks not found: MISSING.')

    def test_template_roundtrip_and_public_metadata(self):
        self.assertEqual(self.client.get(self.url).data, {'available': True})
        response = self.client.get('/api/public/logistics-upload/template/')
        book = load_workbook(io.BytesIO(response.content))
        book.active.cell(2, 1, 'AB123')
        book.active.cell(3, 1, 'CD456')
        output = io.BytesIO()
        book.save(output)
        response = self.submit(document=SimpleUploadedFile('template.xlsx', output.getvalue()))
        self.assertEqual(response.status_code, 201, response.data)

    def test_link_copy_reuses_token_and_changed_date_future_rejected(self):
        self.assertEqual(self.staff.post(self.link_url).data['fragment'], f'token={self.token}')
        self.assertEqual(LogisticsLink.objects.count(), 1)
        self.assertEqual(self.submit(departure_date='2099-01-01').status_code, 400)

    def old_manager_link(self):
        from .logistics_portal import logistics_token
        from .supplier_portal import token_hash
        manager = CustomUser.objects.create_user(username='legacy-logistics-manager', email='legacy-logistics@example.com',
            company=self.company, is_company_admin=True)
        link = LogisticsLink.objects.create(company=self.company, created_by=manager, token_hash='b' * 64)
        token = logistics_token(link)
        link.token_hash = token_hash(token)
        link.save(update_fields=['token_hash'])
        return manager, link, token

    def test_managers_of_one_company_copy_the_same_link(self):
        second = CustomUser.objects.create_user(username='second-logistics-manager', email='second-logistics@example.com',
            company=self.company, is_company_admin=True)
        self.staff.force_authenticate(second)
        response = self.staff.post(self.link_url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['fragment'], f'token={self.token}')
        self.assertEqual(LogisticsLink.objects.filter(company=self.company).count(), 1)

    def test_old_manager_url_can_attach_invoice_to_common_waybill(self):
        self.submit()
        original = LogisticsBatch.objects.get()
        manager, alias, token = self.old_manager_link()
        self.client.credentials(HTTP_AUTHORIZATION='Logistics ' + token)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.submit(kind='invoice').status_code, 201)
        self.assertEqual(LogisticsBatch.objects.count(), 1)
        self.assertEqual(LogisticsFile.objects.count(), 2)
        self.assertEqual(LogisticsBatch.objects.get().pk, original.pk)
        self.staff.force_authenticate(manager)
        self.assertEqual(self.staff.post(self.link_url).data['fragment'], f'token={self.token}')
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_common_url_finds_waybill_previously_created_under_old_manager_url(self):
        manager, alias, token = self.old_manager_link()
        self.submit()
        batch = LogisticsBatch.objects.get()
        batch.link = alias
        batch.save(update_fields=['link'])
        self.assertEqual(self.submit(kind='invoice').status_code, 201)
        self.assertEqual(LogisticsBatch.objects.count(), 1)
        self.assertEqual(batch.files.count(), 2)

    def test_duplicate_request_is_shared_across_old_and_common_urls(self):
        request_id = str(uuid.uuid4())
        self.submit(request_id=request_id)
        _, alias, token = self.old_manager_link()
        self.client.credentials(HTTP_AUTHORIZATION='Logistics ' + token)
        self.assertEqual(self.submit(request_id=request_id).status_code, 200)
        self.assertEqual(LogisticsFile.objects.count(), 1)
        self.assertEqual(LogisticsBatch.objects.count(), 1)

    def test_all_active_procurement_managers_receive_company_link_notifications(self):
        from users.access import ensure_default_access_structure
        second = CustomUser.objects.create_user(username='second-wed', email='second-wed@example.com', company=self.company,
            access_role=ensure_default_access_structure(self.company)['WED manager'])
        inactive = CustomUser.objects.create_user(username='inactive-wed', email='inactive-wed@example.com',
            company=self.company, is_company_admin=True, is_active=False)
        self.assertEqual(self.submit().status_code, 201)
        self.assertEqual(set(LogisticsNotice.objects.values_list('user_id', flat=True)), {self.manager.pk, second.pk})
        self.staff.force_authenticate(second)
        notice = next(item for item in self.staff.get('/api/notifications/').data['results'] if item['kind'] == 'logistics_upload')
        self.assertEqual(notice['payload']['waybill'], 'CN-105')

    def test_new_import_via_old_url_is_stored_under_company_common_link(self):
        _, alias, token = self.old_manager_link()
        self.client.credentials(HTTP_AUTHORIZATION='Logistics ' + token)
        self.assertEqual(self.submit().status_code, 201)
        self.assertEqual(LogisticsBatch.objects.get().link_id, LogisticsLink.objects.order_by('pk').first().pk)

    def test_company_links_never_find_other_company_waybills(self):
        self.submit()
        other = Company.objects.create(name='Other company with common link')
        manager = CustomUser.objects.create_user(username='other-company-manager', email='other-company-manager@example.com',
            company=other, is_company_admin=True)
        factory = Counterparty.objects.create(company=other, name='Other factory', type='china', is_supplier=True)
        status = SupplierOrderStatus.objects.create(company=other, name='New', code='new')
        order = SupplierOrder.objects.create(company=other, supplier=factory, status=status)
        self.staff.force_authenticate(manager)
        response = self.staff.post(f'/api/supplier-order/{order.pk}/logistics-link/')
        token = response.data['fragment'].split('=', 1)[1]
        self.assertNotEqual(token, self.token)
        self.client.credentials(HTTP_AUTHORIZATION='Logistics ' + token)
        self.assertEqual(self.submit(kind='invoice').status_code, 400)
        self.assertEqual(LogisticsBatch.objects.count(), 1)

    def test_conflicting_old_waybills_in_one_company_are_not_silently_merged(self):
        self.submit()
        batch = LogisticsBatch.objects.get()
        _, alias, token = self.old_manager_link()
        LogisticsBatch.objects.create(link=alias, waybill=batch.waybill,
            departure_date=batch.departure_date, tracks=['DIFFERENT'])
        self.assertEqual(self.submit(kind='invoice').status_code, 400)
        self.assertEqual(LogisticsFile.objects.count(), 1)

    def test_waybill_case_changes_reuse_existing_batch_and_file(self):
        self.assertEqual(self.submit().status_code, 201)
        self.assertEqual(self.submit(waybill='cn-105').status_code, 200)
        self.assertEqual(LogisticsBatch.objects.count(), 1)
        self.assertEqual(LogisticsFile.objects.count(), 1)
        self.assertEqual(self.submit(waybill='cn-105', kind='invoice').status_code, 201)
        self.assertEqual(LogisticsBatch.objects.count(), 1)

    def test_ambiguous_legacy_waybill_is_rejected_without_changes(self):
        self.submit()
        original = LogisticsBatch.objects.get()
        LogisticsBatch.objects.create(link=original.link, waybill='cn-105',
            departure_date=original.departure_date, tracks=original.tracks)
        self.assertEqual(self.submit(kind='invoice').status_code, 400)
        self.assertEqual(LogisticsFile.objects.count(), 1)

    def test_leading_zero_tracks_and_formulas_in_other_columns(self):
        self.order.track_number = '00012345'
        self.order.save(update_fields=['track_number'])
        response = self.submit(['00012345'], document=self.spreadsheet(['00012345'], extra='=1+1'))
        self.assertEqual(response.status_code, 201, response.data)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.departed)
        self.assertEqual(LogisticsBatch.objects.get().tracks, ['00012345'])

    def test_corrupt_oversized_and_multiple_files_are_rejected(self):
        cases = [SimpleUploadedFile('broken.xlsx', b'MZ not an Excel file'),
                 SimpleUploadedFile('huge.xlsx', b'X' * (5 * 1024 * 1024 + 1)),
                 [self.spreadsheet(), self.spreadsheet()]]
        for document in cases:
            with self.subTest(document=type(document).__name__):
                response = self.submit(document=document)
                self.assertEqual(response.status_code, 400)
        self.assertFalse(LogisticsBatch.objects.exists())
        self.assertFalse(LogisticsFile.objects.exists())

    def test_unavailable_scanner_rejects_import_without_side_effects(self):
        from .uploads import ScannerUnavailable
        self.scan.side_effect = ScannerUnavailable()
        self.assertEqual(self.submit().status_code, 503)
        self.assertFalse(LogisticsBatch.objects.exists())
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.shipped)

    def test_failure_after_file_storage_rolls_back_orders_and_removes_file(self):
        from pathlib import Path
        with patch('supplier_orders.logistics_portal.LogisticsFile.save', side_effect=RuntimeError('Storage test')):
            with self.assertRaises(RuntimeError):
                self.submit()
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.shipped)
        self.assertIsNone(self.order.china_exit_date)
        self.assertFalse(LogisticsBatch.objects.exists())
        self.assertFalse(LogisticsNotice.objects.exists())
        storage = LogisticsFile._meta.get_field('private_file').storage
        self.assertEqual([path for path in Path(storage.location).rglob('*') if path.is_file()], [])

    def test_missing_destination_status_rolls_back_entire_import(self):
        self.departed.delete()
        self.assertEqual(self.submit().status_code, 400)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.shipped)
        self.assertEqual(self.order.shipping_code, '')
        self.assertFalse(LogisticsBatch.objects.exists())

    def test_invoice_pdf_and_png_share_batch_and_keep_dates(self):
        from PIL import Image
        from reportlab.pdfgen import canvas
        self.submit()
        picture = io.BytesIO()
        Image.new('RGB', (5, 5), 'white').save(picture, 'PNG')
        pdf = io.BytesIO()
        document = canvas.Canvas(pdf)
        document.drawString(20, 20, 'Waybill CN-105')
        document.save()
        for name, content in [('invoice.png', picture.getvalue()), ('invoice.pdf', pdf.getvalue())]:
            response = self.submit(kind='invoice', document=SimpleUploadedFile(name, content))
            self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(LogisticsBatch.objects.count(), 1)
        self.assertEqual(LogisticsFile.objects.count(), 3)
        self.order.refresh_from_db()
        self.assertEqual(self.order.china_exit_date, date(2026, 1, 10))

    def test_forged_token_and_other_company_download_are_rejected(self):
        self.submit()
        document = LogisticsFile.objects.get()
        other = Company.objects.create(name='Separate company')
        admin = CustomUser.objects.create_user(username='other-logistics-admin', email='other-logistics-admin@example.com',
            company=other, is_company_admin=True)
        self.staff.force_authenticate(admin)
        self.assertEqual(self.staff.get(f'/api/logistics-files/{document.pk}/').status_code, 404)
        self.assertEqual(self.staff.get(f'/api/supplier-order/{self.order.pk}/logistics-files/{document.pk}/').status_code, 404)
        self.client.credentials(HTTP_AUTHORIZATION='Logistics ' + 'a' * 43)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.submit().status_code, 404)

    def supplier_partial(self, status=None):
        from .models import SupplierOrderLink, SupplierSubmission
        self.order.track_number = 'AB123'
        self.order.status = status or self.production
        self.order.save()
        link = SupplierOrderLink.objects.create(order=self.order, token_hash='a' * 64, created_by=self.manager)
        return SupplierSubmission.objects.create(link=link, request_id=uuid.uuid4(), track_number='AB123',
            shipment_date=date(2026, 1, 1), is_fully_shipped=False, track_applied=True)

    def test_factory_partial_confirmation_prevents_departure_for_all_known_tracks(self):
        self.supplier_partial()
        self.assertEqual(self.submit(['AB123']).status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.production)
        self.assertEqual(self.order.china_exit_date, date(2026, 1, 10))
        self.assertEqual(LogisticsBatch.objects.get().results['partial'], [self.order.order_number])

    def test_reupload_after_factory_full_confirmation_completes_departure(self):
        from .models import SupplierSubmission
        partial = self.supplier_partial()
        self.submit(['AB123'])
        SupplierSubmission.objects.create(link=partial.link, request_id=uuid.uuid4(), track_number='AB123',
            shipment_date=date(2026, 1, 1), is_fully_shipped=True)
        self.assertEqual(self.submit(['AB123']).status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.departed)
        self.assertEqual(LogisticsFile.objects.count(), 1)

    def test_later_manager_shipped_confirmation_overrides_factory_partial(self):
        from .models import SupplierOrderChangeLog
        self.supplier_partial()
        self.order.status = self.shipped
        self.order.save()
        SupplierOrderChangeLog.objects.create(supplier_order=self.order, field_name='status_id',
            old_value=str(self.production.pk), new_value=str(self.shipped.pk), changed_by=self.manager)
        self.assertEqual(self.submit(['AB123']).status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.departed)

    def test_older_shipped_status_does_not_override_new_factory_partial(self):
        self.supplier_partial(status=self.shipped)
        self.assertEqual(self.submit(['AB123']).status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.shipped)
        self.assertEqual(LogisticsBatch.objects.get().results['partial'], [self.order.order_number])
