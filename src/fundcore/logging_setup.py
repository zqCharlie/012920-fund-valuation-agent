# -*- coding: utf-8 -*-
"""统一日志与失败落盘（S3-03）。

run_id 约定：`YYYYMMDD_<phase>`（日期+阶段）。日志写入
`<root>/output/logs/run_<run_id>.log`，每行含 `run_id=`。
关键路径失败通过 `record_failure()` 写入：
  - `<root>/output/logs/failures.jsonl`（追加）
  - `<root>/output/logs/failures/<stage>.json`（最新）
"""
from __future__ import annotations

import json
import logging
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

BJ = timezone(timedelta(hours=8))
_MARK = "_fv_run_log_handler"


class _RunFilter(logging.Filter):
    def __init__(self, run_id: str):
        super().__init__()
        self.run_id = run_id

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "run_id"):
            record.run_id = self.run_id
        return True


def _root(root: Optional[Path]) -> Path:
    if root is not None:
        return Path(root)
    return Path(__file__).resolve().parents[2]


def make_run_id(phase: str = "run", now: Optional[datetime] = None) -> str:
    now = now or datetime.now(tz=BJ)
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(phase or "run"))
    return f"{now.astimezone(BJ).strftime('%Y%m%d')}_{safe}"


def configure_logging(root: Optional[Path] = None, phase: str = "run",
                      run_id: Optional[str] = None, now: Optional[datetime] = None,
                      stream: bool = True) -> tuple[logging.Logger, str, Path]:
    """配置 root logger 写 run 日志文件；可重复调用不叠加 handler。"""
    root_p = _root(root)
    run_id = run_id or make_run_id(phase, now)
    log_dir = root_p / "output" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"run_{run_id}.log"
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    for h in list(root_logger.handlers):
        if getattr(h, _MARK, False):
            root_logger.removeHandler(h)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s run_id=%(run_id)s %(message)s")
    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setFormatter(fmt)
    fh.addFilter(_RunFilter(run_id))
    setattr(fh, _MARK, True)
    root_logger.addHandler(fh)
    if stream:
        sh = logging.StreamHandler(sys.stderr)
        sh.setFormatter(fmt)
        sh.addFilter(_RunFilter(run_id))
        setattr(sh, _MARK, True)
        root_logger.addHandler(sh)
    logger = logging.getLogger("fundcore")
    logger.info("run_start phase=%s run_id=%s root=%s", phase, run_id, root_p)
    return logger, run_id, log_path


def record_failure(stage: str, error: BaseException | str, root: Optional[Path] = None,
                   run_id: Optional[str] = None, **context) -> dict:
    """关键路径失败原因落盘（JSONL + 阶段最新 JSON），并写日志。"""
    root_p = _root(root)
    run_id = run_id or make_run_id(stage)
    err_type = type(error).__name__ if isinstance(error, BaseException) else "Error"
    err_msg = str(error)
    tb = "".join(traceback.format_exception(type(error), error, error.__traceback__)) if isinstance(error, BaseException) else ""
    rec = {
        "ts": datetime.now(tz=BJ).isoformat(timespec="seconds"),
        "run_id": run_id,
        "stage": stage,
        "error_type": err_type,
        "error": err_msg,
        **{k: v for k, v in context.items() if v is not None},
    }
    if tb:
        rec["traceback"] = tb[-4000:]
    log_dir = root_p / "output" / "logs"
    fail_dir = log_dir / "failures"
    fail_dir.mkdir(parents=True, exist_ok=True)
    try:
        with (log_dir / "failures.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        (fail_dir / f"{stage}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        logging.getLogger("fundcore.failure").warning("record_failure 写入失败: %s", exc)
    logging.getLogger("fundcore.failure").error("stage=%s failed type=%s error=%s", stage, err_type, err_msg[:500])
    return rec


__all__ = ["configure_logging", "record_failure", "make_run_id"]
