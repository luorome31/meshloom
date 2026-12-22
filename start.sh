#!/usr/bin/env bash
# 造境台 Studio · 一键启动脚本
# 用法:
#   ./start.sh                 # 生产桌面模式（Electron 自动拉起 Python sidecar）
#   ./start.sh --dev           # 开发模式（Python sidecar + Vite + Electron）
#   ./start.sh --backend-only  # 仅启动 Python 后端（便于调试 / 浏览器访问）
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

# Electron 系终端（如 VS Code / T3 Code 内置终端）可能注入该变量，
# 不清除会导致 electron 以纯 Node 模式运行并立刻退出。
unset ELECTRON_RUN_AS_NODE || true

PYTHON="$ROOT/.venv/bin/python"
DESKTOP_DIR="$ROOT/desktop"
ELECTRON_MAIN="$DESKTOP_DIR/dist-electron/main.cjs"
RENDERER_INDEX="$DESKTOP_DIR/dist/index.html"
HOST="${STUDIO_HOST:-127.0.0.1}"
PORT="${STUDIO_PORT:-8741}"
PREVIEW_PORT="${STUDIO_PREVIEW_PORT:-8742}"
HEALTH_URL="http://${HOST}:${PORT}/api/health"

usage() {
  cat <<'EOF'
造境台 Studio 启动器

用法:
  ./start.sh                 生产桌面模式（Electron + 自动启动 Python sidecar）
  ./start.sh --dev           开发模式（启动 Python 后端 + Vite + Electron 热更新）
  ./start.sh --backend-only  仅启动 Python 后端（默认端口 8741，预览端口 8742）
  ./start.sh --help          显示此帮助

环境变量:
  STUDIO_PORT           后端端口（默认 8741）
  STUDIO_PREVIEW_PORT   预览服务端口（默认 8742）
  STUDIO_DATA_DIR       数据目录（默认 ~/.local/share/zaojingtai-studio）
  STUDIO_MOCK_LLM=1     启用离线 Mock LLM
  STUDIO_MOCK_MESHY=1   启用离线 Mock Meshy
  STUDIO_NO_SANDBOX=1   以 --no-sandbox 启动 Electron（无沙箱环境）
EOF
}

require_python() {
  if [[ ! -x "$PYTHON" ]]; then
    echo "[start] 未找到 $PYTHON" >&2
    echo "[start] 请先创建虚拟环境并安装依赖：" >&2
    echo "        python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
    exit 1
  fi
}

require_pnpm() {
  if ! command -v pnpm >/dev/null 2>&1; then
    echo "[start] 未找到 pnpm，请先安装 Node.js 20+ 与 pnpm。" >&2
    exit 1
  fi
}

ensure_desktop_built() {
  if [[ ! -f "$ELECTRON_MAIN" || ! -f "$RENDERER_INDEX" ]]; then
    require_pnpm
    echo "[start] 检测到桌面端尚未构建，正在执行 pnpm run build ..."
    (cd "$DESKTOP_DIR" && unset ELECTRON_RUN_AS_NODE && pnpm run build)
  fi
}

wait_for_backend() {
  local attempts=0
  while (( attempts < 100 )); do
    if "$PYTHON" - "$HEALTH_URL" <<'PY'
import sys
import urllib.request

try:
    with urllib.request.urlopen(sys.argv[1], timeout=0.5) as response:
        sys.exit(0 if response.status == 200 else 1)
except Exception:
    sys.exit(1)
PY
    then
      return 0
    fi
    attempts=$((attempts + 1))
    sleep 0.2
  done
  return 1
}

MODE="prod"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dev)
      MODE="dev"
      shift
      ;;
    --backend-only)
      MODE="backend"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    --)
      shift
      break
      ;;
    *)
      echo "[start] 未知参数：$1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

require_python

if [[ "$MODE" == "backend" ]]; then
  echo "[start] 仅启动 Python 后端：$HOST:$PORT（预览端口 $PREVIEW_PORT）"
  exec "$PYTHON" -m backend --port "$PORT" --preview-port "$PREVIEW_PORT" "$@"
fi

ensure_desktop_built
require_pnpm

if [[ "$MODE" == "dev" ]]; then
  echo "[start] 开发模式：启动 Python 后端 + Vite + Electron"
  "$PYTHON" -m backend --port "$PORT" --preview-port "$PREVIEW_PORT" "$@" &
  BACKEND_PID=$!
  cleanup() {
    if kill -0 "$BACKEND_PID" >/dev/null 2>&1; then
      kill "$BACKEND_PID" >/dev/null 2>&1 || true
      wait "$BACKEND_PID" 2>/dev/null || true
    fi
  }
  trap cleanup EXIT
  if ! wait_for_backend; then
    echo "[start] 后端健康检查失败：$HEALTH_URL" >&2
    exit 1
  fi
  echo "[start] 后端已就绪：$HEALTH_URL"
  (cd "$DESKTOP_DIR" && unset ELECTRON_RUN_AS_NODE && pnpm run dev)
  exit 0
fi

echo "[start] 启动造境台 Studio 桌面端（Electron 将自动拉起 Python sidecar）"
cd "$DESKTOP_DIR"
unset ELECTRON_RUN_AS_NODE
exec pnpm start
