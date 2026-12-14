"""ASGI SSE route outside synchronous Django middleware (no thread per stream)."""
import asyncio
import json
import time
from urllib.parse import urlsplit

from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.core.handlers.asgi import ASGIRequest
from django.db import close_old_connections
from io import BytesIO
from rest_framework.exceptions import APIException
from users.authentication import CookieJWTAuthentication
from .realtime import hub, StreamLimit


def authenticate(scope):
    close_old_connections()
    try:
        request = ASGIRequest(scope, BytesIO())
        request.get_host()
        result = CookieJWTAuthentication().authenticate(request)
        if not result or not result[0].company_id:
            return None
        user, token = result
        return user.pk, user.company_id, int(token['exp'])
    except (APIException, DisallowedHost):
        return None
    finally:
        close_old_connections()


def cors_headers(scope):
    headers = dict(scope.get('headers', []))
    origin = headers.get(b'origin', b'').decode()
    if not origin:
        return []
    host = headers.get(b'host', b'').decode()
    expected = f"{scope.get('scheme', 'http')}://{host}"
    if origin != expected and origin not in settings.CORS_ALLOWED_ORIGINS:
        return None
    return [(b'access-control-allow-origin', origin.encode()), (b'access-control-allow-credentials', b'true'), (b'vary', b'Origin')]


async def stream(scope, receive, send):
    cors = cors_headers(scope)
    async def reject(status):
        await send({'type': 'http.response.start', 'status': status, 'headers': cors or []})
        await send({'type': 'http.response.body', 'body': b'', 'more_body': False})
    if cors is None:
        return await reject(403)
    if scope['method'] != 'GET':
        return await reject(405)
    identity = await sync_to_async(authenticate, thread_sensitive=False)(scope)
    if not identity:
        return await reject(401)
    await sync_to_async(hub.start, thread_sensitive=False)()
    if not await sync_to_async(hub.ready.wait, thread_sensitive=False)(3):
        return await reject(503)
    _, company_id, expires = identity
    try:
        token, queue = hub.add(company_id, identity[0])
    except StreamLimit:
        return await reject(429)
    headers = cors + [(b'content-type', b'text/event-stream'), (b'cache-control', b'no-cache, no-store'),
                      (b'x-accel-buffering', b'no')]
    disconnect = None
    async def wait_disconnect():
        while True:
            if (await receive())['type'] == 'http.disconnect':
                return
    try:
        await send({'type': 'http.response.start', 'status': 200, 'headers': headers})
        await send({'type': 'http.response.body', 'body': b'event: ready\ndata: {}\n\n', 'more_body': True})
        disconnect = asyncio.create_task(wait_disconnect())
        verified = time.monotonic()
        while not disconnect.done():
            if not hub.ready.is_set():
                break
            # Refresh credentials periodically; a company switch/logout cannot leave an old subscription alive.
            if time.time() >= expires or time.monotonic() - verified >= 60:
                current = await sync_to_async(authenticate, thread_sensitive=False)(scope)
                if not current or current[:2] != identity[:2]:
                    break
                expires = current[2]
                verified = time.monotonic()
            update = asyncio.create_task(queue.get())
            try:
                done, _ = await asyncio.wait([update, disconnect], timeout=15, return_when=asyncio.FIRST_COMPLETED)
                if disconnect in done:
                    break
                event = update.result() if update in done else 'heartbeat'
            finally:
                if not update.done():
                    update.cancel()
                    await asyncio.gather(update, return_exceptions=True)
            if event == 'offline':
                break
            body = b': heartbeat\n\n' if event == 'heartbeat' else ('event: refresh\ndata: ' + json.dumps(event) + '\n\n').encode()
            await send({'type': 'http.response.body', 'body': body, 'more_body': True})
        if not disconnect.done():
            await send({'type': 'http.response.body', 'body': b'', 'more_body': False})
    finally:
        hub.remove(token)
        if disconnect:
            disconnect.cancel()
            await asyncio.gather(disconnect, return_exceptions=True)


class EventStreamApplication:
    def __init__(self, application):
        self.application = application

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http' and scope.get('path') == '/api/events/stream/':
            await stream(scope, receive, send)
        else:
            await self.application(scope, receive, send)
