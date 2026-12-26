"""Run via bash scripts/rehearse_merge.sh --chat-bench on a fresh disposable MySQL."""
import os
from datetime import timedelta
from statistics import median
from time import perf_counter
from uuid import uuid4

import django


def main():
    if os.environ.get("DJANGO_SETTINGS_MODULE") != "SparkService.test_settings":
        raise RuntimeError("Run the disposable MySQL rehearsal.")
    django.setup()
    from django.apps import apps
    from django.conf import settings
    from django.contrib.auth import get_user_model
    from django.core.management import call_command
    from django.db import connection
    from django.utils import timezone
    from rest_framework.test import APIClient

    from chat_sync.contracts import text_payload
    from chat_sync.models import ChatMessage, ChatMessageBlock, ChatRun, ChatThread, ChatUsageRecord

    if connection.settings_dict["NAME"] != "merge_rehearsal" or connection.introspection.table_names():
        raise RuntimeError("Expected an empty MySQL rehearsal database.")
    # Migration testing is separate (--upgrade). Build current tables only.
    settings.MIGRATION_MODULES = {app.label: None for app in apps.get_app_configs()}
    call_command("migrate", interactive=False, run_syncdb=True, verbosity=0)
    user = get_user_model().objects.create_user(username="chat-bench")
    thread = ChatThread.objects.create(user=user)
    now = timezone.now()
    for start in range(0, 100_000, 2000):
        ChatMessage.objects.bulk_create([
            ChatMessage(user=user, thread=thread, role="assistant", server_message_id=str(j),
                        client_message_id=uuid4(), created_at=now + timedelta(milliseconds=j))
            for j in range(start, start + 2000)
        ])
    for msg in ChatMessage.objects.order_by("-id")[:100]:
        run = ChatRun.objects.create(user=user, thread=thread, user_message=msg, assistant_message=msg,
                                     idempotency_key=str(msg.pk), request_hash="hash")
        ChatUsageRecord.objects.create(run=run, prompt_tokens=100)
        ChatMessageBlock.objects.create(message=msg, user=user, thread=thread, kind="text", status="ready",
                                        revision=1, payload=text_payload("a" * 500),
                                        created_at=msg.created_at, updated_at=msg.created_at)
    client = APIClient()
    client.force_authenticate(user)

    def invoke(version, **params):
        result = client.get("/api/v1/ai/chat/sync/pull/", {
            "thread_id": str(thread.pk), "v": version, "limit": 40, "compact": 1, **params,
        })
        assert result.status_code == 200, result.data
        return result.json()["data"]

    def measure(version, params):
        queries = []

        def record(execute, sql, args, many, context):
            queries.append((sql, args))
            return execute(sql, args, many, context)

        with connection.execute_wrapper(record):
            data = invoke(version, **params)
            assert len(data["messages"]) == (0 if "cursor" in params else 40)
            assert all(m["blocks"] and m["usage_summary"]["prompt_tokens"] == 100 for m in data["messages"])
        samples = []
        for _ in range(12):
            start = perf_counter()
            invoke(version, **params)
            samples.append((perf_counter() - start) * 1000)
        print(f"v{version} {next(iter(params))}: {len(queries)} SQL, median {median(samples):.2f} ms")
        for sql, args in queries:
            if "FROM `chat_sync_chatmessage`" in sql:
                with connection.cursor() as c:
                    c.execute("EXPLAIN " + sql, args)
                    print([(row[2], row[6], row[-1]) for row in c.fetchall()])

    for version in (2, 3):
        latest = invoke(version, latest=1)
        measure(version, {"latest": 1})
        measure(version, {"before": latest["before"]})
        measure(version, {"cursor": latest["cursor"]})


if __name__ == "__main__":
    main()
