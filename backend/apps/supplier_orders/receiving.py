"""Restricted warehouse edits through the ordinary supplier order PATCH endpoint."""
from decimal import Decimal
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from users.access import user_has_permission
from warehouse.services import sync_supplier_order, sync_customer_order
from warehouse.stock_control import company_local_date, company_stock_settings
from .models import SupplierOrder, SupplierOrderChangeLog
from .serializers import SupplierOrderSerializer
from .supplier_portal import order_is_closed


class WarehouseItemInput(serializers.Serializer):
    id = serializers.IntegerField(min_value=1)
    defective_quantity = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0'))

    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) - {'id', 'defective_quantity'}:
            raise ValidationError('Only defective quantity can be changed in an order item.')
        return super().to_internal_value(data)


class WarehouseOrderInput(serializers.Serializer):
    status_id = serializers.IntegerField(min_value=1, required=False)
    delivery_date = serializers.DateField(required=False, allow_null=True)
    items = WarehouseItemInput(many=True, required=False, max_length=500)


@transaction.atomic
def update_receipt_fields(request, pk):
    if not all(user_has_permission(request.user, code) for code in ('orders.supplier.view', 'orders.supplier.receive')):
        raise PermissionDenied()
    if not isinstance(request.data, dict) or set(request.data) - {'status_id', 'delivery_date', 'items'}:
        raise PermissionDenied('Only receipt date, received status and defective quantities can be changed.')
    serializer = WarehouseOrderInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    order = get_object_or_404(SupplierOrder.objects.select_for_update(of=('self',)).select_related('status','company'),
                              pk=pk, company=request.user.company, is_sample=False)
    if order_is_closed(order) and order.status.code != 'received':
        raise ValidationError({'detail':'Cancelled or closed orders cannot be received.'})
    rows = list(order.items.select_for_update(of=('self',)).select_related('product').order_by('pk'))
    by_id = {row.pk:row for row in rows}
    supplied = {row['id']:row for row in data.get('items',[])}
    if len(supplied)!=len(data.get('items',[])) or not set(supplied)<=by_id.keys():
        raise ValidationError({'detail':'Selected order items are unavailable.'})
    for item_id, values in supplied.items():
        if values['defective_quantity']>by_id[item_id].quantity:
            raise ValidationError({'detail':'Defective quantity cannot exceed ordered quantity.'})
    target = order.status
    if data.get('status_id', order.status_id)!=order.status_id:
        target = order.company.supplier_order_statuses.filter(pk=data['status_id'],code='received',is_retired=False).first()
        if target is None:
            raise PermissionDenied('Warehouse staff can only change order status to Received.')
    delivery = data.get('delivery_date',order.delivery_date)
    if delivery and delivery>company_local_date(company_stock_settings(order.company)):
        raise ValidationError({'detail':'Receipt date cannot be in the future.'})
    if target.code=='received' and (not delivery or not rows):
        raise ValidationError({'detail':'Enter a receipt date and add order items before marking Received.'})
    item_changed=False
    for item_id, values in supplied.items():
        row=by_id[item_id]
        old=row.defective_quantity
        if old==values['defective_quantity']:
            continue
        row.defective_quantity=values['defective_quantity']
        row.save(update_fields=['defective_quantity'])
        item_changed=True
        SupplierOrderChangeLog.objects.create(supplier_order=order,field_name='item_defective_quantity',
            old_value=f'{row.product.sku}: {old}',new_value=f'{row.product.sku}: {row.defective_quantity}',changed_by=request.user)
    changes={'status_id':target.pk,'delivery_date':delivery,'has_defects':any(row.defective_quantity>0 for row in rows)}
    dirty=[]
    for field,value in changes.items():
        old=getattr(order,field)
        if old==value:
            continue
        setattr(order,field,value); dirty.append(field)
        SupplierOrderChangeLog.objects.create(supplier_order=order,field_name=field,
            old_value=str(old) if old is not None else '',new_value=str(value) if value is not None else '',changed_by=request.user)
    if dirty or item_changed:
        order.updated_by=request.user
        order.save(update_fields=[*dirty,'updated_by','updated_at'])
        sync_supplier_order(order,request.user)
        if order.customer_order_id:
            sync_customer_order(order.customer_order,request.user)
    return Response(SupplierOrderSerializer(order,context={'request':request}).data)
