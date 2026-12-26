#!/usr/bin/env bash
# Disposable MySQL 8 rehearsal. No .env, existing database or external provider.
set -euo pipefail
cd "$(dirname "$0")/.."
for binary in mysqld mysql mysqladmin; do command -v "$binary" >/dev/null; done
test -x .venv/bin/python
mode=${1:---smoke}
case "$mode" in
    --smoke|--upgrade|--chat-bench) ;;
    *) echo "Usage: $0 [--smoke|--upgrade|--chat-bench]" >&2; exit 2 ;;
esac
root=$PWD
.venv/bin/python -B scripts/check_architecture.py
umask 077
work=$(mktemp -d /tmp/tdmysql.XXXXXX)
sock="$work/db.sock"
server=
cleanup() {
    if [[ -n "$server" ]] && kill -0 "$server" 2>/dev/null; then
        mysqladmin --no-defaults --protocol=SOCKET -uroot -S "$sock" shutdown || kill "$server"
        wait "$server" || true
    fi
    rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
mysqld --no-defaults --datadir="$work/data" --initialize-insecure >"$work/init.log" 2>&1 || { cat "$work/init.log"; exit 1; }
mysqld --no-defaults --datadir="$work/data" --socket="$sock" --skip-networking --mysqlx=OFF \
    --pid-file="$work/db.pid" --log-error="$work/server.log" --innodb-flush-log-at-trx-commit=2 \
    --innodb-lock-wait-timeout=2 --skip-log-bin &
server=$!
for attempt in {1..120}; do
    if mysqladmin --no-defaults --protocol=SOCKET -uroot -S "$sock" ping >/dev/null 2>&1; then break; fi
    kill -0 "$server" || { cat "$work/server.log"; exit 1; }
    sleep 0.5
done
mysql --no-defaults --protocol=SOCKET -uroot -S "$sock" -e 'CREATE DATABASE merge_rehearsal CHARACTER SET utf8mb4'
cat > "$work/sitecustomize.py" <<'PY'
import os
import sys

def offline(event, args):
    if event == 'socket.connect' and args[1] == os.environ['SPARK_TEST_MYSQL_SOCKET']:
        return
    if event in {'socket.connect', 'socket.getaddrinfo', 'socket.sendto'}:
        raise OSError('Outbound connections disabled in merge rehearsal')
sys.addaudithook(offline)
PY
offline_python() {
    env -i PATH="$PATH" HOME="$work" PYTHONPATH="$work" PYTHONDONTWRITEBYTECODE=1 \
        DJANGO_SETTINGS_MODULE=SparkService.test_settings LOG_API_IO_ENABLED=false \
        SPARK_TEST_MYSQL_SOCKET="$sock" PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 "$root/.venv/bin/python" "$@"
}
manage() {
    offline_python manage.py "$@"
}
if [[ "$mode" == "--chat-bench" ]]; then
    offline_python -m scripts.benchmark_chat_sync
    exit 0
fi
if [[ "$mode" == "--upgrade" ]]; then
    # Only the historical Python sources are needed. Never copy secrets or run the previous deployment.
    mkdir "$work/original"
    git archive 1c671029 -- '*.py' ':!.venv' ':!backoffice-web' ':!chat-web' | tar -xf - -C "$work/original"
    cp SparkService/test_settings.py "$work/original/SparkService/"
    (
        cd "$work/original"
        manage migrate --noinput --verbosity 0
        offline_python "$root/scripts/legacy_upgrade_probe.py" seed
    )
fi
manage migrate --noinput --verbosity 0
if [[ "$mode" == "--upgrade" ]]; then
    offline_python scripts/legacy_upgrade_probe.py verify
    offline_python -m tests.queue_upgrade_probe
fi
manage makemigrations --check --dry-run
rehearse() {
    manage "$@" --batch B01
    manage "$@" --batch B01 --apply
    manage "$@" --batch B01 --apply
}
rehearse import_travel_accounts shared/accounts/fixtures/travel_accounts_synthetic.json
rehearse import_travel_snapshot products/travel/billing/fixtures/travel_wallet_synthetic.json
if [[ "$mode" == "--upgrade" ]]; then
    manage test --noinput
    offline_python - <<'PY'
import django
import pytest
from pathlib import Path
django.setup()
targets = [str(path) for folder in ('products/health/chat_sync/tests', 'web/chat/contracts')
           for path in Path(folder).rglob('test*.py')
           if any(line.startswith('def test_') for line in path.read_text().splitlines())]
assert targets
raise SystemExit(pytest.main(['-q', '--import-mode=importlib', '-p', 'no:cacheprovider', *targets]))
PY
    exit 0
fi
manage test --noinput common.test_sparkclient_194 accounts.tests_sparkclient_legacy notification_center.test_legacy_health common.tests_product_scope accounts.tests_travel_import billing.test_snapshot_import \
    public_experience.tests_invitation_otp notification_center.tests medical.tests_member_permission backoffice.tests_conversation file_manager
