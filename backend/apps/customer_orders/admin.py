from django.contrib import admin

from core.company_admin import Address, DirectoryStatus, Lines, Orders, link
from core.local_admin import label
from .models import ShippingAddress, CustomerOrder, CustomerOrderItem, CustomerOrderStatus


admin.site.register(CustomerOrderStatus, DirectoryStatus)
admin.site.register(ShippingAddress, Address)


class OrderLines(Lines):
    model = CustomerOrderItem
    fields = readonly_fields = ('item', 'quantity', 'unit', 'unit_sale_price', 'discount_pct', 'comment')


@admin.register(CustomerOrder)
class CustomerOrderAdmin(Orders):
    inlines = (OrderLines,)
    list_display = ('order_number', 'buyer', 'status', 'created_at')
    readonly_fields = (*Orders.readonly_fields, 'purchases')

    @admin.display(description=label('Заказы поставщикам', 'Supplier orders'))
    def purchases(self, obj):
        from django.utils.html import format_html_join
        orders = obj.supplier_orders.filter(company_id=obj.company_id).select_related('supplier')
        return format_html_join(', ', '{}', ((link(row, obj.company_id),) for row in orders))
