import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings
from django.db.models import (
    Count,
    Q,
)
from django.utils import timezone
from django_celery_beat.models import PeriodicTask
from django_celery_results.models import TaskResult
from rest_framework import status
from rest_framework.views import APIView

from backoffice.audit import write_audit_log
from backoffice.scope import (
    PlatformPermission,
)
from common.response import error_response, success_response

BASE_DIR = Path(__file__).resolve().parent.parent
RUN_DIR = BASE_DIR / "run"
LOG_DIR = BASE_DIR / "logs"


def _read_pid(pid_file: Path) -> int | None:
    if not pid_file.exists():
        return None
    try:
        content = pid_file.read_text(encoding="utf-8").strip()
        if not content:
            return None
        return int(content)
    except (ValueError, OSError):
        return None


def _is_pid_running(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _ensure_run_dirs() -> None:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)


def _start_process_if_needed(pid_filename: str, name: str, command: list[str]) -> dict:
    _ensure_run_dirs()
    pid_file = RUN_DIR / pid_filename
    pid = _read_pid(pid_file)
    if _is_pid_running(pid):
        return {"name": name, "action": "already_running", "pid": pid}

    if pid_file.exists() and not _is_pid_running(pid):
        pid_file.unlink(missing_ok=True)

    stdout_path = LOG_DIR / f"{name}.stdout.log"
    stderr_path = LOG_DIR / f"{name}.stderr.log"
    with stdout_path.open("ab") as out_f, stderr_path.open("ab") as err_f:
        proc = subprocess.Popen(
            command,
            cwd=str(BASE_DIR),
            stdout=out_f,
            stderr=err_f,
            start_new_session=True,
        )

    pid_file.write_text(str(proc.pid), encoding="utf-8")
    return {"name": name, "action": "started", "pid": proc.pid}


def _stop_process(pid_filename: str, name: str) -> dict:
    pid_file = RUN_DIR / pid_filename
    pid = _read_pid(pid_file)
    if not pid:
        pid_file.unlink(missing_ok=True)
        return {"name": name, "action": "not_running"}

    if not _is_pid_running(pid):
        pid_file.unlink(missing_ok=True)
        return {"name": name, "action": "stale_pid_cleaned", "pid": pid}

    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pid_file.unlink(missing_ok=True)
        return {"name": name, "action": "not_running", "pid": pid}

    stopped = False
    for _ in range(20):
        if not _is_pid_running(pid):
            stopped = True
            break
        time.sleep(0.2)

    if not stopped:
        try:
            os.kill(pid, signal.SIGKILL)
            stopped = True
        except OSError:
            stopped = not _is_pid_running(pid)

    pid_file.unlink(missing_ok=True)
    return {
        "name": name,
        "action": "stopped" if stopped else "stop_requested",
        "pid": pid,
    }


def _celery_ping_status() -> dict:
    timeout_seconds = 4
    cmd = [
        sys.executable,
        "-m",
        "celery",
        "-A",
        "SparkService",
        "inspect",
        "ping",
        "--timeout=2",
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        output = (proc.stdout or "").strip()
        healthy = proc.returncode == 0 and "pong" in output.lower()
        return {
            "healthy": healthy,
            "returncode": proc.returncode,
            "output": output[:500],
            "error": (proc.stderr or "").strip()[:500],
        }
    except Exception as exc:
        return {
            "healthy": False,
            "returncode": -1,
            "output": "",
            "error": str(exc)[:500],
        }


CHAT_AI_REQUIRED_TASKS = (
    "chat_sync.ai_tasks.run_tasks.run_chat",
    "chat_sync.ai_tasks.outbox_tasks.relay_chat_event_outbox",
    "chat_sync.ai_tasks.recovery_tasks.recover_chat_runs",
)

# Every Celery task that can be executed by the SparkService worker.  Keep
# this inventory alongside the runtime probe so the admin page can detect a
# partially booted worker instead of only checking the chat pipeline.
_TASK_LABELS = (
    (
        "accounts.deactivation.tasks.cleanup_deactivation_backups_task",
        "账号注销",
        "cleanup",
    ),
    (
        "accounts.deactivation.tasks.deactivation_health_check_task",
        "账号注销",
        "monitoring",
    ),
    (
        "accounts.deactivation.tasks.process_deactivation_task",
        "账号注销",
        "deactivation",
    ),
    (
        "accounts.deactivation.tasks.schedule_deactivation_processing_task",
        "账号注销",
        "deactivation",
    ),
    (
        "accounts.notification_tasks.send_notification_campaign_task",
        "账号通知",
        "notification.bulk",
    ),
    ("ai_config.tasks.approve_trial_application_request_task", "AI 配置", "celery"),
    (
        "chat_sync.ai_tasks.outbox_tasks.relay_chat_event_outbox",
        "AI 对话",
        "chat.events",
    ),
    (
        "chat_sync.ai_tasks.recovery_tasks.expire_chat_interactions",
        "AI 对话",
        "chat.recovery",
    ),
    ("chat_sync.ai_tasks.recovery_tasks.recover_chat_runs", "AI 对话", "chat.recovery"),
    ("chat_sync.ai_tasks.run_tasks.resume_chat_run", "AI 对话", "chat.ai"),
    ("chat_sync.ai_tasks.run_tasks.run_chat", "AI 对话", "chat.ai"),
    ("content.tasks.publish_due_content_articles_task", "内容", "celery"),
    (
        "notification_center.tasks.execute_email_otp_intent_task",
        "通知中心",
        "notification.security.high",
    ),
    (
        "notification_center.tasks.execute_notification_campaign_task",
        "通知中心",
        "notification.bulk",
    ),
    (
        "notification_center.tasks.execute_sms_otp_intent_task",
        "通知中心",
        "notification.security.high",
    ),
    (
        "notification_center.tasks.poll_sms_delivery_receipts_task",
        "通知中心",
        "notification.receipt",
    ),
    (
        "notification_center.tasks.reconcile_notification_outbox_task",
        "通知中心",
        "notification.receipt",
    ),
    (
        "notification_center.tasks.relay_notification_outbox_task",
        "通知中心",
        "notification.transactional",
    ),
    (
        "subscriptions.tasks.process_revenuecat_webhook_event",
        "RevenueCat 订阅",
        "subscriptions",
    ),
    (
        "subscriptions.tasks.reconcile_revenuecat_subscriptions_task",
        "RevenueCat 订阅",
        "subscriptions",
    ),
    (
        "subscriptions.tasks.retry_pending_revenuecat_webhooks_task",
        "RevenueCat 订阅",
        "subscriptions",
    ),
    (
        "subscriptions.tasks.sync_revenuecat_user_task",
        "RevenueCat 订阅",
        "subscriptions",
    ),
    (
        "task_system.notification_tasks.dispatch_task_notification_task",
        "任务通知",
        "celery",
    ),
)


def managed_tasks():
    labels = {name: domain for name, domain, _ in _TASK_LABELS}
    routes = settings.CELERY_TASK_ROUTES
    scheduled = {
        v["task"]: v.get("options", {}) for v in settings.CELERY_BEAT_SCHEDULE.values()
    }
    for name in sorted(set(labels) | set(routes) | set(scheduled)):
        queue = (
            scheduled.get(name, {}).get("queue")
            or routes.get(name, {}).get("queue")
            or settings.CELERY_TASK_DEFAULT_QUEUE
        )
        yield name, labels.get(name, name.partition(".")[0]), queue


CELERY_MANAGED_TASKS = tuple(managed_tasks())


def _celery_registered_tasks_status() -> dict:
    """Verify task registration, not merely worker process/queue health.

    A worker can answer ping and consume ``chat.events`` while rejecting every
    event relay job when the module defining that task was never imported.
    ``inspect registered`` is the only useful readiness signal for this class
    of failure.
    """

    timeout_seconds = 4
    cmd = [
        sys.executable,
        "-m",
        "celery",
        "-A",
        "SparkService",
        "inspect",
        "registered",
        "--timeout=2",
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        output = (proc.stdout or "").strip()
        observed = set(re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", output))
        registered = [name for name in CHAT_AI_REQUIRED_TASKS if name in observed]
        missing = [name for name in CHAT_AI_REQUIRED_TASKS if name not in observed]
        all_required = [name for name, _domain, _queue in CELERY_MANAGED_TASKS]
        all_registered = [name for name in all_required if name in observed]
        all_missing = [name for name in all_required if name not in observed]
        return {
            "healthy": proc.returncode == 0 and not missing,
            "required": list(CHAT_AI_REQUIRED_TASKS),
            "registered": registered,
            "missing": missing,
            "all_healthy": proc.returncode == 0 and not all_missing,
            "all_required": all_required,
            "all_registered": all_registered,
            "all_missing": all_missing,
            "inventory": [
                {
                    "name": name,
                    "domain": domain,
                    "queue": queue,
                    "registered": name in all_registered,
                }
                for name, domain, queue in CELERY_MANAGED_TASKS
            ],
            "returncode": proc.returncode,
            "output": output[:2000],
            "error": (proc.stderr or "").strip()[:500],
        }
    except Exception as exc:
        return {
            "healthy": False,
            "required": list(CHAT_AI_REQUIRED_TASKS),
            "registered": [],
            "missing": list(CHAT_AI_REQUIRED_TASKS),
            "all_healthy": False,
            "all_required": [name for name, _domain, _queue in CELERY_MANAGED_TASKS],
            "all_registered": [],
            "all_missing": [name for name, _domain, _queue in CELERY_MANAGED_TASKS],
            "inventory": [
                {"name": name, "domain": domain, "queue": queue, "registered": False}
                for name, domain, queue in CELERY_MANAGED_TASKS
            ],
            "returncode": -1,
            "output": "",
            "error": str(exc)[:500],
        }


def _celery_worker_queue_names() -> list[str]:
    configured = (
        os.getenv("CELERY_QUEUES") or getattr(settings, "CELERY_QUEUES", "") or ""
    ).strip()
    names = [item.strip() for item in configured.split(",") if item.strip()]
    if not names:
        names = ["celery"]
    for route in (getattr(settings, "CELERY_TASK_ROUTES", {}) or {}).values():
        if isinstance(route, dict):
            queue = str(route.get("queue") or "").strip()
            if queue:
                names.append(queue)
    names.extend(queue for _, _, queue in CELERY_MANAGED_TASKS)
    return list(dict.fromkeys(names))


def _redis_broker_display(broker_url: str) -> str:
    try:
        parsed = urlparse(broker_url)
        if (parsed.scheme or "").lower() == "unix":
            path = parsed.path or ""
            return path[:120] if path else "unix"
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port if parsed.port is not None else 6379
        db = (parsed.path or "/0").strip("/") or "0"
        return f"{host}:{port}/{db}"
    except Exception:
        return "(unparsed)"


def _celery_redis_status() -> dict:
    raw = (getattr(settings, "CELERY_BROKER_URL", None) or "").strip()
    if not raw:
        return {
            "healthy": False,
            "display": "-",
            "error": "CELERY_BROKER_URL not configured",
        }

    scheme = (urlparse(raw).scheme or "").lower()
    if "redis" not in scheme and scheme != "unix":
        return {
            "healthy": False,
            "display": _redis_broker_display(raw),
            "error": f"broker scheme is not redis: {scheme or '(empty)'}",
        }

    try:
        import redis as redis_lib

        client = redis_lib.from_url(raw, socket_connect_timeout=2.0, socket_timeout=2.0)
        client.ping()
        return {"healthy": True, "display": _redis_broker_display(raw), "error": ""}
    except Exception as exc:
        return {
            "healthy": False,
            "display": _redis_broker_display(raw),
            "error": str(exc)[:500],
        }


def _redis_start_command_from_settings() -> str:
    return (
        os.getenv("REDIS_START_COMMAND")
        or getattr(settings, "REDIS_START_COMMAND", "")
        or ""
    ).strip()


def _redis_stop_command_from_settings() -> str:
    return (
        os.getenv("REDIS_STOP_COMMAND")
        or getattr(settings, "REDIS_STOP_COMMAND", "")
        or ""
    ).strip()


def _redis_locally_manageable(broker_url: str) -> bool:
    broker_url = (broker_url or "").strip()
    if not broker_url:
        return False
    if _redis_start_command_from_settings() or _redis_stop_command_from_settings():
        return True
    parsed = urlparse(broker_url)
    scheme = (parsed.scheme or "").lower()
    if "redis" not in scheme:
        return False
    if scheme == "unix":
        return False
    if "+" in scheme:
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return True
    return host in ("127.0.0.1", "localhost", "::1")


def _redis_broker_tcp_port(broker_url: str) -> int:
    try:
        parsed = urlparse(broker_url)
        if parsed.port is not None:
            return int(parsed.port)
    except (TypeError, ValueError):
        pass
    return 6379


def _run_subprocess_logged(cmd: list[str], timeout: int) -> tuple[int, str, str]:
    proc = subprocess.run(
        cmd,
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return proc.returncode, out[:800], (proc.stderr or "").strip()[:400]


def _try_start_local_redis() -> dict:
    raw = (getattr(settings, "CELERY_BROKER_URL", None) or "").strip()
    if not raw:
        return {"name": "redis", "action": "skipped_no_broker_url"}

    if not _redis_locally_manageable(raw):
        return {
            "name": "redis",
            "action": "skipped_remote_or_unix_broker_set_redis_start_command",
        }

    if _celery_redis_status()["healthy"]:
        return {"name": "redis", "action": "already_running"}

    custom = _redis_start_command_from_settings()
    if custom:
        try:
            cmd = shlex.split(custom, posix=(os.name != "nt"))
        except ValueError as exc:
            return {
                "name": "redis",
                "action": f"invalid_redis_start_command:{exc}"[:200],
            }
        rc, combined, _err = _run_subprocess_logged(cmd, timeout=45)
        time.sleep(0.4)
        if _celery_redis_status()["healthy"]:
            return {"name": "redis", "action": "started_custom_command", "pid": None}
        return {
            "name": "redis",
            "action": f"custom_command_failed_rc{rc}:{combined}"[:500],
        }

    port = _redis_broker_tcp_port(raw)
    redis_bin = shutil.which("redis-server")
    if redis_bin:
        cmd = [redis_bin, "--port", str(port), "--daemonize", "yes"]
        rc, combined, _err = _run_subprocess_logged(cmd, timeout=15)
        time.sleep(0.4)
        if _celery_redis_status()["healthy"]:
            return {"name": "redis", "action": "started_redis_server", "pid": None}

    brew_hint = ""
    if sys.platform == "darwin":
        rc, combined, _err = _run_subprocess_logged(
            ["brew", "services", "start", "redis"], timeout=30
        )
        time.sleep(1.0)
        if _celery_redis_status()["healthy"]:
            return {"name": "redis", "action": "started_brew_services", "pid": None}
        brew_hint = combined if (rc != 0 and combined) else f"rc={rc}"

    if sys.platform == "linux":
        for unit in ("redis-server", "redis"):
            rc, combined, _err = _run_subprocess_logged(
                ["systemctl", "start", unit], timeout=30
            )
            time.sleep(0.6)
            if _celery_redis_status()["healthy"]:
                return {
                    "name": "redis",
                    "action": f"started_systemctl_{unit}",
                    "pid": None,
                }

    last = "no_strategy_succeeded"
    if sys.platform == "darwin" and brew_hint:
        last = f"brew:{brew_hint[:400]}"
    return {"name": "redis", "action": f"start_failed:{last}"[:500]}


def _try_stop_local_redis() -> dict:
    raw = (getattr(settings, "CELERY_BROKER_URL", None) or "").strip()
    if not raw:
        return {"name": "redis", "action": "skipped_no_broker_url"}

    if not _redis_locally_manageable(raw):
        return {
            "name": "redis",
            "action": "skipped_remote_or_unix_broker_set_redis_stop_command",
        }

    if not _celery_redis_status()["healthy"]:
        return {"name": "redis", "action": "already_stopped"}

    custom = _redis_stop_command_from_settings()
    if custom:
        try:
            cmd = shlex.split(custom, posix=(os.name != "nt"))
        except ValueError as exc:
            return {
                "name": "redis",
                "action": f"invalid_redis_stop_command:{exc}"[:200],
            }
        rc, combined, _err = _run_subprocess_logged(cmd, timeout=45)
        time.sleep(0.5)
        if not _celery_redis_status()["healthy"]:
            return {"name": "redis", "action": "stopped_custom_command", "pid": None}
        return {
            "name": "redis",
            "action": f"custom_stop_failed_rc{rc}:{combined}"[:500],
        }

    port = _redis_broker_tcp_port(raw)
    cli = shutil.which("redis-cli")
    if cli:
        _run_subprocess_logged([cli, "-p", str(port), "shutdown"], timeout=15)
        time.sleep(0.5)
        if not _celery_redis_status()["healthy"]:
            return {"name": "redis", "action": "stopped_redis_cli", "pid": None}

    if sys.platform == "darwin":
        _run_subprocess_logged(["brew", "services", "stop", "redis"], timeout=30)
        time.sleep(0.8)
        if not _celery_redis_status()["healthy"]:
            return {"name": "redis", "action": "stopped_brew_services", "pid": None}

    if sys.platform == "linux":
        for unit in ("redis-server", "redis"):
            _run_subprocess_logged(["systemctl", "stop", unit], timeout=30)
            time.sleep(0.6)
            if not _celery_redis_status()["healthy"]:
                return {
                    "name": "redis",
                    "action": f"stopped_systemctl_{unit}",
                    "pid": None,
                }

    if not _celery_redis_status()["healthy"]:
        return {"name": "redis", "action": "stopped", "pid": None}

    return {"name": "redis", "action": "stop_failed:still_reachable", "pid": None}


def _get_celery_runtime_status() -> dict:
    local = settings.ADMIN_LOCAL_PROCESS_CONTROL
    worker_pid = _read_pid(RUN_DIR / "celery_worker.pid") if local else None
    beat_pid = _read_pid(RUN_DIR / "celery_beat.pid") if local else None
    ping = _celery_ping_status()
    worker_running = ping["healthy"]
    beat_running = _is_pid_running(beat_pid) if local else None
    queues = None
    if worker_running:
        try:
            from celery import current_app as app

            active = app.control.inspect(timeout=1).active_queues()
            if active:
                queues = sorted(
                    {row["name"] for rows in active.values() for row in rows}
                )
        except Exception:
            # An unavailable inspector must not masquerade as configured subscriptions.
            queues = None
    missing_queues = sorted(set(_celery_worker_queue_names()) - set(queues or []))
    registered_tasks = (
        _celery_registered_tasks_status()
        if worker_running
        else {
            "healthy": False,
            "required": list(CHAT_AI_REQUIRED_TASKS),
            "registered": [],
            "missing": list(CHAT_AI_REQUIRED_TASKS),
            "returncode": -1,
            "output": "",
            "error": "worker_not_running_or_unreachable",
        }
    )
    redis_status = _celery_redis_status()
    broker_url = (getattr(settings, "CELERY_BROKER_URL", None) or "").strip()
    redis_status["local_manageable"] = _redis_locally_manageable(broker_url)
    from diary_presets.processor_runtime import runtime_status

    preset = runtime_status()

    return {
        "host": socket.gethostname(),
        "worker": {"pid": worker_pid, "running": worker_running},
        "beat": {"pid": beat_pid, "running": beat_running},
        "preset_processor": preset,
        "overall_running": worker_running
        and beat_running
        and (not preset["enabled"] or preset["running"]),
        "overall_healthy": worker_running
        and not missing_queues
        and beat_running
        and ping["healthy"]
        and redis_status["healthy"]
        and registered_tasks.get("all_healthy", False)
        and (not preset["enabled"] or preset["healthy"]),
        "ping": ping,
        "registered_tasks": registered_tasks,
        "redis": redis_status,
        "worker_queues": queues,
        "configured_queues": _celery_worker_queue_names(),
        "local_control": local,
        "missing_queues": missing_queues if queues is not None else None,
        "chat_ai": {
            "server_runs_enabled": bool(
                getattr(settings, "CHAT_AI_SERVER_RUNS_ENABLED", False)
            ),
            "run_executor": str(getattr(settings, "CHAT_AI_RUN_EXECUTOR", "disabled")),
        },
        "run_dir": str(RUN_DIR),
        "log_dir": str(LOG_DIR),
    }


def queue_health():
    from accounts.models import BackupCleanup
    from support_center.models import GarbageObject
    from diary_customizations.models import CustomizationCleanup
    from notification_center.models import (
        ChannelDelivery,
        DispatchClaim,
        NotificationOutbox,
    )

    now = timezone.now()
    stale = now - timedelta(minutes=5)
    due = Q(available_at=None) | Q(available_at__lte=now)
    state = NotificationOutbox.Status
    counts = NotificationOutbox.objects.aggregate(
        ready=Count("pk", filter=Q(status=state.PENDING) & due),
        scheduled=Count("pk", filter=Q(status=state.PENDING, available_at__gt=now)),
        processing=Count("pk", filter=Q(status=state.PROCESSING)),
        failed=Count("pk", filter=Q(status=state.FAILED)),
        stale=Count("pk", filter=Q(status=state.PROCESSING, updated_at__lt=stale)),
    )
    counts["unknown"] = (
        DispatchClaim.objects.filter(
            Q(outcome="unknown") | Q(outcome="sending", started_at__lte=stale)
        ).count()
        + ChannelDelivery.objects.filter(
            status=ChannelDelivery.Status.SUBMIT_UNKNOWN
        ).count()
    )
    counts["cleanup_due"] = counts["cleanup_failed"] = 0
    for model in (BackupCleanup, GarbageObject, CustomizationCleanup):
        stats = model.objects.aggregate(
            cleanup_due=Count("pk", filter=due),
            cleanup_failed=Count("pk", filter=~Q(last_error="")),
        )
        for name, value in stats.items():
            counts[name] += value
    return counts


class AdminAsyncTaskDashboardView(APIView):
    permission_classes = [PlatformPermission]
    required_permission_code = "menu:tasks:dashboard"

    def get(self, request):
        try:
            window_hours = int(request.query_params.get("window_hours") or 24)
            limit = int(request.query_params.get("limit") or 20)
        except ValueError:
            return error_response(
                msg="时间范围和数量必须为整数", code=40001, status_code=400
            )
        window_hours = max(1, min(window_hours, 168))
        limit = max(1, min(limit, 100))

        since = timezone.now() - timedelta(hours=window_hours)
        recent = TaskResult.objects.filter(date_done__gte=since)

        aggregate = recent.aggregate(
            total_recent=Count("id"),
            success=Count("id", filter=Q(status="SUCCESS")),
            failure=Count("id", filter=Q(status="FAILURE")),
            pending=Count("id", filter=Q(status="PENDING")),
            started=Count("id", filter=Q(status="STARTED")),
            retry=Count("id", filter=Q(status="RETRY")),
            revoked=Count("id", filter=Q(status="REVOKED")),
        )
        total_recent = int(aggregate.get("total_recent") or 0)
        failed = int(aggregate.get("failure") or 0)
        status_counter = {
            "success": int(aggregate.get("success") or 0),
            "failure": failed,
            "pending": int(aggregate.get("pending") or 0),
            "started": int(aggregate.get("started") or 0),
            "retry": int(aggregate.get("retry") or 0),
            "revoked": int(aggregate.get("revoked") or 0),
        }

        def _business_metrics(task_name_fragments: list[str]) -> dict:
            condition = Q()
            for fragment in task_name_fragments:
                condition |= Q(task_name__icontains=fragment)
            scoped = recent.filter(condition)
            scoped_agg = scoped.aggregate(
                total=Count("id"),
                success=Count("id", filter=Q(status="SUCCESS")),
                failure=Count("id", filter=Q(status="FAILURE")),
                pending=Count("id", filter=Q(status="PENDING")),
                started=Count("id", filter=Q(status="STARTED")),
                retry=Count("id", filter=Q(status="RETRY")),
            )
            return {
                "total": int(scoped_agg.get("total") or 0),
                "success": int(scoped_agg.get("success") or 0),
                "failure": int(scoped_agg.get("failure") or 0),
                "running": int(scoped_agg.get("pending") or 0)
                + int(scoped_agg.get("started") or 0)
                + int(scoped_agg.get("retry") or 0),
            }

        notification_counter = _business_metrics(
            ["notification_center.tasks.execute_notification_campaign_task"]
        )
        deactivation_counter = _business_metrics(
            [
                "process_deactivation_task",
                "deactivation.tasks.process_deactivation_task",
            ]
        )

        periodic_total = PeriodicTask.objects.count()
        periodic_enabled = PeriodicTask.objects.filter(enabled=True).count()
        periodic_disabled = max(periodic_total - periodic_enabled, 0)

        latest_tasks = list(
            recent.order_by("-date_done", "-pk")
            .annotate(has_traceback=Q(traceback__isnull=False) & ~Q(traceback=""))
            .values("task_id", "task_name", "status", "date_done", "has_traceback")[
                :limit
            ]
        )

        failure_rate = (
            round((failed / total_recent) * 100, 2) if total_recent > 0 else 0.0
        )
        running_like = (
            status_counter["pending"]
            + status_counter["started"]
            + status_counter["retry"]
        )
        payload = {
            "summary": {
                "window_hours": window_hours,
                "queues": queue_health(),
                "history_enabled": settings.CELERY_RESULT_BACKEND == "django-db",
                "total_recent": total_recent,
                "status_counter": status_counter,
                "periodic_total": periodic_total,
                "periodic_enabled": periodic_enabled,
                "periodic_disabled": periodic_disabled,
                "failure_rate": failure_rate,
                "running_like": running_like,
                "business_counter": {
                    "notification": notification_counter,
                    "deactivation": deactivation_counter,
                },
            },
            "recent_tasks": latest_tasks,
        }
        return success_response(
            payload, msg="success", code=0, status_code=status.HTTP_200_OK
        )


class AdminAsyncTaskManagerStatusView(APIView):
    permission_classes = [PlatformPermission]
    required_permission_code = "menu:tasks:manager"

    def get(self, request):
        payload = _get_celery_runtime_status()
        return success_response(
            payload, msg="success", code=0, status_code=status.HTTP_200_OK
        )


class AdminAsyncTaskManagerControlView(APIView):
    permission_classes = [PlatformPermission]
    required_permission_code = "button:tasks:manager:control"

    def post(self, request, action: str):
        if not settings.ADMIN_LOCAL_PROCESS_CONTROL:
            return error_response(
                msg="当前部署由外部进程管理器托管", code=40302, status_code=403
            )
        action = (action or "").strip().lower()
        if action not in {"start", "stop", "restart", "start_redis", "stop_redis"}:
            return error_response(
                msg="invalid_action",
                code=40001,
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        if action == "start_redis":
            operations = [_try_start_local_redis()]
            payload = {
                "action": action,
                "operations": operations,
                "status": _get_celery_runtime_status(),
            }
            write_audit_log(
                request,
                action="admin.tasks.manager.start_redis",
                resource_type="celery_runtime",
                status_code=200,
                response_payload=payload,
            )
            return success_response(
                payload, msg="success", code=0, status_code=status.HTTP_200_OK
            )

        if action == "stop_redis":
            operations = [_try_stop_local_redis()]
            payload = {
                "action": action,
                "operations": operations,
                "status": _get_celery_runtime_status(),
            }
            write_audit_log(
                request,
                action="admin.tasks.manager.stop_redis",
                resource_type="celery_runtime",
                status_code=200,
                response_payload=payload,
            )
            return success_response(
                payload, msg="success", code=0, status_code=status.HTTP_200_OK
            )

        # Keep the worker subscribed to every routed notification queue.  A
        # worker without -Q only consumes the default ``celery`` queue, which
        # leaves notification outbox rows stuck in PROCESSING forever after
        # the task router sends them to their dedicated queues.
        celery_worker_cmd = [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "SparkService",
            "worker",
            "--loglevel=INFO",
            "-Q",
            ",".join(_celery_worker_queue_names()),
        ]
        celery_beat_cmd = [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "SparkService",
            "beat",
            "--loglevel=INFO",
        ]

        operations: list[dict] = []
        if action in {"stop", "restart"}:
            operations.append(_stop_process("celery_beat.pid", "celery_beat"))
            operations.append(_stop_process("celery_worker.pid", "celery_worker"))

        if action in {"start", "restart"}:
            operations.append(
                _start_process_if_needed(
                    "celery_worker.pid", "celery_worker", celery_worker_cmd
                )
            )
            operations.append(
                _start_process_if_needed(
                    "celery_beat.pid", "celery_beat", celery_beat_cmd
                )
            )

        payload = {
            "action": action,
            "operations": operations,
            "status": _get_celery_runtime_status(),
        }
        write_audit_log(
            request,
            action=f"admin.tasks.manager.{action}",
            resource_type="celery_runtime",
            status_code=200,
            response_payload=payload,
        )
        return success_response(
            payload, msg="success", code=0, status_code=status.HTTP_200_OK
        )
