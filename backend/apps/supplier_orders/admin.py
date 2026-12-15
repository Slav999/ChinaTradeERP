from django.contrib import admin

from core.company_admin import Address, DirectoryStatus, Lines, Orders, link
from core.local_admin import label
from .models import ShippingAddress, SupplierOrder, SupplierOrderItem, SupplierOrderStatus


admin.site.register(SupplierOrderStatus, DirectoryStatus)
admin.site.register(ShippingAddress, Address)


class OrderLines(Lines):
    model = SupplierOrderItem
    fields = readonly_fields = ('item', 'quantity', 'unit', 'unit_price_cny', 'defective_quantity', 'comment')


@admin.register(SupplierOrder)
class SupplierOrderAdmin(Orders):
    inlines = (OrderLines,)
    list_display = ('order_number', 'vendor', 'buyer', 'status', 'planned_receipt_date',
                    'shipment_date', 'china_exit_date', 'delivery_date', 'amount_cny')
    search_fields = (*Orders.search_fields, 'supplier__name')
    list_select_related = (*Orders.list_select_related, 'supplier', 'customer_order__customer')
    readonly_fields = (*Orders.readonly_fields, 'vendor', 'sale')

    @admin.display(description=label('Поставщик', 'Supplier'))
    def vendor(self, obj):
        return link(obj.supplier, obj.company_id)

    @admin.display(description=label('Заказ покупателя', 'Customer order'))
    def sale(self, obj):
        return link(obj.customer_order, obj.company_id)
