#!/bin/sh
# 幂等安装/更新 fund-valuation-agent cron 条目（不依赖 AI 定时器）
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOG="${FV_CRON_LOG:-$HOME/.local/state/fund-valuation-agent/cron.log}"
mkdir -p "$(dirname "$LOG")"
TMP="$(mktemp)"
crontab -l 2>/dev/null | grep -v '# fund-valuation-agent scheduler' | grep -v 'run_schedule_tick.sh' > "$TMP" || true
{
  cat "$TMP"
  echo "# fund-valuation-agent scheduler"
  sed "s|__ROOT__|$ROOT|g; s|__LOG__|$LOG|g" "$ROOT/bin/fv-scheduler.cron"
} | crontab -
rm -f "$TMP"
echo "installed cron: */2 * * * * $ROOT/bin/run_schedule_tick.sh >> $LOG 2>&1"
