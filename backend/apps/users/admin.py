from django.db.models import Count, Exists, OuterRef, F, Q, Subquery
from core.company_admin import DiagnosticOnly, DateRange, dates, CompanyFilter, SuperuserOnly, TenantAdmin, text_filter
from core.plans import blocked
from core.admin import ReadOnly
from .company_sections import sections
from .provisioning import Provisioning
from django.contrib import admin, messages
from django.utils.html import format_html_join
from django.db import transaction
from django.utils import timezone
from core.local_admin import label, tr
from core.models import AppSession, Assistance, PlatformEvent
from django.contrib.admin.models import LogEntry
from django.urls import reverse
from django.utils.html import format_html
from chat.models import Attachment
from django.db.models import Sum
from core.models import Subscription, SupportThread
from products.models import Product
from customer_orders.models import CustomerOrder
from supplier_orders.models import SupplierOrder
from django.contrib.auth.admin import UserAdmin
from .models import AccessPermission, AccessRole, Company, CompanyMembership, CustomUser, Department, Invitation


@admin.register(Company)
class CompanyAdmin(Provisioning, SuperuserOnly, ReadOnly):
    list_select_related = ('created_by', 'subscription')
    list_filter = (DateRange, 'business_country', 'base_currency_code')
    list_per_page = 40
    show_full_result_count = False

    @admin.display(description=label('Владелец', 'Owner'))
    def owner_email(self, obj):
        return obj.created_by.email if obj.created_by_id else '—'

    @admin.display(description=label('Подписка', 'Subscription'))
    def plan_state(self, obj):
        sub = getattr(obj, 'subscription', None)
        if not sub:
            return '—'
        if blocked(sub):
            return tr('Приостановлена', 'Suspended')
        if sub.until and sub.until < timezone.localdate():
            return tr('Льготный период', 'Grace period') if sub.enforce_expiry else tr('Срок истёк', 'Expired')
        return tr('Пробная', 'Trial') if sub.trial else tr('Активна', 'Active')

    change_form_template = 'admin/company_card.html'

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('subscription__tariff','subscription__owner_invitation', 'created_by')

    def render_change_form(self, request, context, add=False, change=False, form_url='', obj=None):
        if obj and self.has_view_permission(request, obj):
            sub = getattr(obj, 'subscription', None)
            context.update(
                plan=sub, plan_state=self.plan_state(obj), sections=sections(obj),
                staff_count=obj.memberships.filter(status='active').count(),
                product_count=Product.objects.filter(company=obj).count(),
                access_rows=Assistance.objects.filter(company=obj).select_related('specialist').order_by('-pk')[:20],
                activity=AppSession.objects.filter(user__company=obj).order_by('-started').first(),
                dialog=SupportThread.objects.filter(company=obj).first(),
            )
            if sub:
                context['history'] = LogEntry.objects.filter(
                    content_type__app_label='core', content_type__model='subscription',
                    object_id=str(sub.pk)).select_related('user').order_by('-pk')[:20]
                context['renewals'] = sub.renewal_set.order_by('-pk')[:20]
        return super().render_change_form(request, context, add, change, form_url, obj)

    list_display = ('name', 'owner_email', 'business_country', 'base_currency_code', 'plan_state', 'work_email', 'phone', 'created_at')
    readonly_fields = ('created_at', 'summary', 'created_by')

    @admin.display(description=label('Статистика', 'Statistics'))
    def summary(self, obj):
        sales = CustomerOrder.objects.filter(company=obj).count()
        purchases = SupplierOrder.objects.filter(company=obj).count()
        size = Attachment.objects.filter(message__conversation__company=obj, purged_at=None).aggregate(n=Sum('size'))['n'] or 0
        return tr(f'Продажи {sales} · Закупки {purchases} · Файлы чата {size/1048576:.1f} МБ',
                  f'Sales {sales} · Purchases {purchases} · Chat files {size/1048576:.1f} MB')

    search_fields = ('name', 'created_by__email', 'created_by__first_name', 'created_by__last_name', 'work_email', 'phone', 'address', 'china_warehouse_address')


class OwnerFilter(admin.SimpleListFilter):
    title = label('Владелец компании', 'Company owner')
    parameter_name = 'owner'

    def lookups(self, request, model_admin):
        return [('yes', tr('Да','Yes')), ('no', tr('Нет','No'))]

    def queryset(self, request, queryset):
        if self.value() in ('yes', 'no'):
            field = 'owns_company' if queryset.model is CustomUser else 'owner_flag'
            return queryset.filter(**{field: self.value() == 'yes'})
        return queryset


@admin.register(CustomUser)
class PlatformUserAdmin(SuperuserOnly, UserAdmin):
    list_display = ('email','first_name','last_name','company','membership_count','role','owns','current_admin','is_email_verified','is_active','last_session')
    list_filter = (CompanyFilter, OwnerFilter, 'is_company_admin','is_active','is_email_verified','is_staff','role',dates('date_joined'))
    search_fields = ('email','username','company__name','first_name','last_name')
    readonly_fields = ('relationships','session_links','is_email_verified')
    actions = ('end_sessions','disable_accounts','enable_accounts','send_reset')
    add_fieldsets = ((None, {'fields':('email','username','password1','password2')}),)

    def get_queryset(self, request):
        sessions = AppSession.objects.filter(user_id=OuterRef('pk')).order_by('-started')
        return super().get_queryset(request).select_related('company').annotate(
            recent=Subquery(sessions.values('started')[:1]),
            owns_company=Exists(Company.objects.filter(created_by_id=OuterRef('pk'))),
            membership_count_db=Count('company_memberships', distinct=True,
                                      filter=Q(company_memberships__status='active')))

    @admin.display(description=label('Компаний', 'Companies'), ordering='membership_count_db')
    def membership_count(self, obj):
        return obj.membership_count_db

    @admin.display(description=label('Владелец компании', 'Company owner'), boolean=True)
    def owns(self, obj):
        return obj.owns_company

    @admin.display(description=label('Админ текущей компании', 'Current company admin'), boolean=True)
    def current_admin(self, obj):
        return obj.is_company_admin

    @admin.display(description=label('Последний вход в ERP','Last ERP login'), ordering='recent')
    def last_session(self,obj):
        return obj.recent

    def get_fieldsets(self, request, obj=None):
        groups = super().get_fieldsets(request,obj)
        if not obj:
            return groups
        return ((tr('Доступ в приложение','Application access'),
                 {'fields':('is_email_verified','relationships','session_links')}), *groups)

    @admin.display(description=label('Компании и роли','Companies and roles'))
    def relationships(self,obj):
        return format_html_join('', '<p><a href="{}">{}</a> · {} · {} · <a href="{}">{}</a></p>', (
            (reverse('admin:users_company_change',args=[m.company_id]),m.company.name,
             (tr('Владелец','Owner') if m.company.created_by_id == obj.pk else
              tr('Администратор','Administrator') if m.is_company_admin else m.access_role or m.get_role_display()),m.get_status_display(),
             reverse('admin:core_supportthread_changelist')+'?company__id__exact='+str(m.company_id),tr('Поддержка','Support'))
            for m in obj.company_memberships.select_related('company','access_role')))

    @admin.display(description=label('Сеансы','Sessions'))
    def session_links(self,obj):
        return format_html('<a href="{}?user__id__exact={}">{}</a>',reverse('admin:core_appsession_changelist'),
                           obj.pk,tr('Показать сеансы','Show sessions'))

    def has_manage_accounts_permission(self,request):
        return request.user.is_superuser

    def clients(self,queryset):
        return queryset.filter(is_staff=False,is_superuser=False)

    @admin.action(description=label('Завершить сеансы ERP','End ERP sessions'),permissions=['manage_accounts'])
    @transaction.atomic
    def end_sessions(self,request,queryset):
        for user in self.clients(queryset):
            AppSession.objects.filter(user=user,revoked=False).update(revoked=True)
            self.log_change(request,user,'Завершены сеансы ERP')

    @admin.action(description=label('Приостановить аккаунты клиентов','Disable client accounts'),permissions=['manage_accounts'])
    @transaction.atomic
    def disable_accounts(self,request,queryset):
        self.end_sessions(request,queryset)
        for user in self.clients(queryset):
            user.is_active=False
            user.save(update_fields=['is_active'])
            self.log_change(request,user,'Аккаунт приостановлен')

    @admin.action(description=label('Включить аккаунты клиентов','Enable client accounts'),permissions=['manage_accounts'])
    def enable_accounts(self,request,queryset):
        for user in self.clients(queryset):
            user.is_active=True
            user.save(update_fields=['is_active'])
            self.log_change(request,user,'Аккаунт включён')

    @admin.action(description=label('Отправить код восстановления одному клиенту','Send one customer a password reset code'),permissions=['manage_accounts'])
    @transaction.atomic
    def send_reset(self,request,queryset):
        from .views import generate_numeric_code, hash_code
        from django.core.mail import send_mail
        from django.conf import settings
        from datetime import timedelta
        if queryset.count()!=1:
            return self.message_user(request,tr('Выберите одного клиента','Select one client'),messages.ERROR)
        target=self.clients(queryset).filter(is_active=True,is_email_verified=True).first()
        if not target or (target.reset_code_expires_at and target.reset_code_expires_at>timezone.now()):
            return self.message_user(request,tr('Отправка недоступна или код ещё действует','Unavailable or an active code exists'),messages.WARNING)
        code=generate_numeric_code()
        target.reset_code=hash_code(code)
        target.reset_code_expires_at=timezone.now()+timedelta(minutes=15)
        target.save(update_fields=['reset_code','reset_code_expires_at'])
        if not send_mail('ChinaTradeERP',f'Код восстановления / Reset code: {code}',settings.DEFAULT_FROM_EMAIL,[target.email]):
            transaction.set_rollback(True)
            return self.message_user(request,tr('Не отправлено','Not sent'),messages.ERROR)
        self.log_change(request,target,'Отправлен код восстановления')
        self.message_user(request,tr('Код отправлен','Code sent'))


@admin.register(CompanyMembership)
class MembershipAdmin(TenantAdmin):
    list_display = ('id', 'person', 'owner', 'is_company_admin', 'role', 'access_role', 'department_name', 'status')
    list_select_related = ('company', 'user', 'department', 'access_role')
    search_fields = ('company__name', 'user__email', 'user__first_name', 'user__last_name')
    list_filter = (OwnerFilter, 'is_company_admin', 'role', 'status',
                   text_filter('access_name','access_role__name__icontains','Роль доступа','Access role'))

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(owner_flag=Q(company__created_by_id__isnull=False, company__created_by_id=F('user_id')))

    @admin.display(description=label('Сотрудник','Employee'))
    def person(self, obj):
        return format_html('<a href="{}">{}</a>', reverse('admin:users_customuser_change', args=[obj.user_id]), obj.user.email)

    @admin.display(description=label('Отдел','Department'))
    def department_name(self, obj):
        return obj.department.name if obj.department_id else '—'

    @admin.display(description=label('Владелец','Owner'), boolean=True)
    def owner(self, obj):
        return obj.company.created_by_id == obj.user_id


@admin.register(Department)
class DepartmentAdmin(TenantAdmin):
    list_display = ('name', 'employees', 'is_archived')
    list_filter = ('is_archived',)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            active_count=Count('memberships', filter=Q(memberships__status='active',
                                                       memberships__company_id=F('company_id'))))

    @admin.display(description=label('Сотрудники', 'Employees'), ordering='active_count')
    def employees(self, obj):
        return obj.active_count


@admin.register(Invitation)
class InvitationAdmin(TenantAdmin):
    list_display = ('email', 'role', 'status', 'expires_at')
    search_fields = ('email', 'company__name')
    list_filter = ('status', 'role', DateRange)
    exclude = ('token_hash',)


class PermissionAdmin(DiagnosticOnly, SuperuserOnly, ReadOnly):
    list_display = ('code', 'name')
    search_fields = ('code', 'name')


admin.site.register(AccessPermission, PermissionAdmin)
admin.site.register(AccessRole, TenantAdmin)
