from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connection, connections, transaction
from django.test import TransactionTestCase, skipUnlessDBFeature
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from chat_sync.models import ChatMessage, ChatSyncClock, ChatThread
from chat_sync.sync_reads import ChangeFeed
from chat_sync.sync_writes import clear_messages, push_messages


def message(user, thread):
    return ChatMessage(user=user, thread=thread, role="user",
                       server_message_id=str(uuid4()), client_message_id=uuid4(),
                       created_at=timezone.now())


class SequenceTests(APITestCase):
    prefix = "/api/v1/ai/chat/sync/"

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="sequence")
        self.client.force_authenticate(self.user)
        self.thread = ChatThread.objects.create(user=self.user)

    def get(self, path="pull", **params):
        if path == "pull":
            params.setdefault("thread_id", str(self.thread.id))
        result = self.client.get(self.prefix + path + "/", dict(params, v=3))
        self.assertEqual(result.status_code, 200, result.data)
        return result.json()["data"]

    def test_empty_heads_and_ack_across_clock_regression(self):
        start = self.get(latest=1)["cursor"]
        self.assertTrue(start.startswith("v3:"))
        self.assertEqual(self.get(cursor=start)["cursor"], start)
        start_threads = self.get("thread-pull")["cursor"]
        first = dict(thread_id=self.thread.pk, client_message_id=uuid4(), blocks=[],
                     role="user", delivery_state="sent", created_at=timezone.now())
        ack, _ = push_messages(self.user, [first], [])
        previous = self.get(cursor=start)
        item = previous["messages"][0]
        self.assertEqual(ack[0]["sync_seq"], item["sync_seq"])
        self.assertGreater(item["sync_seq"], 0)
        second = dict(first, client_message_id=uuid4())
        ack, _ = push_messages(self.user, [second], [])
        past = timezone.now() - timedelta(days=700)
        ChatMessage.objects.filter(client_message_id=second["client_message_id"]).update(server_updated_at=past)
        ChatThread.objects.filter(pk=self.thread.pk).update(server_updated_at=past)
        newer = self.get(cursor=previous["cursor"])["messages"]
        self.assertEqual([row["sync_seq"] for row in newer], [ack[0]["sync_seq"]])
        self.assertGreater(ack[0]["sync_seq"], item["sync_seq"])
        self.assertEqual(len(self.get("thread-pull", cursor=start_threads)["threads"]), 1)
        replay, _ = push_messages(self.user, [second], [])
        self.assertEqual(replay[0]["sync_seq"], ack[0]["sync_seq"])

    def test_zero_baseline_clear_ties_and_paged_delta(self):
        rows = [message(self.user, self.thread) for _ in range(30)]
        ChatMessage.objects.bulk_create(rows)
        ChatMessage.objects.update(sync_seq=0)
        first = self.get(limit=10)
        self.assertTrue(first["has_more"])
        second = self.get(limit=20, cursor=first["cursor"])
        self.assertEqual(len({r["client_message_id"] for r in first["messages"] + second["messages"]}), 30)
        with CaptureQueriesContext(connection) as queries:
            latest = self.get(latest=1, limit=12)
        self.assertLessEqual(len(queries), 7)
        self.assertEqual(latest["cursor"], second["cursor"])
        self.assertEqual(len(self.get(before=latest["before"], limit=20)["messages"]), 18)
        clear_messages(self.user, self.thread.pk, timezone.now())
        cleared = self.get(cursor=latest["cursor"], limit=14)
        self.assertTrue(cleared["has_more"])
        remaining = self.get(cursor=cleared["cursor"], limit=16)
        deleted = cleared["messages"] + remaining["messages"]
        self.assertEqual(len({r["client_message_id"] for r in deleted}), 30)
        self.assertTrue(all(r["tombstone"] and r["sync_seq"] > 0 for r in deleted))

    def test_invalid_cursor_and_wrong_scope_rejected(self):
        key = self.get(latest=1)["cursor"]
        for bad in (key, "v3:invalid", "v2:invalid", ChangeFeed(self.user.pk + 1, "threads").encode(0, uuid4())):
            response = self.client.get(self.prefix + "thread-pull/", {"v": 3, "cursor": bad})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data["code"], 40034)

    def test_clock_rolls_back_with_message(self):
        position = ChatSyncClock.objects.get(pk=self.user.pk).position
        with self.assertRaises(ValueError), transaction.atomic():
            message(self.user, self.thread).save()
            raise ValueError()
        self.assertEqual(ChatSyncClock.objects.get(pk=self.user.pk).position, position)
        self.assertFalse(ChatMessage.objects.exists())


@skipUnlessDBFeature("has_select_for_update")
class SequenceConcurrencyTests(TransactionTestCase):
    def test_later_write_waits_for_first_commit(self):
        user = get_user_model().objects.create_user(username="concurrent")
        left = ChatThread.objects.create(user=user)
        right = ChatThread.objects.create(user=user)
        ready, release, started = Event(), Event(), Event()

        def write(thread):
            try:
                with transaction.atomic():
                    if thread == right:
                        started.set()
                    item = message(user, thread)
                    item.save()
                    if thread == left:
                        ready.set()
                        self.assertTrue(release.wait(timeout=8))
                return item.sync_seq
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(write, left)
            try:
                self.assertTrue(ready.wait(timeout=8))
                second = pool.submit(write, right)
                self.assertTrue(started.wait(timeout=8))
                self.assertFalse(ChatMessage.objects.exists())
                self.assertFalse(second.done())
            finally:
                release.set()
            self.assertLess(first.result(), second.result())
