from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from accounts.services.deactivation_service import DeactivationService
from backoffice.audit import write_audit_log
from backoffice.models import (
    AdminAuditLog,
    AdminRole,
    AdminPermission,
    AdminRolePermission,
    AdminUserRole,
)
from backoffice.role_views import AdminAuditLogListView, AdminRolePermissionAssignView
from backoffice.scope import HEALTH, scope_for_request
from backoffice.serializers import AdminAuditLogSerializer
from common.exceptions import APIError
from config.checks import integration_check
from notification_center.models import (
    NotificationOutbox,
    NotificationCampaign,
    NotificationIntent,
)
from notification_center.services import NotificationCenterService
from notification_center.tasks import relay_notification_outbox_task


class RuntimeTests(TestCase):
    def test_model_boundaries_detect_indirect_cycle(self):
        from config.checks import model_boundary_check

        with patch(
            "config.checks.model_dependencies",
            return_value=[
                ("medical", "billing"),
                ("billing", "accounts"),
                ("accounts", "medical"),
            ],
        ):
            errors = model_boundary_check()
        self.assertEqual({e.id for e in errors}, {"spark.E002", "spark.E003"})

    def test_malformed_integrations(self):
        with self.settings(
            HEALTH_DEACTIVATION_HANDLERS=(),
            ADMIN_AUDIT_MODEL="missing.Log",
            NOTIFICATION_DISPATCHERS={
                "notification.support.dispatch": "builtins.print"
            },
            HEALTH_FOLLOW_UP="missing",
            BILLING_CONTENT_PROVIDERS=None,
        ):
            messages = " ".join(e.msg for e in integration_check())
        for key in (
            "HEALTH_DEACTIVATION_HANDLERS",
            "ADMIN_AUDIT_MODEL",
            "notification.support.dispatch",
            "HEALTH_FOLLOW_UP",
            "BILLING_CONTENT_PROVIDERS",
        ):
            self.assertIn(key, messages)

    def test_unknown_scope_has_no_cleanup(self):
        with self.assertRaises(APIError), self.assertNumQueries(0):
            DeactivationService._delete_domain_related_data(user=None, scope="unknown")

    def test_late_failure_discards_new_backup(self):
        user = get_user_model().objects.create_user(username="backup-failure")
        result = DeactivationService.request_deactivation(user=user, request_id="test")
        with (
            patch("accounts.services.deactivation_service.default_storage") as storage,
            patch.object(
                DeactivationService,
                "delete_related_data",
                side_effect=RuntimeError("stop"),
            ),
        ):
            storage.save.side_effect = lambda name, content: name
            with self.assertRaisesRegex(RuntimeError, "stop"):
                DeactivationService.process_deactivation(
                    deactivation_id=result["deactivation_id"], request_id="test"
                )
            storage.delete.assert_called_once_with(storage.save.call_args.args[0])
            from accounts.models import BackupCleanup
            self.assertTrue(BackupCleanup.objects.filter(key=storage.save.call_args.args[0]).exists())
        user.refresh_from_db()
        self.assertEqual(user.username, "backup-failure")
        self.assertTrue(user.is_active)


class AdminTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username="runtime-admin", password=None
        )
        self.factory = APIRequestFactory()

    def test_query_validation(self):
        for query in (
            {"page": "abc"},
            {"page_size": 0},
            {"page": -2},
            {"date_to": "2025-02-29"},
            {"date_from": "2026-01-02", "date_to": "2026-01-01"},
        ):
            request = self.factory.get("/", query)
            force_authenticate(request, self.user)
            self.assertEqual(
                AdminAuditLogListView.as_view()(request).status_code, 400, query
            )

    def test_redact_and_keep_history_readable(self):
        req = self.factory.post("/")
        req.user = self.user
        req.data = {
            "newPassword": "secret",
            "roles": ["admin"],
            "nested": [{"access_token": "private"}],
        }
        req.META["HTTP_X_FORWARDED_FOR"] = "127.0.0.1, 192.0.2.5"
        write_audit_log(req, action="sample", response_payload={"secretKey": "hidden"})
        row = AdminAuditLog.objects.get(action="sample")
        self.assertEqual(
            row.request_payload,
            {
                "newPassword": "***",
                "roles": ["admin"],
                "nested": [{"access_token": "***"}],
            },
        )
        self.assertEqual(row.ip_address, "127.0.0.1")
        self.assertEqual(row.response_payload, {"secretKey": "***"})
        row.response_payload = {"Authorization": "historical"}
        self.assertEqual(
            AdminAuditLogSerializer(row).data["response_payload"]["Authorization"],
            "***",
        )

    def test_multi_role_scope_has_constant_queries(self):
        user = get_user_model().objects.create_user(username="staff", is_staff=True)
        perm = AdminPermission.objects.create(
            code="test:action", name="Action", permission_type="button"
        )
        for n in range(10):
            role = AdminRole.objects.create(name=f"test{n}", code=f"test{n}")
            AdminUserRole.objects.create(user=user, role=role)
            AdminRolePermission.objects.create(role=role, permission=perm)
        request = SimpleNamespace(user=user, query_params={})
        user.get_all_permissions()
        with self.assertNumQueries(2):
            self.assertEqual(scope_for_request(request, perm.code), {HEALTH})

    def test_bulk_assign_no_per_code_queries(self):
        role = AdminRole.objects.create(name="bulk", code="bulk")
        codes = [f"test:{x}" for x in range(35)]
        AdminPermission.objects.bulk_create(
            [AdminPermission(code=c, name=c, permission_type="button") for c in codes]
        )
        req = self.factory.post(
            "/",
            {"expected_permission_codes": [], "permission_codes": codes + [codes[0]]},
            format="json",
        )
        force_authenticate(req, self.user)
        with CaptureQueriesContext(connection) as queries:
            result = AdminRolePermissionAssignView.as_view()(req, role_id=role.pk)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(role.role_permissions.count(), len(codes))
        self.assertLess(len(queries), 16)


class OutboxTests(TestCase):
    def row(self, n):
        return NotificationOutbox.objects.create(
            aggregate_type="notification_intent",
            aggregate_id=str(n),
            event_type="notification.email_otp.dispatch",
            payload={"intent_id": n, "message_id": n},
            idempotency_key=f"runtime-{n}",
        )

    @patch("notification_center.tasks.execute_email_otp_intent_task.delay")
    def test_failed_first_row_does_not_block_next(self, delay):
        first, second = self.row(1), self.row(2)
        delay.side_effect = [RuntimeError("private"), SimpleNamespace(id="delivered")]
        result = relay_notification_outbox_task.run()
        self.assertEqual(result, {"failed": 1, "processed": 1})
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.status, "failed")
        self.assertNotIn("private", first.last_error)
        self.assertGreater(first.available_at, timezone.now())
        self.assertEqual(second.payload["downstream_task_id"], "delivered")
        self.assertEqual(relay_notification_outbox_task.run(), {"processed": 0})

    @patch("notification_center.tasks.execute_email_otp_intent_task.delay")
    def test_late_broker_error_cannot_reverse_completion(self, delay):
        row = self.row(3)

        def complete(*args):
            NotificationOutbox.objects.filter(pk=row.pk).update(status="processed")
            raise RuntimeError()

        delay.side_effect = complete
        relay_notification_outbox_task.run()
        row.refresh_from_db()
        self.assertEqual(row.status, "processed")

    def test_stale_terminal_campaign_closes_outbox(self):
        for state in ["completed", "cancelled", "failed"]:
            intent = NotificationIntent.objects.create(
                topic_key="runtime", idempotency_key=state
            )
            campaign = NotificationCampaign.objects.create(intent=intent, status=state)
            row = NotificationOutbox.objects.create(
                aggregate_type="notification_campaign",
                aggregate_id=str(campaign.pk),
                event_type="notification.campaign.dispatch",
                status="processing",
                idempotency_key=state,
            )
            NotificationOutbox.objects.filter(pk=row.pk).update(
                updated_at=timezone.now() - timedelta(hours=1)
            )
            self.assertEqual(NotificationCenterService.requeue_stuck_outbox(), 0)
            row.refresh_from_db()
            self.assertEqual(row.status, "processed")
