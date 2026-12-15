import uuid
from rest_framework.test import APITestCase
from . import tests as chat_tests
from .models import ChatAvailability, Participant, Message


class ChatAvailabilityTests(APITestCase):
    setUp = chat_tests.ChatTests.setUp
    employee = chat_tests.ChatTests.employee
    url = chat_tests.ChatTests.url
    create_room = chat_tests.ChatTests.create_room
    send = chat_tests.ChatTests.send

    def test_deputy_search_matches_first_last_or_both_names_and_limits_results(self):
        self.bob.first_name = 'Иван'
        self.bob.last_name = 'Петров'
        self.bob.save(update_fields=['first_name','last_name'])
        for query in ['Иван','Петр','Иван Петров','Петров Иван']:
            response = self.client.get(self.url('employees/') + '&limit=5&q=' + query)
            self.assertEqual(response.status_code,200)
            self.assertEqual([row['id'] for row in response.data], [self.bob.pk])
        for index in range(6):
            person = self.employee(f'ivan-{index}',self.company)
            person.first_name = 'Иван'
            person.save(update_fields=['first_name'])
        response = self.client.get(self.url('employees/') + '&limit=5&q=Иван')
        self.assertEqual(len(response.data),5)
        self.leave()
        self.client.force_authenticate(self.alice)
        response = self.client.get(self.url('employees/') + '&limit=5&q=Иван&available_for_substitution=1')
        self.assertEqual(len(response.data),5)
        self.assertNotIn(self.bob.pk, [row['id'] for row in response.data])

    def leave(self, user=None, deputy=None):
        self.client.force_authenticate(user or self.bob)
        return self.client.patch(self.url('availability/'), {'on_leave':True, 'substitute_id':(deputy or self.carol).pk}, format='json')

    def test_pinning_is_personal_persistent_and_sorts_rooms_first(self):
        first = self.create_room().data['id']
        second = self.create_room([self.carol.pk]).data['id']
        response = self.client.patch(self.url(f'conversations/{first}/preferences/'), {'is_pinned':True}, format='json')
        self.assertEqual(response.status_code, 204)
        self.assertEqual(self.client.get(self.url()).data['results'][0]['id'], first)
        self.assertTrue(Participant.objects.get(conversation_id=first, user=self.alice).is_pinned)
        self.assertFalse(Participant.objects.get(conversation_id=first, user=self.bob).is_pinned)
        self.client.patch(self.url(f'conversations/{first}/preferences/'), {'is_pinned':False}, format='json')
        self.assertEqual(self.client.get(self.url()).data['results'][0]['id'], second)

    def test_leave_blocks_existing_and_new_direct_messages_and_names_substitute(self):
        room = self.create_room().data['id']
        self.assertEqual(self.leave().status_code, 200)
        self.client.force_authenticate(self.alice)
        response = self.send(room)
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(response.data['code'], 'employee_on_leave')
        self.assertEqual(response.data['substitute']['id'], self.carol.pk)
        self.assertFalse(Message.objects.filter(conversation_id=room).exists())
        self.assertEqual(self.create_room().status_code, 409)
        self.assertIn(self.create_room([self.carol.pk]).status_code, [200, 201])
        self.assertTrue(self.client.get(self.url(f'conversations/{room}/')).data['unavailable']['on_leave'])

    def test_invalid_deputies_and_self_substitution_are_rejected(self):
        for deputy in [self.bob, self.outsider]:
            self.assertEqual(self.leave(deputy=deputy).status_code, 400)
        self.client.force_authenticate(self.bob)
        self.assertEqual(self.client.patch(self.url('availability/'), {'on_leave':True}, format='json').status_code, 400)
        self.assertFalse(ChatAvailability.objects.exists())

    def test_group_messages_continue_but_leave_notifications_are_muted(self):
        room = self.create_room([self.bob.pk,self.carol.pk], is_group=True, title='Group').data['id']
        self.leave()
        self.client.force_authenticate(self.alice)
        self.assertEqual(self.send(room).status_code, 201)
        self.client.force_authenticate(self.bob)
        response = self.client.get(self.url())
        self.assertEqual(response.data['unread_count'], 0)
        self.assertTrue(response.data['availability']['on_leave'])
        self.assertTrue(all(row['notification_mode']=='off' for row in response.data['notifications']))
        self.assertEqual(Participant.objects.get(conversation_id=room,user=self.bob).notification_mode,'all')
        self.client.patch(self.url('availability/'), {'on_leave':False}, format='json')
        self.assertEqual(self.client.get(self.url()).data['unread_count'], 1)

    def test_returning_from_leave_restores_direct_messaging(self):
        self.leave()
        self.client.patch(self.url('availability/'), {'on_leave':False}, format='json')
        self.client.force_authenticate(self.alice)
        room = self.create_room().data['id']
        self.assertEqual(self.send(room).status_code,201)

    def test_substitute_cannot_go_on_leave_and_create_a_routing_cycle(self):
        self.assertEqual(self.leave().status_code,200)
        self.assertEqual(self.leave(self.carol,self.alice).status_code,400)
        self.assertEqual(self.leave(self.alice,self.bob).status_code,400)

    def test_dismissed_substitute_is_not_exposed_as_available(self):
        self.leave()
        self.carol.is_active=False
        self.carol.save(update_fields=['is_active'])
        self.client.force_authenticate(self.alice)
        response=self.create_room()
        self.assertEqual(response.status_code,409)
        self.assertIsNone(response.data['substitute'])

    def test_message_retry_does_not_duplicate_accepted_message_after_recipient_leaves(self):
        room=self.create_room().data['id']
        key=str(uuid.uuid4())
        response=self.send(room,client_id=key)
        self.leave()
        self.client.force_authenticate(self.alice)
        retry=self.send(room,client_id=key)
        self.assertEqual(retry.status_code,200)
        self.assertEqual(retry.data['id'],response.data['id'])

    def test_availability_and_pins_do_not_cross_company_boundary(self):
        room=self.create_room().data['id']
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.client.patch(self.url(f'conversations/{room}/preferences/',self.other_company), {'is_pinned':True},format='json').status_code,404)
        self.assertEqual(self.client.patch(self.url('availability/',self.other_company), {'on_leave':True,'substitute_id':self.bob.pk},format='json').status_code,400)
