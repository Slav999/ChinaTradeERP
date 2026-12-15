"""Company-scoped invalidation only: business data always comes from authorised APIs."""
import asyncio
import json
import re
from contextlib import closing
import logging
import select
import threading

import psycopg2
from django.core.exceptions import ObjectDoesNotExist
from django.db import connections, transaction
from django.db.models.signals import post_save, post_delete
from django.utils.deprecation import MiddlewareMixin

log = logging.getLogger(__name__)
CHANNEL = 'ct_erp_updates'


def publish(company_id, using='default', *, topics=None, user_ids=None):
    if not company_id:
        return
    def committed():
        try:
            db = connections[using]
            if db.vendor == 'postgresql':
                with db.cursor() as cursor:
                    cursor.execute('SELECT pg_notify(%s, %s)', [CHANNEL, json.dumps({'c': int(company_id), 't': topics or ['chat', 'notifications'], 'u': user_ids}, separators=(',', ':'))])
        except Exception:
            # A transport failure must never fail a successfully saved order/message.
            log.warning('Realtime publish unavailable; clients will reconcile', exc_info=True)
    transaction.on_commit(committed, using=using)


def company_for(instance, depth=0):
    if instance is None or depth > 4:
        return None
    if instance._meta.label_lower == 'users.company':
        return instance.pk
    if getattr(instance, 'company_id', None):
        return instance.company_id
    for field in ('conversation', 'order', 'note', 'link', 'payment_request', 'batch', 'document',
                  'receipt', 'submission', 'message', 'alert', 'snapshot', 'product', 'user'):
        if getattr(instance, field + '_id', None):
            try:
                result = company_for(getattr(instance, field), depth + 1)
                if result:
                    return result
            except ObjectDoesNotExist:
                pass
    return None


def saved(sender, instance, using='default', raw=False, **kwargs):
    if raw or sender._meta.app_label not in {'chat', 'core', 'warehouse', 'supplier_orders', 'customer_orders', 'users'}:
        return
    # Presence of unrelated catalogue changes is reconciled by the normal APIs.
    try:
        if sender._meta.app_label == 'core':
            if sender._meta.model_name in {'supportmessage', 'assistance'}:
                publish(instance.company_id, using, topics=['support'])
                return
            if sender._meta.model_name in {'supportread', 'supportthread', 'supportnote', 'supportscreenshot', 'knowledgearticle',
                                          'articlerevision', 'platformevent', 'appsession', 'subscription'}:
                return
        company_id = company_for(instance)
        if sender._meta.app_label == 'chat':
            room_id = instance.pk if sender._meta.model_name == 'conversation' else getattr(instance, 'conversation_id', None)
            recipients = None
            if room_id:
                from chat.models import Participant
                recipients = list(Participant.objects.filter(conversation_id=room_id).values_list('user_id', flat=True))
                if sender._meta.model_name == 'participant' and instance.user_id not in recipients:
                    recipients.append(instance.user_id)
                if not recipients:
                    return
            publish(company_id, using, topics=['chat'], user_ids=recipients)
        else:
            recipient = getattr(instance, 'user_id', None)
            publish(company_id, using, topics=['notifications'], user_ids=[recipient] if recipient else None)
    except Exception:
        log.warning('Realtime invalidation unavailable', exc_info=True)


def install_signals():
    post_save.connect(saved, dispatch_uid='core.realtime.save', weak=False)
    post_delete.connect(saved, dispatch_uid='core.realtime.delete', weak=False)


class RealtimeMutationMiddleware(MiddlewareMixin):
    def process_request(self, request):
        if request.path.startswith('/admin/'):
            from django.utils import translation
            request._previous_language = translation.get_language()
            lang = request.get_signed_cookie(f'admin_lang_{request.user.pk}', default='ru')
            request.LANGUAGE_CODE = lang if lang in ('ru', 'en') else 'ru'
            from .local_admin import admin_locale
            request._previous_label=admin_locale.get()
            admin_locale.set(request.LANGUAGE_CODE)
            translation.activate(request.LANGUAGE_CODE)

    def process_response(self, request, response):
        if hasattr(request, '_previous_language'):
            match = request.resolver_match
            if request.user.is_staff and match and (request.method == 'POST' or response.status_code == 403 or
                    (match.url_name or '').endswith('_change')):
                from .monitoring import record
                record('Доступ запрещён' if response.status_code == 403 else 'Админка', request.user,
                       f'{request.method} {match.view_name} {match.kwargs.get("object_id", "")} {response.status_code}')
            from django.utils import translation
            from .local_admin import admin_locale
            admin_locale.set(request._previous_label)
            translation.activate(request._previous_language)
            return response
        # Covers QuerySet.update/bulk_create paths which do not emit model signals.
        if request.method not in {'GET', 'HEAD', 'OPTIONS'} and request.path.startswith('/api/') and response.status_code < 400:
            user = getattr(request, 'user', None)
            if getattr(user, 'is_authenticated', False):
                if request.path.startswith('/api/chat/'):
                    match = re.search(r'/conversations/(\d+)', request.path)
                    room_id = int(match[1]) if match else None
                    if not room_id and isinstance(getattr(response, 'data', None), dict):
                        room_id = response.data.get('conversation_id')
                    if not room_id and request.path == '/api/chat/conversations/':
                        room_id = response.data.get('id')
                    recipients = None
                    if room_id:
                        from chat.models import Participant
                        recipients = list(Participant.objects.filter(conversation_id=room_id, conversation__company_id=user.company_id).values_list('user_id', flat=True))
                    publish(user.company_id, topics=['chat'], user_ids=recipients)
                elif request.path.startswith('/api/help/'):
                    return response
                elif request.path.startswith('/api/notifications/'):
                    publish(user.company_id, topics=['notifications'], user_ids=[user.pk])
                else:
                    publish(user.company_id, topics=['notifications'])
        return response


class StreamLimit(Exception):
    pass


class EventHub:
    """One PostgreSQL LISTEN connection/thread per worker, not per browser."""
    def __init__(self):
        self.lock = threading.Lock()
        self.subscribers = {}
        self.ready = threading.Event()
        self.thread = None
        self.stopped = threading.Event()

    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                return
            self.stopped.clear()
            params = connections['default'].get_connection_params().copy()
            self.thread = threading.Thread(target=self.listen, args=(params,), daemon=True, name='erp-events')
            self.thread.start()

    def stop(self):
        self.stopped.set()
        if self.thread:
            self.thread.join(timeout=2)
        self.ready.clear()

    def dispatch(self, company_id=None, value='refresh', user_ids=None, topics=None):
        with self.lock:
            targets = list(self.subscribers.values())
        for company, user, loop, queue in targets:
            if (company_id is None or company == company_id) and (user_ids is None or user in user_ids):
                def deliver(q=queue, event=value, event_topics=topics):
                    payload = {'topics': event_topics or ['chat', 'notifications']} if event == 'refresh' else event
                    if q.full():
                        previous = q.get_nowait()
                        if isinstance(payload, dict) and isinstance(previous, dict):
                            payload['topics'] = sorted(set(payload['topics']) | set(previous['topics']))
                        elif previous == 'offline':
                            payload = 'offline'
                    q.put_nowait(payload)
                try:
                    loop.call_soon_threadsafe(deliver)
                except RuntimeError:
                    pass

    def listen(self, params):
        while not self.stopped.is_set():
            try:
                params.setdefault('connect_timeout', 5)
                params.update(keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=3)
                with closing(psycopg2.connect(**params)) as conn:
                    conn.autocommit = True
                    with conn.cursor() as cursor:
                        cursor.execute('LISTEN ' + CHANNEL)
                    self.ready.set()
                    self.dispatch(value='refresh')
                    while not self.stopped.is_set():
                        if not select.select([conn], [], [], 1)[0]:
                            # A quiet channel needs no database query.
                            continue
                        conn.poll()
                        while conn.notifies:
                            notice = conn.notifies.pop(0)
                            try:
                                event = json.loads(notice.payload)
                                self.dispatch(int(event['c']), user_ids=event.get('u'), topics=event.get('t'))
                            except (ValueError, KeyError, TypeError):
                                continue
            except Exception:
                self.ready.clear()
                self.dispatch(value='offline')
                log.warning('Realtime listener reconnecting', exc_info=True)
                self.stopped.wait(5)

    def add(self, company_id, user_id=None):
        queue = asyncio.Queue(maxsize=1)
        token = object()
        with self.lock:
            if len(self.subscribers) >= 2048 or (user_id is not None and sum(1 for company, user, _, _ in self.subscribers.values() if company == company_id and user == user_id) >= 20):
                raise StreamLimit('Too many event streams')
            self.subscribers[token] = (company_id, user_id, asyncio.get_running_loop(), queue)
        return token, queue

    def remove(self, token):
        with self.lock:
            self.subscribers.pop(token, None)


hub = EventHub()
