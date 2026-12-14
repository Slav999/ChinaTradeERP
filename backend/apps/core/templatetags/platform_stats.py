from datetime import timedelta
from shutil import disk_usage

from django import template
from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from chat.models import Attachment
from users.models import CustomUser, Company
from supplier_orders.models import SupplierPaymentReceipt, SupplierDepositEmail
from core.models import Subscription, SupportThread, AppSession, PlatformEvent

register = template.Library()


@register.simple_tag
def platform_stats(user):
    stats = {}
    if user.has_perm('core.answer_support'):
        stats['Новые обращения'] = SupportThread.objects.filter(state='new').count()
        stats['В работе'] = SupportThread.objects.filter(state='working').count()
    if not user.is_superuser:
        return {translated(k):v for k,v in stats.items()}
    day = timezone.now() - timedelta(days=1)
    plans = Subscription.objects.exclude(suspended=True).exclude(until__lt=timezone.localdate())
    stats.update({
        'Компании': Company.objects.count(),
        'Действующие тарифы': plans.filter(trial=False).exclude(access_kind__in=['custom','free']).count(),
        'Бесплатный доступ': plans.filter(access_kind='free').count(),
        'Индивидуальный доступ': plans.filter(access_kind='custom').count(),
        'Пробный период': plans.filter(trial=True).count(),
        'Пользователи': CustomUser.objects.count(),
        'Вошли за сутки': AppSession.objects.filter(started__gte=day).values('user').distinct().count(),
        'Ошибки за сутки': PlatformEvent.objects.filter(kind='Ошибка сервера', created__gte=day).count(),
        'Неудачные входы за сутки': PlatformEvent.objects.filter(kind='Неудачный вход', created__gte=day).count(),
        'Файлы чатов, МБ': round((Attachment.objects.filter(purged_at=None).aggregate(s=Sum('size'))['s'] or 0)/1048576, 1),
        'Письма по оплатам и депозитам с ошибкой или без подтверждения': sum(
            model.objects.filter(email_status__in=['uncertain', 'failed']).count()
            for model in (SupplierPaymentReceipt, SupplierDepositEmail)),
    })
    from core.usage import usage, storage_summary
    stats.update(usage())
    stats['Файлы приложения, МБ · замер'] = storage_summary()
    try:
        stats['Свободно на диске приложения, ГБ'] = round(disk_usage(settings.BASE_DIR).free/1073741824, 1)
    except OSError:
        pass
    backup = PlatformEvent.objects.filter(kind='Резервная копия').order_by('-id').first()
    stats['Последняя копия'] = timezone.localtime(backup.created).strftime('%d.%m %H:%M') if backup else 'Нет данных'
    last = PlatformEvent.objects.filter(kind='Проверка сроков').order_by('-id').first()
    stats['Последняя проверка сроков'] = timezone.localtime(last.created).strftime('%d.%m %H:%M') if last else 'Нет данных'
    return {translated(k):translated(v) for k,v in stats.items()}


from core.local_admin import tr
from core.company_admin import diagnostic_mode

register.simple_tag(tr, name='choose')


@register.simple_tag
def platform_menu(app_list, user):
    groups = [
        ('Компании', 'Companies', 'Company'),
        ('Пользователи', 'Users', 'CustomUser'),
        ('Поддержка', 'Support', 'SupportThread'),
        ('База знаний', 'Knowledge base', 'KnowledgeArticle ArticleRevision'),
        ('Подписки', 'Subscriptions', 'Subscription Tariff Renewal'),
        ('Безопасность', 'Security', 'AppSession Assistance LogEntry Group TOTPDevice StaticDevice'),
        ('Настройки платформы', 'Platform settings', 'PlatformDefaults'),
        ('Состояние системы', 'System health', 'PlatformEvent'),
    ]
    names = {
        'PlatformDefaults': ('Для новых компаний','New company defaults'),
        'Company': ('Компании','Companies'), 'Subscription': ('Подписки','Subscriptions'),
        'Tariff': ('Тарифы','Plans'), 'Renewal': ('История оплат','Payment history'),
        'CustomUser': ('Пользователи','Users'), 'AppSession': ('Сеансы','Sessions'),
        'CompanyMembership': ('Сотрудники компаний','Memberships'), 'Invitation': ('Приглашения','Invitations'),
        'SupportThread': ('Обращения','Requests'), 'KnowledgeArticle': ('База знаний','Knowledge base'),
        'Assistance': ('Технический доступ','Technical access'), 'PlatformEvent': ('События','Events'),
        'ImportBatch': ('Импорт','Imports'), 'LogEntry': ('Журнал действий','Audit log'),
        'Group': ('Группы платформы','Staff groups'), 'AccessRole': ('Роли компаний','Company roles'),
        'AccessPermission': ('Права компаний','Company permissions'), 'Department': ('Отделы','Departments'),
        'Product': ('Товары','Products'), 'ProductCategory': ('Категории','Categories'),
        'CompanySettings': ('Ценообразование','Pricing'), 'Unit': ('Единицы измерения','Units'),
        'Counterparty': ('Контрагенты','Counterparties'), 'CounterpartyStatus': ('Статусы контрагентов','Counterparty statuses'),
        'SupplierOrder': ('Заказы поставщикам','Supplier orders'), 'CustomerOrder': ('Заказы покупателей','Customer orders'),
        'SupplierOrderStatus': ('Статусы закупок','Purchase statuses'), 'CustomerOrderStatus': ('Статусы продаж','Sales statuses'),
        'StockMovement': ('Движения склада','Movements'), 'WarehouseStock': ('Остатки','Stock'),
        'ArticleRevision': ('Версии статей','Article revisions'),
    }
    items = [dict(m) for app in app_list for m in app['models'] if m.get('admin_url')]
    for row in items:
        key = row['object_name']
        if key == 'Company' and user.is_superuser:
            from django.urls import reverse
            row['add_url'] = reverse('admin:create_company')
        if key == 'ArticleRevision' and 'KnowledgeArticle' in {m['object_name'] for m in items}:
            row['hidden'] = True
        if key in names:
            row['name'] = tr(*names[key])
        if key == 'ShippingAddress':
            row['name'] = (tr('Адреса закупок','Purchase addresses') if 'supplier_orders' in row['admin_url']
                           else tr('Адреса продаж','Sales addresses'))
    items = [m for m in items if not m.get("hidden")]
    result = []
    for ru, en, keys in groups:
        selected = [m for key in keys.split() for m in items if m['object_name']==key]
        if selected:
            result.append((tr(ru,en), selected, False))
            items = [m for m in items if m not in selected]
    if items and user.is_superuser and diagnostic_mode():
        result.append((tr('Диагностика всех компаний','Cross-company diagnostics'), items, True))
    return result


@register.simple_tag
def attention(user):
    from django.urls import reverse
    today = timezone.localdate()
    rows = []
    if user.has_perm('core.answer_support'):
        rows.append((tr('Новые обращения','New requests'),SupportThread.objects.filter(state='new').count(),
                     reverse('admin:core_supportthread_changelist')+'?state__exact=new'))
    if user.is_superuser:
        url = reverse('admin:core_subscription_changelist')
        for key, title, qs in [
            ('soon',tr('Истекают за 7 дней','Due in 7 days'),Subscription.objects.filter(until__range=(today,today+timedelta(days=7)))),
            ('past',tr('Истёк срок','Expired'),Subscription.objects.filter(until__lt=today))]:
            rows.append((title,qs.count(),url+'?period='+key))
        from urllib.parse import urlencode
        for kind,title in [('Ошибка сервера',tr('Ошибки','Errors')),('Подозрительные входы',tr('Подозрительные входы','Suspicious logins'))]:
            rows.append((title,PlatformEvent.objects.filter(kind=kind,created__gte=timezone.now()-timedelta(days=1)).count(),
                         reverse('admin:core_platformevent_changelist')+'?'+urlencode({'kind':kind,'recent':'day'})))
    return rows


@register.filter
def translated(value):
    return tr(value,{
        'Бесплатный доступ':'Free access','Индивидуальный доступ':'Custom access',
        'Компании с заказами за 30 дней':'Companies with orders in 30 days',
        'Подписки с подтверждённой оплатой':'Subscriptions with confirmed payment',
        'Товары с учётом архива':'Products including archived',
        'Заказы покупателей':'Customer orders','Заказы поставщикам':'Supplier orders',
        'Всего заказов':'Total orders', 'Создано заказов сегодня':'Orders created today',
        'Новые обращения сегодня':'New tickets today','Файлы приложения, МБ · замер':'App files, MB · measured',
        'Новые обращения':'New requests','В работе':'In progress','Новое':'New',
        'Ждём клиента':'Waiting for customer','Закрыто':'Closed','Нет данных':'No data',
        'Компании':'Companies','Действующие тарифы':'Active plans','Пробный период':'Trials',
        'Пользователи':'Users','Вошли за сутки':'Logins in 24h','Ошибки за сутки':'Errors in 24h',
        'Неудачные входы за сутки':'Failed logins in 24h','Файлы чатов, МБ':'Chat files, MB',
        'Письма по оплатам и депозитам с ошибкой или без подтверждения':'Failed or unconfirmed payment and deposit emails',
        'Свободно на диске приложения, ГБ':'Free disk space, GB','Последняя копия':'Latest backup',
        'Последняя проверка сроков':'Latest deadline check'
    }.get(value,value))
