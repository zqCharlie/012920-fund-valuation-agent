# 基金估值观测台（多基金，V3.3.4）

多基金 QDII 净值估值的可复现研究原型：统一观测台外壳、独立产品数据/模型/lockbox，以及独立实时/EOD/台账链路。输出为统计估算，不是官方净值，不构成投资建议。

> 版本号统一 `V` 前缀；当前 **V3.3.4**。全项目总设计见 `docs/02_design/DES-000_多基金估值观测台总体设计方案_V3.3.4.md`；`DES-001/002/003` 为分支设计。

## 当前状态（V3.3.4，2027-01-02）

| 维度 | 现状 | 入口 |
|---|---|---|
| 基金 | 012920 易方达全球成长精选(QDII)A（原链路未动）；539002 建信新兴市场(QDII)A（主推 M2）；002891 华夏移动互联人民币（主推 G4） | `funds/<code>/`、`src/fundcore/registry.py` |
| 观测台 | 单文件多基金统一壳：总览/今日实时/上日收盘/回测验证/模型调整/基金档案/规则方法/经理研究；新基金复用 `app.js` 渲染器，经理研究五标签复用 `site/core/manager.js`；统一 `console_payload.v1` 契约（`contracts.py`/`v1_builder.py`） | `index.html`、`valuation-console.html`、`site/app.js`、`site/v3.js`、`site/core/`、`src/fundcore/payload/` |
| 新基金模型 | M0/M3/M4(W30/60/120)/M5/G5 三窗口/G6/G7 已补齐并写入 panel/metrics/governance；主推不变 | `src/fundcore/model_suite.py`、`src/fundcore/model_engine.py` |
| 数据质量 | `quality_engine.build_quality` 单一入口（realtime_engine/console_adapter 共用，good/warning/poor）；`security_master.csv` 1189 行（r5 810/379/1189）；002891 2024 年报权益 40.87% vs 全持仓 40.84% 已核验 | `src/fundcore/quality_engine.py`、`data/common/security_master.csv`、`output/r5_audit.json` |
| 台账 | 新基金 539002 634 replay +1 live_freeze；002891 667 replay +1 live_freeze；历史回填重算后 replay 与 `model_panel` 对齐（最大差 0.0005）；012920 台账未改 | `src/fundcore/realtime_engine.py`、`scripts/v3_refresh_ledgers.py` |
| 实时调度 | 统一入口 `refresh_all_realtime.py`（`--once`/`--check`/`--eod`）：012920 + 全部 active 新产品一次刷新，写 `output/common/realtime_refresh_summary.json`，EOD 兜底同步覆盖全基金；平台每小时巡检 query 已按全基金口径更新（任务保持 Pause） | `src/refresh_all_realtime.py`、`src/fundcore/realtime_refresh.py`、`docs/02_design/DES-003...` |
| 历史与经理研究 | 2022–2026 回填 28 期事件/19 期 qref/19 期 top10/9 期全持仓（勾稽 ±0.5pp）；两新基金 56 份报告抽取与 MR1–MR7 落盘；012920 master v2 成立日修正 2022-01-11（MR3 partial） | `scripts/v3_backfill_history.py`、`scripts/v3_extract_reports.py`、`src/fundcore/research/`、`data/funds/<code>/knowledge/` |
| 锁盒 | 新基金 `lockbox.v2`（G7 conformal K=120/LAG=2）；012920 lockbox SHA 前缀 `0b93b2e76e38d497` 未变 | `data/funds/<code>/lockbox.json` |
| 验收 | 全量 **151 tests OK**（新增 6 项全基金实时刷新测试）；`node --check` 通过；1280/390/320 三基金×八视图回归 0 problems/0 errors；七主题切换/刷新持久化通过；HTML 778,541 chars / 819,316 bytes（≤800,000 预算） | `tests/`、`src/build_site.py`、`docs/05_reports/RPT-003...` |
| 限制/未完成 | GitHub 仓库已更名 `fund-valuation-agent` 并同步完整项目至 `main`；GitHub Pages 与线上观测台页已更新；539002 公共样本 n=515（27 天官方 NAV 休市缺口，不可抗力）；002891 MR2 partial（cohort_full 仅 schema）、MR6 未过门槛只展示；539002 MR2/MR4/MR6 不适用；012920 MR3 partial | 见 `docs/05_reports/RPT-001...`、`docs/03_model_data/DATA-001...` |

## 常用命令

```bash
cd fund_valuation_agent
PYTHONPATH=src python3 -m fundcore.model_engine      # 新基金模型/锁盒/治理
PYTHONPATH=src python3 src/refresh_all_realtime.py --once   # 刷新全部基金实时快照（012920/539002/002891）
PYTHONPATH=src python3 src/build_site.py             # 构建 index.html 与 valuation-console.html
node --check site/core/fv_core.js && node --check site/core/manager.js && node --check site/app.js && node --check site/v3.js
PYTHONPATH=src python3 -m unittest discover -s tests -q
```

## 文档索引（统一入口 `docs/README.md`）

- 文档中心与编号规则：`docs/README.md`、`docs/DOCUMENT_REGISTER.md`
- **总设计方案（总纲，先看这篇）**：`docs/02_design/DES-000_多基金估值观测台总体设计方案_V3.3.4.md`
- 当前架构/代码地图：`docs/01_architecture/ARC-001_多基金估值观测台当前架构与实现_V3.3.4.md`
- 新增基金可复用接入方案：`docs/01_architecture/ARC-002_多基金观测台可复用接入方案_V3.4.0.md`
- 分支设计：V3.2.0 共享视图重构 `docs/02_design/DES-001_观测台V3.2.0_共享视图重构与数据对等设计方案.md`
- 分支设计：V3.3.0–V3.4.0 数据建模补齐与统一架构 `docs/02_design/DES-002_观测台V3.3.0-V3.4.0_数据建模全量补齐与统一架构设计方案.md`
- 分支设计：全基金实时刷新与定时调度（含口令） `docs/02_design/DES-003_多基金实时刷新与定时调度设计方案_V3.3.4.md`
- 本轮实施与验收：`docs/05_reports/RPT-001_V3.3.0-V3.3.4实施报告_20270102.md`、`docs/05_reports/RPT-002_三基金经理研究与统一契约验收_20270102.md`、`docs/05_reports/RPT-003_发布前全局质检报告与发布清单_20270102.md`
- 模型/锁盒状态：`docs/03_model_data/MOD-003_多基金模型与2027锁盒状态说明_V3.3.4.md`
- 数据质量口径：`docs/03_model_data/DATA-001_三基金数据质量与口径说明_V3.3.4.md`
- 历史归档：`docs/99_archive/legacy_v0_v2/`、`docs/99_archive/superseded_v3/`

## 关键约束

1. 不伪造数据/官方净值；不 0 回填；空缺按报告披露如实标注。
2. 不改 012920 原模型、历史输出和 2027 lockbox；新基金不改 champion/W/LAG/因子/费率/G5 alpha。
3. 新增模型只作 baseline/reference/challenger；实时预测仅研究估算。
4. 巡检无重要情况完全静默；不得由巡检改模型参数或 lockbox。
