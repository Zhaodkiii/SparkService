
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import SocialIdentity
from backoffice.models import AdminPermission, AdminRole, AdminRolePermission, AdminUserRole
from backoffice.rbac import bootstrap_admin_permissions
from backoffice.scope import HEALTH, TRAVEL
from notification_center.models import AudienceSnapshot, NotificationCampaign

User = get_user_model()
API = "/api/admin/v1/"
NOTIFY = API + "notification-center/"


class MergedScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        bootstrap_admin_permissions()
        cls.admin = User.objects.create(username="operator", is_staff=True)
        cls.health = User.objects.create(username="health", email="one@example.test")
        cls.travel = User.objects.create(username="travel", email="two@example.test")
        SocialIdentity.objects.create(user=cls.travel, provider="email", provider_uid=cls.travel.email, bundle_id=TRAVEL)
        cls.role = AdminRole.objects.create(name="Travel ops", code="travel_ops")
        AdminUserRole.objects.create(user=cls.admin, role=cls.role)
        for code in ("scope:travel", "button:notification:send"):
            AdminRolePermission.objects.create(role=cls.role, permission=AdminPermission.objects.get(code=code))

    def setUp(self):
        self.api = APIClient()
        self.api.force_authenticate(user=self.admin)

    def test_user_scope(self):
        rows = self.api.get(API + "users/").data["data"]["items"]
        self.assertEqual([u["id"] for u in rows], [self.travel.id])
        self.assertEqual(self.api.get(API + f"users/{self.health.pk}/detail/").status_code, 404)
        self.assertEqual(self.api.get(API + "users/", {"identity_scope": HEALTH}).status_code, 403)

    def test_channel_bindings(self):
        response = self.api.get(NOTIFY + "channel-settings/")
        self.assertEqual(response.status_code, 200)
        data = response.data["data"]
        self.assertEqual(data["channels"], [])
        self.assertEqual({b["bundle_id"] for b in data["bindings"]}, {TRAVEL})

    def test_mixed_audience_rejected_and_legacy_is_same_view(self):
        for prefix in [NOTIFY, API]:
            r = self.api.post(prefix + "notifications/send/", {
                "bundle_id": TRAVEL, "user_ids": [self.health.pk, self.travel.pk], "channels": ["email"]
            }, format="json")
            self.assertEqual(r.status_code, 403)
        self.assertFalse(NotificationCampaign.objects.exists())

    def test_campaign_replay_across_admin_routes(self):
        body = {
            "bundle_id": TRAVEL, "user_id": self.travel.pk, "channels": ["email"],
            "title": "first", "body": "body",
        }
        for prefix in (NOTIFY, API):
            response = self.api.post(prefix + "notifications/send/", body, format="json",
                                     HTTP_X_REQUEST_ID="campaign-retry")
            self.assertEqual(response.status_code, 201, response.data)
        response = self.api.post(NOTIFY + "notifications/send/", dict(body, title="changed"),
                                 format="json", HTTP_X_REQUEST_ID="campaign-retry")
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(NotificationCampaign.objects.count(), 1)
        self.assertEqual(AudienceSnapshot.objects.count(), 1)

    def test_scoped_campaign(self):
        r = self.api.post(NOTIFY + "notifications/send/", {
            "bundle_id": TRAVEL, "filters": {"only_enabled": False},
            "channels": ["email"], "title": "test", "body": "test",
            "payload": {"apns_topic": HEALTH},
        }, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(AudienceSnapshot.objects.get().user_id, self.travel.pk)
        self.assertEqual(NotificationCampaign.objects.get().payload, {"bundle_id": TRAVEL})

    def test_role_initialization_preserves_disabled_permission(self):
        permission = AdminPermission.objects.get(code="menu:subscriptions")
        permission.is_active = False
        permission.save()
        bootstrap_admin_permissions()
        permission.refresh_from_db()
        self.assertFalse(permission.is_active)

    def test_role_union_does_not_grant_health_campaign(self):
        role = AdminRole.objects.create(name="Health viewer", code="health_viewer")
        AdminUserRole.objects.create(user=self.admin, role=role)
        AdminRolePermission.objects.create(role=role, permission=AdminPermission.objects.get(code="scope:health"))
        response = self.api.post(NOTIFY + "notifications/send/", {
            "bundle_id": HEALTH, "user_id": self.health.pk, "channels": ["email"]
        }, format="json")
        self.assertEqual(response.status_code, 403)

    def test_applications_requires_read_permission_on_same_role(self):
        url = API + "applications/"
        self.assertEqual(self.api.get(url).status_code, 403)
        viewer = AdminRole.objects.create(name="Health credentials", code="health_config")
        AdminUserRole.objects.create(user=self.admin, role=viewer)
        for code in ("scope:health", "menu:system:applications"):
            AdminRolePermission.objects.create(role=viewer, permission=AdminPermission.objects.get(code=code))
        self.assertEqual(self.api.get(url, {"identity_scope": TRAVEL}).status_code, 403)
        items = self.api.get(url).data["data"]["items"]
        self.assertEqual({row["identity_scope"] for row in items}, {HEALTH})
        self.assertIn("cn.Zhaodk.MedicineBox", [row["bundle_id"] for row in items])
        self.assertEqual(self.api.post(url, {}, format="json").status_code, 405)

    def test_file_managed_application_metadata(self):
        AdminRolePermission.objects.create(
            role=self.role, permission=AdminPermission.objects.get(code="menu:system:applications"))
        with self.settings(
            APP_CHANNEL_BINDINGS={TRAVEL: {"apns": "shared", "sms": "shared", "email": "/private/key.pem"},
                                  HEALTH: {"apns": "shared"}},
            CHANNEL_PROFILES={"shared": {"channel": "apns", "environments": ["sandbox"],
                                         "credential_prefix": "MISSING_TEST_APNS", "private_key": "secret-value"}},
        ):
            response = self.api.get(API + "applications/")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("secret-value", str(response.data))
        self.assertNotIn("MISSING_TEST_APNS", str(response.data))
        self.assertNotIn("key.pem", str(response.data))
        self.assertNotIn(HEALTH, str(response.data))
        [app] = response.data["data"]["items"]
        self.assertEqual(app["bundle_id"], TRAVEL)
        push, sms, email = app["bindings"]
        self.assertFalse(push["configured"])
        self.assertEqual(push["alias"], "shared")
        self.assertIn("密钥路径", push["missing"])
        self.assertEqual(push["environments"], ["sandbox"])
        self.assertEqual(sms["missing"], ["凭证用途不匹配"])
        self.assertEqual(email["missing"], ["未找到凭证引用"])


class TravelMenuRegistrationTests(TestCase):
    def test_dynamic_pages_registered_once_without_granting_operator_access(self):
        role = AdminRole.objects.create(code="limited_operator", name="Limited")
        bootstrap_admin_permissions()
        bootstrap_admin_permissions()
        for path in (
            "/content/sync", "/diary-customizations", "/diary-customizations/packages",
            "/print-orders", "/print-payments", "/print-coupons", "/print-campaigns",
            "/support/tickets", "/support/content", "/support/config",
        ):
            permission = AdminPermission.objects.get(path=path, permission_type="menu")
            self.assertFalse(AdminRolePermission.objects.filter(role=role, permission=permission).exists())

    def test_superuser_without_role_receives_active_menu_catalog(self):
        from backoffice.rbac import get_user_menu_tree

        bootstrap_admin_permissions()
        root = User.objects.create(username="imported-root", is_staff=True, is_superuser=True)
        staff = User.objects.create(username="no-roles", is_staff=True)
        AdminPermission.objects.filter(code="menu:print-orders").update(is_active=False)
        paths = {node['path'] for node in get_user_menu_tree(root.pk)}
        self.assertTrue({'/support/config', '/dashboard', '/system/applications'} <= paths)
        self.assertNotIn('/print-orders', paths)
        self.assertEqual(get_user_menu_tree(staff.pk), [])
        self.assertFalse(AdminUserRole.objects.filter(user=root).exists())
        root.is_active = False
        root.save()
        self.assertEqual(get_user_menu_tree(root.pk), [])
