# -*- coding: utf-8 -*-
"""012920 legacy 引擎适配器。

把既有 realtime_r8 / realtime_estimator 管线暴露成与 V3 新基金一致的
resolve_target / resolve_phase / run_fund 接口；不修改数值、不改变产物结构。
"""
from __future__ import annotations

import contextlib
import io
from datetime import timedelta, timezone
from pathlib import Path
from typing import Optional

BJ = timezone(timedelta(hours=8))


class Legacy012920Adapter:
    code = "012920"
    kind = "legacy"
    name = "易方达全球成长精选混合(QDII)A"

    def __init__(self, root: Optional[Path] = None, runner=None):
        self.root = Path(root) if root is not None else None
        self._runner = runner

    def _root(self, root: Optional[Path] = None) -> Path:
        if root is not None:
            return Path(root)
        if self.root is not None:
            return self.root
        return Path(__file__).resolve().parents[3]

    def live_path(self, root: Optional[Path] = None) -> Path:
        return self._root(root) / "output" / "realtime" / "live_now.json"

    def eod_path(self, target_date: str, root: Optional[Path] = None) -> Path:
        return self._root(root) / "output" / "realtime" / f"eod_{target_date.replace('-', '')}.json"

    def resolve_target(self, now) -> dict:
        import realtime_r8 as R
        return R.resolve_r8_state(now)

    def resolve_phase(self, now) -> dict:
        import realtime_r8 as R
        st = R.resolve_r8_state(now)
        return R.resolve_phase_r8(now, st)

    def expected_state(self, now) -> dict:
        st = self.resolve_target(now)
        ph = self.resolve_phase(now)
        return {
            "target_date": str(st.get("target_date") or ""),
            "ref_date": str(st.get("ref_date") or ""),
            "phase": str(ph.get("phase") or ""),
            "is_live": bool(ph.get("is_live")),
            "mode": ph.get("mode"),
            "active_markets": list(ph.get("active_markets") or []),
            "us_ext_post": bool(st.get("us_ext_post")),
            "calendar_source": "legacy_union",
        }

    def _run_default(self, root: Path, now=None, fetch: bool = True) -> dict:
        import realtime_estimator as E
        out = root / "output" / "realtime" / "live_now.json"
        state = root / "output" / "realtime" / "live_state.json"
        argv = ["--once", "--out", str(out), "--state-out", str(state)]
        if not fetch:
            argv += ["--no-fetch"]
        if now is not None:
            argv += ["--now", now.astimezone(BJ).isoformat(timespec="seconds")]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = int(E.main(argv))
        if rc != 0:
            raise RuntimeError(f"realtime_estimator rc={rc}: {buf.getvalue().strip()[-300:]}")
        return {"rc": rc, "tail": buf.getvalue().strip()[-300:]}

    def run_fund(self, fetch: bool = True, now=None, root: Optional[Path] = None) -> dict:
        if self._runner is not None:
            return self._runner()
        return self._run_default(self._root(root), now, fetch=fetch)
