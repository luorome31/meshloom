#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
  echo "请先按 README.md 安装 Python 依赖与 Godot" >&2
  exit 1
fi
exec .venv/bin/python -m harness serve "$@"
