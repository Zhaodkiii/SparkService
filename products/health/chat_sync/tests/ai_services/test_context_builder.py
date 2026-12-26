from __future__ import annotations

import uuid
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from chat_sync.ai_models import ChatThreadPreferences, ChatTurnContextSnapshot
from chat_sync.ai_services.context.context_builder import ContextBuildError, build_context_for_run
from chat_sync.ai_services.run_service import RunService
from chat_sync.models import ChatThread
from chat_sync.tests.run_factory import canonical_run_payload


@override_settings(CHAT_AI_SERVER_RUNS_ENABLED=True, CHAT_AI_RUN_EXECUTOR="disabled")
class ContextBuilderTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="context-user")
        self.thread = ChatThread.objects.create(user=self.user, title="context")

    def _run(self, content="hello", **extra):
        payload = canonical_run_payload(
            self.thread.id,
            content=content,
            client={"platform": "web", "version": "test", "device_id": "context-device"},
            **extra,
        )
        return RunService.create_run(user=self.user, thread_id=self.thread.id, payload=payload, idempotency_key=str(uuid.uuid4())).run

    def test_explicit_profile_opt_out_has_no_implicit_sources_or_prior_context(self):
        previous = self._run("private text")
        RunService.claim_mock(run_id=previous.id, expected_generation=1)
        RunService.finalize_mock(run_id=previous.id, status="completed")
        self.thread.member_id = 123
        self.thread.save(update_fields=["member_id"])
        with patch("chat_sync.ai_services.context.reference_resolver._resolve_member") as load:
            current = self._run("new question", run_options={"use_profile": False})
            context = build_context_for_run(current.id)
            load.assert_not_called()
        self.assertNotIn("private text", str(context.messages))
        self.assertEqual(context.sources, ())
        self.assertEqual(context.tool_manifest, ())
        self.assertIsNone(current.request_snapshot["member_id"])

    def test_changed_member_rejected_before_queued_turn_builds(self):
        run = self._run()
        self.thread.member_id = 123
        self.thread.save(update_fields=["member_id"])
        with self.assertRaises(ContextBuildError) as exc:
            build_context_for_run(run.id)
        self.assertEqual(exc.exception.code, "chat_context_member_changed")

    def test_builds_stable_messages_and_snapshot(self):
        run = self._run("请总结一下")
        context = build_context_for_run(run.id)
        self.assertEqual(context.messages[-1]["content"], "请总结一下")
        self.assertEqual(context.messages[0]["role"], "system")
        snapshot = ChatTurnContextSnapshot.objects.get(run=run)
        self.assertEqual(snapshot.build_status, "ready")
        self.assertEqual(snapshot.snapshot_hash, context.context_hash)
        built_at = snapshot.built_at
        self.assertEqual(build_context_for_run(run.id).context_hash, context.context_hash)
        snapshot.refresh_from_db()
        self.assertEqual(snapshot.built_at, built_at)

    def test_context_parent_excludes_sibling_history(self):
        first = self._run("first")
        from chat_sync.ai_services.run_service import RunService as Service

        Service.claim_mock(run_id=first.id, expected_generation=1)
        Service.finalize_mock(run_id=first.id, status="completed")
        second = self._run("second", context_parent_message_id=first.assistant_message_id)
        context = build_context_for_run(second.id)
        contents = [item["content"] for item in context.messages]
        self.assertIn("first", contents)
        self.assertEqual(contents[-1], "second")

    @override_settings(CHAT_AI_CONTEXT_HISTORY_LIMIT=3)
    def test_history_is_bounded_before_tokenization(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        for i in range(4):
            previous = self._run(f"history-{i}")
            RunService.claim_mock(run_id=previous.id, expected_generation=i + 1)
            RunService.finalize_mock(run_id=previous.id, status="completed")
        run = self._run("now")
        with CaptureQueriesContext(connection) as queries:
            context = build_context_for_run(run.id)
        self.assertIn({"action": "history_window", "limit": 3}, context.trim_trace)
        self.assertNotIn("history-0", str(context.messages))
        self.assertIn("history-3", str(context.messages))
        block_queries = [q for q in queries if "chat_sync_chatmessageblock" in q["sql"].lower()]
        self.assertEqual(len(block_queries), 2)  # History projection + current user text.

    def test_preferences_revision_is_frozen_into_run(self):
        prefs = ChatThreadPreferences.objects.create(thread=self.thread)
        prefs.language = "en"
        prefs.revision = 2
        prefs.save()
        run = self._run("hello", preferences_revision=2)
        prefs.language = "zh-CN"
        prefs.revision = 3
        prefs.save()
        context = build_context_for_run(run.id)
        self.assertIn("en", context.messages[0]["content"])

    def test_tool_manifest_is_frozen_across_rebuilds(self):
        from unittest.mock import patch

        run = self._run("hello")
        build_context_for_run(run.id)
        snapshot = ChatTurnContextSnapshot.objects.get(run=run)
        snapshot.tool_manifest = [{"name": "frozen_tool", "target": "server", "execution_mode": "immediate"}]
        snapshot.save(update_fields=["tool_manifest"])
        with patch("chat_sync.ai_services.context.context_builder._persist_snapshot"):
            second = build_context_for_run(run.id)
        self.assertEqual(
            list(second.tool_manifest),
            [{"name": "frozen_tool", "target": "server", "execution_mode": "immediate"}],
        )

    @override_settings(
        CHAT_AI_AGENTIC_TOOLS_ENABLED=True,
        CHAT_AI_WAITING_ENABLED=True,
        CHAT_AI_ASK_USER_ENABLED=True,
    )
    def test_snapshot_stores_manifest_source_filtered_and_hash(self):
        from unittest.mock import patch

        from chat_sync.ai_services.effective_tool_manifest_service import EffectiveToolManifest

        frozen = EffectiveToolManifest(
            scenario_key="chat",
            resolved_model="doubao-pro",
            source_server_tool_scenarios=("ask_user",),
            effective_tools=({"name": "ask_user", "version": "v1", "schema_hash": "abc"},),
            filtered_tools=({"name": "read_source", "reason": "user_disabled"},),
            manifest_hash="deadbeef",
            generated_at="2026-08-27T10:00:00Z",
        )
        with patch(
            "chat_sync.ai_services.context.context_builder.build_effective_tool_manifest",
            return_value=frozen,
        ):
            run = self._run("hello")
            build_context_for_run(run.id)
        snapshot = ChatTurnContextSnapshot.objects.get(run=run)
        self.assertEqual(snapshot.tool_manifest_hash, "deadbeef")
        self.assertEqual(snapshot.tool_manifest_source, ["ask_user"])
        self.assertEqual(snapshot.tool_manifest_filtered, [{"name": "read_source", "reason": "user_disabled"}])
        rebuilt = build_context_for_run(run.id)
        snapshot.refresh_from_db()
        self.assertEqual(snapshot.tool_manifest_hash, "deadbeef")
        self.assertEqual(list(rebuilt.tool_manifest), list(frozen.effective_tools))
