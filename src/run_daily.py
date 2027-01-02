# -*- coding: utf-8 -*-
"""
run_daily.py — A1 确定性日更 DAG（分步、可断点续跑、状态留痕）

用法：
  python3 src/run_daily.py                 # 依次运行（已成功的步骤可 --force 重跑）
  python3 src/run_daily.py --only site     # 只跑某一步
  python3 src/run_daily.py --from governance  # 从某一步开始跑后续
  python3 src/run_daily.py --force         # 忽略上次成功状态，全量重跑
状态：output/dag_state.json；任一步失败即停止（optional 步骤失败记录 warn 并继续），下次自动从失败步续跑。

DAG 覆盖：抓取(opt) → 特征/事件 → 全持仓/主数据/行情 D7/资产桥 D6 → 新鲜度 D2 → G 模型 →
经理 → 治理(G6/G7) → 实时预测(daily_agent, 写 D1 台账) → 学习回填 → 回测 → 同门/香港 → 站点。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
STATE = OUT / "dag_state.json"

# (name, script, args, desc, optional)
STEPS = [
    ("fetch_data", "src/fetch_data.py", [], "可选：公开行情/NAV 增量抓取（网络不可用时不阻断）", True),
    ("features", "src/build_features.py", [], "特征表 / 报告事件 / 季报前十大", False),
    ("models", "src/models.py", [], "M1–M5 基线面板（供 gn_models 公共样本 PK）", False),
    ("disclosure", "src/build_disclosure_events.py", [], "D3 分层披露事件时间线", False),
    ("full_holdings", "src/build_full_holdings.py", [], "D5 全持仓勾稽 + 页码/置信度/行业表", False),
    ("security_master", "src/build_security_master.py", [], "D4 证券主数据（多市场/类型/时区/别名）", False),
    ("price_data", "src/build_price_data.py", [], "D7 原始/复权分离 + 拆股核查 + 日历 + 汇率双轨", False),
    ("asset_bridge", "src/build_asset_bridge.py", [], "D6 资产类别桥 + 份额费率版本", False),
    ("data_quality", "src/data_quality.py", [], "D2 分市场新鲜度与门控", False),
    ("gn_models", "src/gn_models.py", [], "G3/G4/G5 + 公共样本 PK + 实时估算", False),
    ("manager", "src/build_manager.py", [], "MR1/MR4/MR5 经理研究数据", False),
    ("governance", "src/gn_governance.py", [], "G6/G7 + 监控 + 登记 + lockbox + 复盘", False),
    ("daily_predict", "src/daily_agent.py", ["predict"], "D1 实时预测（G4 主推 + 区间/置信 + 台账）", False),
    ("daily_learn", "src/daily_agent.py", ["learn"], "D1 按目标日学习并重建学习日志", False),
    ("ledger_learn", "src/ledger.py", ["learn"], "D1 台账幂等回填（二次保护）", False),
    ("nav_status", "src/nav_status.py", [], "S1 净值状态（published/待披露/隔夜等待/阻塞）", False),
    ("realtime", "src/realtime_estimator.py", ["--once", "--no-history"], "V0.7.0 今日实时/上日收盘快照 + EOD 冻结（公开行情）", True),
    ("backtest", "src/backtest.py", [], "E3 历史滚动验证指标", False),
    ("siblings_fetch", "src/fetch_siblings_daily.py", [], "可选：同门/香港公开数据刷新（<20h 缓存跳过，失败不阻断）", True),
    ("r4", "src/gn_r4_cohort.py", [], "V0.4.0 同门/香港影子/MR6 消融（读本地缓存）", False),
    ("r5", "src/gn_r5_audit.py", [], "V0.5.0 公告日/全持仓/汇率/披露频率/剩余消融（读本地缓存）", False),
    ("multifund", "src/run_multifund_daily.py", [], "多基金影子：新基金公开净值/持仓→影子模型→多基金数据包（失败不阻断）", True),
    ("site_data", "src/build_site_data.py", [], "汇总站点数据", False),
    ("site", "src/build_site.py", [], "生成单文件 HTML（含多基金观测台）", False),
]
STEP_NAMES = [s[0] for s in STEPS]


def load():
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
            pass
    return {"run_id": None, "steps": {}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--from", dest="start", default="")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--require-eod", action="store_true", help="V0.9.0：早间日更要求同日 EOD 冻结块存在")
    args = ap.parse_args()
    st = load()
    if args.only:
        todo = [s for s in STEPS if s[0] == args.only]
    elif args.start:
        todo = STEPS[STEP_NAMES.index(args.start):]
    else:
        todo = STEPS
    run_id = datetime.now().strftime("%Y%m%dT%H%M%S")
    st["run_id"] = run_id
    st.setdefault("steps", {})
    for name, script, sargs, desc, optional in todo:
        prev = st["steps"].get(name, {})
        if not args.force and args.only == "" and args.start == "" and prev.get("status") == "ok" and prev.get("run_id") == run_id:
            continue
        t0 = time.time()
        print(f"[DAG {run_id}] → {name}: {desc}", flush=True)
        cmd = [sys.executable, str(ROOT / script)] + list(sargs)
        if name == "daily_predict" and args.require_eod:
            cmd.append("--require-eod")
        p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
        ok = p.returncode == 0
        status = "ok" if ok else ("warn" if optional else "failed")
        st["steps"][name] = {"status": status, "run_id": run_id,
                             "finished_at": datetime.now().isoformat(timespec="seconds"),
                             "seconds": round(time.time() - t0, 2), "desc": desc,
                             "optional": bool(optional),
                             "tail": (p.stdout or "").strip().splitlines()[-1:] if ok else (p.stderr or p.stdout).strip().splitlines()[-3:]}
        STATE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
        if not ok:
            if optional:
                print(f"[DAG] ! {name} 可选步骤失败，继续：\n" + "\n".join(st["steps"][name]["tail"]), flush=True)
                continue
            print(f"[DAG] ✗ {name} 失败：\n" + "\n".join(st["steps"][name]["tail"]), flush=True)
            sys.exit(1)
        print(f"[DAG] ✓ {name} ({st['steps'][name]['seconds']}s)", flush=True)
    print(f"[DAG {run_id}] 完成", flush=True)


if __name__ == "__main__":
    main()
