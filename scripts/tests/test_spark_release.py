"""Offline deployment tests. All server processes are simulated in a temporary directory."""
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import spark_release as release


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        old = Path.cwd()
        self.addCleanup(os.chdir, old)
        os.chdir(temp.name)
        for name, value in {
            ".deploy.env": "server", "shared/travel-production/travel.env": "travel",
            "shared/travel-production/print-payment.key": "payment",
            "releases/prior/apns_keys/key.p8": "server-key",
            "shared/frontend-dist/index.html": "old",
            "bin/deploy_remote.sh": "tar -xOf \"$1\" ./apns_keys/key.p8 > observed",
        }.items():
            path = Path(name)
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(value)
        Path("current").symlink_to("releases/prior")
        self.stage = Path("shared/backups/.incoming-test")
        self.stage.mkdir(parents=True)
        self.archive = self.stage / "release.tgz"

    def package(self, extra=None):
        with tarfile.open(self.archive, "w:gz") as archive:
            for path in ["backend/manage.py", "sites/frontend-dist/index.html"] + (extra or []):
                member = tarfile.TarInfo(path)
                member.size = 3
                archive.addfile(member, io.BytesIO(b"new"))
        return release.inspect_package(self.archive)

    def test_block_env_upload_even_with_alias(self):
        for key in ("SYNC_DEPLOY_ENV", "DEPLOY_ENV_FILE", "CANCEL_RUNNING_DEPLOY"):
            proc = subprocess.run(["bash", str(SCRIPTS / "deploy_sparkservice.sh")],
                                  env={"PATH": "/usr/bin:/bin", "REMOTE_HOST": "fixture",
                                       "REMOTE_BASE": "/root/2026/", key: "1"},
                                  capture_output=True)
            self.assertEqual(proc.returncode, 2)

    def test_archive_rejects_secrets(self):
        for path in ("backend/.env", "backend/x/.env.local", "backend/.deploy.env.bak",
                     "backend/apns_keys/key.p8", "sites/chat-web-standalone/.env.production",
                     "backend/print-payment.key", "backend/../.deploy.env", "backend/db.sql.gz"):
            with self.subTest(path=path), self.assertRaises(RuntimeError):
                self.package([path])

    def test_missing_production_settings(self):
        with self.assertRaisesRegex(RuntimeError, "docker-compose.yml"):
            release.preflight()
        Path(".deploy.env").unlink()
        with self.assertRaisesRegex(RuntimeError, "deploy.env"):
            release.preflight()

    def test_bad_checksum(self):
        self.package()
        with self.assertRaisesRegex(RuntimeError, "校验"):
            release.publish(self.stage, "wrong")

    def exercise(self, failure=None):
        original = subprocess.run

        def fake_run(cmd, **kwargs):
            if cmd[0] == "docker":
                return
            if failure == "backend" and cmd[0] == "bash":
                raise subprocess.CalledProcessError(1, cmd)
            return original(cmd, **kwargs)

        with patch.object(release, "preflight", return_value=Path("apns_keys/key.p8")), \
                patch.object(subprocess, "run", side_effect=fake_run), \
                patch.object(subprocess, "check_output", return_value=b"502" if failure else b"200"):
            if failure:
                with self.assertRaises((RuntimeError, subprocess.CalledProcessError)):
                    release.publish(self.stage, self.package())
            else:
                release.publish(self.stage, self.package())
        self.assertEqual(Path("shared/frontend-dist/index.html").read_text(), "old" if failure else "new")
        self.assertEqual(Path(".deploy.env").read_text(), "server")
        self.assertEqual((release.TRAVEL / "travel.env").read_text(), "travel")
        self.assertEqual(release.PAYMENT.read_text(), "payment")
        if failure != "backend":
            self.assertEqual(Path("observed").read_text(), "server-key")

    def test_release(self):
        self.exercise()

    def test_backend_failure(self):
        self.exercise("backend")

    def test_health_failure(self):
        self.exercise("health")


if __name__ == "__main__":
    unittest.main()
