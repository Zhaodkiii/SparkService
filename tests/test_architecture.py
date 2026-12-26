from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from rest_framework.test import APIRequestFactory, force_authenticate
from backoffice.models import AdminRole, AdminRolePermission
from backoffice.views import AdminAuthProfileView, AdminRolePermissionAssignView
from font_library.api import Admin
from shared.permissions import AdminCodePermission
from types import SimpleNamespace


class AdminRegressionTests(TestCase):
    def setUp(self):
        from backoffice.rbac import bootstrap_admin_permissions

        bootstrap_admin_permissions()

    def test_admin(self):
        f = APIRequestFactory()
        u = get_user_model().objects.create_superuser(username="admin", password="test")

        def profile(user):
            r = f.get("/api/admin/v1/auth/profile/")
            force_authenticate(r, user)
            with CaptureQueriesContext(connection) as db:
                resp = AdminAuthProfileView.as_view()(r)
            self.assertEqual(resp.status_code, 200)
            self.assertLess(len(db), 25)
            self.assertFalse(
                any(q["sql"].startswith(("INSERT", "DELETE", "UPDATE")) for q in db)
            )
            return resp.data["data"]

        profile(u)
        profile(u)
        role = AdminRole.objects.get(code="super_admin")
        q = AdminRolePermission.objects.filter(
            role=role, permission__code="menu:dashboard"
        )
        self.assertEqual(q.count(), 1)
        q.delete()
        profile(u)
        self.assertFalse(q.exists())
        other = AdminRole.objects.create(name="demo", code="demo")
        r = f.post(
            "/",
            {
                "permission_codes": ["menu:dashboard", "example_nonexistent"],
                "expected_permission_codes": [],
            },
            format="json",
        )
        force_authenticate(r, u)
        resp = AdminRolePermissionAssignView.as_view()(r, role_id=other.pk)
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(AdminRolePermission.objects.filter(role=other).exists())
        staff = get_user_model().objects.create_user(username="example", is_staff=True)
        staff.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="font_library", codename="view_fontfamily"
            )
        )
        info = profile(staff)
        req = SimpleNamespace(user=staff, method="GET")
        view = Admin()
        view.request = req
        view.kwargs = {}
        self.assertIn(view.required_permission_code, info["permissions"])
        self.assertTrue(AdminCodePermission().has_permission(req, view))

    def test_refresh(self):
        from backoffice.views import issue_admin_login_tokens
        from accounts.auth.views import TokenRefreshView
        from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

        u = get_user_model().objects.create_superuser(username="admin", password="test")
        for remember in (False, True):
            tok = issue_admin_login_tokens(u, remember_me=remember)
            resp = TokenRefreshView.as_view()(
                APIRequestFactory().post(
                    "/api/v1/auth/token/refresh/", {"refresh": str(tok)}, format="json"
                )
            )

            def ttl(t):
                return t["exp"] - t["iat"]

            self.assertEqual(resp.status_code, 200)
            self.assertEqual(ttl(tok), 86400 * (30 if remember else 1))
            self.assertEqual(AccessToken(resp.data["access_token"])["exp"], tok["exp"])
            self.assertEqual(
                RefreshToken(resp.data["refresh_token"])["exp"], tok["exp"]
            )

    def test_stats(self):
        from backoffice.task_views import TaskResult, AdminAsyncTaskDashboardView
        from django.utils import timezone
        from datetime import timedelta

        u = get_user_model().objects.create_superuser(username="admin", password="test")
        TaskResult.objects.create(
            task_name="notification_center.tasks.execute_notification_campaign_task",
            task_id="current",
            status="SUCCESS",
        )
        old = TaskResult.objects.create(
            task_name="expired", task_id="old", status="SUCCESS"
        )
        TaskResult.objects.filter(pk=old.pk).update(
            date_done=timezone.now() - timedelta(days=5)
        )
        r = APIRequestFactory().get("/", {"window_hours": 6})
        force_authenticate(r, u)
        data = AdminAsyncTaskDashboardView.as_view()(r).data["data"]
        self.assertEqual(data["summary"]["total_recent"], 1)
        self.assertEqual(
            data["summary"]["business_counter"]["notification"]["total"], 1
        )
        self.assertEqual(len(data["recent_tasks"]), 1)

    def test_all_beat_tasks_and_local_apps_are_registered(self):
        from django.conf import settings
        from config.products import (
            LOCAL_APPS,
            APP_DIRECTORIES,
            HEALTH_LABELS,
            TRAVEL_LABELS,
            SHARED_LABELS,
        )
        from backoffice.task_views import managed_tasks

        inventory = {name for name, _, _ in managed_tasks()}
        self.assertFalse(
            {entry["task"] for entry in settings.CELERY_BEAT_SCHEDULE.values()}
            - inventory
        )
        labels = {app.split(".")[0] for app in LOCAL_APPS}
        self.assertEqual(labels, HEALTH_LABELS | TRAVEL_LABELS | SHARED_LABELS)
        self.assertEqual(
            len(labels), sum(map(len, [HEALTH_LABELS, TRAVEL_LABELS, SHARED_LABELS]))
        )
        self.assertEqual(labels, set(APP_DIRECTORIES))
        from django.apps import apps
        from pathlib import Path

        for label, directory in APP_DIRECTORIES.items():
            self.assertEqual(
                Path(apps.get_app_config(label).path).resolve(),
                settings.BASE_DIR / directory,
            )

    def test_route_aliases_share_handlers(self):
        from django.urls import resolve

        for area, path in [
            ("fonts", "families/"),
            ("billing", "transactions/"),
            ("materials", "uploads/"),
        ]:
            old = resolve(f"/api/v1/{area}/manage/{path}")
            new = resolve(f"/api/admin/v1/{area}/{path}")
            self.assertIs(old.func, new.func)
            self.assertEqual(old.kwargs, new.kwargs)

    def test_authorization_requires_explicit_snapshot(self):
        from backoffice.serializers import (
            AdminRolePermissionAssignSerializer,
            AdminUserRoleAssignSerializer,
        )

        for cls, field in [
            (AdminRolePermissionAssignSerializer, "permission_codes"),
            (AdminUserRoleAssignSerializer, "role_codes"),
        ]:
            with self.subTest(field=field):
                serializer = cls(data={field: []})
                self.assertFalse(serializer.is_valid())
                self.assertIn("expected_" + field, serializer.errors)
                self.assertTrue(
                    cls(data={field: [], "expected_" + field: []}).is_valid()
                )

    def test_old_role_snapshot_rejected(self):
        u = get_user_model().objects.create_superuser(
            username="operator", password="test"
        )
        role = AdminRole.objects.get(code="super_admin")
        before = set(role.role_permissions.values_list("permission_id", flat=True))
        req = APIRequestFactory().post(
            "/",
            {"permission_codes": [], "expected_permission_codes": []},
            format="json",
        )
        force_authenticate(req, u)
        response = AdminRolePermissionAssignView.as_view()(req, role_id=role.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            before, set(role.role_permissions.values_list("permission_id", flat=True))
        )

    def test_task_metadata_drops_call_arguments(self):
        from django_celery_results.models import TaskResult

        row = TaskResult.objects.create(
            task_name="sample",
            task_id="example",
            task_args="private",
            task_kwargs="private",
        )
        row.refresh_from_db()
        self.assertIsNone(row.task_args)
        self.assertIsNone(row.task_kwargs)
        self.assertEqual(row.task_name, "sample")

    def test_role_grant_does_not_change_django_admin(self):
        from shared.permissions import has_business_permission
        from backoffice.models import AdminPermission, AdminUserRole

        staff = get_user_model().objects.create_user(username="staff", is_staff=True)
        role = AdminRole.objects.create(name="print", code="print")
        AdminUserRole.objects.create(user=staff, role=role)
        code = "print_orders.change_order"
        AdminRolePermission.objects.create(
            role=role, permission=AdminPermission.objects.get(code=code)
        )
        self.assertTrue(has_business_permission(staff, code))
        self.assertFalse(staff.has_perm(code))
        self.assertFalse(has_business_permission(staff, "print_orders.refund_order"))


class SyncRecoveryTests(TestCase):
    def test_recovery_skips_manual_rows_before_limiting(self):
        from datetime import timedelta
        from django.utils import timezone
        from unittest.mock import patch
        from font_library import tasks
        import uuid

        M = tasks.FontSyncTask
        for i in range(51):
            row = M.objects.create(
                side="source",
                library_uuid=uuid.uuid4(),
                source_version=1,
                state="outcome_unknown",
                idempotency_key=str(i),
                result={"manual_retry": i < 50},
            )
            M.objects.filter(pk=row.pk).update(
                updated_at=timezone.now() - timedelta(minutes=55 - i)
            )
        with patch.object(tasks, "enqueue") as send:
            tasks.recover_sync_tasks()
            send.assert_called_once_with(row.pk)


class ArchitectureBoundaries(TestCase):
    def test_nontrivial_cycle_reports_import_locations(self):
        from scripts.check_architecture import validate_graph

        edges = {("one", "two"): ["a.py:1"], ("two", "three"): ["b.py:2"]}
        validate_graph(edges)
        with self.assertRaisesRegex(ValueError, "c.py:3"):
            validate_graph({**edges, ("three", "one"): ["c.py:3"]})

    def test_missing_provider_is_a_system_check_error(self):
        from config.checks import integration_check

        with self.settings(BILLING_CONTENT_PROVIDERS={}):
            errors = integration_check()
        self.assertEqual([error.id for error in errors], ["spark.E001"] * 3)

    def test_registered_integrations(self):
        from django.conf import settings
        from django.utils.module_loading import import_string
        from importlib import import_module
        from billing.providers import provider

        for name in (
            "ACCOUNT_NOTIFICATION_SERVICE",
            "HEALTH_MEMBERSHIP_SERVICE",
            "HEALTH_TOOL_PREVIEW",
            "ADMIN_SCOPE_RESOLVER",
            "TEMPLATE_SYNC_STATUS",
            "MEMBERSHIP_PRODUCTION_BENEFIT",
        ):
            self.assertTrue(callable(import_string(getattr(settings, name))))
        for path in (
            *settings.TRAVEL_DEACTIVATION_HANDLERS,
            *settings.TRAVEL_DEACTIVATION_CHECKS,
        ):
            self.assertTrue(callable(import_string(path)))
        self.assertTrue(
            callable(import_module(settings.HEALTH_NUTRITION_GOALS).get_active_goal)
        )
        self.assertTrue(
            callable(import_module(settings.HEALTH_FOLLOW_UP).create_follow_up_tasks)
        )
        for key in ("template", "font", "sticker_library"):
            self.assertTrue(callable(provider(key).available))
            self.assertTrue(callable(provider(key).cover))
            self.assertIsNotNone(provider(key).model)

    def test_admin_contract_keeps_business_payload_and_legacy_responses(self):
        from common.middleware.admin_contract import AdminContractMiddleware, PROFILE
        from common.response import success_response
        from rest_framework.response import Response

        render = AdminContractMiddleware(None).process_template_response
        raw = {"code": 8, "msg": "item", "data": {"x": 1}}
        req = APIRequestFactory().get("/api/admin/v1/print/", HTTP_ACCEPT=PROFILE)
        response = render(req, Response(raw, status=201))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data, {"code": 0, "msg": "success", "data": raw})
        self.assertEqual(render(req, success_response(raw)).data["data"], raw)
        self.assertIsNone(render(req, Response(status=204)).data)
        self.assertEqual(
            render(req, Response({"message": "bad"}, status=400)).data["msg"], "bad"
        )
        for path, accept in [
            ("/api/admin/v1/print/", "application/json"),
            ("/api/v1/print/", PROFILE),
        ]:
            self.assertEqual(
                render(
                    APIRequestFactory().get(path, HTTP_ACCEPT=accept), Response(raw)
                ).data,
                raw,
            )

    def test_negotiated_admin_api_does_not_double_wrap(self):
        from rest_framework.test import APIClient
        from common.middleware.admin_contract import PROFILE

        client = APIClient()
        client.force_authenticate(
            get_user_model().objects.create_superuser(username="owner", password="test")
        )
        r = client.get("/api/admin/v1/auth/profile/", HTTP_ACCEPT=PROFILE)
        self.assertEqual(r.status_code, 200)
        self.assertIn("permissions", r.json()["data"])
        self.assertIn("Accept", r["Vary"])
        plain = client.get("/api/admin/v1/fonts/options/")
        wrapped = client.get("/api/admin/v1/fonts/options/", HTTP_ACCEPT=PROFILE)
        self.assertEqual(wrapped.status_code, 200)
        self.assertEqual(wrapped.json()["data"], plain.json())

    def test_cleanup_key_guard_refuses_truncation(self):
        from importlib import import_module
        from django.apps import apps
        from unittest.mock import patch
        from support_center.models import GarbageObject

        guard = import_module(
            "support_center.migrations.0003_guard_cleanup_key"
        ).check_existing_keys
        with patch.object(GarbageObject.objects, "using") as using:
            using.return_value.annotate.return_value.filter.return_value.exists.return_value = True
            with self.assertRaisesRegex(RuntimeError, "禁止截断"):
                guard(apps, SimpleNamespace(connection=connection))
