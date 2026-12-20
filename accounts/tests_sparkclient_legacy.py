"""SparkClient 1.9.4 (c7b4b60f) wire formats, without X-Bundle-ID."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AccountDeactivation, EmailOTP, SocialIdentity
from accounts.services.identity_scope_service import IdentityScopeService as Scope
from common.exceptions import APIError


@override_settings(APPLE_ALLOWED_BUNDLE_IDS=[Scope.HEALTH])
class LegacyMobileTests(TestCase):
    email = "legacy-spark@example.test"
    device = "legacy-194-install"
    password = "synthetic-password"
    mobile = {"bundle_id": Scope.HEALTH, "device_id": device}

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="legacy", email=self.email, password=self.password)
        self.identity = SocialIdentity.objects.create(
            user=self.user, provider="email", provider_uid=self.email, bundle_id=Scope.HEALTH,
        )
        for name in ("accounts.services.login_service.RevenueCatIdentityService.ensure_identity",
                     "accounts.services.login_service.TrialService.try_grant_auto_trial_for_login_device",
                     "accounts.services.device_service.TrialService.try_grant_auto_trial_for_login_device"):
            self.enterContext(patch(name))
        self.enqueue = self.enterContext(patch("accounts.deactivation.views.process_deactivation_task.delay"))
        self.send = self.enterContext(patch(
            "accounts.services.otp_service.NotificationCenterService.send_email_otp",
            return_value=(True, "", "stub"),
        ))

    def post(self, path, payload, **headers):
        return self.client.post("/api/v1/" + path + "/", payload, format="json", **headers)

    def login(self, mobile=None):
        response = self.post("auth/password/login", {
            **(mobile or self.mobile), "identifier": self.email, "password": self.password,
        })
        self.assertEqual(response.status_code, 200)
        data = response.data["data"]
        self.assertTrue({"user_id", "access_token", "refresh_token", "expires_in", "token_type"} <= data.keys())
        self.auth = {"HTTP_AUTHORIZATION": "Bearer " + data["access_token"]}
        return data

    def issue(self, mobile=None, scene="login", **headers):
        result = self.post("otp/email/request", {
            **(mobile or self.mobile), "email": self.email, "provider_uid": "", "scene": scene,
        }, **headers)
        self.assertEqual(result.status_code, 200)
        self.proof = {"type": "email", "otp_id": result.data["data"]["otp_id"],
                      "code": self.send.call_args.kwargs["code"]}
        return EmailOTP.objects.get(otp_id=self.proof["otp_id"])

    def deactivate(self, **headers):
        return self.post("deactivation", {
            "immediate_deactivation": True, "data_retention_days": 30, "anonymize_personal_data": True,
            "delete_related_data": True, "verification": self.proof,
        }, **headers)

    def denied(self, **headers):
        self.assertGreaterEqual(self.deactivate(**headers).status_code, 400)
        self.assertFalse(AccountDeactivation.objects.exists())
        self.enqueue.assert_not_called()

    def test_legacy_email_after_login_and_refresh_single_use(self):
        data = self.login()
        otp = self.issue()
        self.assertTrue(otp.legacy_session_binding)
        self.denied()
        self.denied(**self.auth, HTTP_X_BUNDLE_ID=Scope.HEALTH)
        refresh = data["refresh_token"]
        result = self.post("auth/token/refresh", {**self.mobile, "refresh_token": refresh, "refresh": refresh})
        self.assertEqual(result.status_code, 200)
        self.assertTrue({"user_id", "access_token", "refresh_token", "token_type"} <= result.data.keys())
        auth = {"HTTP_AUTHORIZATION": "Bearer " + result.data["access_token"]}
        self.assertEqual(self.deactivate(**auth).status_code, 202)
        self.assertEqual(AccountDeactivation.objects.get().user, self.user)
        self.assertGreaterEqual(self.deactivate(**auth).status_code, 400)
        self.enqueue.assert_called_once()
        otp.refresh_from_db()
        self.assertIsNotNone(otp.used_at)

    def test_new_header_on_issuance_does_not_grant_legacy_fallback(self):
        self.login()
        self.assertFalse(self.issue(HTTP_X_BUNDLE_ID=Scope.HEALTH).legacy_session_binding)
        self.denied(**self.auth)

    def test_relogin_on_same_device_invalidates_binding(self):
        self.login()
        self.issue()
        self.login()
        self.denied(**self.auth)

    def test_otp_before_session_is_login_only(self):
        self.assertFalse(self.issue().legacy_session_binding)
        self.login()
        self.denied(**self.auth)

    def test_otp_consumed_for_login_cannot_deactivate(self):
        self.login()
        self.issue()
        result = self.post("otp/email/verify", {
            **self.mobile, "email": self.email, "otp_id": self.proof["otp_id"],
            "code": self.proof["code"], "device_secret": "",
        })
        self.assertEqual(result.status_code, 200)
        self.denied(HTTP_AUTHORIZATION="Bearer " + result.data["data"]["access_token"])

    def test_missing_binding_or_wrong_installation(self):
        self.login()
        self.assertFalse(self.issue({**self.mobile, "device_id": "unrelated"}).legacy_session_binding)
        self.denied(**self.auth)
        self.identity.delete()
        self.assertFalse(self.issue().legacy_session_binding)
        self.denied(**self.auth)

    def test_travel_login_never_qualifies(self):
        self.identity.bundle_id = Scope.TRAVEL
        self.identity.save()
        mobile = {**self.mobile, "bundle_id": Scope.TRAVEL}
        self.login(mobile)
        self.assertFalse(self.issue(mobile).legacy_session_binding)
        self.denied(**self.auth)

    def test_wrong_attempt_persists_expired_code_rejected(self):
        self.login()
        otp = self.issue()
        code = self.proof["code"]
        self.proof["code"] = "not-the-code"
        self.denied(**self.auth)
        otp.refresh_from_db()
        self.assertEqual(otp.attempts, 1)
        self.proof["code"] = code
        otp.expires_at = timezone.now() - timedelta(seconds=1)
        otp.save()
        self.denied(**self.auth)

    def test_scheduling_failure_rolls_back_consumption(self):
        self.login()
        otp = self.issue()
        with patch("accounts.services.deactivation_service.DeactivationService.request_deactivation",
                   side_effect=APIError("blocked", code=40984, status_code=409)):
            self.denied(**self.auth)
        otp.refresh_from_db()
        self.assertIsNone(otp.used_at)

    def test_new_deactivation_uses_its_own_scene(self):
        self.login()
        headers = {**self.auth, "HTTP_X_BUNDLE_ID": Scope.HEALTH}
        self.assertFalse(self.issue(scene="account_deactivation", **headers).legacy_session_binding)
        self.assertEqual(self.deactivate(**headers).status_code, 202)

    def test_legacy_device_login_registration_identity_and_logout(self):
        body = {**self.mobile, "bundle_identifier": Scope.HEALTH, "platform": "ios",
                "app_version": "1.9.4", "build_version": "194", "system_version": "18.0",
                "device_model": "iPhone", "device_model_name": "phone", "device_name": "test",
                "screen_size": "390x844", "screen_scale": 3, "time_zone": "Asia/Shanghai",
                "language_code": "zh", "region_code": "CN", "country_code": "CN", "is_simulator": False}
        self.assertEqual(self.post("device/register", body).status_code, 200)
        login = self.post("auth/device/login", {**self.mobile, "device_secret": "local-test-device-secret"})
        self.assertEqual(login.status_code, 200)
        data = login.data["data"]
        self.assertTrue(data["is_device_account"])
        headers = {"HTTP_AUTHORIZATION": "Bearer " + data["access_token"]}
        result = self.post("device/register", {**body, "user_id": data["user_id"]}, **headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data["data"]["bundle_id"], Scope.HEALTH)
        self.assertEqual(self.client.get("/api/v1/auth/session/", **headers).status_code, 200)
        identities = self.client.get("/api/v1/accounts/identities/", {"bundle_id": Scope.HEALTH}, **headers)
        self.assertEqual(identities.status_code, 200)
        self.assertTrue({"account_id", "bundle_id", "identity_scope", "identities"} <= identities.data["data"].keys())
        self.assertEqual(self.post("auth/logout", {}, **headers).status_code, 200)

    @patch("accounts.services.login_service.AppleIdentityService.verify_identity_token")
    def test_legacy_apple_login_and_deactivation(self, verify):
        verify.return_value = ({"sub": "legacy-sub", "email": "apple@example.test"}, Scope.HEALTH)
        login = self.post("auth/apple/login", {
            **self.mobile, "identity_token": "stub", "user": "legacy-sub",
            "authorization_code": "test", "device_secret": "",
        })
        self.assertEqual(login.status_code, 200)
        headers = {"HTTP_AUTHORIZATION": "Bearer " + login.data["data"]["access_token"]}
        self.proof = {"type": "apple", "identity_token": "stub", "authorization_code": "test",
                      "user_identifier": "legacy-sub"}
        self.assertEqual(self.deactivate(**headers).status_code, 202)
        self.assertEqual(verify.call_args.kwargs["audiences"], [Scope.HEALTH])

    @override_settings(OTP_WHITELIST_PHONES=[])
    @patch("accounts.services.otp_service.NotificationCenterService.send_phone_otp",
           return_value=(True, "", "stub"))
    def test_legacy_phone_deactivation(self, send):
        phone = "+8613800138000"
        SocialIdentity.objects.create(user=self.user, provider="phone", provider_uid=phone, bundle_id=Scope.HEALTH)
        self.login()
        response = self.post("otp/phone/request", {
            **self.mobile, "phone_number": phone, "provider_uid": "",
            "user_id": self.user.id, "scene": "account_deactivation",
        }, **self.auth)
        self.assertEqual(response.status_code, 200)
        self.proof = {"type": "phone", "otp_id": response.data["data"]["otp_id"],
                      "code": send.call_args.kwargs["code"]}
        self.assertEqual(self.deactivate(**self.auth).status_code, 202)

    def test_legacy_identity_verification_ticket(self):
        self.login()
        body = {**self.mobile, "provider": "email", "purpose": "bind_identity"}
        response = self.post("accounts/identity-verification/request", body, **self.auth)
        self.assertEqual(response.status_code, 200)
        result = self.post("accounts/identity-verification/verify", {
            **body, "otp_id": response.data["data"]["otp_id"], "code": self.send.call_args.kwargs["code"],
        }, **self.auth)
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.data["data"]["verification_ticket"])
