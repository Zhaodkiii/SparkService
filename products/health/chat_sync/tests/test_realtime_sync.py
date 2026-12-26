"""End-to-end wire invariants for multidevice replay and paged history."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from chat_sync.ai_consumers import ChatRunConsumer
from chat_sync.models import ChatMessage, ChatMessageBlock, ChatRun, ChatThread, ChatUsageRecord


class RealtimeSyncTests(APITestCase):
    prefix = "/api/v1/ai/chat/sync/"

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="history")
        self.client.force_authenticate(self.user)
        self.tid = str(uuid4())
        self.ids = dict(thread_id=self.tid, client_message_id=str(uuid4()))
        self.block = dict(id=str(uuid4()), kind="text", status="ready", node_role="timeline",
                          payload={"text": {"_0": "synthetic-private-content"}}, revision=1)
        self.message = dict(self.ids, role="assistant", delivery_state="sent",
                            created_at="2026-01-01T00:00:00Z", blocks=[self.block])
        self.thread = dict(thread_id=self.tid, title="synthetic-private-title", scenario="chat")

    def post(self, path, **kwargs):
        return self.client.post(self.prefix + path + "/", kwargs, format="json")

    def pull(self, path="pull", **kwargs):
        result = self.client.get(self.prefix + path + "/", kwargs)
        self.assertEqual(result.status_code, 200, result.data)
        return result.data["data"]

    @patch("chat_sync.signals.ChatSyncNotifier.notify_user_sync")
    def test_bulk_one_hint_and_replay_preserves_newer_sibling_blocks(self, send):
        newer = dict(self.block, revision=3, payload={"text": {"_0": "final"}})
        sibling = dict(self.block, id=str(uuid4()))
        updates = [dict(self.ids, block=b) for b in (newer, sibling)]
        with self.captureOnCommitCallbacks(execute=True), self.assertLogs("chat_sync.sync") as logs:
            response = self.post("push", messages=[self.message], block_updates=updates)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertNotIn("synthetic-private", str(logs.output))
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs["thread_ids"], [self.tid])
        self.assertEqual(len(send.call_args.kwargs["message_ids"]), 1)
        timestamp = ChatMessage.objects.get().server_updated_at
        with self.captureOnCommitCallbacks(execute=True):
            for revision in (1, 2, 3):
                stale = dict(self.block, revision=revision)
                replay = self.post("push", messages=[self.message], block_updates=[dict(self.ids, block=stale)])
                self.assertEqual(replay.status_code, 200, replay.data)
        send.assert_called_once()
        self.assertEqual(ChatMessage.objects.get().server_updated_at, timestamp)
        self.assertEqual(ChatMessageBlock.objects.count(), 2)
        self.assertEqual(ChatMessageBlock.objects.get(id=self.block["id"]).payload, newer["payload"])

    @patch("chat_sync.signals.ChatSyncNotifier.notify_user_sync")
    def test_delete_wins_even_before_first_upload(self, send):
        with self.captureOnCommitCallbacks(execute=True):
            for _ in range(2):
                response = self.post("thread-delete", thread_ids=[self.tid])
                self.assertEqual(response.data["data"]["thread_ids"], [self.tid])
            for result in (self.post("push", messages=[self.message]),
                           self.post("thread-push", threads=[self.thread])):
                self.assertEqual(result.status_code, 409, result.data)
                self.assertEqual(result.data["code"], 40902)
                self.assertEqual(result.data["data"]["thread_id"], self.tid)
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs["change"], "deleted")
        self.assertTrue(ChatThread.objects.get().is_deleted)
        self.assertFalse(ChatMessage.objects.exists())

    @patch("chat_sync.signals.ChatSyncNotifier.notify_user_sync")
    def test_metadata_hint_and_atomic_rollback(self, send):
        with self.captureOnCommitCallbacks(execute=True), self.assertLogs("chat_sync.sync") as logs:
            for _ in range(2):
                response = self.post("thread-push", threads=[self.thread])
                self.assertEqual(response.status_code, 200, response.data)
            other = dict(self.message, client_message_id=str(uuid4()))
            conflict = self.post("push", messages=[self.message, other])
            self.assertEqual(conflict.status_code, 409, conflict.data)
            self.assertEqual(conflict.data["code"], 40904)
        self.assertNotIn("synthetic-private", str(logs.output))
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs["change"], "threads")
        self.assertFalse(ChatMessage.objects.exists())

    def test_latest_before_delta_are_independent_and_query_count_bounded(self):
        thread = ChatThread.objects.create(user=self.user, id=self.tid)
        created_at = timezone.now()
        rows = [ChatMessage(user=self.user, thread=thread, role="assistant",
                            server_message_id=str(i), client_message_id=uuid4(),
                            created_at=created_at) for i in range(1200)]
        ChatMessage.objects.bulk_create(rows)
        rows = list(ChatMessage.objects.order_by("-id")[:40])
        for m in rows:
            run = ChatRun.objects.create(user=self.user, thread=thread, user_message=m, assistant_message=m,
                                         idempotency_key=str(m.pk), request_hash="hash")
            ChatUsageRecord.objects.create(run=run, prompt_tokens=100)
        # An old message edited today must not displace recent history.
        oldest = ChatMessage.objects.order_by("id").first()
        oldest.save(update_fields=["server_updated_at"])
        with CaptureQueriesContext(connection) as queries:
            first = self.pull(thread_id=self.tid, latest=1, limit=40)
        self.assertLessEqual(len(queries), 7)
        self.assertTrue(first["history_supported"])
        self.assertEqual([m["server_message_id"] for m in first["messages"]], [str(i) for i in range(1160, 1200)])
        self.assertTrue(all(m["usage_summary"]["prompt_tokens"] == 100 for m in first["messages"]))
        self.assertFalse(self.pull(thread_id=self.tid, cursor=first["cursor"])["messages"])
        second = self.pull(thread_id=self.tid, before=first["before"], limit=40)
        self.assertEqual(second["messages"][-1]["server_message_id"], "1159")
        oldest.save(update_fields=["server_updated_at"])
        delta = self.pull(thread_id=self.tid, cursor=first["cursor"])
        self.assertEqual([m["server_message_id"] for m in delta["messages"]], ["0"])
        self.assertEqual(self.client.get(self.prefix + "pull/", {"before": first["cursor"]}).status_code, 400)

    @patch("chat_sync.signals.ChatSyncNotifier.notify_user_sync")
    def test_clear_preserves_new_messages_and_hides_uncached_replays(self, send):
        cutoff = "2026-01-01T00:00:00Z"
        newer = dict(self.message, client_message_id=str(uuid4()), blocks=[], created_at="2026-01-01T00:00:01Z")
        self.post("push", messages=[self.message, newer])
        with self.captureOnCommitCallbacks(execute=True):
            for count in (1, 0):
                result = self.post("clear", thread_id=self.tid, through=cutoff)
                self.assertEqual(result.status_code, 200, result.data)
                self.assertEqual(result.data["data"]["cleared_count"], count)
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs["change"], "cleared")
        self.assertTrue(self.pull("thread-pull")["threads"][0]["cleared_through"])
        late = dict(self.message, client_message_id=str(uuid4()), blocks=[])
        self.assertEqual(self.post("push", messages=[late]).status_code, 200)
        for params in ({"compact": 1}, {"latest": 1}, {"compact": 1, "thread_id": self.tid}):
            page = self.pull(**params)
            self.assertEqual([m["client_message_id"] for m in page["messages"]], [newer["client_message_id"]])
        legacy = self.pull(thread_id=self.tid)["messages"]
        self.assertEqual(sum(m["tombstone"] for m in legacy), 2)
        self.assertTrue(all(not m["blocks"] for m in legacy if m["tombstone"]))

    def test_thread_history_traverses_pinned_then_unpinned(self):
        pinned = ChatThread.objects.create(user=self.user, is_pinned=True)
        latest = ChatThread.objects.create(user=self.user)
        page = self.pull("thread-pull", latest=1, limit=1)
        self.assertEqual(page["threads"][0]["thread_id"], str(pinned.id))
        older = self.pull("thread-pull", before=page["before"], limit=1)
        self.assertEqual(older["threads"][0]["thread_id"], str(latest.id))
        self.assertFalse(older["has_more"])
        self.assertFalse(self.pull("thread-pull", cursor=page["cursor"])["threads"])


class RunReplayTests(SimpleTestCase):
    async def test_subscribe_join_window_duplicates_and_gaps(self):
        socket = ChatRunConsumer()
        socket.scope = {"user": SimpleNamespace(id=1, is_authenticated=True)}
        socket.channel_layer = AsyncMock()
        socket.channel_name = "synthetic"
        socket.accept = AsyncMock()
        socket.send_json = AsyncMock()
        rid = uuid4()
        socket._get_run = AsyncMock(side_effect=[
            SimpleNamespace(id=rid, last_sequence=i, is_terminal=False) for i in (0, 1)
        ])
        events = [dict(type="run.started", run_id=str(rid), sequence=i) for i in range(1, 4)]
        socket._get_events = AsyncMock(side_effect=[events[:1], events[1:]])
        await socket.connect()
        await socket.receive_json({"type": "run.subscribe", "run_id": str(rid)})
        for event in (events[0], events[-1], events[1]):
            await socket.chat_run_event({"event": event})
        sent = [call.args[0] for call in socket.send_json.call_args_list]
        self.assertEqual(sent[2]["resume_after_sequence"], 1)
        self.assertEqual([e["sequence"] for e in sent if "sequence" in e], [1, 2, 3])
