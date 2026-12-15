from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from .models import PlatformEvent

# Only known event types are eligible for automatic retention.
GROUPS = {
    'errors': ('Ошибки', 'Errors', 90, {
        'Ошибка сервера':'Server error', 'Ошибка проверки сроков':'Deadline check failed'}),
    'warnings': ('Предупреждения', 'Warnings', 90, {'Ошибка проверки':'Health check failed'}),
    'security': ('Безопасность', 'Security', 180, {
        'Вход Django':'Django login', 'Доступ запрещён':'Access denied',
        'Подозрительные входы':'Suspicious attempts', 'Неудачный вход':'Failed login'}),
    'access': ('Технический доступ', 'Technical access', 365, {
        'Разрешён просмотр':'Access granted', 'Просмотр отозван':'Access revoked',
        'Запрос отклонён':'Request denied', 'Запрос доступа':'Access requested',
        'Специалист завершил просмотр':'Specialist ended access', 'Просмотр данных':'Data viewed'}),
    'maintenance': ('Обслуживание','Maintenance',14,{
        'Проверка платформы':'Platform check', 'Проверка сроков':'Deadline check',
        'Проверка архива':'Archive verified', 'Резервная копия':'Backup',
        'Проверка хранилища':'Storage verified', 'Зашифрованная копия':'Encrypted backup',
        'Размер файлов':'File usage'}),
    'admin': ('Действия в админке','Admin activity',30,{'Админка':'Admin request'}),
}
CATEGORIES = {kind:key for key, (_, _, _, kinds) in GROUPS.items() for kind in kinds}
VIEWS = {key:tuple(row[3]) for key,row in GROUPS.items()}
VIEWS.update(
    attention=(*VIEWS['errors'], *VIEWS['warnings'], 'Подозрительные входы','Доступ запрещён'),
    backups=('Проверка архива','Резервная копия','Проверка хранилища','Зашифрованная копия'),
    checks=('Проверка платформы','Проверка сроков','Ошибка проверки','Ошибка проверки сроков','Размер файлов'),
)


def expired_events(now=None):
    now = now or timezone.now()
    query = Q(pk__in=[])
    for _, _, days, kinds in GROUPS.values():
        query |= Q(kind__in=tuple(kinds), created__lt=now-timedelta(days=days))
    return PlatformEvent.objects.filter(query)
