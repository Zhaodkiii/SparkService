from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from unittest import skipUnless
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.db import connection, connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone
from django_celery_results.models import TaskResult
from rest_framework.test import APIRequestFactory
from rest_framework.request import Request

from accounts.deactivation.tasks import _delete_backup
from accounts.models import BackupCleanup
from backoffice.task_views import AdminAsyncTaskDashboardView, queue_health
from infrastructure.storage.cleanup import drain
from notification_center.dispatch import CampaignConflict, submit_once
from notification_center.models import (
    ChannelDelivery,
    NotificationMessage,
    NotificationOutbox,
)
from notification_center.services import NotificationCenterService as Service
from support_center.models import GarbageObject


def separate_connection(call):
    try:
        return call()
    finally:
        connections.close_all()


class DeliveryRecoveryTests(TransactionTestCase):
    def campaign(self):
        user = get_user_model().objects.create_user(username="recipient")
        self.params = dict(
            channels=["email"],
            title="title",
            body="body",
            payload={},
            user_id=user.pk,
            user_ids=[],
            filters={},
            template_id=None,
            schedule_at=None,
            campaign_name="snapshot",
            created_by_id=None,
            request_id="test-request",
        )
        with patch("notification_center.tasks.relay_notification_outbox_task.delay"):
            return Service.create_campaign_and_enqueue(**self.params)

    def test_same_request_and_conflict(self):
        campaign = self.campaign()
        self.assertEqual(Service.create_campaign_and_enqueue(**self.params), campaign)
        with self.assertRaises(CampaignConflict):
            Service.create_campaign_and_enqueue(**dict(self.params, body="changed"))
        self.assertEqual(NotificationOutbox.objects.count(), 1)

    def test_invalid_audience_never_expands_to_all_users(self):
        from notification_center.serializers import AdminNotificationTargetSerializer

        for data in (
            {"filters": {"unsupported": True}},
            {"filters": {"has_email": "false"}},
            {"user_ids": [0]},
            {"user_id": 1, "filters": {"only_enabled": True}},
        ):
            self.assertFalse(AdminNotificationTargetSerializer(data=data).is_valid())

    @patch(
        "notification_center.services.EmailProvider.send_notification",
        return_value=(True, "", "receipt", ""),
    )
    def test_invite_replay_with_changed_trace(self, send):
        args = dict(
            email="test@example.org",
            title="invite",
            body="join",
            business_scene="medical.member.invite_received",
            business_id="42",
            idempotency_key="invite-42",
        )
        for trace in ("first", "second"):
            self.assertEqual(
                Service.send_contact_email(request_id=trace, **args)[:3],
                (True, "", "receipt"),
            )
        send.assert_called_once()

    def test_claim_after_account_cascade_waits_for_signed_put(self):
        from support_center.models import Attachment

        owner = get_user_model().objects.create_user(username="owner")
        item = Attachment.objects.create(
            owner=owner,
            mime="image/png",
            size=1,
            expires_at=timezone.now() + timedelta(minutes=30),
        )
        key = item.key
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                Attachment.objects.get(pk=item.pk).delete()
                raise RuntimeError("rollback")
        self.assertFalse(GarbageObject.objects.filter(key=key).exists())
        item.delete()
        remove = Mock()
        self.assertEqual(drain(GarbageObject, remove), (0, 0))
        remove.assert_not_called()
        self.assertGreater(
            GarbageObject.objects.get(key=key).available_at, item.expires_at
        )

    def test_unknown_submission_is_not_repeated(self):
        campaign = self.campaign()
        sender = Mock(side_effect=TimeoutError)
        args = dict(
            intent_id=campaign.intent_id,
            recipient_key="1",
            channel="email",
            sender=sender,
        )
        with self.assertRaises(TimeoutError):
            submit_once(**args)
        self.assertIsNone(submit_once(**args))
        sender.assert_called_once()
        self.assertEqual(queue_health()["unknown"], 1)

    def test_active_otp_is_left_alone(self):
        campaign = self.campaign()
        for channel, execute in (
            ("email", Service.execute_email_otp_intent),
            ("sms", Service.execute_phone_otp_intent),
        ):
            message = NotificationMessage.objects.create(
                intent=campaign.intent, channel=channel
            )
            delivery = ChannelDelivery.objects.create(
                message=message, channel=channel, status="processing"
            )
            result = execute(intent_id=campaign.intent_id, message_id=message.pk)
            self.assertEqual(result["status"], "processing")
            delivery.refresh_from_db()
            self.assertEqual(delivery.status, "processing")

    def test_cleanup_failure_delayed_and_redacted(self):
        row = BackupCleanup.objects.create(key="invalid")
        self.assertEqual(drain(BackupCleanup, _delete_backup), (0, 1))
        row.refresh_from_db()
        self.assertEqual(row.last_error, "ValueError")
        self.assertEqual(drain(BackupCleanup, _delete_backup), (0, 0))
        self.assertEqual(queue_health()["cleanup_failed"], 1)

    def test_expired_backup_keeps_pointer_until_storage_ack(self):
        from accounts.models import AccountDeactivation
        from accounts.deactivation.tasks import cleanup_deactivation_backups_task
        from accounts.services.deactivation_service import DeactivationService

        user = get_user_model().objects.create_user(username="backup")
        result = DeactivationService.request_deactivation(
            user=user, request_id="backup"
        )
        record = AccountDeactivation.objects.get(pk=result["deactivation_id"])
        record.state = AccountDeactivation.DeactivationState.COMPLETED
        record.backup_uri = "account_deactivation_backups/" + "a" * 32 + ".json"
        record.backup_checksum = "a" * 64
        record.backup_expires_at = timezone.now() - timedelta(days=1)
        record.save()
        with patch("accounts.deactivation.tasks.default_storage") as storage:
            storage.delete.side_effect = [TimeoutError(), FileNotFoundError()]
            self.assertEqual(cleanup_deactivation_backups_task()["failed_count"], 1)
            record.refresh_from_db()
            self.assertTrue(record.backup_uri)
            BackupCleanup.objects.update(available_at=None)
            self.assertEqual(cleanup_deactivation_backups_task()["cleaned_count"], 1)
        record.refresh_from_db()
        self.assertEqual(record.backup_uri, "")
        self.assertEqual(record.backup_checksum, "")

    def test_stale_lease_cannot_finalize(self):
        row = GarbageObject.objects.create(
            key="test", available_at=timezone.now() - timedelta(hours=1)
        )

        def replace_claim(item):
            GarbageObject.objects.filter(pk=item.pk).update(lease=None)

        finish = Mock()
        self.assertEqual(drain(GarbageObject, replace_claim, finish=finish), (0, 0))
        finish.assert_not_called()
        self.assertTrue(GarbageObject.objects.filter(pk=row.pk).exists())

    def test_dashboard_excludes_raw_fields(self):
        TaskResult.objects.create(
            task_id="dashboard",
            task_name="test",
            status="FAILURE",
            result="sensitive",
            traceback="sensitive",
        )
        response = AdminAsyncTaskDashboardView().get(
            Request(APIRequestFactory().get("/"))
        )
        self.assertNotIn("sensitive", str(response.data))
        self.assertTrue(response.data["data"]["recent_tasks"][0]["has_traceback"])

    @skipUnless(connection.vendor == "mysql", "Independent InnoDB transactions")
    def test_concurrent_campaign_and_heartbeat(self):
        campaign = self.campaign()
        started, release = Event(), Event()

        def send(**kwargs):
            started.set()
            self.assertTrue(release.wait(10))
            return []

        def run():
            return Service.execute_campaign(campaign_id=campaign.pk)

        with (
            patch.object(Service, "send_to_user_sync", side_effect=send) as sender,
            ThreadPoolExecutor(1) as pool,
        ):
            job = pool.submit(separate_connection, run)
            try:
                self.assertTrue(started.wait(10))
                NotificationOutbox.objects.update(
                    status="processing", updated_at=timezone.now() - timedelta(hours=1)
                )
                self.assertEqual(Service.requeue_stuck_outbox(), 0)
                self.assertEqual(run()["status"], "running")
            finally:
                release.set()
            job.result()
            sender.assert_called_once()
        self.assertEqual(NotificationOutbox.objects.get().status, "processed")

    @skipUnless(connection.vendor == "mysql", "Independent InnoDB transactions")
    def test_concurrent_contact_submissions(self):
        started, release = Event(), Event()

        def send(**kwargs):
            started.set()
            self.assertTrue(release.wait(10))
            return True, "", "provider-id", ""

        def run():
            return Service.send_contact_email(
                email="test@example.org",
                title="invite",
                body="join",
                business_scene="medical.member.invite_received",
                business_id="42",
                idempotency_key="invite-42",
            )

        with (
            patch(
                "notification_center.services.EmailProvider.send_notification",
                side_effect=send,
            ) as sender,
            ThreadPoolExecutor(1) as pool,
        ):
            job = pool.submit(separate_connection, run)
            try:
                self.assertTrue(started.wait(10))
                self.assertEqual(run()[1], "submission_unconfirmed")
            finally:
                release.set()
            self.assertTrue(job.result()[0])
            self.assertTrue(run()[0])
            sender.assert_called_once()

    @skipUnless(connection.vendor == "mysql", "Independent InnoDB transactions")
    def test_concurrent_cleanup(self):
        GarbageObject.objects.create(key="one")
        started, release = Event(), Event()

        def remove(row):
            self.assertFalse(transaction.get_connection().in_atomic_block)
            started.set()
            self.assertTrue(release.wait(10))

        with ThreadPoolExecutor(1) as pool:
            job = pool.submit(separate_connection, lambda: drain(GarbageObject, remove))
            try:
                self.assertTrue(started.wait(10))
                self.assertEqual(drain(GarbageObject, remove), (0, 0))
            finally:
                release.set()
            self.assertEqual(job.result(), (1, 0))
