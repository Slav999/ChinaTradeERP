from django.apps import apps
from core.company_admin import route
from core.local_admin import tr


GROUPS = [
    ('Команда', 'Team', [
        ('users.CompanyMembership','Сотрудники','Employees'),
        ('users.Department','Отделы','Departments'),
        ('users.AccessRole','Роли и права','Roles and permissions'),
        ('users.Invitation','Приглашения','Invitations')]),
    ('Товары и склад','Products and stock', [
        ('products.Product','Товары','Products'),
        ('products.ProductCategory','Категории','Categories'),
        ('products.Unit','Единицы измерения','Units'),
        ('warehouse.WarehouseStock','Остатки','Stock'),
        ('warehouse.StockMovement','Движения','Movements')]),
    ('Заказы и контрагенты','Orders and partners', [
        ('supplier_orders.SupplierOrder','Заказы поставщикам','Supplier orders'),
        ('customer_orders.CustomerOrder','Заказы покупателей','Customer orders'),
        ('counterparties.Counterparty','Контрагенты','Counterparties')]),
    ('Настройки и история','Settings and history', [
        ('products.CompanySettings','Цены и контроль остатков','Pricing and stock control'),
        ('supplier_orders.ShippingAddress','Адрес закупок','Purchase address'),
        ('customer_orders.ShippingAddress','Адрес продаж','Sales address'),
        ('supplier_orders.SupplierOrderStatus','Статусы закупок','Purchase statuses'),
        ('customer_orders.CustomerOrderStatus','Статусы продаж','Sales statuses'),
        ('counterparties.CounterpartyStatus','Статусы контрагентов','Partner statuses'),
        ('core.ImportBatch','История импорта','Imports')]),
]


def sections(company):
    return [(tr(ru, en), [(route(apps.get_model(key), company.pk), tr(name, title))
                          for key, name, title in rows]) for ru, en, rows in GROUPS]
