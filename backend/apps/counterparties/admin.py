from django.contrib import admin

from core.company_admin import DateRange, DirectoryStatus, StatusFilter, TenantAdmin
from .models import Counterparty, CounterpartyStatus


@admin.register(Counterparty)
class CounterpartyAdmin(TenantAdmin):
    list_display = ('name', 'type', 'is_supplier', 'is_customer', 'unique_code', 'status', 'phone', 'email')
    search_fields = ('name', 'type', 'unique_code', 'address', 'qr_code_image', 'company__name', 'phone', 'email')
    list_filter = ('type', 'is_supplier', 'is_customer', StatusFilter, DateRange)
    list_select_related = ('company', 'status')


admin.site.register(CounterpartyStatus, DirectoryStatus)
