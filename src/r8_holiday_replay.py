# -*- coding: utf-8 -*-
"""V0.8.0 T14：长假后首个官方净值日目标累计回放。

方法：取 7 个长假后首个官方净值日 T，参考日 P 为 T 前最后一个官方净值日。
在 T 日 23:00（北京）构造历史日线行情包：A股/港股与 CN/HSI 因子用 T 日收盘，
美股及美股因子用 T 日前最近一个美股交易日收盘（QDII 的 T 日官方净值只含 T-1 美股收盘），
汇率用 T 日 PBOC 中间价，锚定 P 日官方净值；调用 V0.8.0 build_target_block_r8 计算
目标日累计 G3/G4/G5，与官方 T 日净值收益对比。仅做误差回放，不改任何模型参数。
"""
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import gn_models as G  # noqa: E402
import market_calendar as MC  # noqa: E402
import realtime_estimator as E  # noqa: E402
import realtime_r8 as R8  # noqa: E402

BJ = ZoneInfo("Asia/Shanghai")
OUT = ROOT / "output" / "r8_holiday_replay.json"
WINDOWS = [
    ("2025-02-05", "2025 春节后首个官方日"),
    ("2025-05-06", "2025 劳动节后首个官方日"),
    ("2025-10-09", "2025 国庆后首个官方日"),
    ("2026-01-05", "2026 元旦后首个官方日"),
    ("2026-02-24", "2026 春节后首个官方日"),
    ("2026-05-06", "2026 劳动节后首个官方日"),
    ("2026-10-08", "2026 国庆后首个官方日"),
]
FACTOR_KEYS = ["US:SMH", "US:QQQ", "US:SPY", "IDX:399006", "IDX:HSI", "IDX:HSTECH"]


def _last_close_on_or_before(key: str, d: str):
    dates = [x for x in G.PD.get(key, []) if x <= d]
    if not dates:
        return None, None
    dd = dates[-1]
    return float(G.PM[key][dd]), dd


def _us_prev_trade_date(T: str) -> str:
    cal = MC.load_us_calendar()
    ds = [d for d in cal if d < T and cal[d].get("is_trading")]
    return ds[-1]


def replay_window(T: str, label: str) -> dict:
    now = datetime.fromisoformat(T + " 23:00").replace(tzinfo=BJ)
    st = dict(R8.resolve_r8_state(now))
    P = st["ref_date"]
    assert P and st["target_date"] == T, (T, P, st.get("target_date"))
    assert T in G.NAV and P in G.NAV, (T, P)
    st["active_markets"] = []
    phase = {"phase": "eod_pending", "phase_label": "历史回放", "is_live": False,
             "mode": "eod", "detail": "历史回放：T 日收盘后目标累计", "active_markets": []}
    us_td = _us_prev_trade_date(T)
    event = G.snapshot_at(T)
    keys = {h["key"] for h in event["weights"]} | set(FACTOR_KEYS)
    quotes = {}
    for key in sorted(keys):
        if key.startswith("US:") or key.startswith("IDX_US_"):
            mk, td = "US", us_td
        elif key == "IDX:399006" or key.startswith("CN:"):
            mk, td = "CH", T
        elif key.startswith("HK:") or key in ("IDX:HSI", "IDX:HSTECH"):
            mk, td = "HK", T
        else:
            mk, td = "IDX", T
        px, used_td = _last_close_on_or_before(key, td)
        if px is None:
            continue
        ref_px, _ = E.last_daily_close(key, P)
        adj = E.price_factor(key, P) or 1.0
        raw_used = px / adj
        prev_raw = (ref_px / adj) if ref_px else raw_used
        quotes[key] = {
            "key": key, "market": mk, "price": raw_used, "regular_price": raw_used,
            "ext_price": None, "used_price": raw_used, "trade_date": used_td,
            "prev_close": prev_raw, "quality": "ok", "price_basis": "regular_close",
            "session_trade_date": used_td, "session": "closed", "source": "historical_replay",
        }
    bundle = {"quotes": quotes, "futures": {}, "fx": {}, "now": now}
    anchor = R8.resolve_anchor_r8(T, P, bundle, now, st)
    blk = R8.build_target_block_r8(T, P, "eod", bundle, now, st, phase, anchor)
    official_ret = (G.NAV[T] / G.NAV[P] - 1.0) * 100.0
    g3, g4, g5 = blk["g3_pct"], blk["g4_pct"], blk["g5_pct"]
    return {
        "label": label, "T": T, "P": P, "window_days": blk.get("window_days"),
        "us_price_date": us_td, "official_ret_pct": round(official_ret, 4),
        "g3_pct": round(g3, 4), "g4_pct": round(g4, 4), "g5_pct": round(g5, 4),
        "err_g3_pp": round(g3 - official_ret, 4), "err_g4_pp": round(g4 - official_ret, 4),
        "err_g5_pp": round(g5 - official_ret, 4),
        "abs_err_g4_pp": round(abs(g4 - official_ret), 4),
        "over_2pp": bool(abs(g4 - official_ret) > 2.0),
        "anchor_nav": anchor.get("effective_nav"), "anchor_kind": anchor.get("kind"),
        "weights_effective_pct": blk.get("weights_effective_pct"),
        "fx_source": (blk.get("fx_meta") or {}).get("source"),
        "fx_usd_move_pct": round((blk.get("fx_meta") or {}).get("usdcny_move_pct", 0.0), 4),
        "by_market_contrib_pct": {k: round(v.get("contrib_pct", 0.0), 4)
                                   for k, v in (blk.get("by_market") or {}).items() if (v.get("weight_pct") or 0) > 0},
    }


def main():
    rows = [replay_window(T, label) for T, label in WINDOWS]
    n = len(rows)
    abs_err = [r["abs_err_g4_pp"] for r in rows]
    mae = sum(abs_err) / n
    bias = sum(r["err_g4_pp"] for r in rows) / n
    rmax = max(rows, key=lambda r: r["abs_err_g4_pp"])
    base = {}
    mp = ROOT / "output" / "gn_pk_metrics.json"
    if mp.exists():
        m = json.loads(mp.read_text(encoding="utf-8"))
        g4 = m.get("G4_两段校准") or m.get("G4") or {}
        for k in ("n", "mae", "rmse", "bias", "within_1pp", "within_2pp"):
            if k in g4:
                base[k] = g4[k]
    out = {
        "schema": "r8.holiday_replay.v1",
        "method": "长假后首个官方日 T：目标累计 G3/G4/G5 回放；P=前一官方日；A/HK 用 T 收盘、美股用 T-1 收盘、汇率用 T 日 PBOC 中间价；仅回放不改参数",
        "summary": {
            "n": n, "mae_g4_pp": round(mae, 4), "bias_g4_pp": round(bias, 4),
            "max_abs_err_g4_pp": rmax["abs_err_g4_pp"], "max_err_window": rmax["T"],
            "over_2pp_count": sum(1 for r in rows if r["over_2pp"]),
            "baseline_g4": base,
            "note": "长假窗口误差高于日常基线（0.504pp）；超过 2pp 的窗口仅加强提示，不改模型参数",
        },
        "rows": rows,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {OUT}  n={n}  MAE={mae:.3f}pp  max={rmax['abs_err_g4_pp']:.3f}pp ({rmax['T']})  over2pp={out['summary']['over_2pp_count']}")
    for r in rows:
        print(f"{r['T']}  P={r['P']}  官方 {r['official_ret_pct']:+.2f}%  G4 {r['g4_pct']:+.2f}%  误差 {r['err_g4_pp']:+.2f}pp")


if __name__ == "__main__":
    main()
