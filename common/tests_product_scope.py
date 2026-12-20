"""Black-box checks through real JWT authentication, without external services."""
from types import SimpleNamespace
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import resolve
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import SocialIdentity
from accounts.services.identity_scope_service import IdentityScopeService as Scope
from app_version.models import AppVersionConfig
from file_manager.business_access import user_can_access_file
from file_manager.business_relations import files_for_business, files_for_businesses, relation_fingerprint
from file_manager.models import ManagedFile, ManagedFileBusinessRelation
from file_manager.scope import attachment_prefix, valid_attachment_key
from notification_center.channels import apns_settings, binding_overview, mail_settings, permitted_device, sms_settings


class ProductBoundaryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.health = get_user_model().objects.create_user(username='health')
        cls.travel = get_user_model().objects.create_user(username='travel', password='local-test')
        SocialIdentity.objects.create(user=cls.travel, provider='email',
                                      provider_uid='travel@example.test', bundle_id=Scope.TRAVEL)

    def setUp(self):
        self.client = APIClient()

    def login_travel(self):
        login = self.client.post('/api/v1/auth/token/', {
            'username':'travel', 'password':'local-test', 'bundle_id':Scope.TRAVEL,
            'device_id':'test-installation',
        }, format='json')
        self.assertEqual(login.status_code, 200, login.data)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+login.data['access_token'])

    def test_archived_import_is_not_a_legacy_health_account(self):
        from accounts.models import TravelImportMap
        from backoffice.scope import users_for_scopes

        archived = get_user_model().objects.create(username='closed', is_active=False)
        TravelImportMap.objects.create(batch_id='local', model_label='auth.user', source_pk='87',
                                       target_pk=str(archived.pk), identity_scope=Scope.TRAVEL)
        self.assertEqual(Scope.scope_for_user(archived), Scope.TRAVEL)
        for domain in (Scope.TRAVEL, Scope.HEALTH):
            for users in (Scope.scoped_users(domain), users_for_scopes(get_user_model().objects.all(), {domain})):
                self.assertEqual(users.filter(pk=archived.pk).exists(), domain == Scope.TRAVEL)
                self.assertEqual(users.filter(pk=self.health.pk).exists(), domain == Scope.HEALTH)

    def test_travel_session_cannot_enter_health(self):
        self.login_travel()
        self.assertEqual(self.client.get('/api/v1/files/').status_code, 200)
        self.assertEqual(self.client.get('/api/v1/support/tickets/').status_code, 200)
        for path in ('/api/v1/ai/config/bootstrap/', '/api/v1/medical/members/'):
            self.assertEqual(self.client.get(path).status_code, 403, path)
        self.assertEqual(self.client.get('/api/v1/files/', HTTP_X_BUNDLE_ID=Scope.HEALTH).status_code, 403)

    def test_unregistered_bundle_in_signed_token_is_denied(self):
        token = AccessToken.for_user(self.health)
        token['bundle_id'] = 'unknown.app'
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+str(token))
        self.assertEqual(self.client.get('/api/v1/files/').status_code, 403)

    def test_material_categories_use_separate_admin_and_client_permissions(self):
        path = '/api/v1/materials/manage/active-categories/'
        admin = get_user_model().objects.create_superuser(username='category-admin', password='test')
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+str(AccessToken.for_user(admin)))
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/api/v1/materials/categories/').status_code, 403)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+str(AccessToken.for_user(self.health)))
        self.assertEqual(self.client.get(path).status_code, 403)
        self.client.credentials()
        self.login_travel()
        self.assertEqual(self.client.get('/api/v1/materials/categories/').data, response.data)
        self.assertEqual(self.client.get(path).status_code, 403)

    def test_health_token_cannot_enter_travel(self):
        token = AccessToken.for_user(self.health)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+str(token))
        for path in ('billing/bootstrap/', 'support/tickets/', 'print/orders/', 'diary-presets/catalog/',
                     'ai-runtime/manifest/', 'materials/items/', 'fonts/families/', 'billing/manage/transactions/'):
            self.assertEqual(self.client.get('/api/v1/'+path).status_code, 403, path)

    def test_travel_no_legacy_token(self):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+str(AccessToken.for_user(self.travel)))
        self.assertEqual(self.client.get('/api/v1/files/').status_code, 403)

    def test_mixed_identifiers_fail_before_auth(self):
        for value in (Scope.HEALTH, 'unknown.app'):
            result = self.client.post('/api/v1/auth/password/login/', {'bundle_id': value},
                                      HTTP_X_BUNDLE_ID=Scope.TRAVEL, format='json')
            self.assertEqual(result.status_code, 400)
            self.assertEqual(result.json()['msg'], 'bundle_id_conflict_or_unknown')

    def test_health_default_update_does_not_force_travel_upgrade(self):
        AppVersionConfig.objects.create(platform='iOS',latest_version='99.0',is_active=True,
                                        force_update_min_version='88.0',download_url='https://health.example.test')
        response = self.client.get('/api/v1/version/check/', {'platform':'iOS','version':'1.0',
                                 'device_id':'fixture'}, HTTP_X_BUNDLE_ID=Scope.TRAVEL)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['data']['hasUpdate'])

    def test_same_business_id_and_uuid_paths_stay_private(self):
        files=[]
        for user in (self.health,self.travel):
            file = ManagedFile.objects.create(user=user, original_name='photo.jpg')
            ManagedFileBusinessRelation.objects.create(file=file,user=user,business_type='diary',business_id='same')
            files.append(file)
        self.assertFalse(user_can_access_file(self.travel, files[0]))
        self.assertFalse(user_can_access_file(self.health, files[1]))
        self.assertEqual(list(files_for_business(self.travel,'diary','same')),files[1:])
        specs = [('diary',['same'])]
        self.assertEqual(list(files_for_businesses(self.travel,specs)),files[1:])
        self.assertEqual([pk for pk,_ in relation_fingerprint(self.travel,specs)], [files[1].pk])
        prefix = attachment_prefix(self.travel)
        self.assertTrue(valid_attachment_key(self.travel,prefix+'20261220/photo.jpg'))
        self.assertFalse(valid_attachment_key(self.health,prefix+'photo.jpg'))
        self.assertFalse(valid_attachment_key(self.travel,prefix+'../other/photo.jpg'))

    @patch('file_manager.oss_sts_views.get_sts_credentials', return_value={})
    def test_shared_sts_selects_authenticated_owner(self, credentials):
        self.login_travel()
        self.client.get('/api/v1/oss/sts/credentials/')
        credentials.assert_called_once_with(object_prefix=attachment_prefix(self.travel))

    @override_settings(ALIYUN_ACCESS_KEY_ID='test', ALIYUN_ACCESS_KEY_SECRET='test',
                       ALIYUN_OSS_BUCKET='test-bucket', ALIYUN_OSS_ENDPOINT='oss.example.invalid')
    def test_private_download_ignores_supplied_url_and_requires_correct_owner(self):
        from file_manager.url_utils import managed_file_download_url
        for user in (self.travel, self.health):
            item = SimpleNamespace(object_key=attachment_prefix(user)+'report.pdf',
                                   user_id=user.pk, file_path='https://wrong.example.test')
            url = managed_file_download_url(item)
            self.assertTrue(url.startswith('https://test-bucket.oss.example.invalid/'))
            self.assertIn('Signature=', url)
            with override_settings(ALIYUN_ACCESS_KEY_SECRET=''):
                self.assertEqual(managed_file_download_url(item), '')
            item.user_id += 1
            self.assertEqual(managed_file_download_url(item), '')

    def test_route_roots(self):
        for root in ('auth/session','device/register','deactivation','otp/phone/request','otp/email/request'):
            self.assertTrue(resolve('/api/v1/'+root+'/').func.__module__.startswith('accounts.'))


class ChannelBindingTests(TestCase):
    def test_unconfigured_travel_rejects_wrong_provider(self):
        self.assertFalse(sms_settings(Scope.TRAVEL))
        self.assertFalse(mail_settings(Scope.TRAVEL))
        self.assertFalse(apns_settings(Scope.TRAVEL,'production'))
        device = SimpleNamespace(bundle_id=Scope.HEALTH,bundle_identifier=Scope.HEALTH)
        self.assertFalse(permitted_device(device, Scope.TRAVEL))
        device.bundle_identifier=Scope.TRAVEL
        self.assertFalse(permitted_device(device, Scope.HEALTH))

    @override_settings(APP_CHANNEL_BINDINGS={Scope.HEALTH:{'apns':'shared'}, Scope.TRAVEL:{'apns':'shared','sms':'travel'}},
                       CHANNEL_PROFILES={'shared':{'channel':'apns','environments':['production']},
                                         'travel':{'channel':'sms','sign':'sample','otp':'test-code'}})
    @patch.dict('os.environ',{'APNS_KEY_ID':'fake-key','APNS_TEAM_ID':'fake-team','APNS_AUTH_KEY_PATH':'private-path'})
    def test_bind_once_and_reuse_without_exposing_secret(self):
        self.assertEqual(apns_settings(Scope.TRAVEL), apns_settings(Scope.HEALTH))
        self.assertFalse(apns_settings(Scope.TRAVEL,'sandbox'))
        self.assertEqual(sms_settings(Scope.TRAVEL)['otp'],'test-code')
        summary = str(binding_overview())
        self.assertNotIn('private-path',summary)
        self.assertNotIn('fake-key',summary)
