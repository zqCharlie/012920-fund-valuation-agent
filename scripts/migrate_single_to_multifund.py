# -*- coding: utf-8 -*-
"""一次性迁移：把单基金平铺数据拆为 data/common + data/funds/012920，旧路径保留符号链接兼容。"""
from __future__ import annotations
import os, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "output"
COMMON = DATA / "common"
FUND = DATA / "funds" / "012920"
FUND_OUT = OUT / "funds" / "012920"
KNOW = ROOT / "funds" / "012920" / "knowledge"

COMMON_NAMES = {
    "trade_calendar_cn.csv", "trade_calendar_hk.csv", "trade_calendar_hk_meta.json",
    "trade_calendar_us.csv", "trade_calendar_us_meta.json", "market_calendar.csv",
    "fx_mid.csv", "fx_dual_track.csv", "fx_meta.json", "security_master.csv",
    "prices_raw.json", "prices_adjusted.json", "prices_v2.json",
    "price_adjustments.csv", "price_anomalies.csv", "price_freshness.csv",
}

def move_and_link(src: Path, dst: Path, link: Path):
    if link.is_symlink():
        return
    if not src.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        raise RuntimeError(f"target exists: {dst}")
    shutil.move(str(src), str(dst))
    link.parent.mkdir(parents=True, exist_ok=True)
    rel = os.path.relpath(dst, link.parent)
    os.symlink(rel, link)

def main():
    COMMON.mkdir(parents=True, exist_ok=True)
    FUND.mkdir(parents=True, exist_ok=True)
    FUND_OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "common").mkdir(parents=True, exist_ok=True)
    KNOW.parent.mkdir(parents=True, exist_ok=True)

    # 1) data 顶层分类
    for p in list(DATA.iterdir()):
        if p.name in ("common", "funds"):
            continue
        if p.name == "stocks" or p.name.startswith("idx_") or p.name in COMMON_NAMES:
            move_and_link(p, COMMON / p.name, DATA / p.name)
        else:
            move_and_link(p, FUND / p.name, DATA / p.name)

    # 2) output 顶层整体归 012920
    for p in list(OUT.iterdir()):
        if p.name in ("common", "funds"):
            continue
        move_and_link(p, FUND_OUT / p.name, OUT / p.name)

    # 3) knowledge -> funds/012920/knowledge
    if KNOW.exists() and not (ROOT / "knowledge").is_symlink():
        raise RuntimeError("knowledge already migrated?")
    if not KNOW.exists():
        shutil.move(str(ROOT / "knowledge"), str(KNOW))
        rel = os.path.relpath(KNOW, ROOT)
        os.symlink(rel, ROOT / "knowledge")

    print("migration done")
    print("common entries:", len(list(COMMON.iterdir())))
    print("fund data entries:", len(list(FUND.iterdir())))
    print("fund output entries:", len(list(FUND_OUT.iterdir())))

if __name__ == "__main__":
    main()
