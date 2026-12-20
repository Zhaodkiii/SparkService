"""Run only inside the isolated MySQL instance from rehearse_merge.sh --upgrade."""
import json
import os
from pathlib import Path
import re
import sys
from datetime import timedelta
from uuid import uuid4

if (os.environ.get("DJANGO_SETTINGS_MODULE") != "SparkService.test_settings"
        or not re.fullmatch(r"/tmp/tdmysql\.[a-zA-Z0-9_-]+/db.sock", os.environ.get("SPARK_TEST_MYSQL_SOCKET", ""))
        or not __debug__):
    raise SystemExit("Only the disposable local rehearsal instance is supported")

sys.path.insert(0, os.getcwd())
import django
django.setup()
from django.contrib.auth import get_user_model
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient
from accounts.models import SocialIdentity
from accounts.services.device_session_service import DeviceSessionService
from ai_config.models import TrialApplication
from file_manager.models import ManagedFile
from medical.models import MedicalCase, MedicineBox

db = connection.settings_dict
assert db["HOST"] == os.environ["SPARK_TEST_MYSQL_SOCKET"] and db["NAME"] == "merge_rehearsal"
state = Path(db["HOST"]).with_name("probe.json")
client = APIClient()


def read(route):
    r = client.get("/api/v1/" + route)
    assert r.status_code == 200 and r.json()["code"] == 0, (route, r.status_code)
    return r.json()["data"]


def seed():
    user = get_user_model().objects.create_user(username="before-merge", email="old@example.test")
    mobile = dict(bundle_id="cn.Zhaodk.Health", device_id=str(uuid4()))
    SocialIdentity.objects.create(user=user, provider="email", provider_uid=user.email,
                                  bundle_id=mobile["bundle_id"])
    TrialApplication.objects.create(user=user, status=TrialApplication.Status.ACTIVE,
                                    started_at=timezone.now(), expires_at=timezone.now()+timedelta(days=7))
    tokens = DeviceSessionService.activate_and_issue_tokens(user=user, **mobile)
    client.credentials(HTTP_AUTHORIZATION="Bearer " + tokens["access_token"])
    r = client.post("/api/v1/medical/members/", dict(name="测试成员", gender="male", relationship="self"),
                    format="json")
    assert r.status_code == 201
    member = r.json()["data"]["id"]
    MedicalCase.objects.create(user=user, member_id=member, title="测试病历", record_type="custom")
    MedicineBox.objects.create(user=user, member_id=member, medicine_name="维生素C")
    key = f"SparkClient/20261220/{uuid4()}/example.jpg"
    ManagedFile.objects.create(user=user, original_name="example.jpg", object_key=key, file_path=key)
    return dict(mobile=mobile, tokens=tokens, member=member)


def snapshot(saved):
    client.credentials(HTTP_AUTHORIZATION="Bearer " + saved["tokens"]["access_token"])
    member = saved["member"]
    actual = {route: read(route) for route in (
        "auth/session/", "accounts/identities/?bundle_id=cn.Zhaodk.Health", "subscriptions/me/",
        "ai/trial/status/", "medical/members/", f"medical/resources/?kind=cases&member_id={member}",
        f"medical/medicine-cabinet/summary/?member_id={member}", "files/")}
    actual['ai_scenarios'] = sorted(read('ai/config/bootstrap/')['scenarios'])
    assert 'chat' in actual['ai_scenarios'] and actual["subscriptions/me/"]["is_pro"]
    return actual


if sys.argv[1] == 'seed':
    saved = seed()
    saved['before'] = snapshot(saved)
    state.write_text(json.dumps(saved))
    print('Pre-merge session and records created')
elif sys.argv[1] == 'verify':
    saved = json.loads(state.read_text())
    after = snapshot(saved)
    # The pre-merge DTO ignores these three new fields. Do not ignore any old fields.
    session = after['auth/session/']
    assert session.pop('bundle_id') == session.pop('identity_scope') == saved['mobile']['bundle_id']
    assert session.pop('session_revision') == 2
    remaining = after['ai/trial/status/'].pop('remaining_seconds')
    assert 0 < remaining <= saved['before']['ai/trial/status/'].pop('remaining_seconds')
    for key, expected in saved['before'].items():
        assert after[key] == expected, (key, 'legacy response differs')
    client.credentials()
    r = client.post('/api/v1/auth/token/refresh/',
                    {**saved['mobile'], 'refresh_token': saved['tokens']['refresh_token']}, format='json')
    assert r.status_code == 200, r.status_code
    client.credentials(HTTP_AUTHORIZATION="Bearer " + r.data["access_token"])
    assert read('medical/members/') == after['medical/members/']
    print('Legacy account, trial, subscription, AI scenario keys, medical data, files and token rotation OK')
