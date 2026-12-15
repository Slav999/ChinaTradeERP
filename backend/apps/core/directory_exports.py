"""Filtered, permission-aware directory exports using the order report style."""
from io import BytesIO
from django.http import FileResponse
from django.utils import timezone
from openpyxl import Workbook
from users.access import user_has_permission
from .statuses import request_language
from .order_reports import append_values, finish_sheet


def directory_filters_text(params, kind, company, language):
    tr = lambda ru, en: ru if language == 'ru' else en
    labels = {
        'search': tr('Поиск', 'Search'), 'category': tr('Категория', 'Category'),
        'category_query': tr('Категория', 'Category'), 'supplier_query': tr('Поставщик', 'Supplier'),
        'archive_status': tr('Архив', 'Archive'), 'type': tr('Регион', 'Region'),
        'role': tr('Роль', 'Role'), 'status': tr('Статус', 'Status'),
    }
    keys = ('search', 'category', 'category_query', 'supplier_query', 'archive_status') if kind == 'products' else ('search', 'type', 'role', 'status')
    choices = {
        'archive_status': {'active': tr('Активные', 'Active'), 'archived': tr('В архиве', 'Archived'), 'all': tr('Все', 'All')},
        'type': {'china': tr('Китайский', 'Chinese'), 'local': tr('Местный', 'Local')},
        'role': {'supplier': tr('Поставщик', 'Supplier'), 'customer': tr('Покупатель', 'Customer')},
    }
    result = []
    for key in keys:
        value = params.get(key, 'active' if key == 'archive_status' else '')
        if not value:
            continue
        if key == 'status':
            from counterparties.models import CounterpartyStatus
            item = CounterpartyStatus.objects.filter(company=company, pk=value).first()
            value = item.display_name(language) if item else value
        elif key == 'category':
            from products.models import ProductCategory
            item = ProductCategory.objects.filter(company=company, pk=value).first()
            value = item.name if item else value
        else:
            value = choices.get(key, {}).get(value, value)
        result.append(f'{labels[key]}: {value}')
    return '; '.join(result) or tr('Нет', 'None')


def directory_export(request, queryset, kind):
    language = request_language(request, request.user.company)
    ru = language == 'ru'
    tr = lambda ru_text, en_text: ru_text if ru else en_text
    company = request.user.company
    columns = [('name', tr('Название', 'Name')), ('sku', tr('Артикул', 'SKU')), ('category', tr('Категория', 'Category')), ('supplier', tr('Поставщик', 'Supplier')), ('unit', tr('Единица', 'Unit')), ('weight_kg', tr('Вес, кг', 'Weight, kg')), ('is_stock_item', tr('Складской товар', 'Warehouse item')), ('minimum_stock_level', tr('Минимальный остаток', 'Minimum stock')), ('purchase_batch_size', tr('Партия закупки', 'Purchase batch')), ('is_archived', tr('В архиве', 'Archived'))] if kind == 'products' else [('name', tr('Название', 'Name')), ('unique_code', tr('Код', 'Code')), ('type', tr('Регион', 'Region')), ('is_supplier', tr('Поставщик', 'Supplier')), ('is_customer', tr('Покупатель', 'Customer')), ('email', tr('Электронная почта', 'Email')), ('phone', tr('Телефон', 'Phone')), ('address', tr('Адрес', 'Address')), ('source', tr('Источник', 'Source')), ('status', tr('Статус', 'Status'))]
    if kind == 'products':
        for code, field, label in [('purchase', 'purchase_price', tr('Цена закупки, CNY', 'Purchase price, CNY')), ('cost', 'cost_price', tr('Себестоимость', 'Cost price')), ('sale', 'sale_price', tr('Цена продажи', 'Sale price'))]:
            if user_has_permission(request.user, f'pricing.{code}.view'):
                columns.append((field, label))
        if any(field in {'cost_price', 'sale_price'} for field, _ in columns):
            columns.append(('currency', tr('Валюта', 'Currency')))
    book = Workbook(); sheet = book.active
    sheet.title = tr('Товары', 'Products') if kind == 'products' else tr('Контрагенты', 'Counterparties')
    title = tr('Экспорт товаров', 'Products export') if kind == 'products' else tr('Экспорт контрагентов', 'Counterparties export')
    append_values(sheet, [title])
    append_values(sheet, [tr('Сформировано', 'Generated at'), timezone.now()])
    filters = directory_filters_text(request.query_params, kind, company, language)
    append_values(sheet, [tr('Фильтры', 'Filters'), filters or tr('Нет', 'None')])
    append_values(sheet, [tr('Выгружено записей', 'Exported records'), queryset.count()])
    append_values(sheet, [])
    append_values(sheet, [label for _, label in columns]); header = sheet.max_row
    settings = None
    if kind == 'products' and any(field == 'cost_price' for field, _ in columns):
        from products.models import CompanySettings
        settings, _ = CompanySettings.objects.get_or_create(company=company, defaults=CompanySettings.default_values(company.business_country))
    row_keys = []
    for item in queryset:
        values = []
        for field, _ in columns:
            if field == 'currency': value = company.base_currency_code
            elif field == 'cost_price': value = item.calculate_cost_price(settings)
            else: value = getattr(item, field, '')
            if field == 'status' and value: value = value.display_name(language)
            elif field in {'unit','supplier','category'}: value = value.name if value else ''
            elif field == 'type': value = tr('Китайский', 'Chinese') if value == 'china' else tr('Местный', 'Local')
            elif isinstance(value, bool): value = tr('Да', 'Yes') if value else tr('Нет', 'No')
            values.append(value)
        append_values(sheet, values)
        row_keys.append(item.pk)
    finish_sheet(sheet, header, sheet.max_row, row_keys)
    buffer = BytesIO(); book.save(buffer); buffer.seek(0)
    filename = tr('Товары.xlsx', 'Products.xlsx') if kind == 'products' else tr('Контрагенты.xlsx', 'Counterparties.xlsx')
    response = FileResponse(buffer, as_attachment=True, filename=filename, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Cache-Control'] = 'private, no-store'
    return response
