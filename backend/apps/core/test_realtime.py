import asyncio
from unittest.mock import Mock, patch
from asgiref.sync import async_to_sync, sync_to_async
from asgiref.testing import ApplicationCommunicator
from django.conf import settings
from django.db import transaction
from django.test import TransactionTestCase, override_settings
from rest_framework_simplejwt.tokens import RefreshToken
from users.models import Company, CustomUser, CompanyMembership
from .event_stream import EventStreamApplication
from .realtime import EventHub, StreamLimit, publish


@override_settings(ALLOWED_HOSTS=['testserver'], CORS_ALLOWED_ORIGINS=['http://localhost:5173'])
class RealtimeTests(TransactionTestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Realtime')
        self.user = CustomUser.objects.create_user(username='stream-user', company=self.company, is_company_admin=True)
        CompanyMembership.objects.get_or_create(company=self.company, user=self.user, defaults={'status':'active'})
        self.token = str(RefreshToken.for_user(self.user).access_token)

    def scope(self, cookie=True, origin=None):
        headers=[(b'host', b'testserver')]
        if cookie: headers.append((b'cookie', f'{settings.JWT_ACCESS_COOKIE_NAME}={self.token}'.encode()))
        if origin: headers.append((b'origin',origin.encode()))
        return {'type':'http','asgi':{'version':'3.0'},'http_version':'1.1','method':'GET','path':'/api/events/stream/',
                'raw_path':b'/api/events/stream/','query_string':b'','headers':headers,'scheme':'http','server':('testserver',80)}

    def test_auth_origin_reconnect_and_disconnect_cleanup(self):
        async def run():
            fake=EventHub();fake.start=Mock();fake.ready.set()
            async def otherwise(scope,receive,send): raise AssertionError('Unexpected fallback')
            application=EventStreamApplication(otherwise)
            with patch('core.event_stream.hub',fake):
                for scope,status in [(self.scope(False),401),(self.scope(origin='https://evil.invalid'),403)]:
                    comm=ApplicationCommunicator(application,scope);await comm.send_input({'type':'http.request'})
                    self.assertEqual((await comm.receive_output())['status'],status)
                    await comm.wait()
                comm=ApplicationCommunicator(application,self.scope(origin='http://localhost:5173'))
                await comm.send_input({'type':'http.request'})
                response=await comm.receive_output();self.assertEqual(response['status'],200)
                self.assertIn((b'access-control-allow-credentials',b'true'),response['headers'])
                self.assertIn(b'event: ready',(await comm.receive_output())['body'])
                fake.dispatch(self.company.pk+100)
                self.assertTrue(await comm.receive_nothing(0.05))
                fake.dispatch(self.company.pk)
                self.assertIn(b'event: refresh',(await comm.receive_output())['body'])
                await comm.send_input({'type':'http.disconnect'});await comm.wait()
                self.assertFalse(fake.subscribers)
        async_to_sync(run)()

    def test_postgres_delivery_is_cross_connection_and_only_after_commit(self):
        broker=EventHub();broker.start()
        self.addCleanup(broker.stop)
        self.assertTrue(broker.ready.wait(5))
        async def run():
            key,queue=broker.add(self.company.pk)
            other,other_queue=broker.add(self.company.pk+100)
            try:
                def rollback():
                    try:
                        with transaction.atomic():
                            publish(self.company.pk)
                            raise ValueError('rollback')
                    except ValueError: pass
                await sync_to_async(rollback,thread_sensitive=False)()
                with self.assertRaises(asyncio.TimeoutError): await asyncio.wait_for(queue.get(),0.1)
                await sync_to_async(publish,thread_sensitive=False)(self.company.pk)
                self.assertEqual((await asyncio.wait_for(queue.get(),3))['topics'],['chat','notifications'])
                self.assertTrue(other_queue.empty())
            finally: broker.remove(key);broker.remove(other)
        async_to_sync(run)()

    def test_revoked_membership_cannot_open_stream(self):
        CompanyMembership.objects.filter(user=self.user).update(status='disabled')
        async def run():
            comm=ApplicationCommunicator(EventStreamApplication(None),self.scope())
            await comm.send_input({'type':'http.request'})
            self.assertEqual((await comm.receive_output())['status'],401)
            await comm.wait()
        async_to_sync(run)()


    def test_user_targeting_and_bounded_queue_merge_both_topics(self):
        async def run():
            broker=EventHub()
            key,queue=broker.add(self.company.pk,self.user.pk)
            other,other_queue=broker.add(self.company.pk,self.user.pk+100)
            try:
                broker.dispatch(self.company.pk,user_ids=[self.user.pk],topics=['chat'])
                broker.dispatch(self.company.pk,user_ids=[self.user.pk],topics=['notifications'])
                await asyncio.sleep(0)
                self.assertEqual(queue.qsize(),1)
                self.assertEqual(set((await queue.get())['topics']),{'chat','notifications'})
                self.assertTrue(other_queue.empty())
            finally: broker.remove(key);broker.remove(other)
        async_to_sync(run)()

    def test_cookie_expiry_rejects_stream(self):
        import time
        token=RefreshToken.for_user(self.user).access_token
        token['exp']=int(time.time())-10
        self.token=str(token)
        async def run():
            comm=ApplicationCommunicator(EventStreamApplication(None),self.scope())
            await comm.send_input({'type':'http.request'})
            self.assertEqual((await comm.receive_output())['status'],401)
            await comm.wait()
        async_to_sync(run)()


    def test_stream_limit_prevents_unbounded_connections_per_user(self):
        async def run():
            broker=EventHub()
            keys=[broker.add(self.company.pk,self.user.pk)[0] for _ in range(20)]
            with self.assertRaises(StreamLimit): broker.add(self.company.pk,self.user.pk)
            broker.remove(keys.pop())
            replacement,_=broker.add(self.company.pk,self.user.pk)
            keys.append(replacement)
            for key in keys: broker.remove(key)
        async_to_sync(run)()


    def test_bulk_notification_operation_invalidates_only_the_current_user(self):
        self.client.cookies[settings.JWT_ACCESS_COOKIE_NAME]=self.token
        with patch('core.realtime.publish') as mocked:
            response=self.client.post('/api/notifications/read-all/', {}, content_type='application/json')
        self.assertEqual(response.status_code,200)
        mocked.assert_any_call(self.company.pk,topics=['notifications'],user_ids=[self.user.pk])


    def test_local_support_fanout_and_backpressure(self):
        async def exercise():
            broker=EventHub()
            peers=[broker.add(index%10,index) for index in range(1000)]
            for _ in range(30):
                broker.dispatch(3,topics=['support'])
                broker.dispatch(3,topics=['notifications'])
            await asyncio.sleep(0)
            for index,(key,q) in enumerate(peers):
                self.assertEqual(q.qsize(),int(index%10==3))
                if not q.empty():
                    self.assertEqual(set(q.get_nowait()['topics']),{'support','notifications'})
                broker.remove(key)
            self.assertFalse(broker.subscribers)
        async_to_sync(exercise)()
