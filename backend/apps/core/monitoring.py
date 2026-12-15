"""Record only event categories and view names. Never persist request bodies or credentials."""
import logging
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.core.signals import got_request_exception
from django.db import transaction
from django.core.cache import cache
from django.utils.crypto import salted_hmac
from django.dispatch import receiver
from .models import PlatformEvent


def record(kind, user=None, detail=''):
    try:
        with transaction.atomic():
            PlatformEvent.objects.create(actor=user, kind=kind, detail=detail[:300])
    except Exception:
        logging.getLogger(__name__).warning('Could not record platform event')


@receiver(user_logged_in)
def login(sender, user, **kwargs):
    record('Вход Django', user)


@receiver(user_login_failed)
def failed(sender, credentials=None, **kwargs):
    # Avoid logging credentials, raw addresses or email addresses.
    values = credentials or {}
    ident = str(values.get('email') or values.get('username') or '').strip().lower()
    if not ident:
        record('Неудачный вход')
        return
    marker = salted_hmac('failed-login',ident).hexdigest()[:16]
    record('Неудачный вход', detail=marker)
    key = 'platform:login:'+marker
    try:
        cache.add(key, 0, 600)
        if cache.incr(key) == 5:
            record('Подозрительные входы',detail=marker)
    except Exception:
        logging.getLogger(__name__).warning('Login attempt counter unavailable')


@receiver(got_request_exception)
def failed_request(sender, request, **kwargs):
    match = getattr(request, 'resolver_match', None)
    record('Ошибка сервера', detail=getattr(match, 'view_name', '') or '')
