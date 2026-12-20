"""Exercise both products on the same database. No delivery or provider calls."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import AccountDeactivation, EmailOTP, PhoneOTP, SocialIdentity, TrustedDevice
from accounts.services.access_control_service import AccessControlService
from accounts.services.deactivation_service import DeactivationService
from accounts.services.device_service import DeviceService
from accounts.services.identity_scope_service import IdentityScopeService as Scope
from accounts.services.login_service import LoginService
from accounts.services.otp_service import OTPService
from common.exceptions import APIError


class MergedAccountTests(TestCase):
    email = "shared@example.test"
    installation = "install-merged-accounts"

    def setUp(self):
        self.client = APIClient()
        self.users = {}
        for scope in (Scope.HEALTH, Scope.TRAVEL):
            user = get_user_model().objects.create_user(username=scope, password=scope, email=self.email)
            SocialIdentity.objects.create(user=user, provider="email", bundle_id=scope, provider_uid=self.email)
            self.users[scope] = user

    def challenge(self, bundle=Scope.TRAVEL, scene="login"):
        return EmailOTP.objects.create(
            otp_id=bundle, email=self.email, scene=scene,
            code_hash=OTPService._hash_code("123456"), expires_at=timezone.now() + timedelta(minutes=3),
            bundle_id=bundle, device_id=self.installation,
        )

    def verify(self, challenge, bundle=Scope.TRAVEL, installation=None):
        return OTPService.verify_email_otp_and_issue_tokens(
            otp_id=challenge.otp_id, email=self.email, code="123456", request_id="test",
            ip_address="", user_agent="", bundle_id=bundle, device_id=installation or self.installation,
        )

    def test_same_contact_email_password_and_username_are_scoped(self):
        for scope, user in self.users.items():
            self.assertEqual(LoginService._find_user_by_identifier(self.email, bundle_id=scope), user)
        self.assertIsNone(LoginService._find_user_by_identifier(Scope.HEALTH, bundle_id=Scope.TRAVEL))
        self.assertIsNone(LoginService._find_user_by_identifier(self.email))

    @patch("accounts.services.login_service.RevenueCatIdentityService.ensure_identity")
    @patch("accounts.services.login_service.TrialService.try_grant_auto_trial_for_login_device")
    @patch("accounts.services.login_service.ProEntitlementResolver.is_pro_user")
    def test_legacy_token_endpoint_uses_scoped_device_session(self, pro, trial, billing):
        result = self.client.post("/api/v1/auth/token/", {
            "username": self.email, "password": Scope.TRAVEL, "bundle_id": Scope.TRAVEL,
            "device_id": self.installation,
        }, format="json")
        self.assertEqual(result.status_code, 200)
        claims = AccessToken(result.data["access_token"])
        self.assertEqual(claims["bundle_id"], Scope.TRAVEL)
        self.assertTrue(claims["device_session_id"])
        self.assertEqual(int(claims["user_id"]), self.users[Scope.TRAVEL].id)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + result.data["access_token"])
        self.assertEqual(self.client.get("/api/v1/auth/session/").data["data"]["identity_scope"], Scope.TRAVEL)
        self.assertEqual(self.client.post("/api/v1/deactivation/", {}, format="json").status_code, 400)
        for mock in (trial, billing, pro):
            mock.assert_not_called()

    def test_incorrect_code_persists_failure_without_consuming(self):
        challenge = self.challenge()
        challenge.code_hash = OTPService._hash_code("654321")
        challenge.save()
        with self.assertRaises(APIError):
            self.verify(challenge)
        challenge.refresh_from_db()
        self.assertEqual(challenge.attempts, 1)
        self.assertIsNone(challenge.used_at)

    def test_email_challenge_cannot_be_repurposed(self):
        challenge = self.challenge(scene="account_deactivation")
        with self.assertRaises(APIError):
            self.verify(challenge)
        with self.assertRaises(APIError):
            self.verify(challenge, bundle=Scope.HEALTH)
        challenge.refresh_from_db()
        self.assertIsNone(challenge.used_at)

    def test_phone_challenge_checks_device_bundle_and_purpose(self):
        otp = PhoneOTP(bundle_id=Scope.TRAVEL, device_id=self.installation, scene="account.auth.login_otp_requested")
        for bundle, device, scene in (
            (Scope.HEALTH, self.installation, "login"),
            (Scope.TRAVEL, "different-install", "login"),
            (Scope.TRAVEL, self.installation, "identity_reauth"),
        ):
            with self.assertRaises(APIError):
                OTPService.require_context(otp, bundle_id=bundle, device_id=device, scene=scene)

    def test_legacy_email_is_not_claimed_by_travel(self):
        self.users[Scope.TRAVEL].delete()
        prior = self.users[Scope.HEALTH]
        prior.username = self.email
        prior.save()
        challenge = self.challenge()
        with self.assertRaises(APIError):
            self.verify(challenge, installation="different-install")
        result = self.verify(challenge)
        self.assertNotEqual(result["user_id"], prior.pk)
        self.assertEqual(result["identity_scope"], Scope.TRAVEL)

    def test_travel_deactivation_does_not_clear_health_otp(self):
        self.challenge(Scope.HEALTH)
        self.challenge(Scope.TRAVEL)
        user = self.users[Scope.TRAVEL]
        obj = AccountDeactivation(user=user, identity_scope=Scope.TRAVEL, freeze_email=self.email)
        DeactivationService._delete_account_related_data(deactivation=obj, user=user)
        self.assertEqual(list(EmailOTP.objects.values_list("bundle_id", flat=True)), [Scope.HEALTH])

    def test_device_register_does_not_grant_trial_or_erase_push_environment(self):
        info = {"bundle_id": Scope.TRAVEL, "device_id": self.installation}
        with patch("accounts.services.device_service.TrialService.try_grant_auto_trial_for_login_device") as trial:
            for payload in ({**info, "push_environment": "sandbox"}, info):
                DeviceService.register_device(user=self.users[Scope.TRAVEL], data=payload,
                                              explicit_keys=set(payload), request_id="test")
            trial.assert_not_called()
        self.assertEqual(TrustedDevice.objects.get(device_id=self.installation).push_environment, "sandbox")

    def test_deny_device_and_email_are_scoped(self):
        AccessControlService.ban_device(device_id=self.installation, identity_scope=Scope.TRAVEL)
        self.assertIsNone(AccessControlService.find_active_device_hit(device_id=self.installation, bundle_id=Scope.HEALTH))
        self.assertIsNotNone(AccessControlService.find_active_device_hit(device_id=self.installation, bundle_id=Scope.TRAVEL))
        AccessControlService.ban_email(email=self.email, identity_scope=Scope.TRAVEL)
        for scope, user in self.users.items():
            user.refresh_from_db()
            self.assertEqual(user.is_active, scope == Scope.HEALTH)

    def test_header_only_cannot_enter_mobile_password_or_web_login(self):
        headers = {"HTTP_X_BUNDLE_ID": Scope.TRAVEL}
        for path, payload in (
            ("auth/password/login/", {"identifier": self.email, "password": Scope.HEALTH}),
            ("auth/token/", {"username": self.email, "password": Scope.HEALTH}),
            ("auth/phone/web/otp/request/", {"phone_number": "+8613800138000"}),
            ("device/register/", {"bundle_identifier": Scope.HEALTH}),
        ):
            response = self.client.post("/api/v1/" + path, {**payload, "device_id": self.installation},
                                        format="json", **headers)
            self.assertEqual(response.status_code, 400, path)
        self.assertFalse(TrustedDevice.objects.exists())

    @patch("accounts.services.login_service.RevenueCatIdentityService.ensure_identity")
    @patch("accounts.services.login_service.TrialService.try_grant_auto_trial_for_login_device")
    def test_login_refresh_access_logout_both_scopes(self, trial, rc):
        tokens = {}
        for scope, user in self.users.items():
            other = Scope.TRAVEL if scope == Scope.HEALTH else Scope.HEALTH
            login = self.client.post("/api/v1/auth/password/login/", {
                "identifier": self.email, "password": scope,
                "device_id": self.installation, "bundle_id": scope,
            }, format="json", HTTP_X_BUNDLE_ID=scope)
            self.assertEqual(login.status_code, 200)
            old = login.data["data"]["refresh_token"]
            refresh_path = "/api/v1/auth/token/refresh/"
            wrong = self.client.post(refresh_path, {"refresh": old}, format="json", HTTP_X_BUNDLE_ID=other)
            self.assertEqual(wrong.status_code, 401)
            result = self.client.post(refresh_path, {"refresh": old}, format="json", HTTP_X_BUNDLE_ID=scope)
            self.assertEqual(result.status_code, 200)
            tokens[scope] = result.data["access_token"]
            self.assertEqual(AccessToken(tokens[scope])["bundle_id"], scope)
            self.assertEqual(self.client.post(refresh_path, {"refresh": old}, format="json").status_code, 401)
        trial.assert_called_once()
        rc.assert_called_once_with(user=self.users[Scope.HEALTH])
        for scope, user in self.users.items():
            other = Scope.TRAVEL if scope == Scope.HEALTH else Scope.HEALTH
            auth = {"HTTP_AUTHORIZATION": "Bearer " + tokens[scope]}
            result = self.client.get("/api/v1/auth/session/", HTTP_X_BUNDLE_ID=scope, **auth)
            self.assertEqual(result.data["data"]["user_id"], user.pk)
            wrong = self.client.post("/api/v1/auth/logout/", HTTP_X_BUNDLE_ID=other, **auth)
            self.assertEqual(wrong.status_code, 403)
            self.assertEqual(self.client.post("/api/v1/auth/logout/", **auth).status_code, 200)
            self.assertEqual(self.client.get("/api/v1/auth/session/", **auth).status_code, 401)

    def test_active_push_registration_cannot_be_replaced_by_unsigned_hint(self):
        owner = self.users[Scope.TRAVEL]
        device = TrustedDevice.objects.create(user=owner, bundle_id=Scope.TRAVEL, device_id=self.installation,
                                              push_token="existing", notifications_enabled=True)
        data = {"device_id": self.installation, "bundle_id": Scope.TRAVEL, "push_token": "other",
                "user_id": owner.pk}
        DeviceService.register_device(user=None, data=data, explicit_keys=set(data), request_id="test")
        device.refresh_from_db()
        self.assertEqual(device.push_token, "existing")

    def test_deactivation_preserves_new_inflight_commission(self):
        from uuid import uuid4
        from diary_customizations.models import Request

        user = self.users[Scope.TRAVEL]
        result = DeactivationService.request_deactivation(user=user, request_id="test")
        obj = Request.objects.create(owner=user, creation_key=uuid4(), status="in_production")
        delayed = DeactivationService.process_deactivation(deactivation_id=result["deactivation_id"], request_id="test")
        self.assertEqual(delayed["blockers"], ["customization"])
        obj.refresh_from_db()
        self.assertIsNone(obj.deleted_at)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
