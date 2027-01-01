# 012920 基金估值 Agent（V2.0.0 多基金）

以易方达全球成长精选混合（QDII）A（012920）为实例的「AI Agent 自主学习 + 每日按偏差自我迭代」基金净值估值原型。
主推模型为 **G4 两段式滚动校准（W=20, LAG=2，全持仓重建）**；G3 全持仓核心、G5 标准化岭与 M1–M5 保留为对照/影子；G7 输出 80%/95% 区间与置信等级；同门篮子 C1 为 challenger 影子（仅 G5 通道显著、G4 通道边缘，按「任一通道显著」规则登记）。

> 免责声明：本原型仅用于研究与方案验证。输出是「T 日净值涨跌幅的统计估算」，不是官方净值，不是收益预测，也不构成投资建议。

> 版本号规则：统一使用 `V` 前缀；历史迭代映射为 `V0.1.0–V0.9.x`，单基金正式序列为 `V1.0.0`、`V1.0.1`、`V1.0.2`；**当前版本为 V2.0.0（多基金 1→N 架构）**。

## 最新梳理（V2.0.0 多基金，2027-01-01）

| 维度 | 当前实现/结果 | 入口 |
|---|---|---|
| 多基金架构 | 共享内核 `src/fundcore/`（路径/注册/公开数据接入/特征与影子模型/观测台数据包）+ 产品配置 `funds/<code>/` + 薄适配器 `src/funds/<code>/adapter.py`；公共数据 `data/common/`，产品数据 `data/funds/<code>/`，产品运行态 `output/funds/<code>/` | `src/fundcore/`、`funds/`、`src/funds/` |
| 基金清单 | **012920** 易方达全球成长精选混合(QDII)A（active，原实时+模型链路不变，2027 lockbox 未动）；**539002** 建信新兴市场混合(QDII)A、**002891** 华夏移动互联混合人民币（shadow L2，独立模型/数据/输出） | `funds/012920/product.json`、`funds/539002/product.json`、`funds/002891/product.json` |
| 新基金数据 | 539002：净值 3,582 条（2011-06-21→2026-12-30，末值 1.7270/-1.20%），季报前十大 15 期；002891：净值 2,385 条（2016-12-14→2026-12-30，末值 2.0420/-0.24%），季报前十大 15 期；来源：东方财富 pingzhongdata / jbgk / FundArchivesDatas | `data/funds/539002/`、`data/funds/002891/` |
| 影子模型 | 新基金各自 W=20/LAG=2 滚动 G4 影子基线（不复用 012920 参数与 lockbox）：539002 全样本 n=632、MAE 0.8884pp、方向率 82.4%；002891 n=668、MAE 0.7813pp、方向率 79.9%；标注 shadow，不发布实时估值 | `output/funds/<code>/shadow_latest.json`、`shadow_metrics.json`、`data/funds/<code>/features.csv` |
| 多基金观测台 | 保留 `012920-valuation-console.html` 与旧 8 个 012920 视图；新增 `#/funds` 多基金首页、`#/fund/539002`、`#/fund/002891`（总览/影子基线/影子回测/持仓档案/方法与限制）；012920 旧页右下角「多基金」入口 | `site/multifund.js`、`site/multifund.css`、`src/build_site.py` |
| 调度 | `run_daily.py` 24 步（新增可选 `multifund` 步）；`src/run_multifund_daily.py` 默认抓数→影子→数据包，失败不阻断；支持 `--skip-fetch` / `--codes` | `src/run_multifund_daily.py`、`src/run_daily.py` |
| 验收 | 全量单元测试 **122 项通过**（新增 `tests/test_multifund.py` 4 项）；Chromium 桌面 1440×1000 / 手机 390×844 全页无 console error、无横向溢出；HTML 500,375 字符（约 518 KB） | `tests/`、`docs/012920_多基金1到N架构改造实施报告_V2.0.0_20270101.md` |
| 样本/状态 | 012920 官方净值最新 2026-12-30（3.1786），`overnight_wait` 等 2027-01-04 19:30 披露；2027 lockbox SHA256 前缀 `0b93b2e76e38d497` 未变；新基金最新官方净值 2026-12-30 | `output/funds/012920/`、`output/funds/539002/`、`output/funds/002891/` |

## 最新梳理（V1.0.2，2027-01-01）

| 维度 | 当前实现/结果 | 入口 |
|---|---|---|
| 模型 | 主推 G4 两段式滚动校准（W=20、LAG=2，公共样本 n=542：MAE 0.504pp、RMSE 0.671pp、bias −0.024pp、方向命中 87.45%、corr 0.9437、≤1pp 87.08%；G4 vs M5 DM p=0.0228）；G7 输出 80%/95% 区间与置信（覆盖率 79.46%/93.86%），K=120 冻结 | `src/gn_models.py`、`src/gn_governance.py`、`docs/012920_模型卡_V0.6.0.md` |
| 代码与逻辑 | 23 步 DAG（抓取→特征→M1–M5→全持仓→数据质量→G4/G7→治理→台账→实时→站点）；V0.8.0 三地日历与目标净值日累计；V0.9.0 单一时钟调度；V1.0.0 审计修复与 lockbox write-once；V1.0.1 新浪 403 快速失败+腾讯行情兜底、全休时段跳过实时刷新；V1.0.2 美股新增 Robinhood/CNBC 延长时段备用源（新浪仍最优先） | `src/run_daily.py`、`src/realtime_r8.py`、`src/realtime_quotes.py`、`src/schedule_tick.py` |
| 观测台 | 单文件「研究台账本 Editorial Ledger」8 视图（总览/今日实时/上日收盘/回测验证/模型调整/基金档案/规则与方法/经理研究），手机优先、无横向溢出；已发布静态页内嵌 18:55:25 good 实时快照 | `012920-valuation-console.html`、`site/app.js`、`site/styles.css`、`site/site_data.json` |
| 运行与治理 | 2027 lockbox 已冻结（G4 v1 / G7 K=120，write-once）；G4/G7 审批：研究口径系统复核通过、待人工签署；C1 影子 0/60；E4-02 上线线 0/20 | `data/lockbox.json`、`output/gn_governance.json`、`output/model_registry.csv` |
| 验收 | `python3 -m unittest discover -s tests -q` **118 项通过**；`node --check site/app.js` 通过；8 视图桌面/手机截图巡检无溢出、无 console error | `tests/`、`output/release_log.md` |
| 当前状态 | 官方净值最新至 2026-12-30（3.1786），`nav_status=overnight_wait` 等 2027-01-04 19:30 披露；台账 33 行（32 backfilled + 1 pending）；新浪 `hq.sinajs.cn` 已恢复；V1.0.2 美股备用源已接入并实测（模拟新浪 403 时 24/24 美股由 Robinhood+CNBC 补齐、quality=good）；最新 18:55:25 good 快照（60/60 来自新浪，degraded 已清零） | `output/nav_status.json`、`output/predictions_ledger.csv`、`output/realtime/live_now.json` |
| 设计方案 | 最新完整设计方案（模型+实时+调度+观测台）及 V0.6.0–V0.9.0 历史设计、模型卡、自检报告 | `docs/`、`docs/history/`、`output/release_log.md` |

## 目录结构（V1.0.2）

```
fund_valuation_agent/
├── src/
│   ├── run_daily.py           # A1 全链路 DAG（23 步：抓取→特征→M1–M5 基线→披露→全持仓/主数据/行情/资产桥→数据质量→G 模型→经理→治理→预测/学习/台账→净值状态→V0.7.0 实时（可选）→回测→V0.4.0/V0.5.0→站点）
│   ├── fetch_data.py / fetch_siblings_daily.py
│   ├── nav_status.py          # S1 官方净值状态机（published / not_published_yet / overnight_wait / stale_anchor / fetch_error / blocked）
│   ├── build_features.py / build_disclosure_events.py
│   ├── build_security_master.py  # D4 多源证券主数据（810 条；市场/交易所/币种/时区/类型/别名；无 UNKNOWN）
│   ├── build_full_holdings.py    # D5 9 期全持仓 + 页码/置信度 + 国别/行业/资产表 + 勾稽
│   ├── build_asset_bridge.py     # D6 七类资产桥（14 期）+ 月末估计 + 份额/分段费率
│   ├── build_price_data.py       # D7 raw/adj 分离、18 次拆股、10 条异常、交易日历、freshness、proxy/fx 双轨
│   ├── data_quality.py           # D2 27 来源分市场新鲜度 + gate（pass/degraded/blocked）
│   ├── models.py / gn_models.py  # M0–M5 基线；G3/G4/G5 + 公共样本 PK + 闭合归因/持仓贡献
│   ├── daily_agent.py / ledger.py# D1 实时预测、G 系列合并、45 列台账、按日幂等回填、区间/置信
│   ├── gn_governance.py          # G6 影子、G7 区间/置信（含陈旧权重与 inputs）、监控/告警/审批/登记历史
│   ├── gn_r4_cohort.py / gn_r5_audit.py / backtest.py
│   ├── build_manager.py          # MR1/MR2/MR4/MR5 经理研究数据（含 hash 元数据）
│   ├── build_site_data.py / build_site.py  # 单文件观测台
│   ├── market_calendar.py     # V0.8.0 四历分离：A/US/HK 交易日历 + 官方净值日日历 + 美股 23/5 会话/提前收盘/夜盘
│   ├── realtime_quotes.py     # V0.8.0 实时行情适配：新浪 A/HK/US 23/5、指数、NQ/ES 期货、FX；V1.0.1 新浪 403/429 快速失败并回落腾讯 qt.gtimg.cn 补齐常规行情（不覆盖已取报价）
│   ├── realtime_estimator.py  # V0.8.0 估值引擎入口：委托 realtime_r8，保留旧函数兼容与 EOD 冻结
│   ├── realtime_r8.py         # V0.8.0 核心：CN∪HK∪US 驱动、目标净值日累计、closed_zero、盘后延长时段实时/空窗保留、锚定链、双口径 FX
│   ├── r8_holiday_replay.py   # V0.8.0 T14：长假后首个官方日 7 窗口历史回放（只读不改参数）
│   ├── realtime_server.py     # V0.8.0 HTTP 服务：/ 旧入口、/console 观测台 + /api/live_now + POST /api/refresh + gzip
│   └── report_charts.py / build_report_docx.py（历史报告工具）
├── data/                      # 数据快照（截至 2026-12-31；官方净值到 2026-12-30）
│   ├── nav.csv / reports.csv / holdings_top10.csv / report_events.csv
│   ├── holdings_full*.csv     # 855 行/9 期/706 正权重；页码可核验 224 条
│   ├── holdings_sector.csv / holdings_assets.csv
│   ├── security_master.csv    # 810 条多源主数据
│   ├── asset_bridge*.csv / fee_schedule.csv / share_classes.csv
│   ├── prices_raw.json / prices_adjusted.json / price_adjustments.csv / price_anomalies.csv
│   ├── trade_calendar_cn.csv # A 股交易日历（新浪，覆盖至 2027-12-31，实时估值用）
│   ├── trade_calendar_hk.csv # 港股交易日历（港交所通告，2025–2027；含半日市/假日来源）
│   ├── trade_calendar_us.csv # V0.8.0 美股官方假日历（NYSE/ICE 2025–2028，含提前收盘 is_early_close/session_close）
│   ├── official_nav_calendar.csv # V0.8.0 官方净值日日历（2022–2027：A股交易日 ∪ 6/30、12/31）
│   ├── market_calendar.csv / price_freshness.csv / proxy_map.csv / fx_dual_track.csv / fx_meta.json
│   ├── features.csv / model_panel.csv / m4_betas.csv / m5_expert_weights.csv
│   └── manager_*.json
├── output/
│   ├── report_update_status.json # 定期报告就绪检查：待补字段、预填提示
│   ├── predictions_ledger.csv # 45 列 33 行（32 backfilled + 1 pending；含 12-31 live 行）
│   ├── live_estimate_g_20261230.json / gn_pk_metrics.json / g4_coef_history.csv
│   ├── data_freshness.json    # snapshot SNAP-247A47，gate=pass，overall=info（27 来源）
│   ├── nav_status.json        # 当前 published（2026-12-30 官方 NAV 3.1786 已回填）
│   ├── gn_governance.json / model_registry.csv / model_registry_history.csv / approval_log.csv
│   ├── alert_log.csv / alerts.jsonl / monitor_status.json / weekly_review_20261231.md
│   ├── dag_state.json / metrics_*.csv / live_predictions.jsonl / agent_learning_log.csv
│   ├── r8_holiday_replay.json # V0.8.0 T14 长假窗口回放误差表（7 窗口，G4 MAE 1.191pp）
│   └── realtime/              # V0.8.0 实时产物：live_now.json（r8.live_now.v1）/ eod_YYYYMMDD.json / eod_freezes.csv / live_history.jsonl / curve_24h.jsonl
├── realtime.html              # 独立旧页已收敛为观测台「今日实时」入口（本地跳 console#/today，线上跳原观测台）
├── docs/                      # 最新设计方案、模型卡、V0.6.0–V1.0.0 设计文档；docs/history/ 为 V2 方案与执行记录
├── tests/                     # 118 项 unittest（含 V1.0.0 审计回归、腾讯/RH/CNBC 行情备用源与全休跳过用例）
```

## 定期报告自动更新（V0.6.3 优化）
- `fetch_data.py` 的持仓抓取年份自动滚动到当前年份（`range(2022, date.today().year+1)`），低频数据缓存 24h，新季报/年报公告次日即可发现。
- 中报/年报公告日不再写死在代码里：`gn_models.py` 从 `data/disclosure_events.csv` 动态读取 `report_date → pub_date`，配合 `holdings_full.csv` 自动生成 full 快照并按公告后首个净值日生效。
- `gn_models.py` 每次运行生成 `output/report_update_status.json`：检查最新披露是否已有 `quarterly_ref`（country/eq_nav）、`holdings_top10`、`holdings_full`，未就绪的列出 missing 与资产配置表预填提示（nav/eq_nav/equity_value）；不完整时不静默切换 G3。
- 仍需人工的一步：新季报的 `quarterly_ref` 国别/行业（需报告原文解析）；中报/年报全持仓 PDF 解析写入 `holdings_full_ref.json`。补齐后重跑 DAG 即自动生效，无需改日期或代码。

## 今日实时 / 上日收盘（V0.8.0）

- **三地交易日并集驱动**：实时状态由 CN ∪ HK ∪ US 交易日历（含美股 23/5 夜盘/盘前/常规/盘后/时段间隔、官方假日历与提前收盘）驱动，不再用中国单一日历。A 股休市时 CN 持仓、CN 因子与 CNY 贡献严格记 0（`closed_zero`）；美股开市（含 A 股长假期间）照常展示实时。
- **主口径=目标净值日累计**：`target_date=今天`（若今天非官方净值日则取下一官方日），`ref_date=T 前一官方日 P`；主卡展示自 P 锚定净值到 T 的累计结算估算（费用按自然日数、G4/G5 冻结系数、权重按锚定净值漂移、锚定链支持 P 官方 NAV 或 EOD 暂估桥接）。「今日盘面」为副指标，仅含当日开市市场，休市=0。
- **全休死区 carry**：`phase=closed/pre_open` 且 P 之后没有任何市场新交易时段时，`today_live` 沿用 `prev_close` 最近收盘块（`calc_basis=closed_carry_prev_close`），不产生空转 `α−fee`；首个新时段开市即切 `target_settlement`。
- **四历分离**：A 股 `trade_calendar_cn.csv`、港股 `trade_calendar_hk.csv`（2025–2027，含半日市）、美股 `trade_calendar_us.csv`（2025–2028 官方假日历，2027 Good Friday 为 03-26）、官方净值日 `official_nav_calendar.csv`（2022–2027，A 股交易日 ∪ 6/30、12/31；实际披露日期以 `nav.csv` 优先）。
- **汇率**：目标日 T 中间价可用时用 PBOC 中间价（`pboc_mid`），目标日==今天且 A 股开市时可再用新浪即期代理；否则固定参考日中间价（`pboc_mid_carried`，FX 贡献 0）。不用“未来”中间价回填历史。
- **EOD 与官方回填**：EOD 冻结按相关市场常规收盘完成门控（CN 15:05、HK 16:10 或半日 12:10、US 16:10 或提前 13:10，均含 10 分钟缓冲）；只冻结一次不覆盖；上日收盘语义、旧 `eod_*.json` 与台账保留不变。
- **页面**：观测台「今日实时」标签内嵌（V0.8.0）：顶部三地状态条（A股/港股/美股 + 目标净值日 + 锚定 + 更新时间；手机单行横滑）、主卡目标累计/休市空窗保留最新延长时段行情（不再回退常规收盘 carry）、今日盘面副指标、市场状态与贡献表（桌面表格、手机 2×2 卡片、休市0 灰显）、因子表（休市0/含汇率）、Top10 与全持仓状态列（盘前/夜盘/盘后/休市明确标注，盘后交易与盘后结束后的延长时段空窗统一显示“盘后”，休市状态只写“休市”不带 0，不用常规“已收盘”混淆延长时段）、上日收盘对照与锚定链/训练窗/数据质量/官方回填。名称保持「今日实时」「上日收盘」短名，不新增跳转按钮。静态发布用内嵌 V0.8.0 快照；本地 `realtime_server.py` 连接 `/api/live_now` 支持 20s 自动与手动刷新。
- **上日收盘早间闭环（V0.8.5）**：美股收盘后的 T+1 早间日更预测（`daily_agent.py predict T`）会读取同日 `output/realtime/eod_YYYYMMDD.json` 冻结块，以 EOD 的 G3/G4/G5、归因、因子收益与持仓贡献覆盖 `prices_v2.json` 可能滞后造成的偏差；官方净值未披露时显示“待官方净值”，披露后按 `ledger.py learn` 回填实际与误差。站点 `gn.live` 跟随最新 live 预测日。
- **验证**：全量 `python3 -m unittest discover -s tests -q` 75 项通过（V0.8.0 新增 18 项 + T14 回放 2 项）；`output/realtime/live_now.json` schema `r8.live_now.v1`；T14 长假回放 7 窗口 G4 MAE 1.191pp（2/7 超 2pp，仅提示不改参数），结果见 `output/r8_holiday_replay.json`，方法见设计文档 §11.3。

```bash
python3 src/realtime_estimator.py --once       # V0.8.0 运行一次，写 output/realtime/live_now.json 并按门控冻结 EOD
python3 src/realtime_server.py --port 8765 --refresh 20  # /console 观测台内嵌今日实时 + /api/live_now + POST /api/refresh
python3 src/r8_holiday_replay.py               # T14 长假窗口回放（只读，输出 output/r8_holiday_replay.json）
# 浏览器打开 http://127.0.0.1:8765/console#/today；接口 /api/live_now、POST /api/refresh、/api/health
```

测试：`python3 -m unittest tests.test_r8_dual_calendar -v`（18 项 V0.8.0 三地日历/目标累计/盘后延长时段/跨零点延续/FX/冻结门控/预算）、`python3 -m unittest tests.test_realtime -v`（旧实时 20 项兼容）。

## 定时任务与自动刷新调度（V0.9.0）

- **单一时钟**：系统 cron 每 2 分钟调用 `src/schedule_tick.py`（入口 `bin/run_schedule_tick.sh`），按北京时间与 CN/HK/US 日历、EOD 门控、`nav_status`、台账状态决定到期任务；状态写 `output/scheduler_state.json`，日志写 `output/scheduler_log.jsonl`，锁 `output/.scheduler.lock`。
- **任务链**：`nav_status → nav_watch → eod_watch → morning_daily → realtime_tick → weekly_review → monthly_archive → heal_refresh → publish`；单个任务失败只记录自身重试，不阻断其他任务。
- **今日实时刷新**：`realtime_tick` 在 `live_now.json` 无效、状态切换或到达间隔（盘中 5 分钟/延长 10 分钟/全休 15 分钟）时执行 `realtime_estimator --once → build_site`；成功原子替换并写 `live_state.json`，失败保留上次快照并按 2/5/10 分钟退避，连续 3 次标 degraded；`realtime_server` 心跳 ≤90 秒时跳过，心跳丢失切静态兜底。
- **净值等待**：`nav_status.py` 按官方净值日日历计算预计披露日 E；2026-12-31 的 E=2027-01-04，当前 `overnight_wait`，下次检查 2027-01-04 19:30；预计披露日 19:30–22:30 每 30 分钟轮询，22:30 后转隔夜等待，次日 07:30 补查。
- **早间门控**：`daily_agent predict --require-eod` / `run_daily --require-eod`，目标日 EOD 冻结块缺失时不生成旧 G4，等待重试并显示降级。
- **发布节流**：语义哈希未变不重复发布；事件型更新（状态切换/EOD/早间预测/NAV 回填）强制发布；每 30 分钟维护性强发更新页脚；发布失败保留 dirty 并退避，不阻塞数据落盘。
- **周/月/自愈**：周五 17:30 周报（周五节假日按本周中/港/美最后开市日归档）、月末 18:00 月报、周日 06:00 `fetch_data --force` + `run_daily --force --require-eod`。
- **验证**：全量 `python3 -m unittest discover -s tests -q` 96 项通过；V0.9.0 新增 21 项见 `tests/test_schedule_logic.py`。

```bash
python3 src/schedule_tick.py --dry-run      # 只打印本次到期动作，不写状态
python3 src/schedule_tick.py                # 实跑一次 tick（cron 每 2 分钟调用）
python3 src/nav_status.py --now 2027-01-01T10:00:00+08:00  # 指定时刻验收净值状态机
python3 src/realtime_estimator.py --once --no-history --out /tmp/live_now.json  # 隔离验收实时刷新
```

## 观测台界面重构（V0.9.1）

- **视觉方向**：「研究台账本 Editorial Ledger」：纸面底 `#F2F3EF`、深松绿侧栏 `#14251E`、白面板细线分隔、深绿强调 `#1E5D4A`；字体 IBM Plex Sans / Noto Sans SC / IBM Plex Mono；收敛阴影、渐变、大圆角与多彩标签。
- **信息结构**：导航分「看盘 / 研究 / 资料」三组；总览、今日实时、上日收盘、回测验证、模型调整、基金档案、规则与方法、经理研究 8 个视图重排，去除编号眉题、装饰性源码文件名、重复统计与重复状态文案；长内容用原生 `details` 折叠，规则与方法 / 经理研究使用页内标签页。
- **移动端**：手机端顶栏只保留菜单小按钮、页名与关键行情摘要；今日实时休市市场压成单行「市场 · 权重 · 休市」；Top10 在所有持仓价格状态一致时隐藏状态列；窄屏表格按规则转为紧凑卡片或保留横滑，360/390/414px 全路由与标签切换无横向溢出；桌面 1440px 八路由无溢出。
- **静态发布**：线上静态页隐藏无用的「立即刷新 / 自动刷新」条；本地 HTTP 实时服务才显示刷新状态与按钮；实时页刷新失败保留上次快照，不写 0。
- **验收**：`node --check site/app.js` 通过；`python3 -m unittest discover -s tests -q` 96 项通过；截图巡检 360/390/414/1440px。模型参数与 2027 lockbox 未改动。

## V1.0.0 全面自检与修订（2027-01-01）

- **修复**：G7 conformal 窗口排除 t−1 残差（严格 LAG=2）；G7 live 动态绑定最新 EOD/预测日（当前 2026-12-31 EOD：−0.398%，80% [−1.259, 0.463]，95% [−1.969, 1.173]，置信“中”）；lockbox write-once 只读；G7 K=120 冻结不再在线选优；台账与站点 G7 区间/置信一致；分市场收益权重单位修正（消除 100 倍放大与空分市场 KeyError）；前端缺失区间/置信显示“—”，年份与业绩表头动态化；`gn_models.live_estimate` 默认日期动态。
- **实时保护**：`validate_live_snapshot` 拒绝用 `poor` 快照覆盖同目标日已有的 `good/warning` 快照。2027-01-01 16:36 新浪行情 HTTP 403 产生的 poor 快照已从页面内嵌 `__RT__` 无损还原为 15:35:47 good 快照，`live_state` 回正；未伪造行情。
- **验收**：unittest 105 项通过；`node --check site/app.js` 通过；1440×960 / 390×844 八视图截图巡检无横向溢出、无 console error；当前 HTML 约 442KB，内嵌 15:35:47 快照。
- **完整设计文档**：`docs/012920_估值模型与观测台完整设计方案_V1.0.0_20270101.md`。

## V1.0.1 行情源兜底与全休刷新修复（2027-01-01）

- **新浪 403 兜底**：`realtime_quotes.py` 在新浪行情失败或缺失标的时，自动回落腾讯 `qt.gtimg.cn` 补齐 A股/港股/美股常规时段、指数、汇率与 ES 期货（不覆盖已成功的新浪报价；原始 403 记入 `fetch_warnings`，备用源缺口记入 `fetch_errors`）；403/429 改为快速失败不重试。
- **当前限制**：腾讯源不提供美股盘后/夜盘延长时段成交价；2027-01-01 节假日后目标日累计需要该价格（权重 69.39%），因此本轮 16:58 补刷重建仍为 poor 并被保护拦截，继续保留 15:35:47 good 快照。
- **全休不刷新**：`schedule_tick.py` 在 `phase=closed` 且 `active_markets=[]` 的全休死区跳过实时刷新，不再累计失败/降级或安排重试；待下一交易/延长时段再校验并恢复。
- **验收**：`python3 -m unittest discover -s tests -q` 111 项通过；模型参数与 2027 lockbox 未改动。

## V1.0.2 美股延长时段备用行情源接入（2027-01-01）

- **优先级**：美股仍以新浪为第一优先；仅当某只美股完全缺失或新浪报价缺延长时段价时，才触发美股备用层。A/HK/指数/FX/期货不走该层，腾讯保留为最后常规兜底。
- **新增备用源**：Robinhood `quotes?bounds=24_5`（主延长时段源，`last_non_reg_trade_price` + `venue_last_non_reg_trade_time`）与 CNBC `restQuote?...&exthrs=1`（官方常规收盘 `last` + 备用延长价 `ExtendedMktQuote`）。两者均为免 API Key 公开接口，仅作研究估算降级来源。
- **组合与补缺**：新浪失败时同时批量请求两源：常规收盘优先 CNBC 官方 `last`，延长时段优先 Robinhood，合成 `source=robinhood+cnbc`、`regular_source=cnbc`、`ext_source=robinhood`；新浪仅缺 ext 时只补 `ext_*` 字段，`source` 保持 `sina`；不覆盖新浪成功常规报价。
- **新鲜度门控**：按美股会话窗口校验延长成交时间（pre 04:00 ET 起、post/pause 常规收盘起、overnight D−1 21:00 ET 起、closed 仅最近交易日收盘后延长价，拒绝未来 >5min）；CNBC 休市仅日期时只在 pre/post/closed 且类型匹配时接受，夜盘无精确时刻一律拒绝。
- **观测**：`quote_summary` 新增 `source_counts`；持仓/因子 `source` 不再硬编码 `sina`；`fallback.providers` 记录 robinhood/cnbc/tencent 贡献数；`fallback.us_ext_fields_filled` 记录仅补 ext 的数量。
- **实测验收**：新浪正常时 `us_backup_attempted=false`；模拟新浪 403 时 24/24 美股 `robinhood+cnbc` 且 `ok`，目标日累计 `usable=100%`（ok 69.39% + 休市 30.61%），`quality=good`，G4 `+0.149%` / 估算净值 `3.1707`；仅新浪独占的 `hf_NQ` 仍缺失但不影响权益质量；`python3 -m unittest discover -s tests -q` **118 项通过**。
- **设计文档**：`docs/012920_美股延长时段备用行情源接入方案设计_V1.0.2_20270101.md`。

## 快速开始

```bash
pip install -r requirements.txt
python3 -m unittest discover -s tests          # 118 项测试
python3 src/run_daily.py --force               # 全链路 DAG（约 40s，含可选抓取）
python3 src/run_daily.py --only site           # 只重跑站点
python3 src/nav_status.py                      # 只刷新净值状态 output/nav_status.json
python3 src/realtime_estimator.py --once       # V0.8.0 实时估值一次
python3 src/realtime_server.py --port 8765     # V0.8.0 观测台实时服务（/console#/today）
```

DAG 步骤失败会写 `output/dag_state.json` 并停止；外部抓取步骤为 optional（失败记 warn 不阻断），支持 `--only` / `--from` 续跑。

## 数据口径与已知限制（V0.6.2）

1. **无前视**：季报持仓在公告日之后生效；G4 用 `[t−W−LAG, t−LAG]` 公共样本窗，G7 用历史 conformal 半宽；预测与学习分离，不把「历史滚动验证期」称为独立样本外。
2. **主推**：G4 在公共样本 n=542（2024-10-11 → 2026-12-30）取得 MAE 0.504pp、RMSE 0.671pp、方向命中 87.45%、相关 0.9437，优于 M5 的 0.552pp（DM p=0.023）；G3 0.673pp、G5 0.547pp 同表对照；G5 只作专家池，不替换主推。
3. **行情**：`prices_v2.json` 作为只读原始副本，派生 `prices_raw.json` 与 `prices_adjusted.json`；美股整数倍拆股 18 次还原并附 `price_adjustments.csv`；拆股后仍 |收益|>40% 的未解释异常 10 条单列，不静默修补。
4. **汇率/市场**：fx_mid 为 CNY per USD/HKD（行情库 fx 为 per USD），已统一换算；TWD 无公开来源、不做伪造；日/台/德无本地行情，按代理权重单列（合计 8.91% 净值，JP 8.53%）。
5. **持仓**：全持仓 9 期 855 行与报告国别合计全部勾稽通过（≤0.34pp）；页码仅 2025 年报与 2026 中报有原文可定位（224 条有页码：high 222 / low 2；medium 20 条无页码），其余期如实标注 medium/low 无原文页码；个股行业因报告仅提供组合行业表而留空，组合行业表入库。
6. **费用**：A 类管理 1.20% + 托管 0.20%（回测按 1.40%/年自然日/365）；C 类另加销售服务费 0.40%；T 类（030425）2026-11-30 生效，管理 0.72% + 托管 0.20%，销售服务费 2026-11-30 至 2026-12-31 优惠 0%、2027-01-01 起 0.40%（公告/产品资料概要已核验）。
7. **数据门控**：当前 27 来源整体 `overall=info`、`gate=pass`；官方净值 12-30 已回填（12-31 晚间尚未披露），模型面板同步至 12-30；JP/TW/DE 代理为唯一 degraded 原因，无 blocked。
8. **净值未更新处理**：`src/nav_status.py` 每次检查写入 `output/nav_status.json`，区分 `published` / `not_published_yet`（30 分钟后重试）/ `overnight_wait`（次日 07:30 重试）/ `stale_anchor` / `fetch_error` / `blocked`；`fetch_data.fetch_nav` 每次直连东方财富 f10 最近 30 条覆盖本地同日期记录、失败保留本地旧值，不再用 18h 缓存跳过晚间净值更新。详见 `docs/012920_净值未更新补充方案.md`。
9. **客观限制**：2022–2023 个股行情缺失（G3 2022 前推阻塞）；日/台/德本地行情、香港 RMB 份额净值/2027-01 月报与份额流向、香港影子因子样本、C1 60 有效日、2027 lockbox、连续 20 交易日上线线、外部告警外发渠道均待数据/时间/配置。
10. **数据来源**：东方财富（净值/季报/前十大/资产配置，经 akshare）、新浪（指数、个股）、SAFE（汇率中间价）、易方达官网与上海证券报公告。仅用于研究。

## 文档索引

- **最新完整设计方案（推荐先读）**：`docs/012920_估值模型与观测台完整设计方案_V1.0.0_20270101.md`
- V1.0.2 美股延长时段备用行情源接入方案：`docs/012920_美股延长时段备用行情源接入方案设计_V1.0.2_20270101.md`
- 模型卡：`docs/012920_模型卡_V0.6.0.md`
- 模型详细设计：`docs/012920_模型详细设计方案_V0.6.3_20270101.md`
- 20:00 净值未更新补充方案：`docs/012920_净值未更新补充方案.md`
- V0.7.0 实时估值设计：`docs/012920_实时估值方案设计_V0.7.0_20270101.md`
- V0.8.0 三地交易日实时估值设计（含实施校对与 T14 回放）：`docs/012920_双地交易日实时估值方案设计_V0.8.0_20270101.md`
- V0.9.0 定时任务与自动刷新调度：`docs/012920_定时任务与自动刷新调度方案设计_V0.9.0_20270101.md`
- 全面自检报告：`docs/012920_全面自检报告_20261231.md`
- V2 方案/遗漏清单/执行记录（历史）：`docs/history/`
- 发布日志：`output/release_log.md`
- V2.0.0 多基金 1→N 架构改造实施报告：`docs/012920_多基金1到N架构改造实施报告_V2.0.0_20270101.md`
- V2.0.0 多基金 1→N 架构改造设计方案：`docs/012920_多基金1到N架构改造与观测台设计方案_V2.0.0_20270101.md`
