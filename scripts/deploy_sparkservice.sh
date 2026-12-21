#!/usr/bin/env bash
# 只发布应用。生产配置、证书、Compose 和 Docker 模板由服务器管理。
set -euo pipefail
fail() { echo "发布中止：$*" >&2; exit 2; }
mode="${1:---publish}"
[[ $# -le 1 ]] || fail "用法：$0 [--check|--build-only|--publish]"
case "$mode" in --check|--build-only|--publish) ;; *) fail "未知参数 $mode";; esac
[[ "${SYNC_DEPLOY_ENV:-0}" == 0 && -z "${DEPLOY_ENV_FILE:-}" ]] ||
  fail "禁止上传本地配置，请移除 SYNC_DEPLOY_ENV 和 DEPLOY_ENV_FILE"
[[ "${CANCEL_RUNNING_DEPLOY:-0}" == 0 ]] || fail "不能强制取消正在执行的发布"

here="$(cd "$(dirname "$0")" && pwd)"
src="$(cd "${SRC_DIR:-$here/..}" && pwd)"
host="${REMOTE_HOST:-root@139.196.215.51}"
base="${REMOTE_BASE:-/root/2026}"
while [[ "$base" != / && "$base" == */ ]]; do base="${base%/}"; done
[[ "$host" =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.@-]*$ ]] || fail "SSH 地址不合法"
[[ "$base" =~ ^/[a-zA-Z0-9_./-]+$ && "$base" != *..* ]] || fail "发布目录不合法"
[[ -s "$src/manage.py" && -s "$src/requirements.txt" ]] || fail "找不到后端源码"
for cmd in rsync python3 tar; do command -v "$cmd" >/dev/null || fail "缺少 $cmd"; done
# 不转发开发机导出的 Django、Compose、Vite、Next 或包源配置。
clean() { env -i PATH="$PATH" HOME="$HOME" LANG=en_US.UTF-8 NEXT_TELEMETRY_DISABLED=1 CI=1 "$@"; }
remote() { clean ssh -o BatchMode=yes -o ConnectTimeout=12 "$host" "cd '$base' && env -i HOME=\"\$HOME\" PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 python3.12 -I - $1" < "$here/spark_release.py"; }
if [[ "$mode" != --build-only ]]; then
  remote check
fi

work="$(mktemp -d /tmp/spark-release.XXXXXXXX)"
trap 'rm -rf "$work"' EXIT
out="$work/package"
mkdir -p "$out/backend" "$out/sites"
# 一条打包路径，不把仓库根目录、模板目录或本机依赖树整体上传。
exclude=(--exclude='.env*' --exclude='*.env*' --exclude='.deploy.env*'
  --exclude='.secrets*' --exclude='apns_keys' --exclude='*.p8' --exclude='*.key'
  --exclude='*.p12' --exclude='*.pem' --exclude='.npmrc' --exclude='.git'
  --exclude='*.sql*' --exclude='*.sqlite*' --exclude='*.rdb' --exclude='*.log*'
  --exclude='.DS_Store' --exclude='._*' --exclude='__pycache__' --exclude='*.pyc'
  --exclude='.venv' --exclude='logs' --exclude='node_modules' --exclude='.next'
  --exclude='dist' --exclude='coverage' --exclude='test-results' --exclude='playwright-report')
cd "$src"
# 后端模块使用显式清单，新增一级应用时同步更新此处。
modules=(SparkService accounts ai_config ai_production ai_runtime app_version backoffice
  billing chat_sync common components content diary_customizations diary_presets file_manager
  font_library hospital_care material_library medical notification_center nutrition print_orders
  public_experience regions subscriptions support_center task_system zdk_migration scripts)
clean rsync -rt "${exclude[@]}" --exclude='*/deploy_sparkservice.sh' --exclude='spark_release.py' \
  manage.py requirements*.txt "${modules[@]}" "$out/backend/"
[[ -s "$out/backend/billing/certificates/AppleRootCA-G3.cer" ]] || fail "缺少 Apple 根证书"

build_site() {
  local name="$1" dir="$2" dest="$out/sites/$3"
  mkdir -p "$work/$name" "$dest"
  clean rsync -rt "${exclude[@]}" "$dir/" "$work/$name/"
  (
    cd "$work/$name"
    clean pnpm install --frozen-lockfile --ignore-scripts
    case "$name" in
      admin) clean env VITE_API_BASE_URL=https://api.dreamwhale.top pnpm build ;;
      open) clean env VITE_API_BASE_URL='' pnpm build ;;
      chat) clean env NEXT_PUBLIC_SPARK_WS_BASE_URL='' NEXT_PUBLIC_SPARK_CLIENT_LOGS=false pnpm build ;;
    esac
    if [[ "$name" == chat ]]; then
      clean rsync -a --safe-links --exclude='.env*' --exclude='*.env*' .next/standalone/ "$dest/"
      clean rsync -a .next/static/ "$dest/.next/static/"
      if [[ -d public ]]; then clean rsync -a public/ "$dest/public/"; fi
      [[ -s "$dest/server.js" ]] || fail "缺少 chat-web server.js"
    else
      clean rsync -a dist/ "$dest/"
      [[ -s "$dest/index.html" ]] || fail "缺少 $name 首页"
    fi
  )
}
if [[ "${BUILD_FRONTEND_LOCAL:-1}" == 1 ]]; then build_site admin "$src/backoffice-web" frontend-dist; fi
if [[ "${BUILD_OPEN_WEB_LOCAL:-1}" == 1 ]]; then build_site open "$src/open-web" open-web-dist; fi
if [[ "${BUILD_CHAT_WEB_LOCAL:-1}" == 1 ]]; then build_site chat "$src/chat-web" chat-web-standalone; fi
clean env COPYFILE_DISABLE=1 tar -czf "$work/release.tgz" -C "$out" backend sites
digest="$(clean python3 -I "$here/spark_release.py" inspect "$work/release.tgz")"
echo "发布包检查通过 SHA256=$digest"
if [[ "$mode" != --publish ]]; then echo "仅检查，未上传或发布"; exit 0; fi
# 只上传经过审查的单个压缩包，目录由远端安全创建。
stage="$(remote prepare)"
[[ "$stage" =~ ^shared/backups/\.incoming-[A-Za-z0-9_-]+$ ]] || fail "临时目录异常"
clean scp -q -o BatchMode=yes "$work/release.tgz" "$host:$base/$stage/release.tgz"
remote "publish $stage $digest"
