from datetime import timedelta
from smtplib import SMTPException
from urllib.parse import urlsplit

from django import forms
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.utils.decorators import method_decorator
from django_countries import countries

from core.company_admin import card
from core.local_admin import label, tr
from core.models import Subscription, Tariff
from .company_setup import initialize_company
from .start_defaults import trial_config
from .models import Company, CustomUser, Invitation


def local_invites():
    return urlsplit(settings.FRONTEND_URL).hostname in ('localhost', '127.0.0.1', '::1')


class CompanyForm(forms.Form):
    name = forms.CharField(label=label('Название компании', 'Company name'), max_length=255)
    email = forms.EmailField(label=label('Почта владельца', 'Owner email'), max_length=254)
    country = forms.ChoiceField(label=label('Страна', 'Country'), choices=lambda: [('', '—'), *countries])
    language = forms.ChoiceField(label=label('Язык', 'Language'), choices=[('ru','Русский'),('en','English')])
    access_kind = forms.ChoiceField(label=label('Доступ', 'Access'), choices=[
        ('trial',label('Пробный','Trial')), ('paid',label('Платный','Paid')),
        ('free',label('Бесплатный бессрочный','Free indefinitely')),
        ('custom',label('Индивидуальный до даты','Custom end date'))])
    tariff = forms.ModelChoiceField(label=label('Тариф', 'Plan'), required=False,
                                    empty_label=label('Без тарифа','No plan'), queryset=Tariff.objects.order_by('name'))
    days = forms.IntegerField(label=label('Срок в днях','Trial days'), min_value=1,
                              max_value=3650, required=False, initial=30)
    until = forms.DateField(label=label('Доступ до включительно','Access through'), required=False,
                            widget=forms.DateInput(attrs={'type':'date'}, format='%Y-%m-%d'),
                            input_formats=['%Y-%m-%d'])

    def clean_name(self):
        name = self.cleaned_data['name']
        if Company.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError(tr('Компания уже есть.', 'Company already exists.'))
        return name

    def clean_email(self):
        email = self.cleaned_data['email'].lower()
        if CustomUser.objects.filter(email__iexact=email, is_active=False).exists():
            raise forms.ValidationError(tr('Аккаунт отключён.', 'Account disabled.'))
        return email

    def clean(self):
        data = super().clean()
        today = timezone.localdate()
        kind, tariff = data.get('access_kind'), data.get('tariff')
        if kind == 'paid':
            if not tariff or tariff.amount <= 0:
                self.add_error('tariff',tr('Выберите платный тариф.', 'Choose a paid plan.'))
            else:
                data['until'] = today + timedelta(days=tariff.days-1)
        elif kind == 'custom':
            if not data.get('until') or data['until'] < today:
                self.add_error('until',tr('Выберите сегодня или позже.', 'Choose today or later.'))
        elif kind == 'trial':
            if data.get('days'):
                data['until'] = today + timedelta(days=data['days']-1)
            else:
                self.add_error('days',tr('Укажите срок.', 'Enter trial length.'))
        elif kind == 'free':
            data['until'] = None
        return data


class DeliveryFailed(Exception):
    pass


def deliver(invitation, company):
    token = Invitation.build_token()
    invitation.status = Invitation.STATUS_PENDING
    invitation.expires_at = timezone.now() + timedelta(days=Invitation.VALIDITY_DAYS)
    invitation.set_token(token)
    invitation.save()
    url = settings.FRONTEND_URL.rstrip('/') + '/accept-invite?token=' + token
    if company.language_code == 'ru':
        title = 'Приглашение владельца компании'
        body = (f'Вас пригласили стать владельцем компании «{company.name}».\n'
                f'Перейдите по ссылке и задайте пароль или войдите в свой аккаунт. '
                f'Ссылка действует {Invitation.VALIDITY_DAYS} дня.\n\n{url}')
    else:
        title = 'Company owner invitation'
        body = (f'You are invited to own {company.name}.\nSet your password or sign in. '
                f'The link expires in {Invitation.VALIDITY_DAYS} days.\n\n{url}')
    try:
        if send_mail(title, body, settings.DEFAULT_FROM_EMAIL, [invitation.email]) != 1:
            raise DeliveryFailed
    except (SMTPException, OSError, RuntimeError) as exc:
        raise DeliveryFailed from exc


class Provisioning:
    change_list_template = 'admin/companies.html'

    def get_urls(self):
        wrap = self.admin_site.admin_view
        return [
            path('create/', wrap(self.create_company), name='create_company'),
            path('<int:pk>/resend-owner/', wrap(self.resend), name='resend_owner'),
        ] + super().get_urls()

    def create_company(self, request):
        if not request.user.is_superuser:
            raise PermissionDenied
        form = CompanyForm(request.POST if request.method=='POST' else None,
                           initial={'days':trial_config()['manual_days']})
        if form.is_valid():
            data = form.cleaned_data
            kind = data['access_kind']
            tariff = data['tariff']
            try:
                with transaction.atomic():
                    company, roles = initialize_company(data['name'], data['country'], data['language'])
                    invitation = Invitation.objects.create(company=company, email=data['email'],
                        access_role=roles['Company admin'], role='admin')
                    Subscription.objects.create(company=company, tariff=tariff, access_kind=kind,
                        owner_invitation=invitation, trial=kind=='trial', until=data['until'],
                        enforce_expiry=kind!='free', suspend_links=kind!='free',
                        plan=tariff.name if tariff else dict(Subscription.ACCESS)[kind])
                    self.log_addition(request, company, tr('Приглашение владельца', 'Owner invitation'))
                    deliver(invitation, company)
            except DeliveryFailed:
                form.add_error(None,tr('Письмо не отправлено. Компания не создана. Проверьте почту сервера.',
                                       'Delivery failed. Company was not created. Check mail settings.'))
            except IntegrityError:
                form.add_error(None,tr('Не удалось создать компанию. Проверьте данные.', 'Check company details.'))
            else:
                messages.success(request, tr('Компания создана. Приглашение отправлено.', 'Company created. Invitation sent.'))
                return redirect(card(company.pk))
        return TemplateResponse(request, 'admin/create_company.html', {
            **self.admin_site.each_context(request), 'local_invites':local_invites(), 'form':form, 'title':tr('Создать компанию','Create company')})

    @method_decorator(require_POST)
    def resend(self, request, pk):
        if not request.user.is_superuser:
            raise PermissionDenied
        try:
            with transaction.atomic():
                invite = get_object_or_404(Invitation.objects.select_for_update(of=('self',)),
                    owner_subscription__company_id=pk, company_id=pk, company__created_by=None,
                    status__in=['pending','expired'])
                deliver(invite, invite.company)
                self.log_change(request, invite.company, tr('Повторное приглашение','Invitation resent'))
        except DeliveryFailed:
            messages.error(request,tr('Письмо не отправлено.', 'Delivery failed.'))
        else:
            messages.success(request,tr('Новая ссылка отправлена.', 'New link sent.'))
        return redirect(card(pk))
