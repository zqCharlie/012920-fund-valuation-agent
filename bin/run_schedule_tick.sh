#!/bin/sh
# 调度器 cron 入口：根路径由脚本自身位置推导，不写作者本机绝对路径。
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [ -f "${FV_ENV_FILE:-$HOME/.config/fv/env.sh}" ]; then
  # shellcheck disable=SC1090
  . "${FV_ENV_FILE:-$HOME/.config/fv/env.sh}"
fi
export PATH="${FV_PATH:-/usr/local/bin:/usr/bin:/bin}:$PATH"
export HOME="${HOME:-$(pwd)}"
cd "$ROOT"
exec "${PYTHON:-python3}" src/schedule_tick.py "$@"
