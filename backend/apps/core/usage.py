from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.db.models import Count, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from customer_orders.models import CustomerOrder
from products.models import Product
from supplier_orders.models import SupplierOrder
from .models import SupportMessage, Subscription, PlatformEvent


def file_bytes():
    roots = [Path(settings.MEDIA_ROOT), settings.BASE_DIR / 'private_chat_files',
             settings.BASE_DIR / 'private_supplier_files']
    total = 0
    seen = []
    for root in roots:
        if root.is_symlink() or not root.is_dir():
            continue
        root = root.resolve()
        if any(root.is_relative_to(parent) for parent in seen):
            continue
        seen.append(root)
        for path in root.rglob('*'):
            if not path.is_symlink() and path.is_file() and path.resolve().is_relative_to(root):
                total += path.stat().st_size
    return total


def tickets_today(today):
    # First manual customer message after the previous closure opens a ticket.
    messages = SupportMessage.objects.filter(automatic=False)
    previous = messages.filter(company_id=OuterRef('company_id'), pk__lt=OuterRef('pk'))
    previous = previous.filter(Q(is_reply=False) | Q(closed_request__isnull=False)).order_by('-pk')
    return messages.filter(is_reply=False,created_at__date=today).annotate(
        starts=Coalesce(Subquery(previous.values('is_reply')[:1]),Value(True))).filter(starts=True).count()


def usage():
    today = timezone.localdate()
    key = f'platform:usage:v1:{today}'
    cached = cache.get(key)
    if cached is not None:
        return cached
    since = timezone.now()-timedelta(days=30)
    orders = [model.objects.aggregate(total=Count('pk'),today=Count('pk',filter=Q(created_at__date=today)))
              for model in (CustomerOrder,SupplierOrder)]
    companies = [model.objects.filter(created_at__gte=since,company__isnull=False)
                 .order_by().values_list('company_id') for model in (CustomerOrder,SupplierOrder)]
    paid = Subscription.objects.filter(trial=False,suspended=False,until__gte=today,
                                        renewal__until__gte=today,renewal__amount__gt=0)
    stats = {
        'Компании с заказами за 30 дней':companies[0].union(companies[1]).count(),
        'Подписки с подтверждённой оплатой':paid.distinct().count(),
        'Товары с учётом архива':Product.objects.count(),
        'Заказы покупателей':orders[0]['total'],
        'Заказы поставщикам':orders[1]['total'],
        'Всего заказов':sum(row['total'] for row in orders),
        'Создано заказов сегодня':sum(row['today'] for row in orders),
        'Новые обращения сегодня':tickets_today(today),
    }
    cache.set(key,stats,60)
    return stats


def storage_summary():
    row = PlatformEvent.objects.filter(kind='Размер файлов').order_by('-created').first()
    if row and row.detail.isdigit():
        return f'{int(row.detail)/1048576:.1f} · {timezone.localtime(row.created):%d.%m %H:%M}'
    return 'Нет данных'
