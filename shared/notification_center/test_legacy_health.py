"""SparkClient 1.9.4 used both bundle keys and no APNs environment."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from infrastructure.providers.apns_provider import APNsProvider
from infrastructure.providers.sms_provider import AliyunSMSProvider
from accounts.models import AccountDeviceSession, TrustedDevice
from accounts.services.identity_scope_service import IdentityScopeService as Identity
from notification_center.channels import apns_settings, mail_settings, sms_settings
from notification_center.models import NotificationMessage
from notification_center.services import NotificationCenterService as Service

HEALTH, TRAVEL = Identity.HEALTH, Identity.TRAVEL


@override_settings(APP_CHANNEL_BINDINGS={}, CHANNEL_PROFILES={}, APNS_USE_SANDBOX=False,
                   APNS_TOPIC=TRAVEL, DEFAULT_FROM_EMAIL="health@example.test",
                   ALIYUN_SMS_SIGN_NAME="Health", ALIYUN_SMS_OTP_TEMPLATE_CODE="health-otp")
class LegacyHealthTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create(username="legacy-health")
        self.device = TrustedDevice.objects.create(
            user=self.user, device_id="old-device", bundle_id=HEALTH, bundle_identifier=HEALTH,
            push_token="old-token", notifications_enabled=True, app_version="1.9.4")
        self.session = AccountDeviceSession.objects.create(
            user=self.user, trusted_device=self.device, bundle_id=HEALTH, device_id=self.device.device_id)

    def _push(self, payload):
        return Service._send_apns(campaign_id=None, user=self.user, title="test", body="test",
                                  payload=payload, created_by_id=None, request_id="legacy-push")

    @patch("infrastructure.providers.apns_provider.httpx")
    @patch.object(APNsProvider, "_build_jwt", return_value="test")
    def test_missing_environment_uses_legacy_server_and_real_topic(self, jwt, http):
        post = http.Client.return_value.__enter__.return_value.post
        post.return_value.status_code = 200
        post.return_value.headers = {"apns-id": "test-id"}
        result = self._push({"apns_topic": TRAVEL})
        self.assertEqual(result.success_count, 1)
        self.assertEqual(post.call_args.args[0], "https://api.push.apple.com/3/device/old-token")
        self.assertEqual(post.call_args.kwargs["headers"]["apns-topic"], HEALTH)

    @override_settings(APP_CHANNEL_BINDINGS={HEALTH: {"apns": "shared"}, TRAVEL: {"apns": "shared"}},
                       CHANNEL_PROFILES={"shared": {"channel": "apns", "environments": ["sandbox", "production"]}})
    def test_legacy_dual_environment_selection_is_health_only(self):
        self.assertEqual(apns_settings(HEALTH)["environment"], "production")
        self.assertEqual(apns_settings(HEALTH, "sandbox")["environment"], "sandbox")
        with self.settings(APNS_USE_SANDBOX=True):
            self.assertEqual(apns_settings(HEALTH)["environment"], "sandbox")
        self.assertFalse(apns_settings(TRAVEL))
        self.assertFalse(apns_settings(HEALTH, "invalid"))

    @patch.object(APNsProvider, "send", return_value=(True, "", "test-id"))
    def test_legacy_identifier_only_device_can_receive_health(self, send):
        self.device.bundle_id = self.session.bundle_id = ""
        self.device.save()
        self.session.save()
        self.assertEqual(Service.list_notification_users(bundle_id=HEALTH, has_apns=True)["pagination"]["total"], 1)
        self.assertEqual(Service.list_notification_users(bundle_id=TRAVEL, has_apns=True)["pagination"]["total"], 0)
        self._push({"bundle_id": HEALTH})
        self.assertEqual(send.call_args.kwargs["topic"], HEALTH)

    @patch.object(APNsProvider, "send")
    def test_disagreeing_packages_are_never_guessed(self, send):
        self.device.bundle_identifier = TRAVEL
        self.device.save()
        self.assertEqual(Service.list_notification_users(bundle_id=HEALTH, has_apns=True)["pagination"]["total"], 0)
        self.assertEqual(self._push({"bundle_id": HEALTH}).status, NotificationMessage.Status.SKIPPED)
        send.assert_not_called()

    @patch.object(AliyunSMSProvider, "_send_request")
    def test_original_sms_and_email_settings_survive_without_profiles(self, send):
        for bundle in ("", HEALTH, "cn.Zhaodk.MedicineBox"):
            self.assertEqual(mail_settings(bundle)["sender"], "health@example.test")
            self.assertEqual(sms_settings(bundle)["sign"], "Health")
            AliyunSMSProvider.send_login_code(bundle_id=bundle, phone_number="13800138000", code="123456")
            self.assertEqual(send.call_args.kwargs["template_code"], "health-otp")
        self.assertFalse(sms_settings(TRAVEL))
        self.assertFalse(mail_settings(TRAVEL))

    @patch("notification_center.services.EmailProvider.send_notification")
    def test_removed_travel_binding_never_uses_default_sender(self, send):
        with self.settings(APP_CHANNEL_BINDINGS={TRAVEL: {"email": "travel"}},
                           CHANNEL_PROFILES={"travel": {"channel": "email", "brand": "Travel",
                                                        "support_url": "https://example.test",
                                                        "sender": "travel@example.test"}}):
            ok, reason, pk = Service.send_email_otp(
                bundle_id=TRAVEL, email="target@example.test", code="123456", otp_id="retired-binding")
        self.assertTrue(ok, reason)
        message = NotificationMessage.objects.get(pk=pk)
        Service.execute_email_otp_intent(intent_id=message.intent_id, message_id=message.pk)
        send.assert_not_called()
        message.refresh_from_db()
        self.assertEqual(message.error_message, "email_binding_missing")

    @patch.object(APNsProvider, "send")
    def test_no_package_cannot_inherit_platform_topic(self, send):
        self.device.bundle_identifier = self.device.bundle_id = ""
        self.device.save()
        self.assertEqual(self._push({}).status, NotificationMessage.Status.SKIPPED)
        send.assert_not_called()
