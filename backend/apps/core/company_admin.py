"""Company-specific read-only routes for platform superusers."""
import os
from datetime import date, datetime, time, timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import admin
from django.contrib.admin.views.main import ChangeList
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import path, reverse
from django.utils.html import format_html
from django.utils import timezone

from users.models import Company
from .local_admin import label, tr


def route(model, company_id, pk=None):
    key = model._meta.label_lower.replace('.', '_')
    if pk is None:
        return reverse('admin:' + key + '_company', args=[company_id])
    return reverse('admin:' + key + '_company_detail', args=[company_id, pk])


def card(pk):
    return reverse('admin:users_company_change', args=[pk])


def link(obj, company_id):
    if not obj or obj.company_id != company_id:
        return '—'
    return format_html('<a href="{}">{}</a>', route(type(obj), company_id, obj.pk), obj)


class TextFilter(admin.SimpleListFilter):
    template = 'admin/tenant_filter.html'

    def lookups(self, request, model_admin):
        return ()

    def has_output(self):
        return True

    def choices(self, cl):
        yield {'params': [(k, v) for k, values in cl.filter_params.items()
                          for v in values if k not in (self.parameter_name, 'p')]}

    def queryset(self, request, queryset):
        term = (self.value() or '').strip()
        return queryset.filter(**{self.lookup: term}) if term else queryset


def text_filter(key, lookup, ru, en):
    return type(key.title() + 'Filter', (TextFilter,), {
        'parameter_name': key, 'lookup': lookup, 'title': label(ru, en)})


CompanyFilter = text_filter('organization', 'company__name__icontains', 'Компания', 'Company')
StatusFilter = text_filter('stage', 'status__name__icontains', 'Статус', 'Status')


class CompanyStatus(admin.SimpleListFilter):
    title = label('Статус', 'Status')
    parameter_name = 'stage_id'

    def lookups(self, request, model_admin):
        model = model_admin.model._meta.get_field('status').related_model
        return model.objects.filter(company=request.tenant).order_by('name').values_list('pk', 'name')

    def queryset(self, request, queryset):
        if self.value():
            if self.value() not in {str(pk) for pk, _ in self.lookup_choices}:
                return queryset.none()
            return queryset.filter(status_id=self.value())
        return queryset


class DateRange(admin.SimpleListFilter):
    title = label('Период', 'Period')
    template = 'admin/tenant_dates.html'
    parameter_name = 'period_days'
    field = 'created_at'

    def __init__(self, request, params, model, model_admin):
        super().__init__(request, params, model, model_admin)
        for key in ('since', 'through'):
            if key in params:
                self.used_parameters[key] = params.pop(key)[-1]

    def lookups(self, request, model_admin):
        return [('1', tr('Сегодня', 'Today')), ('7', tr('7 дней', '7 days')), ('30', tr('30 дней','30 days'))]

    def choices(self, cl):
        remove = [self.parameter_name, 'since', 'through']
        yield {'params': [(k, v) for k, values in cl.filter_params.items()
                          for v in values if k not in remove],
               'reset': cl.get_query_string(remove=remove),
               'links': [(cl.get_query_string({self.parameter_name: n}, remove), title, self.value() == n)
                         for n, title in self.lookup_choices]}

    def queryset(self, request, queryset):
        if self.value() in ('1', '7', '30'):
            today = timezone.localdate()
            self.used_parameters.update(since=(today-timedelta(days=int(self.value())-1)).isoformat(),
                                        through=today.isoformat())
        for key, suffix in [('since','gte'), ('through','lt')]:
            value = self.used_parameters.get(key)
            if value:
                try:
                    bound = date.fromisoformat(value)
                except ValueError:
                    return queryset.none()
                if not 2 <= bound.year <= 9998:
                    return queryset.none()
                if key == 'through':
                    bound += timedelta(days=1)
                stamp = datetime.combine(bound, time.min)
                if settings.USE_TZ:
                    stamp = timezone.make_aware(stamp)
                queryset = queryset.filter(**{self.field+'__'+suffix: stamp})
        return queryset


def dates(field):
    return type('PeriodFilter', (DateRange,), {'field':field})


class CompanyList(ChangeList):
    def url_for_result(self, result):
        url = route(type(result), result.company_id, result.pk)
        params = self.get_query_string({'p': self.page_num} if self.page_num > 1 else {})
        return url + '?' + urlencode({'_changelist_filters': params.lstrip('?')})


class SuperuserOnly:
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser and super().has_change_permission(request, obj)

    def has_add_permission(self, request):
        return request.user.is_superuser and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser and super().has_delete_permission(request, obj)


def diagnostic_mode():
    return os.getenv('ERP_ADMIN_DIAGNOSTICS') == '1'


class DiagnosticOnly:
    def has_module_permission(self, request):
        return request.user.is_superuser and diagnostic_mode()

    def changelist_view(self, request, extra_context=None):
        if not hasattr(request, 'tenant') and not self.has_module_permission(request):
            raise PermissionDenied
        return super().changelist_view(request, extra_context)


class TenantAdmin(DiagnosticOnly, SuperuserOnly, admin.ModelAdmin):
    list_per_page = 40
    show_full_result_count = False
    list_select_related = ('company',)
    change_list_template = 'admin/tenant_list.html'
    change_form_template = 'admin/tenant_detail.html'
    list_display = ('name',)
    search_fields = ('name', 'company__name')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def change_view(self, request, object_id, form_url='', extra_context=None):
        if not hasattr(request, 'tenant') and not diagnostic_mode():
            if not self.has_view_permission(request) or request.method != 'GET':
                raise PermissionDenied
            obj = self.get_object(request, object_id)
            if not obj or not obj.company_id:
                raise PermissionDenied
            return redirect(route(self.model, obj.company_id, obj.pk))
        return super().change_view(request, object_id, form_url, extra_context)

    def get_urls(self):
        key = self.opts.label_lower.replace('.', '_')
        return [
            path('company/<int:cid>/', self.admin_site.admin_view(self.scoped), name=key+'_company'),
            path('company/<int:cid>/<int:pk>/', self.admin_site.admin_view(self.scoped), name=key+'_company_detail'),
        ] + super().get_urls()

    def scoped(self, request, cid, pk=None):
        if not self.has_view_permission(request):
            raise PermissionDenied
        request.tenant = get_object_or_404(Company, pk=cid)
        base = route(self.model, cid)
        context = {'tenant': request.tenant, 'tenant_card': card(cid), 'tenant_list': base}
        if pk is None:
            return self.changelist_view(request, extra_context=context)
        if request.GET.get('_changelist_filters'):
            context['tenant_list'] += '?' + request.GET['_changelist_filters']
        return self.change_view(request, str(pk), extra_context=context)

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related(*self.list_select_related)
        if hasattr(request, 'tenant'):
            qs = qs.filter(company=request.tenant)
        return qs

    def get_changelist(self, request, **kwargs):
        return CompanyList if hasattr(request, 'tenant') else ChangeList

    def get_list_filter(self, request):
        filters = tuple(super().get_list_filter(request))
        if not hasattr(request, 'tenant'):
            return (CompanyFilter, *filters)
        return tuple(CompanyStatus if f is StatusFilter else f for f in filters)

    def get_list_display(self, request):
        fields = super().get_list_display(request)
        return fields if hasattr(request, 'tenant') else (*fields, 'company_card')

    @admin.display(description=label('Компания', 'Company'), ordering='company__name')
    def company_card(self, obj):
        return format_html('<a href="{}">{}</a>', card(obj.company_id), obj.company) if obj.company_id else '—'

    def get_readonly_fields(self, request, obj=None):
        return (*self.readonly_fields, 'company_card')


class DirectoryStatus(TenantAdmin):
    list_display = ('name', 'color', 'is_system')
    list_filter = ('is_system',)


class Address(TenantAdmin):
    list_display = ('default_shipping_address',)
    search_fields = ('default_shipping_address', 'company__name')


class Lines(admin.TabularInline):
    extra = 0
    can_delete = False
    verbose_name_plural = label('Позиции заказа', 'Order lines')

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('product', 'order')

    @admin.display(description=label('Товар', 'Product'))
    def item(self, obj):
        return link(obj.product, obj.order.company_id)


class Orders(TenantAdmin):
    search_fields = ('order_number', 'company__name', 'customer__name', 'status__name',
                     'items__product__sku', 'items__product__name')
    list_select_related = ('company', 'customer', 'status')
    list_filter = (StatusFilter, DateRange)
    readonly_fields = ('buyer',)

    @admin.display(description=label('Покупатель', 'Customer'))
    def buyer(self, obj):
        return link(obj.customer, obj.company_id)
