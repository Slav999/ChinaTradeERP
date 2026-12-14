from core.order_analytics import analytics_response
from core.order_reports import build_order_report
from rest_framework.permissions import IsAuthenticated
from rest_framework import serializers, viewsets, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.decorators import action
from rest_framework.response import Response
from core.views import BaseAuditViewSet, ChangeLogHistoryMixin
from .models import (SupplierOrder, SupplierOrderStatus, SupplierOrderChangeLog, SupplierOrderAttachment,
                     SupplierOrderItem)
from .serializers import (
    SupplierOrderSerializer,
    SupplierOrderListSerializer,
    SupplierOrderStatusSerializer,
    SupplierOrderChangeLogSerializer,
    SupplierOrderItemSerializer,
    SupplierOrderAttachmentSerializer
)
from core.pagination import StandardResultsSetPagination
from core.order_documents import build_supplier_order_pdf
from django.conf import settings
from django.core.mail import EmailMultiAlternatives as EmailMessage
from html import escape
from .supplier_portal import supplier_form_url
from rest_framework import status
from django.db.models import Q
from django.utils import timezone
from django.http import FileResponse
from django.db import transaction
from customer_orders.services.create_supplier_orders import build_supplier_order_related_documents
from customer_orders.services.planned_receipt import sync_customer_planned_receipt
from warehouse.services import sync_customer_order, sync_supplier_order
from users.access import user_has_permission


def _require_permission(user, code):
    if not user_has_permission(user, code):
        raise PermissionDenied('You do not have permission to perform this action.')


class SupplierOrderViewSet(BaseAuditViewSet, ChangeLogHistoryMixin):
    queryset = SupplierOrder.objects.all()
    serializer_class = SupplierOrderSerializer
    pagination_class = StandardResultsSetPagination
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        warehouse_edit = self.action == 'partial_update' and user_has_permission(request.user, 'orders.supplier.receive')
        code = 'orders.supplier.view' if request.method in ('GET', 'HEAD', 'OPTIONS') or warehouse_edit else 'orders.supplier.manage'
        _require_permission(request.user, code)

    def partial_update(self, request, *args, **kwargs):
        if not user_has_permission(request.user, 'orders.supplier.manage'):
            from .receiving import update_receipt_fields
            return update_receipt_fields(request, kwargs['pk'])
        return super().partial_update(request, *args, **kwargs)

    @action(detail=False, methods=['get'], url_path='purchase-defaults')
    def purchase_defaults(self, request):
        _require_permission(request.user, 'orders.supplier.manage')
        _require_permission(request.user, 'pricing.purchase.view')
        _require_permission(request.user, 'pricing.purchase.manage')
        from products.models import CompanySettings
        settings = CompanySettings.objects.filter(company=request.user.company).first()
        rate = settings.cny_to_local_rate if settings else 1
        if rate <= 0:
            raise ValidationError({'detail': 'Set a positive CNY exchange rate in company settings.'})
        response = Response({'currency_code': request.user.company.base_currency_code, 'cny_to_local_rate': str(rate)})
        response['Cache-Control'] = 'private, no-store'
        return response

    def get_queryset(self):
        user_company = self.request.user.company
        queryset = SupplierOrder.objects.filter(
            company=user_company
        ).select_related(
            'supplier', 'customer', 'status__company', 'company', 'customer_order', 'responsible'
        )

        # Partition lists and exports; detail endpoints keep working for both kinds.
        if self.action in ('list', 'export'):
            is_sample = self.request.query_params.get('is_sample', '').lower() in ('true', '1')
            queryset = queryset.filter(is_sample=is_sample)
        trip_name = self.request.query_params.get('trip_name', '').strip()
        if trip_name:
            queryset = queryset.filter(trip_name__icontains=trip_name)

        search = self.request.query_params.get('search', '').strip()
        supplier_id = self.request.query_params.get('supplier')
        supplier_query = self.request.query_params.get('supplier_query', '').strip()
        customer_id = self.request.query_params.get('customer')
        customer_query = self.request.query_params.get('customer_query', '').strip()
        status_id = self.request.query_params.get('status')

        if self.action in ('list','export') and self.request.query_params.get('planned_receipt_date'):
            date = serializers.DateField().run_validation(self.request.query_params['planned_receipt_date'])
            queryset = queryset.filter(planned_receipt_date=date)

        if self.action in ('list','export'):
            start = self.request.query_params.get('planned_receipt_from')
            end = self.request.query_params.get('planned_receipt_to')
            start = serializers.DateField().run_validation(start) if start else None
            end = serializers.DateField().run_validation(end) if end else None
            if start and end and start > end:
                raise ValidationError({'planned_receipt_to':'End date must not be earlier than start date.'})
            if start: queryset = queryset.filter(planned_receipt_date__gte=start)
            if end: queryset = queryset.filter(planned_receipt_date__lte=end)

        if search:
            queryset = queryset.filter(
                Q(trip_name__icontains=search) |
                Q(order_number__icontains=search) |
                Q(supplier__name__icontains=search) |
                Q(customer__name__icontains=search) |
                Q(track_number__icontains=search) |
                Q(shipping_code__icontains=search) |
                Q(items__product__sku__icontains=search)
            ).distinct()
        if supplier_id:
            queryset = queryset.filter(supplier_id=supplier_id)
        if supplier_query:
            queryset = queryset.filter(supplier__name__icontains=supplier_query)
        if customer_id:
            queryset = queryset.filter(customer_id=customer_id)
        if customer_query:
            queryset = queryset.filter(customer__name__icontains=customer_query)
        if status_id:
            queryset = queryset.filter(status_id=status_id)

        if self.action in ('list', 'export'):
            can_price = user_has_permission(self.request.user, 'pricing.purchase.view')
            prepaid = self.request.query_params.get('prepaid_balance') == '1'
            if prepaid and not can_price:
                raise PermissionDenied()
            if can_price:
                from .list_payments import with_payment_balance
                queryset = with_payment_balance(queryset)
                if prepaid:
                    queryset = queryset.filter(has_received_prepayment=True, balance_to_pay_cny__gt=0).exclude(status__code='cancelled')
        return queryset

    @action(detail=False, methods=['get'], url_path='analytics')
    def analytics(self, request):
        _require_permission(request.user, 'reports.financial.view')
        return analytics_response(request, SupplierOrder, 'supplier')

    @action(detail=False, methods=['get'], url_path='export')
    def export(self, request):
        orders = self.filter_queryset(self.get_queryset())
        buffer = build_order_report(
            orders,
            request.query_params,
            request.user.company,
            'supplier',
            include_financial=user_has_permission(request.user, 'pricing.purchase.view'),
        )

        return FileResponse(
            buffer,
            as_attachment=True,
            filename='supplier_orders.xlsx',
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )

    @action(detail=True, methods=['delete'], url_path=r'attachments/(?P<att_id>[^/.]+)')
    def delete_attachment(self, request, pk=None, att_id=None):
        order = self.get_object()
        try:
            att = order.attachments.get(pk=att_id)
        except SupplierOrderAttachment.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if att.source == 'payment':
            _require_permission(request.user, 'pricing.purchase.manage')
            if att.payment_receipts.exclude(email_status='sent').exists() or att.additional_payment_receipts.exclude(email_status='sent').exists():
                return Response({'detail': 'Send the payment email before deleting its receipt.'}, status=400)
        filename = att.original_name or att.file.name
        private_file = att.private_file
        att.delete()
        if private_file:
            private_file.delete(save=False)
        # логируем удаление
        SupplierOrderChangeLog.objects.create(
            supplier_order=order,
            field_name='attachment',
            old_value=filename,
            new_value='',
            changed_by=request.user,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'])
    def send(self, request, pk=None):
        _require_permission(request.user, 'pricing.purchase.manage')
        order = self.get_object()
        if not order.items.exists():
            return Response(
                {'detail': 'Add at least one position before sending the order.'},
                status=status.HTTP_400_BAD_REQUEST,
            )


        # Validate the recipient before creating a public upload capability.
        supplier_email = getattr(order.supplier, 'email', None)
        if not supplier_email:
            return Response(
                {"detail": "У поставщика не задан email."},
                status=status.HTTP_400_BAD_REQUEST
            )

        upload_url = supplier_form_url(order, request.user)
        pdf_data = build_supplier_order_pdf(order, supplier_url=upload_url)
        subject = f"Order #{order.order_number} from {request.user.company.name}"
        body = (
            f'Order #{order.order_number} is attached. Please upload the proforma and amount using the link below; '
            'add tracking and shipment date when shipped. Thank you!\n'
            '订单见附件。请通过下方链接上传形式发票并填写金额，发货后填写快递单号和发货日期。谢谢！\n\n'
            f'{upload_url}\n'
        )
        email = EmailMessage(
            subject=subject,
            body=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[supplier_email],
            reply_to=[order.company.work_email] if order.company.work_email else None,
        )
        html_body = escape(body).replace(escape(upload_url),
            f'<a href="{escape(upload_url, quote=True)}">Upload documents / 上传资料</a>').replace('\n', '<br>\n')
        email.attach_alternative(f'<html><body>{html_body}</body></html>', 'text/html')
        email.attach(f"order_{order.id}.pdf", pdf_data, "application/pdf")
        email.send(fail_silently=False)

        order.sent_at = timezone.now()
        order.updated_by = request.user
        order.save(update_fields=['sent_at', 'updated_by', 'updated_at'])

        return Response(
            {"status": "sent", "sent_at": order.sent_at},
            status=status.HTTP_200_OK
        )

    @action(detail=True, methods=['get'], url_path='related-documents')
    def related_documents(self, request, pk=None):
        order = self.get_object()
        return Response(build_supplier_order_related_documents(
            order,
            include_customer_financial=user_has_permission(request.user, 'pricing.sale.view'),
            include_supplier_financial=user_has_permission(request.user, 'pricing.purchase.view'),
        ))

    def get_serializer_class(self):
        if self.action == 'history':
            return SupplierOrderChangeLogSerializer
        if self.action == 'list':
            return SupplierOrderListSerializer
        return super().get_serializer_class()

    def perform_create(self, serializer):
        order = serializer.save(
            company=self.request.user.company,
            created_by=self.request.user,
            updated_by=self.request.user,
        )
        sync_supplier_order(order, self.request.user)
        if order.customer_order_id:
            sync_customer_order(order.customer_order, self.request.user)
            sync_customer_planned_receipt(order.customer_order_id, order.company_id, self.request.user)

    @transaction.atomic
    def perform_update(self, serializer):
        obj = self.get_queryset().select_for_update(of=('self',)).get(pk=serializer.instance.pk)
        serializer.instance = obj
        serializer.validate(serializer.validated_data)
        order = serializer.save(updated_by=self.request.user)
        from .deposits import clear_unsettled_payment_dates
        clear_unsettled_payment_dates(order, self.request.user)
        self.log_changes(obj, order)
        sync_supplier_order(order, self.request.user)
        if order.customer_order_id:
            sync_customer_order(order.customer_order, self.request.user)
            sync_customer_planned_receipt(order.customer_order_id, order.company_id, self.request.user)

    @transaction.atomic
    def perform_destroy(self, instance):
        if instance.deposit_entries.exists():
            raise ValidationError({'detail': 'Order has deposit history. Cancel it instead of deleting.'})
        customer_order = instance.customer_order
        deleted_id = instance.pk
        instance.delete()
        # Stock movements keep a generic source ID; Django clears the deleted instance's PK.
        instance.pk = deleted_id
        sync_supplier_order(instance, self.request.user)
        if customer_order:
            sync_customer_order(customer_order, self.request.user)
            sync_customer_planned_receipt(customer_order.pk, instance.company_id, self.request.user)


class SupplierOrderItemViewSet(viewsets.ModelViewSet):
    queryset = SupplierOrderItem.objects.all()
    serializer_class = SupplierOrderItemSerializer
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            _require_permission(request.user, 'orders.supplier.view')
            return
        _require_permission(request.user, 'orders.supplier.manage')
        if request.method in ('POST', 'PUT', 'PATCH'):
            _require_permission(request.user, 'pricing.purchase.manage')

    def get_queryset(self):
        user_company = self.request.user.company
        queryset = self.queryset.filter(
            order__company=user_company
        ).select_related('order', 'product', 'product__unit')

        order_id = self.request.query_params.get('order')
        if order_id:
            queryset = queryset.filter(order_id=order_id)
        return queryset

    def perform_create(self, serializer):
        item = serializer.save()
        sync_supplier_order(item.order, self.request.user)
        if item.order.customer_order_id:
            sync_customer_order(item.order.customer_order, self.request.user)

    def perform_update(self, serializer):
        old_price = serializer.instance.unit_price_cny
        item = serializer.save()
        if old_price != item.unit_price_cny:
            SupplierOrderChangeLog.objects.create(
                supplier_order=item.order,
                field_name='item_unit_price_cny',
                old_value=f'{item.product.sku}: {old_price}',
                new_value=f'{item.product.sku}: {item.unit_price_cny}',
                changed_by=self.request.user,
            )
        sync_supplier_order(item.order, self.request.user)
        if item.order.customer_order_id:
            sync_customer_order(item.order.customer_order, self.request.user)

    def perform_destroy(self, instance):
        order = instance.order
        customer_order = order.customer_order
        instance.delete()
        sync_supplier_order(order, self.request.user)
        if customer_order:
            sync_customer_order(customer_order, self.request.user)


class SupplierOrderStatusViewSet(viewsets.ModelViewSet):
    queryset = SupplierOrderStatus.objects.all()
    serializer_class = SupplierOrderStatusSerializer
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        _require_permission(request.user, 'orders.supplier.view')
        if request.method not in ('GET', 'HEAD', 'OPTIONS') and not request.user.is_company_admin:
            raise PermissionDenied('Only company admins can change statuses.')

    def get_queryset(self):
        statuses = SupplierOrderStatus.objects.filter(company=self.request.user.company)
        if self.action != 'list' or self.request.query_params.get('include_retired') != '1':
            statuses = statuses.filter(is_retired=False)
        return statuses.order_by('id')

    def perform_create(self, serializer):
        serializer.save(company=self.request.user.company)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if not request.user.is_company_admin:
            return Response({'detail': 'Only company admins can delete statuses.'}, status=status.HTTP_403_FORBIDDEN)
        if SupplierOrder.objects.filter(company=request.user.company, status=instance).exists():
            return Response({'detail': 'Status is used by supplier orders and cannot be deleted.'}, status=status.HTTP_400_BAD_REQUEST)
        return super().destroy(request, *args, **kwargs)
