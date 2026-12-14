"""Platform templates. No write access to company records from this screen."""
from datetime import time
from decimal import Decimal

import pytz
from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse

from users.company_defaults import DEFAULT_TAX_RATE
from users.start_defaults import STATUS_ROWS, initial, status_rows
from .company_admin import SuperuserOnly
from .local_admin import label, tr
from .models import PlatformDefaults


SECTIONS = {
    'units': ('Единицы измерения','Units'),
    'categories': ('Категории товаров','Product categories'),
    'departments': ('Отделы','Departments'),
    'purchases': ('Статусы заказов поставщикам','Supplier order statuses'),
    'sales': ('Статусы заказов покупателей','Customer order statuses'),
    'partners': ('Статусы контрагентов','Partner statuses'),
    'pricing': ('Ценообразование','Pricing'),
    'stock': ('Контроль остатков','Stock control'),
    'trial': ('Пробный период','Trial period'),
}


def percent(ru, en, required=True):
    return forms.DecimalField(label=label(ru,en), min_value=0, max_value=Decimal('999.99'),
                              decimal_places=2, required=required)


class Unit(forms.Form):
    name = forms.CharField(label=label('Обозначение','Unit'), max_length=20)


class Category(forms.Form):
    name = forms.CharField(label=label('Название','Name'), max_length=100)
    margin_pct = percent('Наценка, %','Markup, %',False)


class Department(forms.Form):
    ru = forms.CharField(label=label('Название','Name'),max_length=150)
    en = forms.CharField(label=label('Перевод на английский','English translation'),max_length=150,required=False)


class Status(forms.Form):
    ru = forms.CharField(label=label('Название','Name'),max_length=100)
    en = forms.CharField(label=label('Перевод на английский','English translation'),max_length=100,required=False)
    color = forms.RegexField(label=label('Цвет','Color'),regex=r'^#[0-9a-fA-F]{6}$',
                             widget=forms.TextInput(attrs={'type':'color'}))


class Pricing(forms.Form):
    logistics_cost_per_kg_usd = forms.DecimalField(label=label('Доставка, USD/кг','Shipping, USD/kg'),
                                                   min_value=0, max_digits=10, decimal_places=2)
    internal_logistics_pct = percent('Внутренняя логистика, %','Internal logistics, %')
    retail_tax_pct = percent('Налог с продажи, %','Sales tax, %',False)
    acquiring_pct = percent('Эквайринг, %','Acquiring fee, %')
    packaging_pct = percent('Упаковка, %','Packaging, %')
    margin_pct = percent('Наценка, %','Markup, %')

    def clean(self):
        data = super().clean()
        tax = data.get('retail_tax_pct')
        if tax is None:
            tax = DEFAULT_TAX_RATE * 100
        if tax + data.get('acquiring_pct',0) >= 100:
            self.add_error('acquiring_pct',tr('Сумма налога и эквайринга должна быть меньше 100%.',
                                               'Tax and acquiring fees must total less than 100%.'))
        return data


class Stock(forms.Form):
    stock_delivery_lead_days = forms.IntegerField(label=label('Срок поставки, дней','Lead time, days'),
                                                  min_value=1,max_value=365)
    stock_consumption_history_days = forms.TypedChoiceField(label=label('История расхода, дней','Consumption history, days'),
                                                            coerce=int,choices=[(n,n) for n in (30,90,180)])
    stock_timezone = forms.ChoiceField(required=False, label=label('Часовой пояс','Time zone'),
        choices=[('',label('По стране компании','Company country'))]+[(tz,tz) for tz in pytz.common_timezones])
    stock_weekly_control_enabled = forms.BooleanField(label=label('Еженедельная проверка','Weekly control'),required=False)
    stock_notification_weekday = forms.TypedChoiceField(label=label('День уведомления','Notification day'),coerce=int,
        choices=[(i,label(ru,en)) for i,(ru,en) in enumerate(zip(
            'Понедельник Вторник Среда Четверг Пятница Суббота Воскресенье'.split(),
            'Monday Tuesday Wednesday Thursday Friday Saturday Sunday'.split()))])
    stock_notification_time = forms.TimeField(label=label('Время','Time'),
        widget=forms.TimeInput(format='%H:%M',attrs={'type':'time'}))


class Trial(forms.Form):
    public_days = forms.IntegerField(label=label('Самостоятельная регистрация, дней','Self-registration, days'),
                                     min_value=0,max_value=3650)
    manual_days = forms.IntegerField(label=label('Создание через админку, дней','Admin invitation, days'),
                                     min_value=1,max_value=3650)


FORMS = {'pricing': Pricing, 'stock': Stock, 'trial': Trial}
ROWS = {'categories':Category, 'units':Unit, 'departments':Department}


def serializable(data):
    return {k:str(v) if isinstance(v,(Decimal,time)) else v for k,v in data.items() if k!='DELETE'}


def validate_rows(fixed, rows):
    valid = rows.is_valid()
    for form in fixed:
        valid = form.is_valid() and valid
    if not valid:
        return None
    seen = set()
    result = []
    for form in [*fixed, *rows.forms]:
        if not form.cleaned_data or form.cleaned_data.get('DELETE'):
            continue
        data = serializable(form.cleaned_data)
        if hasattr(form,'system_code'):
            data['code'] = form.system_code
        names = {data[key].casefold() for key in ('name','ru','en') if data.get(key)}
        if seen & names:
            form.add_error(None,tr('Название уже используется.', 'Duplicate name.'))
            valid = False
        seen.update(names)
        result.append(data)
    return result if valid else None


@admin.register(PlatformDefaults)
class DefaultsAdmin(SuperuserOnly, admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        if not request.user.is_superuser:
            raise PermissionDenied
        section = request.GET.get('section','units')
        if section not in SECTIONS:
            raise Http404
        stored = PlatformDefaults.objects.filter(section=section).first()
        revision = stored.revision if stored else 0
        values = stored.data if stored else initial(section)
        post = request.POST if request.method=='POST' else None
        form = rows = None
        fixed = []
        payload = None
        if section in FORMS:
            form = FORMS[section](post,initial=values)
            if form.is_valid():
                payload = serializable(form.cleaned_data)
        else:
            if section in STATUS_ROWS:
                values = list(status_rows(section,{section:values}))
                for item in values:
                    if item.get('code'):
                        field = Status(post, initial=item, prefix=item['code'])
                        field.system_code = item['code']
                        fixed.append(field)
                values = [row for row in values if not row.get('code')]
            minimum = int(section in ('units','categories'))
            factory = forms.formset_factory(ROWS.get(section,Status),extra=0,can_delete=True,
                                            min_num=minimum,validate_min=True,max_num=100,validate_max=True)
            rows = factory(post,initial=values,prefix='rows')
            if post is not None:
                payload = validate_rows(fixed,rows)
        if post is not None and post.get('revision') != str(revision):
            messages.error(request,tr('Настройки изменились. Обновите страницу.', 'Settings changed. Reload this page.'))
            revision = post.get('revision','')
            payload = None
        if payload is not None:
            with transaction.atomic():
                if post.get('section') != section:
                    saved = False
                elif stored:
                    saved = PlatformDefaults.objects.filter(pk=stored.pk, revision=revision).update(
                        data=payload,revision=revision+1)
                else:
                    stored, saved = PlatformDefaults.objects.get_or_create(section=section, defaults={'data':payload})
                if saved:
                    self.log_change(request,stored,tr(*SECTIONS[section]))
                    messages.success(request,tr('Сохранено для новых компаний.', 'Saved for new companies.'))
                    return redirect(reverse('admin:core_platformdefaults_changelist')+'?section='+section)
            messages.error(request,tr('Настройки изменились. Обновите страницу.', 'Settings changed. Reload this page.'))
        return TemplateResponse(request,'admin/platform_defaults.html',{
            **self.admin_site.each_context(request), 'title':tr('Настройки платформы','Platform settings'),
            'section':section, 'revision':revision, 'form':form,'fixed':fixed,'rows':rows,
            'tabs':[(key,tr(*title)) for key,title in SECTIONS.items()],
            'heading':tr(*SECTIONS[section]),
        })
