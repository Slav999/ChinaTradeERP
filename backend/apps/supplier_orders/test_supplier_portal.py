import io
import tempfile
import uuid
import zipfile
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.test import APIClient, APITestCase

from counterparties.models import Counterparty
from users.models import AccessPermission, AccessRole, Company, CompanyMembership, CustomUser
from .models import (SupplierOrder, SupplierOrderAttachment, SupplierOrderLink, SupplierOrderStatus,
                     SupplierSubmission, SupplierSubmissionNotice)
from .uploads import ScannerUnavailable


class SupplierPortalTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.company = Company.objects.create(name='Portal company')
        self.other_company = Company.objects.create(name='Another company')
        self.manager = CustomUser.objects.create_user(username='buyer', email='buyer@example.com', company=self.company, role='manager')
        self.viewer = CustomUser.objects.create_user(username='observer', email='observer@example.com', company=self.company, role='viewer')
        self.other_user = CustomUser.objects.create_user(username='other', email='other@example.com', company=self.other_company, role='manager')
        self.supplier = Counterparty.objects.create(company=self.company, name='Factory', is_supplier=True, type='china')
        self.status = SupplierOrderStatus.objects.create(company=self.company, name='Production', code='in_production')
        self.order = SupplierOrder.objects.create(company=self.company, supplier=self.supplier, status=self.status,
                                                  amount_cny=Decimal('100'), created_by=self.manager)
        self.staff = APIClient()
        self.staff.force_authenticate(self.manager)
        self.link_url = f'/api/supplier-order/{self.order.pk}/supplier-link/'
        self.public_url = '/api/public/supplier-upload/'
        response = self.staff.post(self.link_url)
        self.assertEqual(response.status_code, 201)
        self.token = response.data['fragment'].split('=', 1)[1]
        self.client.credentials(HTTP_AUTHORIZATION=f'Supplier {self.token}')
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        storage_patch = patch.object(SupplierOrderAttachment._meta.get_field('private_file'), 'storage',
                                     FileSystemStorage(location=directory.name))
        storage_patch.start()
        self.addCleanup(storage_patch.stop)
        scanner = patch('supplier_orders.uploads.scan_file')
        self.scan = scanner.start()
        self.addCleanup(scanner.stop)

    def submit(self, **values):
        values.setdefault('request_id', str(uuid.uuid4()))
        if values.get('track_number'):
            values.setdefault('shipment_date', '2026-11-10')
            values.setdefault('is_fully_shipped', False)
        return self.client.post(self.public_url, values, format='multipart')

    def png(self, name='proforma.png'):
        output = io.BytesIO()
        Image.new('RGB', (5, 5), 'white').save(output, format='PNG')
        return SimpleUploadedFile(name, output.getvalue(), content_type='image/png')

    def test_proforma_upload_advances_waiting_order_and_notifies_manager(self):
        from users.company_setup import ensure_supplier_workflow_statuses
        ensure_supplier_workflow_statuses(self.company)
        self.order.status = SupplierOrderStatus.objects.get(company=self.company, code='awaiting_proforma')
        self.order.save()
        response = self.submit(proforma=self.png(), amount_cny='200')
        self.assertEqual(response.status_code, 201, response.data)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status.code, 'proforma_received')
        self.assertTrue(SupplierSubmission.objects.get().proforma_status_applied)
        notice = next(item for item in self.staff.get('/api/notifications/').data['results'] if item['kind'] == 'supplier_submission')
        self.assertIn('Проформа от фабрики', notice['message'])

    def test_amount_without_document_does_not_advance_waiting_order(self):
        from users.company_setup import ensure_supplier_workflow_statuses
        ensure_supplier_workflow_statuses(self.company)
        self.order.status = SupplierOrderStatus.objects.get(company=self.company, code='awaiting_proforma')
        self.order.save()
        self.assertEqual(self.submit(amount_cny='200').status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status.code, 'awaiting_proforma')

    def test_later_proforma_does_not_move_paid_or_shipped_orders_backwards(self):
        from users.company_setup import ensure_default_company_directories
        ensure_default_company_directories(self.company)
        for code in ['payment_pending', 'in_production', 'awaiting_shipment', 'shipped', 'departed_china']:
            self.order.status = SupplierOrderStatus.objects.get(company=self.company, code=code)
            self.order.save()
            self.assertEqual(self.submit(proforma=self.png()).status_code, 201)
            self.order.refresh_from_db()
            self.assertEqual(self.order.status.code, code)

    def test_tracking_requires_an_explicit_full_or_partial_choice(self):
        response = self.client.post(self.public_url, {'request_id': str(uuid.uuid4()),
            'track_number': 'SF123', 'shipment_date': '2026-11-10'}, format='multipart')
        self.assertEqual(response.status_code, 400)
        self.assertIn('is_fully_shipped', response.data)
        self.assertFalse(SupplierSubmission.objects.exists())
        self.assertEqual(self.submit(amount_cny='200', is_fully_shipped=True).status_code, 400)

    def test_full_shipment_changes_production_and_awaiting_to_shipped(self):
        shipped = SupplierOrderStatus.objects.create(company=self.company, name='Shipped', code='shipped')
        awaiting = SupplierOrderStatus.objects.create(company=self.company, name='Awaiting shipment', code='awaiting_shipment')
        for index, status in enumerate([self.status, awaiting]):
            self.order.status = status
            self.order.save()
            response = self.submit(track_number=f'SHIP{index}', is_fully_shipped=True)
            self.assertEqual(response.status_code, 201, response.data)
            self.order.refresh_from_db()
            self.assertEqual(self.order.status, shipped)
            submission = SupplierSubmission.objects.first()
            self.assertTrue(submission.is_fully_shipped)
            self.assertTrue(submission.shipment_status_applied)
            self.assertTrue(self.order.history.filter(field_name='status_id', external_source=True, new_value=str(shipped.pk)).exists())
        notice = next(item for item in self.staff.get('/api/notifications/').data['results'] if item['kind'] == 'supplier_submission')
        self.assertIn('полную отгрузку', notice['message'])
        self.assertIn('«Отгружен»', notice['message'])

    def test_partial_shipment_preserves_status_and_notifies_manager(self):
        response = self.submit(track_number='PARTIAL', is_fully_shipped=False)
        self.assertEqual(response.status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.status)
        self.assertEqual(self.order.track_number, 'PARTIAL')
        notice = next(item for item in self.staff.get('/api/notifications/').data['results'] if item['kind'] == 'supplier_submission')
        self.assertIn('Частичная отгрузка', notice['message'])
        self.assertFalse(SupplierSubmission.objects.get().shipment_status_applied)

    def test_partial_can_be_confirmed_complete_later_without_duplicate_tracks(self):
        shipped = SupplierOrderStatus.objects.create(company=self.company, name='Shipped', code='shipped')
        self.submit(track_number='PARTIAL', is_fully_shipped=False)
        self.assertEqual(self.submit(track_number='PARTIAL', is_fully_shipped=True).status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, shipped)
        self.assertEqual(self.order.track_number, 'PARTIAL')
        self.assertEqual(self.submit(track_number='PARTIAL', is_fully_shipped=True).status_code, 200)
        self.assertEqual(SupplierSubmissionNotice.objects.count(), 2)
        self.order.status = self.status
        self.order.save()
        self.assertEqual(self.submit(track_number='PARTIAL', is_fully_shipped=True).status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, self.status)

    def test_full_shipment_does_not_advance_early_or_regress_later_statuses(self):
        for index, code in enumerate(['new', 'in_transit', 'departed_china', 'shipped']):
            status = SupplierOrderStatus.objects.create(company=self.company, name=code, code=code)
            self.order.status = status
            self.order.save()
            self.assertEqual(self.submit(track_number=f'STAGE{index}', is_fully_shipped=True).status_code, 201)
            self.order.refresh_from_db()
            self.assertEqual(self.order.status, status)

    def test_missing_shipped_status_rolls_back_submission_and_amount(self):
        response = self.submit(track_number='FULL', amount_cny='200', is_fully_shipped=True)
        self.assertEqual(response.status_code, 400)
        self.order.refresh_from_db()
        self.assertEqual(self.order.amount_cny, Decimal('100'))
        self.assertEqual(self.order.track_number, '')
        self.assertFalse(SupplierSubmission.objects.exists())

    def test_public_page_exposes_only_order_number_supplier_and_currency(self):
        response = self.client.get(self.public_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), {'order_number', 'supplier', 'currency_code'})
        self.assertIn('no-store', response['Cache-Control'])
        self.assertNotEqual(SupplierOrderLink.objects.get().token_hash, self.token)

    def test_missing_and_forged_tokens_are_rejected(self):
        self.client.credentials()
        self.assertEqual(self.client.get(self.public_url).status_code, 404)
        self.client.credentials(HTTP_AUTHORIZATION='Supplier ' + 'a' * 43)
        self.assertEqual(self.client.get(self.public_url).status_code, 404)

    def test_rotation_and_manual_revocation(self):
        response = self.staff.post(self.link_url, {'replace': True}, format='json')
        self.assertEqual(self.client.get(self.public_url).status_code, 404)
        self.client.credentials(HTTP_AUTHORIZATION='Supplier ' + response.data['fragment'].split('=', 1)[1])
        self.assertEqual(self.client.get(self.public_url).status_code, 200)
        self.assertEqual(self.staff.delete(self.link_url).status_code, 204)
        self.assertEqual(self.submit(track_number='SF123').status_code, 404)

    def test_copying_active_link_returns_same_token_without_revoking_supplier_access(self):
        response = self.staff.post(self.link_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['fragment'], f'token={self.token}')
        self.assertEqual(SupplierOrderLink.objects.count(), 1)
        self.assertEqual(self.client.get(self.public_url).status_code, 200)

    def test_legacy_random_link_is_replaced_once_and_new_link_is_reusable(self):
        from .supplier_portal import token_hash
        SupplierOrderLink.objects.update(token_hash=token_hash('a' * 43))
        first = self.staff.post(self.link_url)
        second = self.staff.post(self.link_url)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.data['fragment'], second.data['fragment'])

    def test_received_cancelled_and_custom_closing_statuses_revoke_permanently(self):
        for code in ['received', 'cancelled', 'custom_closed']:
            with self.subTest(code=code):
                self.order.status = self.status
                self.order.save()
                response = self.staff.post(self.link_url)
                self.client.credentials(HTTP_AUTHORIZATION='Supplier ' + response.data['fragment'].split('=', 1)[1])
                closed = SupplierOrderStatus.objects.create(company=self.company, name=code, code=code,
                                                            closes_supplier_access=code == 'custom_closed')
                self.order.status = closed
                self.order.save()
                self.assertEqual(self.client.get(self.public_url).status_code, 404)
                self.assertEqual(self.staff.post(self.link_url).status_code, 400)
                self.order.status = self.status
                self.order.save()
                self.assertEqual(self.client.get(self.public_url).status_code, 404)

    def test_only_manager_of_same_company_can_manage_link(self):
        self.staff.force_authenticate(self.viewer)
        self.assertEqual(self.staff.get(self.link_url).status_code, 403)
        self.assertEqual(self.staff.post(self.link_url).status_code, 403)
        self.staff.force_authenticate(self.other_user)
        self.assertEqual(self.staff.post(self.link_url).status_code, 404)
        self.staff.force_authenticate(None)
        self.assertIn(self.staff.post(self.link_url).status_code, (401, 403))

    def test_tracking_uses_supplied_date_and_updates_amount_without_changing_status(self):
        response = self.submit(track_number='SF-12345', amount_cny='125.50')
        self.assertEqual(response.status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.track_number, 'SF-12345')
        self.assertEqual(self.order.shipment_date, date(2026, 11, 10))
        self.assertEqual(self.order.status_id, self.status.pk)
        self.assertEqual(self.order.amount_cny, Decimal('125.50'))
        submission = SupplierSubmission.objects.get()
        self.assertTrue(submission.track_applied)
        self.assertEqual(submission.amount_cny, Decimal('125.50'))
        self.assertTrue(self.order.history.filter(external_source=True, field_name='track_number').exists())

    def test_explicit_date_is_accepted(self):
        self.assertEqual(self.submit(track_number='SF123', shipment_date='2026-10-05').status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.shipment_date, date(2026, 10, 5))

    def test_tracking_requires_actual_date_even_when_order_already_has_one(self):
        self.order.shipment_date = date(2026, 10, 1)
        self.order.save(update_fields=['shipment_date'])
        response = self.client.post(self.public_url, {'request_id': str(uuid.uuid4()), 'track_number': 'SF123'}, format='multipart')
        self.assertEqual(response.status_code, 400)
        self.assertIn('shipment_date', response.data)
        self.assertFalse(SupplierSubmission.objects.exists())
        self.order.refresh_from_db()
        self.assertEqual(self.order.track_number, '')
        self.assertEqual(self.order.shipment_date, date(2026, 10, 1))

    def test_new_tracking_is_appended_and_existing_date_is_preserved(self):
        self.order.shipment_date = date(2026, 10, 1)
        self.order.save()
        self.assertEqual(self.submit(track_number='FIRST').status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.shipment_date, date(2026, 10, 1))
        self.assertEqual(self.submit(track_number='OTHER', shipment_date='2026-11-01').status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.track_number, 'FIRST OTHER')
        self.assertEqual(self.order.shipment_date, date(2026, 10, 1))
        self.assertTrue(SupplierSubmission.objects.first().track_applied)

    def test_amount_only_does_not_create_shipment_date(self):
        self.assertEqual(self.submit(amount_cny='123').status_code, 201)
        self.order.refresh_from_db()
        self.assertIsNone(self.order.shipment_date)
        self.assertEqual(self.order.amount_cny, Decimal('123'))

    def test_supplier_amount_overwrites_existing_amount_and_records_history(self):
        self.assertEqual(self.submit(amount_cny='2000').status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.amount_cny, Decimal('2000'))
        self.assertEqual(self.order.status_id, self.status.pk)
        log = self.order.history.get(field_name='amount_cny')
        self.assertEqual(Decimal(log.old_value), Decimal('100'))
        self.assertEqual(Decimal(log.new_value), Decimal('2000'))
        self.assertTrue(log.external_source)
        self.assertEqual(self.submit(amount_cny='2000').status_code, 200)
        self.assertEqual(SupplierSubmissionNotice.objects.count(), 1)

    def test_resubmitting_legacy_staged_amount_updates_order(self):
        SupplierSubmission.objects.create(link=SupplierOrderLink.objects.get(), request_id=uuid.uuid4(), amount_cny='2000')
        self.assertEqual(self.submit(amount_cny='2000').status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.amount_cny, Decimal('2000'))

    def test_field_sources_follow_supplier_then_manual_edits(self):
        self.manager.is_company_admin = True
        self.manager.save()
        self.assertEqual(self.submit(amount_cny='2000', track_number='SF123').status_code, 201)
        url = f'/api/supplier-order/{self.order.pk}/'
        data = self.staff.get(url).data
        self.assertEqual(data['field_sources'], {'amount_cny': 'supplier', 'track_number': 'supplier'})
        response = self.staff.patch(url, {'amount_cny': '2100', 'track_number': 'CORRECTED'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['field_sources'], {'amount_cny': 'staff', 'track_number': 'staff'})
        self.assertEqual(self.submit(amount_cny='2200').status_code, 201)
        self.assertEqual(self.staff.get(url).data['field_sources']['amount_cny'], 'supplier')

    def test_amount_provenance_is_hidden_without_purchase_price_permission(self):
        self.submit(amount_cny='2000', track_number='SF123')
        data = self.staff.get(f'/api/supplier-order/{self.order.pk}/').data
        self.assertNotIn('amount_cny', data)
        self.assertNotIn('amount_cny', data['field_sources'])
        self.assertEqual(data['field_sources']['track_number'], 'supplier')

    def test_duplicate_tracks_with_different_request_ids_do_not_add_data_or_notifications(self):
        self.assertEqual(self.submit(track_number='SF123 SF123 sf123').status_code, 201)
        self.assertEqual(self.submit(track_number='sf123').status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.track_number, 'SF123')
        self.assertEqual(SupplierSubmission.objects.count(), 1)
        self.assertEqual(SupplierSubmissionNotice.objects.count(), 1)

    def test_many_tracks_exceed_old_field_limit_and_search_finds_each_track(self):
        tracks = [f'TRACK{index}' + 'X' * 50 for index in range(5)]
        for track in tracks:
            self.assertEqual(self.submit(track_number=track).status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.track_number, ' '.join(tracks))
        self.assertGreater(len(self.order.track_number), 200)
        for track in tracks:
            response = self.staff.get('/api/supplier-order/', {'search': track})
            self.assertEqual(response.status_code, 200)
            self.assertIn(self.order.pk, [item['id'] for item in response.data['results']])

    def test_manager_correction_is_authoritative_and_removed_track_is_not_reintroduced(self):
        self.submit(track_number='ORIGINAL')
        response = self.staff.patch(f'/api/supplier-order/{self.order.pk}/',
            {'track_number': 'CORRECTED', 'shipment_date': '2026-10-01'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.submit(track_number='ORIGINAL').status_code, 200)
        self.assertEqual(self.submit(track_number='NEW', shipment_date='2026-11-02').status_code, 201)
        self.order.refresh_from_db()
        self.assertEqual(self.order.track_number, 'CORRECTED NEW')
        self.assertEqual(self.order.shipment_date, date(2026, 10, 1))
        self.assertEqual(self.order.status_id, self.status.pk)

    def test_manager_can_clear_tracking_and_supplier_repeat_does_not_restore_it(self):
        self.submit(track_number='ORIGINAL')
        response = self.staff.patch(f'/api/supplier-order/{self.order.pk}/', {'track_number': ''}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.submit(track_number='ORIGINAL').status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.track_number, '')

    def test_unrelated_manager_update_preserves_latest_supplier_tracking(self):
        self.submit(track_number='SF123')
        response = self.staff.patch(f'/api/supplier-order/{self.order.pk}/', {'internal_comment': 'Checked'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.track_number, 'SF123')

    def test_manager_cleared_date_is_not_refilled_by_next_supplier_track(self):
        self.submit(track_number='FIRST')
        response = self.staff.patch(f'/api/supplier-order/{self.order.pk}/', {'shipment_date': None}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.submit(track_number='SECOND').status_code, 201)
        self.order.refresh_from_db()
        self.assertIsNone(self.order.shipment_date)
        self.assertIsNotNone(SupplierSubmission.objects.first().shipment_date)

    def test_notice_targets_link_manager_instead_of_all_procurement_staff(self):
        colleague = CustomUser.objects.create_user(username='colleague', email='colleague@example.com',
                                                   company=self.company, role='manager')
        self.submit(track_number='SF123')
        self.assertEqual(list(SupplierSubmissionNotice.objects.values_list('user_id', flat=True)), [self.manager.pk])

    def test_notice_falls_back_to_order_creator_when_link_manager_loses_access(self):
        colleague = CustomUser.objects.create_user(username='colleague', email='colleague@example.com',
                                                   company=self.company, role='manager')
        self.order.created_by = colleague
        self.order.save()
        self.manager.role = 'viewer'
        self.manager.save()
        self.submit(track_number='SF123')
        self.assertEqual(list(SupplierSubmissionNotice.objects.values_list('user_id', flat=True)), [colleague.pk])

    def test_current_responsible_receives_notice_even_when_creator_and_link_author_differ(self):
        author = CustomUser.objects.create_user(username='order-author', email='order-author@example.com',
            company=self.company, role='manager')
        self.order.created_by = author
        self.order.save(update_fields=['created_by'])
        self.submit(track_number='AUTHOR123')
        self.assertEqual(list(SupplierSubmissionNotice.objects.values_list('user_id', flat=True)), [self.order.responsible_id])

    def test_empty_invalid_amount_date_and_injected_fields_are_rejected(self):
        for values in [{}, {'amount_cny': '-1'}, {'amount_cny': 'NaN'}, {'shipment_date': '2026-11-10'},
                       {'track_number': '<script>alert(1)</script>'}, {'track_number': "'; DROP TABLE users;--"},
                       {'track_number': 'SF123', 'status_id': str(self.status.pk)},
                       {'track_number': 'SF123', 'order_id': str(self.order.pk + 1)}]:
            cache.clear()
            with self.subTest(values=values):
                self.assertEqual(self.submit(**values).status_code, 400)
        self.assertFalse(SupplierSubmission.objects.exists())

    def test_repeated_request_is_idempotent(self):
        request_id = str(uuid.uuid4())
        self.assertEqual(self.submit(request_id=request_id, track_number='SF123').status_code, 201)
        self.assertEqual(self.submit(request_id=request_id, track_number='SF123').status_code, 200)
        self.assertEqual(SupplierSubmission.objects.count(), 1)
        self.assertEqual(SupplierSubmissionNotice.objects.count(), 1)

    def test_valid_file_is_scanned_private_and_available_in_order_files(self):
        from users.access import ensure_default_access_structure
        self.manager.access_role = ensure_default_access_structure(self.company)['WED manager']
        self.manager.save(update_fields=['access_role'])
        response = self.submit(proforma=self.png())
        self.assertEqual(response.status_code, 201, response.data)
        self.scan.assert_called_once()
        attachment = SupplierOrderAttachment.objects.get()
        self.assertEqual(attachment.source, 'supplier')
        self.assertFalse(attachment.file)
        self.assertTrue(attachment.private_file)
        notice = SupplierSubmissionNotice.objects.get(user=self.manager)
        self.assertEqual(notice.submission.attachment_id, attachment.pk)
        feed = self.staff.get('/api/notifications/')
        notification = next(item for item in feed.data['results'] if item['kind'] == 'supplier_submission')
        self.assertIn('проформа', notification['message'])
        self.assertFalse(notification['is_read'])
        detail = self.staff.get(f'/api/supplier-order/{self.order.pk}/')
        self.assertEqual(detail.data['attachments'][0]['file_name'], 'proforma.png')
        download_url = f'/api/supplier-order/{self.order.pk}/supplier-files/{attachment.pk}/'
        self.assertIn('/supplier-files/', detail.data['attachments'][0]['file'])
        self.assertIn(self.client.get(download_url).status_code, (401, 403))
        download = self.staff.get(download_url)
        self.assertEqual(download.status_code, 200)
        self.assertIn('attachment', download['Content-Disposition'])
        # Consume through Django's test-client wrapper so it closes the stream safely.
        self.assertTrue(b''.join(download.streaming_content).startswith(b'\x89PNG'))
        self.staff.force_authenticate(self.other_user)
        self.assertEqual(self.staff.get(download_url).status_code, 404)
        self.assertEqual(self.client.get(self.public_url).data.keys(), {'order_number', 'supplier', 'currency_code'})

    def test_proforma_requires_procurement_and_purchase_price_permissions(self):
        self.submit(proforma=self.png())
        attachment = SupplierOrderAttachment.objects.get()
        detail = self.staff.get(f'/api/supplier-order/{self.order.pk}/')
        self.assertEqual(detail.data['attachments'], [])
        self.assertEqual(self.staff.get(f'/api/supplier-order/{self.order.pk}/supplier-files/{attachment.pk}/').status_code, 403)
        from users.access import ensure_default_access_structure
        self.manager.access_role = ensure_default_access_structure(self.company)['Financial analyst']
        self.manager.save(update_fields=['access_role'])
        self.assertEqual(self.staff.get(f'/api/supplier-order/{self.order.pk}/supplier-files/{attachment.pk}/').status_code, 403)

    def test_existing_manager_proformas_remain_private_and_downloadable(self):
        from users.access import ensure_default_access_structure
        self.manager.access_role = ensure_default_access_structure(self.company)['WED manager']
        self.manager.save(update_fields=['access_role'])
        attachment = SupplierOrderAttachment(order=self.order, file='', source='manager_proforma', original_name='proforma.png')
        attachment.private_file.save('proforma.png', self.png(), save=False)
        attachment.save()
        response = self.staff.get(f'/api/supplier-order/{self.order.pk}/')
        self.assertEqual(response.data['attachments'][0]['source'], 'manager_proforma')
        download = self.staff.get(f'/api/supplier-order/{self.order.pk}/supplier-files/{attachment.pk}/')
        self.assertEqual(download.status_code, 200)
        self.assertTrue(b''.join(download.streaming_content).startswith(b'\x89PNG'))
        self.manager.access_role = None
        self.manager.save(update_fields=['access_role'])
        self.assertEqual(self.staff.get(f'/api/supplier-order/{self.order.pk}/').data['attachments'], [])

    def test_manual_upload_remains_an_ordinary_attachment_without_type_selection(self):
        storage = SupplierOrderAttachment._meta.get_field('private_file').storage
        with patch.object(SupplierOrderAttachment._meta.get_field('file'), 'storage', storage):
            response = self.staff.patch(f'/api/supplier-order/{self.order.pk}/',
                {'attachments': [self.png('photo.png')]}, format='multipart')
        self.assertEqual(response.status_code, 200, response.data)
        attachment = SupplierOrderAttachment.objects.get()
        self.assertEqual(attachment.source, 'internal')
        self.assertNotIn('attachment_type', response.data)

    def test_masqueraded_executable_and_unsupported_formats_are_rejected(self):
        for name in ['invoice.exe', 'invoice.svg', 'invoice.pdf', 'invoice.xlsx', 'invoice.xls', 'invoice.png']:
            with self.subTest(name=name):
                self.assertEqual(self.submit(proforma=SimpleUploadedFile(name, b'MZ malicious executable')).status_code, 400)
        self.scan.assert_not_called()
        self.assertFalse(SupplierOrderAttachment.objects.exists())

    def test_valid_pdf_and_xlsx_are_accepted(self):
        from openpyxl import Workbook
        from reportlab.pdfgen.canvas import Canvas
        pdf = io.BytesIO()
        canvas = Canvas(pdf)
        canvas.drawString(20, 20, 'Proforma')
        canvas.save()
        workbook = io.BytesIO()
        Workbook().save(workbook)
        for name, content in [('invoice.pdf', pdf.getvalue()), ('invoice.xlsx', workbook.getvalue())]:
            with self.subTest(name=name):
                self.assertEqual(self.submit(proforma=SimpleUploadedFile(name, content)).status_code, 201)
        self.assertEqual(SupplierOrderAttachment.objects.count(), 2)

    def test_manager_can_delete_supplier_file_and_private_bytes_are_removed(self):
        self.assertEqual(self.submit(proforma=self.png()).status_code, 201)
        attachment = SupplierOrderAttachment.objects.get()
        storage, filename = attachment.private_file.storage, attachment.private_file.name
        response = self.staff.delete(f'/api/supplier-order/{self.order.pk}/attachments/{attachment.pk}/')
        self.assertEqual(response.status_code, 204)
        self.assertFalse(storage.exists(filename))
        self.assertFalse(SupplierOrderAttachment.objects.exists())
        self.assertEqual(self.order.history.filter(field_name='attachment').get().old_value, 'proforma.png')

    def test_excel_macro_and_zip_bomb_metadata_are_rejected(self):
        for filename, content in [('xl/vbaProject.bin', b'macro'), ('xl/large.xml', b'A' * 200000)]:
            output = io.BytesIO()
            with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as workbook:
                workbook.writestr('[Content_Types].xml', '<Types/>')
                workbook.writestr('xl/workbook.xml', '<workbook/>')
                workbook.writestr(filename, content)
            self.assertEqual(self.submit(proforma=SimpleUploadedFile('invoice.xlsx', output.getvalue())).status_code, 400)

    def test_unavailable_or_rejecting_scanner_does_not_store_any_data(self):
        from rest_framework.exceptions import ValidationError
        for exception, expected in [(ScannerUnavailable(), 503), (ValidationError({'proforma': 'Rejected'}), 400)]:
            self.scan.side_effect = exception
            self.assertEqual(self.submit(proforma=self.png(), track_number='SF123').status_code, expected)
            self.assertFalse(SupplierSubmission.objects.exists())
            self.assertFalse(SupplierOrderAttachment.objects.exists())
            self.order.refresh_from_db()
            self.assertEqual(self.order.track_number, '')

    def test_multiple_files_and_oversized_file_are_rejected(self):
        response = self.client.post(self.public_url, {'request_id': str(uuid.uuid4()),
            'proforma': [self.png('one.png'), self.png('two.png')]}, format='multipart')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.submit(proforma=SimpleUploadedFile('huge.pdf', b'A' * (5 * 1024 * 1024 + 1))).status_code, 400)
        self.scan.assert_not_called()

    def test_notification_is_only_for_procurement_and_respects_company_and_read_hide(self):
        self.submit(amount_cny='10')
        self.assertEqual(list(SupplierSubmissionNotice.objects.values_list('user_id', flat=True)), [self.manager.pk])
        feed = self.staff.get('/api/notifications/')
        item = next(row for row in feed.data['results'] if row['kind'] == 'supplier_submission')
        self.assertFalse(item['is_read'])
        self.assertEqual(item['action']['path'], f'/supplier-orders/{self.order.pk}')
        notice_input = {'kind': item['kind'], 'source_id': item['source_id']}
        self.assertEqual(self.staff.post('/api/notifications/read/', notice_input).status_code, 200)
        self.assertIsNotNone(SupplierSubmissionNotice.objects.get().read_at)
        self.assertEqual(self.staff.post('/api/notifications/hide/', notice_input).status_code, 200)
        self.assertFalse(any(row['kind'] == 'supplier_submission' for row in self.staff.get('/api/notifications/').data['results']))
        self.staff.force_authenticate(self.other_user)
        self.assertEqual(self.staff.post('/api/notifications/read/', notice_input).status_code, 404)

    def test_procurement_without_warehouse_permission_still_receives_notifications(self):
        role = AccessRole.objects.create(company=self.company, name='Purchasing only')
        for code in ['orders.supplier.view', 'orders.supplier.manage']:
            permission, _ = AccessPermission.objects.get_or_create(code=code, defaults={'name': code})
            role.permissions.add(permission)
        self.manager.access_role = role
        self.manager.save()
        self.submit(track_number='SF123')
        self.assertEqual(self.staff.get('/api/notifications/').status_code, 200)
        self.assertEqual(self.staff.get('/api/notifications/').data['unread_count'], 1)
        self.assertEqual(self.staff.post('/api/notifications/read-all/').status_code, 200)
        self.assertEqual(self.staff.get('/api/notifications/').data['unread_count'], 0)
        submissions = self.staff.get(f'/api/supplier-order/{self.order.pk}/supplier-submissions/')
        self.assertNotIn('amount_cny', submissions.data[0])

    def test_disabled_membership_is_not_notified(self):
        CompanyMembership.objects.create(user=self.manager, company=self.company, role='manager', status='disabled')
        self.submit(track_number='SF123')
        self.assertFalse(SupplierSubmissionNotice.objects.exists())

    def test_public_write_throttle_is_per_link(self):
        for index in range(10):
            self.assertEqual(self.submit(amount_cny=str(index + 1)).status_code, 201)
        self.assertEqual(self.submit(amount_cny='10').status_code, 429)
