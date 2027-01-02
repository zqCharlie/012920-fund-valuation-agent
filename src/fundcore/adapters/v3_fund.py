# -*- coding: utf-8 -*-
"""V3 新基金引擎适配器。"""
from __future__ import annotations

from pathlib import Path
from typing import Optional


class V3FundAdapter:
    kind = "v3"

    def __init__(self, ctx, root: Path):
        self.ctx = ctx
        self.code = ctx.code
        self.name = getattr(ctx, "short_name", getattr(ctx, "name", ctx.code))
        self.root = Path(root)

    def live_path(self, root=None) -> Path:
        base = Path(root) if root is not None else self.root
        return base / "output" / "funds" / self.code / "realtime" / "live_now.json"

    def eod_path(self, target_date: str, root=None) -> Path:
        base = Path(root) if root is not None else self.root
        return base / "output" / "funds" / self.code / "realtime" / f"eod_{target_date.replace('-', '')}.json"

    def resolve_target(self, now) -> dict:
        from .. import realtime_engine as RT
        return RT.resolve_target(self.ctx, now)

    def resolve_phase(self, now) -> dict:
        from .. import realtime_engine as RT
        return RT.resolve_phase(self.ctx, now)

    def expected_state(self, now) -> dict:
        st = self.resolve_target(now)
        ph = self.resolve_phase(now)
        return {
            "target_date": str(st.get("target_date") or ""),
            "ref_date": str(st.get("ref_date") or ""),
            "phase": str(ph.get("phase") or ""),
            "is_live": bool(ph.get("is_live")),
            "mode": "live" if ph.get("is_live") else "eod",
            "active_markets": list(ph.get("active_markets") or []),
            "us_ext_post": bool(ph.get("us_ext_post")),
            "calendar_source": "official_nav_calendar" if st.get("calendar") == "official_nav_calendar" else "missing",
        }

    def run_fund(self, fetch: bool = True, now=None) -> dict:
        from .. import realtime_engine as RT
        return RT.run_fund(self.ctx, now=now, fetch=fetch)

    def freeze_eod(self, target_date: str, now=None) -> dict:
        from .. import realtime_engine as RT
        return RT.freeze_eod(self.ctx, target_date, now=now, force=False)
