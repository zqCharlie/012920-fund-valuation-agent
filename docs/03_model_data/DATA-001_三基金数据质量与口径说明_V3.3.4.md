# DATA-001 三基金数据质量与口径说明（V3.3.4 收尾）

- 文档编号：DATA-001
- 类型：数据口径 / 质量记录
- 状态：active
- 更新日期：2027-01-02

## 1. 数据分层

- 公共：`data/common/`（`prices_v2.json` 回溯至 2021-01-04 共 75 buckets、`security_master.csv` 1189 行、指数/汇率/因子）
- 产品：`data/funds/<code>/`（`nav.csv`、`features.csv`、`model_panel.csv`、`holdings_full.csv`、`holdings_top10.csv`、`quarterly_ref.json`、`disclosure_events.csv`、`lockbox.json`、`manager_*.json`、`research_manifest.json`、`cohort_*.csv`、`hk_shadow.json`、`key_events.json`、`knowledge/{reports,report_text}/`）
- 输出：`output/funds/<code>/`（`gn_pk_metrics.json`、`gn_governance.json`、`predictions_ledger.csv`、`realtime/`）
- 构建契约：`console_payload.v1`（由 `v1_builder` 校验输出，legacy 字段保留兼容）

## 2. 历史回填与样本口径

- 2022–2026 回填：28 期定期报告事件、19 期 quarterly_ref、19 期 top10、9 期全持仓（`scripts/v3_backfill_history.py`）；三基金全持仓与报告权益占净值勾稽 ±0.5pp；`holdings_full_checks.csv` 留痕。
- 面板起点：features 2022-01-01；model_panel 2022-04-01；当前行数 features：012920 1155 / 539002 1080 / 002891 1142。
- 公共样本（`gn_pk_metrics.json.suite.sample`，2024-10-11→2026-12-30）：539002 **n=515**、002891 **n=542**。539002 少 27 天是官方 NAV 在美/港休市日不发布，不能前填/伪造；报告与页面如实标注。
- 002891 2024-12-31 低仓位核验：报告 §8.1/§8.2 权益占净值 40.87%，全持仓 40.84%，差 -0.03pp，在 ±0.5pp 内，确认真实低仓位，撤销解析异常（`output/funds/002891/annual_2024_asset_check.json`）。

## 3. 统一质量口径（单一入口）

模块：`src/fundcore/quality_engine.py:build_quality`（单一入口），`realtime_engine.py` 与 `console_adapter.py` 均调用；字段 `positions_weight_pct`、`cash_or_other_pct`、`usable_weight_pct`、`local_quote_weight_pct`、`proxy_weight_pct`、`proxy_of_positions_pct`、`missing_weight_pct`、`missing_of_positions_pct`、`closed_zero_weight_pct`、`snapshot_age_days`、`report_check`、`input_hash`、`method_version=quality.v1`。
- 顶层 `quality` 增加 `blocks`（today_live / prev_close 的可用性、状态、等级）、`gate`、`reasons`；
- 分级统一 `good / warning / poor`（兼容包装仍映射旧 high/medium/warning 文案给旧调用）；仅展示/研究，不阻断模型；
- 当前快照：539002 权重 73.79%、proxy 占净值 29.71%（占持仓 40.26%）；002891 权重 86.22%、proxy 占净值 42.74%（占持仓 49.57%），页面按 proxy/missing 单列披露。

## 4. 主数据与台账

- `security_master.csv` 1189 行；`r5_audit.json.security_master` 已修正 `before=810/added=379/after=1189` 并按市场汇总；`US:QQQ/US:EWT` 等代理在源与展示层分开标注，不改历史快照。
- 台账 `predictions_ledger.csv`：539002 634 replay + 1 live_freeze；002891 667 replay + 1 live_freeze；V3.3.2 模型重算后用 `scripts/v3_refresh_ledgers.py` 按 `model_panel` 刷新 replay 行（逐列最大差 ≤0.0005），live_freeze 未改；禁止伪造官方 NAV 回填。

## 5. 经理研究数据（MR1–MR7）

- 数据：`manager_master.json`（`manager_master.v2`；012920 成立日已由 2021-01-28 修正为 2022-01-11，`checks.fixed_from` 可追溯；徐恒在管 15 只、公开列示 8 条标 `current_fund_list_complete=false`）、`manager_outlook.json`（两新基金各 28 份报告、84 条带页摘录）、`manager_style.json`（19 期集中度/国别/换手、9 期行业、M4 60 日 β）、`key_events.json`（539002 27 条 / 002891 6 条）、`hk_shadow.json`（两新基金 `not_applicable` + 核查来源）、`research_manifest.json`、`cohort_*.csv`、`r4_cohort_mr6.json`；
- 002891 同门：8 只同门 PIT（380 行）、overlap 46 行、signal 542 日；MR6 n=482，主推 MAE 0.5735 vs C1 0.6042，DM=2.0204（p=0.0433），bootstrap 95% CI 均值差 [+0.0043,+0.1065]，未过门槛（`promote_to_challenger=false`，manifest pending）；`cohort_full_holdings.csv` 仅 schema（MR2 partial）；
- 539002：公共样本期无同门产品（MR2/MR4/MR6 `not_applicable`）；程星烨 028615/028616 于 2026-12-08 成立尚无季报，未编造；
- 012920：MR1/MR2/MR4/MR5/MR6/MR7 available，MR3 partial（仅现有 5 份报告文本）。

## 6. 现状与缺口（如实披露）

1. 539002 公共样本 n=515 的 27 天官方 NAV 缺口不可抗力，不能通过插值/前填补齐；
2. 002891 同门全持仓未抓取（仅 schema）；MR6 未过门槛仅展示研究，不进主推；
3. 012920 早期报告文本未抽取（MR3 partial）；不伪造引文；
4. 数据来源与公告证据以 `disclosure_events.csv`、`holdings_ref.json`、`knowledge/report_text/*.txt`（带页码标记）为准；禁止 0 回填或伪造官方净值。
