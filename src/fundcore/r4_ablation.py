# -*- coding: utf-8 -*-
"""S1-03：G3 → G4 两段校准消融（只读 panel / lockbox，不改模型/主推）。"""
from __future__ import annotations
import logging
import json
import math
from pathlib import Path
from typing import Dict, Optional

import numpy as np
import pandas as pd

from .data_contracts import load_model_panel

from .evaluation import dm_bootstrap, load_protocol
LOG = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]


def _stats(vals: pd.Series) -> dict:
    v = pd.to_numeric(vals, errors="coerce").dropna().to_numpy(float)
    if len(v) == 0:
        return {"available": False, "mean": None, "sd": None, "sign_flips": None, "n": 0}
    nz = v[v != 0]
    flips = int(np.sum(np.sign(nz[1:]) != np.sign(nz[:-1]))) if len(nz) > 1 else 0
    return {"available": True, "mean": round(float(v.mean()), 4), "sd": round(float(v.std(ddof=1)) if len(v) > 1 else 0.0, 4),
            "sign_flips": flips, "n": int(len(v))}


def _window_grid(df: pd.DataFrame, factors, dates_mask, ws=(10, 20, 40), lags=(0, 1, 2)) -> list:
    """按 model_engine 的 G4 公式重算 W×LAG 敏感度（仅诊断，不替换生产预测）。"""
    base = pd.to_numeric(df["core_ret"], errors="coerce").to_numpy(float)
    fee = pd.to_numeric(df["fee_pct"], errors="coerce").to_numpy(float) / 100.0
    y = (pd.to_numeric(df["ret_pct"], errors="coerce").to_numpy(float) / 100.0) + fee
    F = []
    for f in factors:
        c = f"r_{str(f).lower()}"
        F.append(pd.to_numeric(df[c], errors="coerce").to_numpy(float) / 100.0 if c in df.columns else np.zeros(len(df)))
    X = np.column_stack([np.ones(len(df)), base] + F) if F else np.column_stack([np.ones(len(df)), base])
    out = []
    n = len(df)
    for W in ws:
        for LAG in lags:
            p = np.full(n, np.nan)
            for i in range(W + LAG, n):
                tr = slice(i - LAG - W + 1, i - LAG + 1)
                if not np.isfinite(y[tr]).all():
                    continue
                try:
                    b = np.linalg.lstsq(X[tr], y[tr], rcond=None)[0]
                    p[i] = (float(X[i] @ b) - fee[i]) * 100.0
                except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
                    LOG.debug("suppressed exception: %s", _e)
            ok = dates_mask & np.isfinite(p) & np.isfinite(y)
            mae = float(np.abs(p[ok] - y[ok] * 100.0).mean()) if ok.any() else None
            out.append({"W": int(W), "LAG": int(LAG), "mae": round(mae, 4) if mae is not None else None,
                        "n": int(ok.sum())})
    return out


def build_ablation(code: str = "539002", root: Optional[Path] = None) -> dict:
    root = Path(root or ROOT)
    panel_p = root / "data" / "funds" / code / "model_panel.csv"
    lock_p = root / "data" / "funds" / code / "lockbox.json"
    df = load_model_panel(panel_p)
    lock = json.loads(lock_p.read_text(encoding="utf-8"))
    factors = list((lock.get("frozen_params") or {}).get("factors") or ["SMH", "EEM"])
    protocol = load_protocol(root)
    start = protocol["reporting"]["start"]
    df = df[df["date"].astype(str) >= start].reset_index(drop=True)
    g3 = pd.to_numeric(df["g3_pct"], errors="coerce").to_numpy(float)
    g4 = pd.to_numeric(df["g4_pct"], errors="coerce").to_numpy(float)
    act = pd.to_numeric(df["ret_pct"], errors="coerce").to_numpy(float)
    ok = np.isfinite(g3) & np.isfinite(g4) & np.isfinite(act)
    d = df[ok].reset_index(drop=True)
    g3o, g4o, acto = g3[ok], g4[ok], act[ok]
    mae_g3 = float(np.abs(g3o - acto).mean())
    mae_g4 = float(np.abs(g4o - acto).mean())
    delta = float(mae_g4 - mae_g3)
    sig = dm_bootstrap(g4o, g3o, acto, d["date"].astype(str).tolist())
    ci = sig.get("bootstrap_ci95") or [None, None]
    p = sig.get("dm_p_value")
    excludes_zero = bool(ci[0] is not None and ci[1] is not None and (ci[1] < 0 or ci[0] > 0))
    established = bool(delta < 0 and p is not None and p < 0.05 and excludes_zero)
    beta = {
        "beta_core": _stats(df["g4_beta"] if "g4_beta" in df.columns else pd.Series(dtype=float)),
        "gamma_smh": _stats(df["g4_gamma_SMH"] if "g4_gamma_SMH" in df.columns else pd.Series(dtype=float)),
        "delta_cn": _stats(df["g4_gamma_CN"] if "g4_gamma_CN" in df.columns else pd.Series(dtype=float)),
    }
    if not beta["delta_cn"]["available"]:
        beta["delta_cn"]["reason"] = f"{code} 冻结因子为 {'/'.join(factors)}，无 CN 因子；delta_cn 不适用，不伪造"
    grid = _window_grid(df, factors, np.ones(len(df), dtype=bool))
    valid_grid = [g for g in grid if g["mae"] is not None]
    best = min(valid_grid, key=lambda x: x["mae"]) if valid_grid else None
    return {
        "schema": "r4_ablation.v1", "fund_code": code, "generated_from": "model_panel.csv (read-only)",
        "window": [str(d["date"].iloc[0])[:10], str(d["date"].iloc[-1])[:10]] if len(d) else [start, None],
        "champion": (lock.get("frozen_params") or {}).get("champion"),
        "factors": factors,
        "delta": {
            "delta_mae_pp": round(delta, 4), "mae_g3": round(mae_g3, 4), "mae_g4": round(mae_g4, 4),
            "p_value": sig.get("dm_p_value"), "bootstrap_ci95": sig.get("bootstrap_ci95"),
            "bootstrap_p_value": sig.get("bootstrap_p_value"), "dm_stat": sig.get("dm_stat"),
            "n": int(sig.get("n", len(d))), "method": sig.get("method"),
            "definition": "MAE(G4) − MAE(G3)；正值表示 G4 比 G3 更差，负值表示 G4 有增益",
        },
        "beta_stability": beta,
        "window_sensitivity": {
            "grid": grid, "best": best, "baseline": {"W": 20, "LAG": 2, "mae": round(mae_g4, 4)},
            "note": "按 model_engine G4 同一公式重算的敏感性诊断，不替换生产预测与锁盒参数",
        },
        "verdict": "gain_established" if established else "gain_not_established",
        "verdict_rule": "p<0.05 且 bootstrap 95% CI 不含 0 且 delta_mae_pp<0 才算 gain_established",
        "reason": ("G4 相对 G3 的增益显著" if established else
                   f"delta_mae_pp={delta:.4f}，p={p}，CI={ci}；未同时满足 delta<0、p<0.05、CI 不含 0，G4 仅作 reference，不改主推"),
        "note": "结论仅影响规则页角色标注（G4=reference），不修改 champion/frozen_params（R3）。",
    }


def write_ablation(code: str = "539002", root: Optional[Path] = None) -> Path:
    root = Path(root or ROOT)
    doc = build_ablation(code, root)
    out = root / "output" / "funds" / code / "r4_ablation.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    p = write_ablation("539002")
    d = json.loads(p.read_text(encoding="utf-8"))
    LOG.info("%s %s %s", p, d["verdict"], d["delta"])