from django.contrib import admin

from core.company_admin import TenantAdmin, link, text_filter
from core.local_admin import label
from .models import CompanySettings, Product, ProductCategory, Unit


@admin.register(Product)
class ProductAdmin(TenantAdmin):
    list_display = ('name', 'sku', 'category', 'vendor', 'quantity', 'purchase_price', 'sale_price')
    search_fields = ('name', 'sku', 'company__name', 'category__name', 'supplier__name')
    list_filter = ('is_archived', 'is_stock_item',
                   text_filter('category_name', 'category__name__icontains', 'Категория', 'Category'),
                   text_filter('unit_name', 'unit__name__icontains', 'Единица', 'Unit'),
                   text_filter('vendor_name', 'supplier__name__icontains', 'Поставщик', 'Supplier'))
    list_select_related = ('company', 'category', 'supplier', 'unit')
    readonly_fields = ('vendor',)

    @admin.display(description=label('Поставщик', 'Supplier'))
    def vendor(self, obj):
        return link(obj.supplier, obj.company_id)


@admin.register(CompanySettings)
class CompanySettingsAdmin(TenantAdmin):
    list_display = ('cny_to_local_rate', 'usd_to_local_rate', 'internal_logistics_pct', 'margin_pct')
    search_fields = ('company__name',)


admin.site.register(ProductCategory, TenantAdmin)
admin.site.register(Unit, TenantAdmin)
