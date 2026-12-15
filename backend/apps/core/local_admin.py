from django.contrib import admin
from django.shortcuts import redirect
from django.utils import translation
from django.utils.functional import lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST


def tr(ru, en):
    return en if (translation.get_language() or '').startswith('en') else ru


label = lazy(tr, str)


@admin.site.admin_view
@require_POST
def language(request):
    target = request.POST.get('next', '/admin/')
    if not target.startswith('/admin/') or not url_has_allowed_host_and_scheme(target, {request.get_host()}):
        target = '/admin/'
    response = redirect(target)
    lang = 'en' if request.POST.get('lang') == 'en' else 'ru'
    response.set_signed_cookie(f'admin_lang_{request.user.pk}', lang, max_age=31536000, path='/admin/',
                               httponly=True, samesite='Lax', secure=request.is_secure())
    return response


# Wrap the display metadata once. Model deconstruction and non-admin requests
# retain original labels, including labels used by serializers.
from contextvars import ContextVar
admin_locale = ContextVar('admin_locale', default='')


def local_text(original, ru, en):
    return {'ru':ru, 'en':en}.get(admin_locale.get(), str(original))


display_text = lazy(local_text, str)
FIELDS = {
    'company':'Компания','name':'Название','user':'Пользователь','actor':'Сотрудник','created':'Создано',
    'created_at':'Дата создания','updated_at':'Дата изменения','started':'Начало','expires':'Окончание',
    'revoked':'Завершён','assigned':'Ответственный','specialist':'Специалист','owner':'Владелец',
    'reason':'Причина','approved':'Согласовано','ended':'Завершено','detail':'Сведения','kind':'Тип',
    'business_country':'Страна','base_currency_code':'Валюта','base_currency_symbol':'Символ валюты',
    'locale_code':'Регион','language_code':'Язык','logo':'Логотип','work_email':'Рабочая почта',
    'phone':'Телефон','address':'Адрес','china_warehouse_address':'Адрес склада в Китае',
    'bank_details':'Банковские реквизиты','created_by':'Создатель','role':'Роль','access_role':'Роль доступа',
    'email':'Почта','is_email_verified':'Почта подтверждена','status':'Статус','sku':'Артикул','category':'Категория',
    'product':'Товар','quantity':'Количество','quantity_on_hand':'На складе','quantity_reserved':'В резерве',
    'quantity_expected':'Ожидается','source_type':'Источник','source_id':'Номер источника','movement_type':'Операция',
    'order_number':'Номер заказа','customer':'Покупатель','supplier':'Поставщик','is_customer':'Покупатель',
    'is_supplier':'Поставщик','unit':'Единица','type':'Тип','sale_price':'Цена продажи','purchase_price':'Закупочная цена',
    'shipment_date':'Отгрузка','planned_receipt_date':'Плановая приёмка','china_exit_date':'Выход из Китая',
    'delivery_date':'Доставка','amount_cny':'Сумма CNY','unique_code':'Код','count':'Количество','editor':'Редактор',
    'article':'Статья','content':'Версия','reference':'Номер платежа','subscription':'Подписка',
}
ENGLISH = {'quick':'Show in support', 'title_en':'Question (English)', 'short':'Quick answer',
           'short_en':'Quick answer (English)', 'body_en':'Answer (English)', 'trial':'Trial',
           'until':'Valid through', 'days':'Duration in days', 'seats':'Seat limit (0 unlimited)',
           'grace':'Grace period in days','enforce_expiry':'Suspend after grace period',
           'suspend_links':'Disable public links during suspension','products':'Product limit (0 unlimited)'}
MODELS = {'company':('Компания','Компании'),'customuser':('Пользователь','Пользователи'),
    'companymembership':('Сотрудник','Сотрудники компаний'),'department':('Отдел','Отделы'),
    'invitation':('Приглашение','Приглашения'),'subscription':('Подписка','Подписки'),
    'appsession':('Сеанс','Сеансы'),'supportthread':('Обращение','Обращения'),
    'knowledgearticle':('Статья','База знаний'),'articlerevision':('Версия','Версии статей'),
    'platformevent':('Событие','События платформы'),'tariff':('Тариф','Тарифы'),
    'assistance':('Запрос доступа','Технический доступ'),'renewal':('Оплата','История оплат'),
    'importbatch':('Импорт','История импорта'),'product':('Товар','Товары'),
    'warehouseStock'.lower():('Остаток','Остатки'),'stockmovement':('Движение','Движения склада'),
    'customerorder':('Заказ покупателя','Заказы покупателей'),'supplierorder':('Заказ поставщику','Заказы поставщикам'),
    'counterparty':('Контрагент','Контрагенты'),'accessrole':('Роль','Роли'),
    'accesspermission':('Право','Права'),'unit':('Единица','Единицы измерения'),
    'productcategory':('Категория','Категории'),'companysettings':('Ценообразование','Ценообразование')}


def install_labels():
    for model in admin.site._registry:
        meta=model._meta
        if meta.app_label not in {'users','core','customer_orders','supplier_orders','warehouse','counterparties','products'}:
            continue
        if meta.model_name in MODELS:
            ru, plural = MODELS[meta.model_name]
            en = ''.join((' '+c.lower()) if c.isupper() else c for c in model.__name__).strip()
            meta.verbose_name=display_text(meta.verbose_name,ru,en)
            meta.verbose_name_plural=display_text(meta.verbose_name_plural,plural, 'Payment history' if meta.model_name=='renewal' else (en+'s' if not en.endswith('s') else en))
        for field in meta.local_fields:
            if field.name in FIELDS or meta.app_label=='core':
                field.verbose_name=display_text(field.verbose_name,FIELDS.get(field.name,str(field.verbose_name)),
                                                ENGLISH.get(field.name,field.name.replace('_',' ').capitalize()))
