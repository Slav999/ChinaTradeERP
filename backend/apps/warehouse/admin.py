from django.contrib import admin
from django.db.models import F, OuterRef, Subquery
from django.utils.html import format_html

from core.company_admin import DateRange, dates, TenantAdmin, link, route
from core.local_admin import label, tr
from customer_orders.models import CustomerOrder
from supplier_orders.models import SupplierOrder
from .models import WarehouseStock, StockMovement


class Availability(admin.SimpleListFilter):
    title = label('Наличие', 'Availability')
    parameter_name = 'available'

    def lookups(self, request, model_admin):
        return [('yes', tr('В наличии', 'Available')), ('no', tr('Нет', 'Unavailable'))]

    def queryset(self, request, queryset):
        if self.value() == 'yes':
            return queryset.filter(quantity_on_hand__gt=F('quantity_reserved'))
        if self.value() == 'no':
            return queryset.filter(quantity_on_hand__lte=F('quantity_reserved'))
        return queryset


class StockAdmin(TenantAdmin):
    search_fields = ('product__name', 'product__sku', 'company__name')
    list_select_related = ('company', 'product')
    readonly_fields = ('item',)

    @admin.display(description=label('Товар', 'Product'))
    def item(self, obj):
        return link(obj.product, obj.company_id)


@admin.register(WarehouseStock)
class WarehouseStockAdmin(StockAdmin):
    list_display = ('id', 'item', 'quantity_on_hand', 'quantity_reserved', 'available',
                    'quantity_defective', 'quantity_expected', 'updated_at')
    list_filter = (Availability, dates('updated_at'))

    @admin.display(description=label('Доступно', 'Available'))
    def available(self, obj):
        return obj.quantity_available


@admin.register(StockMovement)
class StockMovementAdmin(StockAdmin):
    list_display = ('id', 'item', 'movement_type', 'quantity', 'source_type', 'origin', 'created_at')
    list_filter = ('movement_type', 'source_type', DateRange)
    search_fields = (*StockAdmin.search_fields, 'source_key')
    readonly_fields = ('item', 'origin')
    sources = {'supplier_order': SupplierOrder, 'customer_order': CustomerOrder}

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(**{
            key + '_number': Subquery(model.objects.filter(
                company_id=OuterRef('company_id'), pk=OuterRef('source_id')).values('order_number')[:1])
            for key, model in self.sources.items()})

    @admin.display(description=label('Источник', 'Source'))
    def origin(self, obj):
        model = self.sources.get(obj.source_type)
        number = getattr(obj, obj.source_type + '_number', None) if model else None
        if not number:
            return obj.source_id or '—'
        return format_html('<a href="{}">{} №{}</a>', route(model, obj.company_id, obj.source_id),
                           model._meta.verbose_name, number)
