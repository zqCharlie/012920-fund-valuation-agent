#!/bin/sh
# V0.9.0 调度器 cron 入口：加载本机私有运行凭据（仅用于静态页发布），再执行单次 tick。
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENVF="/home/user/.config/012920/lark_env.sh"
if [ -f "$ENVF" ]; then . "$ENVF"; fi
export PATH="/home/user/vm/resource-loader/bin:/opt/python3.12/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
export HOME="${HOME:-/home/user}"
cd "$ROOT"
exec /opt/python3.12/bin/python3 src/schedule_tick.py "$@"
