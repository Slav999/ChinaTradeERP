from .company_admin import dates, TenantAdmin, CompanyFilter, SuperuserOnly, text_filter
import uuid
from .event_catalog import GROUPS, CATEGORIES, VIEWS
from django import forms
from django.contrib import admin, messages
from django.contrib.admin.models import LogEntry
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, F, Q, Exists, OuterRef
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html
from .help import image_response, encode_screenshot
from .local_admin import tr, label
from .models import Tariff, Renewal, Assistance, ImportBatch
from rest_framework.exceptions import ValidationError
from hashlib import sha256
from .models import (SupportMessage, SupportScreenshot, SupportNote, SupportThread, KnowledgeArticle, ArticleRevision, Subscription,
                     PlatformEvent, AppSession)


class SupportMessageAdmin(admin.ModelAdmin):
    list_display = ['company', 'author', 'is_reply', 'preview', 'created_at']
    list_filter = ['is_reply', CompanyFilter]
    search_fields = ['body', 'company__name']
    fields = ['company', 'body', 'author', 'is_reply', 'created_at']
    readonly_fields = ['author', 'is_reply', 'created_at']

    @admin.display(description='Message')
    def preview(self, obj):
        return obj.body[:100]

    def has_module_permission(self, request):
        # Keep the raw model out of navigation. Operators use company-bound threads.
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        obj.author = request.user
        obj.is_reply = True
        obj.request_id = uuid.uuid4()
        super().save_model(request, obj, form, change)

        SupportThread.objects.update_or_create(company=obj.company, defaults={'state': 'waiting'})


@admin.register(SupportMessage)
class MessageArchive(SupportMessageAdmin):
    # Only the company-bound dialog may send a reply.
    def has_add_permission(self, request):
        return False


class ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class InboxFilter(admin.SimpleListFilter):
    title = label('Очередь', 'Queue')
    parameter_name = 'inbox'

    def lookups(self, request, model_admin):
        return [('mine',tr('Мои','Mine')), ('free',tr('Без оператора','Unassigned')),
                ('unread',tr('Непрочитанные','Unread'))]

    def queryset(self, request, queryset):
        if self.value() == 'mine':
            return queryset.filter(assigned=request.user)
        if self.value() == 'free':
            return queryset.filter(assigned=None)
        if self.value() == 'unread':
            return queryset.filter(pending__gt=0)
        return queryset


@admin.register(SupportThread)
class ThreadAdmin(ReadOnly):
    change_list_template = 'admin/support_queue.html'
    list_display = ['dialog', 'state', 'unread', 'assigned', 'updated']
    list_display_links = None
    search_fields = ['company__name']
    list_filter = ['state', InboxFilter, dates('updated'), text_filter('agent', 'assigned__username__icontains', 'Оператор','Operator')]
    ordering = ['-updated']

    def has_module_permission(self, request):
        return request.user.has_perm('core.answer_support')

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('company', 'assigned').annotate(
            pending=Count('company__supportmessage', filter=Q(
                company__supportmessage__is_reply=False, company__supportmessage__automatic=False,
                company__supportmessage__id__gt=F('last_read'))))

    @admin.display(description=label('Не прочитано','Unread'), ordering='pending')
    def unread(self, obj):
        return obj.pending

    @admin.display(description=label('Компания','Company'))
    def dialog(self, obj):
        return format_html('<a href="{}">{}</a>', reverse('admin:support_dialog', args=[obj.pk]), obj.company.name)

    def get_urls(self):
        return [path('<int:pk>/live/', self.admin_site.admin_view(self.live), name='support_live'),
                path('latest/', self.admin_site.admin_view(self.latest), name='support_latest'),
                path('<int:pk>/image/<int:mid>/', self.admin_site.admin_view(self.image),
                     name='support_image'),
                path('<int:pk>/dialog/', self.admin_site.admin_view(self.conversation),
                     name='support_dialog')] + super().get_urls()

    def live(self, request, pk):
        if not self.has_view_permission(request):
            raise PermissionDenied
        thread = get_object_or_404(SupportThread, pk=pk)
        cursor = request.GET.get('after', '')
        if not cursor.isdecimal() or len(cursor)>18:
            return JsonResponse({},status=400)
        rows = SupportMessage.objects.filter(company=thread.company,automatic=False,pk__gt=int(cursor)).annotate(
            has_image=Exists(SupportScreenshot.objects.filter(message_id=OuterRef('pk')))).order_by('pk')[:100]
        from .templatetags.platform_stats import translated
        return JsonResponse({'state':translated(thread.get_state_display()), 'rows':[
            {'id':m.pk,'body':m.body,'reply':m.is_reply,'closed':m.closed_request,
             'time':timezone.localtime(m.created_at).strftime('%d.%m %H:%M'),
             'image': reverse('admin:support_image', args=[pk,m.pk]) if m.has_image else ''} for m in rows]})

    def latest(self, request):
        if not self.has_view_permission(request):
            raise PermissionDenied
        msg = SupportMessage.objects.filter(automatic=False, is_reply=False).order_by('-pk').first()
        return JsonResponse({'latest': msg.pk if msg else 0})

    def image(self, request, pk, mid):
        if not self.has_view_permission(request):
            raise PermissionDenied
        item = get_object_or_404(SupportScreenshot, message_id=mid, message__company__supportthread__pk=pk)
        return image_response(item.image)

    @transaction.atomic
    def conversation(self, request, pk):
        if not self.has_view_permission(request):
            raise PermissionDenied
        threads = SupportThread.objects
        if request.method == 'POST':
            threads = threads.select_for_update()
        thread = get_object_or_404(threads, pk=pk)
        history = SupportMessage.objects.filter(company=thread.company, automatic=False).annotate(
            has_image=Exists(SupportScreenshot.objects.filter(message_id=OuterRef('pk'))))
        if request.method == 'POST':
            action = request.POST.get('action')
            seen = request.POST.get('seen', '')
            last = history.order_by('-pk').first()
            if str(last.pk if last else 0) != seen:
                messages.warning(request, 'Есть новые сообщения. Проверьте переписку перед ответом.')
            else:
                body = request.POST.get('note' if action == 'note' else 'body', '').strip()
                if action == 'reply' and 0 < len(body) <= 4000:
                    upload = request.FILES.get('screenshot')
                    try:
                        image = encode_screenshot(upload) if upload else None
                    except ValidationError:
                        messages.error(request, tr('Выберите PNG или JPEG до 3 МБ и 12 Мп.', 'Choose PNG/JPEG up to 3 MB and 12 MP.'))
                        return redirect(request.path)
                    reply = SupportMessage.objects.create(company=thread.company, body=body, author=request.user,
                                                          is_reply=True, request_id=uuid.uuid4())
                    if image:
                        SupportScreenshot.objects.create(message=reply, image=image, digest=sha256(image).hexdigest())
                    thread.state = 'waiting'
                    thread.assigned = request.user
                elif action == 'note' and 0 < len(body) <= 4000:
                    SupportNote.objects.create(thread=thread, author=request.user, body=body)
                elif action == 'take':
                    thread.assigned = request.user
                    thread.state = 'working'
                elif action == 'close':
                    # A company keeps one thread. Its first manual question after
                    # the previous closure identifies the current request.
                    previous = history.filter(closed_request__isnull=False).order_by('-pk').first()
                    question = history.filter(is_reply=False, pk__gt=previous.pk if previous else 0).order_by('pk').first()
                    if question and thread.state != 'closed':
                        SupportMessage.objects.create(
                            company=thread.company, is_reply=True, request_id=uuid.uuid4(),
                            closed_request=question.pk,
                            body=f'Обращение №{question.pk} закрыто. Если понадобится помощь, напишите сюда.',
                        )
                    thread.state = 'closed'
                elif action != 'read':
                    messages.error(request, 'Проверьте текст ответа.')
                    return redirect(request.path)
                thread.last_read = int(seen)
                thread.save()
                self.log_change(request, thread, action)
                return redirect(request.path)
        rows = list(history.select_related('author').order_by('-pk')[:100])
        seen = rows[0].pk if rows else 0
        before = request.GET.get('before', '')
        if before.isdecimal() and len(before) < 19:
            rows = list(history.filter(pk__lt=int(before)).select_related('author').order_by('-pk')[:100])
        tickets = []
        current = None
        for mid, sent, reply, closed in history.order_by('pk').values_list('pk','created_at','is_reply','closed_request').iterator():
            if closed:
                if current:
                    current['end'] = sent
                    current = None
            elif not reply and not current:
                current = {'number':mid,'start':sent}
                tickets.append(current)
            elif reply and current and 'minutes' not in current:
                current['minutes'] = round((sent-current['start']).total_seconds()/60, 1)
        from .plans import blocked
        sub = Subscription.objects.filter(company=thread.company).first()
        access_state = (tr('Без подписки','No subscription') if not sub else
                        tr('Приостановлен','Suspended') if blocked(sub) else tr('Активен','Active'))
        return TemplateResponse(request, 'admin/support_dialog.html', {
            'access_state': access_state,
            'tickets':tickets[::-1],
            **self.admin_site.each_context(request), 'title': thread.company.name, 'thread': thread,
            'rows': reversed(rows), 'seen': seen, 'older': rows[-1].pk if len(rows)==100 else None,
            'previous': bool(before), 'draft': request.POST.get('body', ''), 'note': request.POST.get('note', ''),
            'notes': thread.supportnote_set.select_related('author').order_by('-pk')[:25],
            'queue': self.get_queryset(request).exclude(state='closed').order_by('-updated')[:30],
            'responses': KnowledgeArticle.objects.filter(published__quick=True),
        })


@admin.register(KnowledgeArticle)
class ArticleAdmin(admin.ModelAdmin):
    @admin.display(description=label('История изменений','Versions'))
    def versions(self, obj):
        return format_html('<a href="{}?article__id__exact={}">{}</a>', reverse('admin:core_articlerevision_changelist'),obj.pk,tr('Версии статьи','Article history'))

    list_display = ['title', 'section', 'status', 'quick', 'updated']
    list_filter = ['section', 'quick']
    search_fields = ['title', 'title_en', 'keywords', 'body']
    actions = ['publish', 'withdraw']

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return ('slug', 'section','versions') if obj else ()

    @admin.display(description=label('Состояние','Status'))
    def status(self, obj):
        if not obj.published:
            return tr('Черновик','Draft')
        return tr('Опубликовано','Published') if obj.snapshot() == obj.published else tr('Есть изменения','Modified')

    def save_model(self, request, obj, form, change):
        if change:
            old = KnowledgeArticle.objects.select_for_update().get(pk=obj.pk)
            ArticleRevision.objects.create(article=obj, editor=request.user, content=old.snapshot())
            obj.published = old.published
        super().save_model(request, obj, form, change)

    @admin.action(description=label('Опубликовать сохранённую версию','Publish saved version'), permissions=['change'])
    @transaction.atomic
    def publish(self, request, queryset):
        for obj in queryset.select_for_update():
            if obj.quick and not (obj.short.strip() and obj.short_en.strip()):
                self.message_user(request, f'{obj}: заполните оба кратких ответа.', messages.ERROR)
                continue
            obj.published = obj.snapshot()
            obj.save(update_fields=['published'])
            self.log_change(request, obj, 'Публикация')

    @admin.action(description=label('Снять с публикации','Unpublish'), permissions=['change'])
    @transaction.atomic
    def withdraw(self, request, queryset):
        for obj in queryset.select_for_update():
            obj.published = {}
            obj.save(update_fields=['published'])
            self.log_change(request, obj, 'Снятие с публикации')


@admin.register(ArticleRevision)
class RevisionAdmin(ReadOnly):
    list_display = ['article', 'created', 'editor']
    actions = ['restore']
    search_fields = ['article__title']

    @admin.action(description=label('Вернуть одну версию в черновик','Restore one revision as draft'), permissions=['restore'])
    @transaction.atomic
    def restore(self, request, queryset):
        if not self.has_restore_permission(request) or queryset.count() != 1:
            self.message_user(request, 'Выберите одну версию.', messages.ERROR)
            return
        version = queryset.get()
        obj = KnowledgeArticle.objects.select_for_update().get(pk=version.article_id)
        ArticleRevision.objects.create(article=obj, editor=request.user, content=obj.snapshot())
        for key in obj.CONTENT:
            setattr(obj, key, version.content[key])
        obj.save()
        self.log_change(request, obj, f'Восстановлена версия {version.pk}')

    def has_restore_permission(self, request):
        return request.user.has_perm('core.change_knowledgearticle')


class PeriodFilter(admin.SimpleListFilter):
    title = label('Срок','Period')
    parameter_name = 'period'

    def lookups(self, request, model_admin):
        return [('past',tr('Просрочено','Expired')),('soon',tr('Ближайшие 7 дней','Next seven days'))]

    def queryset(self, request, queryset):
        from datetime import timedelta
        today = timezone.localdate()
        if self.value()=='past':
            return queryset.filter(until__lt=today)
        if self.value()=='soon':
            return queryset.filter(until__range=(today,today+timedelta(days=7)))
        return queryset


@admin.register(Tariff)
class TariffAdmin(SuperuserOnly, admin.ModelAdmin):
    list_display = ('name','amount','currency','days','products','seats')


@admin.register(Renewal)
class RenewalAdmin(SuperuserOnly, ReadOnly):
    list_display = ('subscription','created','amount','currency','until','reference')
    list_select_related = ('subscription__company',)
    list_filter = (dates('created'), 'currency')
    search_fields = ('subscription__company__name','reference')
    ordering = ('-created',)


@admin.register(ImportBatch)
class ImportAdmin(TenantAdmin):
    search_fields = ('company__name','actor__email','kind')
    list_select_related = ('company','actor')
    list_filter = ('kind',dates('created'))
    exclude = ('references',)

    list_display = ('created','actor','kind','count')


@admin.register(Assistance)
class AssistanceAdmin(ReadOnly):
    list_filter = (CompanyFilter, dates('created'))
    list_select_related = ('company','specialist','owner')
    list_display = ('company','specialist','owner','reason','created','approved','expires','ended','access')
    search_fields = ['company__name']

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm('core.diagnose_company')

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs if request.user.is_superuser else qs.filter(specialist=request.user)

    change_list_template = 'admin/assistance_list.html'

    @admin.display(description=label('Просмотр','View'))
    def access(self, obj):
        if obj.approved and not obj.ended and obj.expires>timezone.now():
            return format_html('<a href="{}">{}</a>',reverse('diagnostic',args=[obj.pk]),tr('Открыть','Open'))
        return '—'


class PlanForm(forms.ModelForm):
    class Meta:
        model = Subscription
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['plan'].required = False
        self.fields['access_kind'].help_text = tr(
            'Для выбранного типа пробный режим и отключение по дате задаются автоматически. Пустое поле сохраняет ручной режим.',
            'A selected type controls trial and expiry automatically. Leave blank for manual settings.')

    def clean(self):
        data = super().clean()
        kind = data.get('access_kind')
        if kind:
            data['trial'] = kind == 'trial'
            if kind == 'free':
                data['until'] = None
                data['enforce_expiry'] = False
            else:
                data['enforce_expiry'] = True
                if not data.get('until'):
                    self.add_error('until', tr('Укажите дату окончания.', 'Enter an end date.'))
            if kind == 'paid' and (not data.get('tariff') or data['tariff'].amount <= 0):
                self.add_error('tariff',tr('Выберите платный тариф.', 'Select a paid plan.'))
            if not data.get('tariff'):
                data['plan'] = dict(Subscription.ACCESS)[kind]
        if data.get('tariff'):
            data['plan'] = data['tariff'].name
        elif not data.get('plan'):
            self.add_error('plan', label('Выберите тариф или укажите название.', 'Choose a tariff or enter a name.'))
        return data


@admin.register(Subscription)
class PlanAdmin(SuperuserOnly, admin.ModelAdmin):
    form = PlanForm
    list_display = ['company', 'plan', 'access_kind', 'trial', 'until', 'status', 'updated']
    list_filter = [CompanyFilter, PeriodFilter,'suspended', 'access_kind', 'trial', 'plan']
    search_fields = ['company__name']
    autocomplete_fields = ['company']

    def get_readonly_fields(self, request, obj=None):
        return ('company',) if obj else ()

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description=label('Состояние','Status'))
    def status(self, obj):
        from .plans import blocked
        if blocked(obj):
            return tr('Приостановлено','Suspended')
        if obj.enforce_expiry and obj.until and obj.until < timezone.localdate():
            return tr('Льготный период','Grace period')
        return tr('Срок истёк','Expired') if obj.until and obj.until < timezone.localdate() else tr('Действует','Active')


class SessionState(admin.SimpleListFilter):
    title = 'Доступ'
    parameter_name = 'active_session'

    def lookups(self, request, model_admin):
        return [('yes', 'Активные'), ('no', 'Завершённые')]

    def queryset(self, request, queryset):
        active = Q(revoked=False, expires__gt=timezone.now())
        if self.value() == 'yes':
            return queryset.filter(active)
        if self.value() == 'no':
            return queryset.exclude(active)
        return queryset


@admin.register(AppSession)
class SessionAdmin(SuperuserOnly, ReadOnly):
    list_display = ['user', 'started', 'expires', 'revoked']
    search_fields = ['user__username', 'user__email']
    list_filter = [SessionState, 'revoked']
    ordering = ['-started']
    actions = ['revoke']

    def has_revoke_permission(self, request):
        return request.user.has_perm('core.revoke_session')

    @admin.action(description=label('Завершить выбранные сеансы','Revoke selected sessions'), permissions=['revoke'])
    @transaction.atomic
    def revoke(self, request, queryset):
        for session in queryset.filter(revoked=False).select_for_update():
            session.revoked = True
            session.save(update_fields=['revoked'])
            self.log_change(request, session, 'Завершение сеанса')


class RecentFilter(admin.SimpleListFilter):
    title = label('Время','Time')
    parameter_name = 'recent'

    def lookups(self, request, model_admin):
        return [('day',tr('За сутки','Last day'))]

    def queryset(self, request, queryset):
        from datetime import timedelta
        if self.value()=='day':
            return queryset.filter(created__gte=timezone.now()-timedelta(days=1))


class EventCategory(admin.SimpleListFilter):
    title = label('Категория', 'Category')
    parameter_name = 'category'

    def lookups(self, request, model_admin):
        return [('attention',tr('Требуют внимания','Needs attention')), ('all',tr('Все','All')),
                *((key,tr(row[0],row[1])) for key,row in GROUPS.items()),
                ('backups',tr('Резервные копии','Backups')), ('checks',tr('Технические проверки','Health checks'))]

    def choices(self, cl):
        for key, title in self.lookup_choices:
            yield {'selected':self.current == key, 'display':title,
                   'query_string':cl.get_query_string({'category':key}, ['kind'])}

    def queryset(self, request, queryset):
        specific = any(k in request.GET for k in ('kind','kind__exact','q'))
        self.current = self.value() or ('all' if specific else 'attention')
        if self.current in VIEWS:
            return queryset.filter(kind__in=VIEWS[self.current])
        return queryset


@admin.register(PlatformEvent)
class EventsAdmin(ReadOnly):
    change_list_template = "admin/system_events.html"
    list_display = ['created', 'category', 'event_name', 'actor', 'description']
    list_filter = [EventCategory, RecentFilter, dates('created'), 'kind']
    list_select_related = ('actor',)
    list_per_page = 50
    search_fields = ('detail', 'actor__email', 'kind')
    ordering = ['-created', '-pk']

    @admin.display(description=label('Категория','Category'))
    def category(self, obj):
        row = GROUPS.get(CATEGORIES.get(obj.kind))
        return tr(*row[:2]) if row else tr('Прочее','Other')

    @admin.display(description=label('Событие','Event'))
    def event_name(self, obj):
        row = GROUPS.get(CATEGORIES.get(obj.kind))
        return tr(obj.kind, row[3][obj.kind]) if row else obj.kind

    @admin.display(description=label('Подробности','Details'))
    def description(self, obj):
        if obj.kind == 'Ошибка проверки':
            names = {'smtp':tr('Почтовое соединение','Mail connection'),
                     'disk':tr('Мало места на диске','Low disk space'),
                     'backup':tr('Нет свежей копии','Backup overdue'),
                     'server':tr('Ошибки сервера','Server errors')}
            return ', '.join(names.get(k,k) for k in obj.detail.split(', '))
        if obj.kind == 'Размер файлов' and obj.detail.isdigit():
            return f'{int(obj.detail)/1048576:.1f} ' + tr('МБ','MB')
        if obj.kind in ('Админка','Доступ запрещён'):
            parts = obj.detail.split()
            if len(parts) >= 3:
                method = tr('Открытие','View') if parts[0]=='GET' else tr('Отправка формы','Form submission')
                return f'{method} · {" ".join(parts[1:-1])} · HTTP {parts[-1]}'
        if CATEGORIES.get(obj.kind) == 'access':
            return obj.detail.replace('company=',tr('Компания №','Company #')).replace(' request=',tr(' · Запрос №',' · Request #'))
        return obj.detail or '—'


@admin.register(LogEntry)
class AuditAdmin(SuperuserOnly, ReadOnly):
    list_display = ['action_time', 'user', 'content_type', 'object_repr', 'action_flag']
    list_filter = ['action_flag', 'content_type']
    search_fields = ['object_repr', 'user__username']


admin.site.index_template = 'admin/platform_index.html'
admin.site.site_header = 'ChinaTradeERP · Управление платформой'
admin.site.index_title = label('Обзор','Overview')

from . import defaults_admin  # noqa: F401,E402 - register the platform template editor
