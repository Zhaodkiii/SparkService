#!/usr/bin/env bash
# 启用严格模式：遇到错误立即退出、使用未定义变量退出、管道失败时整体失败
set -euo pipefail

# ========== 1. 定义基础路径与配置变量 ==========
# 项目源码目录（默认取当前脚本的上一级目录）
SRC_DIR="${SRC_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
# 服务器模板目录（存放部署脚本等）
SERVER_TEMPLATE_DIR="${SERVER_TEMPLATE_DIR:-$(cd "$SRC_DIR/.." && pwd)/2026}"
# 前端后台目录
FRONTEND_DIR="${FRONTEND_DIR:-$SRC_DIR/backoffice-web}"
# 开放端前端目录（承载分享、内容等公开页面）
OPEN_WEB_DIR="${OPEN_WEB_DIR:-$SRC_DIR/open-web}"
# Web AI 对话前端目录（Next.js standalone）
CHAT_WEB_DIR="${CHAT_WEB_DIR:-$SRC_DIR/chat-web}"
# 远程服务器地址（用户名@IP）
REMOTE_HOST="${REMOTE_HOST:-root@139.196.215.51}"
# 远程服务器部署根目录
REMOTE_BASE="${REMOTE_BASE:-/root/2026}"
# 开放端前端静态目录（由 Docker open_web 容器托管）
OPEN_WEB_REMOTE_DIR="${OPEN_WEB_REMOTE_DIR:-$REMOTE_BASE/shared/open-web-dist}"
# Web AI 对话前端 standalone 目录（由 Docker chat_web 容器托管）
CHAT_WEB_REMOTE_DIR="${CHAT_WEB_REMOTE_DIR:-$REMOTE_BASE/shared/chat-web-standalone}"
# 远程上传文件存放目录
UPLOAD_DIR="$REMOTE_BASE/uploads"
# 远程脚本存放目录
REMOTE_BIN="$REMOTE_BASE/bin"
# 远程执行的部署脚本路径 这会是就分支。
REMOTE_DEPLOY="$REMOTE_BIN/deploy_remote.sh"
# 生产环境默认使用服务器上的配置，显式启用同步时才读取本地文件。
DEPLOY_ENV_FILE="${DEPLOY_ENV_FILE:-$SRC_DIR/.env}"
# 是否同步本地 .env 到服务器 .deploy.env（1=启用，0=关闭）
PRODUCTION_TRAVEL=0
if [[ "$REMOTE_HOST" == "root@139.196.215.51" && "$REMOTE_BASE" == "/root/2026" ]]; then
  PRODUCTION_TRAVEL=1
  SYNC_DEPLOY_ENV="${SYNC_DEPLOY_ENV:-0}"
else
  SYNC_DEPLOY_ENV="${SYNC_DEPLOY_ENV:-1}"
fi
# 服务器 Docker Compose 使用的环境变量文件
REMOTE_DEPLOY_ENV="$REMOTE_BASE/.deploy.env"
# PyPI 镜像源（阿里云 HTTPS，避免新版 pip 拒绝不可信 HTTP 源）
PIP_INDEX_URL="${PIP_INDEX_URL:-https://mirrors.aliyun.com/pypi/simple/}"
# 前端生产 API 地址
VITE_API_BASE_URL="${VITE_API_BASE_URL:-https://api.dreamhua.top}"
# 开放端前端 API 地址；默认留空，使用同域 /api/ 反代到后端
OPEN_WEB_API_BASE_URL="${OPEN_WEB_API_BASE_URL:-}"
# Web AI 对话前端 WebSocket 地址；默认留空，使用同域 wss://chat.dreamwhale.top/ws/
NEXT_PUBLIC_SPARK_WS_BASE_URL="${NEXT_PUBLIC_SPARK_WS_BASE_URL:-}"
# 是否在本地构建前端并上传 dist，避免 2C2G 服务器构建时卡死
BUILD_FRONTEND_LOCAL="${BUILD_FRONTEND_LOCAL:-1}"
# 是否在本地构建开放端前端并上传 dist
BUILD_OPEN_WEB_LOCAL="${BUILD_OPEN_WEB_LOCAL:-1}"
# 是否在本地构建 Web AI 对话前端并上传 Next standalone
BUILD_CHAT_WEB_LOCAL="${BUILD_CHAT_WEB_LOCAL:-1}"
# 是否使用 rsync 同步（1=启用，0=关闭）
USE_RSYNC="${USE_RSYNC:-1}"
# 是否在新部署前取消服务器上未完成的旧部署（1=启用）
CANCEL_RUNNING_DEPLOY="${CANCEL_RUNNING_DEPLOY:-1}"

# ========== 2. 生成打包信息 ==========
# 时间戳：用于区分版本
TS="$(date +%Y%m%d_%H%M%S)"
# 打包文件名
PKG_NAME="sparkservice_${TS}.tgz"
# 本地临时打包路径
PKG_PATH="/tmp/$PKG_NAME"

# ========== 3. 打包排除文件/目录列表 ==========
# 这些文件不会被上传到服务器（版本控制、环境、缓存、日志、编译文件等）
EXCLUDES=(
  --exclude ".git"
  --exclude ".env"
  --exclude ".env.*"
  --exclude "数据库备份"
  --exclude "*.sql"
  --exclude "*.sql.gz"
  --exclude ".idea"
  --exclude ".vscode"
  --exclude ".venv"
  --exclude "venv"
  --exclude "**/__pycache__"
  --exclude "**/*.pyc"
  --exclude ".DS_Store"
  --exclude "**/.DS_Store"
  --exclude "node_modules"
  --exclude "backoffice-web/node_modules"
  --exclude "backoffice-web/dist"
  --exclude "share-web"
  --exclude "open-web/node_modules"
  --exclude "open-web/dist"
  --exclude "chat-web/node_modules"
  --exclude "chat-web/.next"
  --exclude "chat-web/test-results"
  --exclude "chat-web/playwright-report"
  --exclude "chat-web/coverage"
  --exclude "chat-web/.env.local"
  --exclude "logs"
  --exclude "run"
  --exclude "media"
  --exclude "staticfiles"
  --exclude "db.sqlite3"
  --exclude "dump.rdb"
  --exclude ".pytest_cache"
  --exclude "scripts/deploy_sparkservice.sh"
)

# ========== 4. 环境检查 ==========
# 检查 ssh 命令是否存在
command -v ssh >/dev/null || { echo "ssh not found" >&2; exit 2; }
# 检查 scp 命令是否存在
command -v scp >/dev/null || { echo "scp not found" >&2; exit 2; }
# 检查源码目录是否存在
[[ -d "$SRC_DIR" ]] || { echo "SRC_DIR not found: $SRC_DIR" >&2; exit 2; }
# 检查本地环境变量文件是否存在
if [[ "$SYNC_DEPLOY_ENV" == "1" ]]; then
  [[ -f "$DEPLOY_ENV_FILE" ]] || { echo "DEPLOY_ENV_FILE not found: $DEPLOY_ENV_FILE" >&2; exit 2; }
fi
# 检查服务器模板脚本目录是否存在
[[ -d "$SERVER_TEMPLATE_DIR/bin" ]] || { echo "server template bin not found: $SERVER_TEMPLATE_DIR/bin" >&2; exit 2; }
if [[ "$BUILD_FRONTEND_LOCAL" == "1" ]]; then
  [[ -d "$FRONTEND_DIR" ]] || { echo "FRONTEND_DIR not found: $FRONTEND_DIR" >&2; exit 2; }
  command -v pnpm >/dev/null || { echo "pnpm not found" >&2; exit 2; }
fi
if [[ "$BUILD_OPEN_WEB_LOCAL" == "1" ]]; then
  [[ -d "$OPEN_WEB_DIR" ]] || { echo "OPEN_WEB_DIR not found: $OPEN_WEB_DIR" >&2; exit 2; }
  command -v pnpm >/dev/null || { echo "pnpm not found" >&2; exit 2; }
fi
if [[ "$BUILD_CHAT_WEB_LOCAL" == "1" ]]; then
  [[ -d "$CHAT_WEB_DIR" ]] || { echo "CHAT_WEB_DIR not found: $CHAT_WEB_DIR" >&2; exit 2; }
  command -v pnpm >/dev/null || { echo "pnpm not found" >&2; exit 2; }
fi

# ========== 5. 远程初始化 ==========
# 如果上一次部署卡在 docker build / pull / migrate，会持有 /root/2026/.deploy.lock。
# 新部署前先终止旧 deploy_remote.sh，让 flock 自动释放，避免一直提示“已有部署任务正在执行”。
if [[ "$CANCEL_RUNNING_DEPLOY" == "1" ]]; then
  echo "==> 检查并取消服务器上未完成的旧部署任务"
  ssh "$REMOTE_HOST" 'REMOTE_DEPLOY="'"$REMOTE_DEPLOY"'"; /usr/local/bin/python3.12 - "$REMOTE_DEPLOY" <<'"'"'PY'"'"'
import os
import signal
import subprocess
import sys
import time

remote_deploy = sys.argv[1]
current_pid = os.getpid()

def find_deploy_pids():
    output = subprocess.check_output(["ps", "-eo", "pid=,args="], universal_newlines=True)
    pids = []
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        pid_text, _, args = line.partition(" ")
        try:
            pid = int(pid_text)
        except ValueError:
            continue
        if pid == current_pid:
            continue
        if remote_deploy in args and "deploy_remote.sh" in args and "python3.12 -" not in args:
            pids.append(pid)
    return pids

pids = find_deploy_pids()
if not pids:
    print("没有发现旧部署任务")
    raise SystemExit(0)

print("发现旧部署任务，正在终止: " + " ".join(map(str, pids)))
for pid in pids:
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass

time.sleep(3)
pids = find_deploy_pids()
if pids:
    print("旧部署任务未退出，强制终止: " + " ".join(map(str, pids)))
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
PY
  ' || {
    echo "⚠️  取消旧部署任务时 SSH 返回异常，继续执行新的部署"
  }
  ssh "$REMOTE_HOST" 'REMOTE_DEPLOY="'"$REMOTE_DEPLOY"'"; /usr/local/bin/python3.12 - "$REMOTE_DEPLOY" <<'"'"'PY'"'"'
import os
import subprocess
import sys

remote_deploy = sys.argv[1]
current_pid = os.getpid()
output = subprocess.check_output(["ps", "-eo", "pid=,args="], text=True)
for line in output.splitlines():
    line = line.strip()
    if not line:
        continue
    pid_text, _, args = line.partition(" ")
    try:
        pid = int(pid_text)
    except ValueError:
        continue
    if pid != current_pid and remote_deploy in args and "deploy_remote.sh" in args and "python3.12 -" not in args:
        print("⚠️  仍检测到旧部署任务残留，但继续尝试新部署")
        raise SystemExit(0)
print("旧部署任务已清理，继续部署")
PY
  ' || true
fi

# 在远程服务器创建必要目录
ssh "$REMOTE_HOST" "mkdir -p '$UPLOAD_DIR' '$REMOTE_BIN' '$REMOTE_BASE/shared/logs' '$REMOTE_BASE/shared/media' '$REMOTE_BASE/shared/staticfiles' '$REMOTE_BASE/shared/backups'"
# 合并生产环境只给三个 Python 服务挂载旅行配置，密钥始终留在服务器。
COMPOSE_TEMPLATE="$SERVER_TEMPLATE_DIR/docker-compose.yml"
if [[ "$PRODUCTION_TRAVEL" == "1" ]]; then
  ssh "$REMOTE_HOST" "test -s '$REMOTE_BASE/shared/travel-production/travel.env' && test -s '$REMOTE_BASE/shared/travel-production/print-payment.key'"
  COMPOSE_TEMPLATE="$(mktemp)"
  trap 'rm -f "$COMPOSE_TEMPLATE"' EXIT
  awk '
    /^  [a-zA-Z0-9_-]+:/ { backend = ($1 ~ /^(web|celery_worker|celery_beat):$/) }
    { print }
    backend && $2 == "./.deploy.env" { print "      - ./shared/travel-production/travel.env"; envs++ }
    backend && $2 == "./shared/staticfiles:/app/staticfiles" {
      print "      - ./shared/travel-production/print-payment.key:/app/.secrets/print-payment.key:ro"
      mounts++
    }
    END { if (envs != 3 || mounts != 3) exit 1 }
  ' "$SERVER_TEMPLATE_DIR/docker-compose.yml" > "$COMPOSE_TEMPLATE"
fi
# 同步 Docker Compose 服务器模板，但不覆盖生产 .deploy.env，也不上传运行数据。
if command -v rsync >/dev/null 2>&1; then
  rsync -az \
    --exclude ".deploy.env" \
    --exclude ".deploy.env.bak*" \
    --exclude "/docker-compose.yml" \
    --exclude "releases" \
    --exclude "uploads" \
    --exclude "shared" \
    "$SERVER_TEMPLATE_DIR"/ "$REMOTE_HOST:$REMOTE_BASE/"
else
  scp "$SERVER_TEMPLATE_DIR"/.dockerignore "$REMOTE_HOST:$REMOTE_BASE/"
  scp "$SERVER_TEMPLATE_DIR"/.docker.env.example "$REMOTE_HOST:$REMOTE_BASE/"
  scp "$SERVER_TEMPLATE_DIR"/.deploy.env.example "$REMOTE_HOST:$REMOTE_BASE/"
  scp -r "$SERVER_TEMPLATE_DIR"/bin "$SERVER_TEMPLATE_DIR"/docker "$REMOTE_HOST:$REMOTE_BASE/"
fi
scp "$COMPOSE_TEMPLATE" "$REMOTE_HOST:$REMOTE_BASE/docker-compose.yml"
# 给远程脚本添加执行权限
ssh "$REMOTE_HOST" "chmod +x '$REMOTE_BIN'/*.sh '$REMOTE_BASE'/docker/scripts/*.sh '$REMOTE_BASE'/docker/backup/*.sh"

# ========== 5.1 同步生产环境变量 ==========
# 服务器 Docker Compose 使用 $REMOTE_BASE/.deploy.env。
# 仅在启用同步时覆盖服务器 .deploy.env。
if [[ "$SYNC_DEPLOY_ENV" == "1" ]]; then
  echo "==> 同步环境变量：$DEPLOY_ENV_FILE -> $REMOTE_HOST:$REMOTE_DEPLOY_ENV"
  REMOTE_ENV_TMP="$UPLOAD_DIR/.deploy.env.${TS}.tmp"
  scp "$DEPLOY_ENV_FILE" "$REMOTE_HOST:$REMOTE_ENV_TMP"
  ssh "$REMOTE_HOST" "set -euo pipefail
    if [[ -f '$REMOTE_DEPLOY_ENV' ]]; then
      cp '$REMOTE_DEPLOY_ENV' '$REMOTE_DEPLOY_ENV.bak_${TS}'
    fi
    install -m 600 '$REMOTE_ENV_TMP' '$REMOTE_DEPLOY_ENV'
    rm -f '$REMOTE_ENV_TMP'
  "
else
  echo "==> 跳过环境变量同步：SYNC_DEPLOY_ENV=0"
fi

# ========== 6. 本地构建前端并上传 ==========
# 2C2G 服务器不适合跑 vue-tsc/vite build；前端在本机产出 dist，服务器只用 nginx 托管静态文件。
if [[ "$BUILD_FRONTEND_LOCAL" == "1" ]]; then
  echo "==> 本地构建前端：VITE_API_BASE_URL=$VITE_API_BASE_URL"
  (cd "$FRONTEND_DIR" && VITE_API_BASE_URL="$VITE_API_BASE_URL" pnpm install --frozen-lockfile && VITE_API_BASE_URL="$VITE_API_BASE_URL" pnpm build)
  ssh "$REMOTE_HOST" "mkdir -p '$REMOTE_BASE/shared/frontend-dist'"
  rsync -az --delete "$FRONTEND_DIR/dist"/ "$REMOTE_HOST:$REMOTE_BASE/shared/frontend-dist/"
fi

# ========== 6.1 本地构建开放端前端并上传 ==========
# open-web 由服务器 Docker open_web 容器托管，对外由 share.dreamwhale.top 反代到 2028。
if [[ "$BUILD_OPEN_WEB_LOCAL" == "1" ]]; then
  echo "==> 本地构建开放端前端：OPEN_WEB_API_BASE_URL=${OPEN_WEB_API_BASE_URL:-同域 /api/}"
  (cd "$OPEN_WEB_DIR" && pnpm install --frozen-lockfile && VITE_API_BASE_URL="$OPEN_WEB_API_BASE_URL" pnpm build)
  ssh "$REMOTE_HOST" "mkdir -p '$OPEN_WEB_REMOTE_DIR'"
  rsync -az --delete "$OPEN_WEB_DIR/dist"/ "$REMOTE_HOST:$OPEN_WEB_REMOTE_DIR/"
fi

# ========== 6.2 本地构建 Web AI 对话前端并上传 ==========
# chat-web 是 Next.js 服务端应用，本机产出 standalone，服务器只运行轻量 Node 容器。
if [[ "$BUILD_CHAT_WEB_LOCAL" == "1" ]]; then
  echo "==> 本地构建 Web AI 对话前端：chat.dreamwhale.top -> ${NEXT_PUBLIC_SPARK_WS_BASE_URL:-同域 /ws/}"
  (
    cd "$CHAT_WEB_DIR"
    pnpm install --frozen-lockfile
    NEXT_PUBLIC_SPARK_WS_BASE_URL="$NEXT_PUBLIC_SPARK_WS_BASE_URL" pnpm build
  )
  [[ -s "$CHAT_WEB_DIR/.next/standalone/server.js" ]] || { echo "没有找到 chat-web standalone server.js，请检查 next.config.ts output=standalone" >&2; exit 2; }
  ssh "$REMOTE_HOST" "mkdir -p '$CHAT_WEB_REMOTE_DIR/.next'"
  rsync -az --delete "$CHAT_WEB_DIR/.next/standalone"/ "$REMOTE_HOST:$CHAT_WEB_REMOTE_DIR/"
  rsync -az --delete "$CHAT_WEB_DIR/.next/static"/ "$REMOTE_HOST:$CHAT_WEB_REMOTE_DIR/.next/static/"
  if [[ -d "$CHAT_WEB_DIR/public" ]]; then
    rsync -az --delete "$CHAT_WEB_DIR/public"/ "$REMOTE_HOST:$CHAT_WEB_REMOTE_DIR/public/"
  fi
fi

# ========== 7. 代码打包并上传到远程 ==========
# 如果启用 rsync 且本地安装了 rsync，使用 rsync 同步
if [[ "$USE_RSYNC" == "1" ]] && command -v rsync >/dev/null 2>&1; then
  RSYNC_DIR="$UPLOAD_DIR/rsync_${TS}"
  # 同步代码到远程临时目录
  rsync -az --delete "${EXCLUDES[@]}" "$SRC_DIR"/ "$REMOTE_HOST:$RSYNC_DIR/"
  # 在远程将同步后的代码打包成压缩包，并删除临时目录
  ssh "$REMOTE_HOST" "cd '$RSYNC_DIR' && tar -czf '$UPLOAD_DIR/$PKG_NAME' . && rm -rf '$RSYNC_DIR'"
else
  # 不使用 rsync：本地先打包，再上传到服务器
  export COPYFILE_DISABLE=1
  TAR_BIN="tar"
  # 如果有 gtar 则使用 gtar（兼容 macOS）
  command -v gtar >/dev/null 2>&1 && TAR_BIN="gtar"
  # 本地打包项目代码
  "$TAR_BIN" -czf "$PKG_PATH" "${EXCLUDES[@]}" -C "$SRC_DIR" .
  # 生成校验和文件，用于验证文件完整性
  shasum -a 256 "$PKG_PATH" | awk '{print $1}' > "$PKG_PATH.sha256"
  # 上传压缩包和校验文件到远程
  scp "$PKG_PATH" "$PKG_PATH.sha256" "$REMOTE_HOST:$UPLOAD_DIR/"
fi

# ========== 8. 在远程执行部署 ==========
# 执行远程部署脚本，传入包路径和环境变量
ssh "$REMOTE_HOST" "PIP_INDEX_URL='$PIP_INDEX_URL' SPARK_BASE='$REMOTE_BASE' bash '$REMOTE_DEPLOY' '$UPLOAD_DIR/$PKG_NAME'"

# 部署完成提示
echo "SparkService deployed: $TS"
