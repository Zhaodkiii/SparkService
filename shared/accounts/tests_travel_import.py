import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import PropertyMock, patch

from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import User
from django.core import serializers
from django.core.management import call_command, CommandError
from django.db import connection
from django.test import TestCase, override_settings

from accounts.models import AccountProfile, DeviceLoginCredential, SocialIdentity, TravelImportMap, TrustedDevice
from accounts.services.identity_scope_service import IdentityScopeService as Scope
from accounts.services.login_service import LoginService


class TravelImportTests(TestCase):
    def setUp(self):
        self.health = User.objects.create_user(username="overlap", password="test-pass")
        device = "synthetic-device"
        rows = [
            AccountProfile.objects.create(user=self.health),
            SocialIdentity.objects.create(user=self.health, provider="device", provider_uid=device,
                                          bundle_id=Scope.TRAVEL),
            TrustedDevice.objects.create(user=self.health, bundle_id=Scope.TRAVEL, device_id=device,
                                         is_revoked=True),
            DeviceLoginCredential.objects.create(identity_scope=Scope.TRAVEL, device_id=device,
                                                 secret_hash=make_password("fixture-secret"), failed_attempts=2),
        ]
        self.snapshot = json.loads(serializers.serialize("json", [self.health, *rows]))
        for obj in rows:
            obj.delete()
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "snapshot.json"

    def invoke(self, apply=False):
        self.path.write_text(json.dumps(self.snapshot))
        output = io.StringIO()
        call_command("import_travel_accounts", str(self.path), batch="B01", apply=apply, stdout=output)
        return json.loads(output.getvalue())

    def test_dry_run_then_apply_and_replay(self):
        self.assertEqual(self.invoke()["planned"], 5)
        self.assertFalse(TravelImportMap.objects.exists())
        self.assertEqual(User.objects.count(), 1)
        with patch("django.db.models.signals.post_save.send") as save_signal:
            self.assertEqual(self.invoke(True)["inserted"], 5)
            save_signal.assert_not_called()
        self.assertEqual(self.invoke(True)["skipped"], 5)
        self.assertEqual(TravelImportMap.objects.count(), 5)
        self.assertEqual(User.objects.count(), 2)
        travel = SocialIdentity.objects.get().user
        self.assertNotEqual(travel, self.health)
        self.assertTrue(travel.check_password("test-pass"))
        self.assertEqual(TrustedDevice.objects.get().user, travel)
        self.assertTrue(TrustedDevice.objects.get().is_revoked)
        self.assertEqual(AccountProfile.objects.get().user, travel)
        credential = DeviceLoginCredential.objects.get()
        self.assertTrue(check_password("fixture-secret", credential.secret_hash))
        self.assertEqual(credential.failed_attempts, 2)
        for scope, user in ((Scope.HEALTH, self.health), (Scope.TRAVEL, travel)):
            self.assertEqual(LoginService._find_user_by_identifier("overlap", bundle_id=scope), user)

    def test_backend_without_bulk_returning_ids(self):
        with patch.object(type(connection.features), "can_return_rows_from_bulk_insert",
                          new_callable=PropertyMock, return_value=False):
            self.assertEqual(self.invoke(True)["inserted"], 5)
        self.assertEqual(self.invoke(True)["skipped"], 5)

    def test_drift_is_blocked(self):
        self.invoke(True)
        self.snapshot[0]["fields"]["first_name"] = "source-change"
        with self.assertRaises(CommandError):
            self.invoke(True)
        self.snapshot[0]["fields"]["first_name"] = ""
        TrustedDevice.objects.update(is_revoked=False)
        with self.assertRaises(CommandError):
            self.invoke(True)

    def test_rollback_after_identity_conflict(self):
        owner = User.objects.create_user(username="owner")
        SocialIdentity.objects.create(user=owner, provider="device", provider_uid="synthetic-device",
                                      bundle_id=Scope.TRAVEL)
        for apply in (False, True):
            with self.assertRaises(CommandError):
                self.invoke(apply)
        self.assertFalse(TravelImportMap.objects.exists())
        self.assertEqual(User.objects.count(), 2)

    def test_scope_privileges_missing_credential_and_owner_are_blocked(self):
        for index, key, invalid in (
            (0, "is_staff", True), (0, "password", "plaintext"),
            (2, "bundle_id", ""), (3, "user", 9999999),
            (4, "device_id", "another-device"), (4, "identity_scope", Scope.HEALTH),
        ):
            fields = self.snapshot[index]["fields"]
            with self.subTest(key=key), patch.dict(fields, {key: invalid}), self.assertRaises(CommandError):
                self.invoke(True)
        self.snapshot.pop(2)
        with self.assertRaises(CommandError):
            self.invoke(True)
        self.assertFalse(TravelImportMap.objects.exists())

    @override_settings(SETTINGS_MODULE="SparkService.settings")
    def test_non_rehearsal_settings_blocked(self):
        with self.assertRaisesRegex(CommandError, "disposable local"):
            self.invoke(True)
