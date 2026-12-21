"""Release guard. Executed locally for inspection and via SSH stdin on the server."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

BACKENDS = ("web", "celery_worker", "celery_beat")
SITES = {"frontend-dist": "index.html", "open-web-dist": "index.html",
         "chat-web-standalone": "server.js"}
COMPOSE = ["docker", "compose", "--env-file", ".deploy.env", "-f", "docker-compose.yml"]
TRAVEL = Path("shared/travel-production")
PAYMENT = TRAVEL / "print-payment.key"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def inspect_package(path):
    with tarfile.open(path) as archive:
        for member in archive:
            parts = Path(member.name).parts
            require(parts and parts[0] in ("backend", "sites") and ".." not in parts,
                    "归档路径异常")
            for part in parts:
                name = part.lower()
                require(not (".env" in name or name in ("apns_keys", ".secrets", "travel-production")
                             or name.endswith((".p8", ".key", ".pem", ".sql", ".sql.gz", ".p12"))),
                        "检测到配置、密钥或数据库文件")
            require(member.isfile() or member.isdir() or
                    (member.issym() and parts[:2] == ("sites", "chat-web-standalone")
                     and not os.path.isabs(member.linkname)), "不允许的链接或文件类型")
        archive.getmember("backend/manage.py")
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def preflight():
    for path in (Path(".deploy.env"), TRAVEL / "travel.env", PAYMENT,
                 Path("bin/deploy_remote.sh"), Path("docker-compose.yml")):
        require(path.is_file() and path.stat().st_size, "服务器缺少 " + str(path))
    require(Path("current").is_symlink(), "仅支持已初始化的服务器")
    config = json.loads(subprocess.check_output(COMPOSE + ["config", "--format", "json"],
                                                stderr=subprocess.DEVNULL))
    for name in BACKENDS:
        service = config["services"][name]
        env = service["environment"]
        required = """DB_NAME DB_PASSWORD DJANGO_SECRET_KEY REVENUECAT_PROJECT_ID
            REVENUECAT_SECRET_API_KEY REVENUECAT_WEBHOOK_AUTHORIZATION
            TRAVEL_REVENUECAT_PROJECT_ID REVENUECAT_APP_ID REVENUECAT_V2_SECRET
            REVENUECAT_PUBLIC_KEY REVENUECAT_WEBHOOK_AUTH AI_RUNTIME_ENCRYPTION_KEYS
            APNS_AUTH_KEY_PATH APP_CHANNEL_BINDINGS CHANNEL_PROFILES""".split()
        for key in required:
            require(env.get(key), name + " 缺少 " + key)
        bindings = json.loads(env["APP_CHANNEL_BINDINGS"]).get("cn.zhaodk.TravelDiary", {})
        profiles = json.loads(env["CHANNEL_PROFILES"])
        for channel in ("apns", "sms", "email"):
            require(profiles.get(bindings.get(channel), {}).get("channel") == channel,
                    "旅行渠道配置异常 " + channel)
        require(env.get("BILLING_DEPLOYMENT") == "production"
                and env.get("MATERIAL_SYNC_ENVIRONMENT_ID") == "production"
                and env["REVENUECAT_PROJECT_ID"] != env["TRAVEL_REVENUECAT_PROJECT_ID"],
                "计费或素材同步环境异常")
        require(any(v.get("target") == "/app/.secrets/print-payment.key"
                    and v.get("source") == str(PAYMENT.absolute()) and v.get("read_only")
                    for v in service["volumes"]), "支付密钥挂载异常")
        container = config["name"] + "-" + name + "-1"
        actual = json.loads(subprocess.check_output(["docker", "inspect", container]))[0]
        live = dict(item.split("=", 1) for item in actual["Config"]["Env"])
        changed = sorted(k for k in env if live.get(k) != env[k])
        changed.extend(k for k in live.keys() - env.keys()
                       if k.startswith(("REVENUECAT_", "TRAVEL_", "BILLING_", "AI_RUNTIME_",
                                        "DIARY_", "MATERIAL_", "APNS_", "APPLE_", "ALIYUN_",
                                        "EMAIL_", "REGIONS_", "AMAP_", "DJANGO_", "JWT_")))
        require(not changed, name + " 配置与运行实例不符 " + ", ".join(changed))
    key = Path(env["APNS_AUTH_KEY_PATH"])
    require(key.parent == Path("apns_keys") and (Path("current") / key).is_file(),
            "线上 APNs 密钥不可用")
    return key


def publish(stage, digest):
    package = stage / "release.tgz"
    require(inspect_package(package) == digest, "上传包校验失败")
    with tarfile.open(package) as archive:
        archive.extractall(stage, filter="data")
    with open(".deploy.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        key = preflight()
        backend = stage / "backend"
        (backend / key.parent).mkdir()
        shutil.copy2(Path("current") / key, backend / key)
        payload = stage / "server.tgz"
        with tarfile.open(payload, "w:gz") as archive:
            archive.add(backend, arcname=".")
        shutil.rmtree(backend)
        sites = stage / "sites"
        for site in sites.iterdir():
            require(site.name in SITES and (site / SITES[site.name]).is_file(), "前端产物不完整")
        # Existing server runner owns migrations, API health checks and backend rollback.
        # Keep the current frontends intact until the backend is ready.
        try:
            subprocess.run(["bash", "bin/deploy_remote.sh", str(payload.absolute())],
                           env=dict(os.environ, SPARK_BASE=str(Path.cwd()), USE_DEPLOY_LOCK="0"), check=True)
        finally:
            payload.unlink(missing_ok=True)
        preflight()  # Check the recreated backend containers before replacing static assets.
        changed = []
        try:
            for site in sorted(sites.iterdir()):
                target = Path("shared") / site.name
                backup = stage / ("previous-" + site.name)
                shutil.copytree(target, backup, symlinks=True)
                changed.append((backup, target))
                subprocess.run(["rsync", "-a", "--delete-delay", str(site) + "/", str(target) + "/"], check=True)
            if (sites / "chat-web-standalone").exists():
                subprocess.run(COMPOSE + ["up", "-d", "--force-recreate", "--no-deps", "chat_web"], check=True)
            subprocess.run(COMPOSE + ["up", "-d", "--no-build", "--no-recreate",
                                      "--wait", "--wait-timeout", "150"], check=True)
            for domain in ("api.dreamwhale.top", "diary.dreamwhale.top"):
                status = subprocess.check_output(["curl", "-sS", "--max-time", "15", "--resolve",
                    domain + ":443:127.0.0.1", "-o", "/dev/null", "-w", "%{http_code}",
                    "https://" + domain + "/health/"])
                require(status == b"200", domain + " 健康检查失败")
        except Exception:
            for backup, target in reversed(changed):
                subprocess.run(["rsync", "-a", "--delete", str(backup) + "/", str(target) + "/"], check=True)
            if (sites / "chat-web-standalone").exists():
                subprocess.run(COMPOSE + ["restart", "chat_web"], check=True)
            raise
    shutil.rmtree(stage)
    print("发布及双域名检查通过")


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "inspect":
        print(inspect_package(sys.argv[2]))
    elif action == "check":
        preflight()
        print("服务器配置检查通过")
    elif action == "prepare":
        print(Path(tempfile.mkdtemp(dir="shared/backups", prefix=".incoming-")).absolute().relative_to(Path.cwd()))
    elif action == "publish":
        require(re.fullmatch(r"shared/backups/\.incoming-[a-zA-Z0-9_-]+", sys.argv[2]), "发布路径异常")
        publish(Path(sys.argv[2]), sys.argv[3])
    else:
        raise SystemExit(2)
