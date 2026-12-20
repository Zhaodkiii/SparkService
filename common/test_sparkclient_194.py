"""Frozen Reference routes and legacy sessions, with no new client headers."""
import json
from pathlib import Path
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import get_resolver, resolve
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import SocialIdentity
from accounts.services.device_session_service import DeviceSessionService


class ReferenceRouteTests(SimpleTestCase):
    def test_sparkclient_swift_paths_resolve(self):
        # c7b4b60f Swift strings with representative IDs, including NutritionAPI's
        # relative URLs. LocalServerOCREngine uses an independent, disabled server.
        paths = (Path(__file__).parent / 'fixtures/sparkclient_c7b4b60f.txt').read_text().splitlines()
        self.assertEqual(len(set(paths)), 117)
        for path in paths:
            with self.subTest(path=path):
                self.assertTrue(callable(resolve(path).func))

    def test_premerge_api_handlers_and_methods_still_available(self):
        expected = json.loads((Path(__file__).parent / 'fixtures/reference_1c671029.json').read_text())
        self.assertEqual(len(expected), 222)

        def walk(resolver, prefix=''):
            for entry in resolver.url_patterns:
                key = prefix + str(entry.pattern)
                if hasattr(entry, 'url_patterns'):
                    yield from walk(entry, key)
                elif key in expected:
                    yield key, entry.callback

        seen = set()
        for key, callback in walk(get_resolver()):
            with self.subTest(path=key):
                self.assertNotIn(key, seen)
                seen.add(key)
                handler = getattr(callback, 'cls', None) or getattr(callback, 'view_class', None) or callback
                old_class, methods = expected[key]
                self.assertEqual(handler.__module__ + '.' + handler.__name__, old_class)
                for method in methods.lower().split(','):
                    if hasattr(callback, 'actions'):
                        self.assertIn(method, callback.actions)
                    elif method != '核对函数':
                        self.assertTrue(callable(getattr(handler, method, None)), method)
        self.assertEqual(set(expected) - seen, set())


class SparkClient194Tests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = get_user_model().objects.create_user(username='existing-health', email='user@example.test')
        self.bundle = 'cn.Zhaodk.Health'
        self.device = str(uuid4())
        self.context = {'device_id': self.device, 'bundle_id': self.bundle}
        SocialIdentity.objects.create(user=self.user, bundle_id=self.bundle, provider='email',
                                      provider_uid=self.user.email)
        self.session = DeviceSessionService.activate_session_on_login(user=self.user, **self.context)
        # Recreate 1c671029 claims directly. No identity_scope, new header or push environment.
        token = RefreshToken.for_user(self.user)
        token.payload.update(self.context, device_session_id=self.session.id,
                             session_version=self.session.session_version)
        self.session.refresh_jti = token['jti']
        self.session.save(update_fields=['refresh_jti'])
        self.refresh = str(token)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + str(token.access_token))

    def get(self, route):
        result = self.client.get('/api/v1/' + route)
        self.assertEqual(result.status_code, 200, route)
        self.assertEqual(result.json()['code'], 0, route)
        return result.json()['data']

    def test_signed_in_without_new_headers(self):
        self.assertEqual(self.get('auth/session/')['user_id'], self.user.pk)
        self.get('accounts/identities/?bundle_id=' + self.bundle)
        self.get('files/')
        self.get('medical/members/')
        self.get('nutrition/health/')
        self.get('ai/trial/status/')
        subscription = self.get('subscriptions/me/')
        for key in ('is_pro', 'effective_source', 'sync_state', 'sources'):
            self.assertIn(key, subscription)
        self.assertFalse(subscription['is_pro'])
        for route in ('billing/bootstrap/', 'support/tickets/'):
            self.assertEqual(self.client.get('/api/v1/' + route).status_code, 403)

    def test_refresh_rotate_read_logout(self):
        self.client.credentials()
        body = dict(self.context, refresh_token=self.refresh)
        response = self.client.post('/api/v1/auth/token/refresh/', body, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.data['refresh_token'], self.refresh)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + response.data['access_token'])
        self.get('medical/members/')
        self.assertEqual(self.client.post('/api/v1/auth/logout/').status_code, 200)
        self.assertEqual(self.client.get('/api/v1/medical/members/').status_code, 401)
        self.client.credentials()
        for refresh in (self.refresh, response.data['refresh_token']):
            body['refresh_token'] = refresh
            self.assertEqual(self.client.post('/api/v1/auth/token/refresh/', body, format='json').status_code, 401)

    def test_device_profile_update_without_environment_preserves_token(self):
        data = dict(self.context, user_id=self.user.pk, bundle_identifier=self.bundle,
                    platform='iOS', app_version='1.9.4', build_version='194', notifications_enabled=True)
        for extra in ({'push_token': 'ab' * 32}, {}):
            response = self.client.post('/api/v1/device/register/', {**data, **extra}, format='json')
            self.assertEqual(response.status_code, 200)
        self.session.trusted_device.refresh_from_db()
        self.assertEqual(self.session.trusted_device.push_token, 'ab' * 32)

    def test_old_version_check_and_update_action_ignore_travel_release(self):
        from app_version.models import AppVersionConfig, UpdateActionLog
        self.client.credentials()
        AppVersionConfig.objects.create(platform='iOS', latest_version='1.9.5',
                                        download_url='https://health.example.test')
        AppVersionConfig.objects.create(platform='iOS', bundle_id='cn.zhaodk.TravelDiary',
                                        latest_version='99.0', force_update_min_version='9.9',
                                        download_url='https://travel.example.test')
        context = dict(self.context, platform='iOS')
        response = self.client.get('/api/v1/version/check/', dict(
            context, version='1.9.4', build='194', channel='production', system_version='18.0'))
        result = response.json()['data']
        self.assertTrue(result['hasUpdate'])
        self.assertFalse(result['forceUpdate'])
        self.assertEqual(result['downloadUrl'], 'https://health.example.test')
        action = self.client.post('/api/v1/version/action/', dict(
            context, check_log_id=result['checkLogId'], action='later_clicked'), format='json')
        self.assertTrue(action.json()['data']['success'])
        self.assertEqual(UpdateActionLog.objects.get().check_log_id, result['checkLogId'])

    def test_report_save_and_create_use_same_workflow_and_member_permissions(self):
        from medical.models import ExaminationReport

        member = self.client.post('/api/v1/medical/members/', {
            'name': '测试', 'gender': 'male', 'relationship': 'self'}, format='json').json()['data']
        payload = dict(member=member['id'], item_name='血常规', category='laboratory',
                       performed_at='2026-12-20T08:00:00Z', details=[], file_ids=[])
        for suffix in ('save', 'create'):
            path = '/api/v1/medical/workflows/medical-reports/' + suffix + '/'
            result = self.client.post(path, payload, format='json')
            self.assertEqual(result.status_code, 201, result.content)
            self.assertTrue(ExaminationReport.objects.filter(
                pk=result.json()['data']['id'], user=self.user, member_id=member['id']).exists())
            other = APIClient()
            other.force_authenticate(get_user_model().objects.create_user(username='other-'+suffix))
            self.assertEqual(other.post(path, payload, format='json').status_code, 403)
            bad = dict(payload, details=[{'result_at': 'invalid-date'}])
            self.assertEqual(self.client.post(path, bad, format='json').status_code, 400)
        self.assertEqual(ExaminationReport.objects.count(), 2)
