"""Replay an iOS-generated fixture against a disposable, in-memory Django test DB."""
import json
import os
from pathlib import Path
import sys

import django


def main(folder):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    os.environ["DJANGO_SETTINGS_MODULE"] = "SparkService.test_settings"
    os.environ.pop("SPARK_TEST_MYSQL_SOCKET", None)
    django.setup()
    from django.conf import settings
    from django.contrib.auth import get_user_model
    from django.test.utils import setup_databases, teardown_databases
    from rest_framework.test import APIClient

    if settings.DATABASES["default"]["NAME"] != ":memory:":
        raise RuntimeError("This test requires an in-memory test database.")
    databases = setup_databases(verbosity=0, interactive=False)
    try:
        client = APIClient()
        client.force_authenticate(get_user_model().objects.create_user(username="wire_test"))
        prefix = "/api/v1/ai/chat/sync/"

        def invoke(path, name=None, body=None, **params):
            url = prefix + path + "/"
            response = client.post(url, body, format="json") if body else client.get(url, dict(params, v=3))
            if response.status_code != 200:
                raise AssertionError((path, response.status_code, response.data))
            result = response.json()["data"]
            if name:
                (folder / (name + ".json")).write_text(json.dumps(result))
            return result

        push = json.loads((folder / "push.json").read_text())
        ack = invoke("push", "ack", push)
        assert all(row["sync_seq"] > 0 for row in ack["accepted_messages"])
        last = push["messages"][-1]
        tid = last["thread_id"]
        initial = invoke("thread-pull", "initial")
        assert initial["cursor"].startswith("v3:")
        page = invoke("pull", "latest", latest=1, thread_id=tid, limit=40, compact=1)
        assert page["cursor"].startswith("v3:")
        assert all(row["sync_seq"] > 0 for row in page["messages"])
        invoke("pull", "older", before=page["before"], thread_id=tid, limit=40, compact=1)
        invoke("push", body={"messages": [dict(last, tombstone=True, blocks=[])]})
        invoke("push", body={"messages": [last]})
        invoke("pull", "changes", cursor=page["cursor"], thread_id=tid, compact=1)
        invoke("clear", body={"thread_id": tid, "through": last["created_at"]})
        threads = invoke("thread-pull", "threads", cursor=initial["cursor"])
        assert len(threads["threads"]) == 1 and threads["threads"][0]["sync_seq"] > 0
    finally:
        teardown_databases(databases, verbosity=0)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
