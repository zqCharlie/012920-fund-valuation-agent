# -*- coding: utf-8 -*-
"""
daily_agent.py — 每日估值 Agent 闭环的最小可运行实现

流程（与设计文档 §5 的时序一致）：
  T+1 08:30  predict <T日> : 美股 T 日已收盘、A/港股 T 日已收盘、T 日中间价已公布 →
                             计算 T 日因子收益，套用 T-1 日收盘后的参数，输出 T 日净值涨跌幅估计
  T+1 20:00  learn          : 官方净值公布后，读取最新 NAV，回填偏差，更新专家权重/滚动窗口，
                             写入 output/agent_learning_log.csv

命令：
  python src/daily_agent.py predict 2026-12-30
  python src/daily_agent.py replay --start 2026-12-01 --end 2026-12-29
  python src/daily_agent.py learn
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Dict

import numpy as np
import pandas as pd

from models import (BLEND_FLOOR, BLEND_HL, BLEND_WARMUP, DATA, FACTORS, ROOT, build_model_panel,
                    load_all, market_of, price_panel)
import ledger  # D1 预测台账

OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)


# --------------------------------------------------------------------------------------
# 1) 用最新行情拼出“下一净值日”的因子行
# --------------------------------------------------------------------------------------
def _level_on(path: Path, d: pd.Timestamp) -> float:
    df = pd.read_csv(path, parse_dates=["date"]).sort_values("date")
    df = df[df["date"] <= d]
    return float(df["close"].iloc[-1])


def build_live_feature_row(target: str) -> pd.Series:
    feat = pd.read_csv(DATA / "features.csv", parse_dates=["date"])
    prev = feat["date"].iloc[-1]
    d = pd.Timestamp(target)
    if d <= prev:
        raise SystemExit(f"target {d.date()} 必须晚于特征表最后日期 {prev.date()}")
    row = {"date": d, "nav": np.nan, "ret": np.nan}
    for n in ["SOX", "NDX", "SPX", "IXIC", "ACWI", "HSTECH", "HSI", "CSI800", "CYB", "CBOND"]:
        now, old = _level_on(DATA / f"idx_{n}.csv", d), _level_on(DATA / f"idx_{n}.csv", prev)
        row[f"r_{n}"] = now / old - 1
    fx = pd.read_csv(DATA / "fx_mid.csv", parse_dates=["date"]).sort_values("date")
    f_now, f_old = fx[fx["date"] <= d].iloc[-1], fx[fx["date"] <= prev].iloc[-1]
    row["fx_usd"] = f_now["usd"] / f_old["usd"] - 1
    row["fx_hkd"] = f_now["hkd"] / f_old["hkd"] - 1
    row["r_ACWI_cny"] = (1 + row["r_ACWI"]) * (1 + row["fx_usd"]) - 1
    row["r_HSI_cny"] = (1 + row["r_HSI"]) * (1 + row["fx_hkd"]) - 1
    row["r_SOX_cny"] = (1 + row["r_SOX"]) * (1 + row["fx_usd"]) - 1
    if d < pd.Timestamp("2026-06-01"):
        b = 0.65 * row["r_CSI800"] + 0.20 * row["r_ACWI_cny"] + 0.15 * row["r_CBOND"]
    else:
        b = (0.30 * row["r_ACWI_cny"] + 0.25 * row["r_HSI_cny"] + 0.30 * row["r_CSI800"]
             + 0.15 * row["r_CBOND"])
    row["bench_ret"] = b
    return pd.Series(row)


def default_target() -> str:
    """最新已齐交易日：取 SOX / HSTECH / CSI800 三者最新日期的较小值（三大市场均已收盘）。"""
    ds = []
    for n in ("SOX", "HSTECH", "CSI800"):
        p = DATA / f"idx_{n}.csv"
        if p.exists():
            d = pd.read_csv(p, parse_dates=["date"])["date"].max()
            ds.append(d)
    if not ds:
        raise SystemExit("缺少指数行情，无法推断默认目标日")
    return min(ds).strftime("%Y-%m-%d")


def predict_for_date(target: str, verbose: bool = True, require_eod: bool = False) -> Dict:
    # V0.9.0 早间门控：EOD 冻结块是上日收盘 G4 的权威来源；require_eod=True 时缺失直接拒绝，
    # 不允许退回 prices_v2.json 的旧 G4（本次 12-31 曾出现 −0.398% vs +0.129% 不一致）。
    if require_eod:
        eod_file = OUT / "realtime" / f"eod_{str(target).replace('-', '')}.json"
        if not eod_file.exists():
            raise RuntimeError(f"EOD 未冻结：{eod_file.name} 不存在，拒绝生成 {target} 上日收盘主推（等待 EOD 重试）")
        try:
            _eod = json.loads(eod_file.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
            raise RuntimeError(f"EOD 冻结文件无法读取：{eod_file.name}（{type(e).__name__}: {e}）")
        if _eod.get("valuation_date") != str(target)[:10] or _eod.get("g4_pct") is None:
            raise RuntimeError(f"EOD 冻结块无效：{eod_file.name} valuation_date={_eod.get('valuation_date')} g4_pct={_eod.get('g4_pct')}")
    # D2：数据门控为 blocked 时拒绝产生实时预测（degraded 继续，但在输出/页面标注）
    _fp = OUT / "data_freshness.json"
    if _fp.exists():
        try:
            _q = json.loads(_fp.read_text(encoding="utf-8"))
            if _q.get("gate") == "blocked":
                raise RuntimeError("数据门控 blocked：" + "；".join(_q.get("blocked_reasons", []) or ["关键数据缺失"]))
            if verbose and _q.get("gate") == "degraded":
                print("[gate] degraded：" + "；".join((_q.get("degraded_reasons") or [])[:2]))
        except RuntimeError:
            raise
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            pass
    feat, ev, top = load_all()
    live = build_live_feature_row(target)
    feat_ext = pd.concat([feat, pd.DataFrame([live])], ignore_index=True)
    feat_ext["date"] = pd.to_datetime(feat_ext["date"])
    for c in [c for c in feat.columns if c != "date"]:
        feat_ext[c] = pd.to_numeric(feat_ext[c], errors="coerce")
    res = build_model_panel(feat_ext, ev, top)
    row = res["panel"].iloc[-1]
    # M4 因子贡献（β×x，单位：%）
    beta = res["m4_beta"].iloc[-1]
    x = feat_ext[FACTORS].iloc[-1].astype(float).to_numpy()
    contrib = pd.Series(beta[:-1] * x, index=FACTORS)
    contrib["m2_signal"] = beta[-1] * float(row["m2_hold"]) / 100.0
    contrib = contrib * 100.0
    snap_id = None
    fp = OUT / "data_freshness.json"
    if fp.exists():
        try:
            snap_id = json.loads(fp.read_text(encoding="utf-8")).get("snapshot_id")
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration):
            snap_id = None
    out = {
        "target_nav_date": target,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "snapshot_id": snap_id,
        "predictions_pct": {
            "m1_bench": round(float(row["m1_bench"]), 3),
            "m2_hold": round(float(row["m2_hold"]), 3),
            "m3_factor": round(float(row["m3_factor"]), 3),
            "m4_aug": round(float(row["m4_aug"]), 3),
            "m5_ensemble": round(float(row["m5_ensemble"]), 3),
        },
        "m4_factor_contributions_pct": contrib.round(3).to_dict(),
        "m4_beta": dict(zip(FACTORS + ["m2_signal"], np.round(beta, 3).tolist())),
        "m2_top_weight": round(float(row["m2_top_w"]), 3) if np.isfinite(row["m2_top_w"]) else None,
        "m2_resid_weight": round(float(row["m2_resid_w"]), 3) if np.isfinite(row["m2_resid_w"]) else None,
        "m5_expert_weights_used": res["m5_weights"].iloc[-1].dropna().round(3).to_dict(),
        "factor_returns_on_target": feat_ext[FACTORS].iloc[-1].round(5).to_dict(),
    }
    # V2 V0.5.0→V0.6.0：合并 G3/G4/G5 实时估算与 G7 区间/置信（G4 为主推）
    try:
        import gn_models as G
        ge = G.live_estimate(target)
        if ge.get("valuation_date") == target:
            for k in ["g3_core_pct", "g4_calib_pct", "g5_ridge_pct", "g4_coef", "g4_contrib_pct",
                      "g4_contrib_sum", "g4_closure_check", "g5_coef_std", "comps_pct", "top_contrib",
                      "fee_pct", "anchor_nav", "anchor_nav_date", "snapshot_asof", "snapshot_src",
                      "snapshot_published", "snapshot_age_days", "weights_covered", "est_nav_g4", "est_nav_g5",
                      "factor_returns_pct"]:
                if k in ge:
                    out[k] = ge[k]
            out["predictions_pct"]["g3_core"] = ge["g3_core_pct"]
            out["predictions_pct"]["g4_calib"] = ge["g4_calib_pct"]
            out["predictions_pct"]["g5_ridge"] = ge["g5_ridge_pct"]
            out["champion_model"] = "G4"
            out["model_version"] = "G4-v1"
            out["engine_version"] = "v2-V0.6.0"
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:  # G 系列失败不阻断 legacy 预测，但留下可追溯提示
        out["g_series_error"] = str(e)

    # V0.8.0 桥接：美股收盘后由 V0.8.0 冻结的 EOD 估算块是「上日收盘」的权威数值；
    # 日更 G4 依赖的 prices_v2 行情库可能是上一交易日，直接用会把美股因子算成 0。
    # 存在同日 EOD 冻结块时，以冻结块覆盖 G3/G4/G5 及归因，保证上日收盘待披露行与 EOD 一致。
    try:
        eod_path = OUT / "realtime" / f"eod_{target.replace('-', '')}.json"
        if eod_path.exists():
            eod = json.loads(eod_path.read_text(encoding="utf-8"))
            if eod.get("valuation_date") == target and eod.get("g4_pct") is not None:
                fr = eod.get("factor_returns_pct") or {}
                contrib = eod.get("g4_contrib_pct") or {}
                anchor = eod.get("anchor") or {}
                snap = eod.get("snapshot") or {}
                out.update({
                    "g3_core_pct": eod.get("g3_pct"),
                    "g4_calib_pct": eod.get("g4_pct"),
                    "g5_ridge_pct": eod.get("g5_pct"),
                    "g4_coef": eod.get("g4_coef"),
                    "g4_contrib_pct": contrib,
                    "g4_contrib_sum": round(float(sum(contrib.values())), 4) if contrib else None,
                    "g4_closure_check": eod.get("g4_closure_pct"),
                    "g5_coef_std": eod.get("g5_coef_std"),
                    "comps_pct": eod.get("comps_pct"),
                    "fee_pct": eod.get("fee_pct"),
                    "factor_returns_pct": {"SMH": fr.get("SMH"), "QQQ": fr.get("QQQ"),
                                           "ChiNext": fr.get("CN"), "HSI": fr.get("HSI")},
                    "anchor_nav": anchor.get("effective_nav", anchor.get("official_nav")),
                    "anchor_nav_date": anchor.get("effective_nav_date", anchor.get("official_nav_date")),
                    "snapshot_asof": snap.get("asof", out.get("snapshot_asof")),
                    "snapshot_src": snap.get("src", out.get("snapshot_src")),
                    "snapshot_published": snap.get("published", out.get("snapshot_published")),
                    "snapshot_age_days": snap.get("age_days", out.get("snapshot_age_days")),
                    "weights_covered": eod.get("weights_covered_pct", out.get("weights_covered")),
                    "est_nav_g4": eod.get("est_nav_g4"),
                    "est_nav_g5": eod.get("est_nav_g5"),
                    "top_contrib": [{
                        "code": x.get("code"), "name": x.get("name"), "market": x.get("market"),
                        "class": x.get("class"), "w0_pct": x.get("w0_pct"), "wd_pct": x.get("wd_pct"),
                        "ret_pct": x.get("ret_cny_pct"), "contrib_pct": x.get("contrib_pct"),
                    } for x in (eod.get("top_contrib") or [])
                        if x.get("class") == "已披露证券" and not str(x.get("code", "")).startswith("IDX")],
                    "estimate_source": "r8_eod_freeze",
                })
                out["predictions_pct"]["g3_core"] = eod.get("g3_pct")
                out["predictions_pct"]["g4_calib"] = eod.get("g4_pct")
                out["predictions_pct"]["g5_ridge"] = eod.get("g5_pct")
                out["champion_model"] = "G4"
                out["model_version"] = "G4-v1"
                out["engine_version"] = "v2-V0.8.0"
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:  # EOD 读取失败不阻断，但留下可追溯提示
        out["eod_bridge_error"] = str(e)

    try:
        g7 = None
        gp = OUT / "gn_governance.json"
        if gp.exists():
            gj = json.loads(gp.read_text(encoding="utf-8"))
            g7 = gj.get("g7", {}).get("live")
            if not (g7 and g7.get("valuation_date") == target):
                g7 = None
        if g7 is None and out.get("g4_calib_pct") is not None:
            # 治理层尚未推进到该目标日（例如无 EOD 的手动预测）：按同一 G7 口径动态补算
            import gn_governance as GG
            g7 = GG.g7_for_estimate(out)
        if g7 and g7.get("valuation_date") == target:
            out["g7"] = g7
            if g7.get("interval_80"):
                out["interval_80"] = g7["interval_80"]
            if g7.get("interval_95"):
                out["interval_95"] = g7["interval_95"]
            out["confidence"] = g7["confidence"]
            out["g7_method"] = g7.get("method")
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:
        out["g7_error"] = str(e)
    if verbose:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    # 写审计日志（原始 append 日志）
    log = OUT / "live_predictions.jsonl"
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(out, ensure_ascii=False) + "\n")
    # D1：登记到预测台账（幂等，按估值日唯一）
    try:
        out["prediction_id"] = ledger.record_live(out)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as e:  # 台账失败不影响预测输出
        print("[ledger] record_live 失败:", e)
    return out


# --------------------------------------------------------------------------------------
# 2) 净值公布后学习：偏差回填 + 记忆更新
# --------------------------------------------------------------------------------------
def learn(verbose: bool = True):
    """按目标日回填官方净值（D1）：只认估值日 date 的 NAV，不再盲读 model_panel 最后一行。

    流程：ledger.learn_labels() 回填台账 → 由台账重建 agent_learning_log.csv（兼容旧栏位）。
    """
    if not ledger.LEDGER.exists():
        ledger.init(verbose=False)
    filled = ledger.learn_labels(verbose=False)
    df = ledger.load()
    bf = df[df["status"] == "backfilled"].copy()
    nav = pd.read_csv(DATA / "nav.csv", parse_dates=["date"])
    nav_map = nav.set_index("date")["nav"].to_dict()
    log_path = OUT / "agent_learning_log.csv"
    if len(bf):
        hist = pd.DataFrame({
            "date": pd.to_datetime(bf["valuation_date"]),
            "nav": [float(nav_map.get(pd.Timestamp(d), np.nan)) for d in bf["valuation_date"]],
            "y_actual_pct": bf["actual_ret_pct"].astype(float),
            "m5_pred_pct": bf["m5_ensemble"].astype(float),
            "m5_err_pct": bf["err_m5_pct"].astype(float),
            "m4_err_pct": bf["err_m4_pct"].astype(float),
            "m2_err_pct": bf["err_m2_pct"].astype(float),
            "g4_pred_pct": bf["g4_calib"].astype(float) if "g4_calib" in bf.columns else np.nan,
            "g4_err_pct": bf["err_g4_pct"].astype(float) if "err_g4_pct" in bf.columns else np.nan,
            "g3_err_pct": bf["err_g3_pct"].astype(float) if "err_g3_pct" in bf.columns else np.nan,
            "g5_err_pct": bf["err_g5_pct"].astype(float) if "err_g5_pct" in bf.columns else np.nan,
            "note": bf["note"].fillna(""),
        }).sort_values("date").reset_index(drop=True)
        hist["err_ewma_m5"] = hist["m5_err_pct"].pow(2).ewm(halflife=10, adjust=False).mean().pow(0.5).round(3)
        hist = hist[["date", "nav", "y_actual_pct", "m5_pred_pct", "m5_err_pct", "m4_err_pct", "m2_err_pct",
                     "g4_pred_pct", "g4_err_pct", "g3_err_pct", "g5_err_pct", "err_ewma_m5", "note"]]
        hist["date"] = hist["date"].dt.strftime("%Y-%m-%d")
        hist.to_csv(log_path, index=False)
    if verbose:
        if filled:
            for x in filled:
                print(f"[learn] 回填 {x['valuation_date']}：实际 {x['actual']:+.3f}% | M5 预测 {x['m5_ensemble']:+.3f}% | 偏差 {x['err_m5']:+.3f}pp")
        else:
            print("[learn] 没有待回填的新官方净值（按目标日精确匹配，幂等）")
        pend = df[df["status"] == "pending"]
        print(f"[learn] 台账 {len(df)} 条：已回填 {len(bf)}，待回填 {len(pend)}"
              + (f"（{','.join(pend['valuation_date'].astype(str))}）" if len(pend) else ""))
        print(f"[learn] 日志 → {log_path}")
    return {"filled": filled, "n_ledger": int(len(df)), "n_pending": int((df["status"] == "pending").sum())}


# --------------------------------------------------------------------------------------
# 3) 最近 N 日闭环回放（展示每天权重如何随偏差调整）
# --------------------------------------------------------------------------------------
def replay(start: str, end: str):
    panel = pd.read_csv(DATA / "model_panel.csv", parse_dates=["date"]).set_index("date")
    w = pd.read_csv(DATA / "m5_expert_weights.csv", parse_dates=["date"]).set_index("date")
    idx = panel.loc[start:end].index
    out = panel.loc[idx, ["y", "m1_bench", "m2_hold", "m3_factor", "m4_aug", "m5_ensemble"]].copy()
    out["m5_err"] = out["m5_ensemble"] - out["y"]
    out["m4_err"] = out["m4_aug"] - out["y"]
    out = out.join(w.loc[idx].round(3))
    out.to_csv(OUT / f"replay_{start}_{end}.csv")
    print(out.round(3).to_string())
    print(f"\n区间 MAE: M1 {out['m1_bench'].sub(out['y']).abs().mean():.3f} | "
          f"M2 {out['m2_hold'].sub(out['y']).abs().mean():.3f} | "
          f"M4 {out['m4_aug'].sub(out['y']).abs().mean():.3f} | "
          f"M5 {out['m5_ensemble'].sub(out['y']).abs().mean():.3f}")
    print(f"保存 → {OUT / f'replay_{start}_{end}.csv'}")
    return out


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("predict"); p1.add_argument("date", nargs="?", default="")
    p1.add_argument("--require-eod", action="store_true", help="V0.9.0：EOD 冻结块缺失时拒绝生成上日收盘主推")
    p2 = sub.add_parser("learn")
    p3 = sub.add_parser("replay"); p3.add_argument("--start", default="2026-12-01"); p3.add_argument("--end", default="2026-12-29")
    a = ap.parse_args()
    if a.cmd == "predict":
        if a.date:
            predict_for_date(a.date, require_eod=a.require_eod)
        else:
            tgt = default_target()
            feat = pd.read_csv(DATA / "features.csv", parse_dates=["date"])
            last = feat["date"].max()
            if pd.Timestamp(tgt) <= last:
                print(f"[predict] 无新目标日：最新完整交易日 {tgt} 已在特征表（末行 {last.date()}）；跳过，等待下一交易日收盘后")
                return
            predict_for_date(tgt, require_eod=a.require_eod)
    elif a.cmd == "learn":
        learn()
    elif a.cmd == "replay":
        replay(a.start, a.end)


if __name__ == "__main__":
    main()
