# -*- coding: utf-8 -*-
"""report_charts.py — 生成报告用图表（output/charts/*.png）"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "output" / "charts"
OUT.mkdir(parents=True, exist_ok=True)

plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.dpi"] = 150
plt.rcParams["savefig.bbox"] = "tight"

C_NAVY = "#1f3b57"
C_BLUE = "#3a6ea5"
C_ORANGE = "#e08b3c"
C_RED = "#c0504d"
C_GREEN = "#4f7f5b"
C_GREY = "#9aa5b1"


def fig1_nav():
    feat = pd.read_csv(DATA / "features.csv", parse_dates=["date"])
    nav = feat.set_index("date")["nav"]
    bench = (1 + feat.set_index("date")["bench_ret"].fillna(0)).cumprod()
    fig, ax = plt.subplots(figsize=(9.2, 4.2))
    ax.plot(nav.index, nav.values, color=C_NAVY, lw=1.8, label="012920 单位净值（左轴）")
    ax.set_ylabel("单位净值（元）")
    ax2 = ax.twinx()
    ax2.plot(bench.index, bench.values, color=C_ORANGE, lw=1.4, ls="--", label="业绩基准复刻（右轴，起点=1）")
    ax2.set_ylabel("基准复刻（累计）")
    ax.axvline(pd.Timestamp("2026-06-01"), color=C_GREY, ls=":", lw=1)
    ax.annotate("2026-06-01 基准变更", xy=(pd.Timestamp("2026-06-01"), 2.6), fontsize=8.5, color="#555555")
    ax.set_title(f"图1  012920 单位净值与业绩基准复刻（{nav.index.min():%Y-%m-%d} 至 {nav.index.max():%Y-%m-%d}）", fontsize=11)
    lines1, labels1 = ax.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(lines1 + lines2, labels1 + labels2, loc="upper left", fontsize=8.5, frameon=False)
    ax.grid(alpha=0.25)
    fig.savefig(OUT / "fig1_nav.png"); plt.close(fig)


def fig2_mae():
    mo = pd.read_csv(ROOT / "output" / "metrics_oos.csv", index_col=0)
    names = {
        "m0_zero": "M0 零假设", "m0_prev": "M0 昨日延续", "m1_bench": "M1 业绩基准复刻",
        "m2_hold": "M2 持仓穿透", "m3_factor": "M3 滚动因子回归", "m4_aug": "M4 持仓增广回归",
        "m5_ensemble": "M5 在线自适应集成",
    }
    order = ["m0_prev", "m0_zero", "m1_bench", "m2_hold", "m3_factor", "m4_aug", "m5_ensemble"]
    colors = [C_GREY, C_GREY, "#b08d57", C_BLUE, C_BLUE, C_ORANGE, C_RED]
    mae = mo.loc[order, "mae"].values
    rmse = mo.loc[order, "rmse"].values
    fig, ax = plt.subplots(figsize=(9.2, 4.0))
    x = np.arange(len(order)); w = 0.38
    b1 = ax.bar(x - w / 2, mae, w, color=colors, label="MAE（日均绝对偏差，pp）")
    b2 = ax.bar(x + w / 2, rmse, w, color=colors, alpha=0.45, label="RMSE（pp）")
    for b, v in zip(b1, mae):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.03, f"{v:.2f}", ha="center", fontsize=8)
    for b, v in zip(b2, rmse):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.03, f"{v:.2f}", ha="center", fontsize=7.5, color="#444444")
    ax.set_xticks(x); ax.set_xticklabels([names[o] for o in order], fontsize=8.5, rotation=18)
    ax.set_ylabel("百分点（pp）")
    ax.set_title("图2  历史滚动验证期（2024-01 至 2026-12，n=726）各模型日度净值预测误差", fontsize=11)
    ax.legend(fontsize=8.5, frameon=False, loc="upper right")
    ax.grid(axis="y", alpha=0.25)
    fig.savefig(OUT / "fig2_mae.png"); plt.close(fig)


def fig3_rolling():
    p = pd.read_csv(DATA / "model_panel.csv", parse_dates=["date"]).set_index("date")
    oos = p.loc["2024-01-01":]
    roll = {m: (oos[m] - oos["y"]).abs().rolling(20).mean() for m in ["m1_bench", "m2_hold", "m3_factor", "m4_aug", "m5_ensemble"]}
    fig, ax = plt.subplots(figsize=(9.2, 4.0))
    styles = {"m1_bench": ("#b08d57", "M1 业绩基准复刻"), "m2_hold": (C_BLUE, "M2 持仓穿透"),
              "m3_factor": (C_GREEN, "M3 滚动因子回归"), "m4_aug": (C_ORANGE, "M4 持仓增广回归"),
              "m5_ensemble": (C_RED, "M5 在线自适应集成")}
    for m, (c, lab) in styles.items():
        lw = 2.2 if m == "m5_ensemble" else 1.2
        ax.plot(roll[m].index, roll[m].values, color=c, lw=lw, label=lab)
    ax.set_ylim(0, 2.6); ax.set_ylabel("20 日滚动 MAE（pp）")
    ax.set_title("图3  历史滚动验证期 20 日滚动平均绝对偏差（越低越好）", fontsize=11)
    ax.legend(fontsize=8, ncol=3, frameon=False)
    ax.grid(alpha=0.25)
    fig.savefig(OUT / "fig3_rolling_mae.png"); plt.close(fig)


def fig4_weights():
    w = pd.read_csv(DATA / "m5_expert_weights.csv", parse_dates=["date"]).set_index("date").loc["2024-01-01":]
    ev = pd.read_csv(DATA / "report_events.csv", parse_dates=["pub_date"])
    cols = ["e_m2", "e_aug30", "e_aug60", "e_aug120"]
    labels = ["M2 持仓穿透", "M4 增广 W30", "M4 增广 W60", "M4 增广 W120"]
    fig, ax = plt.subplots(figsize=(9.2, 4.0))
    ax.stackplot(w.index, [w[c].ffill().fillna(0.25).values * 100 for c in cols],
                 labels=labels, colors=[C_BLUE, C_ORANGE, "#e8b04b", "#f0d59b"], alpha=0.9)
    for d in ev.loc[ev["pub_date"] >= "2024-01-01", "pub_date"]:
        ax.axvline(d, color="#666666", ls=":", lw=0.7, alpha=0.6)
    ax.set_ylim(0, 100); ax.set_ylabel("专家权重（%）")
    ax.set_title("图4  M5 每日按偏差调整的专家权重（虚线=季报公告日，持仓信号随之刷新）", fontsize=11)
    ax.legend(fontsize=8, ncol=4, loc="upper center", frameon=False, bbox_to_anchor=(0.5, -0.08))
    ax.grid(alpha=0.2)
    fig.savefig(OUT / "fig4_weights.png"); plt.close(fig)


def fig5_scatter():
    p = pd.read_csv(DATA / "model_panel.csv", parse_dates=["date"]).set_index("date").loc["2024-01-01":].dropna(subset=["m5_ensemble"])
    fig, ax = plt.subplots(figsize=(5.6, 5.2))
    ax.scatter(p["y"], p["m5_ensemble"], s=10, alpha=0.45, color=C_NAVY)
    lim = [-8, 8]
    ax.plot(lim, lim, color=C_RED, lw=1.2, ls="--", label="45°线")
    r = p["m5_ensemble"].corr(p["y"])
    ax.text(0.04, 0.94, f"n={len(p)}\ncorr={r:.3f}\nMAE={(p['m5_ensemble']-p['y']).abs().mean():.3f}pp",
            transform=ax.transAxes, fontsize=9, va="top")
    ax.set_xlim(lim); ax.set_ylim(lim)
    ax.set_xlabel("实际日涨跌幅（%）"); ax.set_ylabel("M5 预测日涨跌幅（%）")
    ax.set_title("图5  历史滚动验证期 M5 预测 vs 实际", fontsize=11)
    ax.grid(alpha=0.25)
    fig.savefig(OUT / "fig5_scatter.png"); plt.close(fig)


def fig6_2026():
    p = pd.read_csv(DATA / "model_panel.csv", parse_dates=["date"]).set_index("date")
    q = p.loc["2026-01-02":p.index.max()]
    act = (1 + q["y"] / 100).cumprod()
    pred = (1 + q["m5_ensemble"] / 100).cumprod()
    predm2 = (1 + q["m2_hold"] / 100).cumprod()
    fig, ax = plt.subplots(figsize=(9.2, 4.0))
    ax.plot(act.index, act.values, color=C_NAVY, lw=1.8, label="实际净值（归一）")
    ax.plot(pred.index, pred.values, color=C_RED, lw=1.6, ls="--", label="M5 预测复利（归一）")
    ax.plot(predm2.index, predm2.values, color=C_BLUE, lw=1.0, alpha=0.6, label="M2 持仓穿透预测复利（归一）")
    ax.set_title("图6  2026 年（高波动年）实际净值与逐日预测复利对比", fontsize=11)
    ax.set_ylabel("归一化净值")
    ax.legend(fontsize=8.5, frameon=False, loc="upper right")
    ax.grid(alpha=0.25)
    fig.savefig(OUT / "fig6_2026.png"); plt.close(fig)


def fig7_flow():
    fig, ax = plt.subplots(figsize=(10.8, 5.6))
    ax.set_xlim(0, 100); ax.set_ylim(0, 60); ax.axis("off")

    def box(x, y, w, h, title, body, fc, ec):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.35,rounding_size=1.2",
                                    fc=fc, ec=ec, lw=1.2))
        ax.text(x + w / 2, y + h - 1.8, title, ha="center", va="top", fontsize=9.8, weight="bold")
        ax.text(x + w / 2, y + h - 5.6, body, ha="center", va="top", fontsize=7.6, linespacing=1.45)

    def arrow(x1, y1, x2, y2, color="#555555"):
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=13,
                                     lw=1.3, color=color))

    box(3, 42, 22, 16, "① T+1 08:30 行情与知识",
        "美股 T 日收盘 / A、港股 T 日收盘\n人民币汇率中间价（T 日）\n最新季报持仓（公告日后生效）\n规则库：合同 / 估值指引", "#eaf1f8", C_BLUE)
    box(28, 42, 22, 16, "② 特征与专家预测",
        "因子日收益 × 8\nM1 业绩基准复刻\nM2 持仓穿透（前十大 + 残差）\nM3 因子回归 / M4 持仓增广回归", "#eaf1f8", C_BLUE)
    box(53, 42, 21, 16, "③ M5 专家加权",
        "按各专家近期 EWMA-MSE\n逆误差加权（权重下限 3%）\n输出 T 日净值涨跌幅估计\n+ 因子 / 持仓贡献归因", "#fdf1e3", C_ORANGE)
    box(77, 42, 21, 16, "④ T+1 20:00 官方净值",
        "读取 T 日官方净值（T+1 披露）\n偏差 = 实际 − 预测\n写入审计日志与偏差表\n提示：估值单 / 异常偏差", "#f6e9e8", C_RED)

    box(3, 6, 30, 16, "⑤ 偏差归因与模型更新（每日）",
        "归因：因子偏差 / 持仓偏差 / 汇率 / 费用\n更新专家权重（EWMA，半衰期 10 日）\n滚动窗口重估 β、影子模型 challenger\n门禁：近 20 日 MAE 改善才允许升级", "#eef4ee", C_GREEN)
    box(38, 6, 25, 16, "⑥ 季报披露（季度）",
        "解析 2026Q3 报告：前十大、仓位、\n行业 / 地区、份额、经理观点\n刷新持仓快照；持仓专家记忆重建\n知识库写入事件（如 2026-06-01 基准变更）", "#eef4ee", C_GREEN)
    box(68, 6, 30, 16, "⑦ 治理与复盘（周 / 月）",
        "漂移监控（CUSUM）、异常告警\n冠军-挑战者对比、版本回滚\n周度复盘 / 月度模型卡\n人工复核：调参、上线、合规留痕", "#eef4ee", C_GREEN)

    arrow(25.4, 50, 28, 50); arrow(50.4, 50, 53, 50); arrow(74.4, 50, 77, 50)
    # ④ → ⑤ 的每日回路（总线）
    ax.plot([87.5, 87.5], [42, 31], color="#555555", lw=1.3)
    ax.plot([87.5, 18], [31, 31], color="#555555", lw=1.3)
    arrow(18, 31, 18, 22.4)
    ax.text(53, 32.2, "每日：偏差回填 → 归因 → 参数更新（写入状态文件，次日 T+1 08:30 生效）",
            ha="center", fontsize=8.2, color="#444444")
    arrow(33.4, 14, 38, 14); arrow(63.4, 14, 68, 14)
    # ⑤ → ① 次日反馈
    arrow(6, 22.4, 6, 42, color="#2f6b4f")
    ax.text(7, 31.5, "次日生效", fontsize=8, color="#2f6b4f")
    ax.set_title("图7  012920 估值 Agent 的每日闭环与治理结构", fontsize=12, pad=6)
    fig.savefig(OUT / "fig7_agent_loop.png"); plt.close(fig)


if __name__ == "__main__":
    fig1_nav(); fig2_mae(); fig3_rolling(); fig4_weights(); fig5_scatter(); fig6_2026(); fig7_flow()
    print("charts saved to", OUT)
