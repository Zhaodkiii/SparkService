import json
from uuid import uuid4

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from chat_sync.models import ChatMessage, ChatMessageBlock


class ChatPushAPITests(APITestCase):
    url = '/api/v1/ai/chat/sync/push/'

    def setUp(self):
        self.user = get_user_model().objects.create_user(username='sync-user')
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {AccessToken.for_user(self.user)}')
        ids = {'thread_id': str(uuid4()), 'client_message_id': str(uuid4())}
        self.message = dict(ids, role='assistant', delivery_state='sent',
                            created_at='2026-01-01T00:00:00Z', blocks=[])
        self.update = dict(ids, block={
            'id': str(uuid4()), 'kind': 'taskCards', 'node_role': 'toolPresentation',
            'payload': {'task_cards': {'_0': []}},
        })

    def push(self, payload, legacy=False):
        if legacy:
            return self.client.post(self.url, json.dumps(payload),
                                    content_type='application/x-www-form-urlencoded; charset=utf-8')
        return self.client.post(self.url, payload, format='json')

    def check_ack(self, response, messages, updates):
        self.assertEqual(response.status_code, 200, response.data)
        ack = response.data['data']
        self.assertEqual(len(ack['accepted_messages']), messages)
        self.assertEqual(len(ack['accepted_block_updates']), updates)
        if updates:
            self.assertEqual(ack['accepted_block_updates'][0]['block_id'], self.update['block']['id'])
            self.assertTrue(ChatMessageBlock.objects.filter(
                pk=self.update['block']['id'], message__client_message_id=self.message['client_message_id']
            ).exists())

    def test_message_then_block_only_and_retry(self):
        self.check_ack(self.push({'messages': [self.message]}), 1, 0)
        for _ in range(2):
            self.check_ack(self.push({'block_updates': [self.update]}), 0, 1)
        self.assertEqual(ChatMessage.objects.count(), 1)
        self.assertEqual(ChatMessageBlock.objects.count(), 1)

    def test_combined(self):
        self.check_ack(self.push({'messages': [self.message], 'block_updates': [self.update]}), 1, 1)

    def test_legacy_form_header(self):
        self.check_ack(self.push({'messages': [self.message]}, legacy=True), 1, 0)
        self.check_ack(self.push({'block_updates': [self.update]}, legacy=True), 0, 1)

    def test_empty(self):
        for payload in ({}, {'block_updates': []}, {'messages': []}):
            self.check_ack(self.push(payload), 0, 0)

    def test_invalid_or_missing_parent(self):
        self.assertEqual(self.push({'block_updates': 'bad'}).status_code, 400)
        self.assertEqual(self.push({'block_updates': [self.update]}).status_code, 404)
        self.assertFalse(ChatMessageBlock.objects.exists())

    def test_malformed_json_rejected_under_both_content_types(self):
        for content_type in ('application/json', 'application/x-www-form-urlencoded'):
            with self.subTest(content_type=content_type):
                response = self.client.post(self.url, '{"block_updates":', content_type=content_type)
                self.assertEqual(response.status_code, 400)

    def test_combined_failure_rolls_back_message(self):
        update = dict(self.update, client_message_id=str(uuid4()))
        response = self.push({'messages': [self.message], 'block_updates': [update]})
        self.assertEqual(response.status_code, 404)
        self.assertFalse(ChatMessage.objects.exists())
        self.assertFalse(ChatMessageBlock.objects.exists())
