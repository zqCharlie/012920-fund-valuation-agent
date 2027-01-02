# CHANGELOG（历史报告合并）

> RPT-001 / RPT-002 / RPT-003 已合并至本文；现行验收以 RPT-004、RPT-005 为准。

## 0. 已知问题清单（覆盖历史自证式表述）

历史报告中出现的“0 problems / 0 errors”“全部通过”等仅表示当次自动化脚本的观测结果，不代表无已知问题。当前已知问题（以最新验收为准）：

- S1-04 区间条件覆盖：539002、002891 的月度覆盖率标准差/最小值未全部达门槛；三基金 pinball 均未全部不劣化（详见 RPT-004）。
- 539002 主推 M2 在 2026 独立汇报窗口排名 9/12，显著劣于窗口最佳 M4_W120；按锁定规则未改主推。
- 前瞻 60 日评估当前 live_freeze 样本不足（各基金 1 条），尚未产出前瞻 MAE/覆盖。
- S2 首屏性能五项指标（LCP/长任务/内存/图表实例/外部请求）尚未系统采集；视觉基线未全量入库；正文内联链接未强制 44px 触控。
- S3-01 legacy 012920 管线仅做适配器收口，不重写数值；012920 与 2027 lockbox 保持锁定。
- S3-03 宽捕获预算已降至全仓 ≤5 处（均为边界隔离），但第三方库/CLI 层仍可能抛出未列举异常；S3-04 远程仓库历史若曾提交大文件需 force-push 重建历史后才能缩短旧 clone（本轮本地树已瘦身并验证新 clone 预算）。
- 本地环境项目根无 `.git`，本轮未向 GitHub 强制推送/重写历史。

## V3.3.5 补丁（2027-01-02）：主推模型健康度模块化

- **数据 v2**：`src/fundcore/model_health.py` 输出 `schema=model_health.v2`，新增全候选排名与 Newey-West HAC DM 显著性、近 6 个完整月趋势、8 项检查清单、`decision_summary`/`lockbox`/`policy_text`；三基金状态保持 `012920=healthy`、`539002=review_required`、`002891=healthy`，不自动切换主推。
- **模块前移**：新增 `site/src/views/75_health.js` 置于「模型调整」页首，支持候选模型切换（只读）、回测深链跳转、检查清单/趋势/触发项完整展示；概览的主推排名/主推健康徽章改为直达链接；「规则方法」页移除评估口径与候选排名块，仅留一跳转说明。
- **构建与测试**：页面壳预算 425,000→440,000（light 440,000→455,000，总计 645,000/660,000）；版本统一 **V3.3.5**；全量单测 **221 tests OK**；E2E `failures=[]`（axe 与对比度问题清零，含主题页标签修复）；最终构建 gzip 622,522（壳 432,161 + ECharts 191,364），`site_hash=326041a2…0e45b3e7`。
- **红线**：012920 lockbox SHA 前缀 `0b93b2e76e38d497` 未变，冻结主推/台账/模型输出未改。

---

## 2027-01-02 增量整改（Top 10 后续：第 1 / 3 / 4 条）

- **真离线图表**：`site/template.html` 改用本地内联 ECharts 5.6.0 精简构建（`site/vendor/echarts.custom.min.js`，由 `scripts/build_echarts.mjs` 生成）；跨域 CDN 请求清零；E2E 断网时 `loaded=true / canvases=4 / fallback=0`，强制禁用时 `fallback=4 / data_tables=3`；构建报告新增 `shell_gzip_bytes / echarts_gzip_bytes / echarts_sha256`，壳预算 425,000 + 图表预算 205,000 分账。
- **主推模型健康度治理**：新增 `config/champion_policy.json`、`src/fundcore/model_health.py`、`output/funds/<code>/model_health.json` 与 `decision_log.json`；539002 触发 `review_required`（2026-11、2026-12 均 9/12，合并窗口 DM p=0.0084<0.01），012920 / 002891 为 `healthy`；页面总览与规则页展示触发项；`auto_switch=false`，012920 红线文件不变。
- **环境锁定**：`.python-version=3.11.9`、`.nvmrc=22`，新增带 sha256 哈希的 `requirements.lock` / `requirements-e2e.lock`、`scripts/check_env.py`；CI 与 Docker 统一用锁文件，CI 校验 ECharts 重建一致；全量单测 220 项。

---

# RPT-001 V3.3.0–V3.3.4 实施报告（20270102）

> 来源：原 `05_reports/RPT-001_V3.3.0-V3.3.4实施报告_20270102.md`（S3-06 合并）

# RPT-001 V3.3.0–V3.3.4 实施报告（2027-01-02）

- 文档编号：RPT-001
- 类型：实施/验收报告
- 状态：active（V3.3.0–V3.4 收尾项已落实；不可抗力/研究限制见 §3）
- 对应设计：DES-002（V3.3.0–V3.4.0）、ARC-002（可复用接入方案）

## 1. 子版本落实

### V3.3.0 文档治理与基线冻结（完成）
- 建立 `docs/` 编号分类：`01_architecture`、`02_design`、`03_model_data`、`04_operations`、`05_reports`、`99_archive`；通用文档不带 `012920_` 前缀，单基金模型文档保留单基金标识；
- 旧 V0.x/V1/V2 与 V2.0.0–V3.1.0 文档已归档；V3.1.0 版 ARC-002 移入 `99_archive/superseded_v3/`，当前可复用接入方案升级为 ARC-002 V3.4.0；
- 新基金 `lockbox.v2` 元数据保持；原 `lockbox.json` 未改，012920 lockbox SHA256 前缀仍为 `0b93b2e76e38d497`。

### V3.3.1 数据质量口径（完成）
- `src/fundcore/quality_engine.py` 重写为 `build_quality` 单一入口，`realtime_engine.py` 与 `console_adapter.py` 统一接入；顶层 quality 增加 `blocks/gate/reasons`，分级统一为 `good / warning / poor`（展示层兼容包装保留）；
- `data/common/security_master.csv` 落盘 1189 行（清洗前 810 + 新增 379）；三基金 `securities.csv` 同步；`output/r5_audit.json.security_master` 计数修正为 `before=810, added=379, after=1189`，并补 `by_market`（A 857 / US 159 / HK 150 / JP 13 / TW 7 / KR 2 / DE 1）；
- 002891 2024 年报 §8.1/§8.2 核验维持结论：权益占净值 40.87%、全持仓 40.84%、差 -0.03pp，确认真实低仓位（`output/funds/002891/annual_2024_asset_check.json`）；
- 新基金台账列契约维持 `record_kind`（replay / live_freeze）；V3.3.2 模型重算后回放行已重生成对齐最新 `model_panel`（见 §2）。

### V3.3.2 历史回填与经理研究 MR1–MR7（完成，限制如实披露）
- `scripts/v3_backfill_history.py`：重建 2022–2026 共 28 期定期报告事件、19 期 `quarterly_ref`、19 期 top10、9 期全持仓，新增 `holdings_full_checks.csv`，三基金全持仓勾稽均在 ±0.5pp；
- `scripts/v3_extend_common_history.py`：用新浪美股日 K 将公共 `prices_v2.json` 回溯至 2021-01-04（75 buckets）；US:SNDK 仅自 2025-02-24；
- 特征与面板起点统一：`pipeline.py` features 起点 2022-01-01，`model_engine.py` panel 起点 2022-04-01，`eval_start=2024-01-02`；当前 features 行数 012920=1155、539002=1080、002891=1142，与 `model_panel` 对齐；
- `scripts/v3_extract_reports.py`：下载并抽取 539002 / 002891 各 28 份报告（19 季报 + 9 中报/年报）到 `data/funds/<code>/knowledge/{reports,report_text}/`（文本带 `[[PAGE:n]]` 标记），56/56 成功；
- `src/fundcore/research/{themes.py,manager_research.py}` 一次生成两基金研究文件：`manager_outlook.json`（28/28 有正文、84 条带页摘录）、`manager_style.json`（19 期集中度/国别/换手，9 期中报年报行业，M4 60 日 β 历史及标签/一致性）、`manager_master.json` schema `manager_master.v2`（包含当前与历史产品任期、份额合并；徐恒在管 15 只、公开列示 8 条标 `current_fund_list_complete=false`，未推测补齐）、`key_events.json`（539002 27 条、002891 6 条，已过滤销售/节假日噪音）、`hk_shadow.json`（两基金均 `not_applicable` + 核查来源与理由，不伪造香港产品）、`research_manifest.json`；
- 012920：`manager_master.json` 升级 v2 并修正成立日 `2021-01-28 → 2022-01-11`（`checks.fixed_from` 记录），`src/build_manager.py` 硬编码同步修正；新增 `research_manifest.json`（mr1/2/4/5/6/7 available，mr3 partial：仅现有 5 份报告文本，早期文本未抽取）；
- 同门与 MR6：002891 建 8 只同门 PIT（010106、005826、013389、012208、001042、003567、024928、018730），pit 380 行、overlap 46 行、signal 542 日；MR6 滚动 60 日 OLS 平方损失 n=482，主推 MAE 0.5735 vs C1 0.6042，DM=2.0204（p=0.0433），bootstrap 95% CI 均值差 [+0.0043,+0.1065]（上界 > 0，未过门槛），`promote_to_challenger=false`，manifest mr6=pending；539002 公共样本期无其他在任同门产品，cohort 空表 + manifest `not_applicable`（程星烨 028615/028616 于 2026-12-08 成立尚无季报）；
- 修复 `src/fundcore/ingest.py:parse_holdings_html` 日期/表头空格容忍；修复旧 `scripts/v3_ingest_new_funds.py:parse_539002` 跨页末行被“重大变动”前截断的问题。

### V3.3.3 模型补齐与重算（新基金完成；012920 未动）
- 新基金 `src/fundcore/model_suite.py` 产出 M0、M3、M4(W30/60/120)、M5、G5(W20/60/120)、G6、G7；lockbox.v2 元数据保持不变（champion/W/LAG/factors/fee/g5_alpha 未改）；
- 历史回填后完整重算两新基金 model_panel / features / 模型产物与 `gn_pk_metrics.json`；公共样本 `suite.sample`：539002 2024-10-11→2026-12-30 n=515、002891 n=542；
- 最新基线（`gn_pk_metrics.json`）：

| 基金 | 公共样本 n | 主推 | 主推 MAE（metrics） | 主推 MAE n | M2 MAE | M3 MAE | M4(W60) MAE | M5 MAE | G4 MAE | G6 MAE | G7 80% 覆盖 | G7 95% 覆盖 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 539002 | 515 | M2 | 0.731 | 689 | 0.731 | 0.737 | 0.638 | 0.635 | 0.763 | 0.693 | 76.12%（-3.88pp） | 93.01%（-1.99pp） |
| 002891 | 542 | G4 | 0.670 | 727 | 0.742 | 0.673 | 0.623 | 0.592 | 0.670 | 0.605 | 79.70%（-0.30pp） | 93.17%（-1.83pp） |

说明：539002 公共样本 n=515 少于 542 的原因是官方 NAV 在 2024-10 至 2026-12 期间有 27 个美/港休市日未发布，不能前填或伪造；数值变化（原 0.715 / 0.582）源于历史回填后重新估计，属预期，不调参。

### V3.3.4 / V3.4 观测台统一架构与收尾（完成）
- 新增 `site/core/fv_core.js`（共享工具、`console_payload.v1` 归一化、状态标签）与 `site/core/manager.js`（三基金同构的经理研究五标签：产品与风格 / 同门对比 / 香港产品 / 投资主题 / 研究底稿）；`build_site.py` 将 core 与 `app.js` 合并压缩，`site/app.js` 的 `viewManager` 优先读取 `payload.research`，012920 无 research 时保持原视图；
- 新增统一契约：`src/fundcore/payload/v1_builder.py`、`src/fundcore/contracts.py`、`src/fundcore/payload/schemas/console_payload.v1.json`。三基金 payload 在构建期校验通过；为控制单文件体积，canonical 块中的 `fund_detail/recent/manager/governance/quality` 使用引用+计数（明细仍在同 payload 兼容字段中），`meta.sample` 区分 public（suite.sample n=515/542）与全量期；
- `console_adapter` 新增 `load_manager_research` 构建紧凑 `research` 顶层块（manifest/master/style/outlook 28 份 × 每份最多 8 主题 + 2 摘录/cohort 最近 30 行 overlap + 最近 60 日 signal + MR6/hk/events），`caps.manager_research=true`；
- 体积：`MAX_CHARS` 由 700,000 调至 800,000（新增经理研究、统一契约与 site/core），最终 `index.html` / `valuation-console.html` = **779,134 chars（802 KB）**；
- 台账：新增 `scripts/v3_refresh_ledgers.py`，按最新 `model_panel` 重算 539002/002891 回放台账（539002 634 回放 +1 live_freeze；002891 667 回放 +1 live_freeze），与面板逐列最大差 0.0005；live_freeze 原记录未改；
- 测试：全量 **138 tests OK**（原 132 + `tests/test_v34_contracts.py` 6 项）；`node --check site/core/*.js site/app.js site/v3.js` 通过；Playwright 回归（`/tmp/regress_v34.py`）三基金 × 8 视图 × 1280/390/320 全部 **PROBLEMS 0 / ERRORS 0**，含新基金五标签内容、同门状态、28 份报告与移动端主题表换行；
- 发布页 `app_17n0gknder1` 已用最终构建产物更新（见 §2.1）。

## 2. 验收对照

| 检查项 | 结果 |
|---|---|
| 012920 lockbox SHA `0b93b2e76e38d497` | 未变 |
| 012920 模型/历史输出/台账 | 未改（仅 `manager_master.json` 成立日修正与 v2 元数据） |
| 539002 主推 M2 / 002891 主推 G4 | 未变 |
| 新基金 lockbox.v2 G7 元数据 | 保留（K=120, LAG=2） |
| 002891 40.84% 异常 | 已撤销（40.87% 报告勾稽，-0.03pp） |
| V3.3.1 quality 单一入口 / security_master | `build_quality` 单一入口；主数据 1189 行；r5 计数 810/379/1189 |
| V3.3.2 历史回填 | 28 期事件 / 19 期 qref / 19 期 top10 / 9 期全持仓；勾稽 ±0.5pp |
| V3.3.2 经理研究 MR1–MR7 | 两新基金完成并落盘；539002 MR2/MR4/MR6 经核查不适用；002891 MR2 partial、MR6 未过门槛仅展示；012920 MR3 partial（既有文本 5 份） |
| 新基金经理研究五标签 | 已复用 `site/core/manager.js`，读取 `payload.research`，三基金同构 |
| `console_payload.v1` 校验 | 三基金通过 `validate_console_payload`；单测覆盖缺键拒绝 |
| 全量单测 | 138 tests OK |
| 浏览器回归 | 0 PROBLEMS / 0 ERRORS（1280/390/320 × 三基金 × 八视图） |
| 页面体积 | 779,134 chars ≤ 800,000 预算 |
| 台账与面板一致性 | 回放行最大差 ≤0.0005（539002/002891） |
| GitHub 同步 | 本轮按用户要求不推送（本地待提交，见 §2.1） |

### 2.1 GitHub / 发布状态
- 本轮按用户指示“除 GitHub 外”执行，不推送 GitHub；本地仓库镜像 `/tmp/repo_sync` 已提交本轮收尾变更（未 push），推送留到有写权限的环境；
- 发布页：使用 `lark-cli html +publish` 带 `--app-id app_17n0gknder1` 更新既有页面；正文通过 `present_files` 交付。

## 3. 遗留与限制（如实披露，不做不可抗力补齐）
1. 539002 公共样本 n=515（2024-10-11→2026-12-30）比 002891 少 27 天，系官方 NAV 在美/港休市日不发布，不能伪造或前填；
2. 002891 `cohort_full_holdings.csv` 仅空 schema（MR2 partial），同门前十大 overlap/signal 已落盘；MR6 未过门槛（C1 更差未显著），只展示不晋升；
3. 539002 公共样本期无同门产品，MR2/MR4/MR6 为 `not_applicable`；程星烨 028615/028616 成立未久尚无季报，未编造；
4. 012920 MR3 仅现有 5 份报告文本抽取，早期报告原文未补齐 → `partial`；MR1/MR2/MR4/MR5/MR6/MR7 可用；
5. canonical `console_payload.v1` 与 legacy 渲染字段并存（兼容期），fund_detail 等 canonical 块使用引用引用兼容包明细；待后续版本移除 legacy 前需补全独立明细并同步 golden 迁移；
6. 单文件 802 KB 为三基金离线内联（含研究全量目录与统一契约），已通过 800k 硬预算与手机端验证。

## 4. 变更文件清单
- 新增脚本/模块：`scripts/v3_backfill_history.py`、`scripts/v3_extend_common_history.py`、`scripts/v3_extract_reports.py`、`scripts/v3_refresh_ledgers.py`、`src/fundcore/security_engine.py`、`src/fundcore/research/{__init__.py,themes.py,manager_research.py}`、`src/fundcore/contracts.py`、`src/fundcore/payload/{__init__.py,v1_builder.py,schemas/console_payload.v1.json}`、`site/core/{fv_core.js,manager.js}`、`tests/test_v34_contracts.py`；
- 修改：`src/fundcore/{quality_engine.py,pipeline.py,model_engine.py,ingest.py,console_adapter.py,realtime_engine.py}`、`src/build_site.py`、`src/build_manager.py`、`site/app.js`、`site/v3.css`、`scripts/v3_ingest_new_funds.py`、`tests/test_multifund.py`；
- 数据/输出：`data/common/{security_master.csv,prices_v2.json}`、`data/funds/<code>/...`（含 knowledge 报告与经理研究文件、history 回填）、`data/funds/012920/manager_master.json`、`research_manifest.json`、`output/funds/<code>/...`（模型重算与台账）、`output/r5_audit.json`、`output/v332_manager_research_summary.json`；
- 构建：`index.html`、`valuation-console.html`（779,134 chars）；
- 文档：DOCUMENT_REGISTER、README、ARC-001/002、DATA-001、MOD-003、DES-002 及本报告、RPT-002 验收记录。


---

# RPT-002 三基金经理研究与统一契约验收（20270102）

> 来源：原 `05_reports/RPT-002_三基金经理研究与统一契约验收_20270102.md`（S3-06 合并）

# RPT-002 三基金经理研究、历史回填与 console_payload.v1 验收（2027-01-02）

- 文档编号：RPT-002
- 类型：验收记录
- 状态：active
- 关联：RPT-001、DES-002 §12、ARC-002 V3.4.0、DATA-001、MOD-003

## 1. 验收范围
V3.3.2 历史回填、MR1–MR7 经理研究、012920 成立日修正；V3.3.1 security_master 与 quality 单一入口；V3.4 统一 `console_payload.v1`、`site/core`、新基金经理研究五标签；全量测试、构建、浏览器回归、发布页更新（GitHub 除外）。

## 2. 测试与构建证据

| 项目 | 命令 | 结果 |
|---|---|---|
| 全量单测 | `PYTHONPATH=src python3 -m unittest discover -s tests -q` | 138 tests OK（含新增 `tests/test_v34_contracts.py` 6 项） |
| 语法检查 | `node --check site/core/fv_core.js site/core/manager.js site/app.js site/v3.js` | 通过 |
| 构建 | `PYTHONPATH=src python3 src/build_site.py` | `index.html` / `valuation-console.html` = 779,134 chars（802 KB），≤ MAX_CHARS 800,000 |
| 浏览器回归 | `python3 /tmp/regress_v34.py` | 三基金 × 8 视图 × 1280/390/320：PROBLEMS 0 / ERRORS 0 |
| 新基金五标签 | 回归脚本断言 | 539002：李博涵/程星烨/房乐、经核查暂无同门产品、香港不适用、28 份报告、27 条事件；002891：刘平/徐恒/郭琨研、同门 8 只、MR6 n=482/MAE 0.574、28 份报告 |
| 契约校验 | `tests/test_v34_contracts.py` | 三基金 `validate_console_payload` 无错；缺键可拒绝；`meta.sample.public` 515/542 |
| 台账一致性 | `scripts/v3_refresh_ledgers.py` + 测试 | 539002 634 replay +1 live_freeze；002891 667 replay +1 live_freeze；逐列最大差 0.0005 |
| 主数据审计 | `output/r5_audit.json` | before 810 / added 379 / after 1189；by_market A857/US159/HK150/JP13/TW7/KR2/DE1 |
| 012920 保护 | SHA256 | `data/funds/012920/lockbox.json` = `0b93b2e76e38d497…` 未变 |

## 3. 数据与页面验收要点
- 经理研究：两新基金 `knowledge` 各 28 PDF + 28 文本 + index；`manager_master.v2`、`manager_style`、`manager_outlook`、`key_events`、`hk_shadow`、`cohort_*`、`r4_cohort_mr6.json`、`research_manifest.json` 全部落盘；012920 master v2 成立日修正为 2022-01-11。
- 页面：新增 `投资主题` 报告表移动端换行（`fv-wrap-table`）；同门重叠非零优先（共 30 行、非零 4 行）；来源链接显示域名；摘要正文无页码时显示“正文”，不显示 p.—。
- 旧脚本：`scripts/v3_ingest_new_funds.py:parse_539002` 已修复跨页末行截断；`src/fundcore/ingest.py:parse_holdings_html` 容忍日期/表头空格。
- 构建：新基金 payload 顶层含 `research` 与 `console_payload.v1` 块；`site/core` 合并进 HTML；单测更新 539002/002891 主推 MAE 基线 0.731/0.670（历史回填后重算，原 0.715/0.582）。

## 4. 未完成/限制（与 RPT-001 一致）
- GitHub 未推送（用户本轮明确排除）；
- 539002 公共样本 n=515（27 天官方 NAV 缺口，不可抗力）；
- 002891 `cohort_full_holdings.csv` 仅 schema（MR2 partial）；MR6 未过晋升门槛；
- 539002 MR2/MR4/MR6 经核查不适用；012920 MR3 partial；
- canonical 块部分使用引用+计数，兼容字段仍保留，后续移除 legacy 前需补全直接明细。


---

# RPT-003 发布前全局质检报告与发布清单（20270102）

> 来源：原 `05_reports/RPT-003_发布前全局质检报告与发布清单_20270102.md`（S3-06 合并）

# RPT-003 发布前全局质检报告与发布清单（V3.3.4，2027-01-02）

- 文档编号：RPT-003
- 类型：发布前质检 / 发布清单
- 状态：active
- 关联：RPT-001、RPT-002、OPS-001、ARC-001、DES-002、MOD-003、DATA-001
- 结论：**V3.3.4 发布候选通过质检；发布阻断项清零。未执行对外发布、未推送 GitHub。**

## 1. 质检范围与方法

覆盖模板/前端观测台、主题与移动端、估值模型与数据口径、版本与文档、测试/构建/浏览器验收。方法：全量单测、语法检查、独立 Python 数据复核（面板/指标/锁盒/台账/实时快照）、Playwright 桌面 1440/1280 与手机 390/320 回归、七主题点击与刷新持久化验证、源码与构建产物旧文案扫描、人工查看关键截图。

## 2. 发现并已修复的问题（发布阻断级）

| # | 问题 | 修复 | 验证 |
|---|---|---|---|
| 1 | 版本漂移：`src/version.py` 仍为 V3.0.0，页脚硬编码版本 V3.1.0，引擎/状态 source 仍为 V3.0.0 | 版本单源改为 V3.3.4；`build_site.py` 注入 `window.__APP_VERSION__`；首页/设置页/基金页脚统一读取；引擎版本统一 V3.3.4 | 构建产物含 `__APP_VERSION__="V3.3.4"`；桌面/手机页脚显示 V3.3.4 |
| 2 | 012920 概览使用旧 `GN.live`（2026-12-31 G4 -0.40% / 3.1660），与当前实时快照（2027-01-04 G4 +0.14% / 3.1706）矛盾 | 新增 `overviewLive()` 优先读归一化 `RS.data.t`，`build_rt_data` 补齐 `main/navMain/i80/i95/champ`；旧块仅在日期相同时兜底 | 012920 概览显示 2027-01-04 +0.14% / 3.1706，与“今日实时”一致 |
| 3 | 012920 概览“G4 20 日滚动 MAE”显示 `—pp`：只读 `P.models[CHAMP]`，而 012920 主推 G4 不在该对象 | `mainRoll20()` 改为遍历 `validA` 末尾 20 个有效预测 | 概览显示 0.599pp |
| 4 | 新基金样本口径混用：概览/调整/规则/回测 PK 把全量面板 n=1080/1142（起 2022-04-22）当作评价期，实际 metrics 评价期为 2024-01-02→2026-12-30 n=689/727 | 新增 `metricSample()` 按 metrics.n 反推评价期；概览/调整/规则/回测 PK 统一使用 2024-01-02 起 n=689/727，并增加 n 列 | 539002/002891 概览、成绩单、规则、回测 PK 全部一致 |
| 5 | 新基金概览漏展示 G6，且“G3/G4/G5 为对照模型”文案遗漏 M3/M4/M5/G6；通用页残留“未建模/待后续/尚未接入/V3.1”旧文案 | 概览模型表加入 G6 行；主推文案动态化；清理 app.js/构建产物全部旧版本与旧占位文案 | 构建产物扫描 `未建模/待补/V3.1/V3.0.0` 0 命中 |
| 6 | 新基金“上日收盘”冻结块把未保存的 M3/M4/M5 误标“未建模”，且 539002/002891 无瀑布图（canvas=0） | 冻结模式只展示实际保存的 M2/G3/G4/G5 并说明其余模型在回放/回测展示；新增 `chartFactorWaterfallGeneric()`（`c-wf-gen`）绘制 G4 因子贡献瀑布 | 539002/002891 live canvas≥1；无“未建模” |
| 7 | `managerPanelsGeneric` 旧兜底仍声称 MR2–MR7 待补；通用规则页流程节点漏 M3/M4/M5/G6，命令仍写 `run_daily.py --only site` | 兜底改为读取 `FV.managerPanels(D.research)`；流程节点与口径表补齐 M3/M4/M5/G6/G7；命令改为 `run_multifund_daily.py` / `build_site.py` / `realtime_engine --all` | 三基金经理研究五标签同构；规则页无旧命令、无旧文案 |
| 8 | 主题切换刷新后丢失：`THEME_KEY` 未定义，写入 `localStorage["undefined"]`，首屏读取 `fund_console_theme` 永远回落 forest | 定义 `THEME_KEY='fund_console_theme'`，与模板首屏脚本一致 | 7 套主题逐一点击 → reload 后仍保持；导出截图人工检查可读性 |
| 9 | 通用基金档案残留“新基金 V3.1…”“行业分布待补” | 改为不编造规模/如实说明报告未披露行业明细 | 基金档案无旧版本与旧占位文案 |
| 10 | 侧栏在字体回退风险下可能换行（品牌/导航项） | 给品牌与导航 label 增加 `white-space: nowrap` | 1440 侧栏宽 204px，标签无换行 |

## 3. 独立数据与模型复核

| 检查项 | 复核结果 |
|---|---|
| 012920 lockbox | SHA256 前缀 `0b93b2e76e38d497`，未变；`start=2027-01-01` |
| 新基金 lockbox | 539002 / 002891 均为 `armed`，`start>=2027-01-04`，`W=20`、`LAG=2`，独立文件 |
| 面板完整性 | 012920 1154 行 / 539002 1080 行 / 002891 1142 行；日期严格递增、无重复、目标列无缺失 |
| 新基金 MAE 重算（末 n 行） | 539002：m2 0.7309→0.731、g4 0.7634→0.763、g6 0.6931→0.693（n=689）；002891：m2 0.7425→0.742、g4 0.6698→0.670、g6 0.6051→0.605（n=727），与 `gn_pk_metrics.json` 一致 |
| 012920 G4 重算 | `model_g_panel` 末 542 行（2024-10-11→2026-12-30）G4 MAE 0.5039 ≈ 0.504，与概览一致 |
| 实时快照日期 | 三基金 `live_now` 目标净值日均为 2027-01-04；012920 G4 +0.145%/3.1706；539002 主推 M2 -0.0878%/1.7138；002891 主推 G4 +0.10%/2.0304 |
| 台账 | 539002/002891 末行 2026-12-31 `live_freeze` 与 `prev_close` 一致（-0.636/-0.6359、-0.667/-0.6671）；回放行既有逐列最大差 ≤0.0005 复核通过 |
| 无前视底线扫描 | 面板预测列与当日实际收益非恒等抄写（<99% 相同） |

## 4. 测试与构建证据

| 项目 | 命令 | 结果 |
|---|---|---|
| 全量单测 | `PYTHONPATH=src python3 -m unittest discover -s tests -q` | **145 tests OK**（138 + 新增 `tests/test_release_qa.py` 7 项） |
| 语法检查 | `node --check site/v3.js site/app.js site/core/manager.js site/core/fv_core.js`；`python3 -m py_compile ...` | 通过 |
| 单文件构建 | `PYTHONPATH=src python3 src/build_site.py` | `index.html` / `valuation-console.html` = **779,154 chars（819,901 bytes）**，≤ MAX_CHARS 800,000；SHA256 两产物一致 `b616401f…` |
| 数据哈希 | `output/site_hash.txt` | `db85db70fed7b112e480eedd03aaefdd965a1534ec407a37e44cb36a9fe5f566` |
| 全端回归 | `python3 /tmp/regress_v34.py` | 三基金 × 8 视图 × 1280/390/320：**PROBLEMS 0 / ERRORS 0** |
| 发布专项回归 | `python3 /tmp/qa_release_check.py` | 三基金概览日期/样本 n/G6、live canvas、旧文案、侧栏、7 主题切换持久化、手机抽屉：**PROBLEMS 0 / ERRORS 0** |
| 截图人工检查 | `/tmp/qa_shots/release/`、`/tmp/qa_shots/theme_*_d.png` | 桌面概览、539002 live 瀑布图/表格、手机概览/live/抽屉/主题画廊均可读、无溢出 |

## 5. 发布前检查清单

- [x] 全量单测 145 项通过（含发布质检回归）
- [x] Python/JS 语法检查通过
- [x] 单文件构建成功且体积 ≤ 800,000 chars
- [x] 1280/1440 桌面 + 390/320 手机回归 0 问题 / 0 错误
- [x] 七主题切换与刷新持久化通过
- [x] 版本号单源 V3.3.4，页脚可见
- [x] 012920 概览日期/估值/滚动 MAE 与实时快照一致
- [x] 新基金评价期、G6、上日收盘冻结块与瀑布图一致
- [x] 012920 lockbox SHA 未变；新基金 lockbox 独立 armed
- [x] 文档登记表与报告已更新
- [ ] 尚未更新对外发布页 `app_17n0gknder1`（本轮按“发布前准备”执行，等待确认后发布）
- [x] 本地仓库镜像已提交发布候选（未 push）
- [ ] 尚未推送 GitHub（沿用用户指示）

## 6. 变更文件清单

- 源码：`src/version.py`、`src/build_site.py`、`src/fundcore/{console_adapter.py,v3_console.py,realtime_engine.py}`、`src/run_multifund_daily.py`、`src/realtime_server.py`
- 前端：`site/app.js`、`site/v3.js`、`site/v3.css`、`site/core/manager.js`
- 测试：新增 `tests/test_release_qa.py`
- 构建：`index.html`、`valuation-console.html`
- 文档：`docs/05_reports/RPT-003...`、`docs/DOCUMENT_REGISTER.md`、`docs/README.md`、`README.md`、`docs/04_operations/OPS-001_文档治理与发布规范.md`

## 7. 遗留与限制（不阻断发布，如实披露）

1. 012920 目标净值日 2027-01-04 的 80%/95% 区间尚未生成在当前 `live_now` 快照中，概览如实显示 `—`，不回显 2026-12-31 的旧区间；待下一交易日快照或 G7 产出后自动显示。
2. 539002 公共样本 n=515（官方 NAV 休市缺口 27 天）、002891 MR2 partial / MR6 未过门槛、012920 MR3 partial 等历史限制与 RPT-001/RPT-002 一致，本轮未伪造补齐。
3. 对外发布页与 GitHub 尚未更新/推送，待用户确认后执行。

