"""Capability-scoped supplier portal, deliberately separate from the order API."""
import hashlib
import base64
import re
import secrets
from django.conf import settings
from decimal import Decimal
from types import SimpleNamespace

from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from users.access import user_has_permission
from users.models import CompanyMembership, CustomUser
from .models import (SupplierOrder, SupplierOrderAttachment, SupplierOrderChangeLog,
                     SupplierOrderLink, SupplierSubmission, SupplierSubmissionNotice, SupplierOrderStatus)
from .uploads import BoundedUploadHandler, MAX_FILE_SIZE, validate_proforma


def token_hash(token):
    return hashlib.sha256(token.encode('ascii')).hexdigest()


def token_for_link(link):
    # Reconstructible only with the server secret; the database still stores no bearer token.
    value = f'{link.pk}:{link.order_id}:{link.created_at.isoformat()}'
    digest = salted_hmac('supplier-order-link-v1', value, algorithm='sha256').digest()
    return base64.urlsafe_b64encode(digest).decode('ascii').rstrip('=')


def reusable_supplier_link(order, created_by=None, replace=False):
    """Caller holds the order lock; reuse the same capability for copying and emails."""
    active = order.supplier_links.filter(revoked_at__isnull=True).first()
    if active and not replace:
        if constant_time_compare(active.token_hash, token_hash(token_for_link(active))):
            return active
    order.supplier_links.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())
    link = SupplierOrderLink.objects.create(order=order, token_hash=secrets.token_hex(32), created_by=created_by)
    link.token_hash = token_hash(token_for_link(link))
    link.save(update_fields=['token_hash'])
    return link


@transaction.atomic
def supplier_form_url(order, created_by=None):
    locked = SupplierOrder.objects.select_for_update(of=('self',)).select_related('status').get(pk=order.pk)
    if order_is_closed(locked):
        raise ValidationError({'detail': 'External access is closed for this order status.'})
    link = reusable_supplier_link(locked, created_by)
    return f"{settings.FRONTEND_URL.rstrip('/')}/supplier-upload#token={token_for_link(link)}"


def tracking_numbers(value):
    return str(value or '').split()


def new_tracking_numbers(order, value):
    seen = {track.casefold() for track in tracking_numbers(order.track_number)}
    # Remember prior submissions AND manual removals/corrections. A repeated old track
    # must not undo a manager's decision, even after that track is removed from the order.
    previous = SupplierSubmission.objects.filter(link__order=order).values_list('track_number', flat=True)
    history = order.history.filter(field_name='track_number').values_list('old_value', 'new_value')
    for text in previous:
        seen.update(track.casefold() for track in tracking_numbers(text))
    for old, new in history:
        seen.update(track.casefold() for track in tracking_numbers(old))
        seen.update(track.casefold() for track in tracking_numbers(new))
    added = []
    for track in tracking_numbers(value):
        if track.casefold() not in seen:
            added.append(track)
            seen.add(track.casefold())
    return added


def order_is_closed(order):
    return bool(order.status_id and (
        order.status.code in {'received', 'cancelled'} or order.status.closes_supplier_access
        or (not order.status.code and order.status.name.casefold() in {'delivered', 'received', 'cancelled', 'доставлен', 'получен', 'отменён'})
    ))


class PortalIPThrottle(SimpleRateThrottle):
    scope = 'supplier_portal_ip'
    rate = '60/minute'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class PortalWriteThrottle(PortalIPThrottle):
    scope = 'supplier_portal_write'
    rate = '10/hour'

    def get_cache_key(self, request, view):
        if request.method != 'POST':
            return None
        token = request.META.get('HTTP_AUTHORIZATION', '')
        return self.cache_format % {'scope': self.scope, 'ident': hashlib.sha256(token.encode()).hexdigest()}


class SubmissionInput(serializers.Serializer):
    request_id = serializers.UUIDField()
    amount_cny = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'), required=False)
    track_number = serializers.RegexField(r'^[A-Za-z0-9][A-Za-z0-9 ._\-/]{0,199}$', required=False, allow_blank=True)
    shipment_date = serializers.DateField(required=False)
    is_fully_shipped = serializers.BooleanField(required=False, allow_null=True, default=None)

    def validate(self, attrs):
        if attrs.get('track_number') and not attrs.get('shipment_date'):
            raise ValidationError({'shipment_date': 'Enter the actual shipment date with the tracking number.'})
        if attrs.get('shipment_date') and not attrs.get('track_number'):
            raise ValidationError({'shipment_date': 'Enter a tracking number with the shipment date.'})
        if attrs.get('track_number') and attrs.get('is_fully_shipped') is None:
            raise ValidationError({'is_fully_shipped': 'Confirm whether the entire order has shipped.'})
        if not attrs.get('track_number') and attrs.get('is_fully_shipped') is not None:
            raise ValidationError({'is_fully_shipped': 'Enter tracking and shipment date with the shipment confirmation.'})
        return attrs


def procurement_recipients(company_id, preferred_ids=(), required_permissions=('orders.supplier.view', 'orders.supplier.manage')):
    recipients = set()
    memberships = CompanyMembership.objects.filter(company_id=company_id).select_related('user', 'access_role')
    membership_user_ids = set()
    for membership in memberships:
        membership_user_ids.add(membership.user_id)
        if membership.status != 'active' or not membership.user.is_active:
            continue
        effective = SimpleNamespace(
            is_authenticated=True, company_id=company_id, role=membership.role,
            access_role=membership.access_role, is_company_admin=membership.is_company_admin,
            is_superuser=membership.user.is_superuser,
        )
        if all(user_has_permission(effective, code) for code in required_permissions):
            recipients.add(membership.user_id)
    for user in CustomUser.objects.filter(company_id=company_id, is_active=True).exclude(pk__in=membership_user_ids).select_related('access_role'):
        if all(user_has_permission(user, code) for code in required_permissions):
            recipients.add(user.pk)
    for preferred in preferred_ids:
        if preferred in recipients:
            recipients = {preferred}
            break
    from core.notification_recipients import work_recipient
    return {actor.pk for user_id in recipients if (actor := work_recipient(company_id, user_id, required_permissions))}


def notify_procurement(submission):
    """Prefer the order creator, then the link's manager; fall back to active procurement."""
    recipients = procurement_recipients(submission.link.order.company_id,
        (submission.link.order.responsible_id, submission.link.order.created_by_id, submission.link.created_by_id))
    SupplierSubmissionNotice.objects.bulk_create([
        SupplierSubmissionNotice(submission=submission, user_id=user_id) for user_id in recipients
    ])


@method_decorator(never_cache, name='dispatch')
class SupplierPortalView(APIView):
    upload_max_files = 1
    upload_max_total = MAX_FILE_SIZE
    # A staff session is neither needed nor used; the capability is the only credential.
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [PortalIPThrottle, PortalWriteThrottle]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    http_method_names = ['get', 'post', 'head', 'options']

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method == 'POST':
            try:
                length = int(request.META.get('CONTENT_LENGTH') or 0)
            except ValueError:
                length = 0
            limit = self.upload_max_total + 32 * 1024 if request.content_type.startswith('multipart/') else 16 * 1024
            if not 0 < length <= limit:
                raise ValidationError({'detail': 'Request is empty or exceeds the upload limit.'})
            request._request.upload_handlers.insert(0, BoundedUploadHandler(request._request,
                max_files=self.upload_max_files, max_total=self.upload_max_total))

    def resolve_link(self, request, lock=False):
        authorization = request.META.get('HTTP_AUTHORIZATION', '')
        match = re.fullmatch(r'Supplier ([A-Za-z0-9_-]{43})', authorization)
        if not match:
            raise NotFound('This link is unavailable.')
        digest = token_hash(match.group(1))
        link = SupplierOrderLink.objects.filter(token_hash=digest, revoked_at__isnull=True).first()
        if not link:
            raise NotFound('This link is unavailable.')
        orders = SupplierOrder.objects.select_related('status', 'supplier', 'company')
        if lock:
            orders = orders.select_for_update(of=('self',))
        order = get_object_or_404(orders, pk=link.order_id)
        links = SupplierOrderLink.objects
        if lock:
            links = links.select_for_update()
        link = links.filter(pk=link.pk, revoked_at__isnull=True).first()
        if not link or order_is_closed(order):
            raise NotFound('This link is unavailable.')
        from core.plans import check_link
        check_link(order.company_id)
        link.order = order
        return link

    def get(self, request):
        link = self.resolve_link(request)
        # No submitted amounts, existing files, internal fields or arbitrary IDs are exposed.
        return Response({'order_number': link.order.order_number, 'supplier': link.order.supplier.name, 'currency_code': link.order.currency_code})

    def post(self, request):
        link = self.resolve_link(request)
        unexpected = set(request.data) - {'request_id', 'amount_cny', 'track_number', 'shipment_date', 'proforma', 'is_fully_shipped'}
        if unexpected or set(request.FILES) - {'proforma'}:
            raise ValidationError({'detail': 'Only proforma, amount, tracking number and shipment date are accepted.'})
        serializer = SubmissionInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        if link.submissions.filter(request_id=values['request_id']).exists():
            return Response({'received': True})
        upload = request.FILES.get('proforma')
        if not upload and not values.get('track_number') and 'amount_cny' not in values:
            raise ValidationError({'detail': 'Upload a proforma or enter an amount or tracking number.'})
        document = validate_proforma(upload) if upload else None
        stored = None
        try:
            with transaction.atomic():
                # Lock the order before the capability, consistent with management/revocation.
                link = self.resolve_link(request, lock=True)
                if link.submissions.filter(request_id=values['request_id']).exists():
                    return Response({'received': True})
                order = link.order
                added_tracks = new_tracking_numbers(order, values.get('track_number', ''))
                amount_changed = 'amount_cny' in values and values['amount_cny'] != order.amount_cny
                if amount_changed and order.deposit_entries.exists():
                    from .payment_plan import settled_amount
                    if values['amount_cny'] < settled_amount(order):
                        raise ValidationError({'amount_cny': 'Amount is below the settled amount. Contact the manager.'})
                previous_shipment = SupplierSubmission.objects.filter(link__order=order, track_number__gt='').first()
                current_tracks = {track.casefold() for track in tracking_numbers(order.track_number)}
                submitted_tracks = {track.casefold() for track in tracking_numbers(values.get('track_number', ''))}
                # A later explicit full-shipment confirmation may refer to an earlier partial track.
                # Repeated confirmations cannot undo a manager's removal/correction of that track.
                completion_changed = bool(values.get('is_fully_shipped') is True and previous_shipment
                    and previous_shipment.is_fully_shipped is False and submitted_tracks and submitted_tracks <= current_tracks)
                if completion_changed and order.history.filter(field_name__in=['status_id', 'status'],
                        external_source=False, changed_by__isnull=False, changed_at__gt=previous_shipment.created_at).exists():
                    completion_changed = False
                if not document and not added_tracks and not amount_changed and not completion_changed:
                    return Response({'received': True})
                if SupplierSubmission.objects.filter(link__order=link.order).count() >= 100:
                    raise ValidationError({'detail': 'Submission limit reached. Please contact the manager.'})
                if document:
                    if link.order.attachments.filter(source='supplier').count() >= 20:
                        raise ValidationError({'proforma': 'Upload limit reached. Please contact the manager.'})
                    stored = SupplierOrderAttachment(order=link.order, file='', source='supplier', original_name=document.name)
                    stored.private_file.save(document.name, document, save=False)
                    stored.save()
                submission = SupplierSubmission.objects.create(link=link, attachment=stored, **values)
                if document and order.status.code in {'new', 'awaiting_proforma'}:
                    target = SupplierOrderStatus.objects.filter(company=order.company, code='proforma_received').first()
                    if target is None:
                        raise ValidationError({'detail': 'The proforma-received status is not configured. Contact the manager.'})
                    old_status = order.status_id
                    order.status = target
                    order.updated_by = None
                    order.save(update_fields=['status', 'updated_at', 'updated_by'])
                    submission.proforma_status_applied = True
                    submission.save(update_fields=['proforma_status_applied'])
                    SupplierOrderChangeLog.objects.create(supplier_order=order, field_name='status_id',
                        old_value=str(old_status), new_value=str(target.pk), changed_by=None,
                        external_source=True, external_kind='supplier')
                if amount_changed:
                    old_amount = order.amount_cny
                    if order.payment_requests.filter(completed_at__isnull=False).exists() or order.deposit_entries.exists():
                        submission.paid_amount_before = old_amount
                        submission.amount_changed_after_payment = True
                        submission.save(update_fields=['paid_amount_before', 'amount_changed_after_payment'])
                    order.amount_cny = submission.amount_cny
                    order.updated_by = None
                    order.save(update_fields=['amount_cny', 'updated_at', 'updated_by'])
                    SupplierOrderChangeLog.objects.create(supplier_order=order, field_name='amount_cny',
                        old_value=str(old_amount) if old_amount is not None else '',
                        new_value=str(order.amount_cny), changed_by=None, external_source=True)
                if added_tracks:
                    old_date = order.shipment_date
                    old_track = order.track_number
                    order.track_number = ' '.join([*tracking_numbers(old_track), *added_tracks])
                    date_manually_changed = order.history.filter(
                        field_name='shipment_date', external_source=False, changed_by__isnull=False,
                    ).exists()
                    order.shipment_date = old_date if date_manually_changed else old_date or submission.shipment_date
                    submission.track_applied = True
                    submission.save(update_fields=['shipment_date', 'track_applied'])
                    order.updated_by = None
                    order.save(update_fields=['track_number', 'shipment_date', 'updated_at', 'updated_by'])
                    for field, old, new in [('track_number', old_track, order.track_number), ('shipment_date', old_date, order.shipment_date)]:
                        if old != new:
                            SupplierOrderChangeLog.objects.create(supplier_order=order, field_name=field,
                                old_value=str(old or ''), new_value=str(new or ''), changed_by=None, external_source=True)
                if values.get('is_fully_shipped') is True and (added_tracks or completion_changed) and order.status.code in {'in_production', 'awaiting_shipment'}:
                    shipped = SupplierOrderStatus.objects.filter(company=order.company, code='shipped').first()
                    if shipped is None:
                        raise ValidationError({'detail': 'The shipped status is not configured. Contact the manager.'})
                    old_status = order.status_id
                    order.status = shipped
                    order.updated_by = None
                    order.save(update_fields=['status', 'updated_at', 'updated_by'])
                    submission.shipment_status_applied = True
                    submission.save(update_fields=['shipment_status_applied'])
                    SupplierOrderChangeLog.objects.create(supplier_order=order, field_name='status_id',
                        old_value=str(old_status), new_value=str(shipped.pk), changed_by=None,
                        external_source=True, external_kind='supplier')
                    from warehouse.services import sync_supplier_order
                    sync_supplier_order(order)
                SupplierOrderChangeLog.objects.create(supplier_order=order, field_name='supplier_submission',
                    old_value='', new_value=str(submission.pk), changed_by=None, external_source=True)
                notify_procurement(submission)
        except Exception:
            if stored and stored.private_file:
                stored.private_file.delete(save=False)
            raise
        return Response({'received': True}, status=201)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response['Cache-Control'] = 'no-store, private'
        response['Referrer-Policy'] = 'no-referrer'
        response['X-Content-Type-Options'] = 'nosniff'
        return response


class SupplierLinkManagementView(APIView):
    permission_classes = [IsAuthenticated]

    def order(self, request, pk, lock=False):
        if not all(user_has_permission(request.user, code) for code in ('orders.supplier.view', 'orders.supplier.manage')):
            raise PermissionDenied()
        orders = SupplierOrder.objects.filter(company=request.user.company).select_related('status')
        if lock:
            orders = orders.select_for_update(of=('self',))
        return get_object_or_404(orders, pk=pk)

    def get(self, request, pk):
        order = self.order(request, pk)
        return Response({'active': not order_is_closed(order) and order.supplier_links.filter(revoked_at__isnull=True).exists(),
                         'closed': order_is_closed(order)})

    @transaction.atomic
    def post(self, request, pk):
        order = self.order(request, pk, lock=True)
        if order_is_closed(order):
            raise ValidationError({'detail': 'External access is closed for this order status.'})
        previous_id = order.supplier_links.filter(revoked_at__isnull=True).values_list('pk', flat=True).first()
        link = reusable_supplier_link(order, request.user, replace=request.data.get('replace') is True)
        token = token_for_link(link)
        # Fragment stays in the browser; it is not part of HTTP URLs/referrers/access logs.
        response = Response({'fragment': f'token={token}'}, status=200 if link.pk == previous_id else 201)
        response['Cache-Control'] = 'no-store, private'
        return response

    @transaction.atomic
    def delete(self, request, pk):
        order = self.order(request, pk, lock=True)
        order.supplier_links.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())
        return Response(status=204)


class SupplierSubmissionsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not user_has_permission(request.user, 'orders.supplier.view'):
            raise PermissionDenied()
        order = get_object_or_404(SupplierOrder, company=request.user.company, pk=pk)
        items = []
        for item in SupplierSubmission.objects.filter(link__order=order).select_related('attachment')[:100]:
            row = {'id': item.pk, 'created_at': item.created_at, 'track_number': item.track_number,
                   'shipment_date': item.shipment_date, 'track_applied': item.track_applied,
                   'is_fully_shipped': item.is_fully_shipped, 'shipment_status_applied': item.shipment_status_applied,
                   'proforma_status_applied': item.proforma_status_applied,
                   'file_name': item.attachment.original_name if item.attachment else ''}
            if user_has_permission(request.user, 'pricing.purchase.view'):
                row['amount_cny'] = item.amount_cny
            items.append(row)
        return Response(items)


class SupplierAttachmentDownloadView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk, attachment_id):
        if not user_has_permission(request.user, 'orders.supplier.view'):
            raise PermissionDenied()
        attachment = get_object_or_404(SupplierOrderAttachment, pk=attachment_id, order_id=pk,
                                       order__company=request.user.company, source__in=['supplier', 'payment', 'manager_proforma'])
        if not can_view_procurement_files(request.user):
            raise PermissionDenied()
        if not attachment.private_file:
            raise NotFound()
        response = FileResponse(attachment.private_file.open('rb'), as_attachment=True,
                                filename=attachment.original_name, content_type='application/octet-stream')
        response['Cache-Control'] = 'no-store, private'
        response['X-Content-Type-Options'] = 'nosniff'
        return response


def can_view_procurement_files(user):
    return all(user_has_permission(user, code) for code in (
        'orders.supplier.view', 'orders.supplier.manage', 'pricing.purchase.view'))
