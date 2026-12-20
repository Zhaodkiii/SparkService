import hashlib
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import quote
from uuid import uuid4

import oss2
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase


@override_settings(ALLOWED_HOSTS=['*'], ALIYUN_ACCESS_KEY_ID='local', ALIYUN_ACCESS_KEY_SECRET='local',
                   LEGACY_SPARK_UPLOAD_HOST='', SECRET_KEY='offline-fixture-only')
class LegacyPutTests(APITestCase):
    host = 'api.dreamwhale.top'
    sts = '/api/v1/oss/sts/credentials/'
    register = '/api/v1/files/register/'
    content = b'example'
    digest = hashlib.md5(content, usedforsecurity=False).hexdigest()

    def setUp(self):
        self.user = get_user_model().objects.create_user(username='legacy')
        self.client.force_authenticate(self.user)
        self.client.defaults['HTTP_HOST'] = self.host
        self.uid = str(uuid4()).upper()
        self.name = '旅行 图片.jpg'
        self.key = f'SparkClient/20261221/{self.uid}/{self.name}'
        self.canonical = self.key.replace('SparkClient/', f'SparkClient/users/{self.user.pk}/')
        self.payload = dict(file_uuid=self.uid, original_name=self.name, file_size=len(self.content),
                            mime_type='image/jpeg', file_path=self.key, object_key=self.key,
                            file_md5=self.digest, business_type='health')
        self.creds = self.client.get(self.sts).json()['data']

    def signed(self, md5=None):
        c = self.creds
        req = oss2.http.Request('PUT', c['endpoint'] + '/' + quote(self.key),
                                headers={'Content-Type': 'image/jpeg'})
        if md5:
            req.headers['Content-MD5'] = md5
        oss2.StsAuth(c['access_key_id'], c['access_key_secret'], c['security_token'])._sign_request(
            req, c['bucket_name'], self.key)
        return {'HTTP_' + k.upper().replace('-', '_'): v for k, v in req.headers.items()
                if k.lower() != 'content-type'}

    def put(self, **headers):
        return self.client.put('/' + quote(self.key), self.content, content_type='image/jpeg', **headers)

    @patch('file_manager.legacy_upload.attachment_bucket')
    def test_put_registration_and_download(self, factory):
        self.assertEqual(self.creds['endpoint'], 'https://' + self.host)
        storage = factory.return_value
        storage.put_object.return_value = SimpleNamespace(crc=123, request_id='r1')
        storage.head_object.return_value = SimpleNamespace(content_length=len(self.content), etag=self.digest.upper())
        response = self.put(**self.signed())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['x-oss-hash-crc64ecma'], '123')
        self.assertEqual(response['ETag'], '"' + self.digest.upper() + '"')
        args = storage.put_object.call_args
        self.assertEqual(args.args, (self.canonical, self.content))
        self.assertEqual(args.kwargs['headers']['x-oss-forbid-overwrite'], 'true')
        self.assertEqual(args.kwargs['headers']['x-oss-object-acl'], 'private')
        r = self.client.post(self.register, self.payload, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        storage.head_object.assert_called_once_with(self.canonical)
        data = r.json()['data']
        self.assertEqual(data['object_key'], self.canonical)
        self.assertIn('Signature=', data['file_path'])
        self.assertIn('Signature=', self.client.get('/api/v1/files/').json()['data'][0]['file_path'])
        self.assertEqual(self.client.post(self.register, self.payload, format='json').status_code, 409)

    @patch('file_manager.legacy_upload.attachment_bucket')
    def test_reject_tampering_expired_ticket_and_wrong_methods(self, factory):
        headers = self.signed()
        self.assertEqual(self.put().status_code, 403)
        self.assertEqual(self.client.get('/' + quote(self.key), **headers).status_code, 405)
        self.assertEqual(self.client.delete('/' + quote(self.key), **headers).status_code, 405)
        with patch('time.time', return_value=time.time() + 901):
            self.assertEqual(self.put(**self.signed()).status_code, 403)
        self.key += 'a'
        self.assertEqual(self.put(**headers).status_code, 403)
        self.key = self.canonical
        self.assertEqual(self.put(**self.signed()).status_code, 400)
        factory.assert_not_called()

    @patch('file_manager.legacy_upload.attachment_bucket')
    def test_cannot_claim_foreign_or_mismatched_file(self, factory):
        other = get_user_model().objects.create_user(username='other')
        self.client.force_authenticate(other)
        storage = factory.return_value
        storage.head_object.side_effect = oss2.exceptions.NoSuchKey(404, {}, b'', {})
        self.assertEqual(self.client.post(self.register, self.payload, format='json').status_code, 403)
        storage.head_object.assert_called_once_with(self.key.replace('SparkClient/', f'SparkClient/users/{other.pk}/'))
        storage.head_object.side_effect = None
        storage.head_object.return_value = SimpleNamespace(content_length=len(self.content), etag='wrong')
        self.assertEqual(self.client.post(self.register, self.payload, format='json').status_code, 403)

    @patch('file_manager.oss_sts_views.get_sts_credentials', return_value={'direct': True})
    def test_modern_client_and_untrusted_host_do_not_use_legacy_adapter(self, sts):
        self.assertTrue(self.client.get(self.sts, HTTP_X_BUNDLE_ID='cn.Zhaodk.Health').json()['data']['direct'])
        self.assertTrue(self.client.get(self.sts, HTTP_HOST='other.example').json()['data']['direct'])
        sts.assert_called_with(object_prefix=f'SparkClient/users/{self.user.pk}/')

    @override_settings(ALIYUN_OSS_ENDPOINT='', ALIYUN_OSS_REGION='cn-shanghai')
    def test_default_region_and_historical_url(self):
        from .url_utils import managed_file_download_url

        base = 'https://test-bucket.oss-cn-shanghai.aliyuncs.com/'
        record = SimpleNamespace(user_id=self.user.pk, object_key=self.key)
        self.assertTrue(managed_file_download_url(record).startswith(base))
        record.object_key = self.canonical
        self.assertTrue(managed_file_download_url(record).startswith(base))

    @patch('file_manager.legacy_upload.attachment_bucket')
    def test_md5_and_no_overwrite(self, factory):
        self.assertEqual(self.put(**self.signed('invalid')).status_code, 400)
        factory.assert_not_called()
        storage = factory.return_value
        storage.put_object.side_effect = oss2.exceptions.ServerError(409, {}, b'', {})
        self.assertEqual(self.put(**self.signed()).status_code, 409)
        self.assertEqual(storage.put_object.call_count, 1)

    @patch('file_manager.legacy_upload.attachment_bucket')
    def test_chat_legacy_url_and_authenticated_sync_refresh(self, factory):
        from django.utils import timezone
        from chat_sync.models import ChatMessage, ChatThread
        from .models import ManagedFile

        factory.return_value.head_object.return_value = SimpleNamespace(
            content_length=len(self.content), etag=self.digest.upper())
        self.payload.update(business_type='chat_attachment', business_id=str(uuid4()))
        result = self.client.post(self.register, self.payload, format='json')
        self.assertEqual(result.status_code, 201)
        data = result.json()['data']
        path = '/' + data['object_key']
        self.assertTrue(path.startswith('/SparkClient/chat/'))
        # SparkClient builds its own bucket.endpoint URL for chat images.
        host = self.creds['bucket_name'] + '.' + self.host
        self.client.force_authenticate(None)
        r = self.client.get(path, HTTP_HOST=host)
        self.assertEqual(r.status_code, 302)
        self.assertIn('Signature=', r['Location'])
        self.assertIn('no-store', r['Cache-Control'])
        self.assertEqual(self.client.get(path + 'x', HTTP_HOST=host).status_code, 404)
        with patch('time.time', return_value=time.time() + 601):
            self.assertEqual(self.client.get(path, HTTP_HOST=host).status_code, 404)

        other = get_user_model().objects.create_user(username='other-chat')
        other_file = ManagedFile.objects.create(user=other, original_name='secret',
            object_key=f'SparkClient/users/{other.pk}/secret')
        other_file.business_relations.create(user=other, business_type='chat_attachment')
        thread = ChatThread.objects.create(user=self.user)
        attachments = [{'fileId': data['id'], 'url': 'https://' + host + path},
                       {'file_id': other_file.pk}, {'file_id': 2**80}, {'text': 'untouched'}]
        msg = ChatMessage.objects.create(user=self.user, thread=thread, role='user',
            client_message_id=uuid4(), server_message_id='local', created_at=timezone.now(),
            metadata={'attachments': attachments})
        self.client.force_authenticate(self.user)
        with patch('time.time', return_value=time.time() + 601):
            items = self.client.get('/api/v1/ai/chat/sync/pull/').json()['data']['messages'][0]['attachments']
        self.assertIn('Signature=', items[0]['url'])
        self.assertEqual(items[1:], attachments[1:])
        msg.refresh_from_db()
        self.assertEqual(msg.metadata['attachments'], attachments)
        modern = self.client.get('/api/v1/files/', HTTP_X_BUNDLE_ID='cn.Zhaodk.Health')
        self.assertEqual(modern.json()['data'][0]['object_key'], self.canonical)
        ManagedFile.objects.get(pk=data['id']).soft_delete()
        self.assertEqual(self.client.get(path, HTTP_HOST=host).status_code, 404)

    def test_private_medical_etag_does_not_keep_expired_urls(self):
        from .models import ManagedFile
        from .business_relations import bind_file_to_business
        from medical.models import HealthExamReport

        member = self.client.post('/api/v1/medical/members/', {
            'name': '测试', 'gender': 'male', 'relationship': 'self'}, format='json').json()['data']
        report = HealthExamReport.objects.create(user=self.user, member_id=member['id'],
                                                institution_name='test', report_no='1')
        file = ManagedFile.objects.create(user=self.user, original_name=self.name, object_key=self.canonical)
        bind_file_to_business(self.user, file, 'health_exam_report', report.id)
        path = f"/api/v1/medical/members/{member['id']}/complete-data/"
        now = time.time()
        with patch('time.time', return_value=now):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200)
            self.assertIn(b'Signature=', r.content)
            self.assertIn('must-revalidate', r['Cache-Control'])
            self.assertEqual(self.client.get(path, HTTP_IF_NONE_MATCH=r['ETag']).status_code, 304)
        with patch('time.time', return_value=now + 601):
            fresh = self.client.get(path, HTTP_IF_NONE_MATCH=r['ETag'])
        self.assertEqual(fresh.status_code, 200)
        self.assertNotEqual(fresh['ETag'], r['ETag'])
        self.assertNotEqual(fresh.content, r.content)
