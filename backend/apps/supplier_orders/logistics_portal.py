"""Company-scoped logistics capability: first-column tracks, shared private documents."""
import base64
import hashlib
import io
import re
import secrets
import unicodedata
from datetime import timedelta

from django.db import transaction
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.crypto import salted_hmac
from openpyxl import Workbook, load_workbook
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from users.models import Company
from warehouse.stock_control import company_local_date, company_stock_settings
from warehouse.services import sync_supplier_order
from customer_orders.services.planned_receipt import sync_customer_planned_receipt
from .models import (LogisticsLink, LogisticsBatch, LogisticsFile, LogisticsNotice,
                     SupplierOrder, SupplierOrderStatus, SupplierOrderChangeLog, SupplierSubmission)
from .supplier_portal import (SupplierPortalView, token_hash, order_is_closed,
                              procurement_recipients, tracking_numbers, can_view_procurement_files)
from .uploads import validate_proforma


def normalized(value):
    return unicodedata.normalize('NFKC', str(value or '')).strip().casefold()


def logistics_token(link):
    value = f'{link.pk}:{link.company_id}:{link.created_at.isoformat()}'
    return base64.urlsafe_b64encode(salted_hmac(
        'logistics-link-v1', value, algorithm='sha256').digest()).decode().rstrip('=')


def read_tracks(document):
    try:
        book = load_workbook(document, read_only=True, data_only=False, keep_links=False)
        try:
            sheet = book.worksheets[0]
            # Do not trust dimensions supplied by the external workbook.
            sheet.reset_dimensions()
            tracks, seen = [], set()
            headers = {'track', 'tracking number', 'track number', 'трек', 'трек-номер', 'трек номер', '运单号', '快递单号',
                       '运单号 / трек-номер / tracking number'}
            for index, row in enumerate(sheet.iter_rows(min_col=1, max_col=1), 1):
                cell = row[0]
                if index > 1000:
                    raise ValueError('rows')
                if cell.value is None:
                    continue
                if cell.data_type in {'f', 'e', 'b'}:
                    raise ValueError('formula')
                value = str(cell.value).strip()
                if index == 1 and normalized(value) in headers:
                    continue
                # Numeric Excel cells may already have lost leading zeroes/precision.
                if cell.data_type == 'n' and (not isinstance(cell.value, int) or len(value) > 15):
                    raise ValueError('numeric')
                if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/\-]{0,199}', value):
                    raise ValueError('track')
                key = normalized(value)
                if key not in seen:
                    seen.add(key)
                    tracks.append(value)
                if len(tracks) > 500:
                    raise ValueError('tracks')
            if not tracks:
                raise ValueError('empty')
            return tracks
        finally:
            book.close()
    except Exception:
        raise ValidationError({'document': 'Use the template: text tracking numbers in column A, up to 500 tracks. No formulas.'}) from None


class LogisticsInput(serializers.Serializer):
    request_id = serializers.UUIDField()
    waybill = serializers.CharField(max_length=100)
    departure_date = serializers.DateField()
    kind = serializers.ChoiceField(choices=['tracks', 'invoice'])


class LogisticsLinkView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, pk):
        if not can_view_procurement_files(request.user):
            raise PermissionDenied()
        order = get_object_or_404(SupplierOrder.objects.select_related('status'),
                                  pk=pk, company=request.user.company)
        if order_is_closed(order):
            raise ValidationError({'detail': 'External access is closed for this order status.'})
        Company.objects.select_for_update().get(pk=request.user.company_id)
        link = LogisticsLink.objects.filter(company=request.user.company).order_by('pk').first()
        if link is None:
            link = LogisticsLink.objects.create(company=request.user.company, created_by=request.user,
                                                 token_hash=secrets.token_hex(32))
            link.token_hash = token_hash(logistics_token(link))
            link.save(update_fields=['token_hash'])
        response = Response({'fragment': f'token={logistics_token(link)}'})
        response['Cache-Control'] = 'no-store, private'
        return response


def apply_batch(batch, replay=False):
    wanted = {normalized(track): track for track in batch.tracks}
    matched, partial, closed, status_changed, found = [], [], [], [], set()
    existing_orders = set(batch.orders.values_list('pk', flat=True))
    previous_results = batch.results or {}
    applied_statuses = set(previous_results.get('status_applied_order_ids', []))
    previous_changed = previous_results.get('status_changed', [])
    # Lock in a stable order, then match whole tracking numbers within this tenant only.
    orders = SupplierOrder.objects.select_for_update(of=('self',)).filter(
        company=batch.link.company, is_sample=False).exclude(track_number='').select_related('status', 'company').order_by('pk')
    for order in orders:
        own = {normalized(track) for track in tracking_numbers(order.track_number)}
        current = own & wanted.keys()
        if not current:
            continue
        found.update(current)
        if order_is_closed(order):
            closed.append(order.order_number)
            continue
        batch.orders.add(order)
        all_batches = list(order.logistics_batches.all())
        covered = {normalized(track) for previous in all_batches for track in previous.tracks}
        complete = own <= covered
        supplier_shipment = SupplierSubmission.objects.filter(link__order=order,
            is_fully_shipped__isnull=False).exclude(track_number='').first()
        if complete and supplier_shipment and supplier_shipment.is_fully_shipped is False:
            # All known tracks can still represent only the factory's first parcel.
            manager_confirmed = order.status.code == 'shipped' and order.history.filter(
                field_name__in=['status_id', 'status'], external_source=False, changed_by__isnull=False,
                changed_at__gt=supplier_shipment.created_at).exists()
            complete = bool(manager_confirmed)
        changes = {}
        if not replay or order.pk not in existing_orders:
            changes['china_exit_date'] = max(previous.departure_date for previous in all_batches)
            settings = company_stock_settings(order.company)
            changes['planned_receipt_date'] = changes['china_exit_date'] + timedelta(days=settings.stock_delivery_lead_days)
            codes = list(dict.fromkeys(previous.waybill for previous in all_batches))
            changes['shipping_code'] = ' '.join(codes)
            if len(changes['shipping_code']) > 100:
                raise ValidationError({'waybill': 'Combined waybill numbers exceed 100 characters. Contact the manager.'})
        # Compatibility with batches processed before per-order status markers existed.
        if 'status_applied_order_ids' not in previous_results and order.order_number in previous_changed:
            applied_statuses.add(order.pk)
        if complete and order.status.code == 'departed_china':
            applied_statuses.add(order.pk)
        if complete and order.status.code != 'departed_china' and order.pk not in applied_statuses:
            target = SupplierOrderStatus.objects.filter(company=order.company, code='departed_china').first()
            if target is None:
                raise ValidationError({'detail': 'China departure status is not configured. Contact the manager.'})
            changes['status_id'] = target.pk
            status_changed.append(order.order_number)
            applied_statuses.add(order.pk)
        if not complete:
            partial.append(order.order_number)
        dirty = []
        for field, value in changes.items():
            old = getattr(order, field)
            if old == value:
                continue
            setattr(order, field, value)
            dirty.append(field)
            SupplierOrderChangeLog.objects.create(supplier_order=order, field_name=field,
                old_value=str(old or ''), new_value=str(value or ''), external_source=True, external_kind='logistics')
        if dirty:
            order.updated_by = None
            order.save(update_fields=[*dirty, 'updated_by', 'updated_at'])
            sync_supplier_order(order)
            if order.customer_order_id:
                sync_customer_planned_receipt(order.customer_order_id, order.company_id)
        matched.append(order.order_number)
    return {'updated': matched, 'unmatched': [value for key, value in wanted.items() if key not in found],
            'partial': partial, 'closed': closed,
            'status_changed': list(dict.fromkeys([*previous_changed, *status_changed])),
            'status_applied_order_ids': sorted(applied_statuses)}


def notify_logistics(document, results, refresh=False):
    link = document.batch.link
    # A company-wide capability has no individual manager owner.
    for user_id in procurement_recipients(link.company_id):
        if refresh:
            LogisticsNotice.objects.update_or_create(document=document, user_id=user_id,
                defaults={'results': results, 'read_at': None, 'hidden_at': None})
        else:
            LogisticsNotice.objects.create(document=document, user_id=user_id, results=results)


class LogisticsPortalView(SupplierPortalView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method == 'POST':
            request._request.upload_handlers[0].error_field = 'document'

    def resolve_link(self, request, lock=False):
        match = re.fullmatch(r'Logistics ([A-Za-z0-9_-]{43})', request.META.get('HTTP_AUTHORIZATION', ''))
        if not match:
            raise NotFound('This link is unavailable.')
        links = LogisticsLink.objects.select_related('company')
        link = get_object_or_404(links, token_hash=token_hash(match.group(1)))
        from core.plans import check_link
        check_link(link.company_id)
        if lock:
            # Serialize all aliases for this company, not just one legacy token.
            Company.objects.select_for_update().get(pk=link.company_id)
            links = links.select_for_update(of=('self',))
            return get_object_or_404(links, pk=link.pk)
        return link

    def get(self, request):
        self.resolve_link(request)
        return Response({'available': True})

    def post(self, request):
        link = self.resolve_link(request)
        if set(request.data) - {'request_id', 'waybill', 'departure_date', 'kind', 'document'} or set(request.FILES) != {'document'}:
            raise ValidationError({'document': 'Upload one document.'})
        serializer = LogisticsInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        if values['departure_date'] > company_local_date(company_stock_settings(link.company)):
            raise ValidationError({'departure_date': 'Departure date cannot be in the future.'})
        previous = LogisticsFile.objects.filter(batch__link__company_id=link.company_id, request_id=values['request_id']).first()
        if previous:
            return Response({'received': True})
        upload = request.FILES['document']
        if values['kind'] == 'tracks' and not upload.name.lower().endswith('.xlsx'):
            raise ValidationError({'document': 'Upload an XLSX file using the template.'})
        try:
            document = validate_proforma(upload)
        except ValidationError as error:
            raise ValidationError({'document': error.detail.get('proforma', error.detail)}) from None
        digest = hashlib.sha256(document.read()).hexdigest()
        document.seek(0)
        tracks = read_tracks(document) if values['kind'] == 'tracks' else None
        document.seek(0)
        stored = None
        try:
            with transaction.atomic():
                link = self.resolve_link(request, lock=True)
                if LogisticsFile.objects.filter(batch__link__company_id=link.company_id,
                        request_id=values['request_id']).exists():
                    return Response({'received': True})
                batches = LogisticsBatch.objects.filter(link__company_id=link.company_id, waybill__iexact=values['waybill'])
                if batches.count() > 1:
                    raise ValidationError({'waybill': 'Ambiguous waybill number. Contact the manager.'})
                batch = batches.first()
                if batch is None:
                    if tracks is None:
                        raise ValidationError({'waybill': 'Upload the tracking spreadsheet for this waybill first.'})
                    if LogisticsBatch.objects.filter(link__company_id=link.company_id).count() >= 1000:
                        raise ValidationError({'detail': 'Upload limit reached. Contact the manager.'})
                    shared_link = LogisticsLink.objects.filter(company_id=link.company_id).order_by('pk').first()
                    batch = LogisticsBatch.objects.create(link=shared_link, waybill=values['waybill'],
                        departure_date=values['departure_date'], tracks=tracks)
                    batch.results = apply_batch(batch)
                    batch.save(update_fields=['results'])
                elif batch.departure_date != values['departure_date'] or (tracks is not None and {normalized(t) for t in tracks} != {normalized(t) for t in batch.tracks}):
                    raise ValidationError({'waybill': 'This waybill already has different shipment details. Contact the manager.'})
                existing_tracks = batch.files.filter(kind='tracks').order_by('pk').first() if tracks is not None else None
                if existing_tracks:
                    results = apply_batch(batch, replay=True)
                    if results != batch.results:
                        batch.results = results
                        batch.save(update_fields=['results'])
                        notify_logistics(existing_tracks, results, refresh=True)
                    return Response({'received': True})
                if batch.files.filter(request_id=values['request_id']).exists() or batch.files.filter(digest=digest, kind=values['kind']).exists():
                    return Response({'received': True})
                if batch.files.count() >= 20:
                    raise ValidationError({'document': 'Upload limit reached. Contact the manager.'})
                stored = LogisticsFile(batch=batch, request_id=values['request_id'], digest=digest,
                                       kind=values['kind'], original_name=document.name)
                stored.private_file.save(document.name, document, save=False)
                stored.save()
                for order in batch.orders.all():
                    SupplierOrderChangeLog.objects.create(supplier_order=order, field_name='logistics_document',
                        old_value='', new_value=document.name, external_source=True, external_kind='logistics')
                notify_logistics(stored, batch.results)
        except Exception:
            if stored and stored.private_file:
                stored.private_file.delete(save=False)
            raise
        # Do not disclose database matches, order identities or internal statuses publicly.
        return Response({'received': True}, status=201)


class LogisticsTemplateView(LogisticsPortalView):
    http_method_names = ['get', 'head', 'options']

    def get(self, request):
        self.resolve_link(request)
        book = Workbook()
        sheet = book.active
        sheet.title = 'Tracks'
        sheet.append(['运单号 / Трек-номер / Tracking number'])
        sheet.column_dimensions['A'].width = 42
        for row in range(2, 502):
            sheet.cell(row=row, column=1).number_format = '@'
        stream = io.BytesIO()
        book.save(stream)
        response = HttpResponse(stream.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = 'attachment; filename="tracking_template.xlsx"'
        return response


class LogisticsFileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, file_id, pk=None):
        if not can_view_procurement_files(request.user):
            raise PermissionDenied()
        documents = LogisticsFile.objects.filter(batch__link__company=request.user.company)
        if pk is not None:
            documents = documents.filter(batch__orders__pk=pk)
        document = get_object_or_404(documents, pk=file_id)
        response = FileResponse(document.private_file.open('rb'), as_attachment=True,
                                filename=document.original_name, content_type='application/octet-stream')
        response['Cache-Control'] = 'no-store, private'
        response['X-Content-Type-Options'] = 'nosniff'
        return response
