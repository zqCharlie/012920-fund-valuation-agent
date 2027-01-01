# -*- coding: utf-8 -*-
"""
backtest.py — 读取 data/model_panel.csv，输出各模型在开发期 / 历史滚动验证期 / 分年度的评价指标

口径说明（V2 E3）：
  * 「样本外」统一改称「历史滚动验证期」：模型逐日只用 t 之前的数据滚动拟合，
    但开发期参与过窗口/参数选择的经验，不能等同于严格意义的样本外。
  * 原字段 te_ann 实为「误差标准差 × √243」，是预测误差的年度化波动，不是跟踪误差，
    已改名为 ann_err_vol；旧文件中的 te_ann 列不再输出。

用法：python src/backtest.py
产物：output/metrics_dev.csv, output/metrics_oos.csv, output/metrics_by_year.csv,
      output/monthly_mae.csv, output/predictions.csv
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)

MODELS = ["m0_zero", "m0_prev", "m1_bench", "m2_hold", "m3_factor", "m4_aug", "m5_ensemble"]
LABELS = {
    "m0_zero": "M0 零假设",
    "m0_prev": "M0 昨日延续",
    "m1_bench": "M1 合同基准代理复刻",
    "m2_hold": "M2 持仓穿透",
    "m3_factor": "M3 滚动因子回归",
    "m4_aug": "M4 持仓增广回归",
    "m5_ensemble": "M5 在线自适应集成",
}


def eval_metrics(df: pd.DataFrame) -> pd.DataFrame:
    rows = {}
    for m in MODELS:
        e = (df[m] - df["y"]).dropna()
        s = df.loc[e.index, m]
        y = df.loc[e.index, "y"]
        rows[m] = {
            "n": int(len(e)),
            "mae": e.abs().mean(),
            "rmse": np.sqrt((e ** 2).mean()),
            "hit": float((np.sign(s) == np.sign(y)).mean()),
            "corr": float(s.corr(y)) if s.std() > 0 else np.nan,
            "bias": e.mean(),
            "maxae": e.abs().max(),
            "within_0.5pp": float((e.abs() <= 0.5).mean()),
            "within_1pp": float((e.abs() <= 1.0).mean()),
            "ann_err_vol": float(e.std() * np.sqrt(243)),  # 年化预测误差波动 = 误差标准差×√243（非跟踪误差）
        }
    return pd.DataFrame(rows).T


def main():
    p = pd.read_csv(DATA / "model_panel.csv", parse_dates=["date"]).set_index("date")
    p.to_csv(OUT / "predictions.csv")

    need = ["y"] + MODELS
    common = p[need].dropna()
    print("common sample:", common.index.min().date(), "→", common.index.max().date(), "n=", len(common))

    dev = common.loc[: "2023-12-31"]
    oos = common.loc["2024-01-01":]
    md, mo = eval_metrics(dev), eval_metrics(oos)
    md.to_csv(OUT / "metrics_dev.csv")
    mo.to_csv(OUT / "metrics_oos.csv")

    year_rows = []
    for y in ["2024", "2025", "2026"]:
        t = eval_metrics(common.loc[y])
        t["period"] = y
        year_rows.append(t)
    by_year = pd.concat(year_rows).rename_axis("model").reset_index()
    by_year.to_csv(OUT / "metrics_by_year.csv", index=False)

    # 2026H2（高波动期）
    h2 = eval_metrics(common.loc["2026-07-01":])
    h2.to_csv(OUT / "metrics_2026h2.csv")

    # 2026 年逐月 MAE（M1/M2/M4/M5）
    m26 = common.loc["2026", ["y", "m1_bench", "m2_hold", "m4_aug", "m5_ensemble"]].copy()
    monthly = m26.set_index(pd.PeriodIndex(m26.index, freq="M")).groupby(level=0).apply(
        lambda g: pd.Series({c: (g[c] - g["y"]).abs().mean() for c in g.columns if c != "y"}))
    monthly.to_csv(OUT / "monthly_mae.csv")

    fmt = lambda t: t.assign(**{c: t[c].map(lambda v: f"{v:.3f}" if isinstance(v, float) else v)
                                for c in t.columns})
    cols = ["n", "mae", "rmse", "hit", "corr", "bias", "maxae", "within_0.5pp", "within_1pp", "ann_err_vol"]
    print("\n=== DEV (2022-04 ~ 2023-12) ===")
    print(fmt(md[cols]).to_string())
    print("\n=== 历史滚动验证期 (2024-01 ~ 2026-12) ===")
    print(fmt(mo[cols]).to_string())
    print("\n=== by year: MAE ===")
    print(by_year.pivot(index="model", columns="period", values="mae").loc[MODELS].round(3).to_string())
    print("\n=== 2026H2 ===")
    print(fmt(h2[cols]).to_string())
    print("\n=== 2026 monthly MAE ===")
    print(monthly.round(3).to_string())

    # 相对基准改善
    base = mo.loc["m1_bench", "mae"]
    print("\nM5 vs M1 MAE reduction: {:.1%}".format(1 - mo.loc["m5_ensemble", "mae"] / base))
    for m in MODELS[3:]:
        print(f"  {LABELS[m]} vs M1: {1 - mo.loc[m,'mae']/base:.1%}")


if __name__ == "__main__":
    main()
