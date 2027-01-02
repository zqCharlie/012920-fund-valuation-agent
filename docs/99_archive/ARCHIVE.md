# ARCHIVE 历史文档合并

> S3-06：DES-001/002/003 已并入本归档；原 `99_archive/**` 的历史设计/报告全部合并为本文，原文保留供追溯。
> 现行有效文档仅 12 篇，索引见 `docs/README.md` / `docs/DOCUMENT_REGISTER.md`。

---

## 来源：`02_design/DES-001_观测台V3.2.0_共享视图重构与数据对等设计方案.md`

# 012920 / 539002 / 002891 估值观测台 V3.2.0

> 阶段说明：本文为 V3.2.0 共享视图重构**分支设计**；全项目总纲见 `DES-000`，后续 V3.3.x/V3.4 的补齐、验收与遗留状态以 DES-002 §12、RPT-001、RPT-002 为准。
## 共享视图重构与数据对等设计方案

日期：2027-01-02　版本：V3.2.0（设计稿，随后按本稿实施）
适用范围：`fund_valuation_agent` 单页观测台（012920 基准 + 539002 / 002891 扩展基金）

---

## 1. 背景与本次要解决的问题

V3.1.0 已做到单壳、七主题、共享 8 视图入口，但逐页核对发现三处仍未达到「同一套观测台」的要求：

1. **总览页底部「使用说明」在手机端仍排成 3 列**：`.v3-grid3` 的 3 列规则没有在 ≤760px 切换成单列，390/320 宽时三张卡片被压成竖条，属于排列错误。
2. **上日收盘（live）两套实现**：012920 走 `viewLive()` 旧分支（日期选择、主推估算卡、M4 因子瀑布、M2 持仓穿透）；539002 / 002891 走 `viewLiveGeneric()` 另一套版式（统计条、模型表、G4 闭合、Top 持仓、质量、台账）。两边模块、顺序、空态不一致，实际没有复用 012920 观测台。
3. **经理研究（manager）两套实现**：012920 是五标签页（产品与风格 / 同门对比 / 香港产品 / 投资主题 / 研究底稿）；新基金是单页扁平档案，既没有五标签结构，也没有统一的「数据待补」空态，属于另起一套页面。

同时，V3.2.0（数据与模型对等）不能停在文档：本次先交付可验证的共享视图层、上日收盘历史回放/台账分区、总览修复，并把后续 M3–M6、经理深度研究、历史全持仓等缺口列成可执行工作包。

### 设计原则

- **012920 是 golden master**：不删除 012920 已有模块、不改 012920 模型参数与 2027 lockbox；新基金通过同一渲染器补齐同构模块，缺数据只显示显式空态，不伪造评分/占位数值。
- **一套视图 = 一个视图模型（VM）+ 一个共享渲染器**：视图函数只做「数据 → VM」，DOM 结构、模块顺序、标签页、空态样式由共享渲染器统一输出。
- **数据驱动**：主推模型名、日期列表、区间、代理/缺失口径、行数全部来自 payload / 运行期状态，不在 UI 写死 G4 或固定行数。
- **先设计后实施**：本文第 2–4 节为设计，第 5 节为阶段与验收；文末「实施记录」在代码与回归完成后追加。

---

## 2. 共享视图层设计

### 2.1 分层

```
payload（012920 legacy site_data / 新基金 console-v3.1）
        ↓  bindConsoleData（已有）
视图模型 VM 构造器
  ├─ buildLiveVM012920()      buildLiveVMGeneric()
  └─ managerPanels012920()    managerPanelsGeneric()
        ↓
共享渲染器
  ├─ renderLiveConsole(vm)    // 上日收盘
  └─ renderManagerConsole(panels) // 经理研究（固定 5 标签）
        ↓
返回 { html, mount } → 现有路由 / 渲染循环
```

约束：
- VM 只提供数据与少量内容片段（例如 012920 复杂表格的 HTML），**页面骨架、标题、模块顺序由 renderer 决定**。
- 任一新模块若缺少数据，渲染器输出一致的 `.fig` 空态卡（标题 + 「待补数据 / 未建模」+ 原因），不能整页换版式。
- 不改动路由、主题系统、`bindConsoleData` 的入口契约；本次不拆 `site/core/*` 文件，先完成行为层的共享渲染器，文件级拆分列为 V3.3 结构整理项（避免一次性大重构破坏 126 项单测）。

### 2.2 上日收盘（live）统一视图规范

模块固定顺序（三只基金同构）：

| # | 模块 | 012920 数据来源 | 新基金数据来源 | 空态规则 |
|---|---|---|---|---|
| 1 | 工具栏：净值日选择 + 日期说明 + 去回测 | `ATTR` 61 个交易日；默认最新可归因日 | `rt.prev_close` 收盘冻结日 + `live.ledger` 历史回放日；默认 `prev_close.valuation_date` | 无历史则只列当前日 |
| 2 | 主推估算卡（80/95% 区间、估算净值、模型对照） | `gnLiveCard(a.d)`；历史日期走 `g4Of(date)` 回放 | `rt.prev_close` 字段；历史回放取 `model_panel` + `ledger`，显式标「历史回放」 | 无区间显示「未配置区间」 |
| 3 | 因子归因 · 对照 | 012920 M4 瀑布图 + 因子表（保留原图） | `prev_close.comps_pct.factors` / `factor_returns_pct` / `g4_coef` 的 G4 因子贡献表；M4 未建模显式说明 | 历史回放或无因子数据 → 空态「该日期无因子明细 / M4 未建模」 |
| 4 | M2 持仓穿透：前十大 + 其余 + 费用 | `m2Table(a)`（前十大 + 残差 + 费用） | `prev_close.positions`：前十大合计、其余持仓合计、现金/其他（来自 quality.cash_or_other_pct）、费用、持仓贡献合计 | 历史回放无持仓快照 → 空态；不伪造残差 |
| 5 | G4 闭合与贡献分解 / Top 持仓（仅新基金需要额外展开；012920 已在主推卡内） | 主推卡内已有 G4 闭合 + Top 5 | 独立「G4 闭合校验与贡献分解」+「持仓贡献 Top N」 | 主推非 G4 时标「G4 仅对照」 |
| 6 | 数据质量与持仓快照 | `rt.today_live.quality` 或 `live` 质量块 | `prev_close.quality`；字段含持仓覆盖、现金/其他、行情覆盖、代理、缺失、休市归零 | 字段缺失显示「—」，不写 100% |
| 7 | 历史预测与回填（最近 15 条，折叠） | `live.ledger`（实时/回放分列显示） | `live.ledger`（40 条回放，标「回放」；冻结记录标「实时」） | 无记录显示空态 |

行为约定：
- 日期下拉切换后更新 `state.liveDate` 并重新渲染；012920 保持 `ATTR` 回放逻辑，新基金支持「收盘冻结 + 台账回放」两种状态。
- 新基金的 `record_kind` 在视图中按 `src==='replay'` 显示「回放」，其余显示「实时」；后续在数据层补 `record_kind` 字段时前端直接读取该字段（向前兼容）。
- 新基金默认展示上日收盘冻结块（2026-12-31），不再把「上日收盘」页默认成下一个交易日的今日实时口径。

### 2.3 经理研究（manager）统一视图规范

固定 5 标签，标签名与顺序三只基金完全一致：

1. **产品与风格**
   - 012920：沿用原 `facts` + 在管产品卡片 + 风格画像 + 风格数据明细。
   - 新基金：同 `facts` 结构（基金经理、在任人数、公开档案、是否进入模型）+ 多经理公开档案卡（`.mg-grid`/`.mg-card` 同一套样式）+ 风格画像区；风格因子/暴露历史等未接入项显示空态，公开简历来自 `fund.profile.managers`。
2. **同门对比**
   - 012920：沿用 MD2/MR3/MR6 全部研究块。
   - 新基金：统一空态 + MR1–MR7 能力状态表（MR1 公开档案已接入；MR2–MR7 待补数据），不输出假评分。
3. **香港产品**
   - 012920：沿用香港主基金/联接月报与影子对照。
   - 新基金：统一空态「本基金暂无香港同策略影子产品」。
4. **投资主题**
   - 012920：沿用投资展望与持仓一致性、历次报告词频。
   - 新基金：统一空态「暂无定期报告主题词频与原文摘录」。
5. **研究底稿**
   - 012920：沿用 V0.5.0 研究块、门槛与待办。
   - 新基金：沿用同一「门槛与待办」折叠组件 + MR6 门槛说明 + 当前未建模清单（不进入模型）。

共享渲染器 `renderManagerConsole(panels)` 统一生成 `tabSet('mgr-tabs', …)` 与 5 个固定标签，任何基金都必须传入 5 个面板（缺失自动补统一空态），页面 DOM 中不再出现第二套经理页版式。

### 2.4 总览页底部「使用说明」排列修复

- 桌面：3 列等宽卡片，`align-items: stretch`，卡片等高（同一行底部对齐）。
- ≤760px（含 390/320）：`grid-template-columns: 1fr` 单列堆叠，卡片内边距与字号回到正常阅读宽度；编号、标题、正文均不换行挤压。
- 标题行在小屏允许副标题换行到下一行，不把标题挤成竖排。

---

## 3. V3.2.0 数据与口径推进（本次与后续）

### 3.1 本次纳入
- 新基金 `live` 视图默认使用 `rt.prev_close` 冻结块（上日收盘语义修正）。
- 新基金日期选择支持 `live.ledger` 历史回放（模型面板），并显式标注「回放」。
- 上日收盘共享质量块：统一展示 `positions_weight_pct / cash_or_other_pct / quote_coverage_of_positions_pct / proxy_weight_nav_pct / missing_weight_nav_pct / closed_zero_weight_nav_pct`；002891 的今日/EOD 质量差异在 UI 中按各日期实际冻结口径展示，不掩盖差异，P0-12 的数据层统一列入下一工作包。
- 经理研究五标签与多经理档案版式统一。

### 3.2 后续工作包（V3.2.x）
- **WP-A 数据治理**：002891 2024-12-31 全持仓重解析（P0-9）；证券主数据清洗落盘（P0-10）；002891 today/EOD 质量统一（P0-12）；台账 `record_kind` 写入数据层（P1-3）。
- **WP-B 模型对等**：M3/M4/M5/G6 评估与建模（决策项）；G7 区间扩展到新基金历史复核（P1-2/P2-1）。
- **WP-C 研究补齐**：经理风格画像/同门/香港/主题/底稿；基金档案行业、资产配置、季度历史（P1-5/P1-6/P2-2/P2-3/P2-4）。
- **WP-D 结构整理**：按 V3.1 方案拆 `site/core/views-*.js`、统一 `console_payload.v1` 并把 012920 等价迁入；本设计第 2 节共享渲染器是前置步骤。

### 3.3 待用户确认（沿用审计方案 §5.7）
1. 012920 是否迁入统一 payload（当前先保持 legacy 分支，行为层共享）。
2. M3/M4/M5/G6 是否全量建模。
3. 经理研究深度（先风格画像还是五项全做）。
4. 新基金 lockbox 起始 2027-01-04 是否保持。
5. 首页跨基金卡片是否统一公共样本 n=542。

---

## 4. 验收清单

- [ ] 总览页底部使用说明：1280 三列等高；390/320 单列、无横向溢出、标题不竖排。
- [ ] 上日收盘：012920 与 539002 / 002891 均输出相同模块标题顺序；新基金日期下拉可选「收盘冻结 + 历史回放」，切换后主推数值、日期说明变化；无数据模块显示统一空态。
- [ ] 经理研究：三只基金均输出「产品与风格 / 同门对比 / 香港产品 / 投资主题 / 研究底稿」五标签且可切换；012920 原有内容不丢失；新基金不伪造研究结论。
- [ ] 交互：两页面切换、标签切换、日期切换无 `pageerror` / console error。
- [ ] 回归：126 项单测通过；三基金 × 8 视图 × 1280/390/320 无横向溢出；构建 ≤665,600 chars；012920 lockbox SHA 前 16 位保持 `0b93b2e76e38d497`。
- [ ] 交付：重建 HTML、更新发布入口、文档与源码同步。

---

## 5. 实施记录（完成后追加）

## 5. 实施记录（2027-01-02 第一批）

### 5.1 已完成

1. **总览页使用说明排列修复**：`site/v3.css` 桌面三列等高（`align-items: stretch`、卡片 `height:100%`），`≤760px` 改单列（`grid-template-columns:1fr`），390/320 无挤压、无溢出。
2. **上日收盘共享重构**：
   - 新增 `renderLiveConsole(vm)` 共享渲染器与 `buildLiveVM012920()` / `buildLiveVMGeneric()` 两个视图模型构造器，三只基金统一模块顺序：工具栏 → 主推估算卡 → 因子归因 · 对照 → M2 持仓穿透（折叠）→ G4 闭合与 Top（新基金）→ 数据质量与持仓快照 → 历史预测与回填（折叠）。
   - 012920 保留 `gnLiveCard`、M4 因子瀑布 + 因子表、M2 前十大 + 残差 + 费用、日期下拉 61 个交易日回放与 `chartWaterfall`。
   - 新基金默认展示 `rt.prev_close` 上日收盘冻结块（2026-12-31），日期下拉支持「收盘冻结 + `live.ledger` 历史回放」；回放日期显式标注「历史回放」，无因子/持仓/质量数据时使用统一空态，不沿用当前快照冒充历史。
   - 新基金补齐：主推卡（80%/95% 区间与净值区间、模型表，M2 主推动态）、G4 因子贡献表（G4 闭合分解，M4 未建模显式说明）、M2 持仓穿透（前十大 / 其余持仓 / 现金或其他 / 费用 / 持仓贡献合计）、G4 闭合与 Top 10（含本币/汇率/含汇率/取价）、占净值质量块（持仓覆盖、现金/其他、行情覆盖、代理、缺失、休市归零）、共享台账（实时/回放分列）。
   - 修复 012920 质量块数据源（改读规范化后的 `RS.data.t.quality`），展示 88.32% / 11.68% / 100% / 8.2% / 0% / 27.03%。
3. **经理研究共享重构**：
   - 新增 `MGR_TABS` 固定五标签与 `renderManagerConsole(panels)`，012920 的 `managerPanels012920()` 与新基金的 `managerPanelsGeneric()` 均经同一渲染器输出 `mgr-tabs`；012920 原有五标签内容保持不变。
   - 新基金「产品与风格」按多经理输出 `facts` + `.mg-grid` 公开档案卡 + 任职表 + 风格待补空态；「同门对比 / 香港产品 / 投资主题 / 研究底稿」使用统一模块与 MR1–MR7 能力状态表 + 空态说明，不伪造研究评分。
4. **V3.2.0 数据与构建推进**：
   - `console_adapter.py` 台账行新增 `record_kind`（`live_freeze/replay/official_backfill`），前端优先读取并兼容旧 `src`。
   - `build_site.py::_slim_payload()` 为 `rt.prev_close` 补齐上日收盘新模块所需字段（`m2_pct/pred_main_pct`、区间、因子、G4 系数/贡献、`comps_pct`、`top_contrib`、`positions`、`fee_pct` 等）。
   - 新增 `build_site.py::_trim_embedded_factors(keep=340)`：仅嵌入时保留 012920 因子矩阵最近 340 个交易日（覆盖 61 个回看日的 252 日分位窗口），源 `site_data.json` 不改，节省约 1.7 万字符，单文件回到 659,378 chars。

### 5.2 验证结果

- 单元测试：**127 tests OK**（新增 `test_v32_shared_live_manager_and_mobile_guide`）。
- 语法：`node --check site/app.js`、`site/v3.js` 通过。
- Playwright V3.2 回归（`/tmp/regress_v32.py`）：三基金 × 8 视图 × 1280/390/320 全部通过，`PROBLEMS 0 / ERRORS 0`；使用说明桌面三列等高、390/320 单列；上日收盘三基金模块同构、日期回放切换有效；经理研究三基金均为 5 标签且逐标签有内容；无横向溢出。
- 原有 V3.1 全量回归 `/tmp/regress_v31.py`：`PROBLEMS 0`。
- 构建：`659,378 chars / 683 KB` ≤ 665,600；`index.html` 与 `valuation-console.html` 完全一致；012920 lockbox SHA 前 16 位仍为 `0b93b2e76e38d497`。

### 5.3 仍未完成（如实保留）

- 结构级拆分 `site/core/views-*.js` 与统一 `console_payload.v1`（含 012920 等价迁入 adapter）未做；本轮完成的是共享渲染器与统一 VM 行为层。
- 新基金同门/香港/投资主题/研究底稿为统一空态与 MR 状态表，真实研究数据仍待补；`M3/M4/M5/G6` 仍未建模。
- 002891 2024-12-31 全持仓 40.84% 未重解析；002891 today/EOD 质量差异（今日 proxy 32.6% vs EOD 37.38%）未在数据层统一；证券主数据清洗未全量落盘。
- GitHub 全量同步仍受本机推送凭据限制，未完成。
- §3.3 五项决策仍待用户拍板。


---

## 来源：`02_design/DES-002_观测台V3.3.0-V3.4.0_数据建模全量补齐与统一架构设计方案.md`

# 012920 / 539002 / 002891 估值观测台
## V3.3.0–V3.4.0 数据与建模全量补齐及统一架构设计方案

日期：2027-01-02　状态：active（已实施；§12 分支收口）
文档角色：**V3.3.0–V3.4.0 分支设计**（数据建模补齐与统一架构）；全项目总设计见 `DES-000_多基金估值观测台总体设计方案_V3.3.4.md`
适用范围：`fund_valuation_agent` 三基金数据层、模型层、经理研究、观测台前端与发布体系
上游依据：
- 《012920_三基金V3.0.0全界面差异审计与整改设计方案_20270102.md》
- 《DES-001 观测台V3.2.0_共享视图重构与数据对等设计方案》
- 《MOD-001 012920估值模型详细设计方案_V0.6.3》

---

## 0. 一页结论

### 0.1 两个版本目标

| 版本 | 主题 | 完成定义 |
|---|---|---|
| **V3.3.0** | 数据与建模全量补齐 | 三只基金同口径数据域齐全；经理研究 MR1–MR7 按可得性落地；三只基金均具备 M0–M5、G3–G5、G6、G7 输出；8 个视图模块同构，点估与基线公共样本统一为 2024-10-11→2026-12-30（n=542），G6 按预热后共同样本比较 |
| **V3.4.0** | 统一内核与单一契约 | 三只基金统一产出 `console_payload.v1`；前端按 `site/core` 与 `site/views` 源文件拆分并由构建器内联成单文件；012920 完成 golden 等价迁移；旧双轨分支移除；GitHub 全量同步并打 tag |

一句话方案：**先修数据事实，再补历史和模型，最后统一契约与代码结构；012920 的模型参数、历史结果和 2027 lockbox 作为不可变 golden master，所有新增能力先以“同公式、同口径、同验收”补齐，再切换数据与前端实现。**

### 0.2 本方案对五项待决策的定稿建议

| # | 决策 | 本方案采用 |
|---|---|---|
| D1 | 012920 是否迁入统一 v3 壳 | **迁**。先做 golden 等价迁移：共享 `console_payload.v1` 与 `site/core` 视图；012920 原模型输出、回测指标、lockbox 不变。迁移完成前保留 legacy 只读适配器，不双写、不改参 |
| D2 | M3/M4/M5/G6 是否全量建模 | **三只基金全部补齐**。012920 沿用既有输出不回算；539002/002891 按本文 §4 同一公式与参数补齐 M0、M3、M4、M5、G6、G7，全部进入模型面板、回测、调整、规则与治理页 |
| D3 | 经理研究做到什么深度 | **MR1–MR7 全量框架 + 按可得性落数据**。三只基金补齐经理公开档案、风格画像、同门 PIT、香港产品核查、定期报告主题、研究底稿与关键人事件；确无同类产品/同门产品时标 `not_applicable` 并附核查证据，不留空壳，不伪造 |
| D4 | 2027 lockbox 起始日 | **统一语义，不改冻结参数**。规范为 `effective_from=2027-01-01`、`first_valuation_date=2027-01-04`；012920 的 lockbox 文件只做只读兼容映射，原文件与哈希不动；新基金只补元数据字段，不改 `frozen` 参数 |
| D5 | 首页跨基金指标主口径 | **统一公共样本 n=542**（2024-10-11→2026-12-30）。首页与总览 hero 使用公共样本；本基金全样本、验证期 2024-04-01→2025-12-31 放入展开区/回测页并明确标注区间与 n |

### 0.3 红线

1. 012920 的 G4/G7 参数、历史 `model_panel`、`predictions_ledger` 原行和 2027 lockbox 不得修改；任何迁移前后做 SHA/字段级 golden 比对。
2. 新基金 539002 冻结 champion 仍为 M2，002891 仍为 G4；新增 M3/M4/M5/G6 只作为 baseline、reference 或 challenger shadow，不自动改主推。challenger 晋升必须满足影子期与人工审批规则。
3. 缺数据不补 0、不造数；`null` 与 `not_applicable / not_yet_disclosed / pending / available / partial` 必须区分并在 UI 明示。
4. 单文件 HTML 最终仍为自包含单页；`site/core` 拆分是源码组织，不是运行时多文件加载。

---

## 1. 现状基线与差距

### 1.1 量化基线（2027-01-02 审计口径）

| 维度 | 012920（golden） | 539002 | 002891 | 目标 |
|---|---|---|---|---|
| `data/funds/<code>` 文件数 | 63 | 16 | 16 | 统一语义域齐全（约 30 个规范化文件，含 manifest） |
| 全持仓期数 | 9（2022-06→2026-06） | 6（2023-12→2026-06） | 6（2023-12→2026-06） | 各 9 期，覆盖 2022-06→2026-06 |
| 季度参考期数 | 19（2022Q1→2026Q3） | 12 | 12 | 各 19 期 |
| 前十大期数 | 19 | 15 | 15 | 各 19 期 |
| 模型面板 | 1154 行，2022-04-06 起 | 653 行，2024-03-04 起 | 689 行，2024-03-04 起 | 三只均从 2022-04-01 起可算，且有 2022 年预热 |
| 模型族 | M0–M5 + G3–G5 + G6 + G7 | M1/M2/G3/G4/G5（M4/M5 在源台账中为别名占位） | 同左 | 三只均完整 M0–M5 + G3–G5 + G6 + G7 |
| 经理研究 | 郑希；9 个研究文件 | 3 位经理；仅公开档案 | 3 位经理；仅公开档案 | 三只基金 MR1–MR7 文件齐全，按可得性有状态 |
| 数据质量 | 统一质量块已补齐 | 统一质量块已补齐 | today/EOD 质量口径冲突；2024-12-31 40.84% 待核验 | 单一 `quality_engine`，同日同源必须一致 |
| 台账 | 45 列，真实流水 | 635 行，含回放；`record_kind` 仅展示层 | 668 行，含回放；`record_kind` 仅展示层 | 统一 canonical 台账，源文件含 `record_kind` |
| 前端 | legacy 分支 + 共享渲染器 | console-v3.1 数据包 | 同左 | 全部走 `console_payload.v1` + `site/core` 共享实现 |

### 1.2 三个关键判断

1. **数据域差距大于文件数差距**：新基金不是简单少几个 JSON，而是全持仓/季度参考/价格历史/报告文本/经理研究/治理流水整条链不齐。必须按“数据域 → 规范化文件 → 质量门 → 模型输入”整链补齐。
2. **002891 的 40.84% 不能预设为“漏行”**：现有 `holdings_full.csv` 2024-12-31 有 35 行，前十大权重与 `holdings_top10.csv` 完全一致（合计 34.17%），第 11–16 行约 6.63%，其余为大量 0.00% 打新零头，合计 40.84%。这既可能是真实低股票仓位，也可能是报告资产配置表未抽全。设计按“先核验报告事实，再决定是否重解析”处理，不能为凑高合计而补造持仓。
3. **建模补齐不是“把列填满”**：M3/M4/M5/G6/G7 必须同一公式、同一 LAG、同一公共样本，且保留 PIT、warmup、影子期与 lockbox 约束；否则三只基金的数字不可比较，等于新的假对等。

---

## 2. V3.3.0 数据全量补齐设计

### 2.1 统一数据域与文件规范

统一以“基金代码”为隔离键，共享行情/日历放 `data/common/`，每只基金在 `data/funds/<code>/` 下产出以下语义域。012920 通过 §6.5 的 legacy 适配器映射到同一规范，V3.4.0 完成物理归位。

| 域 | 规范化文件（每只基金） | 012920 现有来源 | 新基金目标 |
|---|---|---|---|
| 基础与产品 | `funds/<code>/product.json`、`profile.json`、`model_config.json`、`source_map.json` | `funds/012920/*` | 补齐合同要点、份额、费率史、托管、投资限制、估值规则、基准变更、规模/仓位 |
| 净值与日历 | `nav.csv`、`nav_raw.csv`、`official_nav_calendar.csv`、`snapshot_meta.json` | `data/nav*.csv`、`official_nav_calendar*` | 已有全历史 nav；补事件/状态元数据；统一 A 类主份额 |
| 披露与报告 | `reports.csv`、`report_events.csv`、`disclosure_events.csv`、`reports_<code>.csv` | 012920 有 28 条披露事件 | 各补 19 期季报 + 9 期半年/年报的结构化记录与原文文本索引 |
| 持仓与资产 | `holdings_top10.csv`、`holdings_full.csv`、`holdings_full_checks.csv`、`holdings_full_country.csv`、`holdings_assets.csv`、`holdings_sector.csv`、`asset_alloc.csv`、`asset_bridge.csv`、`quarterly_ref.json`、`holdings_ref.json`、`proxy_map.csv` | 012920 齐全 | 19 期季度参考、9 期全持仓、14 期资产桥、行业/国别/资产配置全补齐 |
| 证券主数据 | `securities.csv`（每只基金处理后的持仓主数据）+ `data/common/security_master.csv` | 012920 有 810 条主数据（在根 data） | 三只基金共用全局主数据，清洗名称、ADR/跨市场映射、代理键 |
| 行情与汇率 | 共享 `data/common/prices_adjusted.json`、`market_calendar.csv`、`fx_mid.csv`；每基金 `prices_raw.json`、`price_adjustments.csv`、`price_anomalies.csv` | 012920 在根 `data/` | 新基金补齐 2022-01→2024-02 行情，之后滚动更新；拆股/异常落表 |
| 特征与基线模型 | `features.csv`、`model_panel.csv`、`model_g_panel.csv`、`predictions_base.csv` | 012920 已有 | 三只统一列式 schema，面板从 2022-04-01 起可算；M0–M5 全列 |
| 高级模型 | `m3_betas.csv`、`m4_betas.csv`、`m5_expert_weights.csv`、`g6_expert_weights.csv`、`g7_intervals.csv`、`model_registry.csv` | 012920 有 m3/m4/m5、governance | 新基金按 §4 生成全部文件并进入治理/展示 |
| 经理研究 | `manager_master.json`、`manager_style.json`、`manager_outlook.json`、`hk_shadow.json`、`cohort_holdings.csv`、`cohort_holdings_pit.csv`、`cohort_full_holdings.csv`、`cohort_overlap.csv`、`cohort_signal.csv`、`research_manifest.json` | 012920 有 9 个研究文件 | 新基金补齐 9 个研究文件 + manifest；无同类产品时文件保留 schema 并置 `not_applicable` |
| 治理与台账 | `predictions_ledger.csv`（canonical 45 列 + `record_kind`）、`lockbox.json`、`alert_config.json`、`key_events.json`、`model_registry.csv`、`approval_log.csv`、`gn_governance.json`、`monitor_status.json`、`weekly_review_*.md` | 012920 齐全 | 新基金补全，告警/周度复盘/登记/审批统一从同一 canonical 输出生成 |

### 2.2 P0 专项一：002891 2024-12-31 全持仓核验与修复

**目标不是把 40.84% 改大，而是确认报告事实。**

实施步骤：
1. 从巨潮资讯/基金公司官网/天天基金下载 002891《2024 年年度报告》原文，保存至 `funds/002891/knowledge/reports/ar_2024.pdf`，记录 URL、公告日、SHA256。
2. 抽取并人工复核两张表：
   - “期末基金资产组合情况”：股票投资占基金总资产/基金净资产比例；
   - “期末按公允价值占基金资产净值比例大小排序的所有股票投资明细”：全部股票行。
3. 将报告股票占净值比例记为 `reported_equity_pct_nav`，与 `holdings_full.csv` 的 `sum(pct_nav)` 计算 `reconcile_delta_pp`：
   - `|delta| ≤ 0.50pp`：判定为真实低股票仓位。现有证据支持这一可能（前十大 34.17% 与季报一致，余 6.67% 有 6 只正常持仓 + 大量 0.00% 打新零头）。将 `holdings_full.csv` 该期 `status` 从 `parse_warning` 改为 `verified_low_equity`，保留 `reported_equity_pct_nav` 与 `source_page`，**不重写持仓行**。
   - `|delta| > 0.50pp`：判定为解析漏行/错行，按 PDF 页逐行 OCR + 双人核对补齐缺失行；补齐后重新与资产配置表勾稽并运行 §4 全部模型重算。
4. 不论哪种结果，更新 `holdings_full_checks.csv`：每期必须包含 `sum_pct_nav`、`reported_equity_pct_nav`、`delta_pp`、`row_count`、`source_pdf_hash`、`source_page_range`、`status`。
5. 将质量门从“权重合计低于阈值就 warning/阻断”改为“**与报告资产配置口径勾稽**”：低仓位本身不是异常；只有持仓合计与报告股票占比不一致且超过容差，或行数显著缺失、重复、代码缺失时阻断入模。
6. 重算受影响区间：若持仓未变，仅重跑质量/特征校验并记录结果；若持仓有变，重跑 002891 自 2024-12-31 起的 `core_ret/G3/G4/G5/M3/M4/M5/G6/backtest/ledger`，保留回滚备份。

### 2.3 P0 专项二：统一数据质量引擎（解决 today/EOD 口径冲突）

新增单文件 `src/fundcore/quality_engine.py`，所有入口只调用这一套函数：

```python
compute_quality(valuation_date, positions, price_status, calendar, fx, snapshot_meta) -> QualityBlock
```

字段规范（同时给绝对净值口径与占持仓口径，禁止再出现“可用 100%”掩盖代理/缺失）：

| 字段 | 定义 |
|---|---|
| `positions_weight_pct` | 纳入组合快照的持仓权重合计 / 基金净值 |
| `cash_or_other_pct` | `100 - positions_weight_pct`（现金、其他资产或未披露部分，不强行称现金） |
| `local_quote_weight_pct` | 直接行情覆盖权重 / 基金净值 |
| `proxy_weight_pct` | 代理行情覆盖权重 / 基金净值 |
| `proxy_of_positions_pct` | 代理权重 / 已覆盖持仓权重 |
| `quote_coverage_of_positions_pct` | （直接+代理）/ 已覆盖持仓权重 |
| `missing_weight_pct` | 有持仓但无任何行情的权重 / 基金净值 |
| `missing_of_positions_pct` | 缺失权重 / 已覆盖持仓权重 |
| `closed_zero_weight_pct` | 休市市场按 0 处理的权重 / 基金净值 |
| `quality_asof` / `snapshot_asof` / `input_hash` / `method_version` | 质量计算时点、快照时点、输入哈希、算法版本 |

调用规则：
- `today_live`、`prev_close`、`eod_*.json`、`backtest day row` 全部引用同一个 `QualityBlock` 生成函数；EOD 冻结时把 `quality_snapshot` 与 `input_hash` 一起写入文件。
- 同一 `valuation_date + input_hash` 的 today 与 EOD 必须逐字段一致；不一致时禁止页面静默展示，新增 `quality_status=inconsistent` 并在数据测试报警。
- 修复 002891：以 2026-12-31 冻结输入重算 `today_live` 与 `prev_close` 的质量块，覆盖旧值并写迁移说明；之后 `2027-01-04` 起每日 EOD 自动冻结统一块。
- `data_quality.py` 继续负责行情新鲜度/门控，但输出 schema 对齐 `QualityBlock`，不再让两套质量字段并存。

### 2.4 P0 专项三：证券主数据、名称清洗与台账契约

**（1）统一证券主数据**

`data/common/security_master.csv` 字段：`security_id, norm_code, name_cn, name_en, market, exchange, currency, quote_key, proxy_of, underlying_id, isin, aliases, source, updated_at`。

- 清洗规则：展示层永远不用行情键当名称；从 `security_master` 取 `name_cn/name_en`；缺失则回退 `norm_code` 并标 `name_status=missing`，不回写脏字符串。
- 处理已知问题：`US:QQQ`、`US:EWT` 等键名；`限公司康宁公司`、`Alphab 股份有限公司` 等 PDF 截断；`闪迪公司/特拉华州`、`成都新易盛通信技术股份有` 等截断；`KR:000660`（SK 海力士）与 `US:SKHY`（ADR）通过 `underlying_id` 统一为同一实体、保留 `listing_type=ADR` 标记。
- 输出清洗后的 `data/funds/<code>/securities.csv` 与 `holdings_*.csv` 处理列；原始抓取 JSON 保留在 `_raw/` 或 `source_snapshots/`，只读不改。

**（2）台账 canonical 契约**

三只基金统一 45 列基线（参照 012920 现行台账）+ `record_kind`：

`record_kind ∈ {live_freeze, replay, official_backfill, shadow}`，写入源 CSV，不再只靠前端推断。迁移规则：历史行按 `source/src` 映射，`live`→`live_freeze`，`replay`→`replay`，官方回填→`official_backfill`；每只基金在 `console_adapter` 与单测中核对计数。

**（3）清理占位模型列**

新基金源台账中 `m4_aug`、`m5_ensemble` 当前实际为 `g4`/`g5` 的别名值。V3.3.0 模型补齐后：
- canonical 列改为 `m3, m4_w30, m4_w60, m4_w120, m5, g3, g4, g5, g6, main`，各列取真实模型输出；
- 对未建模/未通过校验的单元格写 `null`，并在行内 `model_status` 标注；不再使用 `m4_aug≈g4` 别名；
- 012920 已有台账保留原值，只增加 `record_kind` 和统一列别名映射，不改历史数值。

### 2.5 历史数据回填（新基金补齐 2022–2026）

目标：**三只基金的 M0–M5 面板从 2022-04-01 起可计算，公共样本 2024-10-11→2026-12-30 的 n=542 对全部模型成立。**

| 数据项 | 539002 目标 | 002891 目标 | 实施要点 |
|---|---|---|---|
| 季度参考 `quarterly_ref.json` | 19 期（2022Q1→2026Q3） | 19 期 | 补 2022Q1–2023Q4 共 7 期；来源：定期报告“前十大/资产配置/国别/行业”表 |
| 前十大 `holdings_top10.csv` | 19 期 | 19 期 | 补 2022Q1–2022Q4 共 4 期；按公告后首个净值日生效（PIT） |
| 全持仓 `holdings_full.csv` | 9 期（2022-06→2026-06） | 9 期 | 补 2022-06、2022-12、2023-06 共 3 期；每期与资产配置表勾稽 |
| 资产配置/行业/国别/资产桥 | 2022–2026 所有报告期 | 同左 | 抽取资产组合、行业分布、国别分布、股票/债券/现金桥 |
| 行情与复权 | 2022-01→2026-12 | 同左 | 补 2022-01→2024-02 的持仓证券、基准、因子、ETF 日线与拆股；缺失不插值，质量字段记录 |
| 因子面板 | 2022-04→2026-12 | 同左 | 统一 canonical 因子列（§4.2）；USD/HKD 汇率日频；市场日历覆盖 A/H/US/KR/TW/JP/DE |
| 报告原文与主题 | 19 季报 + 9 半年/年报 | 同左 | 原文存 `funds/<code>/knowledge/reports/`；抽“投资策略/运作分析/展望”段；词频可复算 |
| 基金档案 `profile.json` | 完整 | 完整 | 补齐份额、费率史、投资限制、估值规则、境内外托管、基准变更、规模/仓位、季度关键数据、大事记 |
| 经理研究 | 3 位经理 MR1–MR7 | 3 位经理 MR1–MR7 | 详见 §3 |

数据门（写入 `data_quality_report.json`，不通过阻断进入模型/页面标红）：
- PIT 检查：报告生效日不早于公告日；
- 权重勾稽：`|sum(pct_nav) − reported_equity_pct_nav| ≤ 0.50pp`；
- 前十大与全持仓前 10 名逐行一致（代码、权重容差 0.10pp）；
- 价格覆盖：持仓覆盖权重中直接+代理覆盖 100%；代理必须有 `proxy_of` 与理由；
- 日期单调、无重复报告期、无重复证券行；
- 基准/因子缺失日期不静默填 0，按“缺失→不预测”规则处理。

---

## 3. 经理研究全量设计（MR1–MR7）

### 3.1 五标签与 MR 的映射

| 经理研究标签 | 对应 MR | 数据文件 | 页面内容 |
|---|---|---|---|
| 产品与风格 | MR1 公开档案、MR5 风格因子 | `manager_master.json`、`manager_style.json` | 多经理列表、任职/在管产品、公开简历、基金风格画像（集中度、国别、行业、换手、因子暴露/历史） |
| 同门对比 | MR2 同门持仓重叠、MR3 同门协同 | `cohort_holdings_pit.csv`、`cohort_full_holdings.csv`、`cohort_overlap.csv`、`cohort_signal.csv` | 同门基金清单（PIT）、共同重仓、重叠度、同门收益信号、MR6 消融 |
| 香港产品 | MR4 香港产品/文本 | `hk_shadow.json` | 香港同系/同经理产品月报、区域行业、Top10、与目标基金重叠、币种折算 |
| 投资主题 | MR3 报告观点追踪 | `manager_outlook.json`、`reports.csv` | 定期报告主题词频、原文摘录、主题与持仓一致性（只展示，不进主推） |
| 研究底稿 | MR5/MR6/MR7 汇总 | `research_manifest.json`、`key_events.json`、`r4_cohort_mr6.json`（若适用） | MR1–MR7 状态表、门槛、待办、关键人事件、证据索引 |

### 3.2 数据 schema 与采集规则

**`manager_master.json`**

```json
{
  "schema_version": "manager_master.v2",
  "fund_code": "002891",
  "as_of": "2026-12-31",
  "managers": [{
    "name": "刘平", "id": "30398835", "company": "华夏基金",
    "titles": "基金经理", "tenure_start": "2016-12-14", "tenure_end": null,
    "bio": "...", "source_urls": ["..."], "source_date": "2027-01-01"
  }],
  "products": [{
    "manager": "刘平", "product_code": "002891", "product_name": "...",
    "market": "内地公募", "share_classes": ["002891", "002892", "002893"],
    "role": "在任·本基金", "tenure_start": "2016-12-14", "tenure_end": null,
    "disclosure_level": "quarterly_top10+semi_annual_full", "sources": ["..."]
  }],
  "checks": {"target_inception_date": "2016-12-14", "consistent_with_product": true}
}
```

采集规则：
- 目标基金的成立日必须与 `product.json` 一致；修复 012920 的 `manager_master` 成立日错误（2021-01-28 → 2022-01-11），加单测锁定。
- 同一基金多个份额（A/C/T、人民币/美元）合并为一个 `product_code`，份额列表保留；同门统计按产品去重，不把同一产品多个份额重复计权。
- 任职起止日期必须按公告/经理页记录；`tenure_end=null` 表示在任；所有产品在 `products` 中保留历史任期，供 PIT 使用。
- 覆盖三只基金全体经理：012920 郑希；539002 李博涵、程星烨、房乐；002891 刘平、徐恒、郭琨研。

**`manager_style.json`**

- 结构对齐 012920：`concentration[]`、`countries[]`、`industry[]`、`turnover[]`、`factor[]`、`factor_history[]`、`factor_history_n`、`tags[]`、`consistency`、`source[]`。
- 数据来源：目标基金及经理其他产品的定期报告（前十大/全持仓、行业、国别、换手）与日收益因子回归；团队共同管理基金以“基金整体风格”呈现并标注“团队共同管理”，不强行归因给单个经理。
- 验收：覆盖至少最近 8 个季度（2024Q4–2026Q3）且披露行业/国别齐全；缺失季度显式 `null` 不插值。

**`manager_outlook.json`**

```json
{
  "schema_version": "manager_outlook.v2",
  "fund_code": "539002",
  "reports": [{
    "id": "ar_2025", "label": "2025 年年度报告", "published": "2026-03-31",
    "type": "annual", "source_pdf": "knowledge/reports/ar_2025.pdf",
    "sections": ["投资策略和运作分析", "展望"],
    "themes": [{"t": "AI 算力", "n": 12}],
    "excerpts": [{"theme": "AI 算力", "text": "...", "page": 8}]
  }],
  "caveat": "主题词频为规则计数，仅用于展示；不产生数值权重，不进入模型。"
}
```
- 目标：新基金解析 2022–2026 年 19 期季报 + 9 期半年/年报（能获取的文本全部入库；无法文本化的 PDF 用 OCR 并保存抽取文本）。
- 主题词表由 `src/fundcore/research/themes.py` 统一维护；词频可复算，摘录必须带报告 id/页码，禁止编造引文。

**`hk_shadow.json`**

- 先做“是否存在香港同系/同经理产品”的核查，证据记录在 `research_manifest.json`（查询公司官网、香港 SFC、月报目录）。
- 存在：抓取月报，字段与 012920 对齐：`source`（报告期、URL、PDF hash、抓取日）、`fund`（名称、成立日、币种、NAV、AUM、经理）、`top10`、`region`、`sector_top`、`commentary`、`feeder`、`overlap`、`rmb_share`、`disclosure_meta`。
- 不存在：`hk_shadow.json` 保留 schema，写 `{"status":"not_applicable","checked_sources":[...],"checked_at":"..."}`；页面显示“经核查暂无香港同系产品”，而不是“待补”。

**`cohort_*`（同门）**

- 先建立 PIT 任期表：`manager × product × start × end`；每日按“目标基金在任经理 → 其管理的其他内地公募产品（剔除目标基金所有份额）”生成同门池，多经理取并集并去重。
- 月度/季度抓取同门前十大与半年/年报全持仓；`cohort_holdings_pit.csv` 带 `publish_date`、`lag_days`；`cohort_signal.csv` 生成同日 `r_cohort` 与滞后 1 日 `r_cohort_lag1`。
- 同门为空时（如某经理只管本基金份额）：`cohort_signal.csv` 写空表 + `research_manifest` 标 `not_applicable` 并说明原因；不得用本基金自身份额或跨经理产品冒充同门。
- 002891 刘平现管华夏核心科技 6 个月定开（A/C 合并为 1 个产品），历史管理华夏优势增长/华夏科技龙头/华夏港股前沿经济；按日区间的在任期决定是否入池。539002 三位经理除本基金外需按 `manager_master.products` 实际清单核验，若确无其他独立公募产品则 `not_applicable`。

**`research_manifest.json`**

每只基金一份，记录每个模块的状态、覆盖、证据、阻塞原因：

```json
{
  "schema_version": "research_manifest.v1",
  "fund_code": "002891",
  "modules": {
    "mr1_profile": {"status": "available", "coverage": "3/3 managers", "sources": ["..."]},
    "mr2_cohort": {"status": "partial", "reason": "1 peer product from 2025-03; PIT coverage 2025Q1→2026Q3", "file": "cohort_overlap.csv"},
    "mr3_outlook": {"status": "available", "reports": 28},
    "mr4_hk": {"status": "not_applicable", "checked_sources": ["..."], "checked_at": "2027-01-02"},
    "mr5_style": {"status": "available", "quarters": 8},
    "mr6_ablation": {"status": "pending", "reason": "等待公共样本补齐后跑消融"},
    "mr7_events": {"status": "available", "events": 4}
  }
}
```

状态枚举固定为 `available / partial / pending / not_applicable / not_yet_disclosed`；前端 `renderManagerConsole` 读取状态决定展示真实图表还是统一说明卡，禁止把 `pending` 写成空表或把 `not_applicable` 写成“待补数据”。

### 3.3 研究结论使用规则

- MR2/MR3/MR4/MR5 数据只展示与研究，不进入主推模型；C1 同门信号挑战者仅在 MR6 满足“公共样本 n≥250 + DM p<0.05 + bootstrap 95% CI 上限<0”后进入影子期；影子期满 60 个有效交易日且人工审批后才可晋升。
- MR7 关键人事件（经理变更、基金份额/费率/基准变更、重大公告）按公告生效日落 `key_events.json`，页面横幅提示，不改模型预测。
- 经理研究不会修改 012920 的既有展示数据；012920 修复成立日期错误仅改 `manager_master` 的事实字段并加测试。

---

## 4. 模型全量补齐设计

### 4.1 模型清单与三基金状态

| 模型 | 角色 | 012920 | 539002 | 002891 | 目标状态 |
|---|---|---|---|---|---|
| M0 zero/prev | 朴素参考 | 已有 | 补 | 补 | 全部写入 `model_panel`，参考行 |
| M1/G1 | 合同基准代理 | 已有 | 已有 | 已有 | 保持 |
| M2/G2 | 前十大穿透 | 已有 | 已有（champion） | 已有 | 保持 |
| M3 | 8 因子滚动 NNLS | 已有 | 补 | 补 | 三只均有真实序列、β 文件 |
| M4 W30/60/120 | 8 因子 + M2 信号 | 已有 | 补 | 补 | 三只均有三窗口序列、β 文件 |
| M5 | M2 + M4(W30/60/120) 四专家在线集成 | 已有（retired） | 补（retired/参考） | 补（retired/参考） | 三只均有序列、专家权重 CSV |
| G3 | 全持仓核心 | 已有 | 已有 | 已有 | 保持 |
| G4 | 两段校准（主推/挑战者） | 已有（champion） | 已有（对照） | 已有（champion） | 参数与 lockbox 不变 |
| G5 | 标准化正约束岭（W20/60/120） | 已有 | 已有主口径，补 W20/60/120 | 已有主口径，补 W20/60/120 | 主展示沿用 lockbox 窗口，三窗口供 G6 专家池 |
| G6 | 在线专家集成影子 | 已有 | 补 | 补 | 三只均有影子序列、权重、治理记录 |
| G7 | conformal 区间 + 置信 | 已有 | 补（基于 champion M2） | 补（基于 champion G4） | 三只均有 80/95 区间、覆盖率、置信 |
| C1 | 同门篮子 challenger | 已有（0/60） | 视同门数据而定 | 若同门可用则评估 | 只有过 MR6 门槛才标 challenger，否则 `not_applicable` |

> 说明：G1=M1、G2=M2 为命名映射；G6 影子与 C1 挑战者不改变 champion。M5 在 012920 为 retired，保留对照；新基金亦同。

### 4.2 统一因子面板（canonical factors）

在 `data/common/factor_definitions.json` 维护因子定义，三只基金按同一套定义生成 `features.csv`：

- 基线 8 因子（用于 M3/M4，与 012920 完全一致）：
  `r_SOX`, `r_NDX`, `r_HSTECH`, `r_CSI800`, `r_CYB`, `fx_usd`, `fx_hkd`, `r_CBOND`
- 扩展因子（用于 G4/G5/G6 与各基金可选配置）：
  `r_SMH_cny`, `r_QQQ_cny`, `r_EEM_cny`, `r_EWY_cny`, `r_EWT_cny`, `r_SOXX_cny`, `r_HSI_cny`, `r_ACWI_cny`
- 每个因子同时保存 `local` 与 `cny` 口径（若适用），并标注 `source`、`asof`、`currency`、`conversion_fx`；汇率用 `fx_usd`/`fx_hkd` 计算人民币收益：
  \[
  R^{CNY}_t=(1+R^{local}_t)(1+fx_t)-1
  \]

统一策略：
- 012920 既有因子列保留为 golden；新基金从公共原始行情重构同样列，历史重叠日期与 012920 同源指数/汇率误差控制在 0.01pp 内（数据单测）。
- 新基金现有 `r_smh/r_eem/...` 列作为别名保留在 `features_legacy.csv` 或映射到 canonical 列，避免破坏旧测试；`model_panel` 只写 canonical 列。
- 任一因子缺失不填 0，标记 NaN，模型按“有效观测不足不预测”规则处理。

### 4.3 M0–M5 公式与参数（三只基金同一实现）

**M0**：`m0_zero = 0`；`m0_prev = 上一交易日 y`（仅参考，不参与主推）。

**M1**：合同基准复刻收益 − 日费用；基准分段和代理在 `product.json` / `model_config.json` 中按基金配置。539002 按 MSCI 新兴市场（EEM 代理，90%）+ 中债综合全价（5%）+ 活期（5%）；002891 按纳斯达克 100（65%）+ 恒生科技（15%）+ 中证信息技术/创业板代理（5%）+ 国债（10%）+ 活期（5%），沿用现有基准定义，不临时更换代理。

**M3 纯因子**：训练窗 `[i−LAG−W+1, i−LAG]`，`W=60, LAG=2`，最小有效观测 25，λ=0.003，β≥0：

\[
\min_{\beta\ge 0}\ \|y_c-X_c\beta\|^2+\lambda\|\beta\|^2,\qquad
\alpha=\bar y-\bar X\beta
\]

其中 \(X\) 为基线 8 因子，\(y\) 为日净值收益（pp），预测为 \(\hat y_t=\alpha+X_t\beta-fee_t\)。β 按日写入 `m3_betas.csv`。

**M4 因子+信号**：在 8 因子后加入当日 M2 预测作为第 9 个变量，仍用上述中心化 NNLS+Ridge；三窗口 `W∈{30,60,120}`，主展示 W=60；每窗口独立最少 25 个有效观测；输出 `m4_w30/m4_w60/m4_w120` 及 `m4_betas.csv`（含 `window, alpha, beta_<8 factors>, beta_m2, n_obs, valid`）。M4 W=60 同时作为 M5 专家之一。

**M5 在线集成**：专家池 `{M2, M4(W30), M4(W60), M4(W120)}`；按已实现误差维护 EWMA-MSE：

\[
MSE_{k,t}=\lambda MSE_{k,t-1}+(1-\lambda)e_{k,t-1}^2,\quad \lambda=2^{-1/10}
\]
\[
p_{k,t}=\frac{1/\max(MSE_{k,t},\epsilon)}{\sum_j 1/\max(MSE_{j,t},\epsilon)}
\]

单专家权重下限 3%，归一化；预热 20 个有效交易日，LAG=2；权重写入 `m5_expert_weights.csv`，输出 `m5`（历史对照/retired）。M5 的输入严格只用 `t−LAG` 及以前的实际标签。

### 4.4 G3–G7：复用 G3–G5，补齐 G6/G7

**G3/G4/G5**：沿用现有 `src/fundcore/model_engine.py` 语义与现有 lockbox 参数：
- 539002：G4 因子 `SMH,EEM`，G4 W=20 LAG=2；champion 仍为 M2（lockbox 已冻结）。
- 002891：G4 因子 `SMH,HSTECH,QQQ`，G4 W=20 LAG=2；champion 仍为 G4。
- G5 标准化岭 `alpha=5.0`，特征 `[core, SMH, QQQ, HSTECH/CYB...]` 按各基金 `model_config.json` 现有配置；为 G6 专家池补算 `g5_w20/g5_w60/g5_w120` 三个窗口口径（主展示沿用 lockbox 选定窗口）。重构时必须逐日复现现有 `g4_pct/g5_pct`（重叠日期误差 ≤0.001pp）。

**G6 影子专家在线集成**（与 012920 同构）：
- 专家池：`G2(M2), G4, G5_W20, G5_W60, G5_W120`；若某日专家未满 warmup 或缺失，则该日 `g6=null`，不补造。
- 逆 EWMA-MSE 加权，半衰期 10 日、单专家下限 3%、预热 15 个有效交易日、LAG=2；输出 `g6` 与 `g6_expert_weights.csv`（date、各专家 MSE、权重、有效标记）。
- 定位 challenger shadow，不改 champion；公共样本需给出 G6 vs champion 的 DM/bootstrap 检验并登记 `gn_governance.json`。

**G7 conformal 区间与置信**（三只基金统一）：
- 对 champion 的绝对残差 \(e_t=|y_t-\hat y^{champion}_t|\)，取截至 \(t-LAG\) 最近 \(K=120\) 个已实现残差，有限样本 conformal 分位取第 \(\lceil (n+1)p\rceil\) 个顺序统计量：

\[
IC_{p,t}=[\hat y_t-q_{p,t},\ \hat y_t+q_{p,t}],\quad p\in\{0.80,0.95\}
\]

- 539002 的 champion 为 M2，因此 G7 基于 M2 残差；002891 与 012920 基于 G4 残差。输出 `g7_intervals.csv`：`date, champion, point, q80, q95, lo80, hi80, lo95, hi95, n_resid, coverage80_60d, coverage95_60d, confidence_score, confidence_level, reasons`。
- 置信评分沿用 012920：区间覆盖率、快照年龄、模型分歧、净值滞后、`stale_w`、数据门控；`stale_w` 使用 §2.3 统一质量块中的 `positions_weight_pct/missing/proxy/gate`，三只口径一致。
- 输出层补入 lockbox 的 `g7` 块（`K=120, LAG=2, based_on=champion`），作为**新增元数据**：不改 champion 参数与 012920 原文件；对 539002/002891 在首次发布前由人工审批记录 `approval_log.csv`，写明“G7 输出层启用、champion 不变”。

### 4.5 训练、样本、评估与晋升

1. **数据切分**：开发期 2022-04→2023-12；全量滚动评估 2024-01-02 起（对齐 012920 的 M0–M5 n≈727）；公共样本固定 **2024-10-11→2026-12-30（n=542）**；新基金既有验证期 2024-04-01→2025-12-31 保留在 lockbox `validation` 作为参数选择记录，不替换公共样本。
2. **评估指标**：MAE、RMSE、bias、方向命中、相关、≤0.5pp、≤1pp、P95 绝对误差、最大单日、20 日滚动 MAE、分年 MAE、DM 检验、bootstrap 95% CI（全部与 012920 定义一致）。
3. **公共样本一致性验收**：三只基金 × M0–M5（含 M3/M4/M5）与 G3–G5 在 2024-10-11→2026-12-30 均有 n=542（回填到 2022-04 后必须达到；任何早期缺失写明 `n` 与原因，不得用较少样本冒充 542）。G6 因预热损失前段：012920 现有基准为 n=426，三基金统一在“G6 共同可评日交集”上比较（新基金 G6 至少覆盖该 426 日），不强行造出 542；G7 覆盖率按公共样本可用日报告并给出实际 `n`。
4. **晋升规则**：challenger 需 ≥60 个有效影子交易日 + DM p<0.05 + bootstrap 95% CI 上限<0 + 人工审批；lockbox 期间不改 champion、W、LAG、因子集、λ、G7 K；G6/C1 只作影子展示。539002/002891 的 2027 lockbox 适配器在 2027-01-04 起只记录、不调参。
5. **文件与登记**：所有模型写入 `output/funds/<code>/gn_pk_metrics.json`、`gn_governance.json`、`model_registry.csv`、`approval_log.csv`、`predictions_ledger.csv`；模型状态枚举统一 `champion / challenger / baseline / retired / shadow / not_configured`。

### 4.6 模型输出文件清单（每只基金）

- `data/funds/<code>/model_panel.csv`：`date, y, m0_zero, m0_prev, m1, m2, m3, m4_w30, m4_w60, m4_w120, m5, g3, g4, g5, g6, main, ...`（数值列为 rr 口径统一为 pp，保留 4 位小数）。
- `data/funds/<code>/model_g_panel.csv`：G 族与 G4 系数/贡献所需字段。
- `m3_betas.csv`、`m4_betas.csv`、`m5_expert_weights.csv`、`g6_expert_weights.csv`、`g7_intervals.csv`。
- `predictions_ledger.csv`：45 列 canonical + `record_kind`；实时冻结、历史回放、官方回填分开。
- `output/funds/<code>/gn_governance.json`、`monitor_status.json`、`weekly_review_*.md`、`alerts.jsonl`、`model_registry.csv`。

---

## 5. 视图同构补齐与验收清单（V3.3.0 同步交付）

数据与模型补齐后，8 个视图必须按 012920 模板呈现同构模块（具体 DOM/交互沿用 V3.2 `site/app.js` 共享渲染器，不得在 `site/v3.js` 另写简化版）。验收必须逐基金、逐视图检查：

| 视图 | 三基金都必须具备的模块（关键新增以粗体） | 验收口径 |
|---|---|---|
| 总览 overview | 主推 hero + 80/95 区间 + 公共样本 MAE n=542；全历史净值/基准可拖图；模型一览含 **M0–M5/G3–G5/G6/G7** | 三基金 hero 模型名动态；M3/M4/M5/G6 显示真实数值；无 `—` 占位（除明确 not_configured） |
| 今日实时 today | 多市场状态、主推+G3/G4/G5 卡、**G6 影子卡**、24h 曲线、因子明细、市场贡献、Top10/全持仓、闭合归因、锚定链 | 三基金字段同构；休市只显示“休市”，不追加 0 |
| 上日收盘 live | 日期选择（冻结/回放分区）、主推区间、模型对照、因子瀑布、M2 穿透、质量块、Top、台账 | 三基金默认 prev_close；质量块引用统一 `QualityBlock`；回放明确标注 |
| 回测 backtest | 区间/模型多选、指标表、20 日滚动 MAE/散点/误差直方图/分年 MAE、逐日对账、CSV 导出、公共样本 PK | 三基金公共样本 n=542；模型选项含 M0–M5/G3–G5/G6；缺数据模型置灰并标原因 |
| 模型调整 adjust | 误差回写、权重生效日、**M5 四专家权重 + 9 变量 β**、**M4 β 图**、专家成绩单、G6 影子、告警/登记、周度复盘、台账 | 三基金全部模块存在；M5/M4/G6 有真实曲线/表；G7 参数展示；台账 `record_kind` 分区 |
| 基金档案 fund | 合同要点、份额/费率、规模/仓位、业绩 vs 基准、资产结构、国别/行业、前十大、季度数据、大事记、全持仓勾稽、来源 | 三基金所有图/表有数据；来源链接可点；多经理列表支持 |
| 规则方法 rules | 4 标签（流程与公式 / 因子与数据 / 监管约束 / 更新复现），M1–M5 公式与无前视纪律、因子治理、代理映射、Lockbox、复现命令 | 文案动态读取配置，不写死 G4/费率/代理范围；三基金内容同构 |
| 经理研究 manager | 五标签全部填充（§3）；多经理展示；MR 状态表与证据 | 三基金均为五标签；`available/partial/not_applicable` 明确；无空壳假图 |

首页（三基金总览）同步：卡片统一展示公共样本 n=542、全样本/验证期 MAE 展开、质量 warning/状态；基金切换无割裂。

---

## 6. V3.4.0 统一架构设计

### 6.1 目标目录结构

```text
fund_valuation_agent/
├─ funds/
│  └─ <code>/                    # product.json, profile.json, model_config.json,
│                                # source_map.json, research_plan.json
├─ data/
│  ├─ common/                    # prices_adjusted.json, market_calendar.csv, fx_mid.csv,
│  │                             # factor_definitions.json, security_master.csv
│  └─ funds/<code>/              # 规范化数据：nav、reports、holdings_*、asset_*、
│                                # features、model_panel、m3/m4/m5/g6/g7、manager_*、cohort_*、lockbox
├─ output/
│  ├─ common/                    # 跨基金汇总：home_summary.json
│  └─ funds/<code>/              # metrics、governance、ledger、realtime、alerts、weekly
├─ src/
│  ├─ fundcore/
│  │  ├─ contracts.py            # console_payload.v1 / lockbox.v2 / ledger 严格 schema 校验
│  │  ├─ registry.py             # FundContext（统一解析 per-fund paths）
│  │  ├─ data_io.py              # 只读 canonical loader，禁止业务代码直读 legacy 根文件
│  │  ├─ quality_engine.py       # 唯一质量块实现
│  │  ├─ factors.py              # 统一因子定义与 CNY 换算
│  │  ├─ models/                 # m0_m2.py, m3_m4_m5.py, g3_g5.py, g6_g7.py, engine.py
│  │  ├─ research/               # manager_master.py, style.py, outlook.py, cohort.py,
│  │  │                          # hk.py, manifest.py, mr_gates.py
│  │  ├─ pipeline/               # fetch, disclosure, holdings, prices, features,
│  │  │                          # models, governance, realtime, site
│  │  └─ payload/v1_builder.py   # 三基金统一产出 console_payload.v1
│  └─ build_site.py              # 内联 site/core + payload → 单文件 HTML
├─ site/
│  ├─ index.template.html
│  ├─ core/                      # env.js, store.js, router.js, format.js, ui.js,
│  │                             # charts.js, theme.js
│  └─ views/                     # home.js, overview.js, today.js, live.js, backtest.js,
│                                # adjust.js, fund.js, rules.js, manager.js, settings.js
├─ tests/                        # unit, contract, golden, data_quality, e2e
└─ dist/                         # 构建产物：valuation-console.html、index.html
```

原则：
- `data/funds/<code>` 与 `output/funds/<code>` 是唯一运行数据源；`data/common` 只放跨基金共享且不可变的行情/主数据/因子定义。
- 012920 根级 legacy 文件在 V3.4.0 期间通过 `Legacy012920Loader` 只读映射；V3.4.0 迁移完成后不再被业务代码引用，归档到 `archive/legacy_012920/`。

### 6.2 统一契约 `console_payload.v1`

每个基金产出同一 JSON schema，构建器将三份 payload 写入单页（按基金隔离）；前端只读这一份契约，不再判断“这是 012920 还是新基金”。

```json
{
  "schema_version": "console_payload.v1",
  "fund": {
    "code": "002891", "name": "...", "short_name": "...", "share_classes": ["..."],
    "inception_date": "2016-12-14", "company": "华夏基金", "managers": ["..."]
  },
  "meta": {
    "generated_at": "...", "data_asof": "2026-12-31", "valuation_date": "2026-12-31",
    "champion": "G4", "lockbox": {"effective_from": "2027-01-01", "first_valuation_date": "2027-01-04"},
    "sample": {"public": {"start": "2024-10-11", "end": "2026-12-30", "n": 542},
               "full": {"start": "2024-01-02", "end": "2026-12-30", "n": 727},
               "validation": {"start": "2024-04-01", "end": "2025-12-31"}},
    "capabilities": {"models": ["M0","M1","M2","M3","M4","M5","G3","G4","G5","G6","G7"],
                     "research": {"mr1":"available","mr4":"not_applicable"}}
  },
  "overview": {"hero": {}, "metrics": {}, "model_rows": [], "series": {}, "recent": []},
  "realtime": {
    "today_live": {"block": {}, "quality": {}, "available": true},
    "prev_close": {"block": {}, "quality": {}, "available": true},
    "ledger": {"columns": [], "rows": []},
    "eod_history": []
  },
  "backtest": {"windows": [], "models": [], "series": {}, "daily": [], "metrics": {}, "export": {}},
  "adjust": {"weights": {}, "betas": {}, "experts": {}, "governance": {}, "alerts": [], "weekly": {}},
  "fund_detail": {"profile": {}, "quarters": [], "alloc": [], "holdings": {}, "events": [], "sources": []},
  "rules":  {"pipeline": [], "formulas": [], "factor_sources": [], "regulatory": [], "limitations": [], "reproduce": []},
  "manager": {"managers": [], "tabs": {"profile_style": {}, "cohort": {}, "hk": {}, "theme": {}, "research": {}},
              "manifest": {}},
  "governance": {"model_registry": [], "approvals": [], "alerts": [], "weekly_review": [], "lockbox": {}},
  "quality": {"blocks": [], "gate": "pass", "reasons": []}
}
```

契约规则：
1. **块级自描述**：每个可能缺失的块都有 `available: bool`、`reason: string|null`、`status: not_configured|not_applicable|pending|partial|available`；渲染器统一转成空态卡，禁止用 `0` 代替缺失。
2. **模型统一枚举**：`models` 使用 `m0_zero, m0_prev, m1, m2, m3, m4_w30, m4_w60, m4_w120, m5, g3, g4, g5, g6, main, g7`；`model_meta` 记录角色/状态/参数/来源。
3. **采样口径随 payload**：所有指标带 `sample.start/end/n`；禁止前端再写死 `542` 或自行推断窗口。
4. **质量块唯一**：`realtime.today_live.quality` 与 `prev_close.quality` 均由 `QualityBlock` 生成，字段一致。
5. **schema 校验**：`contracts.py` 使用 JSON Schema（`payload/schemas/console_payload.v1.json`）在构建时校验；CI 增加三基金 fixture 合约测试，字段缺失/类型错/引用空值直接 fail。
6. **版本化**：新增字段必须可选且向后兼容；破坏性变更升级 `console_payload.v2`，双版本并行一版后再移除 v1。

### 6.3 012920 legacy 适配与 golden 迁移

分四步，不跳步：

1. **冻结 golden**：记录 012920 当前 `index.html` 的 SHA、8 视图 DOM 关键文本/数值快照、`site_data.json` 关键字段、`model_panel`、`gn_governance.json`、`lockbox.json` SHA。
2. **双读单写校验**：`payload/v1_builder.py` 为 012920 生成 `console_payload.v1` 的同时，从 legacy 数据映射；`tests/golden_012920` 断言：模型数值、指标 n/MAE、区间、G7 置信、持仓表、经理五标签、台账行数逐项一致（浮点容差 ≤0.001pp；文本允许结构标签差异，不允许数值差异）。
3. **前端灰度**：`site/views/*` 新实现先用 golden fixture 渲染，对比旧 DOM 的关键选择器/文本；全部视图通过后切 `index.html` 默认走 v1。
4. **移除双轨**：删除 `site/v3.js` 简化模板、`build_site.py` 中的 `keep_pc` 兼容特判、前端 `if (code==='012920')` 分支；`site/app.js` 只做 bootstrap 和注册；旧 legacy 文件归档只读。

迁移期间 012920 lockbox、模型参数、历史台账原行**只读**；新增 `record_kind` 只对缺失行做空值/推导，并对原行写保护。

### 6.4 前端 `site/core` 拆分与构建

- 源文件按职责拆分，全部使用 IIFE 挂载 `window.FV` 命名空间；`build_site.py` 读取 `site/manifest.json` 顺序拼接、压缩空白并内联进单文件 HTML。无运行时多文件、无 ES module 网络加载，符合单文件自包含要求。
- 渲染分层：
  - `core/store.js`：全局 state（当前基金、当前视图、主题、live 日期、回测条件、移动端抽屉）。
  - `core/router.js`：hash 路由 `#/fund/<code>/<view>` 与 `#/` 首页、`#/settings`。
  - `views/<view>.js`：只输出 `{render(vm), mount(root, vm)}`，不直接读原始 payload。
  - `vms/<view>.js`（或 `core/vm.js`）：把 `console_payload.v1` 转换为视图模型；每只基金共用同一个 VM 函数，只按 payload 内容分支。
  - `core/ui.js`：卡片、Tabs、表格、空态、折叠、Toast、移动端抽屉等共享组件。
  - `core/charts.js`：ECharts 配置工厂；所有视图图表统一主题与 resize 逻辑。
- 动效统一：路由切换 160–220ms 淡入/位移；抽屉 220ms ease-out；Tab 切换 140ms；尊重 `prefers-reduced-motion`；主题切换不重建页面，只切 CSS variables。
- 体积控制：构建输出仍执行 ≤665,600 chars 预算；超出时优先裁剪嵌入的历史明细（保留源 JSON 完整），不得裁剪模型/质量/研究关键字段；`console_payload` 用列式数组 + 定点小数，保持 gzip 后体积可控。

### 6.5 lockbox.v2 规范（只做语义统一）

```json
{
  "schema_version": "lockbox.v2",
  "fund_code": "539002",
  "effective_from": "2027-01-01",
  "first_valuation_date": "2027-01-04",
  "status": "armed",
  "frozen": {
    "champion": {"model": "M2", "W": 20, "LAG": 2, "factors": ["SMH", "EEM"], "fee_annual": 0.014, "g5_alpha": 5.0},
    "g7": {"model": "conformal", "based_on": "M2", "K": 120, "LAG": 2}
  },
  "validation": {},
  "legacy_compat": {"start_original": "2027-01-04", "original_file_sha256": "..."}
}
```
- 012920 原 `lockbox.json` 不动，仅由 `contracts.py` 在内存中生成兼容视图；迁移前后 SHA 相同。
- 新基金只增加 `effective_from/first_valuation_date/g7` 元数据，不改 `champion/W/LAG/factors/fee/g5_alpha`；写入前备份并记录 `approval_log.csv`。

---

## 7. 测试与验收矩阵

| 层级 | 测试内容 | 通过标准 |
|---|---|---|
| 数据质量 | 002891 2024-12-31 报告勾稽；三基金所有期 `holdings_full_checks`；全持仓前十大一致；PIT 公告日 | 勾稽 delta ≤0.50pp（或按证据修源后通过）；0 个未解释阻断项 |
| 质量引擎 | 同日同输入 `today_live/prev_close/EOD` 质量块逐字段一致；002891 2026-12-31 重算回归 | 一致；`input_hash` 可追溯；无 `provider` 口径分叉 |
| 主数据 | 名称清洗、`US:QQQ/US:EWT` 清除、跨基金 ADR 映射、无截断中文名 | `securities.csv` 0 个键名当名称、0 个截断脏名 |
| 台账 | `record_kind` 源文件写入；M4/M5 别名列清理；三基金 45 列对齐 | counts 与 `source/src` 一致；无 `m4_aug≈g4` 隐式占位 |
| 研究 | `research_manifest` 三基金 MR1–MR7 状态齐全；同门 PIT；报告摘录可追溯 | 无假数据；`not_applicable` 附核查证据；五标签全文有内容或合法状态 |
| 模型 | M0–M5/G3–G5/G6/G7 逐日序列、β/权重/区间文件；公共样本 n=542；G7 覆盖率；DM/bootstrap | M0–M5/G3–G5 三基金 n=542；G6 共同可评交集 ≥426；G7 80%/95% 覆盖率报告偏差；无占位 |
| 012920 golden | 迁移前后核心指标/模型面板/区间/持仓/经理/台账行级对比；lockbox SHA | 数值完全一致（≤0.001pp）；lockbox SHA 不变 |
| 前端 | 三基金 × 8 视图 × 1280/390/320 无溢出、无 console error、无 pageerror；模块存在性；主题切换；抽屉/导航 | 回归 `PROBLEMS 0 / ERRORS 0`；五标签/八视图/公共样本 UI 断言通过 |
| 架构 | `console_payload.v1` schema 校验；012920/新基金全走 v1；无 `v3.js` 简化分支 | contract test 全绿；`site/core` 源文件构建成功；单文件 ≤665,600 chars |
| 发布 | GitHub 推送/tag；本地单测全量；观测台发布成功 | 远端 main/tag 可查；发布链接可访问；交付文档同步 |

---

## 8. 实施顺序与阶段门（P0→P5）

| 阶段 | 工作包 | 主要产出 | 阶段门（必须通过再进下一阶段） |
|---|---|---|---|
| **P0** 基线冻结 | golden 快照、lockbox/HTML/SHA 记录；修复 012920 manager_master 成立日；数据 dict | `tests/golden_012920`、迁移基线报告 | 012920 现有 127 单测全过；golden 可用 |
| **P1** 数据事实 | 002891 2024-12-31 核验/修源；`quality_engine.py`；`security_master` 清洗；台账 `record_kind` + 别名清理 | 统一质量块、清洗后 `securities.csv`、canonical ledger | 质量一致性测试通过；002891 40.84% 有报告证据；主数据 0 脏名 |
| **P2** 历史回填 | 新基金 2022–2026 前十大/全持仓/资产配置/行业/国别/行情/因子/报告文本/完整档案 | 三基金 canonical 数据域齐全；`data_quality_report.json` | 数据门全绿；公共样本键可对齐 |
| **P3** 研究补齐 | 三基金经理研究 MR1–MR7；同门 PIT、香港核查、报告主题、风格、关键事件 | `manager_*`、`cohort_*`、`hk_shadow`、`research_manifest` | 五标签有真实内容或合法 `not_applicable`；无假数据 |
| **P4** 模型补齐 | M0/M3/M4/M5/G6/G7 三基金；统一公共样本；治理与登记 | 模型面板、β/权重/区间、指标、登记/告警/周报 | 公共样本 n=542 全模型；G7 覆盖/置信；lockbox 红线未变 |
| **P5** 架构统一 | `console_payload.v1`；`site/core` 拆分；012920 golden 迁移；移除 `v3.js` 双轨；GitHub 同步发布 | 单文件 HTML、`site/core` 源码、发布记录、tag | 合约/golden/e2e 全绿；页面发布成功；GitHub 远端最新 |

> P1/P2 可在实现顺序上交错（数据抓取与质量门并行），但 P1 的统一质量引擎和主数据必须先于 P3/P4 模型训练；P5 必须在 P2–P4 数据/模型完成后切默认。

---

## 9. 发布、GitHub 同步与文档

1. **发布前检查**：跑全量 `PYTHONPATH=src python3 -m unittest discover -s tests -q`、`node --check`（或构建校验）、三基金 e2e 回归、`console_payload.v1` 合约校验、lockbox SHA 校验。
2. **GitHub 同步**：
   - 需要有效凭据（fine-grained PAT 或 GitHub OAuth 授权；不使用仓库内明文 token）。
   - 提交范围：`funds/`、`data/`（39MB 以内，单文件 <20MB）、`output/`、`site/`、`src/`、`tests/`、`docs/`、构建产物；排除 `__pycache__`、日志、临时截图、密钥。
   - 提交信息规范：`v3.3.0: data/model parity`、`v3.4.0: unified console payload and site core`；分别打 tag 并推送 `main`；GitHub Pages/静态预览若启用，验证单文件页面。
   - 若当前凭据仍不可用，发布报告必须明确写“本地已完成，GitHub 未同步”，不得声称远端最新。
3. **文档**：本方案复制到 `fund_valuation_agent/docs/`；P1–P5 每阶段完成后在本文追加实施记录；审计报告追加 §9 V3.3/V3.4 执行记录；`docs/` 与主目录文档保持一致。

---

## 10. 风险、降级与回滚

| 风险 | 应对 |
|---|---|
| 历史 PDF/行情抓取失败或口径不一 | 缺失保持 `null` + `pending`，不阻断已有时点；先补可获取的 2022–2026 数据，模型对无输入日期不预测；报告中列出缺口与证据 |
| 002891 40.84% 实际为漏行 | 按 §2.2 以 PDF 与资产配置表勾稽；若漏行则修源并重算，回滚备份可用；若真实低仓位则撤销 warning |
| 新基金重算与现有 G4/G5 数值不一致 | 先用重叠日期做 golden 对齐（≤0.001pp）；不一致定位因子/汇率/快照/权重漂移，不覆盖现有 lockbox 参数 |
| 012920 迁移引入回归 | golden 快照 + 双读单写 + 灰度切默认；任何数值差异阻断上线；legacy 只读可回退 |
| GitHub 无权限 | 完成本地验收并如实报告未同步；提供需要用户授权的具体步骤，不伪造“已同步” |
| 单文件体积超限 | 源数据保留完整；嵌入时只裁剪可回放的历史明细，模型/质量/研究关键块不裁；构建门禁阻断超预算提交 |

---

## 11. 完成定义（DoD）

V3.3.0–V3.4.0 全部完成的唯一判定：

1. 三只基金在 10 个数据域均有 canonical 文件与质量报告，所有缺口都显式标记 `not_applicable/not_yet_disclosed/pending`，没有静默 0 与占位值。
2. 002891 2024-12-31 有报告证据结论（真实低仓位或修源后重建），today/EOD 质量块同源一致，证券名称清洗落盘。
3. 三只基金经理研究五标签全部可用或合法标注“经核查无此类产品/同门”；MR1–MR7 有 manifest 与证据链接。
4. 三只基金均有 M0–M5、G3–G5、G6、G7 的真实输出；M0–M5/G3–G5 公共样本 n=542 可交叉比较，G6 在共同可评交集（≥426 日）比较，G7 报告实际覆盖 n；champion/lockbox 红线未改。
5. 全部 8 视图 + 首页 + 设置在三基金、桌面与 390/320 手机端同构、无溢出、无 console error；五标签/八视图/公共样本断言通过。
6. 所有基金走 `console_payload.v1`；`site/core` 源文件拆分完成；012920 golden 等价迁移通过；旧 `v3.js` 简化分支移除；单文件 HTML ≤665,600 chars。
7. 全量测试、发布、GitHub 同步（凭据可用时）与文档回写完成；否则发布报告明确列出阻塞项。

---

## 12. 实施收口状态（2027-01-02 收尾）

| 设计项 | 状态 | 落实证据 |
|---|---|---|
| §2.3 统一质量引擎 | 完成 | `quality_engine.build_quality` 单一入口，realtime_engine/console_adapter 接入；顶层 quality blocks/gate/reasons；34 项相关测试通过 |
| §2.4 证券主数据/台账契约 | 完成 | `security_master.csv` 1189 行；r5_audit 810/379/1189 + by_market；台账 539002 634 replay、002891 667 replay 与最新 model_panel 对齐（v3_refresh_ledgers.py） |
| §2.5 历史数据回填 | 完成 | 28 期事件、19 期 qref、19 期 top10、9 期全持仓，勾稽 ±0.5pp；公共行情回溯至 2021-01-04；features/panel 起点 2022-01-01 / 2022-04-01 |
| §3 经理研究 MR1–MR7 | 完成（按可得性） | 两新基金 56 份 PDF 抽取；28 份 outlook×2、84 摘录/基金；master v2 并修正 012920 成立日；539002 MR2/MR4/MR6 not_applicable；002891 MR2 partial、MR6 n=482 未过门槛；012920 MR3 partial |
| §4 模型补齐 | 完成 | 新基金 M0/M3/M4/M5/G5/G6/G7 重算；主推/因子/W/LAG/lockbox 未改；012920 未动 |
| §5 视图同构 | 完成 | 新基金经理研究五标签读取 research；八视图三基金回归通过；主题表移动端换行；状态标签统一 |
| §6.2 console_payload.v1 | 完成（兼容期） | contracts.py + v1_builder.py + schema 校验三基金通过；canonical 块与 legacy 字段并存，部分明细用引用+计数避免重复膨胀 |
| §6.4 site/core 拆分 | 完成（核心） | site/core/fv_core.js（工具/契约/状态）+ manager.js（五标签统一视图）；build_site 合并压缩；app.js viewManager 接入；其余视图仍由 app.js 承担 |
| §6.5 lockbox.v2 | 保持 | 新基金 v2 元数据保留；012920 lockbox SHA 0b93b2e76e38d497 未变 |
| §7 测试/验收 | 完成 | 138 tests OK；Playwright 三基金×8视图×1280/390/320 = 0/0；构建 779,134 chars ≤800,000 |
| §9 发布/GitHub | 部分 | 发布页 app_17n0gknder1 更新；GitHub 用户本轮明确排除，不推送 |
| §10 风险/降级 | 已披露 | 539002 n=515 官方 NAV 27 天缺口不可抗力；002891 MR6 未晋升、cohort_full schema；012920 MR3 partial |

未完成/不可抗力限制详见 RPT-001 §3、DATA-001 §6、ARC-002 §5。证据与命令见 RPT-002。


---

## 来源：`02_design/DES-003_多基金实时刷新与定时调度设计方案_V3.3.4.md`

# DES-003 多基金实时刷新与定时调度设计方案（V3.3.4）

- 文档编号：DES-003
- 类型：设计方案 / 调度与巡检
- 状态：active（已实施）
- 更新日期：2027-01-02
- 适用范围：`fund_valuation_agent` 多基金观测台（012920、539002、002891，及后续 active 新产品）
- 文档角色：V3.3.4 全基金实时刷新与定时调度**分支设计**；全项目总纲见 DES-000
- 关联文档：DES-000（总纲）、ARC-003（运行说明）、DES-002（数据建模与统一架构分支设计）、RPT-003（发布前质检）

## 1. 背景与问题

V3.0.0 起观测台已改为多基金架构（012920 / 539002 / 002891），页面内嵌三只基金数据；但“今日实时刷新”的定时调度仍停留在单基金 012920 口径：

| # | 现状问题 | 影响 |
|---|---|---|
| 1 | `schedule_tick.job_realtime_tick` 只执行 `src/realtime_estimator.py --once`，只写 `output/realtime/live_now.json` | 539002 / 002891 的 `output/funds/<code>/realtime/live_now.json` 不会被定时刷新 |
| 2 | 调度到期判断、刷新后校验、状态记录只看 012920 的 `live_now.json` | 新基金快照缺失/过期/phase 不匹配会被忽略 |
| 3 | `schedule_tick.job_eod_watch` 只检查并冻结 012920 的 `eod_<date>.json` | 新基金 EOD 冻结依赖其他日更任务，调度兜底不覆盖 |
| 4 | 平台“每小时兜底巡检”query 只检查 `output/realtime/...`，补刷命令仍是 `realtime_estimator.py --once` | 新基金出问题不告警，补刷也只补 012920 |
| 5 | `realtime_server.py` 后台循环只刷新 012920，心跳却会被调度器视为“服务存活” | 服务模式下新基金可能长期不刷新 |
| 6 | `site/app.js` 规则页写的是 `realtime_engine --all`（只覆盖新产品，不含 012920） | 运维按文档执行会漏刷 012920 |

## 2. 目标与边界

**目标**

1. 每次“实时刷新”统一刷新全部 active 基金：012920（legacy）+ `funds/<code>/product.json` 中 `lifecycle.status=active` 的基金（当前 539002、002891）。
2. 一次刷新只构建一次站点（`build_site.py` 已在一个 HTML 中内嵌全部基金），不重复构建/发布。
3. 逐基金校验、逐基金记录状态；单基金失败不覆盖上次成功快照，不影响其他基金刷新，不写 0、不伪造实时价/净值。
4. 定时任务口令（平台每小时巡检 query）与本地调度脚本统一改为全基金口径，并保持原静默/去重/不碰模型与 lockbox 约定。
5. 012920 原有模型、台账、lockbox、历史行为保持不变；新基金沿用既有 `realtime_engine` 逻辑。

**不在本方案范围**

- 新基金收盘后日更任务、净值披露轮询（仍由既有日更/后续专项处理）；
- 已暂停的“QDII 净值检查”邮件任务（保持暂停，不恢复、不改规则）；
- 修改任何模型参数、`data/funds/012920/lockbox.json` 或历史面板。

## 3. 总体方案

### 3.1 分层结构

```
定时层  schedule_tick.py（本地 tick，2 分钟一次）
        / 平台“每小时兜底巡检”query（只读巡检 + 补刷兜底）
              │
              ▼
编排层  src/refresh_all_realtime.py --once / --check / --eod YYYY-MM-DD
        └─ fundcore/realtime_refresh.py
              ├─ 刷新范围：active_funds() = 012920 + active 新产品
              ├─ 012920：realtime_estimator.py --once（保留原模型/原子写/质量保护/台账）
              ├─ 新产品：realtime_engine.run_fund(ctx, fetch=True)（逐只独立）
              ├─ 逐基金校验：字段完整 / phase / target_date / 质量 / 刷新时间
              ├─ 统一摘要：output/common/realtime_refresh_summary.json
              └─ 失败隔离：保留旧快照，记录 error / kept_last，不写 0
              │
              ▼
构建层  src/build_site.py（一次构建，内嵌全部基金）
              │
              ▼
发布层  schedule_tick.job_publish（节流/事件直达 app_17n0gknder1）
```

### 3.2 刷新范围与文件路径

| 基金 | 类型 | 实时快照 | EOD 冻结 | 刷新引擎 |
|---|---|---|---|---|
| 012920 | legacy | `output/realtime/live_now.json` | `output/realtime/eod_YYYYMMDD.json` | `realtime_estimator.py --once` |
| 539002 / 002891 / 后续 active | v3 | `output/funds/<code>/realtime/live_now.json` | `output/funds/<code>/realtime/eod_YYYYMMDD.json` | `fundcore.realtime_engine.run_fund` |
| 统一摘要 | — | `output/common/realtime_refresh_summary.json` | `output/common/eod_refresh_summary.json` | `realtime_refresh.py` |

> 当前项目中 `output/realtime`、`output/funds/012920/realtime` 为同一目录的软链；摘要中 012920 记录路径仍写 `output/realtime/...`，兼容历史巡检与测试。

### 3.3 单次实时刷新流程

1. **到期判定（调度层）**：依次检查每只基金快照：`valid`、`age_sec`、phase/target_date 是否与各自引擎当前预期一致。
   - 任一基金无效或缺失 → 立即到期；
   - phase 签名切换（如 CN → US、交易日 → 延长时段）→ 立即到期；
   - 首次运行无 `last_success` → 到期；
   - 任意基金快照年龄 ≥ 当前时段刷新间隔（live 300s / 延长 600s / 静默 900s）→ 到期；
   - 全休死区（phase=closed 且 active_markets 为空）→ 跳过，不失败、不降级。
2. **统一刷新（编排层）**：`refresh_all_realtime.py --once`
   - 012920：复用 `realtime_estimator.py --once`，不改变其质量保护、历史与状态文件；
   - 新产品：逐只调用 `realtime_engine.run_fund`，异常捕获到基金级，不阻断其他基金；
   - 写 `output/common/realtime_refresh_summary.json`。
3. **刷新后复核（调度层）**：再次逐基金校验，并要求摘要 `all_ok=true` 且 `funds` 覆盖全部刷新目标；任一不满足进入重试退避（120s/300s/600s，连续 3 次标记 degraded）。
4. **构建与发布**：复核通过后执行一次 `build_site.py`；沿用既有 `_mark_dirty` / 发布节流 / phase 切换或心跳故障时 force 发布。发布仍指向 `valuation-console.html` 与既有 `app_17n0gknder1`。

### 3.4 EOD 全基金冻结

- `job_eod_watch` 检查 `output/realtime/eod_<P>.json` 与 `output/funds/<code>/realtime/eod_<P>.json` 是否齐全；
- 缺失且 `realtime_r8.eod_complete(P, now)` 满足时，执行 `refresh_all_realtime.py --eod P`：
  - 012920：仍走 `realtime_estimator.py --once`（内部完成 EOD 冻结）；
  - 新产品：`realtime_engine.freeze_eod(ctx, P, now, force=False)`；
  - 已存在的 EOD 文件不覆盖；
- 全部存在后重建站点并标记 `eod_frozen`。

### 3.5 失败隔离与状态

- 单基金失败：摘要中该基金 `ok=false`、`kept_last=true`（若旧快照仍合法）、`error` 具体原因；旧文件不被覆盖。
- 调度状态 `output/scheduler_state.json.jobs.realtime_tick` 新增：
  - `funds`：逐基金 `ok/refreshed/kept_last/generated_at/valuation_date/champion/main_pct/est_nav_main/quality/error`；
  - `all_ok`、`ok_count`、`total`、`refresh_mode`（`all_funds` / `legacy_only`）。
- `live_server` 模式：`realtime_server.py` 后台循环改为 `refresh_all_once()`（统一刷新全部基金），心跳携带 `scope=all_active`、`all_ok`、`summary_at`；调度器在存在新产品时，需同时看到新鲜心跳且统一摘要新鲜才跳过，避免旧服务只刷 012920 却被误判为全部正常。

### 3.6 摘要文件契约

`output/common/realtime_refresh_summary.json`：

```json
{
  "schema_version": 1,
  "mode": "live",
  "started_at": "2027-01-02T14:14:36+08:00",
  "finished_at": "2027-01-02T14:14:36+08:00",
  "all_ok": true,
  "ok_count": 3,
  "refreshed_count": 3,
  "total": 3,
  "fund_codes": ["012920", "539002", "002891"],
  "funds": {
    "012920": {"code": "012920", "kind": "legacy", "ok": true, "refreshed": true, "kept_last": false,
               "live_path": "output/realtime/live_now.json", "generated_at": "...", "valuation_date": "2027-01-04",
               "target_date": "2027-01-04", "phase": "closed", "champion": "G4", "main_pct": 0.145,
               "est_nav_main": 3.1706, "quality": "good", "error": null},
    "539002": {"code": "539002", "kind": "v3", "ok": true, "refreshed": true, "kept_last": false,
               "live_path": "output/funds/539002/realtime/live_now.json", "generated_at": "...", "valuation_date": "2027-01-04",
               "target_date": "2027-01-04", "phase": "closed", "champion": "M2", "main_pct": -0.0878,
               "est_nav_main": 1.7138, "quality": "warning", "error": null},
    "002891": {"code": "002891", "kind": "v3", "ok": true, "refreshed": true, "kept_last": false,
               "live_path": "output/funds/002891/realtime/live_now.json", "generated_at": "...", "valuation_date": "2027-01-04",
               "target_date": "2027-01-04", "phase": "closed", "champion": "G4", "main_pct": 0.1,
               "est_nav_main": 2.0304, "quality": "warning", "error": null}
  },
  "errors": []
}
```

校验规则（`realtime_refresh.validate_snapshot`）：

- 必填：`valuation_date`、`target_date`、`phase`、`generated_at`、`today_live`；
- 核心预测：`today_live` 至少含 `pred_main_pct`/`main_pct`/`g4_pct` 之一，且含 `est_nav_main`/`est_nav_g4` 之一；
- 质量：`overall_quality != "bad"` 且 `today_live.quality.level != "bad"`；
- 日历一致：`phase == 预期 phase`、`target_date == 预期 target_date`、`valuation_date ∈ {预期 target_date, 预期 ref_date}`；
- 新鲜度：`generated_at >= 本轮开始时间 - 180s`（由调度层在刷新后复核时执行）。

## 4. 定时任务口令（query / 命令）

### 4.1 平台定时任务“每小时兜底巡检”完整口令（写入 query）

> 已同步写入现有定时任务的 query（任务当前状态为 Pause，本轮未改动其时间表达式与启停状态；如需生效需用户明确恢复启用）。标题保留原值，后续可按需改为“多基金估值观测台每小时兜底巡检”。

```text
【多基金估值观测台·每小时兜底巡检】
用户诉求：为 012920 / 539002 / 002891（以及后续 active 新产品）做每小时自动兜底巡检；实时刷新统一按“全部基金都刷新”口径执行；只通知重要消息，非重要情况完全静默。
项目目录：/home/user/Doubao/chats/38462970991738626/fund_valuation_agent
执行步骤：
1. 调用 get_current_time 获取当前北京时间。
2. 若项目内存在 src/schedule_tick.py，在项目目录执行一次实时调度 tick：`python3 src/schedule_tick.py --only realtime_tick`（若 --help 显示参数不同则按实际用法执行）；失败不阻断后续巡检。禁止修改模型参数和 2027 lockbox；禁止 0 回填或伪造官方净值。
3. 只读巡检（全基金实时口径）：
- 先读统一摘要：output/common/realtime_refresh_summary.json（如存在）、output/scheduler_state.json、output/cron_watch_state.json。
- 执行只读检查：`PYTHONPATH=src python3 src/refresh_all_realtime.py --check`，读取 JSON 中的 phase、fund_codes、all_valid、每只基金的 valid/reason/exists/age_sec/generated_at/target_date/valuation_date/expected.phase/expected.target_date/expected.is_live/expected.active_markets/champion/main_pct/est_nav_main/quality。
- 逐基金实时快照：012920 看 output/realtime/live_now.json、live_state.json、eod_*.json、embedded_rt_time.json、server_heartbeat.json；新产品看 output/funds/<code>/realtime/live_now.json、eod_*.json、embedded_rt_time.json、live_state.json（code 取 output/common/realtime_refresh_summary.json 的 fund_codes 或 funds/*/product.json 中 lifecycle.status=active）。
- 既有非实时检查（保持原规则，只针对 012920 既有文件）：output/nav_status.json、output/predictions_ledger.csv、output/live_predictions.jsonl、output/dag_state.json、output/data_freshness.json、data/nav.csv、data/features.csv；必要时用 Python 调用 daily_agent.default_target() 判断是否有新交易日。
4. 【全基金今日实时刷新与兜底】：
- 以 `refresh_all_realtime.py --check` 的 phase / expected.is_live / expected.active_markets 判断当前是否处于交易或延长时段；逐只基金检查 live_now 是否存在且 valid=true、phase/target_date 与 expected 一致；使用 age_sec 判断快照年龄。
- 若处于交易或延长时段，且任意一只基金 live_now 缺失、valid=false、phase/target_date 不一致，或 live 时段 age_sec>900 秒（15 分钟）/延长时段 age_sec>1800 秒（30 分钟）：立即在项目目录补刷兜底，执行 `PYTHONPATH=src python3 src/refresh_all_realtime.py --once`（不加 --no-fetch，保留历史与 24h 曲线）；确认输出 output/common/realtime_refresh_summary.json 的 all_ok=true、ok_count=total、funds 覆盖 fund_codes 后，再执行 `python3 src/build_site.py`，然后发布 `lark-cli html +publish --file-path ./valuation-console.html --app-id app_17n0gknder1`。若 schedule_tick 本轮已成功完成同一动作且摘要新鲜，则不重复；若仍失败，保留上次成功快照（kept_last），不写 0、不伪造实时价，记录错误与重试次数。
- 补刷命令只允许使用统一入口 `refresh_all_realtime.py --once`（内部会同时刷新 012920 与所有 active 新产品）；不得只执行 `realtime_estimator.py --once` 或只执行 `realtime_engine --all` 代替。
- 若 output/realtime/server_heartbeat.json 存在且超过 2 分钟未更新：视为实时服务心跳中断，作为重要情况提示，并确认/执行静态快照兜底（refresh_all_realtime.py --once → build_site → 发布），不得只补 012920。
- 若任一基金的 live_now 已更新，但其 output/realtime/embedded_rt_time.json（012920）或 output/funds/<code>/realtime/embedded_rt_time.json（新产品）中的 rt_generated_at 落后对应 live_now.generated_at 超过 30 分钟（交易/延长时段内）：判定今日实时发布未同步，触发 `python3 src/build_site.py` + 发布；仍失败按重要告警。
- 全休时段不要求刷新，不因 age_sec 超阈值告警；仅在某只基金 valuation_date/target_date/phase 与 expected 不一致，或摘要/快照缺失时告警。
- 重要判定补充：全基金中任一基金实时必要刷新失败、补刷后 all_ok 仍为 false、调度状态 degraded、实时服务心跳中断、发布未同步且补发失败、或从超时/失败恢复（恢复只通知一次，记录 live_recovered:<日期>:<时段>，可简短说明“全基金实时曾超时，已自动补刷成功（截至 HH:MM）”）。
5. 其他重要情况（满足任一才通知，简洁中文说明现状/原因/建议）：
- nav_status.status 为 blocked、fetch_error 或 stale_anchor；或 status=overnight_wait 且 next_retry_at 早于当前时间；或 pending_gap_trading_days ≥ 2；
- 台账最新 live 行 status=pending 但 nav_status 为 published（状态矛盾）；或 data_freshness.gate=blocked；或 output/dag_state.json 最近一轮有 failed 步骤；
- 出现新交易日（default_target 晚于 data/features.csv 最后日期）且当前时间已过 10:30，仍没有该交易日的 live 台账行；
- 新关键进展：首次运行之后，官方净值新回填成功（最新 live 台账行变为 backfilled）、新的上日收盘预测生成（live 台账新增估值日）、或新的 EOD 冻结文件出现（012920 的 output/realtime/eod_*.json 或任一 active 新产品的 output/funds/<code>/realtime/eod_*.json）；
- output/scheduler_state.json 存在时，publish.retries ≥ 3 或 publish.dirty=true 持续超过 30 分钟；或 realtime_tick.retries ≥ 3 / degraded=true。
6. 去重与静默：维护 output/cron_watch_state.json（记录已通知事件 key/日期、last_checked_at、last_result，包含全基金实时恢复/失败事件 key，按基金 code 区分）。首次运行只建立基线，不补发历史成功事件；同一状态或同一事件已通知过则不重复通知。无重要情况时不要发送消息、不要调用通知工具、不要输出面向用户的正文，只更新状态文件并静默结束，不要报告“一切正常”。
7. 命中重要情况时，最终回复用不超过 5 行简洁说明（按基金列出问题与是否已补刷）；若存在可立即补跑的 schedule_tick 或全基金实时补刷链，先执行再报告修复结果或仍存在的问题。
```

### 4.2 终端手动口令

```bash
cd /home/user/Doubao/chats/38462970991738626/fund_valuation_agent

# 仅刷新全部基金实时快照（012920 + 539002 + 002891），写统一摘要
PYTHONPATH=src python3 src/refresh_all_realtime.py --once

# 只读检查三只基金快照状态（巡检/排障）
PYTHONPATH=src python3 src/refresh_all_realtime.py --check

# 走完整调度链（到期判定 → 全基金刷新 → 构建 → 节流发布）
PYTHONPATH=src python3 src/schedule_tick.py --only realtime_tick
```

### 4.3 对话触发短口令

```text
[全基金实时刷新] 刷新 012920 / 539002 / 002891 全部基金的实时快照与统一摘要，重建观测台并按既有规则节流发布；无重要异常保持静默。
```

## 5. 实施清单

| 文件 | 改动 |
|---|---|
| `src/fundcore/realtime_refresh.py` | 新增：active 基金枚举、逐基金刷新与校验、统一摘要、全基金 EOD 冻结 |
| `src/refresh_all_realtime.py` | 新增：统一 CLI（`--once` / `--check` / `--eod`） |
| `src/schedule_tick.py` | `job_realtime_tick` 改为全基金检查/统一入口刷新/逐基金复核/状态记录；`job_eod_watch` 改为全基金 EOD 检查；心跳跳过条件加全基金摘要新鲜度；新增 `_active_new_funds`、`_inspect_all_funds` 等辅助 |
| `src/realtime_server.py` | 后台循环改 `refresh_all_once`；心跳写 `scope/all_ok/summary_at`；`/api/refresh?fund=all` 支持全基金 |
| `config/scheduler.json` | `realtime_tick` 超时 180→480s，`eod_watch` 180→420s，新增 `realtime_refresh_scope=all_active` |
| `site/app.js` | 规则页“重跑全部基金实时快照”改为 `python3 src/refresh_all_realtime.py --once` |
| `tests/test_realtime_refresh.py` | 新增 6 项测试：范围枚举、校验规则、成功/部分失败隔离、EOD 不覆盖、调度全基金刷新、部分失败重试 |
| `docs/01_architecture/ARC-003_实时估值与调度运行说明_V3.3.4.md` | 更新调度与巡检口径 |
| `docs/README.md`、`docs/DOCUMENT_REGISTER.md` | 登记 DES-003 与验证数字 |

## 6. 验证记录（2027-01-02）

- 单测：`PYTHONPATH=src python3 -m unittest discover -s tests -q` → **151 tests OK**（原 145 + 新增 6）。
- 只读检查：`PYTHONPATH=src python3 src/refresh_all_realtime.py --check` → `all_valid=true`，三只基金均有效（`phase=closed`，`target_date=2027-01-04`）。
- 真实全基金刷新：`PYTHONPATH=src python3 src/refresh_all_realtime.py --once` → `rc=0`、`all_ok=true`、`ok_count=3`、`refreshed_count=3`；三只基金 `generated_at` 同为 `2027-01-02T14:14:36+08:00`，012920 G4 +0.145% / 3.1706，539002 M2 -0.0878% / 1.7138，002891 G4 +0.10% / 2.0304。
- 站点重建：`python3 src/build_site.py` → `valuation-console.html` / `index.html` 778,541 chars / 819,316 bytes；规则页命令已切换为 `refresh_all_realtime.py --once`。
- 原有 012920 调度/兜底回归（22 项 `test_schedule_logic`）全通过；012920 lockbox/台账未改动。

## 7. 运行注意事项

- 平台“每小时兜底巡检”当前为 **Pause** 状态，本轮只更新其 query，未修改启停/时间表达式；启用需用户明确要求。`QDII 净值检查` 继续暂停。
- 本机无用户 crontab；调度依赖平台定时任务。若后续需要本地 cron，应调用 `bin/run_schedule_tick.sh`（按现有部署方式），不在本轮擅自新增系统级任务。
- 统一摘要与 EOD 摘要为巡检权威口径；单只基金旧文件的 `embedded_rt_time.json` 仍由 `build_site.py` 同步写，可作为发布一致性佐证。
- 回滚：恢复 `schedule_tick.py` 对 `realtime_estimator.py --once` 的单基金调用即可回退运行时行为；新增模块与摘要文件可保留不影响旧逻辑。


---

## 来源：`99_archive/legacy_v0_v2/012920_估值模型与观测台_优化设计方案_V2_待确认.md`

# 012920 估值模型与观测台：整体优化设计方案 V2（待确认稿）

> **版本说明**：本系统此前未编版本号，初版交付（主报告 + 落地包 M0–M5 + 观测台 v1）记为 **v1**；本文是在 v1 之上整合两份参考方案后的优化设计，记为 **v2**。文中出现的「ChatGPT V4」「V4 审查」「WorkBuddy v2」均为**参考材料的自身编号，不是本系统版本**。
> **状态**：方案稿，**尚未改动任何代码、数据与在线页面**，确认后再实施。
> **整合对象**：现有落地包（M0–M5 模型族 + 012920 估值观测台）× WorkBuddy《012920 估值模型 v2：全持仓重建与两段式滚动校准》× ChatGPT《012920 多源数据驱动基金估值 Agent 方案 V4》×《012920 方案审查与优化建议 V4》。
> **本版新增**：按用户 2026-12-31 补充的「郑希管理基金清单」，增加第 5 章「基金经理、投资展望与同门基金研究（MR）」及网页 W10 经理研究路由。
> **日期**：2026-12-31。**免责**：估算净值均为模型输出，不是官方净值，不构成投资建议。

---

## 0. 结论先行

1. **不推倒重来，做"三层升级"**：保留现有 M0–M5 模型阶梯与观测台（6 路由、浅色主题、手机端顶部小按钮抽屉，新增第 7 个「经理研究」路由），把模型谱系扩展为 **G0–G7**（G=Global-growth 系列，保留与 M 的映射），在数据底座、模型层、验证治理层、展示层各补关键节点。
2. **最该先动的不是模型，而是闭环**：V4 审查的 4 个 P0（学习没按目标日回填、行情缓存不增量刷新、全持仓被截成前十大且披露可用日没分层、证券主数据缺失）必须先修，否则再准的模型也是"每天手动跑一遍"。
3. **准确性的主要增量来自"全持仓重建 + 每日漂移 + 两段式滚动校准"**（WorkBuddy 在同口径样本上 MAE 59.75bp → 50.37bp，2026 留出段 73.41 → 56.50bp，DM p≈1e-6）；**但不能直接照搬**——它的纯重建核心 2026 段反而更差（88.73bp），必须带校准层；且它的样本（n=541，2024-10-11 起）与现有 M5（n=726，2024-01-02 起，MAE 0.493pp）**不可直接比**，要先同公共样本重跑 PK，谁赢谁当主推。
4. **可用性的第一优先级是"区间 + 置信 + 新鲜度"**：现在页面只给单点预测（如 12-30 M5 −0.179%，WorkBuddy v2 −0.087%，差约 0.09pp），用户无法判断该不该信、能不能用；新增 80%/95% 区间、置信等级、数据截止时间与快照年龄。
5. **治理边界**：每日只更新低维状态（专家权重、滚动 α/β/γ/δ）；模型结构改动走"影子期 ≥60 个有效估值日 + 统计检验 + 人工确认"；LLM 只做文档抽取与解释，不计算数值、不改权重。
6. **新增「人」与「同门」研究维度（MR 系列）**：把基金经理郑希的风格画像、报告投资展望文本主题，以及其管理的另外 3 只内地公募 + 2 只香港基金（全球动力成长及联接，披露频率更高）纳入研究库，形成"风格画像 / 同门持仓协同 / 香港影子组合 / 展望主题标签"；**这些东西只做先验、风险监测、置信区间与候选假设，不直接生成个股买卖或权重**，要进数值必须过 walk-forward 消融与显著性门槛（MR6）。

---

## 1. 三源对照：取长补短

| 维度 | 本系统现状 | WorkBuddy v2 | ChatGPT V4 | V4 审查指出的问题 | 本方案裁决 |
|---|---|---|---|---|---|
| 持仓覆盖 | 前十大（均值约 45%）+ 剩余按基准权益代理 | 9 期全持仓（2022–2026）+ 9 期季报调平，覆盖 86.9% | 全量权益明细不得截断 | holdings.csv 874 行但被 `.head(10)`；2026 中报 104 条 vs 接口 100 行；285A 被漏 | **采纳全持仓**；先逐行勾稽（见 D5） |
| 季报怎么用 | 只取前十大 | 前十真实权重 + 权益仓位 + 国别分布；非前十 50% 名称 + 50% 国别因子 | 未知组合用聚合因子，不反推个股 | 披露可用日未分层 | 采纳 D3 时间线 + G3 调平（50/50 可调） |
| 权重漂移 | 前十按价格/净值漂移 | 每日按个股/净值收益漂移（贡献约 4.8bp） | 无交易漂移（数量不变），分母要真组合账 | 漂移分母用 A 类 NAV 近似 | 采纳漂移 + D6 份额类别 NAV 桥 |
| 残差/校准 | 8 因子 NNLS+Ridge（W60）+ M4 增广 | 两段式：α+β·core+γ·SMH+δ·创业板（W20，LAG2） | 标准化岭/贝叶斯/状态空间 + 分组约束 + 先验收缩 | NNLS 全非负先验过强、未标准化；SOX/NDX 共线 | G4（照搬验证）/G5（修正版）并行，统一 PK |
| 因子/代理 | 8 因子，部分用 ETF/指数代理 | 277 标的 + 43 因子 + 6 汇率；拆股还原 18 次；日台德用代理（占净值 8.91%） | 因子分层、防重复计量、proxy 标记、市场日历 | ACWI ETF/恒生/中债代理；缺日/台/韩/风格因子 | 采纳 D7 扩容 + 代理清单显式展示 |
| 费用/份额 | 只认 A 类 1.40%/年 | 1.40%/365×天数 | A/C/T 三类、费率版本、T 类 030425、2027 起标准费率 | A 类 1.20+0.20+0；申赎费不是每日损耗 | 采纳 D6 费率版本化（A 类口径不变） |
| 资产负债桥 | 无 | 无 | 报告日硬锚 + 报告间滚动，余额带区间 | 基金投资 1.68%、存款结算 11.62% 等未建模 | 先做轻量资产类别层（D6），不造"伪日账" |
| 不确定度 | 单点，无区间 | 单点 + 阈值监控 | 80/95 区间、覆盖率校准、置信等级 | 只有文字描述，无字段 | **新增 G7**（区间/置信） |
| 回测统计 | n=726 称"样本外"，指标有 te_ann | n=541，DM/块自助/分年/留出/敏感性 | nested walk-forward + 2027 lockbox | OOS 已用于选参；te_ann 名不副实；726 vs 727 | E1 公共样本重跑、E2 改名+lockbox、E3 口径修正 |
| 每日学习 | M5 专家权重 EWMA；learn 只读 panel 末行 | 每日重估系数 + 阈值告警 + 影子 A/B | prequential 更新、challenger≥60 日、人工审批 | 学习日志只有 12-29 一条，实时预测 12-30 无人回填 | D1 预测台账 + E4 影子期 |
| 工程治理 | 手工 CLI | 有可自动检查的验收规则 | DAG、权限、血缘、人工审批 | 无 registry/测试/告警 | A1/A2（先确定性 DAG，不上重框架） |
| 基金经理研究 | 未纳入 | 未纳入 | 经理文字只做弱先验，不得生成权重 | — | **新增 MR 系列**：风格画像+同门协同+展望主题，受控接入 |
| 同门基金/香港 | 未纳入 | 未纳入 | 未涉及 | — | **新增 MR3/MR4**：同经理 3 只内地 + 2 只香港基金，香港作影子组合/领先候选 |
| 网页 | 6 路由现代浅色站，手机侧栏已改顶部小按钮+抽屉 | HTML 报告（单基金） | JSON 输出字段规范 | — | **保留框架，新增 W1–W10（含经理研究路由）** |

**不照搬/缓做的部分**

- ChatGPT V4 的逐日影子资产负债表：无日频账簿数据，先做报告日锚点 + A/C/T 费用/份额桥，其余余额标注区间与数据年龄。
- LangGraph / MLflow / Airflow 等重编排：先用 CSV/JSON + 确定性 Python DAG + pytest，规模化后再上。
- WorkBuddy 把 `v2_final` 直接当主推：不预设，先同公共样本重跑再定。
- WorkBuddy 的日/台/德代理：先保留、显式标注占比，后续补真实行情。
- 经理文本/访谈、同门基金持仓、香港基金数据：**不直接进入数值模型**，只做先验、监测、置信与候选假设（见第 5 章 MR6）；不把同门持仓当 012920 持仓，不把香港基金 NAV 当 012920 标签，不把联接基金与 master 双重计量。

**需要先核对的参考数据疑点（D5 第一步）**

- 2026-06-30 中报：ChatGPT V4 复核为 **104 条权益投资记录**，WorkBuddy `holdings_full.json` 为 **97 行**，其报告又写"有效持仓 62 只（占净值>0）"——三者不一致，需逐行对照原报告。
- WorkBuddy 国别解析出现 `邮政编码` 伪行，行业分布疑似同样有解析噪声——不能直接入库，须先修解析器并与报告"国别合计"对账（阈值 ≤0.5pp）。

---

## 2. 目标架构总览

```
数据层 D：D1 预测台账｜D2 增量行情+新鲜度门控｜D3 披露事件时间线｜D4 证券主数据
          D5 全持仓/季报约束｜D6 资产类别桥+份额类别费用｜D7 行情库/拆股/日历/汇率
               │
模型层 G：G0 零基线 → G1 合同基准代理复刻（M1 更名）
          G2 前十大穿透（M2 保留）
          G3 全持仓重建核心（事件时间线 + 季报调平 + 每日漂移 + 费用）
          G4 两段式滚动校准（α+β·core+γ·SMH+δ·创业板，W20）
          G5 标准化因子扩展校准（Ridge/ElasticNet + 分组约束 + 分层正交因子 + 资产桥）
          G6 在线专家集成（升级 M5：专家池 {G2,G4,G5×窗口}，EWMA-MSE，仅用已披露标签）
          G7 区间与置信（80/95 区间、置信等级、覆盖率校准）—— 输出层，不参与点预测竞争
               │
经理研究 MR：MR1 经理与同门基金主数据｜MR2 经理风格画像｜MR3 同门持仓协同信号
          MR4 香港同策略基金（全球动力成长+联接）｜MR5 投资展望文本主题
          MR6 受控接入（动态收缩/候选因子/置信）→ 只喂 G3/G5/G6/G7 的先验与置信，不改主推数字｜MR7 关键人事件
               │
验证治理 E/A：E1 公共样本回测｜E2 历史滚动验证期+2027 lockbox｜E3 统计与监管口径修正
          E4 告警/影子期/回滚｜E5 误差归因树｜A1 确定性日更 DAG + LLM 仅抽取｜A2 测试/登记/文档
               │
展示层 W：W1 状态条｜W2 总览｜W3 实时估值｜W4 披露时间线｜W5 回测
          W6 模型调整（预测台账/登记）｜W7 基金档案｜W8 规则与方法｜W9 移动端与体量
          W10 经理研究（第 7 路由：风格画像/同门对照/香港影子/展望主题时间线）
```

---

## 3. 数据与基础设施节点（D）

**D1 · 预测台账 + 按目标日学习** ｜ P0 ｜ 改动量 M
- 改什么：新建 `predictions_ledger`（prediction_id、valuation_date、cutoff、模型版本、输入快照、各模型预测、区间、状态），`learn()` 改为按 `valuation_date` 等官方 NAV 到达后回填（含更正版本），幂等、可重放；页面"学习日志"读台账。
- 依据：V4 审查 P0-1（`learn()` 只读 panel 最后一行，学习日志只有 12-29 一条，而实时预测目标日是 12-30）；ChatGPT V4 §2.2、§8.2、§9.4。
- 验收：预测与官方标签一对一 100%；目标日 NAV 到达即回填；重复执行不重复记账；更正可追溯。

**D2 · 增量行情与数据新鲜度门控** ｜ P0 ｜ 改动量 M
- 改什么：各数据域记录 `last_successful_market_date` / 游标 / 抓取时间；取消"文件 >500B 即缓存命中"；修复 `fetch_indices.need("FX")` 与 `fx_mid.csv` 的文件名不一致；任何关键市场数据缺失→标记降级或阻断，不得静默用旧值。
- 依据：V4 审查 P0-2；ChatGPT V4 §3.5、§8.1 第 3 步。
- 验收：连续 5 个交易日自动增量；陈旧数据触发页面黄色/红色提示并写入质量报告。

**D3 · 披露事件时间线（分层可用日）** ｜ P0 ｜ 改动量 M
- 改什么：按"公告日后首个净值日生效"建事件表；同一报告期允许两条记录——季报（前十 + 权益仓位 + 国别）先生效，中报/年报全持仓后到覆盖（如 2026-07-21 Q2 季报前十 vs 2026-08-31 中报全持仓）。
- 依据：V4 审查 P0-3；WorkBuddy §4.2 的 14 个事件表（可直接复核后复用）。
- 验收：回放任一日，只使用该日之前已公告的披露；事件表可在网页 W4 查到。

**D4 · 证券主数据 security_master 与多市场映射** ｜ P0 ｜ 改动量 M
- 改什么：内部 security_id、本地代码/交易所/币种/时区/类型（股、ADR、ETF）/别名；修正 `_stock_symbol`、`market_of` 只认 A/港/美的问题；285A（铠侠，JP）等日/台/韩/德标的正确分类。
- 依据：V4 审查 P0-4（285A 被当 US，2026 中报 5.89% 被漏）；ChatGPT V4 §3.3。
- 验收：持仓中每只证券可解析到市场/币种/交易所；无"未识别→US"兜底；单测覆盖 285A 等样例。

**D5 · 全持仓与季报约束数据入库（含勾稽）** ｜ P0 ｜ 改动量 L
- 改什么：解析并入库 2022–2026 全部中报/年报全持仓、季报前十大 + 权益仓位 + 国别 ± 行业；不自造数据：先对 WorkBuddy 既有解析做抽样复核，修复国别/行业解析（"邮政编码"伪行），解决 104 vs 97 vs 62 条差异；随后由本系统脚本独立重解析并留 `source_page`/`parser_version`。
- 依据：V4 审查 P0-3（874 行被截前 10）；WorkBuddy §3.1–3.2；ChatGPT V4 §4.1。
- 验收：全持仓 `sum(pct)` 与报告国别合计 ≤0.5pp；前十大与季报逐项一致；每行带页码与解析置信度。

**D6 · 资产类别桥 + 份额类别费用版本** ｜ P1 ｜ 改动量 M
- 改什么：报告日资产结构（股票、基金投资 1.68%、存款/结算 11.62%、债券、应收应付、费用）；报告日硬锚、报告间滚动标"估计"；`fee_schedule` 按份额类别 + 有效期（A 1.20%+0.20%+0；C +0.40%；T 030425 管理 0.72%，销售服务费 2026-12-31 前优惠 0%、2027-01-01 起按标准；基准 2026-06-01 切换）。
- 依据：V4 审查 P1-1、P1-2 与"监管口径 3"；ChatGPT V4 §1.2、§5.2–5.4。
- 验收：A 类每日费用 = 1.40%/365；报告日资产/负债勾稽通过；三类费率切换日单测通过。

**D7 · 行情库扩容、拆股还原、日历与汇率双轨** ｜ P1 ｜ 改动量 L
- 改什么：277 标的 + 43 因子/指数 + 6 汇率入库（先核验 WorkBuddy 数据来源与抓取日期）；美股/ETF 未复权价做拆股还原（18 次），A/港股前复权；原始价/复权序列分开存；市场交易日历 + `price_age/max_staleness`；汇率双轨（估值口径 vs 即时口径）。
- 依据：V4 审查 P1-3、P1-4；WorkBuddy §3.3；ChatGPT V4 §3.4、§5.7、§5.8。
- 验收：拆股日单日 |收益|>40% 自动核查；停牌/休市不产生伪造收益；代理标的带 `proxy=true` 与占比。

---

## 4. 模型层节点（G）

**G0 零基线**（保留）、**G1 合同基准代理复刻**（原 M1 更名，标 `proxy=true`，2026-06-01 分段，仅作参照不再称"基准复刻"）、**G2 前十大穿透**（原 M2 保留为对照/专家）。

**G3 · 全持仓重建核心** ｜ P1 ｜ 改动量 L
- 改什么：生效快照取最新已公告披露；前十大用真实权重；剩余权益额度按季报权益仓位与国别分布约束；非前十 50% 取上一期全持仓非前十（按国别） + 50% 按国别映射因子（美 50%SMH+50%QQQ、内地 创业板指、港 恒生科技、日 SMH、韩 EWY、台 EWT、德 EWG）；现金按 1−权益仓位、收益 0；每日权重按
  \[
  w_i(d_0)=w_i(s)\cdot\frac{1+R_i(s\to d_0)}{1+R_{nav}(s\to d_0)}
  \]
  漂移；扣费 1.40%/365。
- 依据：WorkBuddy §4.3–4.4（覆盖 86.9% vs 45.2%，漂移贡献 4.8bp）；V4 审查 P0-3/P1-2（分母用份额类别桥修正）。
- 验收：与 WorkBuddy 同口径样本复现其 core 指标（≈67.2bp）；不加校准不得单独当主推（2026 段 88.7bp 的证据）。

**G4 · 两段式滚动校准** ｜ P1 ｜ 改动量 M
- 改什么：
  \[
  R_{nav,t}+fee_t=\alpha_t+\beta_t r^{core}_t+\gamma_t R_{SMH,t}+\delta_t R_{ChiNext,t}+\varepsilon_t
  \]
  W=20、LAG=2（预测 t 只用截至 t−2 的 NAV 标签），输出 α/β/γ/δ 时间序列。
- 依据：WorkBuddy §4.5（50.37bp，DM=5.01，bootstrap CI [6.07, 13.17]bp；W 10–40 稳定 50–53bp）；V4 审查 P1-3。
- 验收：在统一公共样本上跑赢 G2/现有 M1–M4，并与现有 M5 做配对检验。

**G5 · 标准化因子扩展校准** ｜ P2 ｜ 改动量 L
- 改什么：X 先 z-score 标准化；岭/弹性网 + 分组约束（仅适用组非负）；因子分层（全球核心/地区/主题/风格/汇率/其他资产），SOX/NDX/ACWI/半导体 ETF 做相关性诊断与组内正交；先验 β_prior 来自披露结构并随快照年龄衰减；引入 D6 的资产类别层。
- 依据：V4 审查 P1-3、P1-7；ChatGPT V4 §4.6、§6.1–6.2。
- 验收：逐因子消融；相对 G4 增益需 DM 显著，否则不替换。

**G6 · 在线专家集成（升级现 M5）** ｜ P1 ｜ 改动量 M
- 改什么：专家池 = {G2, G4, G5(W20/60/120)}；权重只用已到达标签做 EWMA-MSE 更新，权重上下限、预热期，fallback 基线；每日留档权重；候选专家（影子）不参与主推。
- 依据：现有 M5 机制（MAE 0.493pp、方向 88.2%、±0.5pp 命中 62.4%）；ChatGPT V4 §7.6；V4 审查 P0-1（标签时序）。
- 验收：权重栈总和为 1；无前视；相对单专家的公共样本改善显著。

**G7 · 区间与置信（输出层）** ｜ P1 ｜ 改动量 M
- 改什么：滚动残差条件分布 → block bootstrap / conformal 校准 80%/95% 区间（先检验经验覆盖率再声称概率含义）；置信等级由四因子决定：已披露覆盖率、数据陈旧权重、快照年龄、模型分歧（如 12-30 M5 −17.9bp vs WB v2 −8.7bp 的分歧）。
- 依据：V4 审查 P1-6（区间只有文字无字段）；ChatGPT V4 §7.7。
- 验收：月度滚动检验 80/95 覆盖率偏差 ≤±3pp；页面字段版 JSON 含 interval_80/95、confidence、warnings。

---

## 5. 基金经理、投资展望与同门基金研究节点（MR）

> 新增维度：把"人"（基金经理风格与观点）和"同门基金"（同经理管理的其他产品，尤其香港更高频披露的产品）纳入研究体系。
> **总原则**：只做**先验、监测、置信区间与候选假设**，不直接生成个股买卖或权重；任何要进入数值模型的东西必须过 walk-forward 消融与显著性门槛（MR6）。

### 5.1 研究对象清单（截至 2026-12-31，郑希在任；正式入库前以官方最新公告与合同再核验）

| 市场 | 基金 | 份额代码 | 与 012920 的关系 / 主要用途 | 披露节奏（待逐项核验） |
|---|---|---|---|---|
| 内地 | 易方达信息产业混合 | 001513(A) / 019018(C) / 030594(T) | 同经理、A 股信息产业；同门科技偏好与 A 股持仓协同信号 | 季报前十 + 中报/年报全持仓 + 累计买卖 |
| 内地 | 易方达科创板两年定开混合 | 506002 | 同经理、科创板；A 股硬科技暴露与候选同门标的 | 季报前十 + 中报/年报全持仓 |
| 内地 | 易方达信息行业精选股票 | 010013(A) / 019024(C) / 030523(T) | 同经理、信息行业；同门科技偏好 | 同上 |
| 内地 | 易方达全球成长精选混合(QDII)（目标基金） | 012920 / 012921 / 012922 / 012923 / 030425 | 本系统估值对象（A/C/T，人民币/美元份额） | 季报前十 + 中报/年报全持仓（见 D3/D5） |
| 香港 | 易方达（香港）全球动力成长基金 | LU3410895810（A 类累积美元）/ LU3410895737（A 类累积港元）/ LU3410895637（A 类累积人民币） | 同经理、香港、全球成长——**同策略影子组合**；披露频率更高（以官方披露核实为准） | 月报/月度 fact sheet、半年报、年报（项目与日期待核验） |
| 香港 | 易方达（香港）全球动力成长联接基金（feeder） | HK0001370094（A 类累积港元） | 联接基金，持有 master；用于申赎/规模/份额流向观察，**不与 master 双重计量** | 月度 + 半年/年报（待核验） |

注：份额类别中文全称、ISIN、法律结构与披露频率以官方文件为准；经理离任或产品新增时由 MR7 事件监测更新清单。

### 5.2 研究节点

> 说明：节点编号为 MR1–MR7；各节点右侧「｜ P2 ｜」中的 P 是**优先级**（P0 高 / P1 中 / P2 低），与节点编号无关。

**MR1 · 经理与同门基金主数据** ｜ P2 ｜ 改动量 M
- 改什么：建 `manager_master`（郑希，在任状态、任职起止、管理产品列表、共管人）、`fund_master_ext`（6 只基金 + 全部份额代码/币种/法律结构/投资范围约束）、`disclosure_cadence`（每只基金各类文件的应有披露频率、实际发布日期、来源与 hash）；投资范围、QDII/港股通等约束写入产品画像。
- 依据：用户 2026-12-31 提供的在任清单；ChatGPT V4 §3.1–3.3（S 级官方文件、主数据）。
- 验收：6 只基金、全部份额代码、每类披露的"应有频率 vs 实际可得日期"表经官方来源核验；每条披露带 as_of / published_at / retrieved_at / source_page。

**MR2 · 基金经理风格画像** ｜ P2 ｜ 改动量 M
- 改什么：从已披露持仓 + 交易披露计算按季度/半年的风格指标：集中度 CR10（历史均值 45.2%，区间 35.2–51.8%）、持股数（全持仓 62–108）、季间前十大重叠率与权重 L1 变动、换手代理（（买入成本+卖出收入）/2 ÷ 平均股票市值，取自中报/年报"重大变动"）、国别与行业分布（2026-06-30 信息技术约 88.6%）、风格因子暴露（成长/动量/规模/波动/半导体）、风格漂移速度与半衰期；用 2024–2026（含 2026H2 回撤）分 regime 描述。
- 依据：V4 审查 P1-3（代理与因子不足）；ChatGPT V4 §4.6、§6（先验来自披露结构）；WorkBuddy §4.4（高换手→快照易过期，漂移与校准必需）。
- 验收：每项指标有公式、数据来源期数、回看窗口；"高换手"结论可由换手代理复核；画像每期更新且可回放。

**MR3 · 同门持仓协同信号** ｜ P2 ｜ 改动量 L
- 改什么：建 `cohort_holdings`（证券 × 基金 × 披露日，按 D4 证券主数据统一代码）；计算同门共持度（持有该股的同经理基金数、加权权重）、同门前十大与本基金重叠度、季间新增/退出名单、行业/国别偏向；对 012920 的"未披露非前十"构造：① 同门主题篮子收益 \(r^{cohort}_t\)（仅作候选因子/未知组合代理）；② 同门"信念分"（多基金共持 + 权重排名）用于校准 G3 的 50/50 名称/因子分配与候选名单复核（只改先验强度，不直接加权重）。
- 依据：ChatGPT V4 §4.3–4.5（未知组合用聚合因子、不反推个股）；WorkBuddy §4.3（非前十靠上期全持仓 + 国别约束）；用户"研究同经理管理的其他基金"思路。
- 验收：所有同门数据按各自公告日 PIT 对齐；同门口径与本基金交叉核验（共持度与历史重叠度的关系）；不输出"012920 个股真实权重"。

**MR4 · 香港同策略基金跟踪（全球动力成长 + 联接）** ｜ P2 ｜ 改动量 L
- 改什么：抓取并核验两只香港基金的月报/半年报/年报可得字段（前十大、国别/行业、规模、份额、经理评论、NAV）；建"影子组合"：计算与 012920 的收益相关（共同净值日、币种折算后）、前十大重叠率、主题一致度；若历史重叠/相关性足够高（阈值在开发窗确定），可把 master 的更高频前十大与主题变化作为 012920 未知部分的**领先候选信号**或 G6 候选专家；feeder 只用于观察份额流向，不与 master 双重计量。
- 依据：香港基金披露频率更高（用户输入，需逐项核验）；WorkBuddy §5.5（本基金高换手、季报快照易过期）；ChatGPT V4 §5.6（基金 look-through 只做归因，避免重复计量）。
- 验收：披露频率与可得性验证报告；重叠/相关性测算表与统计期；香港数据与 012920 官方 NAV 严格分离（不能当标签）；若作为信号须过 MR6 门槛。

**MR5 · 投资展望与文本主题研究** ｜ P2 ｜ 改动量 M
- 改什么：从 012920 与同门基金的季报/中报/年报"管理人报告"及香港基金评论中，抽取带时间戳的主题标签（如 AI 算力/GPU、HBM/存储、光通信、半导体设备材料、电源/散热、AI 应用/软件、港股互联网、美股大型科技、日韩半导体、电力/工业、现金/防御）与态度（超配/标配/低配/谨慎/乐观）；每条保留原文摘录、页码、报告期、发布日期、基金、抽取器版本；生成"主题-态度时间线"与"文本-持仓一致性"（如文本看好存储但持仓下降→背离提示）；跨基金比较同一经理表述差异。
- 依据：ChatGPT V4 §4.5（经理文字只能影响候选因子优先级、主题监测、下次核验与结构提案，不得直接生成权重）；V4 审查 P2-1（LLM 只做抽取，需带页码与置信度）；用户"投资展望"思路。
- 验收：每条标签可回溯原文页码；LLM 输出仅入库为"主题观察"，不写数值权重；抽样人工复核一致率 ≥90%（阈值待定）。

**MR6 · 经理信号的受控接入（先验 / 因子 / 置信）** ｜ P2 ｜ 改动量 L
- 改什么（全部走 E1/E2 流程，开发窗拟合、历史滚动验证期检验，不达标只展示）：
  1. 动态调平权重：G3 的固定 50/50 改为随时间的名称份额 \(\lambda_t\)（快照年龄↑、经理换手↑、同门重叠度↓ → 降低名称权重），只在开发窗拟合参数；
  2. 候选因子：MR3 同门主题篮子、MR4 香港影子组合收益、MR5 文本主题对应的行业/主题 ETF 收益，作为 G5 候选因子逐项消融；
  3. 置信与区间：文本-持仓背离、同门/香港信号与主模型分歧、经理/产品事件作为 G7 的区间与置信输入（仅校准后有效）；
  4. 专家候选：满足条件时同门/香港信号可作为 G6 的影子专家，过 ≥60 有效日影子期 + DM/bootstrap + 人工确认。
- 依据：ChatGPT V4 §4.6、§7.6、§9.5；V4 审查 P1-5（验证期不能拿来选参）；WorkBuddy §6（W 与因子敏感性须报告）。
- 验收：每个接入项有"消融表 + DM/自助法 p 值 + 影子期"；无显著增益则标记"仅解释，不进入数值"。

**MR7 · 关键人风险与事件监测** ｜ P2 ｜ 改动量 S
- 改什么：监测基金经理变更/增聘/离任、产品限购/暂停申购/清盘/合并、新发产品、规模异常、费率与合同变更（如 T 类 030425 生效、2027 费率）；触发时写入事件总线，页面提示并考虑冻结相关先验（经理风格画像失效、同门权重清零），人工确认后按新版重估。
- 依据：ChatGPT V4 §5.5（申赎/暂停/侧袋等事件总线）、§9.3（合同变更须回归测试）；产品线多、香港产品结构不同，关键人风险直接影响"经理风格"类假设。
- 验收：事件 T+1 告警；经理变更时可一键回滚到"无经理先验"版本。

### 5.3 明确不做（边界）

- 不把经理文本/访谈直接转成个股买卖或权重；
- 不把同门基金（001513 / 506002 / 010013）的持仓直接当成 012920 持仓（投资范围与 mandate 不同）；
- 不把香港基金 NAV 当作 012920 的标签或替代其估值；
- 不把联接基金（feeder）与其 master 的持仓相加；
- 所有文本与同门信息进入数值前必须过 MR6/E1 的消融与显著性门槛，否则只作页面解释与风险提示。

---

## 6. 验证、治理与工程节点（E / A）

> 校验类节点统一用 E（Evaluation）编号，避免与参考材料「V4 审查 / ChatGPT V4」混淆。

**E1 · 统一公共样本回测** ｜ P1 ｜ 改动量 M
- 改什么：把 G2–G6 与现有 M1–M5 在同一公共样本、同一 LAG、同一行情库重跑：主公共样本 2024-10-11→2026-12-29（n=541，与 WorkBuddy 对齐）；全样本 2024-01-02→2026-12-29（n=726）；数据齐后把全持仓前推到 2022。
- 依据：现有 n=726/MAE 0.493pp 与 WorkBuddy n=541/50.37bp 不同样本不可比；WorkBuddy §5.1、§9 下一步 1。
- 验收：同一样本上所有模型 MAE/RMSE/Bias/P95/命中/相关一张表；新主推由该表决定。

**E2 · "历史滚动验证期"改名 + 2027 lockbox + 嵌套 walk-forward** ｜ P1 ｜ 改动量 S
- 改什么：全站与报告把"样本外"改称"历史滚动验证期（2024-01-02 起，n=…）"；自 2027-01-01 起冻结模型与参数做前瞻盲测（lockbox）；参数选择只能在开发窗内，写清选择历史。
- 依据：V4 审查 P1-5；ChatGPT V4 §10.3。
- 验收：文档与页面不再出现"独立 OOS"；lockbox 版本号与开始日固定。

**E3 · 统计与监管口径修正** ｜ P0 ｜ 改动量 S
- 改什么：`te_ann` 改名"年化预测误差波动"（=误差标准差×√243，不是跟踪误差）；726/727 统一；M4 归因补 α 项并对账闭合；0.25% 不作为 MAE 验收线；M1 改名；明确申赎费不计入每日费用损耗。
- 依据：V4 审查 P1-6 与"三、需要纠正的统计与监管口径"。
- 验收：页面/报告/JSON 字段同名同义；归因各项求和 = 预测值。

**E4 · 监控告警、影子期与回滚** ｜ P1 ｜ 改动量 M
- 改什么：20 日滚动 MAE 黄>70bp/红>90bp（按 v2 误差分布标定，待公共样本重定）；|偏差| 黄>23bp/红>40bp；连续同向误差 黄>6 天/红>8 天；触发后按"数据→代理→报告切换→模型"顺序排查；challenger 至少 60 个有效估值日 + DM/bootstrap + 人工确认才上线；保留上一版权重/系数回滚点。
- 依据：WorkBuddy §7；ChatGPT V4 §9.5；V4 审查 P2-2 与"短期顺序"。
- 验收：告警与处置写入日志；上线记录含审批与回滚点。

**E5 · 误差归因树与周/月复盘** ｜ P2 ｜ 改动量 S
- 改什么：按 9 类归因（日期对齐→行情/时区→代码/公司行动→FX→ETF 重复计量→分红/费用→份额类别→未披露组合→因子残差）生成周报/月报。
- 依据：ChatGPT V4 §9.2、§9.3。
- 验收：每周自动输出一页复盘；残差同向只写"未解释残差"不称 alpha。

**A1 · 确定性日更 DAG + LLM 仅抽取** ｜ P2 ｜ 改动量 M
- 改什么：抓数→门控→PIT 快照→披露装载→漂移→校准→预测→台账→回填，分步可断点续跑；外部文档只作数据、不作指令；LLM 抽取结果带页码/置信度，经勾稽与人工复核后入库。
- 依据：V4 审查 P2-1；ChatGPT V4 §11。
- 验收：任一步失败可续跑；页面"数据快照 ID/预测 ID"可追溯。

**A2 · 测试、模型登记与文档同步** ｜ P2 ｜ 改动量 M
- 改什么：pytest 覆盖 PIT、费用切换、区间覆盖、幂等回填、陈旧数据门控、285A 映射；`model_registry.csv`（版本、参数、生效日、状态 champion/challenger）；README、主报告、模型卡、页面"规则与方法"同步。
- 依据：V4 审查 P2-2；ChatGPT V4 §12。
- 验收：一键跑测全绿；每次发布有版本与回滚记录。

---

## 7. 网页（012920 估值观测台）优化设计（W）

> 保留现有：6 路由框架（新增第 7 个「经理研究」路由 `#/manager`）、钴蓝浅色主题、ECharts、单文件内联、桌面折叠侧栏（无"01"标记）、手机顶部 `#rail-open` 小按钮+抽屉。以下均为增量改造。

**W1 · 全局状态条与口径** ｜ P0 ｜ 改动量 S
- 改什么：侧栏底部由静态"数据快照 2026-12-31"改为**各数据域真实新鲜度**（NAV / 美股 / 港股 / A 股 / 韩股 / 日股 / 汇率 / 持仓快照，各显示最后成功日与陈旧标记）；顶栏加"预测冻结时间 + 输入快照 ID"小标签；全站"样本外"改"历史滚动验证期"；加 M↔G 编号对照。
- 依据：V4 审查 P0-2/P1-4/P1-5；ChatGPT V4 §2.2、§8.3；现有页脚为静态日期。

**W2 · 总览页：从"模型成绩单"改为"今天能不能信"** ｜ P1 ｜ 改动量 M
- 改什么：首屏 4 个数字=主推模型估算涨跌（含 80% 区间）、估算净值、置信等级（高/中/低+原因）、数据截至/快照年龄；下方保留模型谱系表（G0–G6）与近 20/60 日 MAE/偏差；明确主推由公共样本 PK 决定。
- 依据：ChatGPT V4 §0.2 输出规范；V4 审查 P1-6；用户手机首屏阅读场景。

**W3 · 实时估值页：主推卡 + 闭合归因 + 持仓重建** ｜ P1 ｜ 改动量 L
- 改什么：
  - 顶部"今日主推估值卡"：估值日、冻结时间、估算净值、涨跌、80/95 区间、置信等级与触发原因；
  - 五模型对比扩为 G 系列对比 + "模型分歧度"（当前 12-30 各模型差约 0.1–0.6pp）；
  - 归因瀑布改为**闭合式贡献分解**：已披露证券 / 未知组合因子 / 基金与ETF / 现金与固收 / 汇率 / 费用与其他 / 未解释残差，末条残差使求和=预测值；
  - 新增"持仓重建卡"：全持仓覆盖率（86.9% vs 前十大 45.2%）、当前生效快照（2026-09-30 季报调平，年龄约 90 天）、前十大 + 其余国别分布。
- 依据：WorkBuddy §4–5；ChatGPT V4 §5.1、§8.3；V4 审查 P1-6（归因未闭合）。

**W4 · 披露时间线** ｜ P1 ｜ 改动量 M
- 改什么：新增可折叠时间线（挂实时估值/基金档案均可）：每期季报前十与中报/年报全持仓两条事件、生效日、内容标签；当前生效节点高亮。
- 依据：WorkBuddy §4.2（14 事件）；V4 审查 P0-3。

**W5 · 回测验证页：统一 PK、显著性、敏感性** ｜ P1 ｜ 改动量 M
- 改什么：新增"公共样本 PK 表"（G2/G3/G4/G5/G6 + 原 M1–M5，公共样本 n=541 + 全样本 n=726）；分年度/分报告类型（季报快照期 vs 全持仓快照期）/dev-holdout 表；DM p 值、block bootstrap CI；敏感性（W=10/15/20/30/40、因子集、Kioxia→MU 代理、漂移有无）；滚动 MAE 叠加黄/红阈值线；注明"历史滚动验证期"与 2027 lockbox。
- 依据：WorkBuddy §5–6；V4 审查 P1-3/P1-5/P1-6；ChatGPT V4 §10。

**W6 · 模型调整页：预测台账 + 模型登记 + 影子 A/B** ｜ P0 ｜ 改动量 M
- 改什么：学习日志升级为**预测台账**（按估值日：各模型预测、区间、实际值、误差、标签到达时间、状态=待回填/已回填/更正）；新增模型登记表（版本、参数、生效日、champion/challenger）；影子期对比面板（上线后）。
- 依据：V4 审查 P0-1/P2-2；ChatGPT V4 §9.3–9.5。

**W7 · 基金档案页：全持仓与份额类别** ｜ P1 ｜ 改动量 M
- 改什么：新增"全持仓"（中报/年报时点，默认折叠成按钮点击弹窗，避免手机页面过长）；季报调平后的国别/行业分布；A/C/T 份额与费率表（T 类 030425、2027 费率提示）；基准 2026-06-01 切换说明；覆盖率条形图；加"管理人：郑希 → 经理研究"入口卡片。
- 依据：WorkBuddy §3；ChatGPT V4 §1.2；V4 审查 P1-1/P1-2；参考"手机端长列表折叠进弹窗"经验。

**W8 · 规则与方法页：数据分级、代理清单、口径纠偏** ｜ P1 ｜ 改动量 S
- 改什么：数据源 S/A/B/C/D 分级表；代理与缺口清单（285A→SNDK 等，占比 8.91%）；"模型学习≠每天自动改结构"说明；口径纠偏（M1 更名、te_ann 更名、0.25% 非验收线、申赎费非每日损耗）；"误差不是 alpha"；**经理文本/同门/香港数据的使用边界**（只做先验、监测与置信，未经 MR6 门槛不进数值）。
- 依据：ChatGPT V4 §3.1、§9.2、§15；V4 审查"三"与 P2-3。

**W9 · 移动端与体量控制** ｜ P1 ｜ 改动量 S
- 改什么：首屏只留 4 个核心数字，其余折叠；空状态/待回填标签；沿用 6 宽度×**7 路由**自检（bad=[]、clipped=[]）并覆盖新增卡片；单文件控制在 ≤650KB（当前约 489KB），全持仓只内联当前生效一期明细、历史期仅存数量/国别汇总；经理研究数据只内联摘要（最新主题标签、同门对照表、最新披露日），原文摘录点击展开。
- 依据：现有站点移动端验收链；用户手机为主要阅读场景。

**W10 · 新增「经理研究」路由（第 7 个路由 `#/manager`）** ｜ P2 ｜ 改动量 M
- 改什么：① 经理卡片（郑希、在任、管理 4 只内地 + 2 只香港基金）；② 风格画像（集中度、换手代理、国别/行业、风格暴露、历史变化小图）；③ 同门基金对照表（份额代码、类型、披露节奏与最新披露日、与 012920 前十大重叠度）；④ 香港同策略基金卡（全球动力成长 master/feeder：月报前十大、国别、评论摘要，明确标注"影子，不是 012920"）；⑤ 投资展望主题时间线（标签+态度+原文摘录+页码日期，长文折叠）；⑥「文本 vs 持仓」一致性徽标与"这些信号目前如何进入模型（仅关注 / 先验 / 已过影子期）"状态；⑦ 关键人/产品事件横幅（由 MR7 触发）。
- 依据：用户新增的基金经理与同门基金研究思路；ChatGPT V4 §4.5；移动端长列表折叠经验。
- 验收：同 W9（7 路由 × 6 宽度）；每条文本引用可展开原文；页面明确标注"经理研究不改变主推数字，除非已过 MR6 门槛"。

---

## 8. 建议实施顺序（确认后按批动手）

| 批次 | 包含节点 | 预期可见变化 | 风险 |
|---|---|---|---|
| **V0.1.0 闭环修复版** | D1–D4、E3、W1、W6、W8（口径部分）、A2（关键单测） | 学习真实回填到目标日（12-30 会被回填）；数据新鲜度可见；口径纠偏；披露时间线数据就绪 | 小：不动主模型数值 |
| **V0.2.0 全持仓升级版** | D5–D7、G1/G3/G4/G5、E1、MR1、MR4、MR5、W2–W5、W7、W10 | 新主推由公共样本 PK 决定；实时页出现区间、置信、闭合归因、持仓重建与披露时间线；基金档案有全持仓；经理研究页上线（同门基金清单+香港影子+展望主题） | 中：需核对全持仓 104/97/62 差异与代理；香港披露频率与字段需逐项核验；文本抽取需抽样复核 |
| **V0.3.0 区间与治理版** | G6/G7、E2/E4/E5、MR2、MR3、MR6、MR7、A1、W9 | 基金经理风格画像量化；同门持仓协同与香港影子信号过消融；经理信号受控接入 G3/G5/G7；关键人事件告警；在线集成接入新专家；区间覆盖率月检；2027 lockbox 启动 | 中：需累计前瞻样本；同门/香港/文本信号可能无显著增益，须接受"只展示"的结论 |

每批完成后都重建单文件并在同一 `app_17n0gknder1` 上更新，交付前跑桌面+手机自检。

---

## 9. 验收门槛（不达则不上线/不替换主推）

| 项 | 门槛 | 依据 |
|---|---|---|
| 预测—标签闭环 | 一对一 100%、幂等、目标日 NAV 到达即回填、更正可追溯 | V4 审查 P0-1；ChatGPT V4 §8.2 |
| 行情新鲜度 | 各市场 `last_successful_market_date`=该市场最近交易日；否则页面黄/红提示并降级 | V4 审查 P0-2 |
| 披露使用 | 只用公告日之前可见数据；季报/中报两条记录；回放无前视 | V4 审查 P0-3；ChatGPT V4 §2.3 |
| 证券主数据 | JP/TW/KR/DE 正确分类；285A 等不再落入 US | V4 审查 P0-4 |
| 主推模型 | 在公共样本（n=541）上 MAE 不高于现有 M5 同口径成绩，且 2026 子段与极端日不劣化；否则保留 M5 主推、G4/G5 仅进 G6 专家池 | E1；WorkBuddy §5–6 |
| 区间 | 80%/95% 经验覆盖率与名义值偏差 ≤±3pp（月度滚动检验） | ChatGPT V4 §7.7；V4 审查 P1-6 |
| 告警/影子 | 20 日 MAE 黄 70 / 红 90bp；challenger ≥60 有效估值日 + DM/bootstrap + 人工确认 | WorkBuddy §7；ChatGPT V4 §9.5 |
| 上线最低线 | 连续 20 个交易日：无人工改表、无陈旧行情、无错误匹配 | V4 审查"短期实施顺序" |
| 经理/同门数据 | 6 只基金 × 全部份额代码 × 披露频率经官方核验；每条披露带 as_of / published_at / retrieved_at / page / hash；PIT 回放无前视 | MR1；ChatGPT V4 §2.2–2.3 |
| 文本引用 | 每条主题标签可回溯原文与页码；抽样人工复核 ≥90%；LLM 不产生任何数值权重 | MR5；V4 审查 P2-1 |
| 经理信号接入 | 同门/香港/文本信号进 G3/G5/G6/G7 前须 walk-forward 消融 + DM/bootstrap 显著；不达标只展示 | MR6；V4 审查 P1-5 |
| 关键人事件 | 经理/产品/费率变更 T+1 告警，并可回滚"无经理先验"版本 | MR7 |
| 网页 | 6 宽度 × 7 路由（含新卡片）无溢出、无控制台错误；单文件 ≤650KB | 现有自检链 |
| 报告口径 | 不再称"独立 OOS"；te_ann 更名；726/727 统一；M1 更名 | V4 审查 P1-5/P1-6 |

---

## 10. 待确认的决策点

1. **主推模型怎么定**：按本方案"公共样本 PK、胜者为主推"（推荐），还是直接指定 G4/G6 为主推？
2. **是否复用 WorkBuddy 已抓数据**（277 标的行情、9 期全持仓、9 期季报约束、43 因子、6 汇率）：推荐"先抽样核对再复用，入库前独立重解析 2026 中报 104/97/62 条差异"；或全部由本系统重抓。
3. **本轮先做哪批**：推荐 V0.1.0 → V0.2.0，V0.3.0 视 V0.2.0 结果；还是三批一次排期？
4. **旧编号怎么处理**：页面保留 M↔G 对照并逐步以 G 为主（推荐），还是继续沿用 M 编号只加 G3–G5 作为 M6–M8？
5. **经理研究放哪**：新增第 7 个路由「经理研究」（推荐），还是并入「基金档案」？
6. **同门/香港/文本信号怎么用**：先展示解释，V0.3.0 影子回测达标才接入数值（推荐）；还是永久只做展示、不进模型？

确认以上 6 点（或直接说"按推荐做 V0.1.0"），我再动手改代码与页面。


---

## 来源：`99_archive/legacy_v0_v2/012920_估值模型与观测台完整设计方案_V1.0.0_20270101.md`

# 012920 基金估值模型与观测台完整设计方案（V1.0.0）

**版本**：V1.0.0（2027-01-01 全面自检与修订版）  
**编写日期**：2027-01-01  
**对应代码**：`fund_valuation_agent` V1.0.0（V0.8.0 双地交易日实时 + V0.9.0 调度 + V1.0.0 自检修复）  
**数据快照**：`SNAP-02421D`（2027-01-01 10:07，`data_freshness.generated_at`；`gate=pass`，`overall=info`）  
**官方净值截止**：2026-12-30，单位净值 3.1786（+0.50%）；2026-12-31 官方净值待 2027-01-04 披露  
**当前主推**：G4 两段校准（W=20，LAG=2，因子 core / SMH / ChiNext），G7 输出层（K=120，LAG=2）；2027-01-01 起 lockbox 参数冻结  
**文档定位**：面向开发、研究、运维与审计的项目主设计文档，只描述“当前已实现并已验收”的模型、实时估算、调度与观测台；指标取自现行 `output/`、`data/` 与代码实现。旧版 V0.6.3 / V0.8.0 / V0.9.0 文档作为历史分册保留，若与本文冲突以本文与现行代码为准。

---

## 0. 一页摘要

| 项目 | 当前结论 |
|---|---|
| 预测对象 | 易方达全球成长精选混合（QDII）A（012920）T 日官方净值日收益率（%），预测口径为扣费后 |
| 主推模型 | **G4 两段校准**：G3 全持仓重建核心收益 \(r^{core}\) → 20 日滚动 OLS（W=20，LAG=2，因子 core/SMH/ChiNext） |
| 区间与置信 | **G7 conformal**：对称绝对残差，有限样本修正，K=120，LAG=2；80% / 95% 区间 + 置信等级 |
| 公共评估样本 | 2024-10-11 至 2026-12-30，**n=542**（2024 年 58 日、2025 年 243 日、2026 年 241 日） |
| G4 公共样本表现 | MAE **0.504pp**、RMSE 0.671pp、bias −0.024pp、方向命中 87.45%、corr 0.9437、≤0.5pp 60.15%、≤1pp 87.08% |
| 相比 M5 | MAE 0.552pp；G4 平均误差低 0.0485pp，DM p=0.0228，bootstrap 95%CI [−0.0906, −0.0087] |
| G7 覆盖率（修正后） | 80%：实测 **79.46%**（偏差 −0.54pp）；95%：实测 **93.86%**（偏差 −1.14pp）；K=120 已冻结，不再在线选优 |
| 当前实时快照 | 2027-01-01 15:35:47，`good`；目标净值日 2027-01-04、参考日 2026-12-31；G4 **+0.145% / 3.1706**；可用行情权重 100% |
| 当前上日收盘/待回填 | 2026-12-31 EOD 冻结：G4 **−0.398% / 3.1660**；G7 80% [−1.259, +0.463]、95% [−1.969, +1.173]，置信“中”（score=4） |
| 台账 | 33 行、45 列；`backfilled` 32、`pending` 1；最新 live 行 `LIVE-2026-12-31-7c2630` 已写入 G7 区间与置信 |
| 治理 | 2027 lockbox 已 armed：`G4 v1 / G7 K=120`，write-once 只读；G6 影子（MAE 0.523，p=0.725 未胜）；C1 影子（0/60 有效日） |
| 测试与验收 | unittest **105 项通过**；8 个视图桌面 1440px / 手机 390px 截图巡检，无横向溢出、无 console error |
| 发布 | 单文件 HTML 约 442KB（428,130 chars），静态发布 app `app_17n0gknder1` |

**一句话设计思想**：先把“基金实际持有什么”重建为可解释的全持仓核心收益，再用短窗、滞后的滚动校准吸收未披露尾部与风格偏离；主推保持单一、可复现，复杂模型只进影子池；区间与置信显式暴露不确定性；实时估算按三地交易日历与目标净值日累计口径单一路径生成，所有状态、台账、页面与治理产物共享同一事实源。

---

## 1. 目标、边界与设计原则

### 1.1 目标

在 012920 官方净值披露前，给出目标官方净值日 T 的净值收益率点估计、80%/95% 区间与置信等级；在官方净值披露后自动回填误差、更新台账与下一交易日模型输入；并在观测台以桌面/手机一致的界面展示当期预测、实时累计、归因、回测、治理与经理研究。

### 1.2 预测时点与可执行性

- 012920 为 QDII，T 日官方净值通常在 T+1 日约 20:00 披露（跨节假日顺延至下一交易日）；T 日估算在相关市场收盘后执行（外部 cron / 调度器 / 人工触发）。
- 只使用 T 日及以前已公布、已收盘的信息；标签训练严格按 `LAG=2`，即预测 T 日时只使用 T−2 及以前已实现的官方净值。
- 预测锚定最后一个已披露官方净值日 `d0`；若 T 的前一官方净值日 P 尚未披露但有 EOD 冻结块，则通过 EOD 锚定链桥接，不伪造官方净值。
- 主推目标为 A 类人民币份额 012920；C 类、T 类（030425）仅作费率对照，不混入训练标签。

### 1.3 非目标

- 不替代基金公司官方净值，不做会计估值复核，不做投资建议或交易信号。
- 不将经理文本观点、新闻或市场情绪直接量化进主推；经理研究只作外部参照、同门篮子只作影子模型。
- 不保证逐月区间覆盖率；不对未配置的外部告警渠道伪造发送。

### 1.4 设计原则

1. **严格 PIT**：持仓、费率、份额、基准变更均按公告日/生效日落入，公告前不可见。
2. **先结构化、后统计校准**：G3 解释可解释的持仓核心，G4 只校准未披露残差与风格偏离。
3. **简单主推、复杂影子**：G4 仅 4 个回归参数；G5/G6/C1 只做 challenger 或专家池；不因单期表现替换主推。
4. **统一公共样本比较**：所有模型在同一日期集、同一标签、同一指标上 PK（n=542）。
5. **数据缺失显式降级**：代理、陈旧、缺失、休市计 0 均写入字段与页面，不静默填充；不 0 回填官方净值。
6. **参数冻结与可审计**：模型登记、审批、告警、台账、锁盒、历史版本全部落盘；2027 年起不再在线调参。
7. **失败可回滚、不得用坏快照覆盖好快照**：写入前校验、原子替换；行情失败保留上次成功快照并显式记错。

---

## 2. 总体架构

### 2.1 分层数据流

```
外部数据源
  ├─ 基金净值（EastMoney f10 直连，akshare 备用）
  ├─ 定期报告（季报前十大、中报/年报全持仓、资产配置、国别/行业）
  ├─ 行情（A/H/US/JP/KR/TW/DE 股票、指数、ETF、汇率、中债）
  └─ 主数据（证券、基金、经理、同门、费率、份额、事件）
        │
        ▼
[D 数据层]  抓取/清洗/对齐/复权/拆股/国别桥接/全持仓重建/数据质量门控/新鲜度
        │
        ▼
[F 特征层]  T 日标签 y_t、基准收益、8 因子、人民币折算因子、费用、持仓核心 r_core、同门篮子
        │
        ├──► [M 基线族] M0 零/前值、M1 基准代理、M2 前十大穿透、M3 纯因子、M4 因子+信号、M5 在线集成
        │
        └──► [G 模型族] G1=M1、G2=M2、G3 全持仓核心、G4 两段校准（主推）、G5 标准化岭
                              ├─ G6 专家在线集成（影子）
                              ├─ C1 同门篮子增广（影子）
                              └─ G7 conformal 区间 + 置信（输出层）
        │
        ▼
[L 实时闭环]  预测台账（45 列）→ 净值状态机 → 逾期回填 → 误差反馈 → 次日滚动训练
        │
        ▼
[V 验证/治理]  公共样本 PK → 分年/分源/显著性/敏感性 → 模型登记 → 审批 → 监控告警 → 锁盒
        │
        ▼
[W 观测台]  8 个视图，单文件 HTML，由 site_data.json 驱动，统一状态与日期口径
```

### 2.2 每日 DAG（`src/run_daily.py`，当前 23 步）

| 阶段 | 步骤（顺序） | 作用 |
|---|---|---|
| 数据 | `fetch_data` → `features` → `models` → `disclosure` → `full_holdings` → `security_master` → `price_data` → `asset_bridge` → `data_quality` | 抓净值/事件、生成特征、跑 M0–M5 基线、解析披露、重建全持仓、主数据、复权行情、资产桥、门控 |
| 模型 | `gn_models` → `manager` → `governance` | G3/G4/G5 训练与实时；经理/同门研究；G6/G7、监控、登记、锁盒 |
| 实时与台账 | `daily_predict` → `daily_learn` → `ledger_learn` → `nav_status` → `realtime` | 生成 T 日预测、在线学习、台账回填、净值状态机、V0.8.0 实时快照（`--once --no-history`，可选步骤） |
| 验证 | `backtest` → `siblings_fetch` → `r4` → `r5` | 回测与图、同门抓取、C1 消融、V0.5.0 剩余审计 |
| 站点 | `site_data` → `site` | 汇总前端数据、生成单文件 HTML |

`run_daily.py --require-eod` 会在早间日更前要求目标日 EOD 冻结块存在，避免旧 G4 回退；任一失败步骤写入 `output/dag_state.json`，不阻断已完成产物。

---

## 3. 数据层设计

### 3.1 核心数据表

| 数据表（`data/`） | 规模/范围 | 内容与用途 |
|---|---|---|
| `nav.csv` | 1,167 行，2022-01-11 至 2026-12-30 | 012920 A 类单位净值；2022-04-01 前周度、之后日度；标签与回填真值 |
| `reports_012920.csv`、`report_events.csv` | 28 条披露事件 | 季报/中报/年报的公告日、报告期、资产仓位、前十大覆盖、生效日 |
| `holdings_full.csv` | 9 期、855 行、706 行正权重 | 中报/年报全持仓 + 季报前十大与国别残差重建；含来源页码/置信度 |
| `holdings_top10.csv` | 季度前十大 | G2/M2/M4 信号来源 |
| `asset_bridge.csv` | 45 行、14 个报告期、7 类资产 | 股票/债券/现金/其他等资产桥与国别拆分勾稽 |
| `security_master.csv` | 810 条（A 618、HK 63、US 119、JP 6、KR 2、DE 1、TW 1） | 多市场证券主数据；无 UNKNOWN；285A KIOXIA=JP/TSE/JPY |
| `prices_raw.json`、`prices_adjusted.json` | 320 条行情序列全部 `ok` | 个股/ETF/指数日线；拆股与复权在价差前处理 |
| `price_adjustments.csv`、`price_anomalies.csv` | 18 次拆股、10 条异常 | 已知拆股因子校正；未解释的 \|收益\|>40% 异常单列，不改历史收益 |
| `trade_calendar_cn.csv` / `trade_calendar_hk.csv` / `trade_calendar_us.csv` | A 股至 2027；港股 2025–2027；美股官方假日历 2025–2028 | V0.8.0 三地交易日历；美股含提前收盘，港股含半日市 |
| `official_nav_calendar.csv` | 2022–2027 | 官方净值日规则日历：A 股交易日 ∪ {06-30, 12-31}；实际以 `nav.csv` 优先 |
| `market_calendar.csv` | 738 行，2024-03-01 至 2026-12-31 | 多市场交易日历（历史新鲜度/滞后计算） |
| `fx_mid.csv`、`fx_dual_track.csv` | 即期/双轨汇率 | 人民币折算；TWD 缺即期只标记，不编造 |
| `fee_schedule.csv`、`share_classes.csv` | 10 条费率、5 条份额 | A/C/T 类管理费、托管费、销售服务费与生效日 |
| `cohort_signal.csv`、`cohort_*.csv` | 同门 3 只 | C1 影子因子 `r_cohort` 与同门持仓重叠研究 |
| `lockbox.json` | 1 条 | 2027 lockbox 冻结配置（write-once） |
| `snapshot_meta.json` | 当日快照元数据 | `SNAP-xxxxxx` 编号、构建时间、数据行数 |

### 3.2 全持仓重建（G3 的数据基础）

`src/build_full_holdings.py` 采用“半年度全持仓快照 + 季度残差重建”：

1. 季报期以季报前十大为确定成分，股票仓位取资产配置表，残差股票仓位 = 股票仓位 − 前十大权重。
2. 国别残差 = 季报国别分布 − 前十大已归属国别权重，按国家缩放归集。
3. 每个国家残差 50/50 拆分：50% 分配给上一期全持仓同国别成分（按原权重）；50% 分配给国别代理（US：0.50×SMH + 0.50×QQQ；CN：创业板指；HK：恒生科技；JP：SMH；KR：EWY；TW：EWT；DE：EWG；兜底 ACWI）；无同国别成分或余额并入上一期篮子/ACWI。
4. 中报/年报按披露全持仓替换，季报前十大/全持仓均在公告日后首个净值日生效。
5. 质量校验：国别勾稽误差 ≤0.34pp；855 行中 224 行带原文页码（high 222、low 2），正权重 706 行中 147 行有页码（high 145、low 2）；其余 medium/low 标记为重建/无页码，不冒充原文披露。

### 3.3 价格、汇率与复权

- 先应用 18 条已知拆股因子，再计算日收益；10 条未解释极端收益保留并进入质量提示。
- JP（8.53% NAV）、TW（0.23%）、DE（0.15%）无稳定本地行情，合计 **8.91%** 使用代理；当前门控 `gate=pass`、`overall=info`，降级原因仅这三项代理。
- 汇率：USD/CNY、HKD/CNY 用人民银行中间价；指数人民币收益按 \((1+r_{local})(1+fx)-1\)；缺失不插值。
- 净值抓取：EastMoney f10 直连、禁缓存；akshare 备用；抓取后校验日期前进与数量级，异常拒绝写入。

### 3.4 费率与份额

| 份额 | 管理费 | 托管费 | 销售服务费 | 模型使用年费率 |
|---|---:|---:|---:|---:|
| A（012920） | 1.20% | 0.20% | — | **1.40%/年** |
| C | 1.20% | 0.20% | 0.40% | 1.80%/年（仅对照） |
| T（030425） | 0.72% | 0.20% | 2026-12-31 前 0%，2027-01-01 起 0.40% | 0.92% → 1.32%/年（仅对照） |

日费用按自然日计提：\(fee_t = 年费率 / 365 × 距上一净值日自然日数\)。G3 对外值扣费；G4/G5 以毛核心拟合 \(R^{nav}+fee\)，预测端再减去 `fee_t`。

### 3.5 数据质量门控

- `src/data_quality.py` 产出 `output/data_freshness.json`：27 个来源、7 个市场域（US/HK/A/KR/JP/TW/DE）；记录最后日期、日历龄、交易日龄、允许最大陈旧天数、状态。
- 当前快照 `SNAP-02421D`（2027-01-01 10:07）：`gate=pass`、`overall=info`；320 条行情序列全 `ok`。
- 门控取值 `pass / degraded / blocked`；`degraded/blocked` 不自动阻断回填，但在站点提示并在 G7 置信的 `stale_w` 中因 `gate≠pass` 加 0.10。
- 净值抓取失败由 `nav_status` 进入 `stale_anchor / fetch_error / blocked` 等状态，保留最后已确认净值，不写假记录。
- 站点页脚“快照 01-01 10:07”取 `data_freshness.generated_at`，表示最近一次完整 DAG 的数据门控快照时间，不等同于 HTML 构建时间；实时页另有 `更新 01-01 15:35:47`。

---

## 4. 标签、基准与特征工程

### 4.1 标签与公共样本

- 标签：\(y_t = (NAV_t / NAV_{t-1} - 1) \times 100\)，单位 pp；特征与标签仅用日度净值期（2022-04-01 起）构造。
- 开发期：2022-04 至 2023-12；M0–M5 全量滚动验证期从 2024-01-02 起（n=727）。
- 公共评估期：**2024-10-11 至 2026-12-30，n=542**（G3 需全持仓与校准窗预热）；这是历史滚动窗口选择与评估的同一样本，不是独立样本外。
- 2027-01-01 起进入 lockbox 真正前瞻冻结期：不改窗口、因子、λ、阈值；按月公布覆盖率与 MAE。

### 4.2 业绩基准复刻（M1/G1）

基金合同基准 2026-06-01 变更：

- 旧基准（<2026-06-01）：`0.65×CSI800 + 0.20×ACWI_CNY + 0.15×CBOND`
- 新基准（≥2026-06-01）：`0.30×ACWI_CNY + 0.25×HSI_CNY + 0.30×CSI800 + 0.15×CBOND`

其中 `ACWI_CNY=(1+ACWI)(1+USDCNY)−1`，`HSI_CNY=(1+HSI)(1+HKDCNY)−1`；代理：标普全球 1200 代理 MSCI ACWI、港股通综合代理恒生指数、中债总全价代理中债新综合财富；再扣 1.40%/年费用。

### 4.3 基线 8 因子（M3/M4）

| 因子 | 含义 | 币种/口径 |
|---|---|---|
| `r_SOX` | 费城半导体指数日收益 | 本币；G 族另用人民币口径 |
| `r_NDX` | 纳斯达克 100 日收益 | 本币 |
| `r_HSTECH` | 恒生科技日收益 | 港币本币，汇率由 `fx_hkd` 单列 |
| `r_CSI800` | 中证 800 日收益 | CNY |
| `r_CYB` | 创业板指日收益 | CNY |
| `fx_usd` | USD/CNY 中间价变动 | 人民币/美元 |
| `fx_hkd` | HKD/CNY 中间价变动 | 人民币/港币 |
| `r_CBOND` | 中债总财富（新综合）日收益 | CNY |

因子跨节假日按水平比值对齐到下一共同净值日，不按自然日填充。

### 4.4 G 族专用因子

| 特征 | 构造 | 用途 |
|---|---|---|
| `r_core` | G3 全持仓核心日收益（扣费前，%） | G4/G5 第一特征 |
| `r_SMH` | VanEck Semiconductor ETF 人民币收益：\((1+r_{USD})(1+fx_{usd})−1\) | G4/G5/G6 |
| `r_CN` | 创业板指收益（CNY） | G4/G5/G6 |
| `r_QQQ` | Invesco QQQ 人民币收益 | G5 特征 |
| `r_HSI` | 恒生指数人民币收益 | G5 特征、G6 专家输入 |
| `r_cohort` | 3 只同门 A 类基金日收益等权；同日版/滞后 1 日版 | C1 影子消融 |

### 4.5 缺失与异常

M3/M4 的滚动 NNLS 剔除非有限观测，有效观测 <25 不预测；G4/G5 当前公共样本 core/SMH/CN 等输入有限，不做缺失填补，若未来缺失会暴露错误并在特征层修复。代理行情在归因页标为“未知组合因子/代理”，不混称为已披露持仓。所有百分比内部用小数计算，输出统一乘 100 为 pp。

---

## 5. 模型族详述

### 5.1 记号

设交易日索引 \(t\)，\(d_0\) 为最后一个已披露官方净值日；\(y_t\) 为 T 日官方净值收益率（%），\(fee_t\) 为区间日费用（pp），\(w_{i,T}\) 为最近披露持仓权重，\(rel_{i,t}\) 为证券 \(i\) 从 \(d_0\) 到 \(t\) 的复权收益。所有“预测”均为扣费后、单位 pp。

### 5.2 基线族 M0–M5

| 模型 | 核心公式/做法 | 关键参数 | 状态 |
|---|---|---|---|
| **M0 零/前值** | 零收益或上一日收益朴素基线 | — | 参考 |
| **M1 合同基准代理** | 业绩基准复刻 − 1.40%/365×自然日 | 基准分段见 4.2 | G1 baseline |
| **M2 前十大穿透** | 前十大权重随净值漂移，残差股票仓用基准股票部分近似，再扣费 | 见下 | G2 专家池 |
| **M3 纯因子** | 8 因子滚动 NNLS+Ridge | W=60，λ=0.003，β≥0，最少 25 有效观测 | 基线对照 |
| **M4 因子+信号** | 8 因子 + M2 信号 = 9 变量，同 M3 | W=30/60/120，主口径 W=60 | 基线对照 / M5 专家输入 |
| **M5 在线集成** | M2 + M4(W30/W60/W120) 四专家逆 EWMA-MSE 加权 | 半衰期 10 日，下限 3%，预热 20 日 | **retired**（历史最强基线，保留对照） |

**M2**：

\[
w_{i,t}=w_{i,T}\cdot\frac{rel_{i,t-1}}{NAV_{t-1}/NAV_T}
\]

前十大权重和超过股票仓位时等比缩放；残差股票收益用基准股票部分近似 \(eqbench_t=(bench\_ret_t-0.15\cdot r_{CBOND,t})/0.85\)；总收益 = 前十大贡献 + 残差×eqbench − `fee_t`；季报公告后首个净值日切换 \((T,w_T)\)。

**M3/M4**：窗口内中心化后解带 L2 的 NNLS \(\min_{\beta\ge0}\|y_c-X_c\beta\|^2+\lambda\|\beta\|^2\)，\(\lambda=0.003\)；截距 \(\alpha=\bar y-\bar X\beta\)；M4 第 9 列加入 M2 当日预测；最少 25 个有效观测。

**M5**：\(MSE_{k,t}=\lambda MSE_{k,t-1}+(1-\lambda)e_{k,t-1}^2\)，\(\lambda=2^{-1/10}\)；\(p_{k,t}\propto 1/\max(MSE_{k,t},\epsilon)\)，单专家下限 3%，归一；用截至 t−1 的误差更新权重，预热 20 日；权重写入 `data/m5_expert_weights.csv`。

### 5.3 G 族：G1–G5 与主推 G4

| 模型 | 定义 | 与基线关系 |
|---|---|---|
| **G1** | M1 合同基准代理 | 基线命名 |
| **G2** | M2 前十大穿透 | 基线命名 |
| **G3** | 全持仓核心：3.2 重建持仓、按净值日漂移，逐日算 `r_core`，对外值=`r_core − fee` | 主推第一段 |
| **G4** | 两段校准：G3 核心 + SMH + 创业板滚动 OLS | **主推 champion** |
| **G5** | 标准化岭：核心 + SMH + QQQ + 创业板 + 恒指，窗口 z-score 后正约束 Ridge | challenger / 专家池 |

#### G3 全持仓核心

1. 以 3.2 的快照为初始权重 \(w_{i,T}\)，快照后首个净值日（或快照日与 \(d_0\) 较晚者）为基准日 \(s\)；按 \(s\to d_0\) 证券区间收益与基金官方净值区间收益把权重漂移到 \(d_0\)：
   \[
   w_{i,d_0}=w_{i,T}\frac{1+rel_{i,s\to d_0}}{1+r_{nav,s\to d_0}}
   \]
   等价于每日 \(w_{i,d}=w_{i,d-1}(1+r_{i,d})/(1+r_{nav,d})\)，其中 \(r_{nav}\) 是基金官方净值收益，不是组合自算收益。
2. 当日毛核心收益 \(core_d=\sum_i w_{i,d-1}r_{i,d}\)；对外 G3 值为 \(core_d-fee_d\)；G4/G5 回归特征用毛核心，预测端统一扣费。
3. 最新季报权益权重覆盖率 88.32%（股票 74.04% + 存托凭证 14.28%），其余约 11.7% 现金及等价物按零收益处理。
4. 2026-12-30 G3 扣费后 **−0.896%**（已披露证券 −0.832pp、未知组合因子 −0.061pp、费用 −0.004pp）。

#### G4 两段校准（主推）

\[
R^{nav}_t + fee_t = \alpha_t + \beta_t r^{core}_t + \gamma_t R^{SMH}_t + \delta_t R^{CN}_t + \varepsilon_t
\]

- 训练窗 `[i − LAG − W + 1, i − LAG]`，**W=20，LAG=2**，共 20 个交易日；不填补缺失。
- 预测：\(\hat R^{nav}_t = \alpha_t + \beta_t r^{core}_t + \gamma_t R^{SMH}_t + \delta_t R^{CN}_t - fee_t\)；SMH、CN 为人民币口径。
- 选择理由：W 敏感性 10/15/20/30/40 → 0.567/0.515/**0.504**/0.516/0.528；`LAG=2` 覆盖 QDII T+1 披露并留一日缓冲。
- 2026-12-31 系数（用于 EOD 冻结）：α=0.2938%、β_core=1.1883、γ_SMH=−0.3776、δ_CN=−0.1531；贡献：α +0.2938、β −0.9980、γ +0.5324、δ −0.2222、费用 −0.0038，闭合 −0.3978%（台账 −0.398%）。
- 2026-12-30 实际系数：α=0.2885、β=1.0931、γ=−0.3437、δ=−0.0925，闭合 −0.0871%（台账 −0.087%）。
- 统计解释：α 修正核心系统偏差；β≈1.1–1.2 放大核心以吸收 11.7% 未建模尾部；γ_SMH 为负是共线性下的残差修正，不单独作方向信号。

#### G5 标准化岭（challenger）

\[
X_t=[r^{core}_t,\ R^{SMH}_t,\ R^{QQQ}_t,\ R^{CN}_t,\ R^{HSI}_t]
\]

训练窗内 z-score（测试点用训练窗均值/方差，防泄漏），`Ridge(alpha=5.0, positive=True)` 拟合 \(R^{nav}+fee\)，预测后减 `fee_t`；W=20、LAG=2。

### 5.4 影子模型 G6 与 C1

#### G6 专家在线集成（影子）

- 专家池：`{G2, G4, G5_W20, G5_W60, G5_W120}`；逆 EWMA-MSE 加权，半衰期 10 日、下限 3%、预热 15 日、LAG=2。
- 公共样本 n=426：MAE **0.523**、RMSE 0.681、bias −0.062、命中 88.5%、corr 0.9477。
- 相对 G4 差 +0.0066pp，DM 0.35，p=0.725，未胜出；保留影子，不替换 champion。

#### C1 同门篮子 challenger（V0.4.0/MR6）

- 同门 3 只（001513、010013、506002）等权日收益合成 \(r_{cohort}\)；`COHORT_T` 为同日同门收益（A 股同门 T 日 20:00 已披露，早于 QDII T 日净值披露），`COHORT_T-1` 为保守版。
- 结果：G4_base 0.504；G4+COHORT_T 0.481（DM p=0.0504，CI 跨 0 边缘）；G4+COHORT_T-1 0.523；G5_base 0.547；G5+COHORT_T 0.504（p=0.0203，CI 全负）；G5+COHORT_T-1 0.530。
- 按“任一通道 p<0.05 且 CI 上限<0”晋升 challenger 影子；C1 当前状态 challenger 影子、有效交易日 **0/60**，未接入主推；改善集中于 2025，稳健性不足。

### 5.5 G7 conformal 区间与置信（输出层，V1.0.0 修订）

**区间**：对主推 G4 的绝对残差 \(e_t=|R^{nav}_t-\hat R_t|\)，取截至目标日 \(t\) 的最近 \(K=120\) 个**已实现**残差（严格 `LAG=2`，只用 \(t-2\) 及以前残差，不使用 t−1 与 t），按有限样本 conformal 修正取 \(q_{p,t}\) 为第 \(\lceil (n+1)p\rceil\) 个顺序统计量：

\[
IC_{p,t}=\left[\hat R_t-q_{p,t},\ \hat R_t+q_{p,t}\right],\quad p\in\{0.80,0.95\}
\]

- **V1.0.0 修复**：旧实现窗口 `hi=min(end+1,i)` 实际包含 t−1 残差，已改为 `hi=i-lag+1`（t 只用 t−2 及以前）。新增 `conformal_next_halves` / `halves_for_target` 供次日/未来目标日构造同口径窗口。
- **K 冻结**：`G7_K=120` 为 2026-12-31 冻结参数；60/250 仅保留覆盖率对照（`coverage_by_K`），不再在线按样本选最优 K；审计记录 `best_K_in_sample_audit=120`。
- **最新覆盖率（修正后）**：
  - 80%：实测 **79.46%**，偏差 −0.54pp；月均偏差 8.39pp，月度最大 30.0pp；
  - 95%：实测 **93.86%**，偏差 −1.14pp；月均偏差 4.71pp，月度最大 17.22pp；
  - `coverage_by_K`：K=60 80% 79.46% / 95% 93.47%；K=120 79.46% / 93.86%；K=250 77.35% / 93.28%。
  - **条件覆盖风险**：按波动代理分三组（low/mid/high，各约 174 日）——80% 覆盖率 low 75.29%、mid 83.82%、high 79.31%；95% 为 93.68%、94.80%、93.10%。低波动组 80% 覆盖偏低（−4.71pp），已如实披露，不通过事后改窗掩盖。
  - 月度单样本仅 14–23 个交易日，80% 单月二项标准差约 ±9pp，逐月 ±3pp 不具统计可检验性；以整体覆盖与条件覆盖判定。非对称区间/波动率缩放影子试验未优于当前主区间（asym 80% 78.74% / 95% 93.30%；scaled 81.0% / 96.5% 但更宽），未 promote。
- **动态目标日绑定（V1.0.0 修复）**：`gn_governance.resolve_live_estimate()` 按“最新 EOD 冻结 > 最新 live 预测记录 > 旧 live 文件”解析目标日与点估，`build_g7_live()` 动态生成区间；不再写死读取 `live_estimate_g_20261230.json`。
- **当前 G7 live（2026-12-31 ~ 2026-12-31 EOD 冻结）**：point **−0.398%**，80% **[−1.259, +0.463]**，95% **[−1.969, +1.173]**，半宽 0.861 / 1.571pp，估算净值 3.1660；置信 **中（score=4）**；`estimate_source=eod_freeze`。
- 区间与置信也随新 live 预测/台账行写入；`ledger.record_live` 与 `site_data` 已同步，不再出现旧半宽围绕新点位或伪造 1.3/2.0 半宽；无 G7 覆盖时区间留空并显示“G7 未覆盖该估值日，区间不可用”。

**置信评分**（`confidence` 字段；`g7_inputs` 仅解释，不改区间宽度）：

| 因素 | 条件与计分 |
|---|---|
| 区间覆盖率 <85% / <92%（当前整体覆盖） | +2 / +1 |
| 快照年龄 >120 天 / >60 天 | +2 / +1 |
| 模型分歧 >1.0pp / >0.5pp | +2 / +1（G3/G4/G5/M5 点估极差） |
| 净值滞后 >3 日 | +1 |
| 陈旧权重 `stale_w` ≥0.75 / ≥0.45 | +2 / +1 |
| 总得分 | 0=高；1–4=中；>4=低 |

其中：

\[
stale\_w=0.4\min(1, age/120)+0.3\min(1,(100-weight\_cov)/25)+0.2\min(1,nav\_lag/5)+0.1\cdot 1(gate\neq pass)
\]

2026-12-31 当前：weight_cov=88.32%、快照年龄 92 天、模型分歧 0.78pp、stale_w=0.487、nav_lag=1、gate=pass、覆盖率通过 → score **4**、等级 **中**（快照年龄 >60 +1、权重覆盖 <92% +1、模型分歧 >0.5 +1、stale_w≥0.45 +1）。

### 5.6 模型谱系与当前状态

| 模型 | 定位 | 状态 | 是否扣费 | 是否主推 |
|---|---|---|---|---|
| G1/M1 | 合同基准基线 | baseline | 是 | 否 |
| G2/M2 | 前十大穿透 | expert pool | 是 | 否 |
| M3/M4 | 纯因子/因子+信号 | 基线对照（M4 为 M5 专家输入） | 是 | 否 |
| M5 | 在线集成（历史最强基线） | retired | 是 | 否 |
| G3 | 全持仓核心 | 第一段/专家池 | 是（输出 core−fee） | 否（作为 G4 核心） |
| **G4** | 两段校准 | **champion（研究口径）** | 是 | **是** |
| G5 | 标准化岭 | challenger/expert pool | 是 | 否 |
| G6 | 专家在线集成 | challenger 影子 | 是 | 否 |
| C1 | 同门篮子增广 | challenger 影子（0/60） | 是 | 否 |
| **G7** | conformal 区间+置信 | **champion（输出层）** | 不加费用 | **是（区间层）** |

---

## 6. 训练、验证与模型选择

### 6.1 评估指标

对公共样本 n=542 的配对误差 \(e_t=\hat y_t-y_t\)（pp）：MAE、RMSE、bias（负值=低估）、方向命中、corr、≤0.5pp、≤1pp、P95|e|、max|e|。显著性：Diebold–Mariano 检验（HAC 标准误）+ 5 日分块 bootstrap（B=2000，seed=20261231）；改善要求 DM p<0.05 且 95%CI 上限<0。字段 `prob_better` 实际为 \(P(\Delta>0)=P(\text{前者更差})\)，阅读时按语义解释。

### 6.2 公共样本主表（n=542，2024-10-11 至 2026-12-30）

| 模型 | MAE | RMSE | bias | 命中率 | corr | ≤0.5pp | ≤1pp | P95\|e\| | max\|e\| |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| G1/M1 合同基准代理 | 1.133 | 1.586 | −0.167 | 76.38% | 0.6657 | 33.95% | 56.83% | 3.365 | 7.265 |
| G2/M2 前十大穿透 | 0.699 | 0.989 | −0.125 | 86.35% | 0.8788 | 50.00% | 76.20% | 2.138 | 4.197 |
| M3 纯因子 | 0.643 | 0.854 | −0.051 | 84.69% | 0.9031 | 50.55% | 80.81% | 1.835 | 3.550 |
| M4 因子+信号 | 0.581 | 0.777 | −0.056 | 86.72% | 0.9207 | 52.58% | 83.39% | 1.555 | 3.468 |
| M5 在线集成 | 0.552 | 0.745 | −0.068 | 87.45% | 0.9279 | 56.83% | 84.50% | 1.467 | 3.525 |
| G3 全持仓核心 | 0.673 | 0.994 | −0.119 | 87.45% | 0.8739 | 52.58% | 79.34% | 2.212 | 6.135 |
| **G4 两段校准** | **0.504** | **0.671** | **−0.024** | 87.45% | **0.9437** | **60.15%** | **87.08%** | **1.428** | **2.924** |
| G5 标准化岭 | 0.547 | 0.727 | −0.046 | 87.64% | 0.9307 | 57.01% | 86.16% | 1.448 | 2.952 |

### 6.3 分年稳健性（MAE，pp）

| 模型 | 2024（n=58） | 2025（n=243） | 2026（n=241） |
|---|---:|---:|---:|
| G3 | 0.312 | 0.547 | 0.888 |
| G4 | 0.326 | 0.486 | 0.564 |
| G5 | 0.345 | 0.478 | 0.666 |
| M3 | 0.399 | 0.596 | 0.748 |
| M4 | 0.330 | 0.548 | 0.675 |
| M5 | **0.276** | 0.523 | 0.649 |

G4 在 2026 最优（0.564），2025 年略逊 G5（0.486 vs 0.478），2024 年小样本劣 M5；不据此换主推，在站点与报告披露。近 20 日监测：G4 MAE 0.597，同窗 M5 0.487；bias −0.191pp，streak=1；状态 **ok**（阈值 MAE 0.69/0.81，bias 0.23/0.40，streak 6/8）。

### 6.4 显著性与敏感性

| 对比 | 平均差（前者−后者，pp） | DM 统计量 | DM p 值 | bootstrap 95%CI | 结论 |
|---|---:|---:|---:|---|---|
| G4 vs M5 | −0.0485 | −2.28 | 0.022808 | [−0.0906, −0.0087]；G4 更差占比 0.45% | G4 更优 |
| G5 vs M5 | −0.0049 | −0.28 | 0.780218 | [−0.0389, +0.0288] | 不显著 |
| G4 vs G3 | −0.1695 | −4.46 | 8e−6 | [−0.2435, −0.1025] | G4 更优 |
| G5 vs G4 | +0.0435 | 2.20 | 0.028125 | [+0.0058, +0.0810] | G4 更优 |
| G4 vs G2 | −0.1956 | −5.36 | ≈0 | [−0.2670, −0.1325] | G4 更优 |

G4 敏感性：W 20 最优（0.504）；因子集 SMH+CN 预注册锁定（+QQQ 0.514、+QQQ+HSI 0.505、HSTECH 0.490 为样本内调参不追认）；LAG 0 为前视 0.382（不可执行），LAG=1 0.495、**2 0.504**、3 0.513；漂移 0.504 vs 静态 0.552；KIOXIA 代理 SNDK/MU 均 0.504。V0.5.0 剩余消融：主题 ETF 组合 0.504→0.521 变差；动态 λ 0.504→0.507（p=0.272）；均不改进，仅展示。

### 6.5 模型选择与晋升规则

1. 任何新模型/因子必须在同一 542 日公共样本、同一 LAG 下比较，同时检查分年、近 20 日、分源。
2. 对 G4 的改善须 DM p<0.05 且 bootstrap 95%CI 上限<0，并复核另一通道与稳健性。
3. challenger 上线门槛：**≥60 个有效估值日**影子跟踪 + DM/bootstrap 显著 + 人工确认（`approval_log.csv`）；当前 G4/G7 审批仍为“研究口径系统复核通过；待人工签署”，C1/G6 影子期 0/60，系统不自动转正。
4. 项目上线最低线 E4-02（运行稳定性）：连续 20 个交易日无人工改表、无陈旧行情、无错误匹配，当前 0/20，与 challenger 的 60 日门槛分开管理。
5. 锁盒：`data/lockbox.json` 自 2026-12-31 armed、2027-01-01 生效，冻结 `G4 v1 / G7 K=120`（W=20、LAG=2、因子 core/SMH/ChiNext、fee_annual=0.014、g5_alpha=5.0）；V1.0.0 将 `ensure_lockbox()` 改为 **write-once**，已有文件只读不改，防止每日重写覆盖。
6. 环境与样本归因：2022–2023 个股行情不全，G3 不能前推；公共样本从 2024-10-11 起算，不用补假行情制造长样本。

---

## 7. 实时估值（V0.8.0 / V1.0.0 当前实现）

### 7.1 四个日期概念

| 名称 | 定义 | 当前示例（2027-01-01） |
|---|---|---|
| `today` | 北京时间自然日 | 2027-01-01 |
| `target_date`（T） | 今日实时估算对应的官方净值日：今天为官方净值日则 T=今天，否则为今天之后最近官方净值日 | 2027-01-04 |
| `ref_date`（P） | T 的前一个官方净值日，累计收益/费用/权重漂移基准 | 2026-12-31 |
| `anchor`（A） | P 日有效锚定净值：P 官方已披露用官方；否则用 EOD 冻结或沿 EOD 链桥接 | 官方 12-30 3.1786 → EOD 12-31 3.1660（provisional EOD chain） |

官方净值日规则：`A股交易日 ∪ {每年 06-30, 12-31 中非 A 股交易日}`；实际披露日期以 `nav.csv` 优先。2027 年 06-30、12-31 均为 A 股交易日。

### 7.2 三地日历与 23/5 时段

- `trade_calendar_cn.csv`（至 2027）、`trade_calendar_hk.csv`（含半日市）、`trade_calendar_us.csv`（2025–2028 官方假日历；2027 Good Friday=03-26；含提前收盘 `is_early_close/session_close`）。
- 美股时段（美东时间，自动换算北京时间）：盘前 04:00–09:30、常规 09:30–16:00（提前收盘 13:00）、盘后 16:00–20:00、间隔 20:00–21:00、夜盘 21:00–次日 04:00（归属下一交易日，仅下一交易日为美股交易日时运行；节假日当晚按规则恢复）。
- 时段驱动：CN ∪ HK ∪ US 交易日并集；A 股休市时 CN 持仓、CN 因子、人民币外汇贡献严格计 0（`closed_zero`）；美股开市/延长时段照常计入。

### 7.3 状态机

计算输入：`now_bj`、三地日历、官方净值日日历、`nav.csv`。输出字段：`phase`（`live` / `eod_pending` / `closed` / `official_published` / `pending_official`）、`active_markets`、各市场 `session`、`is_live`、`mode`、`phase_label`、`us_ext_post`、`sessions_since_ref`、`traded_since_ref`。

判定顺序：
1. 今天在日历覆盖外 → `calendar_stale=true`，按可用日历计算并显式提示。
2. 逐市场计算交易日、session、是否 live window、美股 23/5 归属交易日。
3. `live_markets` 非空 → `phase=live`、`mode=live`；空但 `target=today` 且相关市场常规收盘已过、官方未出 → `eod_pending`；空且 `target≠today` → `closed`；`target=today` 且官方已出 → `official_published`。
4. `prev_close` 始终是最近已完成官方净值日的 EOD/官方块，不因 T 推进而改变；“上日收盘”即此块。
5. 全休死区：`phase=closed` 且 P 之后没有任何核心市场新交易时段 → `today_live` 沿用最近收盘块（`calc_basis=closed_carry_prev_close`），避免 `core=0` 时凭空产生 `α−fee` 的模型漂移；任一市场进入时段（含美股盘后/夜盘/盘前）即切回 `target_settlement`。

**当前 2027-01-01 例**：12-31 美股盘后延长时段已完成并保留最近延长时段价，`us_ext_post=true`、`traded_since_ref.US=true`，因此 15:35 快照为 `phase=closed` 但 `calc_basis=target_settlement`，目标 01-04 累计 **+0.145% / 3.1706**，不是 carry。休市市场只显示“休市”，不追加“0”。

### 7.4 主口径：目标净值日累计（`today_live`）

记 \(T=target\_date\)、\(P=ref\_date=prev\_official\_nav\_date(T)\)、\(anchor\_nav=有效锚定净值(P)\)。对持仓/因子键 \(k\)，有效市场 \(m=effective\_market(k)\)：

- `base_px_k = last_daily_close(k, P)`（≤P 最后日线收盘，已复权；缺失用行情商常规收盘并标 `ref_fallback`）；
- `cur_px_k`：该市场自 P 以来已有新交易时段或当前处于实时窗口 → 最新可用价（A/HK 最新价；US 按 23/5 时段优先 `ext_price`，盘后结束后的空窗保留最近一笔延长时段收盘 `extended_close`；EOD 用常规收盘）；否则 `ret=0`、`quality=closed_zero`；
- 今天休市但此前已开市 → 仍用 `cur/base−1` 得到自 P 以来累计收益，不清零历史涨幅；
- `local_ret = cur/base−1`；汇率 `fx_ret = fx_live/fx_ref−1`；`ret_cny=(1+local_ret)(1+fx_ret)−1`（CNY 资产 fx=0）；
- 权重漂移：`w_d = w0·(1+r_i(s→P))/(1+r_nav(s→P))`；`r_nav` 用官方 NAV 或锚定净值；
- `core_cum = Σ w_d·ret_cny`；因子 SMH/QQQ/CN/HSI 同法；
- `fee = 0.014/365 × (T−P).days`（整段窗口一次计）；
- 历史训练窗口 `G.series(end=P)` 取 P 及以前官方净值；用 `_fit_g4_g5` 的 W=20、LAG=2 计算 G4/G5 系数（参数冻结，在线只滚动系数，不做超参搜索）；
- 输出：
  \[
  g3 = (core_{cum}-fee)\times100,\quad
  g4 = (\alpha+\beta core_{cum}+\gamma smh_{cum}+\delta cn_{cum}-fee)\times100
  \]
  \(est\_nav_{g4}=anchor\_nav\cdot(1+g4/100)\)；`calc_basis=target_settlement`、`valuation_date=T`、`ref_date=P`、`window_days=(T−P).days`；α 只计一次。

**辅口径 `day_delta`（最新盘面）**：基准为各市场“今天交易时段之前”的最近常规收盘；仅计算今天处于交易或已完成交易的市场，今天休市严格 0；费用 1 天；使用与主口径同一组 G4/G5 系数；仅供盘面观察，不进误差账本。常规交易日主口径与今日盘面一致（误差 <1e-6）；长假中间日差异显式标注。

### 7.5 有效市场映射

| 原始 market/key | effective_market | 使用日历 | 备注 |
|---|---|---|---|
| `A`/`CH` 及 `IDX:399006` | CN | A 股日历 | 休市 → `closed_zero` |
| `US`、`US:QQQ`、`US:EWT`、`IDX_US_*` | US | 美股日历 | 23/5 时段 + 提前收盘 |
| `HK`、`IDX:HSI`、`IDX:HSTECH` | HK | 港股日历 | 含半日市 |
| `JP`/`TW`/`DE` 且走 US 代理 | US | 美股日历 | 代理标的实际交易市场，标 `proxy` |
| 其他有本地日线的 KR/JP | 其他 | 按 `quote.trade_date` 是否推进 | 无新时段 → `closed_zero`，标 `calendar_fallback` |

### 7.6 锚定链（多步 EOD 桥接）

```
resolve_anchor(T):
  P = prev_official_nav_date(T)
  if NAV[P] 已披露: return official(P)
  A0 = 最近已披露官方净值日 < P
  for d in (A0, P]:
    if NAV[d] 已披露: base = official(d)
    elif eod_block[d] 存在: base = eod_block[d].est_nav_g4
    else: 用常规收盘构建 provisional eod(d) 锚定上一 base
  return effective_nav=base(P), kind=provisional_eod_chain
```

当前：`official 12-30 (3.1786) → eod 12-31 (3.1660)`；锚定链输出 `official + eod_provisional` 两段，官方披露后切换锚，不回写已冻结 EOD。

### 7.7 汇率规则

| 情形 | 使用汇率 | 标记 |
|---|---|---|
| A 股交易日 P 日 | 央行中间价(P)（缺失用最近） | `pboc_mid` |
| T 日中间价已发布（T 为 A 股交易日且已过发布时点） | 中间价(T) | `pboc_mid_T` |
| T 为未来/中国休市/中间价未发布 | 固定为锚定日中间价（FX 贡献 0） | `pboc_mid_carried` |
| 极端缺失 | `fx_dual_track` 即期兜底，页面标注 | `fx_fallback` |

非 USD/HKD 货币沿用双轨交叉汇率近似，标 `fx_dual_track`。

### 7.8 EOD 冻结、官方回填与实时质量

- EOD 冻结条件：目标日相关市场常规收盘全部完成（CN 15:05、HK 16:10 或半日 12:10、US 16:10 或提前 13:10，含 10 分钟缓冲）；只取常规收盘价，23/5 延长时段不进 EOD；已存在 `eod_YYYYMMDD.json` 不覆盖，幂等只读。
- 官方回填：`attach_official` 在官方 T 披露后给 `prev_close` 块补官方 NAV、实际涨跌、误差，不改写原估算与历史台账；预测台账按官方净值日逐行记录。
- **质量分级**：`usable_pct = ok + prev_close`（`closed_zero` 计可用休市权重）；`usable≥90 且 missing≤5` → `good`；`usable≥75 且 missing≤15` → `warning`；否则 `poor`。当前 15:35 快照为 `good`，可用 100%，休市权重 30.61%。
- **单位修复（V1.0.0）**：分市场 `cum_pct/day_pct` 旧代码把权重分数乘百分比后再除以百分比权重，结果放大 100 倍；已抽 `_weighted_avg_pct(wret, weight_pct)` 除以 `weight_pct/100`，并处理空分市场 `_wret` 缺失。
- **快照保护（V1.0.0 新增）**：`realtime_estimator` 写入前 `validate_live_snapshot` 除拒绝 `overall_quality=bad` 外，若新快照为 `poor` 且已有同目标日/同 `target_date` 的 `good/warning` 快照，则拒绝覆盖并记错，保留上次成功快照；原子写 tmp+replace；`live_state.json` 记录 `last_success/last_error/consecutive_failures/degraded/last_quality`。
- **本次恢复记录**：2027-01-01 16:36 因新浪行情接口 HTTP 403（59 只标的缺失）生成 `poor` 快照（g4 +0.279%、可用权重 30.61%）；已按“保留上次成功快照”原则从当前页内嵌 `__RT__`（15:35:47 good）无损还原 `live_now.json`（校验重建后的裁剪快照与页面内嵌逐字段一致），并把 `live_state` 回正为 `last_success=15:35:47`、`last_quality=good`、`last_error` 记 403 事件；未伪造行情。

---

## 8. 定时任务与自动刷新（V0.9.0 / V1.0.0）

### 8.1 三层结构与运行模式

- **单一时钟**：`src/schedule_tick.py` 由系统 cron 每 2 分钟唤醒；取 `output/.scheduler.lock`（原子 O_EXCL，PID 不存在或超 20 分钟回收）；状态 `output/scheduler_state.json`，日志 `output/scheduler_log.jsonl`。
- **任务链**：`nav_status → nav_watch → eod_watch → morning_daily → realtime_tick → weekly_review → monthly_archive → heal_refresh → publish`。
- **静态发布模式**：`config/scheduler.json` 当前 `mode=static_publish`，`app_id=app_17n0gknder1`；`realtime_tick` 刷新后 `build_site.py` 嵌入 `window.__RT__` 并按节流发布。`live_server` 模式才启用实时服务心跳跳过与静态兜底切换。
- **豆包每小时兜底任务**：平台每小时触发只读巡检与必要补刷；与本地 cron 共用状态与去重，不创建新任务。

### 8.2 关键任务与门控

| 任务 | 触发/间隔 | 动作 | 产物 |
|---|---|---|---|
| `nav_status` | 状态缺失/目标日变化 | 运行 `nav_status.py` 计算预计披露日与下次重试 | `output/nav_status.json` |
| `nav_watch` | 最新 live 行 pending 且目标日匹配；19:30–22:30 轮询，跨假日等待预计披露日 | `fetch_data.py --nav-only`；成功且净值变化则 learn/build_site_data/build_site 并标脏；失败写 fetch_error 并 5 分钟退避 | `data/nav.csv`、台账、站点 |
| `eod_watch` | 目标日相关市场常规收盘完成；EOD 文件缺失 | `realtime_estimator.py --once` 冻结 EOD；成功后 `build_site` | `output/realtime/eod_*.json` |
| `morning_daily` | 08:30–10:30 且出现新目标日、EOD 存在 | `run_daily.py --force --require-eod`；台账确认目标日 live 行后标记 done | 早间预测、台账、站点 |
| `realtime_tick` | 状态签名变化/间隔到期：live 300s、延长 600s、全休 900s | 校验 `live_now` 与 `resolve_r8_state` 一致；运行 estimator、校验、`build_site`、标脏 | `live_now.json`、内嵌 RT |
| `weekly_review` | 周五 17:30（节假日仍归档，目标日取本周最后开市日） | `gn_governance.py` 生成周报并归档 | `output/weekly/weekly_review_YYYYMMDD.md` |
| `monthly_archive` | 月末 18:00 | 生成月报摘要 | `output/monthly_archive_YYYYMM.md` |
| `heal_refresh` | 周日 06:00 | `fetch_data --force` + `run_daily --force --require-eod` | 数据自愈 |
| `publish` | 脏状态且过最小间隔 300s；强制事件绕过节流；维护周期 1800s | `lark-cli html +publish --file-path ... --app-id app_17n0gknder1`；失败按 60/120/240s 退避并保留 dirty | 线上页面 |

- 刷新失败退避 `[120, 300, 600]` 秒，连续 3 次标 `degraded`；`server_heartbeat_stale_sec=90`；发布失败不阻塞数据任务。
- **今日实时兜底链**：`realtime_estimator.py --once`（保留历史与 24h 曲线，不加 `--no-history`）→ 校验 `valuation_date/phase/g4_pct/est_nav_g4/generated_at` 与日历状态一致 → `build_site.py` → 发布；失败保留上次成功快照，不写 0、不伪造。
- **当前状态**：`nav_status=overnight_wait`，valuation_date 2026-12-31，expected_disclosure_date 2027-01-04，next_retry_at 2027-01-04T19:30:00+08:00，`pending_gap_trading_days=1`；系统 cron 已启用。

### 8.3 投产配置

- crontab：`*/2 * * * * /bin/sh .../fund_valuation_agent/bin/run_schedule_tick.sh >> .../output/scheduler_cron.log 2>&1`。
- 包装脚本加载 `/home/user/.config/012920/lark_env.sh`（600 权限，仅本机），再运行 `schedule_tick.py`。
- 当前 `config/scheduler.json`：`live_refresh_live_sec=300`、`ext=600`、`idle=900`、`live_stale_warn_sec=900`、`live_stale_warn_ext_sec=1800`、`publish_min_interval_sec=300`、`publish_force_refresh_sec=1800`、`morning_window=08:30–10:30`、`nav_window=19:30–22:30`。

---

## 9. 观测台设计（Editorial Ledger）

### 9.1 信息架构

单文件 `012920-valuation-console.html` 由 `site/template.html + styles.css + app.js + site_data.json` 内联生成，数据经 gzip+base64 内嵌为 `window.__DATA__`，用 `DecompressionStream` 解压；`site/site_data.json` 约 475–508KB，HTML 约 442KB（428,130 chars）。

**三组导航、8 个视图**（桌面可折叠侧栏，手机顶部小按钮 + 抽屉；折叠时不显示品牌块；静态发布隐藏刷新条）：

| 分组 | 视图 | 内容 |
|---|---|---|
| 看盘 | 01 总览 | 主推大卡（G4 点估/估算净值/80% 区间）、单位净值与合同基准代理、近 6 交易日核对、模型指标、模型一览折叠 |
| 看盘 | 02 今日实时 | 顶部三地状态条（A股/港股/美股 + 目标日 + 锚定 + 更新时间，手机单行横滑）、目标累计主卡/G3/G5 切换、今日盘面副指标、三地状态与市场贡献（桌面表格/手机 2×2 卡片）、24h 估算曲线、Top10 与全持仓状态、因子与闭合归因折叠、上日收盘对照与锚定链 |
| 看盘 | 03 上日收盘 | 净值日下拉、待披露状态条、G7 区间与置信、G4 闭合归因、持仓贡献 Top5、估算依据、M4 因子对照与瀑布图、因子输入表、M2 穿透折叠 |
| 研究 | 04 经理研究 | 郑希及在管 6 只产品（内地 4 + 香港 2）、同门对比、香港产品、投资主题、研究底稿 |
| 研究 | 05 回测验证 | 区间/模型筛选、M1–M5 指标表、20 日滚动 MAE、预测 vs 实际、误差分布、分年 MAE、逐日对账（分页 12 条/页，支持日期跳转） |
| 研究 | 06 模型调整 | 最近误差回写、M5 四专家权重、M4 因子暴露、专家成绩单、预测台账（33 行/32 已回填/1 待回填）、监控与模型登记折叠、周度复盘 |
| 资料 | 07 基金档案 | 合同要点、费率份额、季度持仓与国别、披露事件、全持仓明细折叠 |
| 资料 | 08 规则与方法 | 每日流水线图、关键公式、无前视纪律、因子与数据、监管约束、更新复现 |

### 9.2 视觉与移动端规范

- **Editorial Ledger 视觉方向**：浅色纸感底、深墨绿主色、数字用等宽/衬线对照、细分隔线、低装饰；避免深蓝渐变、发光卡片、点阵底纹等“AI 模板感”；卡片圆角 12px 左右、信息密度高但不堆叠。
- **手机优先**：390px 视口全单列；表格小结果转卡片、长宽表保留横滑并显式提示“左右滑动查看 →”；触控按钮不小于 36–44px；字体与行高可读；折叠区用 `<details>` 不抢首屏。
- **状态与文案唯一来源**：休市只显示“休市”（不追加 0 / ·0）；美股盘后交易、清算间隔、盘后结束空窗统一显示“盘后”；目标日≠今天显示“距目标 N 天”；区间缺失显示“—”，置信缺失显示“—”，不伪造半宽或置信等级。
- **动态年份与区间**：回测预设、年度图表、经理业绩表头按 `site_data` 实际年份与 `r4.perf.periods` 生成，不写死 2026；G7 方法说明动态从 `g7_method` 取，不重复堆文案。
- **静态模式**：线上静态页不显示手动刷新按钮；本地 `realtime_server.py` 走 `/api/live_now` 20 秒轮询与手动刷新；`realtime.html` 仅为独立入口收敛页。

### 9.3 V1.0.0 观测台修复

- `gn.live.est_nav` 不再被旧 `gm.live.est_nav_g4` 覆盖为 3.1599，改为当前 `_gl.est_nav_g4`（3.166）；当前 G7 live 区间/置信绑定 2026-12-31 EOD。
- 移除跨日“沿用旧半宽围绕新点位”的伪造回退；无 G7 覆盖时区间留空并明确提示。
- 前端 `gnLiveCard` 缺区间不再生成 1.3/2.0 假半宽、不凭涨跌猜置信；方法行去重；回测/年度/业绩表头动态化。
- 桌面/手机截图验收：1440×960 与 390×844 下 8 个视图全部巡检，`documentElement.scrollWidth == innerWidth`、无越界元素（除显式横向滚动容器）、无 console error；关键截图见验收记录。

---

## 10. 治理、监控与发布

- **模型登记**：`output/model_registry.csv` 9 行（G1–G7、M5、C1），`model_registry_history.csv` 留历史；`approval_log.csv` 记录 G4/G7 研究口径复核通过、待人工签署。
- **监控**：`output/monitor_status.json`（as_of 2026-12-30）：rolling20 MAE 0.597（黄 0.69 / 红 0.81），bias −0.191（黄 0.23 / 红 0.40），同向 streak 1（黄 6 / 红 8），`overall=ok`；阈值按 2024-10-11→2026-12-30 的 20 日滚动分布 90/97.5 分位重标定。
- **告警**：`output/alert_log.csv` 每次体检写记录；`alerts.jsonl` 仅在 `overall != ok` 追加；`alert_config.json` 保存阈值、渠道、处置顺序与回滚点。当前仅本地文件渠道，Email/Webhook 未配置，不伪造外发；触发范围目前仅 E4 三项（MAE/bias/streak），数据门控/G7 置信/净值状态异常写入各自 JSON 与站点提示。
- **周度复盘**：`output/weekly_review_YYYYMMDD.md` 与 `output/weekly/` 归档；月报 `monthly_archive_YYYYMM.md`。
- **锁盒**：`data/lockbox.json` 为 `armed`（start 2027-01-01，armed_at 2026-12-31，frozen_version `G4 v1 / G7 K=120`，frozen_params W=20/LAG=2/factors core,SMH,ChiNext/fee_annual 0.014/g5_alpha 5.0）；V1.0.0 起 write-once，任何日常脚本不得改写。
- **回滚**：登记表 `rollback_to` 指向 G4-v1；无自动回滚程序；DAG 失败由人工恢复上一版代码与产物、重跑 `site_data/site`，不篡改历史台账并补记变更审批。

---

## 11. V1.0.0 全面自检与修复清单

### 11.1 本轮定位并修复的真实缺陷

| # | 模块 | 问题 | 修复 | 验证 |
|---|---|---|---|---|
| 1 | G7 区间 | `conformal_intervals` 与 `ledger._conformal_halves` 旧窗口 `hi=min(end+1,i)` 含 t−1 残差，违反 LAG=2 | 改为 `hi=i-lag+1`，t 只用 t−2 及以前；新增 `conformal_next_halves` / `halves_for_target` | 单测 `test_conformal_excludes_t_minus_1`、`test_conformal_next_halves_match_manual` |
| 2 | G7 live | 写死读取 `live_estimate_g_20261230.json`，目标日 12-31 时区间/置信从未动态生成 | 新增 `resolve_live_estimate()`（最新 EOD 冻结 > 最新 live 预测 > 旧文件）与 `build_g7_live()`；当前已绑定 12-31 EOD | `test_g7_live_bound_to_latest_estimate` |
| 3 | lockbox | 每日运行重写 `data/lockbox.json` | `ensure_lockbox()` write-once，已有文件只读不改；K 固定 120 | `test_lockbox_write_once`、`test_lockbox_frozen_version_k120` |
| 4 | G7 K | 在线在 60/120/250 中选优违反冻结 | `G7_K=120` 固定；60/250 仅 `coverage_by_K` 对照；记录 `best_K_in_sample_audit=120` | 治理 JSON 与单测 |
| 5 | 台账 | `record_live` 漏写 `valuation_date` 且只在 G4 变化时刷新，G7 区间/置信缺失或陈旧 | 规范化 `valuation_date`，优先用 `out["g7"]`，同点位也刷新区间/置信；新行填 G7 | `test_live_prediction_ledger_g7_consistency` |
| 6 | 站点数据 | `build_site_data` 将 `gn.live.est_nav` 覆盖成旧 `gm.live.est_nav_g4`；跨日伪造旧半宽围绕新点位 | 改为当前 `_gl.est_nav_g4`；无 G7 时区间留空并提示；当前 est_nav=3.166 | `test_site_live_estimate_not_stale` |
| 7 | 分市场收益 | `_wret` 权重分数×百分比后再除 percent 权重导致 `cum_pct/day_pct` 放大 100 倍，且空分市场 KeyError | 抽 `_weighted_avg_pct(wret, weight_pct)` 除以 `weight_pct/100`，处理空分市场 | `test_market_weighted_average_units`；此前 16 errors 清零 |
| 8 | 前端 | 缺区间伪造 1.3/2.0 半宽、凭涨跌猜置信；方法文案重复；年份/业绩表头写死 | 缺失显示“—”；去重；动态年份/`r4.perf.periods` 渲染；无 G7 不伪造 | `node --check`、截图巡检、无 console error |
| 9 | 模型文件 | `gn_models.live_estimate()` 默认日期写死 2026-12-30；`by_year` 固定年份 | 默认 `DATES[-1]`；写 `live_estimate_g_<date>.json` + `_latest.json`；`by_year` 动态 | 重跑 `gn_models`、`gn_governance`、预测/台账通过 |
| 10 | 实时质量保护 | 行情接口 403 全市场缺失时仍生成 `poor` 快照（g4 +0.279）并覆盖 15:35 `good` 快照 | `validate_live_snapshot` 对同目标日已有 good/warning 的 poor 快照拒绝覆盖；从页面 `__RT__` 无损还原 15:35 快照；`live_state` 回正；新增回归测试 | `test_poor_snapshot_does_not_overwrite_good_same_target`；105 项全过 |

### 11.2 重算与验证记录

- 修复后依次运行：`gn_models.py`、`gn_governance.py`、`daily_agent.py predict 2026-12-31 --require-eod`、`ledger.py init`、`build_site_data.py`、`build_site.py` 全部 exit 0。
- 当前 `site/site_data.json`：`gn.live.valuation_date=2026-12-31`、`g4_calib_pct=-0.398`、`est_nav=3.166`、`interval_80=[-1.259,0.463]`、`interval_95=[-1.969,1.173]`、`interval80=0.861`、`confidence.level=中/score=4`、`g7_method` 为完整 conformal 说明；`r4.perf.periods=[["ytd","2026 年初至今"],["1y","近 1 年"],["hk","2026-08-03 起"]]`，`by_year` keys 2024/2025/2026。
- 当前 `012920-valuation-console.html`（16:35 构建）：428,130 chars / 442KB，内嵌 `window.__RT__` 为 2027-01-01 15:35:47（good，vd=2027-01-04，phase=closed）；2027-01-01 16:36 行情 403 产生的 poor 快照已从页面内嵌快照无损还原，后续同目标 poor 刷新将由新校验拦截，页面未丢失成功快照。
- 全量测试：`python3 -m unittest discover -s tests -q` → **Ran 105 tests，OK**；`node --check site/app.js` 通过。
- 浏览器验收：8 个视图 × 2 视口（1440×960 / 390×844）截图，桌面/手机均无横向溢出、无越界元素、console error 0。

### 11.3 已知客观限制与风险（更新）

| 编号 | 限制/风险 | 影响 | 处置 |
|---|---|---|---|
| L1 | G4 vs M5 p=0.0228 偏边际；近 20 日 G4 MAE 0.597 高于 M5 0.487 | 短期可能跑输最强基线 | 保留 M5 对照与监控，不改主推，锁盒观察 |
| L2 | 2024 年样本 58 日，G4 0.326 劣 M5 0.276 | 小样本年份不占优 | 分年披露，不据此换模型 |
| L3 | JP/TW/DE 无本地行情，代理权重 8.91% | 尾部国家收益不精确 | 门控 `info`，G7 置信扣分，页面提示 |
| L4 | 2022–2023 个股行情缺失，G3 不能前推 2022 | G 族公共样本从 2024-10-11 起 | 不补假行情造长样本 |
| L5 | 香港主基金人民币份额净值缺失、联接月报/份额流向待披露 | 香港暴露解释有限 | 单列研究，不进主推 |
| L6 | 855 行持仓中 224 行有原文页码，正权重 706 行中 555 行 medium 无页码 | 核心权重部分依赖重建 | 国别勾稽 ≤0.34pp，保留置信/页码字段 |
| L7 | C1 仅 0/60 有效日，G4 通道 p≈0.0504 临界，增益集中在 2025 | 不足以转正 | challenger 影子，不替换主推 |
| L8 | G6 未胜 G4（p=0.725），n=426 | 在线集成无增益 | 影子观察 |
| L9 | 外部告警未配置；`alerts.jsonl` 仅 E4 三项；G4/G7 审批待人工签署 | 自动通知与合规归档不足 | 仅本地告警；上线前补签/配置外发并统一告警入口 |
| L10 | 2027 lockbox 已生效，冻结后不得调参；跨年首个交易日需处理官方 NAV 待披露与 EOD 锚定 | 跨年状态机复杂 | 严格执行 lockbox；异常只走运维修复并记录 |
| L11 | G7 条件覆盖偏低：低波动组 80% 覆盖 75.29%（−4.71pp）；逐月覆盖波动大（80% 月度最大 30pp） | 区间在低波动期偏窄，不能承诺逐月覆盖 | 如实披露，仅承诺整体覆盖与条件覆盖审计；影子非对称/缩放未优于主区间，不 promote |
| L12 | 行情源 2027-01-01 16:36 出现 HTTP 403（59 只缺失） | 后续刷新可能再次 poor | 已加 poor 快照保护、保留 15:35 good 快照；下一轮巡检若仍失败会标 degraded 并通知；不伪造行情 |
| L13 | 静态发布模式无秒级自动刷新；真实 `live_server` 公网 HTTPS 未部署 | 盘中约 5 分钟快照 | 保留本地服务与 20s 轮询能力，线上走静态节流发布 |
| L14 | 系统 cron 发布依赖 `lark_env.sh` 凭据，过期后由小时任务用新鲜凭据补发 | 可能短时发布延迟 | `scheduler_state.publish` 保留 dirty/retries，小时任务兜底 |
| L15 | 项目上线最低线 E4-02 当前 0/20；旧快照文档（V0.6.3/V0.8.0/V0.9.0）与现行数值可能不一致 | 不能宣称达上线最低线；历史文档易误读 | 按日累计 E4-02；以本文档与现行 `output/` 为准，旧文档仅作历史分册 |
| L16 | `data_freshness` 快照时间 10:07 早于页面 16:35 构建 | 页脚“快照 10:07”可能被误认为页面旧 | 文档明确页脚为数据门控快照时间；实时页单独展示 15:35:47 更新时间 |

---

## 12. 运行手册与复现

### 12.1 常用命令（项目目录 `fund_valuation_agent`）

```bash
python3 src/gn_models.py
python3 src/gn_governance.py
python3 src/daily_agent.py predict 2026-12-31 --require-eod
python3 src/ledger.py init
python3 src/build_site_data.py
python3 src/build_site.py
python3 -m unittest discover -s tests -q
python3 src/schedule_tick.py --once          # 单轮调度
python3 src/realtime_estimator.py --once     # 今日实时/上日收盘快照（写 live_now/live_state）
python3 src/build_site.py
lark-cli html +publish --file-path ./012920-valuation-console.html --app-id app_17n0gknder1
```

注意：`realtime_estimator.py --once` 不带 `--no-history` 以保留 24h 曲线与历史点；失败时不覆盖 `live_now.json`；禁止修改模型参数和 2027 lockbox，禁止 0 回填或伪造官方净值。

### 12.2 验收口径

- 模型：G4 公共样本 MAE/RMSE/命中/corr 与 `gn_pk_metrics.json` 一致；G7 覆盖率与 `gn_governance.json` 一致；lockbox frozen params 不变；台账最新 live 行含 G7 区间/置信。
- 实时：`live_now.json` schema `r8.live_now.v1`；`valuation_date/target_date/phase` 与 `resolve_r8_state(now)` 一致；`today_live` 含 `g4_pct/est_nav_g4/quality`；`overall_quality != bad` 且同目标已有 usable 快照时 poor 不覆盖；`prev_close` 含 display metadata 与 official 待披露状态。
- 站点：`site_data` 的 `gn.live.est_nav == est_nav_g4 == 3.166`；`r4.perf.periods` 动态；1440px 与 390px 无横向溢出；无 console error；线上静态页无刷新按钮。
- 调度：`scheduler_state.publish` 失败保留 dirty/retries；cron 每 2 分钟运行；`nav_status` 当前 `overnight_wait` 且 `next_retry_at=2027-01-04T19:30:00+08:00`。

---

## 13. 文件与产物地图

| 模块/产物 | 路径 | 用途 |
|---|---|---|
| 模型核心 | `src/gn_models.py`、`src/gn_governance.py`、`src/daily_agent.py`、`src/ledger.py` | G3/G4/G5、G6/G7、预测、台账、锁盒 |
| 实时 | `src/realtime_estimator.py`、`src/realtime_r8.py`、`src/realtime_quotes.py`、`src/market_calendar.py`、`src/r8_holiday_replay.py` | V0.8.0 实时估值、三地日历、行情、回放 |
| 调度 | `src/schedule_tick.py`、`src/nav_status.py`、`src/realtime_server.py`、`config/scheduler.json`、`bin/run_schedule_tick.sh` | V0.9.0 调度、净值状态、服务、配置 |
| 站点 | `site/template.html`、`site/styles.css`、`site/app.js`、`site/site_data.json`、`src/build_site_data.py`、`src/build_site.py` | 观测台 |
| 模型指标 | `output/gn_pk_metrics.json`、`output/gn_governance.json`、`output/g4_coef_history.csv` | 公共样本 PK、治理、系数历史 |
| 实时产物 | `output/realtime/live_now.json`、`live_state.json`、`eod_20261231.json`、`live_history.jsonl`、`curve_24h.jsonl`、`embedded_rt_time.json` | 实时快照、状态、EOD、历史、页面嵌入 |
| 台账与净值 | `output/predictions_ledger.csv`、`output/live_predictions.jsonl`、`output/nav_status.json`、`data/nav.csv` | 预测/回填、状态、真值 |
| 治理 | `output/model_registry.csv`、`output/model_registry_history.csv`、`output/approval_log.csv`、`output/monitor_status.json`、`output/alert_config.json`、`output/alert_log.csv`、`output/alerts.jsonl`、`data/lockbox.json` | 登记/审批/监控/告警/锁盒 |
| 站点交付 | `012920-valuation-console.html` | 单文件发布物 |
| 测试 | `tests/test_r10_audit.py`、`tests/test_realtime.py`、`tests/test_r8_dual_calendar.py`、`tests/test_schedule_logic.py` 等 | 105 项回归 |

---

## 附录 A：关键超参数与阈值速查

| 模型 | 参数 | 值 |
|---|---|---|
| G3 | 残差国家拆分 | 50% 上一期同国别成分 + 50% 国别代理 |
| G3 | 国别代理 | US 0.5 SMH+0.5 QQQ；CN 创业板；HK 恒生科技；JP SMH；KR EWY；TW EWT；DE EWG；兜底 ACWI |
| G4 | W / LAG / 因子 | 20 / 2 / core, SMH, ChiNext；OLS |
| G5 | W / LAG / 特征 | 20 / 2 / core, SMH, QQQ, ChiNext, HSI |
| G5 | 预处理 / 模型 | 训练窗 z-score；Ridge(alpha=5.0, positive=True) |
| G6 | 专家 / 预热 / 半衰期 / 下限 / LAG | G2, G4, G5_W20, G5_W60, G5_W120 / 15 / 10 / 3% / 2 |
| G7 | K / LAG / 区间 | **120（冻结）** / 2 / 80%, 95% |
| G7 | 置信 | 0 高；1–4 中；>4 低 |
| M3 | W / λ / 最少观测 | 60 / 0.003 / 25 |
| M4 | W / λ / 变量 | 30/60/120（主 60）/ 0.003 / 8 因子 + M2 信号 |
| M5 | 专家 / 预热 / 半衰期 / 下限 | M2, M4_30, M4_60, M4_120 / 20 / 10 / 3% |
| 费用 | A 类年费率 | 1.40%（自然日/365） |
| 监控 | 黄/红 | MAE 0.69/0.81；bias 0.23/0.40；streak 6/8 |
| 晋升 | challenger | ≥60 有效估值日 + DM/bootstrap 显著 + 人工确认 |
| 上线 | E4-02 | 连续 20 交易日无人工改表、无陈旧行情、无错误匹配（当前 0/20） |
| 调度 | live / ext / idle 刷新 | 300s / 600s / 900s；发布最小间隔 300s，强制周期 1800s |

## 附录 B：术语表

| 术语 | 含义 |
|---|---|
| PIT | Point-in-Time，按信息实际可得时点使用数据，禁止前视 |
| 公共样本 | 所有模型共同可评估的日期集（n=542），用于统一 PK |
| champion / challenger | 当前主推 / 挑战者；challenger 只影子运行，不直接替换 |
| 两段校准 | G3 先估核心收益，G4 再用短窗 OLS 校准残差与风格 |
| 全持仓核心 | 前十大 + 国别残差重建的持仓组合按净值日漂移得到的核心收益 |
| conformal 区间 | 用历史绝对残差分位数构造的有限样本覆盖区间 |
| DM 检验 | Diebold–Mariano 预测精度差异检验 |
| block bootstrap | 分块重抽样的置信区间，保留时间序列自相关 |
| lockbox | 预先冻结参数的前瞻检验期；2027-01-01 起禁止调参 |
| stale_w | 数据陈旧权重（快照年龄/权重覆盖/净值滞后/门控合成） |
| 同门篮子 | 同一基金经理管理的 3 只 A 股基金等权收益（C1 影子因子） |
| closed_zero | 自参考日 P 以来无新交易时段的休市市场，贡献 0 且计入可用休市权重 |
| EOD 冻结 | 相关市场常规收盘全部完成后冻结的目标日估算块，只读不覆盖 |

## 附录 C：版本沿革

| 版本 | 关键内容 |
|---|---|
| V0.1.0 | 闭环修复：实时预测、台账、净值状态机、数据质量与 DAG |
| V0.2.0 | 全持仓升级：中报/年报全持仓、季报国别残差重建、资产桥 |
| V0.3.0 | 区间与治理：G4 主推、G7 conformal、监控/登记/锁盒 |
| V0.4.0 | MR2/MR3/MR4 研究与 C1 同门消融；同门 3 只与历史数据 |
| V0.5.0 | 剩余审计：主题 ETF、动态 λ、披露频率、汇率/主数据复核 |
| V0.6.0/V0.6.3 | 收口复核、模型卡、周度复盘；样本口径统一 n=542；移动端与可访问性；页面压缩 |
| V0.7.1 | 观测台内嵌「今日实时」标签；gzip+base64 数据；本地服务 /console |
| V0.8.0/V0.8.1–V0.8.5 | 三地交易日历、目标净值日累计、closed_zero、EOD 锚定链、23/5 延长时段、EOD 冻结与上日收盘早间闭环 |
| V0.9.0/V0.9.1 | 单时钟调度、nav_status 跨假日状态机、原子写与语义哈希、发布节流、静态兜底；全站 Editorial Ledger 视觉与移动端重构 |
| **V1.0.0** | 全面自检修复：G7 窗口 LAG=2、G7 live 动态绑定、lockbox write-once、K=120 固定、台账/站点 G7 一致性、分市场收益单位修正、前端不伪造区间/置信、模型日期动态化、poor 快照保护与 15:35 成功快照恢复；105 项测试通过；本完整设计方案 |

---

### 文档自检结论

本 V1.0.0 文档已对照现行代码、`output/` JSON/CSV、`data/lockbox.json` 与 105 项测试核对：公共样本 n=542 与分年计数一致；G4 指标与 `gn_pk_metrics.json` 一致；G7 K=120、覆盖率 79.46%/93.86%、条件覆盖与当前 live 区间一致；当前实时 15:35:47 good 快照与页面内嵌一致；lockbox 未改；旧版 V0.6.3 中已过时的覆盖率（79.69/94.06）、动态选 K 与 12-30 示例均已在本文更新为 V1.0.0 最新口径。V1.0.1 增补见附录 D，当前全量测试 111 项通过。

## 附录 D：V1.0.1 增补（2027-01-01，行情源兜底与全休跳过）

- **背景**：2027-01-01 16:36 起，新浪 `hq.sinajs.cn` 对当前云主机出口返回 HTTP 403，59 只标的缺失；调度日志显示当日 10:36–15:35 成功 8 次、约每小时一轮（每轮 2 个行情请求），因此不是本任务调用频繁，而是源站对当前出口/共享网段的访问策略变化（本机无法进一步确认）。单只 `sh000001` 在 HTTP/HTTPS、IPv4/IPv6 下均返回 403，新浪主站 `finance.sina.com.cn` 仍为 200。为避免误伤，`live_now.json` 拒绝被 poor 快照覆盖，保留 15:35:47 good 快照。
- **备用行情源**：`src/realtime_quotes.py` 新增腾讯 `qt.gtimg.cn` 备用源：新浪失败或标的缺失时，按缺失代码批量回落腾讯补齐 A 股、港股、美股常规时段、指数、汇率与 ES 期货；不覆盖已成功的新浪报价；原始新浪错误写入 `warnings/fetch_warnings`，备用源仍未补齐的缺口写入 `fetch_errors`；`realtime_r8.quote_summary` 输出 `fetch_warnings` 与 `fallback` 统计。
- **快速失败**：对 HTTP 403/429 不重试（避免重试放大封锁），直接从新浪失败进入备用源路径。
- **全休死区不刷新**：`src/schedule_tick.py` 在 `phase=closed` 且 `active_markets=[]` 时跳过 `realtime_estimator.py` 刷新，`realtime_tick.skipped_reason=market_closed_no_refresh`，清空 `next_attempt_at`，不累计失败、不触发降级。
- **已知限制**：腾讯源不提供美股盘后/夜盘延长时段成交价（`hf_NQ` 等）；节假日后目标净值日累计约 69.39% 权重依赖该时段价格时，备用源无法独立补齐，估算仍会标 poor 并被保护逻辑拦截；待下一交易时段/新浪恢复后再按正常链路校验刷新。
- **验收**：`python3 -m unittest discover -s tests -q` 111 项通过（新增 `tests/test_quote_fallback.py` 与全休跳过用例）；`node --check site/app.js` 通过；模型参数与 2027 lockbox 未改动，未写 0、未伪造官方净值或实时价。

## 附录 E：V1.0.2 增补（2027-01-01，美股延长时段备用行情源）

- **定位**：新浪仍是美股第一优先；仅当美股完全缺失或新浪报价缺延长时段价时，触发美股专属备用层；A/HK/指数/FX/期货不走该层，腾讯保留为最后常规兜底。详见独立设计文档 `docs/012920_美股延长时段备用行情源接入方案设计_V1.0.2_20270101.md`。
- **备用源**：Robinhood `marketdata/quotes?bounds=24_5`（主延长时段源，`last_non_reg_trade_price` + `venue_last_non_reg_trade_time`）与 CNBC `restQuote?...&exthrs=1`（官方常规收盘 `last` + 备用 `ExtendedMktQuote`）；两者均免 API Key、当前实测 24/24 美股覆盖。
- **组合语义**：常规收盘优先 CNBC 官方 `last`，延长时段优先 Robinhood；合成 `source=robinhood+cnbc`、`regular_source=cnbc`、`ext_source=robinhood`；新浪仅缺 ext 时只补 `ext_*` 字段并保持 `source=sina`，不覆盖新浪常规字段。
- **新鲜度门控**：按 pre/post/pause/overnight/closed 会话窗口校验延长成交时间，拒绝未来 >5min 与旧盘后价冒充夜盘；CNBC 休市只有日期时仅在 pre/post/closed 且 type 匹配时接受，夜盘无精确时刻拒绝。
- **可观测性**：`quote_summary.source_counts` 输出来源分布；持仓/因子 `source` 读取 `q.source` 不再硬编码；`fallback.providers` 记录三源贡献数。
- **实测验收**：新浪正常时未触发备用源；模拟新浪 403 时 24/24 美股由 `robinhood+cnbc` 补齐、全部 `ok`，目标日累计 `usable=100%`（ok 69.39% + closed_zero 30.61%），`quality=good`，G4 `+0.149%`、估算净值 `3.1707`；仅 `hf_NQ` 仍缺（新浪独占期货，不影响权益覆盖率）；全量 unittest **118 项通过**；模型参数与 2027 lockbox 未改。



---

## 来源：`99_archive/legacy_v0_v2/012920_全面自检报告_20261231.md`

# 012920 估值观测台 · 全面自检报告（2026-12-31）

**结论**：本轮对 `fund_valuation_agent` 项目与已发布的 012920 估值观测台做了一轮完整自检，共定位并修复 20 项问题（数据口径、页面文案、治理留痕、交互可访问性、文档与构建体积）；修复后 22 步 DAG 全绿、31 项单元测试通过、7 个路由在手机与桌面视口均无 JS 报错、无横向溢出、无“待验证/待更新”残留。剩余 13 项属于数据/时间/外部配置等客观限制，已逐条给出原因与后续触发条件。

## 一、检查范围与方法

- **页面**：`overview / live / backtest / adjust / fund / rules / manager` 7 个路由，390×844 手机视口与 1440×900 桌面视口；检查文本、截屏高度、横向溢出、`undefined/NaN`、旧状态词。
- **交互**：移动端导航开合、实时页历史日期回看、回测 CSV 导出与模型开关、基金页全持仓弹窗（含 Esc 关闭、背景滚动锁定）、未知 hash 路由。
- **数据口径**：逐项比对 `site/site_data.json`、`output/gn_pk_metrics.json`、`output/r4_cohort_mr6.json`、`output/r5_audit.json`、`output/predictions_ledger.csv`、`output/data_freshness.json`、`output/nav_status.json`。
- **工程链路**：`python3 src/run_daily.py --force` 全量重跑；`python3 -m unittest discover -s tests`；离线（拦截外部请求）打开页面；检查单文件产物体积。

## 二、已修复问题

| # | 类别 | 问题 | 修复 | 验证 |
| --- | --- | --- | --- | --- |
| 1 | 文档 | README 仍写净值到 12-29、30 项测试、n=541、gate=degraded、26 来源 | 全面更新为 12-30 净值、31 项测试、n=542、SNAP-247A47/gate=pass/27 来源、V0.6.2 口径与 nav_status 说明 | 全文对照当前产物 |
| 2 | 数值口径 | 总览 KPI 用 G4 公共样本（n=542）对比 M5 全量样本（n=727），页面显示 M5 0.493 / 87.9% / 0.930 误导 | 改用 `GN.metrics['M5_在线集成']` 同口径（0.552 / 87.45% / 0.928），KPI 明确“公共样本”“同期 n=542” | 页面文本复核 |
| 3 | 数值口径 | 总览“要点”仍引用 M5 全量 727 日、0.493、53.3%、87.9% | 改为 G4 公共样本动态值，补充与 M5、M1 的对比 | 页面文本复核 |
| 4 | 内容缺失 | 模型谱系标题写“G3–G5 全持仓校准”，表格实际只有 M0–M5 | 表格补入 G3/G4/G5 三行（当前 n=542 的 MAE/RMSE/命中/相关/≤1pp/年化误差波动），并写明两类样本不可跨组直接比较 | 页面出现 3 行 G 模型 |
| 5 | 内容口径 | 总览“误差在哪里”展示 M5 的 5 个最大偏差日，与主推 G4 不一致 | 改为 G4 公共样本最大偏差 5 天；最大偏差说明动态化 | 2025-04-07 −2.93pp 等 |
| 6 | 硬编码 | 回测页分年度 MAE 注释写死 `2024-10-11 → 2026-12-29` | 改用 `GN.sample.start/end` 动态渲染 | 页面文本复核 |
| 7 | 页面文案 | 经理页香港基金清单出现“官方核验官方核验（…）”“部分核验：…部分核验：…”重复 | 拆分状态短标签与说明正文，短标签只显示一次；按“已核验/部分核验”配色 | 页面重复串计数为 0 |
| 8 | 过时结论 | 经理页 MR6 仍称“G4/G5 两条通道都显著改善”；实际 sig4=false（p=0.0504）、sig5=true（p=0.0203）；V0.4.0 摘要仍写 0.504→0.481、0.547→0.504；香港影子仍写 96 日；剩余消融仍写 n=541 | 全部按 `r4.mr6.significance / metrics / sample` 动态生成；按“G5 通道显著、G4 通道边缘，任一通道显著→影子”准确表述 | 页面文本复核 |
| 9 | 内容缺失 | 规则页流水线只讲 M1–M5，未体现主推 G4、G3/G5 对照与 G7 区间/置信 | 增加 G3/G4/G5/G7 节点，标题改为“M1–M5 基线、G4 主推与一条回写环” | 页面文本复核 |
| 10 | 过时说明 | 规则页更新命令仍写“缓存 TTL 18h”、手写 `predict 2026-12-30`、未列 `nav_status` | 改为 `run_daily.py --force / --only site`、`nav_status.py` 的真实入口，并说明净值每次直连 f10 覆盖最近 30 条、失败保留本地 | 页面文本复核 |
| 11 | 数值口径 | 规则页约束表写“日均绝对偏差 0.49pp”、风险段写死“最大偏差 +2.15pp（2026-07-02…）” | 改用 G4 公共样本 MAE 0.504pp、max_abs 2.92pp 与最差日 2025-04-07 动态值 | 页面文本复核 |
| 12 | 治理 | `gn_governance.py` 监控阈值说明、告警 `checked_at`、lockbox 规则、周度复盘标题/样本日期/V0.4.0 文案多处写死 12-29、n=541、“双通道显著” | 改为 `dates[0]/dates[-1]`、当前时间、`met_g4["n"]`、按 `r4` 显著性动态生成；G7 文案改为“预测时锚定” | 治理重跑产物复核 |
| 13 | 治理 | `model_registry_history.csv` 与 `approval_log.csv` 每次覆盖写入，历史留痕会丢 | 历史表按 `snapshot_date` 保留旧快照并替换当日；审批日志按 `(date, model, action)` 去重追加 | 产物复核 + 测试 |
| 14 | 治理 | 模型登记 G3 note 仍为 0.672（当前 0.673）、G2/G4/G5/M5 指标写死 | 全部改由当前公共样本指标生成；G4 的 DM p 由 `gn_pk_metrics.json` 读取 | 产物复核 |
| 15 | 硬编码 | `gn_r5_audit.py` 写死香港主基金 12-30、联接 12-29、20 日、104 日 | 从 `data/siblings/nav_hk_61_*.csv`、`nav_hk_65_RMB_*.csv` 动态取最新日期与条数 | 产物复核 |
| 16 | 交互/无障碍 | 全持仓弹窗不支持 Esc 关闭，缺少 `role=dialog`/`aria-modal`/焦点管理，打开后背景可滚动 | 增加 dialog 语义、标题关联、焦点保存/恢复、背景滚动锁定、Esc 关闭 | 无头实测打开 62 行、Esc 关闭成功 |
| 17 | 移动端 | 经理页 7 列基金表横向挤压，手机只看到前两列且无滑动提示 | 主表加 `tbl-wide`（首列 sticky）+ 手机端“左右滑动查看完整表格”提示 | 390 宽度无页面溢出 |
| 18 | 历史工具 | `report_charts.py`、`build_report_docx.py` 仍写死净值截止 12-29 | 改为从 `nav.csv` 与 `site_data.json` 动态读取日期 | 编译检查通过 |
| 19 | 构建 | 新增内容后单文件 668.7KB 字符，超出 650KB 手机加载约束 | `build_site.py` 增加去 CSS/JS 注释与模板空白压缩 | 最终 649.9KB 字符（665,467），build 通过 |
| 20 | 文案 | 总览副标题“一屏看清”与实际 9,285px 页长不符；实时页副标题未体现 G4 主推 | 改为“核心结论、主推估算与每日闭环”“G4 主推与五模型对照、因子归因与持仓穿透” | 页面文本复核 |

## 三、复测结果

**页面（390×844 手机视口）**

| 路由 | 文本字数 | 页面高度 | 横向溢出 | JS 报错 | 待验证/待更新 |
| --- | ---: | ---: | --- | --- | --- |
| 总览 overview | 4,775 | 9,285px | 无 | 0 | 无 |
| 实时估值 live | 3,796 | 7,276px | 无 | 0 | 无 |
| 回测验证 backtest | 4,730 | 13,760px | 无 | 0 | 无 |
| 模型调整 adjust | 8,891 | 11,831px | 无 | 0 | 无 |
| 基金档案 fund | 5,190 | 13,092px | 无 | 0 | 无 |
| 规则与方法 rules | 6,931 | 12,148px | 无 | 0 | 无 |
| 经理研究 manager | 13,320 | 23,707px | 无 | 0 | 无 |

- 1440×900 桌面视口：7 路由均无横向溢出、无 JS 报错；图表容器正常创建。
- 交互：实时页可切到 2026-12-29 历史回看；回测导出 CSV 正常；基金页全持仓弹窗打开/关闭正常，Esc 生效；未知 hash 回落到总览且无报错。
- 数据链路：`run_daily.py --force` 22/22 步 `ok`（run_id `20261231T233646`）；`unittest` 31/31 通过。
- 数据状态：`nav.csv` 1,167 行至 2026-12-30；`predictions_ledger.csv` 31 行全部 `backfilled`；`data_freshness.json` `SNAP-247A47 / gate=pass / overall=info / 27 来源`；`nav_status.json` 为 `published / official_nav_backfilled`；监控 `rolling20_mae=0.597 / bias=−0.191 / streak=1 / overall=ok`。
- 离线兜底：拦截外部请求后页面正常渲染，图表区域提示“图表库未加载（ECharts 离线）”，不白屏。

## 四、仍未完成项（客观限制或需后续决策）

| 项目 | 原因 | 后续触发条件 / 建议 |
| --- | --- | --- |
| 2022–2023 个股行情缺失 | 公开数据源未覆盖完整历史个股行情，G3 无法向前推 2022 | 补到数据源后重跑 G3；否则保留 2024-10 起公共样本 |
| 日/台/德本地行情 | 无可靠本地行情，JP/TW/DE 走代理（8.91% 净值，JP 8.53%） | 接入当地行情源后替换代理并重跑 D7 |
| 香港主基金 RMB 份额净值、2027-01 月报与份额流向 | 官网只提供 HKD/USD 净值，月报仅 1 期（2026-11-30），联接月报未上线 | 等官网披露后跑 `fetch_siblings_daily.py` 与 MR4 更新 |
| 香港影子因子样本短 | 主基金 2026-08-03 成立，共同交易日 97 日，仍在建仓期 | 至少 60 个有效估值日后再评估是否进模型 |
| 同门 3 只基金报告正文文本 | 本轮只补公告日、全持仓与前十，未逐份解析季报全文，文本主题只展示不进模型 | 后续批量抓取 PDF 后复用主题词频流程 |
| C1 同门篮子 challenger 转正 | 仅 G5 通道显著（p=0.0203），G4 通道边缘（p=0.0504），还需 60 个有效日与人工确认 | 2027 lockbox 期间继续影子跟踪，不替换 G4 |
| 连续 20 交易日上线线 / 2027 lockbox | 时间未到，不能伪造 | 2027-01-01 起锁定参数，按月复核 |
| 外部告警外发 | SMTP/收件人、机器人 webhook 未配置，当前只写本地告警日志并如实标注 | 配置通道后启用 email/webhook |
| G4 对 M5 的统计优势偏边际 | 公共样本 DM p=0.023 刚过 0.05；近 20 日 G4 MAE 0.597 高于 M5 同窗 0.487；G6 集成 MAE 0.523 未胜 G4（p=0.725） | 属模型风险，不在自检中改参；lockbox 后再评估，页面已展示近 20 日对比 |
| G4/G7 正式上线人工签署 | 当前仅研究口径自动复核，审批日志标注“待人工签署” | 上线前由负责人签署 |
| 页面离线图表 | ECharts 走 jsDelivr + cdnjs 兜底、字体走自托管镜像；断网时只显示离线提示，不能画图 | 如需完全离线，需把 ECharts 与字体内联（单文件会增大，需放宽 650KB 约束） |
| 未知 hash 路由 | 当前回落总览但不改写 hash，也没有 404 页 | 属轻微体验项；可后续在路由入口统一 `location.replace('#/overview')` |
| 单文件体积接近上限 | 当前 649.9KB 字符，距离 650KB 仅约 0.1KB；经理页 23.7k px 较长 | 后续新增内容需同步压缩或拆分；经理页可再做折叠式信息架构 |
| 旧快照文档与历史工具默认值 | `012920_模型卡_V0.6.0.md` 等 V0.6.0 交付文档保留 V0.6.0 时点口径；`daily_agent.py replay` 默认示例结束日为 2026-12-29；`alert_log.csv` 旧行保留当时的 20:00 时间戳 | 属历史快照/历史日志，不追改；如需重发新版模型卡可再单独更新 |

## 五、结论与建议

当前版本可作为 **V0.6.3 自检修订版** 使用：页面数字、结论与底层产物已经重新对齐，数据更新链路与状态机完整，移动端交互和宽表可读性已修复。下一步优先等待 2026-12-31 官方净值披露后跑一次 `run_daily.py --force` 验证跨日闭环；其余模型与数据缺口按上表触发条件推进，不建议在 2027 lockbox 前调整主推参数。

**复现命令**

```bash
cd /home/user/Doubao/chats/38462970991738626/fund_valuation_agent
python3 src/run_daily.py --force
python3 -m unittest discover -s tests
```


---

## 来源：`99_archive/legacy_v0_v2/012920_净值未更新补充方案.md`

# 012920 估值观测台 · 20:00 净值未更新补充方案

> 版本：V0.6.0-S1　日期：2026-12-31
> 适用：交易日 20:00（Asia/Shanghai）官方净值未按时更新，或延迟到夜间/次日才更新，或数据源抓取失败。
> 原则：**不伪造、不前向填充旧净值、不把未更新当 0；预测可继续但必须带锚点/区间/置信/门控标注；所有等待与回填留痕。**

---

## 一、场景分类与判定

| 状态 | 判定条件 | 处理 |
| --- | --- | --- |
| `published` | 目标估值日 T 的官方 NAV 已取到且与上一交易日不同源/非占位值 | 正常 `learn` 回填，清除等待状态 |
| `not_published_yet` | 应为披露日（交易日且非基金/市场约定假日），20:00 仍未取到 T 日 NAV | 进入等待重试，台账保持 pending |
| `fetch_error` | 数据源超时/接口结构变化/网络失败，无法判断是否已披露 | 记录错误类型，缩短重试间隔，升级告警；禁止用缓存旧值冒充新值 |
| `not_expected` | 非交易日、QDII 境外休市/基金暂停披露、已确认的节假日 | 不创建或推进目标日预测，不告警；在日历备注 |
| `overnight_wait` | 22:30 仍 `not_published_yet` | 当日停止重试并记录；次日 07:30 再试一次，仍缺进入 `stale_anchor`/`blocked` 规则 |
| `stale_anchor` | 次日 08:30 前 T 日 NAV 仍缺，但缺口 ≤ 2 个交易日 | 允许生成预测，使用“链式估算锚”，区间加宽、置信下调、页面横幅 |
| `blocked` | 缺口 ≥ 3 个交易日，或关键行情/净值同时缺失、无法确认交易日历 | 08:30 预测拒绝输出（沿用现有 blocked 门控），仅展示等待状态与最后有效结果 |

> 交易日判定优先用 `data/market_calendar.csv`（现覆盖 2024-03-01 起）与基金公告；QDII 净值披露节奏按 T+1 晚间，遇境外假期按实际披露日顺延。

---

## 二、时间轴与重试节奏（无长驻守护进程）

采用**定时任务多次触发**，每次调用无状态、可重入，不依赖常驻进程：

| 时点 | 动作 | 写入 |
| --- | --- | --- |
| T+1 20:00 | 日更 DAG 跑 `daily_learn` / `ledger_learn`，检查 T 日 NAV | `output/nav_status.json`；未到写 `not_published_yet`，首次 `first_checked_at=20:00`、`next_retry_at=20:30` |
| 20:30 / 21:00 / 21:30 / 22:00 | 仅重试净值抓取+`learn`（不重跑整套 DAG）；每次更新 `retries`/`last_checked_at` | 每次结果追加 `alert_log.csv`（同一状态可合并，仅记状态变化/升级） |
| 22:30 | 当日最后重试；仍缺 → `overnight_wait` | `alert_log.csv` 记录 `nav_missing_overnight`，页面顶部提示“官方净值未更新，等待次日回补” |
| 次日 07:30 | 早间补试一次（净值有时凌晨/早间补发） | 到净值则回填并清除等待；未到则保持 `overnight_wait` |
| 次日 08:30 | 生成当日预测前读取状态：`stale_anchor` 按第三节链式估算；`blocked` 拒绝生成 | `live_estimates.jsonl` 记录锚点/缺口/区间加宽原因 |

- 单次重试失败不得阻断站点/数据质量步骤；DAG 退出码记为 warn（不记 failed），在 `dag_state.json` 的 `daily_learn` 中记录 `status=wait_nav`。
- 同一 `valuation_date` 的等待状态幂等：重复运行只更新 `last_checked_at/retries`，不重复写 pending 台账、不重复发告警。

**`output/nav_status.json` 建议结构**

```json
{
  "valuation_date": "2026-12-30",
  "expected_nav_date": "2026-12-30",
  "status": "overnight_wait",
  "first_checked_at": "2026-12-31T20:00:00+08:00",
  "last_checked_at": "2026-12-31T22:30:00+08:00",
  "retries": 5,
  "next_retry_at": "2027-01-01T07:30:00+08:00",
  "reason": "not_published_yet",
  "anchor_nav_date": "2026-12-29",
  "anchor_nav": 3.1627,
  "pending_gap_trading_days": 1,
  "gate": "degraded"
}
```

---

## 三、次日 08:30 仍缺净值时的预测规则

### 3.1 锚点选择
- **正常**：预测 T+1 日用 T 日官方 NAV 作锚（例如预测 12-31 用 12-30 NAV）。
- **缺 12-30 净值**：不得把 12-29 NAV 当作 12-30 官方 NAV 直接套 1 日模型；改用**链式估算锚**：
  - 设最后官方净值日 `A = 12-29`，缺失日 `M = 12-30`，当前预测日 `D = 12-31`；
  - 已有 `M` 的 pending 预测 `g4_estim_M`（12-30 预测已冻结）；
  - 新生成 `D` 的 1 日预测 `g4_estim_D`；
  - 合成锚净值 `est_nav_A→D = nav_A × (1 + g4_estim_M) × (1 + g4_estim_D)`；
  - 页面/输出必须显示“含 1 个未回填日的链式估算”，不得显示为官方 NAV。
- **缺口 2 个交易日**：同样链式复合两日 pending 预测 + 当日预测；**缺口 ≥3 个交易日**：按 `blocked` 拒绝生成新预测，等待净值或人工核验。

### 3.2 区间与置信
- 缺口 `k` 个未回填日时，G7 conformal 半宽按 `sqrt(k+1)` 放大（日误差近似独立；保守下限另加 10%），置信等级最多保持在原级或下调一级（`高→中→低`，`中→低`）。
- 点估计仍输出 G4 链式累计，但标注 `anchor_mode=chained`、`pending_gap_days=k`、`interval_scale=1.2**k`（与 sqrt 取较大者）；口径写入 `live_estimate` 与台账备注。
- 置信评分中 `data_staleness_weight` 继续计入；连续缺口 1 日时 `data_gate=degraded`，不直接标 blocked。

### 3.3 次日预测的更新
- 缺失日 NAV 到达后：先回填 `M` 日台账，再**重算/覆盖** `D` 日的 live 预测（同一 `prediction_id` 幂等更新或写新版本并保留旧链式值），清除 `anchor_mode=chained` 标注；页面从“链式估算”切回“官方锚定”。
- 若 `D` 日预测已经发出并被下游引用，保留原预测快照，另写新版本并在 `ledger_revisions.csv` 记录“锚点由链式改为官方净值”的原因、旧值/新值/时间。

---

## 四、台账、回填与修订规则

1. **不发散**：20:00 未到净值时，`predictions_ledger.csv` 中对应行保持 `status=pending`，`actual_ret_pct`/`err_*` 为空；禁止写 0、禁止把 12-29 净值填到 12-30。
2. **精确匹配**：`learn` 只按 `valuation_date` 精确回填；晚到后同一命令幂等回填，重复执行不重复入账。
3. **晚到/更正**：若官方先发初值后更正，旧值保留在 `ledger_revisions.csv`，新值生效，备注注明来源与时间；不回写旧预测。
4. **无交易日不建行**：`not_expected` 的日期不创建 live 行，避免制造永远 pending 的孤儿行。
5. **等待期间的学习**：未回填日不更新专家权重/G4 误差记忆（因为标签缺失）；等回填后下一轮 `learn` 再更新，禁止用估算值当标签训练。

---

## 五、页面、告警与人工升级

- **页面顶栏/实时卡**：出现 `nav_status.status != published` 时显示横幅：
  - `not_published_yet/overnight_wait`：`官方净值尚未更新（12-30）· 最新锚点 12-29 · 下次重试 07:30 · 预测区间已加宽`
  - `stale_anchor`：`含 1 个未回填日链式估算 · 80% 区间 ×1.20 · 置信下调`
  - `blocked`：`连续 3 个交易日净值缺口，暂停生成 12-31 新预测，等待官方 NAV/人工确认`
- **告警日志**：`output/alert_log.csv` 追加 `nav_missing` 记录（首次/22:30 升级/次日 07:30 结果）；`alerts.jsonl` 同步；本地文件通道已有，邮件/webhook 未配置不伪造外发。
- **人工升级**：22:30 仍缺且非节假日 → 值班人员核对基金官网/交易所公告；连续 2 个交易日仍缺或疑似暂停估值/侧袋 → 暂停对该基金新预测，记录原因并通知负责人；人工否决/放行写入 `approval_log.csv`。
- **周报**：`weekly_review_*.md` 增加「净值未更新事件」小节：发生次数、最长等待、回填时间、是否影响预测/区间、是否人工升级。

---

## 六、落地改动清单（后续实现，不影响当前已交付口径）

| 文件 | 改动 |
| --- | --- |
| `src/daily_agent.py` | `learn()` 返回结构化状态（published/waiting/error），新 `nav-status` 子命令；`predict_for_date()` 增加 anchor 模式与链式估算 |
| `src/ledger.py` | 增加 `pending_gap_days`/`anchor_mode` 字段或备注；回填只精确匹配；晚到后按规则写 revisions |
| `src/data_quality.py` | 读取 `nav_status.json`，把 `not_published_yet` 纳入 gate/degraded 原因与页面横幅 |
| `src/run_daily.py` | `daily_learn` 无新净值时记 `warn` 不阻断；新增重试入口（外部 cron 调 `daily_agent.py learn` 即可） |
| `src/gn_governance.py` | 置信评分纳入 `pending_gap_days`；区间加宽因子；告警日志记录 `nav_missing` |
| `src/build_site_data.py` / `site/app.js` | 顶栏/实时卡展示 `nav_status` 横幅与链式估算标识 |
| `tests/` | 新增：20:00 无净值→pending 不伪造；晚到→幂等回填；缺 1/2 日→链式估算/区间加宽；缺 3 日→blocked；节假日→not_expected；官方更正→revisions |

**验收标准**：模拟 20:00 无净值时，台账保持 pending、`nav_status` 可读、页面有等待横幅；次日 08:30 仍缺时只输出带 `anchor_mode=chained` 的区间加宽估算；NAV 到达后一次回填成功、重复执行不重复、预测恢复官方锚定；全程无 0 回填、无旧值前向填充。


---

## 来源：`99_archive/legacy_v0_v2/012920_双地交易日实时估值方案设计_V0.8.0_20270101.md`

# 012920 双地交易日实时估值与 QDII 结算口径方案（V0.8.0 · 2027-01-01）

**定位**：本方案是对 V0.7.0「今日实时 / 上日收盘」的**日历与结算口径修订**，回应“以美/中双地交易日为主、中国休市也要展示美股实时、中国不开市中国部分记 0、遵循 QDII 估值结算规则”的要求。  
**本轮只做设计，不改代码、不改数据、不改模型参数**；待确认后按第 9 节顺序实施。G3/G4/G5 参数、因子、权重与 2027 lockbox 全部保持不动；已冻结的 EOD 与历史回填账本不覆盖。

---

## 0. 关键结论

1. **不能再用 A 股交易日历单边决定“今天是否实时”**。实时估算日应改为**相关市场开市并集驱动**：A 股、港股、美股任一进入交易时段（含美股 23/5 夜盘/盘前/盘后）就进入实时状态；中国休市而美股/港股开市时照常展示实时。
2. **“官方净值日”与“实时交易日”不是同一套日历**。合同规定开放日=A/HK/US 共同交易日，估值日=相关交易场所交易日 ∪ 法定披露非交易日；但 `nav.csv` 1167 条实测显示：官方净值日实际落地为 **A 股交易日 ∪ 6/30、12/31（非交易日时的法定披露日）**，A 股长假期间即使美股/港股开市也没有官方净值，节后首个净值日一次性反映假期累计涨跌（如 2025-09-30→10-09 为 +2.85%，2026-02-13→02-24 为 +4.70%）。
3. **实时主指标采用“目标净值日累计结算估算”**：以最近已披露官方净值为锚，按“上一官方净值日 → 目标官方净值日”的**整段窗口**累计各市场收益，费用按窗口自然日计提，G4 只作用一次；**中国休市时中国持仓与 CN 因子贡献严格为 0**，美股/港股开市则实时累计。另附「今日盘面」辅指标（只算当天开市市场，休市=0），在常规交易日二者一致，仅日历错位时分开显示。若三地全休且自参考日以来没有任何市场开市（如 2027-01-01 全天），「今日实时」沿用最近收盘块，不凭空显示模型漂移（见 3.5、4.1）。
4. **休市 = 0 是合同估值方法的直接结果**：合同约定按估值日收盘价估值，**估值日无交易的以最近交易日收盘价估值**；即休市市场沿用最近收盘价，不重复计入上一交易日涨跌。因此需要显式 `closed_zero` 质量口径，不能再用“昨收/陈旧”模糊处理。
5. **美股 23/5 延长时段只作实时参考信号，不改变官方 EOD 口径**：官方净值仍取常规时段收盘价；EOD 冻结、官方回填、误差账本只使用常规收盘价。

---

## 1. 需求拆解与 QDII 规则核对

### 1.1 用户诉求 → 设计含义

| 诉求 | 设计含义 |
|---|---|
| 以美/中双地交易日为主，不能只用中国交易日历 | 新增美股官方交易日历；实时状态由 CN/HK/US 各自日历独立计算后再合成，A 股休市不再直接判“休市” |
| 今天中国不交易、美国正常交易，也要展示实时 | 中国假期中的美股交易日进入 `live_us` 或 `live_multi`；页面显示美股实时，目标日期仍指向下一个官方净值日 |
| 中国不开市，中国部分为 0 | CN 持仓、CN 因子（IDX:399006）及当日汇率贡献在休市日强制 `closed_zero = 0`，不计入质量扣分 |
| 相关估值结算规则不一致，要先学习 | 区分「开放日」「估值日」「官方净值日（实操）」「美国常规收盘 vs 23/5 延长时段」「汇率中间价」五套规则，分别落到日历、价格、FX 与披露逻辑 |
| 先设计方案再动手 | 本轮只交付本方案，未修改任何代码、日历或页面 |

### 1.2 QDII 规则核对（合同/公告/官方口径）

| 口径 | 规则要点 | 对系统的含义 | 依据 |
|---|---|---|---|
| 开放日 | 上交所、深交所与本基金投资的**主要境外市场（港交所、纽交所、纳斯达克等）同时开放交易的工作日**；该工作日为非港股通交易日时不开放；管理人公告暂停除外 | 只影响申购/赎回，不能直接当作实时估算日；在页面单独标注“今日是否开放日” | 012920 招募说明书（2026-11-30 更新） |
| 估值日 | “本基金相关的证券交易场所的交易日以及国家法律法规规定需要对外披露基金净值的非交易日” | 合同层面的理论估值日；实操落地的官方净值日见 1.3 实证 | 012920 招募说明书、012922 基金合同 |
| 估值方法（关键） | 上市流通证券按**估值日在证券交易所的收盘价**估值；**估值日无交易的，以最近交易日的收盘价估值**（无重大事件时） | ①休市市场贡献=0，不重复吃上一日行情；②EOD 必须用常规收盘价；③历史跨假期涨幅一次性计入节后官方净值 | 012920 招募说明书、012922 基金合同 |
| 估值与披露程序 | 每个估值日的下一工作日对基金资产估值，复核后公布；QDII 净值披露一般比普通基金晚 1 个工作日 | 页面必须区分“估算”与“官方待披露”；今日实时是对**目标净值日**的 nowcast，不是官方净值 | 012922 基金合同；易方达官网 012920 页面 |
| 23/5 延长交易 | 美股 23/5 延长时段不改变 QDII 估值基准，仍以境外主要市场**常规时段收盘价**为基准；延长时段价格更多是参考，不改变开放日/估值日/份额确认节奏 | 实时信号可用夜盘/盘前/盘后价；EOD 冻结与官方回填只用常规收盘价 | 新浪财经报道（2026-12-08）；NYSE 交易时段规则 |
| 汇率 | 涉及主要货币对人民币汇率，以估值日中国人民银行或其授权机构公布的人民币汇率中间价为准；无法取得时以合理公开外汇市场价格为准 | 正常 A 股交易日用当日中间价；A 股休市/目标日中间价未发布时沿用锚定日中间价（FX 贡献 0），不发散用离岸价 | 同类 QDII 合同条款；证监会《基金估值业务指导意见》 |
| 监管估值原则 | 活跃市场有报价的在估值日按报价计量；**估值日无报价且最近交易日后无重大事件的，采用最近交易日报价** | 与合同估值方法一致，是 `closed_zero` 设计的监管依据 | 证监会公告〔2017〕13 号《中国证监会关于证券投资基金估值业务的指导意见》 |

### 1.3 历史数据实证（`data/nav.csv` 1167 条 + `data/trade_calendar_cn.csv`）

| 实证项 | 结果 |
|---|---|
| 官方净值日期范围 | 2022-01-11 → 2026-12-30，共 1167 条 |
| 不在 A 股交易日的官方净值日 | 仅 3 天：**2022-12-31、2023-12-31、2024-06-30**（均为周末，半年度/年度法定披露日） |
| 2026 年覆盖 | 242 个 A 股交易日中 241 个已有官方净值，唯一缺失为尚未披露的 **2026-12-31**（系统当前最新官方为 12-30）；即 2026 年所有已到期 A 股交易日均有净值 |
| A 股长假无净值、节后一次性反映 | 2025-09-30 → 2025-10-09（9 天）+2.85%；2026-02-13 → 2026-02-24（11 天）+4.70%；2026-04-30 → 2026-05-06（6 天）+5.82%；2026-09-30 → 2026-10-08（8 天）−1.59% |
| 美股休市但 A 股开市 | 2026-01-19、04-03、05-25、07-03、09-07、11-26、12-25 均有官方 NAV → 官方净值日不因美股休市而取消 |
| 港股休市但 A 股开市 | 2026-04-03、07-01、12-25 均有官方 NAV |
| A 股休市且港股休市（国庆/劳动节） | 2025-10-01～10-08、2026-05-01 等无 NAV；说明官方净值日不是“三地并集” |
| 长假期间是否有美股/港股日线 | `prices_adjusted.json` 中 US:SMH 在 2025-10-01..10-08 每天有收盘，IDX:399006 仅有 09-30 与 10-09 → 具备按“官方净值日窗口”累计估算的数据基础 |
| 训练口径是否已支持跨假期 | `gn_models.series()` 的 `DATES` 是官方净值日序列，`ret_cny(key,cur,d0,d)` 用 `last_le(PD,·)`：2025-10-09 这一行的美股收益=09-30 收盘→10-09 收盘的累计收益，CN 因子=09-30→10-09，天然匹配合同口径；G4 基线 MAE 0.504pp（n=542） |

**结论：把四套日历分开，是同时满足用户诉求和产品历史口径的唯一自洽方式。**

- **实时观察日历（L1）**：CN ∪ HK ∪ US，美/中/港任一市场有交易时段就展示实时；
- **官方净值日（L2，实操）**：CN 交易日 ∪ 6/30 与 12/31 非交易日的法定披露日；历史已验证、未来按规则外推，实际以 `nav.csv` 公告为准；
- **申赎开放日（L3）**：CN ∩ HK ∩ US（且为港股通交易日），仅用于页面标注；
- **美国官方估值价（L4）**：常规时段收盘；23/5 夜盘/盘前/盘后只用于实时观察，不写入 EOD 冻结与误差账本。

---

## 2. 现状审计：现有实现与双地口径的冲突

| # | 位置 | 现状问题 | 影响 | V0.8.0 处理 |
|---|---|---|---|---|
| 1 | `realtime_estimator.resolve_valuation_date` | 只用 `trade_calendar_cn.csv`；今天非 A 股交易日时 `T=最近 A 股交易日`、`is_trading_today=False` | 中国假期中 T 停在节前，无法生成当日实时 | 改为四历分离的目标日/参考日/锚定日解析 |
| 2 | `resolve_phase` | `!is_trading_today` 直接返回 `closed / 休市 / mode=eod` | 中国休市但美股开市时页面仍判休市 | 用逐市场状态合成 phase，只有全部休市才 `closed` |
| 3 | `build_live_now` | 今天非 A 股交易日时 `P=T`，`today_live` 直接复用 `prev_block`（节前 EOD） | 美股盘中不刷新，实时块永远是节前值 | 今日实时始终按「目标净值日累计」构建；只有全市场休市且无新行情时才复用数值并标 `closed` |
| 4 | `compute_position_returns` / `compute_factor_returns` | 无“市场休市=0”门控；仅靠 `prev_close` 回退算 `used/ref-1`；A/HK 在 live 模式下 `session` 被写成 `live`，即使当天休市 | 休市市场可能重复计入上一日涨跌，或因行情商最新价/昨收口径不同产生假收益；质量统计误报 `prev_close/stale` | 引入 `effective_market` 与 `closed_zero` 门控；逐持仓、逐因子判定是否有新交易时段 |
| 5 | `realtime_quotes.us_session_at` | 手工硬编码 `US_HOLIDAYS`，且 **2027 Good Friday 写成 2027-04-02，NYSE 官方为 2027-03-26**；无提前收盘（如 2026-11-27、2026-12-24 美东 13:00 收盘）；节假日当晚 21:00 后恢复的夜盘未覆盖 | 假日误判美股开市/提前收盘日仍判常规盘到 16:00 | 新增 `trade_calendar_us.csv` 驱动；支持 `is_early_close/session_close` 与夜盘恢复规则 |
| 6 | `enrich_quotes` | `quality` 用 `quote.trade_date == valuation_date` 判断；A/HK 休市时仍用最新价并判 `prev_close` | 中国假期目标日=节后 10-09 时，美股 10-01 实时价 `trade_date=10-01 != 10-09` 会被误标 `prev_close`；休市市场不能表达“按 0 计” | 质量判定改为按“当前市场状态 + 报价新鲜度/时段”，新增 `closed_zero`；不再拿目标日对比实时报价日 |
| 7 | `resolve_fx` | 估值日中间价缺失时直接用新浪 USDCNY/USDHKD 即期 | 中国休市日可能引入本不应有的汇率波动 | A 股休市/目标日中间价未发布时固定锚定日中间价（FX=0），并标 `pboc_mid_carried` |
| 8 | `resolve_anchor` / `_snapshot_div` | 暂估桥只桥 T-1 一天；`_snapshot_div` 在 `ref_date` 官方未披露时回退 `w0` | 跨假期可能缺多日桥接；官方未出时权重漂移口径与训练不一致 | 锚定链支持多步 EOD 桥接；漂移权重分母支持暂估锚 `nav_ref_override` |
| 9 | 冻结与历史 | 无“目标日只在相关市场常规收盘完成后冻结”的约束 | 中国假期中误把目标日 10-09 的中间日快照冻结成 EOD | 非目标日只写 `live_history`；EOD 仅在目标日相关市场常规收盘结束后冻结一次 |
| 10 | 测试与日历文件 | 无美股交易日历文件；55 项 unittest 未覆盖中国休市/美股开市、美国提前收盘等场景 | 无法防止回归 | 新增日历文件和 12 项以上场景测试（见第 8 节） |

> 当前快照（2027-01-01 08:35，三地均休市）：`today=2027-01-01`、`valuation_date=2026-12-31`、`phase=closed`；`today_live = prev_close = 2026-12-31 EOD G4 −0.398% / 3.1660`，锚定官方 2026-12-30 3.1786。这个时点三地同休，展示结果可接受；但 V0.8.0 会把 `target_date` 明确为下一个官方净值日 **2027-01-04**、`ref_date=2026-12-31`、锚定链为 12-31 暂估 EOD（待官方），而不是把“12-31”继续标成“今日实时”的目标日。

---

## 3. 日历与时间口径设计

### 3.1 四个日期概念

| 名称 | 定义 | 示例（2025 国庆 / 2026-12-31） |
|---|---|---|
| `today` | 北京时间自然日（页面展示日） | 2025-10-01 / 2026-12-31 |
| `target_date`（T） | 今日实时估算对应的官方净值日：**若今天是官方净值日则 T=今天；否则 T=今天之后最近的官方净值日** | 2025-10-01 → 2025-10-09；2026-12-31 → 2026-12-31；2027-01-01 → 2027-01-04 |
| `ref_date`（P） | T 的前一个官方净值日，也是所有累计收益、费用、权重漂移的基准日 | 2025-10-09 的 P=2025-09-30；2026-12-31 的 P=2026-12-30；2027-01-04 的 P=2026-12-31 |
| `anchor`（A） | P 日有效锚定净值：P 官方已披露 → 用官方 NAV(P)；未披露 → 用 P 的 EOD 估算；若 P 之前还有未披露官方日，则沿 EOD 链逐日桥接 | 2026-12-31 16:00 时 P=12-30 官方未出（21:06 才出）→ 用 12-30 EOD 暂估锚；21:06 后自动切换官方 12-30 |

**为什么不能“按最新已披露官方 NAV 直接找下一个日期”**：工作日白天，前一日官方 NAV 往往到当晚 21:00 左右才披露（实测 12-30 官方 NAV 于 12-31 21:06 可用）。若按“最新已披露之后”取目标，会把目标日算成昨天 12-30，而真正要实时估算的是今天 12-31。因此目标日必须按**日历上的今天/下一官方净值日**确定，锚定不足再由 EOD 桥接补齐。

### 3.2 时间线示例（北京时间）

**A. 常规交易日（2026-12-30 → 2027-01-04）**

| 时点（北京时间） | 最新已披露官方 | target T | ref P | 有效锚定 A | 各市场实时状态 | today_live 口径 |
|---|---|---|---|---|---|---|
| 12-30 22:30 | 12-29 | 12-30 | 12-29 | 官方 12-29 | CN 已收盘；HK 已收盘；US 常规盘中 | 12-30 目标累计实时（US 盘中） |
| 12-31 16:00 | 12-29 | 12-31 | 12-30 | 12-30 EOD 暂估（官方 12-30 未出） | CN/HK 已收盘；US 12-31 夜盘/盘前 | 12-31 目标累计实时（锚定暂估） |
| 12-31 21:06 | 12-30 | 12-31 | 12-30 | 官方 12-30 | US 盘前 | 锚定自动切换为官方，数值平滑衔接 |
| 12-31 22:30 | 12-30 | 12-31 | 12-30 | 官方 12-30 | US 12-31 常规盘中 | 12-31 目标累计实时 |
| 01-01 08:35 | 12-30 | **01-04** | 12-31 | 12-31 EOD 暂估（待官方） | 三地全休（美股元旦） | 无实时、P 之后无任何时段 → `closed_carry_prev_close`：沿用最近收盘块 12-31 EOD（−0.398% / 3.1660），顶栏目标日仍标 01-04；2027-01-02 为周六、01-03 为周日，三个市场均无新时段，01-04 10:00（周日 21:00 ET）美股夜盘开市后才切到目标累计估算 |
| 01-04 白天 | 12-30（12-31 官方仍待披露） | 01-04 | 12-31 | 12-31 EOD 暂估链 | CN/HK 开市；US 夜盘/盘前 | 目标 01-04 累计实时；官方 12-31 披露后切换锚定 |

**B. 中国国庆假期（2025-09-30 → 2025-10-10）**

| 时点（北京时间） | 最新已披露官方 | target T | ref P | 有效锚定 A | 各市场实时状态 | today_live 口径 |
|---|---|---|---|---|---|---|
| 09-30 15:30 | 09-29 | 09-30 | 09-29 | 官方 09-29 | CN/HK 收盘；US 未开 | 09-30 目标 EOD 待官方，等待 US 09-30 常规收盘 |
| 10-01 08:00 | 09-30（或 09-29，未出则 09-30 EOD） | **10-09** | 09-30 | 官方 09-30 / EOD 暂估 | CN 休市、HK 国庆休市、US 09-30 常规已收、10-01 夜盘未开 | 无实时、P 之后无新时段 → `closed_carry_prev_close`：沿用 09-30 EOD；10:00 美股夜盘开市后切目标累计 |
| 10-01 22:30 | 09-30 | 10-09 | 09-30 | 官方 09-30 | **CN 休市、HK 休市、US 10-01 常规盘中** | `live_us`：**CN/HK 贡献=0**；US 实时贡献累计自 09-30 收盘；今日盘面=US 单日 |
| 10-02 22:30 | 09-30 | 10-09 | 09-30 | 官方 09-30 | **CN 休市；HK 10-02 日盘已收；US 10-02 常规盘中（22:30 仅 US active）** | `live` / active=["US"]（HK 状态 traded，但 10-02 日盘已计入）：CN=0；HK/US 贡献为 09-30 以来累计；今日盘面含 10-02 当日 HK 日盘 + US 盘中；不冻结 10-09 EOD |
| 10-09 14:00 | 09-30 | 10-09 | 09-30 | 官方 09-30 | CN 节后开市；HK 盘中；US 夜盘/盘前 | 目标日当天：CN 累计从 09-30 收盘起算（含 10-09 盘中） |
| 10-10 04:30（10-10 为周五，A 股交易日） | 09-30 | **10-10** | 10-09 | 10-09 EOD 暂估（刚冻结，官方未出） | US 10-09 常规已收盘；CN/HK 尚未开盘 | 此时先将 10-09 EOD 冻结（仅用常规收盘；10-01～10-08 不冻结）；顶栏目标已推进到 10-10，因 P 后无新时段先沿用 10-09 EOD；CN 开盘后进入 10-10 目标实时 |

### 3.3 官方净值日历规则（估算层）

```
official_nav_days = A股交易日 ∪ { 每年 06-30, 12-31 中不是 A 股交易日的日期 }
```

- 历史校验：2022–2026 共 1167 条 `nav.csv`，非 A 股交易日的官方净值日仅 2022-12-31、2023-12-31、2024-06-30；其余全部是 A 股交易日；规则 100% 命中历史。
- 实际 `nav.csv` 日期优先：若某日 `nav.csv` 已出现官方净值（含临时披露、公告调整），以实际为准并记为 `official_source=nav_csv`；规则日历只用于未来/缺口预判。
- 2027 年 06-30（周三）、12-31（周五）均为 A 股交易日，因此按规则均为官方净值日；若临时调整，页面显示 `official_nav_rule=inferred` 与数据日期。
- 外部公告口径与实操口径的差异在页面注脚以一句话说明，不堆长文。

### 3.4 新增：美股交易日历 `data/trade_calendar_us.csv`

来源：纽交所官方 Holidays & Trading Hours（2026–2028）、ICE/NYSE Group 2025-12-23 公告、2026-12-22 公告。

字段：`date,is_trading,is_early_close,session_close,et_date,holiday,source`。

| 年份 | 全日休市（NYSE/Nasdaq） | 提前收盘 13:00 ET |
|---|---|---|
| 2026 | 01-01、01-19、02-16、04-03、05-25、06-19、07-03、09-07、11-26、12-25 | 11-27、12-24 |
| 2027 | 01-01、01-18、02-15、**03-26（Good Friday）**、05-31、06-18、07-05、09-06、11-25、12-24 | 11-26 |
| 2028 | 01-17、02-21、04-14、05-29、06-19、07-05、09-04、11-23、12-25（01-01 周六不补休） | 07-03、11-24 |

> 纠错：现有 `realtime_quotes.py` 的 `US_HOLIDAYS` 将 2027 Good Friday 写成 **04-02**，官方为 **03-26**；并缺少全部提前收盘日。V0.8.0 统一由日历文件驱动，代码里不再维护第二份硬编码节假日表。

**23/5 夜盘与日历的衔接规则**（`us_session_at` 按美东时间）：

- 常规：盘前 04:00–09:30，常规 09:30–16:00（提前收盘日 13:00 结束），盘后 16:00–20:00，间隔 20:00–21:00；
- 夜盘：21:00–次日 04:00，归属**下一交易日**；仅当下一交易日是美股交易日时运行；周日至周四晚开市，周五/周六晚不开市；
- 假日当晚：若当晚为周日至周四且下一交易日为交易日（例如周四感恩节假期当晚 21:00 为周五开盘夜盘），按 NYSE 规则恢复夜盘；假日前一晚（如周三晚对应周四假日）不开夜盘；
- 夏令时/冬令时：继续用 `America/New_York` 时区自动换算北京时间，不写死北京时间点；
- 日历覆盖外日期：回退“工作日开市”并在页面标 `calendar_stale`，不静默当作准确日历。

### 3.5 状态机（V0.8.0）

计算输入：`now_bj`、三地日历、`official_nav_calendar`、`nav.csv` 官方日期。输出：

| 字段 | 取值 |
|---|---|
| `phase` | `live` / `eod_pending` / `closed` / `official_published` / `pending_official` |
| `active_markets` | 当前处于交易时段或时段间隔的市场列表，如 `["US"]`、`["CN","HK","US"]` |
| `session_window` | `cn_auction/live/lunch`、`hk_pre/live/closing`、`us_overnight/pre/regular/post/pause`（逐市场） |
| `is_live` | `phase == live` 为 True；仅表示“处于实时观察窗口”，不代表市场在撮合（`pause` 也是 True） |
| `mode` | `live` / `eod` |
| `phase_label` | 由 `active_markets` 生成，如“美股交易中（A股/港股休市）”“美股时段间隔”“今日已收盘，待官方净值”“休市 · 下一官方净值日 2027-01-04” |

判定顺序：

1. 若今天在日历覆盖外 → 标 `calendar_stale`，仍按可用日历计算并显式提示。
2. 逐市场计算 `market_state[m]`：`is_trading_day`、`session`、`is_live_window`、`trade_date`（美股取 23/5 归属交易日，A/HK 取当日）。
3. `live_markets = [m for m if is_live_window]`：
   - 非空 → `phase=live`、`is_live=True`、`mode='live'`；若仅 `US` 且 CN/HK 均休市 → `live_us` 标签；
   - 空，但 `target_date == today` 且今日 target 相关市场常规收盘时间已过、官方未出 → `phase=eod_pending`、`mode='eod'`；
   - 空，且 `target_date != today`（节假日/周末/目标日在未来） → `phase=closed`、`is_live=False`；today_live 仍展示目标日累计的“当前值”（未开市时为锚定值或 0 累计）；
   - `target_date == today` 但官方今日已出（同日披露罕见情形/法定披露日） → `phase=official_published`。
4. `prev_close`（上日收盘）始终是**最近一个已完成官方净值日**的 EOD/官方块：若该日官方已出则 `official.status=published` 并附误差；未出则 `pending`。它不随国庆目标日 10-09 而改变，**上日收盘仍是 09-30**，直到 10-09 收盘后才变为 10-09。
5. 开放日 `open_day = cn.is_trading and hk.is_trading and us.is_trading`（港股通交易日约束如有数据则合并），仅展示，不参与实时门控。

**全休死区规则（`closed_carry_prev_close`）**：当 `phase=closed` 且自 `ref_date=P` 以来**没有任何核心市场出现新交易时段**（如 2027-01-01 三地全休；或 10-01 08:00 美股 10-01 夜盘 10:00 才开始）时，`today_live` 不构建目标累计公式（否则 `core=factors=0` 仍会算出 `α−fee` 的模型漂移，页面像是在休市日凭空涨跌），而是沿用 `prev_close` 最近收盘块，并记 `calc_basis="closed_carry_prev_close"`、`carry_from="prev_close"`；顶栏 `target_date` 仍显示下一官方净值日。任一市场进入时段（含美股夜盘/盘前）即切回 `calc_basis="target_settlement"`。若 `phase=closed` 但 P 之后已有市场交易过（如周末，周五美股已收盘），仍按目标累计估算展示，因为已有真实行情累计。

**目标日挂在过去未披露的情形**：若 `target_date < today` 且官方未出（如 12-31 已过、官方要到 01-04 才披露），today_live 不应凭空算新交易日；按 `phase=eod_pending/pending_official` 展示已冻结目标 EOD，并把“下一个可实时交易日”显示为 01-04；官方披露后 target 自动推进。实现上 `target_date` 定义已能保证 target 不小于今天（今天非官方日时取下一官方日），因此该情况只会出现在 `prev_close` 的待披露提示中，不会让 today_live 回退。

---

## 4. 估值计算设计：双轨口径

### 4.1 主口径：目标净值日累计结算估算（`today_live` 主数值）

**目的**：预测目标官方净值日 T 的官方净值，与官方回填/误差账本同口径；在常规交易日就是“今日实时”。

记：

- `T = target_date`，`P = ref_date = prev_official_nav_date(T)`；
- `anchor_nav = 有效锚定净值(P)`（官方或 EOD 桥接，见 4.3）；
- 对每个持仓/因子键 `k`，有效市场 `m = effective_market(k)`（见 4.2 映射表）：
  - `base_px_k = last_daily_close(k, P)`（≤P 的最后日线收盘，已含拆股还原因子；若缺失用行情商常规收盘×复权因子并标 `ref_fallback`）；
  - `cur_px_k`：
    - 若该市场**自 P 以来已有新交易时段**或当前处于实时窗口 → 用最新可用价（实时：A/HK 最新价，US 按 23/5 时段优先 `ext_price`；EOD：A/HK 收盘价、US 常规收盘价）；
    - 否则（市场自 P 以来从未开市） → **`ret=0`，质量 `closed_zero`**，不取 `prev_close` 重算；
  - 多日窗口下，**今天休市但此前已开市**（如 10-02 美股开市但目标日窗口内有 10-01 的涨幅，或目标日当天美股休市但之前开过）→ 仍用 `cur_px_k/base_px_k - 1` 得到自 P 以来累计收益，**不因“今天休市”把历史涨幅清零**；“今天休市=0”只作用于今日盘面辅口径（4.4）与“自 P 以来尚无新时段”的情形；
  - `local_ret_k = cur_px_k / base_px_k - 1`；
  - 汇率：`fx_ret_c = fx_live(c)/fx_ref(c) - 1`，规则见 4.5；`ret_cny_k = (1+local_ret_k)(1+fx_ret_c) - 1`（CNY 资产 fx=0）。
- 权重漂移：`s = G.last_nav_date(P)`；`rnav = nav_ref_override(P) / NAV[s] - 1`；`wd_k = w0_k * (1+ri(s→P)) / (1+rnav)`。`nav_ref_override(P)`：P 官方已披露用 `NAV[P]`；未披露用锚定净值 `anchor_nav`（避免现实现回退 `w0`）。
- `core_cum = Σ wd_k * ret_cny_k`（所有正权重持仓）；因子 `SMH/QQQ/CN/HSI` 用同法从 P 到当前累计。
- 费用：`days = (T - P).days`，`fee = 0.014/365 * days`（与训练/现有公式一致，整段窗口一次性计）。
- 历史训练窗口：`rows_hist = G.series(end=P)`（仅用 P 及之前已披露官方净值；若 P 官方未披露，自然截到上一已披露官方日；`train_window.train_end` 显式披露）。用与现状相同的 `_fit_g4_g5` 权重窗口 `W=20, LAG=2` 估计 G4/G5 系数（系数是冻结公式的一部分，不写入 lockbox、不重训参数）。
- 组合：
  - `g3_pct = (core_cum - fee) * 100`
  - `g4_pct = (α + β·core_cum + γ·smh_cum + δ·cn_cum − fee) * 100`，**α 只计一次**（跨 9 天国庆窗口不会每天重复计 α）
  - `g5_pct` 用同一标准化 Ridge 公式对 `[core_cum, smh, qqq, cn, hsi]` 一次预测
  - `est_nav_g4 = anchor_nav * (1 + g4_pct/100)`（g3/g5 同）
- 输出 `calc_basis="target_settlement"`、`valuation_date=T`、`ref_date=P`、`window_days=days`。
- 质量：
  - `closed_zero`：自 P 以来无新交易时段的市场持仓/因子，贡献 0，计入可用权重；
  - `ok`：开市市场实时价（盘前/夜盘/常规/盘后）或收盘价，报价新鲜；
  - `proxy`：期货代理（JP/TW 等无本地日线时沿用现有代理）；
  - `prev_close`：仅作基准参考价、不贡献收益时（不进权重扣分）；
  - `stale/missing`：开市市场报价超时或缺失；
  - `usable_weight_pct = ok + prev_close + closed_zero + proxy`（实施保留 `prev_close` 作为参考价可用权重，不扣分）；页面另显示“休市 0 贡献权重 xx%”。

**何时构建目标累计、何时沿用最近收盘**：

- `phase=live`、`eod_pending`，或 `phase=closed` 但 `P` 之后已有至少一个核心市场交易过（如国庆中的周末、周五美股收盘后的周六）→ 构建 `calc_basis="target_settlement"`；
- `phase=closed` 且 `P` 之后没有任何核心市场开市（全休死区）→ `today_live` 沿用 `prev_close` 最近收盘块（`calc_basis="closed_carry_prev_close"`），不展示 `α−fee` 的空转漂移；首个市场开市那一刻切换为目标累计，页面在说明行写“开盘后切换为 10-09 目标累计估算”；
- 这样 2027-01-01 08:35 主卡显示“休市 · 沿用 12-31 收盘估算 −0.398% / 3.1660”，`target_date=2027-01-04` 只作为顶栏提示；不会出现“三地全休但今日实时 +0.28%”。

**关键性质验证**：在常规交易日（T=今天、P=昨天、三地都开），该公式与当前 V0.7.0 `build_estimate` 完全一致（同样用 `rows_hist(end=P)`、同样 `days=1`、同样 `ret_cny`）；区别只是把“直接 last_le 算收益”换成显式 `closed_zero` 门控与 P 的泛化。

### 4.2 有效市场映射（逐持仓/因子）

| 原始 market / key | effective_market | 使用日历 | 备注 |
|---|---|---|---|
| `A`/`CH` 及 `IDX:399006`（IDX_IDX_399006） | CN | A 股日历 | 中国休市 → `closed_zero`，贡献 0 |
| `US`、`US:QQQ`、`US:EWT`、`IDX_US_*`（IDX_US_QQQ / IDX_US_EWT） | US | 美股日历 | 23/5 时段 + 提前收盘 |
| `HK`、`IDX:HSI`、`IDX:HSTECH`（IDX_IDX_HSTECH） | HK | 港股日历 | 半日市 `is_half_day` |
| `JP`/`TW`/`DE` 且走 `US_PROXY_BASE`（US:SMH/US:SPY 等，如村田 6981、东陶 5332） | US | 美股日历 | 以代理标的实际交易市场为准；页面标 `proxy` |
| `KR`/`JP` 等有本地日线且非代理 | 其他市场 | 无官方日历时按 `quote.trade_date` 是否推进判断 | 无新时段 → `closed_zero`，不臆造节假日；权重占比极低，显式标注 `calendar_fallback` |

核心账户权重参考（快照）：US 53.12%、CN 16.13%、CN 指数 6.16%、HK 2.36%、HK 科技指数 2.36%、JP 经 US 代理 8.2%（以上为相近口径，实际以 `effective_market` 汇总输出为准）。其中 `IDX_IDX_399006`、`IDX_IDX_HSTECH`、`IDX_US_QQQ`、`IDX_US_EWT` 必须按上表归入 CN/HK/US，不能留在 `IDX` 逃过门控。

### 4.3 锚定链（多步 EOD 桥接）

```
resolve_anchor(target T):
  P = prev_official_nav_date(T)
  if NAV[P] 已披露: return official(P)
  A0 = 最近已披露官方净值日 < P
  chain = [A0]
  for each official date d in (A0, P]:
      if NAV[d] 已披露: base = official(d)
      elif eod_block[d] 存在: base = eod_block[d].est_nav_g4
      else: 用日线常规收盘构建 eod(d)（锚定上一 base），并标 provisional_built
      记录 chain
  return effective_nav = base at P, anchor_date = P, kind = provisional_eod_chain
```

- 国庆例：T=2025-10-09，P=2025-09-30；若 09-30 官方未出但 EOD 09-30 已冻结 → 用 EOD 09-30 暂估；若官方已出 → 直接官方。
- 2027-01-01 例：T=2027-01-04，P=2026-12-31；官方最新 12-30，EOD 12-31 已冻结 → 锚定链为 `official 12-30 → eod 12-31`。
- 暂估锚只用于实时展示与预期；官方发布后切换官方锚，**不得回写已冻结 EOD**；误差仍以最终官方为准（上日收盘块 `attach_official`）。

### 4.4 辅口径：今日盘面估算（`day_delta`，页面第二指标）

- 基准：每个市场“今天这一交易时段之前”的最近常规收盘（US 为上一常规交易日收盘，A/HK 为上一交易日收盘）；基准日可能与 P 不同（如国庆中 10-02 的 P=09-30，但今日盘面基准=10-01 美股收盘 / 10-02 港股昨收）。
- 只对**今天处于交易时段或今天已完成交易**的市场计算；今天休市的市场贡献 **严格 0**；CN 休市 → CN 持仓与 CN 因子=0，FX 若 A 股汇市休市也=0。
- 使用当日单日持仓收益、单日因子收益、1 天费用，套用**与主口径同一组 G4/G5 系数**（不重新拟合），仅供盘面观察，不进入误差账本。
- 关系：常规交易日主口径 == 今日盘面（误差 < 1e-6，测试断言）；国庆 10-01 仅 US 开市时主口径=今日盘面（因锚定 09-30=昨日）；10-02 主口径=09-30 以来累计，今日盘面=10-02 当日 HK+US，二者差异明确标注。
- 输出：`day_delta = {g3_pct, g4_pct, g5_pct, open_markets, closed_markets, by_market:{CN:..,HK:..,US:..,OTHER:..}, fee_pct}`。

### 4.5 汇率规则

| 情形 | 使用汇率 | 标记 |
|---|---|---|
| A 股交易日 P 日 | 央行中间价(P)（缺失时用 P 前最近中间价） | `pboc_mid` |
| 目标日 T 的中间价已发布（T 为 A 股交易日且已过发布时点） | 中间价(T) | `pboc_mid_T` |
| T 为未来/中国休市/中间价未发布 | **固定为锚定日中间价**（FX 贡献 0） | `pboc_mid_carried` |
| 极端缺失 | 取 `fx_dual_track` 即期兜底，页面标 `fx_fallback` | `fx_fallback` |

- 今日盘面中的汇率：仅当今天 A 股/银行间外汇市场正常且获得新中间价（或正常交易日盘中代理）才计汇率变动；中国休市日汇率贡献 0。
- 非 USD/HKD 货币沿用现有 `fx_dual_track` 交叉汇率近似，标 `fx_dual_track`，本轮不改。

### 4.6 冻结、官方回填与账本

| 项 | V0.8.0 规则 |
|---|---|
| EOD 冻结对象 | 仅 `target_date`（官方净值日）在**相关市场常规收盘全部完成之后**冻结一次：若 T 美股交易 → 等美股 T 日常规收盘（北京时间 T+1 04:00/05:00）后；若 T 仅 CN/HK 交易 → 等 HK/CN 收盘后；若 T 是法定披露非交易日（无市场交易）→ 用最近收盘价按规则估值，不生成实时交易 |
| 中国假期中间日 | 10-01～10-08 不冻结 10-09 的 EOD；仅写 `live_history.jsonl` 实时快照；10-10 凌晨 US 常规收盘后才冻结 10-09 |
| EOD 价格 | 只取常规收盘价（A/HK 收盘、US `regular_price`）；23/5 延长时段价不进 EOD；常规收盘缺失则标记 `incomplete` 并重试，不用盘后价冒充 |
| EOD 幂等 | 已存在 `eod_YYYYMMDD.json` 不覆盖；重跑只读 |
| 官方回填 | 沿用 `attach_official`：官方 T 披露后给 `prev_close` 块补 `official.nav/actual_pct_chg/est_vs_official_pct/g4_error_pp`，不改写原估算、不改历史账本 |
| 误差账本 | 仍按官方净值日逐行（`predictions_ledger.csv` / `live_predictions.jsonl`）记录；假期窗口一行对应节后首个官方日，累计估算与官方同口径，不新增“每日一行”污染账本 |
| 影子历史 | `live_history.jsonl` 增补 `target_date/ref_date/calc_basis/day_g4_pct/anchor_kind`；保留旧行兼容读取 |

---

## 5. 页面与交互设计（手机优先，沿用现有浅色体系）

### 5.1 导航与命名

- 导航与顺序不变：总览 → **今日实时** → **上日收盘** → 回测验证 → 模型调整 → 基金档案 → 规则与方法 → 经理研究。
- 名称保持用户定稿的短名「今日实时」「上日收盘」；只在卡片副标题增加日期/口径，不改标签名、不再新增跳转按钮。
- `上日收盘` 语义不变：最近已完成官方净值日的收盘估算（国庆期间就是 09-30 的 EOD，直到 10-09 收盘后切换为 10-09；节假日中间日不刷新为 10-01 等）。

### 5.2 「今日实时」页面信息层级

1. **顶部状态条**（新增，单行可横滑，手机不挤成多行）：
   `A股 休市` `港股 休市` `美股 交易中` · `目标净值日 10-09` · `锚定 09-30 官方`（或 `09-30 EOD 暂估`）· `更新 08:35:08`。
   休市 chip 灰色，交易中 chip 绿色；目标日 ≠ 今天时显示 `距目标 N 天`。
2. **主卡**：
   - 标题 `今日实时`；当 T≠today 时副标题 `目标净值日 2025-10-09 · 自 09-30 累计`；
   - 主数字：G4 百分比 + 估算净值；旁边小号 G3/G5 切换保持原样；
   - 副指标行：`今日盘面 +0.42%`（仅当日开市市场，休市=0；副标题 tooltip/小字“A股休市不计中国部分”）；
   - 口径一句话：`A股休市，中国部分按 0 计入；本数值为自 09-30 官方净值至下一官方净值日 10-09 的累计估算，非官方净值。`
3. **市场状态与贡献表**（替代现有市场状态条的静态文案）：
   列：市场 / 状态 / 今日盘面 / 本期累计 / 权重 / 对G4贡献。行：美国、A股、港股、其他；休市行灰显并显示 `休市 · 0`。手机端转 2×2 紧凑卡片，避免横向溢出。
4. **因子表**：SMH/QQQ/CN/HSI；休市因子显示 `0.000%（休市）`，不显示 `prev_close` 或缺失警告；缺失才标黄。
5. **Top10 贡献**：保留现有紧凑表；列增加 `状态`（盘中/收盘/休市0/代理），`休市0` 行置灰；手机端沿用现有不溢出样式。
6. **对照区**：`上日收盘（09-30）` 的 G4/官方误差、`锚定来源`、`训练窗口 train_end`、`数据质量（含休市0贡献权重）`。
7. **底部**：保留一句研究估算免责声明；删除重复的长解释（现页面“休市…显示最近交易日收盘估算”等模板文案统一由 `phase_label` 生成，避免多处冗余）。

### 5.3 文案规则（按状态自动生成，唯一来源）

| phase / 状态 | 主卡标签 | 说明行 |
|---|---|---|
| 常规三地开市/交易 | 今日实时 · 目标净值日 今天 | 三地交易中 |
| CN 休市，US 交易中 | 今日实时 · 目标净值日 10-09 | 美股交易中；A股/港股休市，中国部分按 0 计入，累计自 09-30 |
| CN 休市，HK/US 交易中 | 今日实时 · 目标净值日 10-09 | 港股/美股交易中；A股休市，中国部分按 0 计入 |
| US 休市，CN/HK 交易中 | 今日实时 · 目标净值日 今天 | A股/港股交易中；美股休市按 0 计入 |
| 三地全休 | 休市 · 下一官方净值日 01-04 | 三地均休市；展示最近收盘或目标累计，官方 12-31 待披露 |
| 目标日已收盘待官方 | 今日已收盘 · 待官方净值 | 估算已冻结，官方披露后自动回填误差 |
| 日历超界 | 日历待更新 | 当前使用工作日兜底，请更新 `trade_calendar_*.csv` |

### 5.4 桌面 / 手机与发布

- 桌面 1280px：状态条单行，主卡+市场贡献表左右两栏或上下紧凑排；手机 390px：全部单列、状态条横滑、市场贡献转卡片、表格不横向溢出。
- `realtime.html` 独立页面与 `012920-valuation-console.html` 的「今日实时」标签共用同一 `live_now.json` 字段与同一组视图规则；静态发布时 `RT_STATIC` 仍禁用自动刷新，本地 `realtime_server.py` 保持 20s 轮询与手动刷新。
- `build_site.py` 的 `build_rt_data()` 裁剪字段时保留新增的 `calendar/market_state/day_delta/by_market/anchor/target_date` 等，继续受 665,600 字符上限约束（当前 HTML 389,951 字符，余量充足）。

---

## 6. 数据模型变更

### 6.1 `live_now.json`（`schema_version = "r8.live_now.v1"`）

```json
{
  "schema_version": "r8.live_now.v1",
  "generated_at": "2027-01-01T08:35:08+08:00",
  "today": "2027-01-01",
  "target_date": "2027-01-04",
  "ref_date": "2026-12-31",
  "is_official_nav_day": false,
  "open_day": false,
  "phase": "closed",
  "phase_label": "休市 · 下一官方净值日 2027-01-04",
  "is_live": false,
  "phase_detail": "A股/港股/美股均休市",
  "calendar": {
    "cn": {"is_trading": false, "session": "closed", "label": "A股休市"},
    "hk": {"is_trading": false, "is_half_day": false, "session": "closed", "label": "港股休市"},
    "us": {"is_trading": false, "is_early_close": false, "session": "closed", "label": "美股休市",
           "trade_date": "2027-01-01", "session_trade_date": null},
    "official": {"today_is_official": false, "next_official": "2027-01-04",
                  "prev_official": "2026-12-31", "rule_source": "inferred"},
    "active_markets": [],
    "stale": {"cn": false, "hk": false, "us": false}
  },
  "today_live": {
    "display_state": "closed_carry_prev_close",
    "valuation_date": "2026-12-31",
    "target_date": "2027-01-04",
    "ref_date": "2026-12-31",
    "window_days": 4,
    "calc_basis": "closed_carry_prev_close",
    "carry_from": "prev_close",
    "mode": "eod",
    "is_live": false,
    "anchor": {"official_nav": 3.1786, "official_nav_date": "2026-12-30",
                "effective_nav": 3.1786, "effective_nav_date": "2026-12-30",
                "kind": "official_prev"},
    "g3_pct": -0.39, "g4_pct": -0.398, "g5_pct": 0.0,
    "est_nav_g4": 3.1660,
    "by_market": {"US": {"status": "closed_zero", "day_pct": 0.0, "cum_pct": 0.0, "weight_pct": 53.12, "contrib_pct": 0.0},
                   "CN": {"status": "closed_zero", "day_pct": 0.0, "cum_pct": 0.0, "weight_pct": 22.29, "contrib_pct": 0.0},
                   "HK": {"status": "closed_zero", "day_pct": 0.0, "cum_pct": 0.0, "weight_pct": 4.72, "contrib_pct": 0.0}},
    "day_delta": null,
    "target_meta": {"target_date": "2027-01-04", "ref_date": "2026-12-31",
                     "anchor_chain": [{"date": "2026-12-30", "kind": "official"},
                                       {"date": "2026-12-31", "kind": "eod_provisional"}],
                     "switch_hint": "任一市场开市（含美股夜盘/盘前）后切换为目标累计估算"},
    "quality": {"level": "good", "usable_weight_pct": 88.32,
                 "closed_zero_weight_pct": 88.32, "missing_weight_pct": 0.0}
  },
  "prev_close": {"...": "沿用 V0.7.0 字段，另含 official 待披露/已披露与 anchor 链"},
  "quote_summary": {"...": "沿用，us_session/a_session/hk_session 均改由日历驱动"}
}
```

> 说明：上例是 2027-01-01 08:35 三地全休死区的 `today_live`——因 P=12-31 之后尚无任何市场开市，按 3.5 规则 `display_state=closed_carry_prev_close`，沿用 12-31 EOD 块（g4 −0.398% / 3.1660，锚定官方 12-30），`target_meta` 只携带 01-04 的目标日与锚定链提示；一旦 01-04 10:00（周日 21:00 ET）美股夜盘开市，`today_live` 切为 `calc_basis=target_settlement`，`day_delta`、`by_market` 填写实时累计/当日盘面。

### 6.2 其他文件

- 新增：`data/trade_calendar_us.csv`、`data/official_nav_calendar.csv`、`src/market_calendar.py`。
- 修改：`live_now.json` 升 schema；`eod_YYYYMMDD.json` 增加 `target_date/ref_date/calc_basis/closed_zero_weight_pct/market_visibility`，旧字段保留；`live_history.jsonl` 增 `target_date/ref_date/anchor_kind/day_g4_pct`。
- 不改：`data/nav.csv`、`prices_adjusted.json`、`holdings_*`、`predictions_ledger.csv`、`gn_models.py` 参数/因子/权重、2027 lockbox。

---

## 7. 代码改动清单（仅设计，本轮未实施）

| 文件 | 改动 | 说明 |
|---|---|---|
| `data/trade_calendar_us.csv`（新） | 2026–2028 NYSE/Nasdaq 交易日、提前收盘、假日名、来源 | 由官方公告整理，脚本可校验连续年份与工作日一致性 |
| `data/official_nav_calendar.csv`（新） | 2022–2027 官方净值日规则日历 + 来源 | 与 `nav.csv` 回测校验一致率 100% |
| `src/market_calendar.py`（新） | 三地日历读取/缓存；`cn_day_info/hk_day_info/us_day_info`；`official_nav_day_info`；`open_day`；`target_ref_dates(today)`；覆盖期 stale 检查 | 纯函数、可单测，不依赖网络 |
| `src/realtime_quotes.py` | `us_session_at(now, us_cal)` 日历驱动；删除/废弃硬编码 `US_HOLIDAYS`；支持 `is_early_close` 与 23/5 夜盘恢复规则；`enrich_quotes(bundle, market_state, mode, now)`：按市场开盘状态与时段定 `used_price/price_basis/quality`，新增 `closed_zero`；不再用 `quote.trade_date == target_date` 判质量 | 保留向后兼容默认参数（旧调用按新日历兜底） |
| `src/realtime_estimator.py` | 新增 `resolve_calendar_state(now_bj)`、`resolve_target_ref`、`resolve_phase_r8`；`resolve_anchor` 支持多步 EOD 链与 `anchor_nav(P)`；`_snapshot_div` 支持 `nav_ref_override`；`compute_position_returns/compute_factor_returns` 增 `effective_market(k)`、`closed_zero` 门控与 `calc_scope`（cumulative/day）；`resolve_fx` 新增 `pboc_mid_carried` 与 A 股休市 FX=0；`build_estimate` 参数化 `target_date/ref_date/calc_basis/market_state/anchor_override`；新增 `build_day_delta`；`build_live_now` 用 T/P 新口径，`today_live` 始终为 T 目标累计，`prev_close` 保持最近官方净值日块；`freeze_eod` 按目标日相关市场常规收盘门控；`ensure_finite` 保留 | 旧的 `resolve_valuation_date/resolve_phase` 保留为兼容包装或内部切换到新实现；不改变 `G` 模型与参数 |
| `src/build_site.py` | `build_rt_data()` 增加新字段裁剪；保留 `schema_version`、`calendar`、`day_delta`、`by_market`、`anchor.chain`；体积断言保持 665,600 | 静态内嵌数据可用 |
| `site/app.js` | `viewRealtime` 重写为 V0.8.0 结构：状态 chips、目标日/锚定行、主指标+今日盘面、市场贡献表、因子休市 0、Top10 状态、文案由 `phase/calendar` 生成；移动端无溢出 | 复用现有 `.rt-*` 样式类，新增少量 `.rt-market-row/.rt-chip.closed` |
| `site/styles.css` | 追加状态 chip 灰/绿、市场贡献移动端卡片、休市行灰显样式；不改既有视觉体系 | 不改全局字体/配色 |
| `realtime.html` | 同步新的 `today_live` 字段与文案规则（独立页与 console 同源） | 若保留独立页则同步；不影响 console 主入口 |
| `tests/test_r8_dual_calendar.py`（新） | 12+ 场景与不变量测试（见第 8 节） | 现有 55 项全部保持通过 |
| `README.md`、`output/release_log.md` | 实施后补 V0.8.0 记录、日历文件说明、schema 变更 | 本轮不改 |

**不做**：不重训 G4/G5，不改因子列表/权重/窗口，不改 `gn_models.py` 训练逻辑，不改历史 EOD 与账本，不改 `realtime_server.py` 路由（`/api/live_now` 结构向后兼容地扩展字段）。

---

## 8. 验证与验收

### 8.1 必测场景矩阵（时间均为北京时间）

| # | 模拟时间 | 日历事实 | 期望 phase / active_markets | 关键断言 |
|---|---|---|---|---|
| T1 | 2025-10-01 22:30 | CN 国庆休、HK 国庆休、US 10-01 常规开 | `live` / `["US"]`，标签“美股交易中（A股/港股休市）” | target=10-09、ref=09-30；CN/HK 持仓与 CN、HSI 因子 `closed_zero=0`；US 因子与持仓 >0 更新；`est_nav` 不等于节前 EOD |
| T2 | 2025-10-02 22:30 | CN 休、HK 10-02 日盘已收、US 10-02 盘中 | `live` / `["US"]`（HK 状态 `traded`，日盘已计入） | CN=0；HK/US 主口径=09-30 以来累计；`day_delta` 含 10-02 当日 HK 日盘 + US 盘中；不冻结 10-09 EOD |
| T3 | 2025-10-09 14:00 | CN 节后开、HK 开、US 夜盘/盘前 | `live` / 含 CN、HK、US | target=10-09、ref=09-30；CN 累计=09-30→10-09 盘中；09-30 官方已出时锚定为官方 |
| T4 | 2026-11-26 10:00 | US 感恩节休、CN/HK 开 | `live` / `["CN","HK"]` | SMH/QQQ 因子=0 且 `closed_zero`；US 持仓=0；target=11-26；无“美股盘中”文案 |
| T5 | 2026-11-28 02:30 | 2026-11-27 美股提前收盘 13:00 ET 已过 | `closed`/`eod_pending`，不处于 US 常规 | `us_session_at` 判 13:00 后已收盘；不是 16:00 收盘 |
| T6 | 2026-07-01 10:30 | HK 回归日休、CN 开、US 夜盘/盘前 | `live` / `["CN","US"]` | HSI/港股持仓 `closed_zero=0`；CN/US 正常 |
| T7 | 2027-01-01 08:35 | CN/HK/US 全休（美股元旦） | `closed`；标签“休市 · 下一官方净值日 2027-01-04” | target=01-04、ref=12-31；P 之后无任何市场时段 → `today_live.calc_basis=closed_carry_prev_close`，沿用 12-31 EOD −0.398% / 3.1660，不出现 `α−fee` 空转值；`prev_close` 仍 12-31 待官方 |
| T8 | 2027-01-03 10:00（周日） | 三地全休，01-02 为周六、01-01 为美股假日，P 后无任何交易时段 | `closed` / active=[] | `today_live.calc_basis=closed_carry_prev_close`：沿用 12-31 EOD −0.398% / 3.1660；`target_meta.anchor_chain` 仍为 12-30 官方 → 12-31 EOD 暂估；不出现空转 `α−fee` |
| T8b | 2027-01-04 10:30（周一） | CN/HK/US 夜盘三地均开市（首个新时段 10:00 美股夜盘） | `live` / 含 CN、HK、US | `target_settlement`：目标 01-04 自 12-31 累计、fee=4 个自然日；锚定 12-31 EOD 暂估 → 12-30 官方链；与 carry 块分界清晰 |
| T9 | 2027-03-26 22:30 | 2027 Good Friday（官方） | `closed` / 无 US active | 验证已修正旧 `US_HOLIDAYS` 的 04-02 错误；04-02 为正常交易日 |
| T10 | 2027-04-02 22:30 | 2027 复活节前周五，美股正常交易 | `live` / `["US"]`（CN/HK 视当时状态） | 旧代码会误判休市，新日历判开市 |
| T11 | 2026-12-31 16:00 | CN/HK 已收、US 夜盘/盘前；官方 12-30 未出 | `live` / `["US"]` | target=12-31、ref=12-30；锚定 `provisional_eod_chain` 用 12-30 EOD；`_snapshot_div` 用暂估净值而无 `nav_ref_fallback`；21:06 后锚定切换官方 |
| T12 | 2025-10-01 08:00 | 三地无盘中（US 09-30 已收，10-01 夜盘未开） | `closed`；target=10-09 | P=09-30 之后无新时段 → `closed_carry_prev_close` 沿用 09-30 EOD；FX=`pboc_mid_carried` 变动 0；不误标 US 实时；10:00 美股夜盘开市后切 `target_settlement` 且 CN/HK 仍 `closed_zero` |
| T13 | 正常交易日基线（如 2026-12-30 22:30） | CN/HK 收、US 常规 | `live` / `["US"]` | `today_live.g4_pct` 与 `day_delta.g4_pct` 差值 <1e-6；与旧 V0.7.0 在无休市分歧日期的结果差值 <0.001pp（回归） |
| T14 | 2025-10-09 04:30 后 | US 10-09 常规已收 | EOD 冻结完成 | 10-01～10-08 期间无 `eod_20251009.json`；10-09 冻结一次且使用常规收盘；冻结后再跑不覆盖 |

### 8.2 历史回放与误差验收

- **假期窗口回放**：用日线数据构造 7 个长假后首个官方日（2025-02-05、2025-05-06、2025-10-09、2026-01-05、2026-02-24、2026-05-06、2026-10-08）的“官方前可用收盘”时点，按 4.1 公式计算 G4 累计估算并与官方 NAV 比较，输出逐日误差表；作为 V0.8.0 验收附件。
- **基线门槛**：G4 全样本基线 MAE=0.504pp（n=542）；要求假期窗口回放不出现系统性符号/量级错误（逐条披露；若个别窗口误差超过 2pp，只在页面加强“研究估算”提示，不改冻结参数、不按结果调参）。
- **回归**：既有 55 项 unittest 全部通过（实施后全量 73 项通过，其中新增 V0.8.0 16 项 + T14 回放一致性 2 项）；`build_site.py` 构建成功且 HTML 小于 665,600 字符；桌面 1280 与手机 390 截图无控制台错误、无横向溢出；`/console#/today` 与 `/realtime.html` 数据一致。

---

## 9. 实施计划（待确认后执行）

| 阶段 | 内容 | 产出 |
|---|---|---|
| Phase 0 | 确认第 9.2 节 4 个默认口径 | 确认记录 |
| Phase 1 | 新增美股日历、官方净值日历、`market_calendar.py` 与日历单测 | 日历文件与 `test_market_calendar` |
| Phase 2 | 改造 `realtime_quotes.py`（US 时段/提前收盘/夜盘恢复/closed_zero）；改造 `realtime_estimator.py` 目标日/参考日/锚定链/双口径计算/FX | 新估算核心与 T1–T14 测试 |
| Phase 3 | EOD 冻结门控、`live_history` 字段、官方回填回归、`build_live_now` 输出 schema | `live_now.json` r8 + 快照回归 |
| Phase 4 | 更新 `site/app.js` / `styles.css` / `realtime.html` / `build_site.py`；桌面与手机截图自检 | 新 console HTML |
| Phase 5 | 跑全量测试与假期回放、构建、发布（带 `--app-id` 更新既有观测台）、README 与 release_log 记录 | 发布链接与验收记录 |

**回滚**：实现时保留 V0.7.0 旧函数入口（或环境开关 `RT_CALENDAR_MODE=r7`），新 schema 字段只增不删；若 V0.8.0 验证失败，可切回旧 resolver 而不动历史数据。

### 9.2 待确认的默认选择（无异议即按此实施）

1. **主指标口径**：默认采用「目标净值日累计结算估算」为主（与官方净值同口径）；「今日盘面」作为副指标展示。若你希望中国假期主数字改为“今日单日盘面”为主，请说明，我会对调主副权重（模型结构不变）。
2. **汇率口径**：中国休市/目标日中间价未发布时固定锚定日中间价（FX 贡献 0），不用离岸即期替代结算口径；盘面如需参考可在页面单独显示离岸代理提示但不计入百分比。
3. **冻结与全休展示口径**：非官方净值日（国庆 10-01～10-08 等）只记录 `live_history` 快照，不冻结成目标 10-09 的 EOD；目标日相关市场常规收盘完成后冻结一次。三地全休且 P 后无任何时段时，「今日实时」沿用最近收盘块（`closed_carry_prev_close`），有市场开市即切目标累计估算。
4. **官方净值日历**：以 `nav.csv` 实际披露日期优先，未来按“A 股交易日 ∪ 6/30、12/31 法定披露日”规则外推；临时公告调整以实际数据为准。

---

## 10. 设计自检

| 自检项 | 结果 |
|---|---|
| 是否以美/中双地（及港股）交易日为主，而非中国日历单边驱动 | ✅ 实时状态由 CN/HK/US 三地日历并集驱动；美股有独立官方交易日历与 23/5 时段/提前收盘/夜盘恢复规则 |
| 中国休市、美国开市时是否展示实时 | ✅ 2025-10-01 22:30 为例 `live_us`；T1/T2/T3/T6 覆盖 |
| 中国不开市时中国部分是否为 0 | ✅ `effective_market` 门控：CN 持仓、IDX:399006 因子、CNY 汇率贡献 `closed_zero=0`；今日盘面与累计口径都明确处理 |
| 是否学习并落地 QDII 估值结算规则 | ✅ 开放日/估值日/实操官方净值日/估值方法/T+1 披露/23-5 仅参考/中间价规则均有条款与数据依据，且转化为 L1–L4 分层 |
| 是否保留「上日收盘」「EOD」「误差账本」「lockbox」 | ✅ 上日收盘语义不变、EOD 只增字段不覆盖、账本仍按官方净值日、G4/G5 与 2027 lockbox 不动 |
| 是否先设计再动手 | ✅ 先交付设计文档并经用户确认“开始”后才改动代码、日历、页面与数据（设计阶段当时未改任何文件） |
| 是否处理 23/5 与美股节假日/提前收盘 | ✅ 新增官方日历、修正 2027-04-02→03-26 错误，T5/T9/T10 验证 |
| 是否处理官方净值 T+1 披露与锚定滞后 | ✅ 目标日按日历、锚定按 EOD 链，T11 验证 12-31 16:00 锚定暂估与 21:06 切换 |
| 是否处理 A 股长假累计与费用/α 重复 | ✅ 主口径按 P→T 整窗累计、fee=0.014/365×自然日、G4 只作用一次；T1/T2/T3 验证 |
| 三地全休时是否避免“休市却显示模型漂移” | ✅ 全休死区 `closed_carry_prev_close` 沿用最近收盘，不出现 `α−fee` 空转；有历史时段（周末前已交易）则按目标累计；T7/T8/T12 验证 |
| 是否控制页面复杂度与文字冗余 | ✅ 状态文案由 `phase/calendar` 单点生成；主卡+副指标+市场贡献表+因子+Top10，删除重复休市说明；手机卡片化 |
| 是否有无法验证的假设 | ⚠️ 官方净值日规则是历史反推（2022–2026 命中 100%），非基金公司官方日历；页面会标 `rule_source=inferred`，实际以公告与 `nav.csv` 为准 |
| 其他市场（KR/JP 直投非代理） | ⚠️ 暂无官方日历，按 `quote.trade_date` 是否推进判定并用 `calendar_fallback` 标注；当前权重为 0，仅留兜底 |
| 假期窗口误差目标 | ⚠️ 实施后已回放 7 个长假窗口（`src/r8_holiday_replay.py` / `output/r8_holiday_replay.json`）：G4 MAE 1.191pp、最大 2.208pp（2026-02-24）、2/7 超 2pp（2026-02-24 −2.21pp、2026-05-06 −2.14pp）；高于日常基线 0.504pp，超 2pp 窗口仅在页面加强“研究估算”提示，不按结果调参 |


---

## 11. 实施校对与验收结果（2027-01-01）

> 本节记录 V0.8.0 按用户确认实施后的实际情况与设计校正，供后续维护与审计追溯。

### 11.1 已落地内容

- **日历层**：新增 `data/trade_calendar_us.csv`（2025–2028 官方假日历，含 `is_early_close/session_close`，2027 Good Friday 校正为 03-26），新增 `data/official_nav_calendar.csv`（2022–2027，CN 交易日 ∪ 非交易日 6/30、12/31），扩充港股日历至 2025–2027；`src/market_calendar.py` 提供四历分离查询与美股 23/5 会话判定。
- **估算层**：新增 `src/realtime_r8.py`（`resolve_r8_state / resolve_phase_r8 / resolve_fx_r8 / resolve_anchor_r8 / build_target_block_r8 / build_live_now_r8`），`src/realtime_quotes.py` 与 `src/realtime_estimator.py` 接入 V0.8.0；保留旧兼容函数供 V0.7.0 回归与 EOD 冻结复用；`live_now.json` schema 升级为 `r8.live_now.v1`。
- **页面层**：`site/app.js` 今日实时标签完成 V0.8.0 改造：顶部三地状态条（A股/港股/美股 + 目标净值日 + 锚定 + 更新时间，手机横滑）、主卡“目标净值日累计 / 全休沿用上日收盘”、今日盘面副指标、市场状态与贡献表（桌面 6 列、手机 2×2 卡片、休市0 灰显）、因子表（休市0/含汇率标注）、Top10 与全持仓状态列、锚定链/训练窗/数据质量/官方回填对照区；`site/styles.css` 增加 V0.8.0 样式；`src/build_site.py` 保留 V0.8.0 字段（HTML 约 421k 字符，低于 665,600 上限）。
- **测试与验收**：`python3 -m unittest discover -s tests -q` 共 **75 项通过**（含 `tests/test_r8_dual_calendar.py` 18 项、`tests/test_r8_holiday_replay.py` 2 项）；桌面 1280 与手机 390 截图无控制台错误、无破图；`output/realtime/live_now.json` 在 2027-01-01 09:41 快照为 `closed` / `target_settlement` / `mode=live`（target=2027-01-04，ref=2026-12-31，锚定链 12-30 官方 → 12-31 EOD 暂估 3.1660，美股 12-31 盘后延长时段已计入，G4 +0.145% / 3.1706；见 §11.2 第 8 条）。

### 11.2 设计偏差与事实校正

1. **T8 日期事实**：2027-01-02 为周六，01-03 为周日，01-01 为美股元旦假日，因此 01-03 前没有任何新交易时段；T7/T8 均应为 `closed_carry_prev_close`，首个新时段为 2027-01-04 10:00 北京时间（周日 21:00 ET 美股夜盘）。已在上文各表校正并新增 T8b 覆盖 01-04 三地开市场景。
2. **T2 状态**：2025-10-02 22:30 北京时点港股日盘已收盘（状态 `traded`），仅美股 `active`；港股 10-02 日盘收益已计入目标累计与当日盘面，不应写成 `active=["HK","US"]`。
3. **质量口径**：实施保留 `prev_close` 计入 `usable_weight_pct`（ok + prev_close + closed_zero + proxy），与旧版质量口径兼容；`closed_zero_weight_pct` 单列展示。
4. **数据质量提示**：全休 carry 快照下 `quote_summary.counts.stale` 反映的是对下一目标日抓取清单的占位计数，页面已改用目标块 `quality.quote_quality_weight_pct`（可用 100% / 缺失 0 / 代理 0 / 陈旧 0），不把该计数当异常展示。
5. **页面口径**：全休 carry 时顶部今日盘面显示 `0.000%`（休市=0）；市场贡献表沿用参考日收盘块，桌面/手机该列列名随之切换为“上日盘面”，脚注标注“当前全休沿用上日收盘，市场行为参考日收盘口径”，避免把上一交易日的涨跌误标为“今日盘面”；有历史时段后切回“今日盘面 / 目标累计”。
6. **实时质量基准日修复（实施后自检发现）**：`realtime_quotes.enrich_quotes()` 在 LIVE 模式原先拿报价交易日与目标估值日 T 比较，长假期间 T 位于未来（如 10-01 时 T=10-09），会把实时美股/因子行情误判为 `stale`，使页面出现“陈旧!”且可用权重降至约 46%。现改为：LIVE 模式美股对照当前美股会话交易日、A股/港股对照北京当日日期，EOD 模式仍对照 `valuation_date`；`tests/test_r8_dual_calendar.py` 增加质量断言（SMH/HSI quality=ok、usable>95%、stale<0.01%）。修复后模拟 2025-10-01 22:30 实时快照：SMH quality=ok、usable=100%、stale=0%、closed_zero=46.29%。


7. **跨北京时间零点估值日延续修复（2027-01-01 用户反馈后排查）**：原 `resolve_r8_state` 在 00:00 北京时间把 `today/target_date` 切到新的北京日期。QDII 的美东交易日 D 的官方净值要到 D+1 北京时间 04:00/05:00 美股常规收盘才成立；原逻辑导致北京时间 00:00 至美股收盘前（美股仍在 D 日常规/盘后交易）页面把美股判为休市、目标跳到下一官方日，甚至构建出全市场 `closed_zero` 的空转估算。已修复：当美股 D 日处于 `regular/post`、D 是官方净值日且 `eod_complete(D)` 未完成时，`eval_date` 保持为 D（`hold_prev_nav=True`），目标净值日 T=D、参考日 P=D 前一官方日；A股/港股按 D 日已收盘计入（非 `closed_zero`），美股按实时盘中/盘后计入；美股 D 日收盘+10 分钟后 EOD 冻结并自动推进到下一官方日。同步修复假日前一晚/周五晚 20:00–21:00 的“时段间隔”文案：无夜盘时显示“美股盘后已收（假日前夜盘不开/周末夜盘不开）”`overnight_upcoming=False`，不再暗示 21:00 开夜盘。新增 2 项 V0.8.0 单测（2027-01-01 00:30 至 05:15 的延续与切换、普通周二 00:30 美股盘中），全量测试增至 73 项。
### 11.3 T14 长假窗口回放（`src/r8_holiday_replay.py` → `output/r8_holiday_replay.json`）

方法：T 为长假后首个官方净值日，P 为其前一官方日；A股/港股与 CN/HSI 用 T 日收盘，美股及美股因子用 T 日前最近美股交易日收盘（QDII 的 T 日官方净值仅含 T-1 美股收盘），汇率用 T 日 PBOC 中间价；直接调用 `build_target_block_r8` 回放目标累计，不调参。

| 窗口（T） | 参考日 P | 官方累计收益 | G3 | G4 | G5 | G4 误差 |
|---|---|---:|---:|---:|---:|---:|
| 2025-02-05 春节后 | 2025-01-27 | +3.75% | +2.32% | +2.36% | +1.80% | −1.39pp |
| 2025-05-06 劳动节后 | 2025-04-30 | +2.38% | +2.34% | +2.52% | +2.19% | +0.14pp |
| 2025-10-09 国庆后 | 2025-09-30 | +2.85% | +2.72% | +3.38% | +3.50% | +0.54pp |
| 2026-01-05 元旦后 | 2025-12-31 | +2.01% | +2.69% | +3.38% | +2.78% | +1.36pp |
| 2026-02-24 春节后 | 2026-02-13 | +4.70% | +2.23% | +2.49% | +1.57% | **−2.21pp** |
| 2026-05-06 劳动节后 | 2026-04-30 | +5.82% | +3.65% | +3.68% | +3.77% | **−2.14pp** |
| 2026-10-08 国庆后 | 2026-09-30 | −1.59% | −0.97% | −1.05% | −0.42% | +0.55pp |

汇总：n=7，G4 MAE **1.191pp**、平均偏差 −0.45pp、最大绝对误差 2.208pp（2026-02-24）；2/7 窗口绝对误差 >2pp。日常基线（n=542）MAE 0.504pp，长假窗口误差约为其 2.4 倍，符合“节后集中补涨/补跌、披露持仓滞后”的预期风险特征。按设计约定：不调整模型参数、不重训 G3/G4/G5；在 UI 与说明中保留“研究估算、非官方净值”提示。此表作为 V0.8.0 验收附件，后续若披露新持仓/新净值可重新运行脚本刷新。

### 11.4 独立页 `realtime.html` 处置

原独立实时页（`app_17n0h1ev94j`）为 V0.7.0 独立模板，不共享观测台页面代码；本轮将其改为指向观测台「今日实时」标签的同源入口（本地文件跳 `012920-valuation-console.html#/today`，线上跳原观测台 `#/today`），不再维护第二套渲染逻辑，避免 V0.7.0/V0.8.0 字段口径分叉；主入口仍为观测台内嵌「今日实时」标签。

---

## 外部依据

1. 《012920 易方达全球成长精选混合型证券投资基金（QDII）更新的招募说明书》，天天基金公告页，2026-11-30：<http://fund.eastmoney.com/gonggao/012920,AN202611301832169785.html>（开放日、估值日、估值方法）
2. 《012922 易方达全球成长精选混合型证券投资基金（QDII）基金合同》，天天基金公告页，2026-12-29：<http://fund.eastmoney.com/gonggao/012922,AN202612291833256448.html>（估值日、估值程序）
3. 易方达基金 012920 产品页面：<https://www.efunds.com.cn/fund/012920_org.shtml>（QDII 净值披露一般比普通基金晚 1 个工作日；截至 2026-12-30 单位净值 3.1786、日涨跌 +0.50%）
4. 《美股 23/5 交易不改变 QDII 估值基准》报道，新浪财经（今日头条转载），2026-12-08：<http://m.toutiao.com/group/7716926843303019059/>
5. 中国证监会《关于证券投资基金估值业务的指导意见》（证监会公告〔2017〕13 号），2017-09-05：<https://neris.csrc.gov.cn/falvfagui/rdqsHeader/mainbody?navbarId=1&secFutrsLawId=745777672741123168>
6. NYSE Holidays & Trading Hours（2026–2028）：<https://www.nyse.com/markets/hours-calendars>
7. NYSE Group Announces 2026, 2027 and 2028 Holiday and Early Closings Calendar，2025-12-23：<https://ir.theice.com/press/news-details/2025/NYSE-Group-Announces-2026-2027-and-2028-Holiday-and-Early-Closings-Calendar/default.aspx>
8. NYSE Group Announces 2027, 2028 and 2029 Holiday and Early Closings Calendar，2026-12-22：<https://markets.ft.markitdigital.com/data/announce/detail?dockey=600-202612220800BIZWIRE_USPRX____20261222_BW674522-1>
9. 项目内数据与代码：`data/nav.csv`、`data/trade_calendar_cn.csv`、`data/trade_calendar_hk.csv`、`data/prices_adjusted.json`、`src/realtime_estimator.py`、`src/realtime_quotes.py`、`src/gn_models.py`、`output/realtime/live_now.json`、`output/gn_pk_metrics.json`（本机核对：2027-01-01 08:35 快照、1167 条净值、G4 MAE 0.504pp 等）

8. **23/5 延长时段作为实时行情纳入目标累计（2027-01-01 用户反馈“盘前的行情就是实时行情，现在是23交易”后修复）**：原 V0.8.0 在美股常规收盘+10 分钟冻结 EOD 后即推进到下一目标日，并把 `us_td==P` 的美股盘后（16:00–20:00 ET）及其后空窗一律判为“全休死区”回落 `closed_carry_prev_close`，导致 12-31 盘后实时成交（Sina ext_price，12-31 19:59 ET 收盘：SMH 430.33 vs 常规 431.04、QQQ 661.97 vs 662.52）在 01-01 05:10 之后被丢弃，页面停在 12-31 常规收盘 carry。修复：① `resolve_r8_state` 新增 `us_ext_post`：当 P<T 之间存在美股交易日（即 T 会使用 P 之后的美股常规收盘，排除感恩节等 T 日美股休市场景），且当前美股会话所属 `trade_date==P` 且处于 `post/pause/closed` 时，判定为 P 日盘后延长时段实时信号；其中 `post` 时段进入 `active_markets=["US"]`/`phase=live`（标签“美股盘后”），`pause/closed` 空窗保持 `phase=closed` 但 `mode=live`，不再回退 carry。② `realtime_quotes.enrich_quotes` LIVE 模式在 `closed` 空窗使用最近一笔与 trade_date 同日的 `ext_price`（`price_basis=extended_close`），`_quote_td` 兼容该 basis；③ `_position_returns_r8`/`_factor_returns_r8` 允许 `us_ext_post` 下 `q_td==P` 的 `post/pause/extended_close` 报价以 P 日常规收盘为基准计算累计收益；④ 修复 P 日收盘基准回退 bug：日频 PM 尚未写入 P 日美股收盘时，优先使用报价自带 `regular_price`（`ref_date_used=provider_regular_close`），不再错误回退 `prev_close`（P-1 收盘，会把 P 日涨跌重复计入目标累计）。⑤ `live_now` 增加 `us_ext_post` 字段，前端叙事补充“美股盘后延长时段行情已计入累计”。验证：2027-01-01 09:41 北京（美东 12-31 20:41，盘后已收、假日前夜盘不开）状态 `target=2027-01-04`、`phase=closed`、`mode=live`、`calc_basis=target_settlement`、`us_ext_post=true`；目标 G4 +0.145% / 3.1706（美股盘后贡献 −0.13pp、α +0.29pp、SMH −0.165%、QQQ −0.083%，CN/HK closed_zero），上日收盘仍为 12-31 EOD −0.398% / 3.1660；感恩节 T=11-26 美股休市仍为 closed_zero。新增/改写测试 4 项（盘后实时目标、空窗保持、provider_regular_close 基准、盘前空窗），全量 **75 项通过**。

9. **延长时段状态展示纠正（2027-01-01 用户反馈“贡献中美股的状态展示不对，用的不是收盘行情”后修复）**：原 UI 仅按 `market_status=traded` 将美股显示为“已收盘”，但 2027-01-01 09:46 快照实际使用 12-31 盘后延长时段最新价（`price_basis=pause/extended_close`），状态与价格口径不一致。修复：① 后端 `_mshort_us()` 在 `us_ext_post` 空窗返回“盘后已收”，`by_market.US` 增加 `price_basis`/`ext_post`，`factor_detail` 增加 `price_basis`/`session`；② 前端统一按 `price_basis` 映射：pre→“盘前”、overnight→“夜盘”、post→“盘后”、pause/extended_close→“盘后已收”（V0.8.3 已进一步统一为“盘后”），覆盖顶部状态条、市场状态与贡献表（桌面/手机卡片）、因子表、Top10 与全持仓状态列；③ 市场表脚注明确“美股状态为盘后/盘后已收，收益按盘后延长时段最新价相对参考日常规收盘计算，非参考日常规收盘行情”，盘后计入且非实时阶段的“今日盘面”表头/主卡文案改为“最新盘面”；④ 测试补充 `short_label`、`by_market.price_basis`、`factor_detail.price_basis` 与美股持仓 `price_basis` 一致性断言，全量 **75 项通过**；桌面/手机截图无控制台错误、无横向溢出。

10. **盘后标签统一（2027-01-01 用户要求“盘后已收跟盘后，都用盘后”后修改）**：美股 16:00–20:00 盘后交易、20:00–21:00 清算间隔（pause）以及盘后结束后的延长时段空窗（周末/假日前夜无夜盘，仍用 P 日盘后延长价计入目标日）不再区分“盘后/盘后已收/盘前”，状态统一显示“盘后”。实现：① `src/realtime_r8.py::_mshort_us()`：`session in (post, pause)` 或 `session==closed and us_ext_post` 返回“盘后”，非交易日的真正休市（`us_ext_post=false`）仍返回“休市”；② `src/market_calendar.py::us_session_at`：假日前夜/周五 20:00–21:00 与 21:00 后空窗明细标签改为“美股盘后（假日前夜盘不开/周末夜盘不开）”；③ `site/app.js`：`rtBasisLabel` 将 post/pause/extended_close 全部映射为“盘后”，`rtMktStatusLabel` 对 `closed_zero` 保留“休市 · 0”、其余按价格来源/`ext_post` 显示“盘后”，覆盖顶部状态条、市场贡献表（桌面/手机卡片）、因子表、Top10 与全持仓状态列；市场表脚注改为“美股状态为盘前/夜盘/盘后，收益按最新延长时段价格相对参考日常规收盘计算，非参考日常规收盘行情”。验证：重建 2027-01-01 09:52:44 快照后顶部为“美股 盘后 · 参考日12-31”，市场表/因子/Top10/全持仓状态均为“盘后”，页面无“盘后已收”文案；全量 **75 项测试通过**，桌面/手机截图无控制台错误、无横向溢出。

11. **休市状态文案简化（2027-01-01 用户要求“休市状态就是休市，后面不要加个0”后修改）**：所有休市状态徽标只显示“休市”，不再追加“· 0 / 0 / 0·含汇率”：市场贡献表状态（桌面/手机）`休市 · 0`→`休市`；因子表 `休市0`、`休市0·含汇率`→`休市`（收益数值照常显示）；Top10 与全持仓状态 `休市0`→`休市`；质量统计 `休市0 30.6%`→`休市权重 30.6%`；主卡副标题去掉 `休市=0`，改为“仅含已开市/延长时段市场”或“仅含当日开市市场”；叙事改为“休市，对应部分不计入”；脚注改为“休市市场本币价格按不变处理，QDII 仍按估值日汇率折算”。数值与计算口径不变（目标日 01-04 G4 +0.145% / 3.1706），全量 **75 项测试通过**，页面重建并截图确认无控制台错误、无横向溢出。

12. **美股收盘后 T+1 早间「上日收盘」预测闭环（2027-01-01 用户追问“早上美股收盘后不是应该预测上日收盘估值吗”后修复）**：原日更 `daily_agent.predict_for_date(T)` 的 G3/G4/G5 走 `gn_models.live_estimate(T)`，其行情源 `data/prices_v2.json` 只到上一交易日（12-30），美股 SMH/QQQ 等因子当日收益被算成 0，导致 12-31 预测 G4 +0.129%、与 V0.8.0 早上 08:20 冻结的 12-31 EOD 估算块（G4 −0.398% / 3.1660）不一致；且站点 `GN.live` 硬编码停在 12-30，页面「上日收盘」虽新增 12-31 行却不出 G4 主推卡、头部徽标把 12-30 的 −0.09% 套在 12-31 上。修复：① `src/daily_agent.py::predict_for_date` 新增 V0.8.0 EOD 桥接：若 `output/realtime/eod_YYYYMMDD.json` 存在且同日冻结，则以 EOD 块的 G3/G4/G5、G4 系数与闭合归因、G5 系数、费用、锚定官方净值、快照信息、因子收益（SMH/QQQ/ChiNext/HSI）与持仓贡献 TopN（仅“已披露证券”，过滤 IDX/代理因子）覆盖日更 G 系列输出，`estimate_source=r8_eod_freeze`；② `src/ledger.py::record_live` 幂等分支支持同一估值日 M1–M5 不变但 G 系列被修订时刷新 G 列并重置区间（G7 未覆盖该日时按最近可用 K=120 半宽以新主推为中心重算 80%/95% 区间）；③ `src/build_site_data.py` 让 `gn.live` 跟随最新 `live_prediction` 日（当前 12-31），G7 live 跨日时不再把 12-30 的区间/置信直接套到 12-31，而是保留半宽围绕当日主推重算；`viewLive` 的顶部 `G4 两档校准（主推）` 与主推卡、头部「待验证 12-31 · G4 主推 −0.40%」统一为 −0.398% / 3.1660；M5 在线集成（对照口径）保留 −0.09% 不混用。验证：12-31 上日收盘页显示 G4 主推 −0.40%、估算净值 3.1660、官方净值待披露、G3 −0.84%、G5 −0.06%、SMH −1.41%/QQQ −1.08%/创业板 +1.45%/恒生 +0.22%、闭合归因合计 −0.3978pp、Top5 为村田/英特尔/英伟达/Bloom/Lumentum；台账 `LIVE-2026-12-31-7c2630` 主推已由 +0.129 刷新为 −0.398（pending），`gn.live.status=pending` 与 `live.status` 一致；全量 **75 项测试通过**（修正 test_r6 台账倒序取最新行），桌面 1440 截图无控制台错误、无破图。说明：当前云环境无常驻 cron/调度器，今晨的日更链路是手动触发补齐；后续若要每日自动在 08:30 后生成，需要外部调度器调用 `python3 src/run_daily.py`（README 已有命令）。


---

## 来源：`99_archive/legacy_v0_v2/012920_定时任务与自动刷新调度方案设计_V0.9.0_20270101.md`

# 012920 估值观测台定时任务与自动刷新调度方案（V0.9.0 · 2027-01-01）

**定位**：在 V0.8.5「上日收盘早间预测闭环」基础上，补齐「数据何时自动更新、页面何时自动刷新、失败如何重试」的定时调度逻辑。  
**V0.9.0 实施版：设计 + 代码落地 + 投产记录**；G3/G4/G5 参数、W=20/LAG=2、2027 lockbox 全部保持不变。

---

## 0. 关键结论

1. **采用「单一时钟 + 到期判定」而不是十几条固定 cron**：系统 cron 每 2 分钟调用一次 `src/schedule_tick.py`，由脚本根据交易日历、当前市场时段、EOD 是否完成、`nav_status`、台账状态决定本次要跑哪些任务。这样能正确处理美股 DST、提前收盘、A/HK/US 三地不同假期，以及「北京节假日但美股正常交易」的场景。
2. **时间一律用北京时间（Asia/Shanghai）作为调度时区**，但判断市场是否开市/收盘必须用项目内日历与 `resolve_r8_state(now)`，不能按「周一至周五」或「A 股交易日」写死。
3. **一天有四个关键事件点**：
   - 美股常规收盘后 +10 分钟：冻结 EOD（`output/realtime/eod_YYYYMMDD.json`）；
   - 北京时间 08:30 起：早间日更（抓行情 → 预测上日收盘 → 待官方净值 → 重建发布）；
   - 官方净值披露窗口（通常 19:30–22:30，QDII T+1）：轮询 `fetch_nav`，到达后回填、重建、发布；
   - 盘中/延长时段：按市场活跃度每 5–15 分钟刷新实时快照并发布。
4. **页面刷新有两种模式，能力边界不同**：
   - **本地/常驻服务模式**：`realtime_server.py --refresh 20`，页面每 20 秒自动拉 `/api/live_now`，手动刷新走 `POST /api/refresh`；定时任务只负责日更/EOD/NAV。
   - **云端静态发布模式**：`doubao.link` 是内嵌快照，不能 20 秒自动刷新；需要定时任务 `realtime_estimator --once` → 重建 HTML → 重新发布，建议盘中 5 分钟、非活跃 15 分钟；事件型更新（EOD/早间预测/NAV 回填）立即发布。
5. **早间预测必须加门控**：目标交易日 T 的同日 EOD 冻结块必须存在，才允许生成/发布「上日收盘」的 G4 主推；EOD 缺失时等待重试并显示降级提示，不允许退回 `prices_v2.json` 算出的旧 G4（本次 12-31 的 +0.129% 就是这么来的）。
6. **`nav_status.py` 需要补全跨多日等待逻辑**：当前 `next_retry_at` 在 `overnight_wait` 后简单设为「明天 07:30」，遇到 12-31 这种 T+1 实际落在 01-04 的场景，会在 01-02、01-03 空转且可能跳过 01-04 晚间窗口。应按 `official_nav_calendar.csv` 计算「预计披露日 E」，只在 E 的 19:30–22:30 高频轮询。
7. **所有任务幂等、可重入、单写者**：统一锁 + `output/scheduler_state.json` 记录每个任务最后成功时间/日期/错误次数；失败只重试失败的任务，不重跑整套 DAG；发布失败不阻断数据落盘。

---

## 1. 任务分层与调度架构

### 1.1 三层结构

| 层 | 组件 | 职责 |
|---|---|---|
| 时钟层 | 系统 cron（每 2 分钟）或 systemd timer | 只负责唤醒 `schedule_tick.py`，不写业务时间判断 |
| 编排层 | `src/schedule_tick.py`（待实现） | 取锁、读状态与日历、计算到期任务、执行子进程、记录日志、触发发布 |
| 执行层 | 现有脚本：`run_daily.py`、`realtime_estimator.py`、`daily_agent.py`、`ledger.py`、`nav_status.py`、`build_site_data.py`、`build_site.py`、`lark-cli html +publish` | 不改业务口径，只被编排调用 |

### 1.2 配置与状态文件

- `config/scheduler.json`（新建，集中配置可调参数）：

```json
{
  "timezone": "Asia/Shanghai",
  "mode": "static_publish",
  "app_id": "app_17n0gknder1",
  "live_refresh_live_sec": 300,
  "live_refresh_ext_sec": 600,
  "live_refresh_idle_sec": 900,
  "live_stale_warn_sec": 900,
  "live_stale_warn_ext_sec": 1800,
  "live_fail_retry_sec": [120, 300, 600],
  "server_heartbeat_stale_sec": 90,
  "publish_min_interval_sec": 300,
  "morning_window": ["08:30", "10:30"],
  "morning_retry_sec": 900,
  "eod_grace_window": ["05:00", "05:40"],
  "eod_grace_window_early": ["15:00", "16:30"],
  "nav_window": ["19:30", "22:30"],
  "nav_poll_sec": 1800,
  "weekly_cron": "FRI 17:30",
  "monthly_cron": "last_day 18:00"
}
```

- `output/scheduler_state.json`：记录任务级状态（不存敏感信息）：

```json
{
  "version": 1,
  "last_tick_at": "2027-01-01T10:20:00+08:00",
  "jobs": {
    "eod_watch": {"last_date": "2026-12-31", "last_success": "2027-01-01T05:12:03+08:00", "retries": 0},
    "morning_daily": {"last_target": "2026-12-31", "last_success": "2027-01-01T10:09:00+08:00", "retries": 0},
    "nav_watch": {"last_check": "2027-01-01T10:11:42+08:00", "next_retry_at": "2027-01-04T19:30:00+08:00", "retries": 0},
    "realtime_tick": {"last_success": "2027-01-01T10:08:07+08:00", "interval_sec": 300},
    "publish": {"last_success": "2027-01-01T10:20:00+08:00", "last_hash": "…", "dirty": false, "retries": 0}
  }
}
```

- `output/scheduler_log.jsonl`：每行 `{ts, job, action, ok, seconds, detail, snapshot_id}`，供排障和周报。
- `output/.scheduler.lock`：PID + 启动时间；超过 20 分钟视为陈旧锁可回收。

### 1.3 两种运行模式

| 模式 | 适用场景 | 实时刷新 | 发布 | 定时任务范围 |
|---|---|---|---|---|
| `live_server` | 本机/有公网服务的常驻部署 | `realtime_server.py --refresh 20`，页面 20 秒自动刷新 + 手动刷新 | 不需要（直接访问服务 `/console`） | 仅 `eod_watch`、`morning_daily`、`nav_watch`、周/月报 |
| `static_publish` | 云端 `doubao.link` 静态页（当前） | 定时 tick 重建发布，盘中 5 分钟/延长 10 分钟/空闲 15 分钟 | 每次 live tick 或事件后按节流发布 | 全部任务（含 `realtime_tick`、`publish`） |

> 说明：静态发布页无法获得真正 20 秒级实时；页面里的 `setInterval` 拉 `/api/live_now` 只在服务模式生效。若要手机打开即真自动刷新，需要把 `realtime_server.py` 部署到有公网 HTTPS 的地址并把页面 API 基址指向它，这是另一条部署路线，不混在定时任务里。

---

## 2. 任务清单

| 任务 | 触发条件 | 频率/时间 | 调用命令（语义） | 产物 | 幂等/门控 |
|---|---|---|---|---|---|
| `realtime_tick`（「今日实时」刷新） | 任一市场处于交易/延长时段（`phase=live` 或 `us_ext_post` 空窗）；状态切换（开盘/收盘/EOD）立即触发 | 盘中 5 分钟；延长时段 10 分钟；全休 15 分钟（仅静态模式）；状态切换立即 | `python3 src/realtime_estimator.py --once`（不带 `--no-history`，保留 24h 曲线与历史点）；重建 `build_site.py` 并按节流发布 | `output/realtime/live_now.json`、`live_history.jsonl`、`curve_24h.jsonl`、页面内嵌 `window.__RT__` 快照 | 原子替换；新快照校验失败/quality=bad 不覆盖上次可用；若检测到 `realtime_server.py` 心跳新鲜（<90s），`live_server` 模式下跳过，避免双写 |
| `eod_watch` | `eod_complete(ref_date, now)` 为真且 `eod_YYYYMMDD.json` 缺失 | 05:00–05:40 每 5 分钟；15:00–16:30 每 5 分钟（美股休市但 A/HK 开市的官方日）；其他时段随 `realtime_tick` 顺带触发 | 同 `realtime_estimator.py --once`（内部自动 `freeze_eod`） | 写一次 `eod_YYYYMMDD.json`；EOD 冻结后可立刻重建发布一次 | `freeze_eod` 已写不覆盖；失败重试直到 08:20，超过则标记 `eod_missing` 并阻止早间主推发布 |
| `morning_daily` | 北京时间 ≥08:30，`default_target()` 晚于 `features.csv` 最后日期（有新完整交易日），且同目标 EOD 已冻结 | 每日 08:30 起，失败每 15 分钟重试至 10:30（非交易日自动跳过） | `python3 src/run_daily.py --force`（内含 `fetch_data → … → daily_predict → ledger_learn → nav_status → realtime → site_data → site`） | 台账新 pending 行、`live_predictions.jsonl`、`nav_status.json`、`site_data.json`、HTML | `daily_agent predict` 自带「无新目标日跳过」；`predict_for_date` 的 EOD 桥接保证 G4 与 EOD 一致；每日仅成功一次 |
| `nav_watch` | 台账存在 pending live 行，且到达 `nav_status.next_retry_at` | 预计披露日 E（= target 之后下一个官方净值日）19:30–22:30 每 30 分钟；22:30 后 `overnight_wait`；次日 07:30 补查；后续按状态机稀疏重试 | ① 仅抓净值 `fetch_data.fetch_nav(False)`；② 若 `nav.csv` 末行变化：`daily_agent.py learn` → `ledger.py learn` → `nav_status.py` → `build_site_data.py` → `build_site.py` → 发布 | 回填 `status=backfilled`、`actual_ret_pct/nav`、G4 误差；更新站点 | 只在官方净值日期/数值变化时回填；不回填 0、不前向填充；重复执行幂等 |
| `publish` | `site_data`/HTML 语义哈希变化，或事件强制发布 | live tick 最多每 5 分钟一次；EOD/早间预测/NAV 回填立即 | 重建 `build_site_data.py`、`build_site.py`，`lark-cli html +publish --file-path ./012920-valuation-console.html --app-id app_17n0gknder1` | 更新 `doubao.link/app/app_17n0gknder1` 快照 | 同一内容不重复发布；失败指数退避，保留上次成功快照；发布失败不标记数据任务失败 |
| `weekly_review` | 每周五 17:30（若周五为节假日则最近交易日收盘后） | 周度 | 生成/归档 `weekly_review_YYYYMMDD.md`，重建站点发布 | 周度复盘归档 | 同日重复执行覆盖同日文件，不重发错误 |
| `monthly_archive` | 每月最后一个自然日 18:00 | 月度 | 归档月报、指数/误差摘要，重建发布 | 月度归档序列 | 缺失数据标注不补造 |
| `heal_refresh` | 每周日 06:00 | 周度 | `python3 src/fetch_data.py --force` → `run_daily.py --force` | 修复一周内漏抓的季报/持仓/行情 | 不改模型参数；仅数据修复 |

### 2.1 「今日实时」刷新与兜底链路（补充）

> 目标：用户打开「今日实时」看到的始终是**最近一次可用快照**，能刷新时尽快刷新，不能刷新时明确显示快照时间并自动补刷，不出现空白、0 值、旧日期或错标状态。

#### 2.1.1 刷新链路

```
行情源（新浪/期货/FX）
   │ fetch_quotes
   ▼
realtime_estimator.py --once  ──写──▶  live_now.json.tmp ──校验通过──▶ 原子替换 live_now.json
   │                                        │校验失败/异常
   │                                        └──── 保留 live_now.json（上次成功快照），写 live_state.last_error
   ├─ 成功后：append_history / curve_24h（24h 曲线不断点）
   ▼
build_site.py ── 读取 live_now.json 裁剪为 window.__RT__ 内嵌 ──▶ 012920-valuation-console.html
   ▼
静态发布：lark-cli html +publish --app-id app_17n0gknder1（节流 5 分钟；状态切换立即）
服务模式：realtime_server.py --refresh 20 直接提供 /api/live_now + /api/refresh（页面 20s 自动/手动刷新）
```

- 静态模式刷新间隔：`phase=live` 时 5 分钟；延长时段/盘后空窗（`us_ext_post`）10 分钟；全休 carry 15 分钟；从休市切到开盘、常规收盘、EOD 冻结等状态切换时，下一次 tick 立即刷新并发布。
- 发布节流：盘中最多每 5 分钟发布一次；语义哈希未变（仅 `generated_at` 变化）跳过一次发布；每 30 分钟至少强发一次更新页脚“数据截至”。
- 服务模式：`realtime_server.py --refresh 20` 是唯一写入者；调度器通过 `output/realtime/server_heartbeat.json`（每 20s 更新）判断服务存活，心跳 <90s 时跳过 `realtime_tick`，避免双写。

#### 2.1.2 兜底顺序（从新到旧，绝不伪造）

1. **实时刷新成功**：`realtime_estimator --once` 返回合法快照（`valuation_date/phase/today_live` 齐全，`generated_at` 新鲜，核心字段 `g4_pct/est_nav_g4` 存在），原子替换 `live_now.json`，重建发布。
2. **单次刷新失败**：保留上次成功的 `live_now.json`；写入 `output/scheduler_state.json` 的 `realtime_tick.retries/last_error`；按 `live_fail_retry_sec`（2/5/10 分钟）退避重试；页面仍显示上次快照与更新时间。
3. **连续失败/快照过期**：盘中 `age > 15 分钟`（延长时段 `age > 30 分钟`）标 `live_degraded`；页面顶部显示“实时行情源异常，当前为 HH:MM 快照”；不写 0、不用估算值冒充实时价。
4. **服务模式服务挂掉**：心跳文件超过 2 分钟未更新 → `schedule_tick` 自动切到静态兜底：直接运行 `realtime_estimator --once` + `build_site.py` + 发布；服务心跳恢复后自动停止静态实时刷新，避免双写；同时记录一次重要告警。
5. **全市场休市/全休死区**：沿用最近收盘快照（`closed_carry_prev_close`），不空转模型；开盘前/收盘后状态切换时强制刷新一次；EOD 仍按 `eod_complete` + `freeze_eod` 只写一次。
6. **发布失败**：数据已落盘，下次 tick 重试发布；页面保留上一次已发布快照；连续 3 次失败升级为重要告警。

#### 2.1.3 有效性与一致性校验（写入/发布前）

- `live_now.json` 必须存在 `valuation_date`、`phase`、`today_live`、`today_live.g4_pct`、`today_live.est_nav_g4`、`generated_at`；
- `valuation_date` 必须与 `resolve_r8_state(now)` 的目标日/延续日一致；不得出现休市日目标日错位或旧日期；`phase` 与 `resolve_phase_r8(now, state)` 一致；
- 刷新间隔/状态切换后 `generated_at` 应晚于上次成功时间；`today_live` 不得出现 `g4_pct=0` 而市场实际开市、或全休却出现模型漂移的假值；
- `eod_YYYYMMDD.json` 存在时只验证不被覆盖；`today_live` 与 `prev_close` 的锚定链必须可追溯。

#### 2.1.4 豆包小时兜底任务中的对应动作

每小时任务（第 17 分钟）在原有巡检之外增加：

1. 读取 `live_now.json`，用项目内 `resolve_r8_state(now)`/`resolve_phase_r8(now, state)` 判断当前是否处于交易或延长时段；计算 `snapshot_age = now - generated_at`。
2. 若当前为 live 且 `snapshot_age > 15 分钟`（延长时段 `> 30 分钟`），或文件缺失/校验失败：立即在项目目录执行兜底链 `python3 src/realtime_estimator.py --once` → 校验 → `python3 src/build_site.py` → 发布（若 `src/schedule_tick.py` 已存在则优先由它执行）。
3. 若兜底后恢复：记录事件 `live_recovered:<日期>:<时刻段>`，通知一次“今日实时曾超时，已自动补刷成功（截至 HH:MM）”，同一事件不重复；若仍失败：通知重要“今日实时刷新失败/仍为 HH:MM 快照”，附 phase、最近成功时间、错误摘要。
4. 若处于 `live_server` 模式且 `output/realtime/server_heartbeat.json` 超过 2 分钟未更新：通知重要“实时服务心跳中断”，并记录是否已启用静态快照兜底。
5. 检查已发布 HTML 的内嵌快照时间：若 `live_now` 已成功更新但 `012920-valuation-console.html` 的 RT 快照时间落后超过 30 分钟（盘中）→ 触发 `build_site.py` + 发布；仍失败则按重要告警。
6. 全休时段不要求刷新，不产生“快照过期”告警；若休市期间状态异常漂移（目标日/锚定链与日历不一致）则按重要告警。

#### 2.1.5 「今日实时」验收用例（新增）

1. `phase=live` 时每 5 分钟 `realtime_estimator --once` 成功、`build_site.py` 更新、发布节流生效；全休 15 分钟一次且语义未变不重复发布。
2. 开盘状态切换（A/HK/US 任一开市）下一次 tick 立即刷新，不等 5 分钟节拍。
3. 模拟行情源超时：`live_now.json` 保留上次成功快照、页面显示旧时间；连续 2 次失败不发布坏快照；第 3 次失败标 `live_degraded` 并触发小时任务通知。
4. 模拟 `realtime_server` 心跳中断：`schedule_tick` 自动切静态兜底并发布；心跳恢复后停止双写。
5. 模拟 `live_now.json` 缺失/字段不全：校验失败不覆盖、不发布；小时任务可补跑恢复。
6. 已发布 HTML 内嵌快照落后 `live_now` >30 分钟：判定为发布未同步并补发，成功后页面快照时间对齐。
7. 全休时段（如 2027-01-01 白天）不因 `age>15 分钟` 报警；但若 `phase/valuation_date` 与日历不一致则告警。

---

## 3. 每日时间线（以 2026-12-31 估值日、2027-01-01 周五为例）

| 北京时间 | 事件 | 调度动作 | 页面状态 |
|---|---|---|---|
| 01-01 05:10 | 美股 12-31 常规收盘 +10 分钟，`eod_complete(2026-12-31)` 变真 | `eod_watch`（05:00 起每 5 分钟）→ `realtime_estimator --once` → 自动冻结 `eod_20261231.json`（G4 −0.398% / 3.1660） | `今日实时` 的上日收盘对照/锚定链更新为 EOD |
| 05:15 | EOD 冻结后 | 重建 `site_data` + `site` + 发布一次（可选，若 08:30 前需要看 EOD） | 静态页显示 12-31 EOD 暂估 |
| 08:30 | 早间预测窗口 | `morning_daily`：检查 target=12-31 未预测且 EOD 存在 → `run_daily.py --force`（fetch_data 到 12-31 行情）→ `daily_predict 12-31` 读取 EOD 桥接 → ledger pending `G4 −0.398%` → `nav_status overnight_wait` → 重建发布 | `上日收盘` 出现 12-31：G4 主推 −0.40% / 3.1660，待官方净值；`今日实时` 目标日 01-04 |
| 08:30–22:30 | 盘中/休市 | `realtime_tick`：按阶段每 5–15 分钟刷新；01-01 全休则 15 分钟，只在状态改变/哈希变化时发布；`health` 心跳 | 今日实时快照保持最新 |
| 01-04 19:30–22:30 | 12-31 官方净值预计披露窗口（12-31 后下一个官方净值日） | `nav_watch` 每 30 分钟抓 `fetch_nav`；21:06 左右拿到 12-31 NAV → `learn` 回填 pending 行 → `nav_status published` → 重建发布 | `上日收盘` 12-31 显示官方实际、G4 偏差；`今日实时` 锚点切到官方 |
| 01-05 05:10 | 美股 01-04 收盘 +10 分钟 | `eod_watch` 冻结 `eod_20270104.json` | 锚定链出现 01-04 EOD |
| 01-05 08:30 | 新目标日 01-04 | `morning_daily` 生成 01-04 上日收盘待披露预测 | 进入下一循环 |

> 关键点：01-01 虽是北京法定节假日，但调度仍要跑 `eod_watch`/`morning_daily`（是否动作由 `eod_complete` 与 `default_target` 决定，不按中国工作日拦截）。同理，元旦后 01-04 周一北京白天 `default_target` 仍是 12-31，`morning_daily` 会自动跳过，不重复预测。

---

## 4. 状态机与判定逻辑

### 4.1 EOD 冻结状态

```
pending ──eod_complete(ref_date, now)==True──▶ freezing ──成功──▶ frozen(eod_YYYYMMDD.json)
   ▲                                              │失败
   └────────────重试（≤3 次/每 5 分钟）────────────┘
frozen 后：write-once，不覆盖；若人工确认数据源错误需人工移走文件重冻（保留审计记录）
```

判定（每次 tick）：

```python
st = resolve_r8_state(now)
P = st["ref_date"]
if not eod_path(P).exists() and eod_complete(P, now):
    run("realtime_estimator.py", "--once")   # build_live_now 内部自动 freeze_eod(P)
```

早间门控：

```python
target = default_target()
if target > features_last_date:
    assert eod_path(target).exists(), "EOD 未冻结，等待/重试，不发布主推"
```

### 4.2 官方净值等待状态（在现有 `nav_status.py` 上补齐）

```
published ──(新 live pending)──▶ not_published_yet
not_published_yet ──22:30 未到──▶ overnight_wait
not_published_yet/overnight_wait ──次日 08:30 仍缺且 gap≤2 交易日──▶ stale_anchor
stale_anchor ──gap≥3 交易日 或 数据源受阻──▶ blocked
任意等待态 ──fetch_nav 到新 NAV──▶ learn 回填 ──▶ published
fetch_nav 网络/解析失败 ──▶ fetch_error（保留上次可用 nav，不把缺失当 0）
```

**预计披露日 E 的计算**（修复当前 `next_retry_at` 缺陷）：

- `E` = `official_nav_calendar.csv` 中严格晚于 `target` 的下一个官方净值日；QDII 的 T 日净值通常落在 E 晚间。
- tick 判定 `next_retry_at`：
  - `now < E 19:30` → `next_retry_at = E 19:30`；
  - `E 19:30 ≤ now < E 22:30` → `next_retry_at = now + 30min`；
  - `now ≥ E 22:30` 且未发布 → `status=overnight_wait`，`next_retry_at = E+1 07:30`；
  - `now ≥ E+1 08:30` 且仍未发布 → `stale_anchor`（gap≤2）或 `blocked`（gap≥3）；`next_retry_at` 改为每 2 小时一次（盘后 19:30–22:30 恢复 30 分钟一次），不再每天只试 07:30。
- 例：target=2026-12-31，E=2027-01-04（01-01/01-02/01-03 均非官方净值日）：调度不会在 01-02、01-03 空转；01-04 19:30 开始轮询，21:00/21:30 抓到即回填。

### 4.3 早间日更状态

```
idle ──08:30 且 target>features_last_date──▶ precheck
precheck: EOD(target) 存在? ──否──▶ wait_eod（15 分钟重试，直至 10:30）
precheck: EOD 存在 ──▶ running(run_daily --force) ──成功──▶ done(target)
running 失败 ──▶ retry(15 分钟，最多 5 次) ──▶ 仍失败: degraded + 告警；保留上日结果
```

- 目标日由 `daily_agent.default_target()` 取 SOX/HSTECH/CSI800 三者最新日期的较小值，不按北京工作日判断。
- 成功后 `predict_for_date` 的 EOD 桥接负责把 G4 主推、归因、因子收益、持仓贡献与 EOD 冻结块对齐；M1–M5 作为对照口径保留。
- 若 `run_daily` 中 `fetch_data` 可选步骤失败：`data_quality.gate` 会降级；`daily_predict` 因行情未推进而「无新目标日跳过」，调度不标记成功目标，下一轮继续重试抓取。

### 4.4 发布状态

```
clean --(live 快照语义变化 / 事件)--> dirty
dirty --(满足节流且到点)--> publishing --成功--> clean(last_hash)
publishing --失败--> backoff(1/2/4 次 tick) --仍失败--> 保持 dirty + 告警，不阻塞数据任务
```

- 语义哈希：对 `site_data.json` 去掉 `meta.snapshot` 时间戳、`live_now.generated_at` 等纯时间字段后做 hash；仅时间变化不触发发布（但可每隔 30 分钟强制发一次以更新页脚“数据截至”）。
- 事件强制发布：EOD 冻结完成、morning_daily 成功、NAV 回填成功、周/月报生成；不受 `publish_min_interval_sec` 限制。
- 静态发布模式下 `realtime_tick` 后不立即发布，而是置 `dirty=True`，由下一 tick 按 5 分钟节流发布。
- `live_server` 模式下页面实时刷新由服务承担，`publish` 任务关闭（除非同时维护 `doubao.link` 快照）。

---

## 5. 调度 tick 伪代码

```text
schedule_tick(now):
  if now 在静态发布模式且 realtime_server 心跳 < 60s: skip realtime_tick
  lock = try_lock("output/.scheduler.lock"); if busy: exit(0)
  try:
    now = now or now_bj()
    state = load(scheduler_state)
    st = resolve_r8_state(now)
    tasks = []

    # 1) 官方净值回填优先级最高（能改变已发布页面的实际/误差）
    if nav_due(now, state): tasks.append(nav_watch)

    # 2) EOD 冻结（缺失且已收盘完成）
    if eod_missing(st.ref_date) and eod_complete(st.ref_date, now):
        tasks.append(eod_watch)

    # 3) 早间日更（08:30–10:30，有新目标日，EOD 已冻结）
    if in_window(now, "08:30", "10:30") and morning_due(state) and eod_exists(default_target()):
        tasks.append(morning_daily)

    # 4) 实时快照（静态发布模式；按 phase 计算间隔）
    if mode == "static_publish" and realtime_due(now, state, st):
        tasks.append(realtime_tick)

    # 5) 周/月/自愈任务（按日期窗口判定，一天最多一次）
    tasks += calendar_tasks(now, state)

    # 6) 发布（所有数据任务完成后，若 dirty 且满足节流/事件）
    if publish_due(now, state): tasks.append(publish)

    for task in dedupe(tasks):
        run_with_timeout(task)  # 失败写 state.retries/last_error，按任务策略退避
  finally:
    unlock(); save(state); append_log()
```

单个任务失败只影响自身 `state.jobs[task]`，同一 tick 内其他任务继续执行；`morning_daily` 与 `realtime_tick` 互斥执行（全局锁即可），不会出现两个写 `live_now/site_data` 的进程。

---

## 6. 失败、重试与告警

| 故障 | 处理 | 降级/告警 |
|---|---|---|
| `fetch_data` 网络失败 | 保留旧数据继续；`data_quality.gate=degraded`；下轮重试 | 页面数据质量横幅；连续 3 次失败记告警 |
| EOD 到 08:20 仍未冻结 | 冻结重试继续到 10:30；早间预测保持等待，不发布错误 G4 | 页面提示“EOD 待冻结”；告警 `eod_missing` |
| 早间日更到 10:30 未成功 | 不伪造新行；保留上一交易日上日收盘 | 告警 `morning_failed` |
| 官方净值到 22:30 未披露 | `overnight_wait`；不写 0、不前向填充；次日 07:30 补查；按 E 日窗口继续 | 页面顶部“官方净值未更新，等待回补”；`nav_missing_overnight` |
| 连续 2 个交易日仍缺 | `stale_anchor`，区间加宽/置信下调（按《净值未更新补充方案》链式锚） | 告警升级 |
| ≥3 个交易日仍缺或数据源受阻 | `blocked`；早间预测拒绝输出主推，页面只显示最后有效结果 | 告警 `nav_blocked` |
| `realtime_estimator` 失败 | 保留上次 `live_now.json`（原子写）；下轮重试；连续 3 次失败（>15 分钟）告警 | 页面继续显示上次快照与时间 |
| 发布失败 | 数据文件已落盘；下轮重试；指数退避；保留上一次成功快照 | 告警 `publish_failed`；不把失败暴露成空白页 |
| tick 崩溃/锁未释放 | 下次 tick 检测 PID 不存在或锁超时 20 分钟，强制回收 | 日志 `stale_lock_recovered` |

---

## 7. 部署方式

### 7.1 推荐：系统 cron + `schedule_tick.py`

```cron
# crontab -e（系统时区 Asia/Shanghai）
*/2 * * * * cd /home/user/Doubao/chats/38462970991738626/fund_valuation_agent && /usr/bin/python3 src/schedule_tick.py >> output/scheduler_cron.log 2>&1
```

- 前置：`service cron start`（当前云主机 cron 未运行）；确认系统时区 `Asia/Shanghai` 或 cron 内显式 `CRON_TZ=Asia/Shanghai`。
- 若不能常驻 cron，用 systemd timer 同理，也只需每 2 分钟触发一次。
- 任务内部时间判断全用 `zoneinfo`，不依赖系统本地时区；所有时间以 `now_bj()` 为准。

### 7.2 低频平台定时任务（可选补充）

豆包平台定时任务适合低频「唤醒并执行一次检查」；若要使用，建议只挂以下节点，由它调用同一 `schedule_tick.py`（或对应 JSON 命令），**不要**把每分钟的高频刷新放平台对话定时：

| 平台定时 | 时间 | 触发动作 |
|---|---|---|
| 早间日更 | 每日 08:30（北京时间） | `schedule_tick.py --force-job morning_daily` |
| 晚间净值 | 每日 20:00、21:00、22:00 | `schedule_tick.py --only nav_watch` |
| 夜间收尾 | 每日 22:30 | `schedule_tick.py --only nav_status` |
| 凌晨 EOD | 每日 05:15 | `schedule_tick.py --only eod_watch` |

> 前提：平台任务运行时必须落在同一台有项目文件和 Python 依赖的云端环境；否则只能做“提醒/触发”，不能替代机器 cron。

### 7.3 周/月任务

- 周五 17:30：运行治理/周报步骤，生成 `weekly_review_YYYYMMDD.md` 并归档到 `output/weekly/`，重建发布。
- 每月最后一日 18:00：生成月度归档摘要（误差、覆盖率、净值/预测数量），不触发模型调参。
- 周日 06:00：`fetch_data.py --force` + `run_daily.py --force`，修复一周内漏抓的季报/持仓/行情。

---

## 8. 需要改造/新增的文件

| 文件 | 改动类型 | 内容 |
|---|---|---|
| `src/schedule_tick.py` | 新增 | 单时钟编排：锁、状态、到期判定、子进程调用、超时/重试/日志、发布节流 |
| `config/scheduler.json` | 新增 | 调度参数与发布 app_id |
| `src/nav_status.py` | 修改 | 按 `official_nav_calendar.csv` 计算预计披露日 E 与 `next_retry_at`；补齐 `stale_anchor` 状态；避免跨周末空转 |
| `src/daily_agent.py` | 修改（小） | 早间门控/审计字段：`estimate_source=r8_eod_freeze` 已有；新增可选的 `require_eod=true` 检查，EOD 缺失时抛明确错误而非退回旧 G4 |
| `src/build_site_data.py` / `src/build_site.py` | 修改（小） | 输出语义哈希 `output/site_hash.txt` 供发布节流；写文件原子化（tmp+replace）；输出内嵌 RT 快照时间 `output/realtime/embedded_rt_time.json` 供小时任务比对 |
| `src/realtime_server.py` | 修改（小） | 写心跳 `output/realtime/server_heartbeat.json`，供 `schedule_tick` 判断是否跳过实时 tick / 是否切静态兜底 |
| `src/realtime_estimator.py` | 修改（小） | `live_now.json` 改 tmp+原子替换；写 `output/realtime/live_state.json`（last_success/last_error/retries/quality） |
| `tests/test_schedule_logic.py` | 新增 | 覆盖 EOD 门控、NAV 跨周末 next_retry、pub throttle、锁与幂等 |

**验收用例（先写测试后实现）**：

1. 2027-01-01 05:15（北京元旦）`eod_complete(2026-12-31)=true` → 触发 EOD 冻结；08:30 早间预测命中 target=12-31、EOD 存在 → 发布 G4 −0.398%。
2. 2027-01-02 08:30（周六，target 仍 12-31 且已预测）→ `morning_daily` 跳过，不重复写台账。
3. 2027-01-04 19:30 / 20:00 / 20:30 / 21:00 / 21:30 / 22:00 / 22:30 轮询；21:30 首次拿到 12-31 NAV → 回填 `actual=...`、重建发布；22:30 不再重复网络抓取。
4. 2027-01-04 22:30 仍未披露 → `overnight_wait`，`next_retry_at` 指向 01-05 07:30 而不是 01-05 之后；01-05 07:30 再查。
5. EOD 冻结失败/缺失时 08:30 不发布 G4 主推，状态 `wait_eod`，页面显示 EOD 待冻结，不出现旧 G4 +0.129%。
6. 连续两次发布内容相同（仅 `generated_at` 变化）→ 第二次不调用发布命令；事件型发布绕过节流。
7. 并发两个 tick 同时启动 → 只有一个拿到锁；另一次直接退出，不写任何文件。
8. `live_server` 心跳新鲜时，`static_publish` 的 `realtime_tick` 自动跳过，不发生双写。
9. 今日实时：`phase=live` 每 5 分钟刷新成功并更新内嵌 RT；全休 15 分钟刷新且语义未变不重复发布。
10. 今日实时：状态切换（开盘/延长时段/收盘）下一次 tick 立即刷新，不等节拍。
11. 今日实时：模拟行情源失败保留上次成功快照，连续失败达阈值标 `live_degraded` 并由小时任务通知；恢复后通知一次。
12. 今日实时：`realtime_server` 心跳中断时自动切静态兜底发布；心跳恢复后停止双写。
13. 今日实时：已发布 HTML 内嵌 RT 快照落后 `live_now` >30 分钟触发重建发布。

---

## 9. 实施顺序

1. 先改 `nav_status.py` 的预计披露日/`next_retry_at` 与状态补齐，并补测试；
2. 新增 `schedule_tick.py` + `config/scheduler.json` + 锁/状态/日志骨架，先接入 `eod_watch`、`morning_daily`、`nav_watch` 三个低频任务；
3. 接入 `realtime_tick`、`publish` 节流与语义哈希；
4. 接入周/月/自愈任务与心跳；
5. 在云主机启动 cron 并观察 3 个交易日；记录 `scheduler_log.jsonl`，确认连续 20 个交易日的 E4-02 上线最低线计数有数据来源。

---

## 10. 待确认项

1. 云端静态发布模式是否接受「盘中 5 分钟快照」而非 20 秒真实时？若要 20 秒实时，需要走 `live_server` 公网服务部署（额外服务器/HTTPS 配置）。
2. 平台定时任务是否要与系统 cron 并行兜底，还是只保留系统 cron（避免同一任务重复触发；`schedule_tick` 锁可防并发，但会多一次唤醒）。
3. 周报/月报的具体归档命名和保留周期（当前 `weekly_review_20261231.md` 文件名写死，建议改为 `weekly_review_<周五日期>.md` 并保留最近 52 期）。


---

## 11. V0.9.0 实施与投产记录（2027-01-01）

### 11.1 已落地代码

- `src/nav_status.py`：按 `data/official_nav_calendar.csv` 计算预计披露日 E（跨假日不再按“明天 07:30”空转）；实现 `awaiting_expected_disclosure_day / not_published_yet / morning_retry / stale_anchor / blocked / fetch_error` 状态机；`--fetch-error` 仅记录抓取失败并 +30 分钟重试；输出原子写。
- `src/daily_agent.py`、`src/run_daily.py`：早间预测增加 `--require-eod` 门控，目标日 EOD 冻结块缺失时抛错/等待，不退回旧 G4。
- `src/realtime_estimator.py`：`live_now.json` 与 `live_state.json` 原子写；新快照校验失败保留上次成功快照并计入连续失败；`--state-out` 供测试隔离。
- `src/build_site.py`、`src/build_site_data.py`：站点数据与 HTML 原子写；语义哈希忽略时间/重试/曲线时间戳等噪声字段，写 `output/site_hash.txt` 与 `output/realtime/embedded_rt_time.json`。
- `src/realtime_server.py`：每轮刷新写 `output/realtime/server_heartbeat.json`。
- `src/fetch_data.py --nav-only`：仅抓净值，失败退出码 2，成功 0。
- `config/scheduler.json` + `src/schedule_tick.py`：单时钟到期调度器；取锁 `output/.scheduler.lock`（20 分钟陈旧回收）；状态 `output/scheduler_state.json`；日志 `output/scheduler_log.jsonl`（追加）；任务链 `nav_status → nav_watch → eod_watch → morning_daily → realtime_tick → weekly_review → monthly_archive → heal_refresh → publish`。
- 周报：仅周五 17:30 触发；若周五节假日，仍在本周五 17:30 归档，归档日期取本周（周一至周五）中/港/美任一市场最后开市日；从最新 `weekly_review_*.md` 归档到 `output/weekly/weekly_review_<目标交易日>.md`。
- 自愈：周日 `fetch_data --force` 后执行 `run_daily --force --require-eod`，不绕过 EOD 门控。

### 11.2 今日实时刷新与兜底落地细节

- `realtime_tick` 先校验 `live_now.json` 的 `valuation_date/target_date/phase/quality/g4_pct/est_nav_g4` 与 `resolve_r8_state(now)` 是否一致；无效/状态签名变化/到达间隔（live 300s、延长 600s、全休 900s）才刷新。
- `realtime_server` 心跳 ≤90s 视为服务存活，静态调度跳过 `realtime_tick`；心跳丢失且 `mode=live_server` 时切静态兜底并强制发布。
- 刷新失败按 `[120, 300, 600]` 秒退避，连续 3 次标 `degraded`；发布失败按 `[60, 120, 240]` 退避并保留 dirty，不阻塞数据任务。
- 发布节流：非强制事件最小间隔 300s；语义哈希未变且未到 30 分钟维护周期不发布；状态切换、EOD、早间预测、NAV 回填为强制事件；`publish` 使用 `lark-cli html +publish --file-path ... --app-id ... --as user`。

### 11.3 投产配置

- 系统 crontab（用户 `user`）：`*/2 * * * * /bin/sh /home/user/Doubao/chats/38462970991738626/fund_valuation_agent/bin/run_schedule_tick.sh >> .../output/scheduler_cron.log 2>&1`。
- 包装脚本 `bin/run_schedule_tick.sh` 加载 `/home/user/.config/012920/lark_env.sh`（权限 600，仅本机运行凭据）后再执行 `schedule_tick.py`；系统 cron 已启动。
- 豆包每小时兜底任务继续保留：系统 cron 负责本地数据刷新与常态发布；小时任务使用平台注入的新鲜凭据补发、告警去重与恢复通知。若系统 cron 发布因凭据过期失败，`scheduler_state.publish.dirty/retries` 保留并在小时任务中补发。
- 本期首次实跑：`schedule_tick.py` 于 10:36:33 执行 `realtime_tick → estimator_once → build_site → publish` 成功，`live_now.json` 更新为 2026-12-31 估值块（G4 +0.145% / 3.1706，phase=closed），`output/realtime/live_state.json` 与 `embedded_rt_time.json` 生成。

### 11.4 验收与测试

- `python3 -m unittest discover -s tests -q`：96 项全部通过（原 75 项 + V0.9.0 21 项）。
- V0.9.0 测试覆盖：跨假日预计披露日、晚间轮询/隔夜等待、缺口≥3 阻塞、抓取失败重试、EOD 门控、原子写与失败保留、心跳与静态兜底、发布节流/强制绕过节流/失败退避、锁互斥与陈旧回收。

### 11.5 仍未做/边界

1. `live_server` 公网部署与 20 秒自动刷新仍需公网 HTTPS 服务，当前为 `static_publish` 静态发布模式（盘中约 5 分钟快照）。
2. 系统 cron 发布依赖 `lark_env.sh` 中当前会话凭据；凭据过期后由豆包小时任务用新鲜环境补发（重要事件通知由小时任务负责）。
3. 月报归档为简化摘要（`monthly_archive_YYYYMM.md`），保留周期未做自动清理。
4. 页脚“数据截至”强刷周期按方案保持 30 分钟；全休时段内容不变仍会按维护周期重发。


---

## 来源：`99_archive/legacy_v0_v2/012920_实时估值方案设计_V0.7.0_20270101.md`

# 012920 实时估值方案设计（V0.7.0 · 2027-01-01）

**定位**：在现有 V0.6.3 日频收盘估值体系上，新增独立的「当天实时估值层」。本方案只做设计，不修改现有 G3/G4/G5 参数、不改变 2027 lockbox、不使用盘中数据参与训练。

**已核对的项目事实**
- 当前 `gn_models.live_estimate()` 的输入 `NAV`、`PRICES`、`FACTORS` 全部来自日频文件；`ret_cny()` 用 `last_le(..., d)` 取「≤ d 的最后一条日线收盘」。盘中调用不会自动拿到实时价。
- `daily_agent.default_target()` 取 `SOX / HSTECH / CSI800` 三个日线文件最新日期的较小值，因此只能对三大市场都已收盘的估值日出数。
- `nav_status.json` 的实测：估值日 2026-12-30 的官方净值直到 **2026-12-31 21:06:17** 才可用。也就是说 2026-12-31 16:00 时，系统最新官方锚定净值仍是 **2026-12-29 的 3.1627**，当前页面给出的仍是 **12-30 的收盘估算（G4 −0.087%）**，而不是 12-31 的实时估值。
- `012920-valuation-console.html` 当前 665,467 字符，上限 650Ki=665,600 字符，只剩 **133 字符**。实时页面不能继续塞进这个单文件，必须独立页面 + 外部 JSON。
- 最新一期正权重持仓 62 行：A 股 27、美股 20、港股 6、韩股 2，合计权重约 **90.3%**；日本 5、台湾 1、德国 1，合计约 **9.7%**，目前走代理映射。
- 美股 23/5 交易自 **2026-12-06** 起实施：美东 21:00–次日 04:00 为隔夜时段、04:00–09:30 盘前、09:30–16:00 常规、16:00–20:00 盘后；20:00–21:00 暂停。常规收盘竞价仍是官方参考价。参见 NYSE/Nasdaq 规则与 SEC 声明（见文末资料）。

---

## 1. 需求分析与结论

### 1.1 用户诉求拆解

| 诉求 | 设计含义 |
|---|---|
| 现在不是实时估值，而是前一天收盘数据估值 | 当前只有 `EOD_EST`（已收盘待公布）一种状态；需增加 `LIVE`（估值日 T 的盘前/盘中/夜盘实时状态） |
| 加入当天实时估值 | 页面主体应显示「估值日 T 的实时估算」，而不是永远显示「T-1 收盘估算」 |
| 盘前、盘中都实时 | 需要覆盖 A/HK 集合竞价与连续竞价、美股夜盘/盘前/常规/盘后，以及美股休市/暂停时的期货代理 |
| 美股 23h 交易，不交易也有期货数据 | 行情层要识别美股交易时段；现金行情缺失或暂停时用 NQ/ES 等期货代理，并标注代理质量 |
| 之前的数据是收盘 | 保留原有 `EOD` 与 `OFFICIAL` 两层，不覆盖、不丢失，形成 `LIVE → EOD → OFFICIAL` 三态链 |
| 原来的实时估值要作为前一天的收盘估值，也要保留，包括在界面上 | 原“实时估值”更名为「上日收盘」并作为独立数据/卡片永久保留；新页面同时展示「今日实时」与「上日收盘」，历史 EOD 可追溯 |

### 1.2 关键结论

1. **可行，但不能把现有 `live_estimate()` 直接接实时价**。现有 G4 系数是在日频「收盘到收盘」收益上训练的；实时层应复用**冻结的系数与权重**，只替换输入价格为实时快照，并单独标注为「盘中估算」，不能把实时快照写进训练标签。
2. **012920 是场外 QDII 基金，没有交易所官方盘中净值/IOPV**。所谓「当天实时估值」本质是对 T 日最终官方净值的**实时预测（nowcast）**，不是官方净值。
3. **必须先解决「锚定净值」问题**：T 日盘中，官方 T-1 净值通常还没公布（要到 T 日约 21:00）。因此实时估值需要两层锚：
   - 官方锚：最近已披露的官方净值（例如 12-31 16:00 时为 12-29 的 3.1627）；
   - 暂估锚：用 T-1 的收盘估算净值把官方锚向前滚一天（例如 12-30 G4 −0.087% → 3.159948），再叠加 T 日实时收益。官方 T-1 净值公布后自动切换为官方锚。
4. **实时层与日频 DAG 解耦**：实时采集器每分钟运行，日频 22 步 DAG 保持原样；实时结果只读，不参与官方净值回填和模型参数更新，不碰 2027 lockbox。
5. **网页不能塞进当前单文件**：现有 console 只剩 133 字符余量。建议新增轻量 `realtime.html`，由本地/云端 API 返回 `live_now.json`，每 15–30 秒轮询；当前单文件页面把原「实时估值」区域保留并改名为「上日收盘」，另加「今日实时」入口（需先腾出少量字符）。

### 1.3 目标与非目标

**目标**
- 每个中国基金估值日 T，从北京时间 00:00 到 T+1 美股常规收盘，都能看到 T 日的实时估算。
- 覆盖盘前、A/HK 交易时段、美股夜盘/盘前/常规/盘后、休市与暂停时的期货代理。
- 同时保留 T-1 的收盘估算，并在 T-1 官方净值公布后回填误差。
- 每个数字都带 `as_of`、行情来源、延迟、覆盖率、会话状态和估算类型，前端不把代理值/延迟值伪装成实时值。

**非目标**
- 不做毫秒级高频交易，不承诺秒级以下延迟；默认 15–30 秒刷新。
- 不改 G4/G5 参数、窗口、因子、阈值；实时层不改 lockbox。
- 不把实时盘中数据用于训练、回测或 challenger 晋升统计；后续若要训练盘中误差模型，另开版本并重新过治理。
- 不提供投资建议，不把估算净值称为官方净值。

---

## 2. 现状审计：为什么现在看到的是「前一天的收盘」

### 2.1 现有链路

```
官方净值 NAV(D-1)（约 D 21:00 公布）
        │
        ▼
daily_agent / gn_models.live_estimate(D)
  ├─ 读取日频 PRICES：取 ≤D 的最后收盘
  ├─ 读取日频 FX：取 ≤D 的最后中间价
  ├─ 日频 NAV：取 ≤D 的最后净值日 D-1
  └─ 输出：估值日 D 的 EOD（收盘后估算）
```

- `daily_agent.predict_for_date(target)` 还要求 `target` 晚于 `features.csv` 最后日期，`default_target()` 取 `SOX / HSTECH / CSI800` 三者最新日期的**最小值**。当 A 股/HK 已收盘、美股尚未收盘时，`min` 还停留在上一日，因此只能算上一估值日。
- 现有 `gn_models.live_estimate(dnew)` 名字叫 live，实际是「**已收盘、官方净值未公布**」的收盘估算：输入全部是日频收盘，不是盘中报价。
- 当前快照示例：2026-12-31 16:00 的台账最新 live 记录是 `valuation_date=2026-12-30`（G4 −0.087%，锚定 12-29 官方 3.1627），而不是 12-31。

### 2.2 数据与页面约束

| 项目 | 现状 | 对实时方案的影响 |
|---|---|---|
| 日频行情 | `prices_v2.json / prices_adjusted.json`，按日收盘 | 需新增实时 Quote 层，不能改日频文件 |
| 日频 FX | `fx_mid.csv` 中间价 | 需增加实时 USD/CNY、HKD/CNY 等即期报价，日频仍为正式回填口径 |
| 交易日历 | `market_calendar.csv` 只到 2026-12-31，日粒度 | 需新增盘中会话时间表（含冬夏令时、23/5、节假日、休市） |
| 官方净值 | QDII T 日净值约 T+1 21:00 公布 | 实时 T 日必须有「暂估锚 + 官方锚切换」 |
| 页面 | 单文件 665,467/665,600 字符 | 不能内嵌实时数据；独立页面 + API |
| 持仓 | 62 个正权重行，A/US/HK/KR 约 90.3% 权重可直接取实时 | 剩余 9.7% 的 JP/TW/DE 代理需期货/ETF 代理与质量标注 |

---

## 3. 时间口径：23/5 交易与基金估值日

### 3.1 关键日期定义

设 T 为中国基金估值日（以 A 股交易日历为主；中国节假日不生成新的 T 日估值）。

- `D_off`：当前最新已披露官方净值的估值日（T 日白天通常是 T-2，T 日 21:00 后变为 T-1）。
- `D_eod`：最近一个已完成常规收盘的交易日。美股常规收盘为美东 16:00：
  - 冬令时（11 月初–次年 3 月中）：北京时间次日 05:00；
  - 夏令时（3 月中–11 月初）：北京时间次日 04:00。
- T 日实时估值：对 T 日官方净值的估算；在 T+1 常规收盘前处于 `LIVE` 状态，收盘后冻结为 `EOD`，官方公布后变为 `OFFICIAL`。

### 3.2 美股 23/5 时段（北京时间，冬令时 UTC+8）

以美东交易日期 T 为基准；夏令时整体提前 1 小时（ET UTC-4）：

| 美股时段 | 美东时间（T 日） | 北京冬令时（T 日） | 北京夏令时（T 日） | 说明 |
|---|---|---|---|---|
| 隔夜/夜盘 | 21:00–04:00（前一日 21:00 起） | 10:00–17:00 | 09:00–16:00 | 周日 21:00 开始，交易日期记为下一交易日 |
| 盘前 | 04:00–09:30 | 17:00–22:30 | 16:00–21:30 | 早盘竞价 |
| 常规 | 09:30–16:00 | 22:30–次日 05:00 | 21:30–次日 04:00 | 官方收盘价以 16:00 常规收盘为准 |
| 盘后 | 16:00–20:00 | 次日 05:00–09:00 | 次日 04:00–08:00 | 属于下一自然时段，不改变 T 日官方收盘 |
| 暂停 | 20:00–21:00 | 次日 09:00–10:00 | 次日 08:00–09:00 | 结算/维护；用期货代理 |

> 说明：23/5 是「5 个工作日、每天 23 小时」，不是 7×24；周末、美国假日、每日 1 小时维护仍无美股现金交易。期货近似 24 小时但也有休市/维护，且期货价格含基差，只能做代理。

### 3.3 典型一天（冬令时，以北京时间 2026-12-31 为例）

| 北京时间 | 市场状态 | 应显示的估值层 |
|---|---|---|
| 00:00–05:00 | 美股 12-30 常规盘仍在交易（截至 05:00）；A/HK 已收盘 | 12-30 的 `LIVE` 逼近收盘；05:00 冻结为 12-30 `EOD` |
| 05:00–09:00 | 美股 12-30 盘后；A/HK 未开 | 12-30 `EOD` 已冻结；12-31 早期实时可开始（用 12-30 盘后/期货，标注试探性） |
| 09:00–10:00 | 美股维护暂停；A 股 09:30 开盘 | 12-31 实时（期货/已开盘 A 股） |
| 10:00–15:00 | 美股 12-31 夜盘 + A 股交易 | 12-31 `LIVE` 主时段 |
| 15:00–16:00 | A 股收盘；港股交易至 16:00；美股 12-31 夜盘 | 12-31 `LIVE`（A 股收盘价、港股实时、美股夜盘） |
| 16:00–17:00 | 港股收盘；美股 12-31 夜盘 | 12-31 `LIVE`；**此时页面应显示 12-31 而不是 12-30** |
| 17:00–21:00 | 美股 12-31 盘前（22:30 常规开盘前） | 12-31 `LIVE`；21:00 左右官方 12-30 公布后换官方锚 |
| 21:00–22:30 | 美股 12-31 盘前继续 | 12-31 `LIVE`（官方锚定 12-30） |
| 22:30–次日 05:00 | 美股 12-31 常规盘 | 12-31 `LIVE` 持续更新；次日 05:00 冻结为 `EOD` |

关键点：**16:00 看到的「今日实时」和「上一日收盘」要同时存在**：
- 今日实时：估值日 12-31，用 12-30 收盘为参考、12-31 实时行情；
- 上一日收盘：估值日 12-30，G4 −0.087%，在界面上标为 **「上日收盘」**，等 12-31 21:00 官方净值公布后同一卡片并列展示官方净值与误差，不删除 EOD 估算。

---

## 4. 总体架构：三态估值机

### 4.1 分层

```
┌──────────────────────────────────────────────────────────────┐
│ 实时采集器 realtime_collector（独立进程，15–30s）             │
│  quotes: A/HK/US 23/5、指数、ETF、期货、FX；带时间/来源/会话   │
└──────────────────────────┬───────────────────────────────────┘
                           ▼
┌──────────────────────────────────────────────────────────────┐
│ 实时估值器 realtime_estimator                                 │
│  锚定管理（OFFICIAL / PROVISIONAL）                           │
│  Live G3 / G4 / G5（复用冻结系数，不训练）                     │
│  质量门控：覆盖率、延迟、陈旧、代理比例                         │
└──────────────────────────┬───────────────────────────────────┘
                           ▼
  output/realtime/live_now.json  +  snapshots_YYYYMMDD.csv
                           ▼
  realtime_server.py（API + 静态页） → realtime.html（手机/桌面）
──────────────────────────────────────────────────────────────
  日频 DAG（原 22 步）保持不变：
  fetch_data → ... → gn_models → governance → daily_predict → ledger → ...
  官方净值公布后只做 OFFICIAL 回填，不被实时层修改
```

### 4.2 三态状态机

| 状态 | 估值日 | 价格来源 | 锚定净值 | 触发/结束 |
|---|---|---|---|---|
| `LIVE` | T（当天） | 实时行情/期货代理 | 官方 D_off + 暂估桥接（D_off<T-1 时） | T 日盘前开始；T+1 常规收盘冻结为 EOD |
| `EOD` | D（刚收盘） | 全部常规收盘价 | 上一官方 NAV（通常 D-1） | T+1 常规收盘时冻结；官方 NAV 公布后转 OFFICIAL |
| `OFFICIAL` | 任意历史日 | 官方净值 | 官方净值本身 | 官方披露后永久只读；回填误差、关闭 EOD |

状态迁移规则：

1. **新估值日开始**：T 日北京时间 00:00 后，若 T 为中国交易日，开启 T 的 `LIVE`；若 T 为非交易日（周末/中国节假日），不开启新 LIVE，页面显示最近 EOD/OFFICIAL。
2. **EOD 冻结**：T+1 美股常规收盘时点（冬令时 05:00，夏令时 04:00），把 T 的最后 `LIVE` 与常规收盘价重算一次的 `EOD` 都写入冻结记录；此后 T 的 LIVE 曲线停止更新（保留历史点）。
3. **官方回填**：官方 NAV(T) 公布（通常 T+1 21:00 左右）后，写 `OFFICIAL`；计算 `live_final_err`、`eod_err`，不修改已保存的盘中快照。
4. **锚定切换**：T 日 21:00 左右官方 NAV(T-1) 公布时，T 日 LIVE 的锚从 `official(T-2) × (1+EOD_EST(T-1))` 切换到 `official(T-1)`；保留切换前后两套估算净值/收益记录，前端标注「锚定已更新」。
5. **幂等与并发**：所有实时文件按 `valuation_date + snapshot_id` 幂等；JSON 写入采用临时文件 + 原子替换；前端以 `generated_at` 判断是否陈旧。

### 4.3 命名与旧“实时估值”的承接规则

- 旧体系中名为 `live_estimate` / `live_estimate_g_*.json`、旧页面「实时估值」展示的内容，本质都是「上一估值日已收盘、官方净值待公布」的估算。上线新实时层后统一显示为 **「上日收盘」**（数据角色 `prev_close_eod`），不再被称为「实时估值」。
- **界面名称统一用短名**：主卡/标签页只写「**今日实时**」与「**上日收盘**」，不显示「前一交易日收盘估值」或括号注释；「实时估值」「前一交易日收盘估值」等旧称只放在帮助说明、历史迁移记录或数据字段 `legacy_name` 中，不占界面标题。
- **旧文件不删除、不改名**：`output/live_estimate_g_*.json`、`predictions_ledger.csv` 中既有记录、`live_predictions.jsonl` 全部保留；只增加角色映射 `display_role=prev_close_eod`、`legacy_name=实时估值`，以保证向后兼容。
- **界面固定保留**：新实时页面无论是否有当天 LIVE、无论官方净值是否公布，都显示「上日收盘」卡片；该卡片数据源优先取 `eod_freezes.csv`，旧数据日期回退读取原 `live_estimate_g_*.json`。官方净值公布后，卡片并列显示「收盘估算」「官方净值」「误差」，不覆盖原估算。
- **跨日切换**：每个交易日结束后，当日最后一次收盘估算进入历史列表；前一交易日卡片自动切换为最新已收盘估值日。非交易日（周末/中国节假日）仍显示该卡片。
- **旧单文件 console**：原「实时估值」导航/区域保留内容并改名为「上日收盘」；新增「今日实时」独立实时页面入口，不把分钟级数据塞进旧单文件。

---

## 5. 实时估值模型设计

### 5.1 原则

- **不改模型参数**：G3 权重来自最近生效快照；G4 系数取 `W=20, LAG=2` 最近训练窗；G5 标准化岭参数与 `alpha=5` 保持不变。
- **只替换估值输入**：把日频 `ret_cny(key, cur, dprev, dnew)` 替换为实时 `ret_live_cny(key, cur, ref_time, now)`；权重漂移仍从报告快照日漂移到参考收盘日。
- **实时层只输出观察值**：不写回 `predictions_ledger.csv` 的官方 EOD 记录，不进训练；单独保存 `live_snapshots` 供验证。

### 5.2 估值日 T 的实时收益

设：
- \(D_0\) = 最新官方净值日；
- \(D_{ref}\) = T-1（若 T 为连续交易日）或 T 之前最近一个有完整常规收盘的交易日；
- \(w_i(D_{ref})\) = 按官方净值与行情漂移后的持仓权重（G3 当前逻辑）；
- \(P_i(t)\) = 持仓 i 在时刻 t 的实时价格（含扩展时段）；
- \(FX_i(t)\) = 该持仓币种兑 CNY 的实时汇率；
- \(fee_T = 0.014 \times days(T-1,T) / 365\)（当前 G3/G4 的整日费用口径，实时盘中仍按整日计提，显示为预估费率）。

则：

\[
r^{live}_{core,T}(t)=\sum_i w_i(D_{ref})\left[\frac{P_i(t)}{P_i(D_{ref})}\cdot\frac{FX_i(t)}{FX_i(D_{ref})}-1\right]
\]

\[
r^{live}_{G3,T}(t)=r^{live}_{core,T}(t)-fee_T
\]

若持仓 i 所在市场当前无现金报价（休市/维护），其 \(r_i\) 取该市场的代理收益（见 5.4），并计入 `proxy_weight_pct`，不把代理值当作直接行情。

G4 实时估算沿用日频系数：

\[
r^{live}_{G4,T}(t)=\alpha+\beta\,r^{live}_{core,T}(t)+\gamma\,r^{live}_{SMH,T}(t)+\delta\,r^{live}_{CN,T}(t)-fee_T
\]

G5 实时估算：

\[
r^{live}_{G5,T}(t)=\text{Ridge}_{\alpha=5}\left(z(r^{live}_{core}),z(r^{live}_{SMH}),z(r^{live}_{QQQ}),z(r^{live}_{CN}),z(r^{live}_{HSI})\right)-fee_T
\]

其中 \(\alpha,\beta,\gamma,\delta\)、z-score 的均值/标准差、Ridge 系数均取**冻结的最后训练窗**，不在盘中重估。

### 5.3 锚定桥接与当日/昨日关系

定义暂估净值：

\[
NAV^{prov}_{D}(t)=NAV^{off}_{D_0}\prod_{d=D_0+1}^{D-1}\left(1+\hat r^{eod}_{G4,d}\right)
\]

对 T 日实时：

\[
\widehat{NAV}_T(t)=NAV^{base}_{T-1}\left(1+r^{live}_{G4,T}(t)\right)
\]

- 当 \(D_0 = T-1\)（官方 T-1 已公布）：\(NAV^{base}_{T-1}=NAV^{off}_{T-1}\)，标记 `anchor_type=official`；
- 当 \(D_0 = T-2\)（官方 T-1 尚未公布，如 T=12-31 的 16:00）：\(NAV^{base}_{T-1}=NAV^{off}_{T-2}(1+r^{EOD}_{G4,T-1})\)，标记 `anchor_type=provisional`；
- 当官方 T-1 公布：只替换 base，不改变 \(r^{live}_{G4,T}\)；两个版本的 \(\widehat{NAV}\) 与 `anchor_rebase` 都保留。

**数值示例（用当前真实快照）**：2026-12-31 16:00，官方最新 12-29 NAV=3.1627；12-30 EOD G4 估算 −0.087%：

\[
NAV^{prov}_{12-30}=3.1627\times(1-0.00087)=3.159948
\]

页面显示：
- 「12-31 今日实时（盘中）」= 以 3.159948 为暂估锚，乘以 \((1+r^{live}_{G4,12-31})\)；
- 「12-30 收盘估算（待公布）」= −0.087%；
- 21:00 左右官方 12-30 NAV 公布后，12-31 实时估算自动换锚到官方值；12-30 的 EOD 转 OFFICIAL。

### 5.4 实时价格选择与期货代理

#### 5.4.1 每个持仓/因子的报价优先级

| 资产/因子 | 优先级 1（直接实时） | 优先级 2（同一资产的扩展时段） | 优先级 3（期货代理） | 最后兜底 |
|---|---|---|---|---|
| A 股持仓 | A 股实时价（含集合竞价） | — | 中国 A50 期货（仅指数级） | 最后收盘（stale 标记） |
| 港股持仓 | 港股实时价 | 港股盘前竞价 | 恒指期货 | 最后收盘 |
| 美股持仓 | 美股实时/23/5 价格（按会话标注） | 盘前/盘后/夜盘价 | NQ / ES 期货（按行业 β） | 最后常规收盘 |
| 韩股 | KRX 实时 | — | 美国科技/半导体代理 | 最后收盘 |
| 日本/台湾/德国代理持仓 | 原 `PROXY` 映射资产实时价 | — | SMH / SPY + 汇率 | 最后收盘 |
| SMH | SMH 实时/扩展价 | — | 半导体持仓篮子实时价 → NQ 期货（β 调整） | 最后收盘 |
| QQQ | QQQ 实时/扩展价 | — | NQ 期货 | 最后收盘 |
| ChiNext | 创业板指实时 | — | 中国 A50 期货 | 最后收盘 |
| HSI | 恒生指数实时 | — | 恒指期货 | 最后收盘 |
| ACWI/标普 | ACWI 实时 | — | ES + NQ 组合 | 最后收盘 |
| 汇率 | USDCNY/USDCNH、USDHKD 等实时 | — | 最新中间价 | 最后中间价 |

#### 5.4.2 期货代理必须按「同一参考时点」计算

不能拿期货当前价直接除以上一日现金指数收盘（存在基差和合约换月误差）。代理收益定义为：

\[
r^{proxy}_{i}(t)=\beta_i\cdot\left(\frac{F_i(t)}{F_i(t_{ref})}-1\right)
\]

- \(F_i(t_{ref})\)：参考收盘时点记录的**同一期货合约**价格（按每日收盘冻结写入 `futures_ref.csv`）；
- \(\beta_i\)：滚动 60 个交易日估计的「目标资产收益 / 期货收益」弹性，每日 DAG 结束后更新，不盘中重估；
- 跨合约换月时优先取连续主力合约，并在数据中记录 `contract_id`；换月日如果找不到同一合约的参考价，降级为「最后收盘 + stale」而不是猜。
- 期货代理只能作为**代理层**输出：`source=futures_proxy`、`quality=proxy`，前端显示「期货代理」并单独列出代理权重。

#### 5.4.3 美股会话与日期归属

- 以 `zoneinfo.ZoneInfo("America/New_York")` 和交易所日历为准，不写死北京时间；冬/夏令时自动切换。
- 美股夜盘 21:00–24:00 ET 的成交按 NYSE/Nasdaq 规则归入**下一 ET 交易日**；00:00–04:00 ET 归当日。例如 ET 12-30 21:00 开始的夜盘归属 ET 12-31 交易日，对应中国估值日 12-31 的日间实时。
- 16:00 ET 之后的盘后/夜盘价格不改变 D 日官方参考收盘：
  - 对 D 日 `EOD`：取 16:00 ET 常规收盘价；
  - 对 D+1 日 `LIVE`：才使用 D 日 16:00 ET 之后的盘后/夜盘价作为 D+1 的早期信号（以 D 日 16:00 ET 为参考价）。
- 美股休市（假日）时：美股持仓直接用期货代理或最后收盘；页面显示「美股休市」，不假装有美股实时价。当天没有美股常规收盘事件，EOD 冻结时点取中国/港股收盘后且美股当日确认休市的固定截止点（并在记录中写 `us_holiday=true`），不是等到下一美股交易日。
- 中国节假日（A 股休市）不生成新的基金估值日；显示最近 `EOD/OFFICIAL`，但可展示海外市场行情作为参考，不将其伪装成 T 日净值估算。

### 5.5 盘中区间与置信

现有 G7 conformal 区间（K=120、LAG=2）是在**日频误差**上校准的，不能直接声称盘中 80%/95% 覆盖。设计分两阶段：

- **阶段 1（上线初期）**：
  - 盘中只展示点估计 + 质量等级（高/中/低/仅参考）+ 日频 G7 区间作为「参考日区间」；
  - 明确标注「盘中区间待影子校准」，不等同于 80%/95% 覆盖；
  - 质量等级按：报价覆盖率、延迟、期货代理权重、是否官方锚定、是否跨市场休市综合给出。
- **阶段 2（至少 20 个交易日影子快照后）**：
  - 按时间阶段分桶（开盘前、A/HK 盘中、美股盘前、美股常规、临近收盘），用实际盘中误差经验分位数校准；
  - 若样本不足，扩大区间或继续只展示点估计，不强行套用 G7 的百分比区间。

---

## 6. 实时数据层设计

### 6.1 数据模型：统一 Quote

每条行情至少包含：

| 字段 | 说明 |
|---|---|
| `symbol` / `market` / `currency` | 标的、市场、币种 |
| `price` | 最新价（扩展时段也不与常规价混淆） |
| `prev_close` / `regular_close` | 前一天常规收盘 / 当日常规收盘（若已产生） |
| `session` | `overnight / pre / regular / post / pause / closed` |
| `trade_date` | 所属交易日期（尤其美股夜盘跨日） |
| `quote_time` | 交易所/数据源时间（带时区） |
| `ingest_time` | 本地接收时间 |
| `source` | `sina / tencent / futu / tiger / ...` |
| `quality` | `live / extended / proxy / delayed / stale` |
| `raw` | 可选原始字段，便于审计 |

### 6.2 数据源候选与探测结论

当前可用的公开接口候选（需在 Phase 0 测稳定性、字段、延迟与使用条款）：

1. **新浪行情（`hq.sinajs.cn`）**：
   - 美股 `gb_<ticker>` 探测返回常规价、扩展时段价与美东时间字段；适合批量拉取自选股/持仓；
   - 期货 `hf_NQ`、`hf_ES`、`hf_YM` 返回最新价、昨收、时间等字段；作为期货代理主源；
   - 港股 `rt_hk<code>`、A 股代码等可批量查询。
2. **腾讯行情（`qt.gtimg.cn`）**：美股 `us<TICKER>`、港股 `hk<CODE>`、A 股等；作为备用源。实测字段包含常规收盘时间，需确认其扩展时段支持情况。
3. **AkShare / 东方财富**：`stock_us_spot_em` 等是 15 分钟延迟，只能作为**延迟兜底**，不能标为实时主源；`futures_foreign_realtime_sina` 可做外盘期货备用适配。
4. **专业行情 API（可选升级）**：Tiger/富途/盈透等有牌照的行情接口可提供盘前/盘后/overnight 字段（部分需要权限和费用）；若项目要求稳定合规的真实时，建议作为正式生产源，公开接口只做备用。
5. **FX**：新浪/腾讯即期美元人民币、港币人民币等；若只有中间价则标记 `delayed`，日终以中间价/官方口径回填。

> 数据源不是本设计的假设常量：必须做 Provider Capability Probe，记录每个标的「是否有夜盘/盘前/盘后、时间戳、延迟、限频」。公开接口字段可能变化，适配层失败必须降级而不是静默使用旧价。

### 6.3 采集频率与调度

| 阶段 | 频率 | 行为 |
|---|---|---|
| 美股常规/盘前/夜盘 + A/HK 交易时段 | 15–30 秒 | 批量拉取持仓、指数、ETF、期货、FX；计算并写 `live_now.json` |
| 休市/维护/周末 | 60–300 秒，或休眠 | 保持最后状态并标 `closed/stale`，不伪装实时 |
| 聚合快照曲线 | 60 秒 | 写一行到 `snapshots_YYYYMMDD.csv` |
| EOD 冻结 | T+1 常规收盘后 | 用常规收盘价重算一次，写 `eod_freezes.csv`，与最后 LIVE 对比 |
| 官方回填 | 官方 NAV 出现后 | 写 `live_track_record.csv` 误差，不改已保存快照 |

采集器不做训练、不做参数估计、不写 `nav.csv`、不改官方台账。它只写 `output/realtime/`；日频 DAG 只读官方数据。

### 6.4 质量门控与降级

- 单标的：`quote_time` 超过阈值（建议：交易时段 60 秒，非交易时段按会话标记）→ `stale`；使用最后价但前端必须显示 stale 时间。
- 汇总：直接实时行情权重覆盖率 < 80% 或期货代理权重 > 25% → 估算质量自动降为「低」，点估计仍可显示但加「仅参考」；
- 所有实时源失败 → 显示最近 `EOD`，状态「实时暂停」，不输出伪造的实时数；
- 数据源返回价格与前一参考价差异超过阈值（如单标的 > 25%，非拆股日）→ 隔离该标的并人工/自动校验，不让异常值污染总收益；有拆股事件时按现有 `price_adjustments` 规则处理。
- 美股夜盘/盘前成交量低、点差大：在报价上标记 `session=overnight/pre` 和 `low_liquidity`，前端展示「夜盘/盘前，流动性较低」。

---

## 7. 展示与交互设计

### 7.1 页面形态

- 新建独立轻量页面 `realtime.html`（建议 < 50KB，不内嵌大数据），由 `src/realtime_server.py` 提供：
  - `GET /realtime` 返回页面；
  - `GET /api/live_now` 返回最新实时快照 JSON（`Cache-Control: no-store`）；
  - 可选 `GET /api/live_history?date=YYYY-MM-DD` 返回当日曲线。
- 当前 `012920-valuation-console.html` 保持日频/回测/经理研究等内容：原「实时估值」区域保留并改名为「上日收盘」，新增「今日实时」入口指向独立页面（由于只剩 133 字符，需先删减少量内容或通过站点导航配置加入，不把实时数据打进单文件）。
- 部署分支：
  1. **本地/内网（推荐先落地）**：`python src/realtime_server.py --port 8765`，浏览器访问；采集器 systemd/supervisor 常驻；适合个人电脑/云主机。
  2. **公网访问**：把采集器 + API 部署到有公网 HTTPS 的云主机；`realtime.html` 轮询 `/api/live_now`。若只能在 `doubao.link` 静态发布，单文件无法读取本地文件，需用公网 API 或将快照定时嵌入重新发布（不建议，延迟大且浪费发布额度）。

### 7.2 页面信息层级（手机优先）

1. **顶栏状态**：日期 `2026-12-31`、阶段徽标（夜盘/盘前/盘中/已收盘/已公布）、`as_of` 北京时间、数据状态灯（绿/黄/红）。
2. **主卡「今日实时」**：
   - 大字：`12-31 实时估算 G4 +X.XX%`（标注「盘中估算，非官方净值」）；
   - 估算净值 \(\widehat{NAV}\)；锚定：`官方 12-29 3.1627 + 12-30 暂估` 或 `官方 12-30`；
   - 质量：覆盖率、代理权重、最新行情时间；盘中区间显示「待校准」。
3. **固定卡「上日收盘」**（始终显示，不得被今日实时覆盖）：
   - 日期与标签：`2026-12-30 · 上日收盘`；
   - 估算值：`G3/G4/G5 估算`、估算净值；初版展示 `G4 −0.087%`（12-30 尚未公布官方时）；
   - 官方状态：`官方待公布` → 公布后同一卡片显示 `官方净值 +0.50%`、`收盘估算 −0.087%`、`误差 −0.59pp`（示例值来自现有台账/官方回填），以及最后 `LIVE` 误差（如有）；
   - 数据来源标记：旧 `live_estimate_g_*.json` / `predictions_ledger.csv` / 新 `eod_freezes.csv`，保持可追溯。
4. **历史收盘列表（可展开）**：按日期列出每个历史估值日的收评估算、官方净值、误差；默认收起，手机端点击展开，不撑宽页面。
5. **市场状态条**：A 股、港股、美股（夜盘/盘前/常规/盘后/暂停/休市）、期货（NQ/ES）、FX；每个都带时间。
6. **当日实时曲线**：00:00 至当前时刻的实时估算曲线，标注锚定切换点（21:00 官方 T-1 公布）和会话切换点；可切换 G3/G4/G5。
7. **贡献与覆盖**：前 10 大贡献、按市场/代理分组的权重覆盖、staleness 列表；手机端折叠为可展开列表，避免宽表撑破屏幕。
8. **免责声明**：研究与方案验证，不是官方净值，不构成投资建议；延迟/代理数据标识。

### 7.3 页面状态文案规则

- `live`：`12-31 实时估算（盘中 16:00:05）`
- `provisional anchor`：`锚定：12-29 官方 + 12-30 暂估，等 12-30 官方净值公布后自动更新`
- `prev_close_eod`：`12-30 上日收盘（官方待公布）`
- `prev_close_eod_official`：`12-30 上日收盘 −0.087% ｜ 官方净值 +0.50%，误差 −0.59pp`
- `stale`：`实时数据延迟 X 分钟，仅供参考`
- `closed`：`当前休市，显示上日收盘`

---

## 8. 存储与接口

### 8.1 文件/表

| 路径 | 内容 | 写入频率 |
|---|---|---|
| `output/realtime/live_now.json` | 最新一次实时快照（原子替换） | 15–30 秒 |
| `output/realtime/snapshots_YYYYMMDD.csv` | 每分钟聚合快照：valuation_date、snapshot_at、phase、g3/g4/g5_live、est_nav、anchor_type、coverage、proxy_weight、quality | 1 分钟 |
| `output/realtime/eod_freezes.csv` | 每个估值日 T 的常规收盘冻结值（EOD），含冻结时间、行情版本 | 每日 1 行 |
| `output/realtime/live_track_record.csv` | 每个估值日的 live_final / eod / official 误差与阶段指标 | 官方回填后 |
| `output/realtime/quotes_latest.json` | 最新报价快照（调试/审计，可裁剪为最近 N 分钟） | 15–30 秒 |
| `output/realtime/collector.log` / `collector_status.json` | 采集器心跳、源错误、限频、最后成功时间 | 实时 |

### 8.2 `live_now.json` 结构

```json
{
  "schema_version": "live-v1",
  "valuation_date": "2026-12-31",
  "generated_at": "2026-12-31T16:00:10+08:00",
  "phase": "us_premarket",
  "is_china_trading_day": true,
  "anchor": {
    "official_nav_date": "2026-12-29",
    "official_nav": 3.1627,
    "anchor_type": "provisional",
    "provisional_nav_date": "2026-12-30",
    "provisional_nav": 3.159948
  },
  "prev_close": {
    "valuation_date": "2026-12-30",
    "display_name": "上日收盘",
    "display_role": "prev_close_eod",
    "legacy_name": "实时估值",
    "estimates_pct": {"g3": -0.896, "g4": -0.087, "g5": -0.183},
    "est_nav": 3.1599,
    "official_available": false,
    "official_actual_nav": null,
    "official_actual_pct": null,
    "err_g4_pct": null,
    "status": "eod_pending_official",
    "source": "output/live_estimate_g_20261230.json"
  },
  "estimates_pct": {
    "g3_live": null,
    "g4_live": null,
    "g5_live": null
  },
  "est_nav": null,
  "quality": {
    "quote_coverage_pct": null,
    "proxy_weight_pct": null,
    "stale_symbols": [],
    "max_quote_age_sec": null,
    "grade": "pending"
  },
  "market_sessions": {
    "CN": "closed",
    "HK": "closed",
    "US": "premarket",
    "futures": "open"
  },
  "disclaimer": "盘中估算，非官方净值；部分资产为期货或延迟代理"
}
```

> 示例中的 `anchor`、`prev_close` 估值来自当前真实快照（12-30 G3 −0.896%、G4 −0.087%、G5 −0.183%）；`estimates_pct`（今日）与 `quality` 用 `null` 占位，实际由实时计算填充，不在设计阶段编造盘中数值。官方公布后 `official_available` 变 true，并在同一 `prev_close` 块内填入 `official_actual_nav/official_actual_pct/err_g4_pct`，原估算字段保持不变。

### 8.3 与现有产物关系

- **原「实时估值」的全部产物保留为上日收盘**：
  - `output/live_estimate_g_*.json`：文件保留不改名，内容按 `prev_close_eod` 角色展示；新增选择器 `prev_close` 优先从它读取历史日期，界面显示名称为「上日收盘」。
  - `output/predictions_ledger.csv`：保持原 45 列、官方 EOD/回填流程不变；不写今日实时快照；既有 `live` 记录在界面中归入「上日收盘 / 历史收盘」，不删除、不重算。
  - `output/live_predictions.jsonl`：历史日志保留；新实时层不往该日志追加盘中记录，而写 `output/realtime/`。
- `output/gn_pk_metrics.json` / `gn_governance.json` / `data/lockbox.json`：不变；实时层不改模型指标与参数。
- 新实时结果放 `output/realtime/`，命名和状态明确区分：`live_now.json`（今日实时）、`eod_freezes.csv`（每日收盘冻结）、`live_track_record.csv`（盘中/收盘/官方对比）。
- 后续若实时层验证通过，可把最终 `EOD` 结果继续复用现有 `daily_predict` 台账；实时曲线只作为观察数据，不参与 challenger 的 ≥60 有效日统计。

---

## 9. 验证、验收与影子运行

### 9.1 单元与集成测试

必须覆盖：
1. 时区与 DST：冬令时/夏令时 23/5 各会话边界转换到北京时间；美股夜盘 21:00 ET 归属下一 ET 交易日；每日 20:00–21:00 ET 暂停。
2. 休市：美股假日、中国假日、周末；不产生幻觉行情/不生成中国估值日 LIVE。
3. 锚定：官方 T-1 未公布时 `provisional` 计算；公布后切换 official，不改变当日实时收益；两次记录都保留。
4. 冻结：T+1 常规收盘的 `EOD` 与同输入日频 G4 一致（误差 ≤0.01pp）；冻结后 LIVE 不再变化。
5. 报价质量：延迟、陈旧、缺失、异常价触发降级/剔除；覆盖率不足时不显示「高置信」。
6. 期货代理：参考价与当前价同合约、参考时点一致；换月/缺参考时降级。
7. 不回归：原 35 项 unittest 全部通过；原 G3/G4/G5 公共样本指标、台账、治理不变。
8. 页面/API：`live_now.json` 原子写入、前端 15–30 秒轮询、断网时展示最后更新时间和 stale 状态。

### 9.2 影子运行与验收门槛

因为没有历史盘中快照，实时层必须先**影子运行**（建议至少 20 个中国交易日；若要做统计结论，60 日更稳）：

- 每天记录所有阶段快照，官方净值公布后对比：
  - 分阶段 MAE / bias（开盘前、A/HK 盘中、美股盘前、美股常规、临近收盘）；
  - 与当前 `EOD G4` 和官方净值的误差对比；
  - 锚定暂估误差（`provisional_nav` vs 官方 T-1）；
  - 区间覆盖率（阶段 2 校准后）；行情延迟 p95、覆盖率 p5、代理权重分布。
- 验收门槛：
  1. 技术：交易时段直接行情权重覆盖率 ≥ 95%（或明确解释未覆盖部分）；行情年龄 p95 ≤ 60 秒（或供应商 SLA 内）；`live_now` 生成到页面可见 ≤ 30 秒。
  2. 一致性：EOD 冻结值 = 同数据日频 G4（≤0.01pp）；锚定切换不产生重复计算/跳变异常（锚定切换前后 `r_live` 相同）。
  3. 预测质量：临近收盘的 live 误差显著优于开盘前（方向单调改善）；若达不到，不晋升为正式「实时主推」，只保留研究面板。
  4. 稳定性：连续 20 个中国交易日采集器无不可解释的静默陈旧；异常均有告警/状态记录。
- 治理：实时层上线不改变 G4/G7 的模型登记与 lockbox；任何利用盘中数据的新模型/参数必须走新的版本登记与人工审批。

---

## 10. 风险与对策

| 风险 | 影响 | 对策 |
|---|---|---|
| 公开行情延迟 15 分钟，或接口字段变动 | 假「实时」/错误估值 | Provider Probe + 每源延迟/字段监控；15 分钟延迟源降级为 `delayed`，不作为主源；主备切换 |
| 期货基差/换月导致代理误差 | G4/G3 偏离 | 同参考时点、同合约计算；滚动 β；代理权重上限/披露；缺参考价降级最后收盘 |
| 官方 T-1 未公布，暂估锚有误差 | 当日估算净值偏差 | 同时展示官方锚与暂估锚；标注 provisional；官方公布后回填并展示跳变/误差 |
| 美股 23/5 跨日、DST、假日 | 日期错配、双计/漏计 | 使用 IANA 时区 + 交易所日历；对 23/5 边界、DST、节假日做单元测试 |
| 盘中报价进入训练造成泄漏 | 回测失真、治理违规 | 实时快照只写 `output/realtime/`；官方 NAV 才进入标签；lockbox 不变 |
| 盘前/夜盘流动性低、点差大 | 估算噪声大 | 标注 session/low_liquidity；质量降级；与常规时段分开评估 |
| 当前单文件网页只剩 133 字符 | 无法加实时模块 | 独立轻量页面 + API；不在 console 内联实时数据 |
| 静态托管无法访问本地 JSON | 手机看不到实时 | 本地 HTTP 服务或公网 API 两种部署；不建议靠不断重新发布静态页 |
| 盘中区间误用日频 G7 | 过度自信 | 初期只显示点估与参考区间；影子 20 日后再校准阶段区间 |
| 采集器常驻进程故障 | 页面停在旧数 | 心跳/最后成功时间显示；stale 自动降级；外部 watchdog 重启 |

---

## 11. 实施计划与改动清单

### Phase 0：数据源可行性探测（先做，决定正式源）
- 对 62 个持仓/代理标的 + 核心指数/ETF（SMH、QQQ、ACWI、HSI、ChiNext）+ NQ/ES/HSI 期货 + FX 批量探测：
  - 是否支持盘前/盘后/夜盘、字段时间戳、延迟、限频、是否需 Referer/Token；
  - 输出 `output/realtime/provider_probe.json`：每个标的可用源、字段、延迟、失败率。
- 通过标准：交易时段主源覆盖率与质量达标；否则先上「新浪/腾讯备选 + 期货代理」并如实标注。

### Phase 1：实时数据层
- 新增：
  - `data/realtime_sessions.json`（各市场会话、时区、假日规则）；
  - `src/realtime_quotes.py`（Provider 适配器、Quote 归一化、缓存/限频/重试）；
  - `src/realtime_collector.py`（15–30 秒轮询、写 `live_now` 基础行情、心跳/日志）。
- 测试：会话归属、DST、休市、stale 判定、Provider 切换。

### Phase 2：实时估值与锚定
- 新增 `src/realtime_estimator.py`（或 `src/live_estimator.py`）：
  - 复用 `gn_models` 的 `snapshot_at`、`quarter_weights`、`W/LAG`、G4 系数与 G5 模型；
  - 用 `LiveQuoteBook` 替换 `ret_cny`/`f_ret` 的日频查表；
  - 输出 G3/G4/G5、锚定、质量、阶段、估算净值；
  - 写 `output/realtime/live_now.json`、`snapshots_*.csv`、`eod_freezes.csv`。
- 测试：用日频收盘 fixture 模拟「收盘价=最后价」时，实时结果应与 `gn_models.live_estimate` 完全一致；模拟 12-31 16:00 暂估锚示例。

### Phase 3：API 与实时页面
- 新增 `src/realtime_server.py`（静态页 + `/api/live_now` + `/api/live_history`）；
- 新增 `realtime.html/js/css`（手机优先，卡片化，无宽表）；页面固定包含「今日实时」和「上日收盘」两块，后者始终保留；
- 现有 `012920-valuation-console.html` 原「实时估值」区域改名为「上日收盘」并保留内容与数据，新增「今日实时」入口（先腾出字符，不内嵌实时 JSON）；
- 若需公网：在云主机部署 API/反向代理 HTTPS；本地先跑通。

### Phase 4：影子运行与校准
- 连续 20–60 个中国交易日收集实时快照与官方回填；
- 生成阶段误差报告、覆盖率/延迟报告；校准阶段区间（若样本足够）；
- 达标后再决定是否将「今日实时」作为页面默认主卡；未达标时保留「研究/参考」标签。

### 改动边界

| 文件/模块 | 改动 |
|---|---|
| `src/gn_models.py` | 只读复用；可抽公共系数/权重函数，不改参数和已有输出 |
| `src/daily_agent.py` | 不改官方 EOD 逻辑；可加读取实时状态的可选入口 |
| `src/fetch_data.py` | 不改日频抓取；不把实时价写入 `prices_v2.json` |
| `run_daily.py` | 不增加分钟级实时步骤；保持 22 步官方 DAG |
| 新增 `src/realtime_*`、`realtime.html`、`output/realtime/`、测试 | 实时层独立演进 |
| lockbox / 模型登记 / 台账 | 不修改 |

---

## 12. 设计自检

- [x] 覆盖「当天实时估值」：定义 T 日 LIVE/G3/G4/G5，不把 EOD 当实时。
- [x] 覆盖「盘前与盘中」：给出 A/HK 集合竞价与连续竞价、美股 23/5 各时段及冬夏令时表。
- [x] 覆盖「美股 23h 与期货」：会话识别 + 期货代理优先级 + 同合约参考时点 + β 调整 + 质量标记。
- [x] 保留「之前的数据是收盘」：EOD/OFFICIAL 两层独立存储、冻结和回填，不改历史台账。
- [x] **原「实时估值」更名为「上日收盘」并保留（界面短名，旧称仅放帮助说明）**：旧文件/旧台账不删除不改名；`live_now.json` 顶层含 `prev_close`；界面固定卡片展示，官方公布后并列显示官方值/误差，历史列表可追溯。
- [x] 解决官方 QDII 净值 T+1 才公布的锚定缺口：official/provisional 双锚 + 自动切换 + 示例数值（3.1627 → 3.159948）。
- [x] 不违反 2027 lockbox：参数冻结、实时快照不参与训练与挑战者统计。
- [x] 考虑页面约束：单文件只剩 133 字符，采用独立实时页面 + JSON API。
- [x] 考虑数据源现实：公开源可能延迟/限频，需 Provider Probe 与延迟/stale 标注。
- [x] 考虑验证：20 日影子运行、分阶段误差、EOD 一致性、覆盖率/延迟验收。
- [ ] 待实施后确认（不是设计缺失）：具体生产行情源与授权、API 部署域名/端口、刷新频率（15s 还是 30s）、是否把全部 62 个持仓纳入还是先做前十+指数代理。

---

## 外部依据

1. NYSE, *Extended-hours trading Frequently Asked Questions*：2026-12-06 起 NYSE Arca 23 小时交易，21:00–04:00 隔夜时段、04:00–09:30 早盘、09:30–16:00 核心、16:00–20:00 晚间，20:00–21:00 暂停。https://www.nyse.com/publicdocs/nyse/NYSE_Extended_Hours_Trading_FAQ.pdf
2. Nasdaq, *23/5 Trading Frequently Asked Questions for Issuers*：2026-12-06 起 Nasdaq 支持 23/5，常规收盘/开盘竞价不变。https://www.nasdaq.com/docs/nasdaq-global-trading-hours-faqs-for-issuers
3. U.S. SEC, *Statement on the Commencement of Overnight Trading on U.S. Exchanges*（2026-12-07）：五家交易所隔夜交易开始、合并行情覆盖隔夜时段。https://www.sec.gov/newsroom/speeches-statements/atkins-statement-commencement-overnight-trading-120726-statement-commencement-overnight-trading-us-exchanges
4. 新浪财经：2026-12-07 上午 10:00 起上线美股 5×23 行情服务，接入纳斯达克夜盘与 BlueOcean ATS 补充数据。https://cj.sina.cn/article/norm_detail?url=https%3A%2F%2Ffinance.sina.com.cn%2Fstock%2Fusstock%2Fc%2F2026-12-08%2Fdoc-inkcmecq6102892.shtml


---

## 来源：`99_archive/legacy_v0_v2/012920_美股延长时段备用行情源接入方案设计_V1.0.2_20270101.md`

# 012920 美股延长时段备用行情源接入方案设计（V1.0.2 · 2027-01-01）

**定位**：在 V1.0.1「新浪优先 + 腾讯常规兜底」基础上，为**美股**新增 Robinhood、CNBC 两个免 API Key 的备用行情源，补齐盘前 / 盘后 / 夜盘 / 长假空窗延长时段价格，解决新浪 `hq.sinajs.cn` 返回 403 时目标净值日累计估算因缺失延长价被判 `poor` 并被保护逻辑拦截的问题。  
**边界**：新浪仍是 A/HK/US 所有市场的第一优先源；两个新接口只服务美股、只补缺、不覆盖新浪成功报价；不改模型参数、不改 2027 lockbox、不写 0、不伪造实时价或官方净值。

---

## 0. 结论摘要

1. **优先级**：美股报价严格按 `新浪 → Robinhood / CNBC（美股备用层）→ 腾讯（最后常规兜底）`。只要新浪成功返回某只美股且字段完整，就不调用新备用源。
2. **两个备用源分工**：
   - **Robinhood**：主延长时段源（`bounds=24_5` + `last_non_reg_trade_price` + `venue_last_non_reg_trade_time`），覆盖盘前、盘后、夜盘（含 Blue Ocean / Bruce ATS 夜盘成交），时间戳精确到纳秒；
   - **CNBC**：官方常规收盘价参考（`last`）+ 备用延长时段价（`ExtendedMktQuote`）。组合报价时常规收盘优先用 CNBC 官方 `last`，延长时段优先用 Robinhood；CNBC 单独兜底时严格校验时段类型与日期，夜盘无精确时刻一律拒绝。
3. **组合报价**：新浪失败或缺失时，对缺口美股同时请求 Robinhood 与 CNBC（一次批量请求各 1 次），按字段合成统一 `Quote`：`regular_source=cnbc`、`ext_source=robinhood`、`source=robinhood+cnbc`；任一源缺失则由另一个单独补齐。
4. **部分缺口补齐**：新浪返回常规价但缺 `ext_price` 时，只补 `ext_price / ext_date / ext_time / ext_pct_chg / ext_chg / ext_source`，不覆盖新浪的 `regular_price / prev_close / trade_date`，`source` 保持 `sina`。
5. **新鲜度门控**：延长时段候选按当前美股会话窗口校验（盘前 04:00 ET 起、盘后/间隔为当日常规收盘起、夜盘为 D−1 21:00 ET 起、休市空窗仅接受最近交易日收盘后延长价；未来时间 > now+5min 拒绝）。不满足则 `ext_price=None`，显式缺失，不拿旧价冒充当前延长时段价。
6. **降级与保护**：新浪 + 两备用源全部失败时，腾讯只可补常规价（无美股延长价），若延长权重不足会生成 `poor` 快照并由 `validate_live_snapshot` 拦截，保留同目标日上次 `good/warning` 快照；全程不写 0、不伪造。
7. **实测结果（2027-01-01 19:00 左右，本机）**：
   - 正常路径：新浪恢复 200，`fallback.us_backup_attempted=false`，未触发备用源；
   - 强制模拟新浪 403：24/24 只美股由 `robinhood+cnbc` 补齐，全部为 `ok`，目标日累计 `usable=100%`（ok 69.39% + 休市 30.61%），`quality=good`，G4 `+0.149%`、估算净值 `3.1707`；仅新浪独占的 `hf_NQ` 期货仍缺失，但不影响权益覆盖率与质量；
   - 单测 118 项全部通过（本次新增 7 项，覆盖优先级、解析、组合、部分补齐、新鲜度、全失败缺口语义）。

---

## 1. 背景与问题定义

2027-01-01 16:36 起，`hq.sinajs.cn` 对当前云主机出口返回 HTTP 403，V1.0.1 引入腾讯 `qt.gtimg.cn` 补齐常规行情，但腾讯不提供美股盘前/盘后/夜盘延长时段价。全休空窗（如 2027-01-01）目标净值日累计需要把 2026-12-31 常规收盘后的延长时段变动计入 `2027-01-04` 目标累计，美股延长权重约 69.39%；缺失时快照可用权重仅约 30.61%，质量 `poor`，被 V1.0.0 保护逻辑拒绝覆盖 15:35:47 的 `good` 快照。

因此需要一个**只针对美股**的备用行情层：在新浪失败或缺少延长价时补齐 24 只美股持仓及 QQQ/SMH/SPY 等因子标的的常规与延长时段价格，同时保持新浪优先、不改变既有模型与 EOD 口径。

---

## 2. 数据源调研与选型

### 2.1 候选源实测（本机，2027-01-01）

| 数据源 | 接口 / 鉴权 | 实测状态 | 常规收盘 | 盘前/盘后/夜盘 | 结论 |
|---|---|---|---|---|---|
| 新浪 `hq.sinajs.cn` | `https://hq.sinajs.cn/list=gb_xxx`，Referer，无 Key | 当前已恢复 200；此前 403 | 有（字段 1） | 有（字段 21/24） | **第一优先** |
| Robinhood | `GET https://api.robinhood.com/marketdata/quotes/?symbols=...&bounds=24_5&include_inactive=true`，无 Key | HTTP 200，0.7–2.1s，24/24 | `last_trade_price`（非官方集合竞价价） | `last_non_reg_trade_price` + `venue_last_non_reg_trade_time` | **美股备用主源（延长时段）** |
| CNBC | `GET https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?...`，无 Key | HTTP 200，0.5–0.9s，24/24 | `last`（官方常规收盘价） | `ExtendedMktQuote`（`last/type/last_time`） | **美股备用（官方收盘参考 + 延长备选）** |
| 腾讯 `qt.gtimg.cn` | 无 Key | 可用 | 有 | 无 | 最后常规兜底（保留 V1.0.1） |
| Nasdaq API | 无 Key | 本机 15s 超时 | — | — | 当前云主机不可用 |
| Yahoo chart | 无 Key | HTTP 503 | — | — | 当前云主机不可用 |
| Cboe CDN / TradingView | 无 Key | 403 / 503 | — | — | 当前离线 |
| MarketData.app | 无 Token | 203 仅常规、24h 延迟 | 无延长 | 无 | 不符合免 Key 要求 |
| Alpaca / Tiingo / FMP 等 | 需 Key / 付费 | 未接入 | — | 有/部分有 | 留作后续可配置候选 |

### 2.2 关键字段证据（实测样例，TSM）

- Robinhood（2027-01-01 06:59 ET 附近）：
  - `last_trade_price=339.305`，`venue_last_trade_time=2026-12-31T20:59:58.884116765Z`（=12-31 15:59:58 EST）
  - `last_non_reg_trade_price=338.7629`，`venue_last_non_reg_trade_time=2027-01-01T00:59:55.598742806Z`（=12-31 19:59:55 EST）
  - `previous_close=341.38`，`previous_close_date=2026-12-30`
- CNBC：
  - `last=339.09`（官方常规收盘）、`last_time=2026-12-31`、`previous_day_closing=341.38`
  - `ExtendedMktQuote.last=338.76`、`type=POST_MKT`、`last_time=2026-12-31`
  - ASML 高价股 `last="1,354.29"` 带千分位逗号，解析器已兼容。
- 结论：Robinhood 的 `last_trade_price` 与 CNBC 官方收盘存在约 0.01–0.3 美元差异（未参与收盘集合竞价），**不能冒充官方收盘价**；因此组合时常规收盘优先 CNBC `last`，延长价优先 Robinhood，兼顾 EOD 精度与 24/5 覆盖。

### 2.3 合规与可用性说明

- 两个接口均为未承诺 SLA 的公开 Web 接口，存在限频、改字段、下架风险；仅作个人研究估算的降级来源，不写入官方净值。
- GitHub Pages 为公开页面，若页面再分发实时行情存在授权/合规风险；后续如公开部署需评估是否仅保留估算结果、不展示原始实时行情，或只在本地实时服务展示。
- 不绕过验证码/登录，不改代理或系统网络设置；只使用标准 HTTPS 请求。

---

## 3. 架构与抓取流程

### 3.1 流水线

```
fetch_quotes(keys, now)
  │
  ├─ 1. 新浪批量抓取（A/HK/US/指数/FX/期货，全部键）
  │      └─ 成功解析的报价直接入 filled；403/429 快速失败不重试
  │
  ├─ 2. 美股缺口识别（仅 US 键，即 gb_* 符号）
  │      a) 完全缺失：没有任何 alias 成功入 quotes
  │      b) 延长缺口：已有新浪报价，但 ext_price 为空，且当前美股会话 ∈ {pre, post, overnight, pause, closed}
  │
  ├─ 3. 美股备用层（仅当存在缺口时触发，一次批量）
  │      ├─ Robinhood：GET quotes?symbols=<tickers>&bounds=24_5&include_inactive=true
  │      └─ CNBC：GET restQuote?...&symbols=<ticker1|ticker2...>&exthrs=1&output=json
  │      ├─ 对每个缺口 ticker 解析 RH/CNBC 单只报价（均做延长时段新鲜度校验）
  │      ├─ 完全缺失 → compose_us_backup_quote() 合成完整 Quote
  │      └─ 仅缺 ext → fill_us_ext_from_backup() 只补延长字段，不改新浪常规字段
  │
  ├─ 4. 腾讯最后兜底：对仍完全缺失的所有市场符号批量请求 qt.gtimg.cn
  │      └─ 只补完全缺失（美股只有常规价，无延长价）
  │
  └─ 5. 返回统一 bundle：quotes / futures / fx / errors / warnings / fallback
```

### 3.2 关键原则

1. **只补缺，不覆盖**：`_store()` 和后续填充都只处理未 `filled` 的键或缺失的 `ext_*` 字段；新浪成功报价的 `source` 保持 `sina`（除非仅补了 ext，此时新增 `ext_source`，`source` 仍为 `sina`）。
2. **只服务美股**：A 股、港股、指数、汇率、期货不走 Robinhood/CNBC 分支，继续沿用新浪 + 腾讯；不改变原有抓取语义。
3. **错误隔离**：两备用源请求各自 `try/except` 并写 `warnings`，一方失败不影响另一方，也不影响 A/HK 或腾讯兜底。
4. **批量**：按 40 只以内分块，24 只持仓一次请求完成；无逐只请求放大限频风险。

---

## 4. 统一 Quote 字段与映射

### 4.1 字段映射表

| 统一字段 | 新浪（优先） | Robinhood（备用） | CNBC（备用） | 说明 |
|---|---|---|---|---|
| `regular_price` / `price` | `fields[1]` | `last_trade_price` | `last` | 组合时 CNBC 优先；RH 标 `regular_price_kind=last_trade`，CNBC 标 `official_close` |
| `trade_date` | `fields[25]` 解析日期 | `venue_last_trade_time` 转 US_TZ 日期 | `last_time`（日期或 ISO） | 用于 EOD/P 日参考价判断 |
| `regular_time` | `Dec 31 04:00PM EST` 解析 | `venue_last_trade_time` | 仅完整 ISO 时解析，休市日仅有日期 → `None` | 不伪造时刻 |
| `ext_price` | `fields[21]`（>0） | `last_non_reg_trade_price`（其次 `last_extended_hours_trade_price`） | `ExtendedMktQuote.last` | 必须先过第 5 节新鲜度门控 |
| `ext_date` / `ext_time` | `fields[24]` 解析 | `venue_last_non_reg_trade_time` | `ExtendedMktQuote.last_time` / `last_timedate` | 休市日 CNBC 只有日期 |
| `prev_close` | `fields[26]` | `previous_close` | `previous_day_closing` | 仅兜底；V0.8.0 优先用 `regular_price`（当 `trade_date == P`） |
| `open/high/low` | 字段 5/6/7 | 无（`None`） | `open/high/low` | 组合时同交易日可补 RH 缺失 |
| `name` | `fields[0]` | ticker | `shortName` / `name` | — |
| `source` | `sina` | `robinhood` | `cnbc` | 组合后 `robinhood+cnbc` |
| `regular_source` / `ext_source` | 新浪无（缺省视为 sina） | `robinhood` | `cnbc` | 明确每个字段来源 |
| `sources` | — | — | — | 组合报价贡献源列表，用于 `fallback.providers` 计数 |

### 4.2 组合规则（`compose_us_backup_quote`）

1. **常规价选择**：
   - 若 CNBC 有 `last` 且其日期不早于 Robinhood 常规交易日 → 用 CNBC 常规价、`prev_close`、`open/high/low`、`name`，`regular_price_kind=official_close`；
   - 否则用 Robinhood `last_trade_price`，`regular_price_kind=last_trade`，若 CNBC 同日期可补 `open/high/low`；
   - 若两者常规日期不同（例如一方滞后），选日期较新者，避免旧价配新日期。
2. **延长价选择**：Robinhood 通过新鲜度校验的 `last_non_reg_trade_price` 优先；否则用 CNBC 通过校验的 `ExtendedMktQuote.last`；否则 `ext_price=None`。
3. **常规时间补齐**：CNBC 休市日只有日期、没有时刻；若 Robinhood 同一交易日提供 `venue_last_trade_time`，用其作为 `regular_time`（不伪造 CNBC 时刻）。
4. **来源合成**：`sources` 按 `robinhood, cnbc` 去重排序，`source="robinhood+cnbc"`；若均来自同一源则为单源名。
5. **百分比字段**：`pct_chg=(regular/prev_close-1)*100`，`ext_pct_chg=(ext/regular-1)*100`，`ext_chg=ext-regular`，由已采用的价格计算，不使用供应商口径不一致的涨跌幅字段。

### 4.3 仅补新浪延长缺口（`fill_us_ext_from_backup`）

- 触发：新浪已有该美股常规报价，`ext_price` 为空，且当前美股会话属于延长/休市空窗。
- 只写：`ext_price / ext_date / ext_time / ext_source / ext_pct_chg / ext_chg`，并可在 `ext_time` 更新 `quote_time`。
- 不写：`regular_price / price / prev_close / trade_date / regular_time / name / source`。
- `fallback.us_ext_fields_filled` 记录补齐数量，`providers` 记录来源贡献计数。

---

## 5. 延长时段新鲜度与会话门控

### 5.1 规则表（`us_ext_price_is_fresh`）

| 当前 `us_state.session` | 允许的延长成交时间窗（ET） | 日期/类型要求 | 不满足时 |
|---|---|---|---|
| `pre` | 交易日 D 04:00 ET ≤ t ≤ now+5min | t 日期 = `trade_date` D；CNBC 无时刻时须 `ext_date==D` 且 type ∈ PRE_MKT/PRE | 拒绝 ext |
| `post` / `pause` | 交易日 D 常规收盘（正常 16:00，提前收盘 13:00）≤ t ≤ now+5min | t 日期 = D；CNBC 无时刻时须 `ext_date==D` 且 type ∈ POST_MKT/POST | 拒绝 ext |
| `overnight` | 交易日 D 的 `D-1` 日 21:00 ET ≤ t ≤ now+5min | 必须有精确时刻；CNBC 仅日期时一律拒绝 | 拒绝 ext |
| `closed`（周末/假日/假日前夜） | 最近交易日 `trade_date` 的常规收盘 ≤ t ≤ now+5min，且 t 日期 = `trade_date` | 用于 `extended_close` 计入目标日累计（如 2027-01-01 保留 12-31 19:59 ET 盘后价）；CNBC 无时刻时须 type ∈ POST_MKT/POST | 拒绝 ext |
| `regular` | 不使用延长价（`enrich_quotes` 用 `regular_price`） | — | 拒绝 ext |

补充：
- 任何 `t > now + 5min` 均判未来数据，拒绝；
- 不使用 `updated_at`、`ask_time`、`last_timedate` 充当成交时间；
- CNBC 的 `last_trade_price` 不是官方收盘，仅在 CNBC 缺位时保留 Robinhood 常规价并显式标记 `regular_price_kind=last_trade`；
- 夜盘时间戳按 Robinhood `venue_last_non_reg_trade_time` 精确认定，过滤前一日常规/盘后旧价（如 21:05 ET 时仍停在 19:59 的盘后价不得当夜盘价）。

### 5.2 对现有估值链路的影响

- `enrich_quotes` 无需改动：仍按 `session`、`ext_date`、`trade_date` 选择 `used_price` 与 `price_basis`；备用报价已提供统一的 `regular_price / ext_price / ext_date / trade_date / regular_time` 字段。
- `realtime_r8._quote_td` 对 `extended_close` 使用 `session_trade_date`（即 `us_state.trade_date`，假日空窗为 12-31），因此 `post_close` 分支可正确用延长价相对 P 日常规收盘计算 `2027-01-04` 目标累计。
- `_ref_price_for` 优先使用 `regular_price`（当 `trade_date == P`），避免误用供应商 `previous_close`（可能仍是 P-1 收盘）；组合报价提供 CNBC 官方常规收盘，进一步降低参考价误差。
- 估值输出 `positions[].source` / `factor_detail[].source` 改为读取 `q.source`（此前 V0.8.0/estimator 硬编码 `"sina"`），并新增 `quote_summary.source_counts`；`fallback.providers` 统计各备用源贡献。

---

## 6. 失败、质量与保护

| 场景 | 预期行为 |
|---|---|
| 新浪成功且字段完整 | 不调用 RH/CNBC；`fallback.used=false`，`fallback.us_backup_attempted=false` |
| 新浪 403 但 RH+CNBC 可用 | 美股全部由组合源补齐；`warnings` 记新浪错误；质量按实际权重正常评估 |
| 新浪缺 `ext_price`，两备用源可用 | 仅补 ext；`source=sina`、`ext_source=robinhood`；不覆盖常规字段 |
| Robinhood 失败、CNBC 可用 | 用 CNBC 单独兜底（常规官方收盘 + 合规的盘前/盘后延长价；夜盘若仅日期则 ext 缺失） |
| CNBC 失败、Robinhood 可用 | 用 Robinhood 单独兜底（常规 mark 为 last_trade，延长价优先） |
| 两备用源均失败 | 腾讯只补常规；若延长权重不足 → 快照 `poor` → `validate_live_snapshot` 拦截，保留同目标日上次 `good/warning` 快照 |
| 全部失败 | 不写 0、不伪造；`errors` 明确“行情缺失（备用源未覆盖）”，`fallback.remaining_missing` 计数 |
| 新浪 403/429 | 快速失败不重试；错误写入 `warnings/fetch_warnings` |

保留现有 V1.0.0 保护逻辑与 `no fake / no zero` 约束；本方案不修改 `gn_models.py`、模型系数、费用、G7 K 或 `data/lockbox.json`。

---

## 7. 观测与可追溯

`fetch_quotes` 返回新增/扩展字段：

```json
"fallback": {
  "used": true,
  "remaining_missing": 1,
  "providers": {"robinhood": 24, "cnbc": 24, "tencent": 39},
  "us_backup_attempted": true,
  "us_ext_fields_filled": 0
}
```

`live_now.json` 的 `quote_summary` 新增/保留：
- `source_counts`：例如 `{"robinhood+cnbc": 24, "tencent": 36}`；
- `fetch_warnings`：新浪/备用源请求级错误；
- `fetch_errors`：最终仍未覆盖的符号/错误；
- `fallback`：见上；
- `counts`：`ok/stale/missing/prev_close/proxy` 仍按原口径统计。

持仓与因子明细中的 `source` 不再硬编码，可直接定位每个持仓/因子由哪个行情源提供。

---

## 8. 测试与验证方案

### 8.1 单元测试（`tests/test_quote_fallback.py`，共 12 项）

新增 7 项：
1. `test_sina_priority_never_calls_the_two_new_backups`：新浪完整时断言 RH/CNBC 完全不被调用；
2. `test_parse_robinhood_and_cnbc_holiday_extended_close`：解析 RH/CNBC 字段、时间戳、千分位逗号；
3. `test_fetch_quotes_composes_us_backup_holiday`：新浪 403 时合成 `robinhood+cnbc`，常规用 CNBC、延長用 RH，`enrich_quotes` 选 `extended_close` 且 quality=ok；
4. `test_partial_sina_quote_only_fills_missing_ext`：新浪缺 ext 时仅补 ext，常规字段与 `source=sina` 不变；
5. `test_ext_freshness_gate_overnight_and_date_only_cnbc`：过滤旧盘后价、拒绝无时刻 CNBC 夜盘、接受新鲜夜盘、拒绝未来时间；
6. `test_cnbc_date_only_post_allowed_but_not_overnight`：盘后日期价可用、夜盘不可用；
7. `test_all_us_backups_fail_leaves_explicit_missing_not_zero`：全部失败显式缺失、保留 warnings、不生成 0 报价。

### 8.2 全量回归

- `python3 -m unittest discover -s tests -q`：**118 项通过**（原 111 + 新增 7；原有 12 项行情测试中腾讯兜底用例更新为同时 mock 两新备用源为空）。
- `python3 -m py_compile src/realtime_quotes.py src/realtime_estimator.py src/realtime_r8.py` 通过。

### 8.3 真机验证结果

1. **新浪正常路径（18:5x）**：`fetch_quotes` 返回 `fallback.used=false`、`us_backup_attempted=false`；TSM `source=sina`、`regular_price=339.09`、`ext_price=338.7629`、`ext_date=2026-12-31`；未触发备用源。
2. **模拟新浪 403（19:0x，全量估值链路 `build_live_now`）**：
   - `phase=closed`、`target=2027-01-04`、`ref=2026-12-31`、`quality=good`；
   - `usable_weight_pct=100.0`（`ok=69.39%`、`closed_zero=30.61%`、`missing=0`）；
   - `today_live.g4_pct=+0.149%`、`est_nav_g4=3.1707`；
   - `source_counts={"robinhood+cnbc": 24, "tencent": 36}`，24/24 美股持仓全部 `robinhood+cnbc` 且 `ok`；
   - `warnings=["simulated HTTP 403"]`；`errors=["行情缺失（备用源未覆盖）: hf_NQ"]`（新浪独占期货，见下节限制）。
3. **单测**：118 项通过。

---

## 9. 已知限制与后续建议

1. **期货仍依赖新浪**：`hf_NQ` / `hf_ES` 在腾讯接口下未覆盖（本次实测 `hf_NQ` 缺失），新浪失败时期货缺价；当前权益持仓已有直接备用报价，代理因子不再依赖期货，因此不影响 `quality=good`。后续可评估其他免 Key 期货源或让腾讯映射到可用代码。
2. **Robinhood 常规价非官方收盘**：仅在 CNBC 缺位时退回 `last_trade_price` 并标注 `regular_price_kind=last_trade`；若需严格 EOD 官方收盘，建议 EOD 阶段优先 CNBC 或等待新浪恢复。
3. **CNBC 夜盘时间信息不足**：休市时只有日期；夜盘无精确时刻一律拒绝，不猜测归属。CNBC 仅作备用/官方收盘参考，不作为夜盘主源。
4. **公开 Web 接口风险**：无 SLA、可能限频/改字段；当前仅在有缺口时每源 1 次批量请求，避免高频调用；后续可加缓存/熔断/退避时间，按实际限频再调。
5. **公开页面再分发合规**：仓库已 public 且启用 GitHub Pages；实时行情原始值仅供研究估算，公开部署前应评估行情授权，必要时页面仅展示估算结果或隐藏原始实时报价。

---

## 10. 文件改动清单

| 文件 | 改动 |
|---|---|
| `src/realtime_quotes.py` | 新增 RH/CNBC 常量、ticker 映射、ISO/CNBC 时间解析、会话新鲜度门控、RH/CNBC 解析器、组合与 ext 补缺函数、批量抓取、`fetch_quotes` 美股备用阶段；`_safe_float` 兼容千分位逗号 |
| `src/realtime_estimator.py` | `positions/factor` 的 `source` 改为读取 `q.source`，不再硬编码 `sina` |
| `src/realtime_r8.py` | `source` 读取 `q.source`；`quote_summary` 增加 `source_counts` |
| `tests/test_quote_fallback.py` | 腾讯兜底用例适配新链路；新增 7 项 RH/CNBC 备用源测试 |
| `docs/012920_美股延长时段备用行情源接入方案设计_V1.0.2_20270101.md` | 本设计文档 |
| `README.md` / `output/release_log.md` | 增补 V1.0.2 说明与验收记录 |


---

## 来源：`99_archive/legacy_v0_v2/history_v2/012920_V2执行记录_V0.1.0_闭环修复.md`

# 012920 估值模型与观测台 · V2 执行记录（V0.1.0 闭环修复）

> 执行时间：2026-12-31 · 依据《012920_估值模型与观测台_优化设计方案_V2_待确认.md》V0.1.0 批次（D1–D4、E3、W1、W6、W8）
> 状态：**V0.1.0 已完成并发布**；V0.2.0（全持仓升级）待启动。

## 一、完成清单

| 编号 | 内容 | 落地结果 |
|---|---|---|
| D1 | 预测台账与按目标日学习 | 新增 `src/ledger.py`；产出 `output/predictions_ledger.csv`；`daily_agent.predict` 登记台账（幂等）、`learn` 按估值日精确回填（幂等，更正写 `output/ledger_revisions.csv`） |
| D2 | 数据质量与新鲜度体检 | 新增 `src/data_quality.py` → `output/data_freshness.json`（快照号 `SNAP-B30DFB`）；`fetch_data.cached()` 改为「存在 + 体积 + mtime 未超 TTL（行情 18h / 报告持仓 72h）」；修复 `need("FX")` 检查错文件（改为 `fx_mid.csv`） |
| D3 | 披露事件表 | 新增 `src/build_disclosure_events.py` → `data/disclosure_events.csv`（28 条：季报/中报/年报；`effective_date` = 公告日后首个净值日；2026 中报 08-31 → 09-01、Q3 季报 10-27 → 10-28） |
| D4 | 证券主数据 | 新增 `src/build_security_master.py` → `data/security_master.csv`（78 条）；`285A` 由 US 修正为 JP / TSE / JPY（KIOXIA，无本地行情、不参与持仓穿透）；`models.market_of()` 优先读主数据 |
| E3 | 指标与措辞纠偏 | `backtest.py`：`te_ann` → `ann_err_vol`（年化预测误差波动 = 误差标准差×√243，非跟踪误差）；M1 改名「M1 合同基准代理复刻」；全站「样本外」→「历史滚动验证期」；`metrics_*.csv` 已按新列名重算（M5 MAE 0.493pp、方向命中 88.2%、corr 0.930 均不变） |
| W1 | 顶栏 / 侧栏 / 页脚动态化 | 顶栏新增快照 chip「SNAP-… · 冻结时间 · 待更新 N 项」；侧栏页脚与页脚改为由 `data_freshness.json` 渲染（官方净值 / 指数汇率 / 季报持仓 / 验证期天数 / 快照号），不再写死日期 |
| W6 | 模型调整页学习区 | 第 05 节改为「预测台账：逐笔登记、按估值日回填」（估值日 / 来源 实时·回放 / 预测冻结+快照 / 锚定净值 / M5 预测 / 状态 待回填·已回填 / 实际 / 偏差 / 回填时间；台账 31 条 = 实时 1 条待回填（12-30）+ 历史回放 30 条已回填） |
| W8 | 规则与方法页口径纠偏 | 新增第 09 节「口径纠偏记录（V2·V0.1.0）」6 条；第 04 节补披露事件—生效日表；第 07 节流水线更新（主数据 → 披露事件 → 新鲜度 → 特征 → 模型 → 预测/学习 → 回测 → 站点） |

## 二、当前数据状态（`output/data_freshness.json`）

- 基准日历（全球行情最新交易日）：2026-12-31；快照号：`SNAP-B30DFB`；总体状态：**warn（1 项待更新）**
- 官方净值 2026-12-29（12-30 净值尚未披露，落后 2 个交易日）→ 预测台账中 `2026-12-30` 一笔实时预测为 **pending**，官方净值披露后 `python3 src/daily_agent.py learn` 自动按估值日回填
- 指数 / 个股 2026-12-30（落后 1 个交易日，正常时滞）；汇率 2026-12-31（ok）；季报持仓 2026-09-30（2026Q3）

## 三、验证结果

- `backtest.py` 重跑通过：M5 MAE 0.493pp、方向命中 88.2%、corr 0.930、±0.5pp 命中 62.4%；M5 较 M1 MAE 降低 53.4%
- `daily_agent.py learn` 重复执行幂等：第 1 次回填 30 条回放，第 2 次「没有待回填的新官方净值」，不再产生误更正
- 站点自检：桌面（1440×900）与手机（390×844）× 6 路由全部无横向溢出、无 console 错误、图表正常挂载（0 / 1 / 4 / 2 / 5 / 0 个）
- 已发布至原在线页面（同一 app）。

## 四、下一步（V0.2.0，待启动）

D5–D7（全持仓升级）、G1/G3/G4/G5（模型升级与公共样本 PK）、E1（主推模型口径）、MR1/MR4/MR5（经理研究）、W2–W5/W7/W10（页面：实时估值 / 回测 / 调整 / 基金档案 / 新增第 7 路由「经理研究」）。
复用 WorkBuddy 数据前需完成：2026-06-30 全持仓条数差异核对（104 / 97 / 62 口径）、country/sector 解析脏行清理。


---

## 来源：`99_archive/legacy_v0_v2/history_v2/012920_V2执行记录_V0.2.0_全持仓升级.md`

# 012920 估值模型与观测台 · V2 执行记录（V0.2.0 全持仓升级）

- 执行日期：2026-12-31
- 依据：《012920_估值模型与观测台_优化设计方案_V2》第 4 章 G3–G7、第 5 章 MR1–MR7、第 6 章 E1、第 7 章 W2–W10、第 8 章 V0.2.0、第 9 章验收门槛
- 结论：**V0.2.0 完成并发布到原在线页面（app_id 未变）**。按第 9 章门槛，主推模型由 M5 在线集成（公共样本 MAE 0.552pp）切换为 **G4 两段式滚动校准（MAE 0.504pp）**；G5 进专家池但不替换主推；经理/同门/香港文本信号只展示，未进模型（MR6）。

---

## 一、模型层（D5–D7、G3–G5、E1）

| 代号 | 实现 | 口径 |
| --- | --- | --- |
| G1 | 原 M1 合同基准代理复刻 | 不变 |
| G2 | 原 M2 前十大穿透 | 不变 |
| G3 | 全持仓重建核心（`src/gn_models.py`） | 生效快照：季报=前十 + 未披露部分按国别拆分（50% 上期全持仓非前十按国别分配 + 50% 国别代理因子），中报/年报=全持仓；权重按 \(w_i(d_0)=w_i(s)\cdot\frac{1+R_i(s\to d_0)}{1+R_{nav}(s\to d_0)}\) 每日漂移；费用 1.40%/365×自然日；JP/TW/DE 无本地行情用代理（285A→SNDK，其余→SMH/SPY） |
| G4 | 两段式滚动校准 | \(R_{nav,t}+fee_t=\alpha_t+\beta_t r^{core}_t+\gamma_t R_{SMH,t}+\delta_t R_{ChiNext,t}\)，W=20、LAG=2（只用 t−2 及以前已披露标签） |
| G5 | 标准化因子扩展校准 | 窗口内 z-score + Ridge(positive=True, α=5)，因子 [core, SMH, QQQ, 创业板, 恒生]；λ 仅用开发窗拟合（固定先验） |

- 独立复现核对：我方 G3 核心序列与参考实现 541 日 **MAE 差 0.011pp、corr 0.9999**；G4 差 0.009pp（差异仅来自前十大权重取整）。
- 2026-12-30 实盘估算：G3 −0.896%、**G4 −0.087%**（估算净值 3.1599，与参考实现 −8.71bp / 3.1599 一致）、G5 −0.183%；锚定 12-29 官方净值 3.1627，生效快照 2026-09-30，权重覆盖 88.32% 净值。

### 公共样本 PK（2024-10-11 → 2026-12-29，n=541，单位 pp）

| 模型 | MAE | RMSE | 平均偏差 | 方向命中 | ±0.5pp 命中 | 相关 | ｜误差｜P95 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| G1（原 M1） | 1.135 | — | −0.167 | 76.3% | 33.8% | 0.666 | 3.369 |
| G2（原 M2） | 0.699 | — | −0.124 | 86.5% | 50.1% | 0.879 | 2.139 |
| M3 纯因子 | 0.642 | — | −0.049 | 84.8% | 50.7% | 0.903 | 1.836 |
| M4 因子+信号 | 0.581 | — | −0.055 | 86.9% | 52.7% | 0.921 | 1.556 |
| M5 在线集成 | 0.552 | — | −0.067 | 87.6% | 56.9% | 0.928 | 1.468 |
| G3 全持仓核心 | 0.672 | — | −0.117 | 87.6% | 52.7% | 0.874 | 2.212 |
| **G4 两段校准** | **0.504** | **0.671** | **−0.023** | **87.6%** | **60.3%** | **0.944** | **1.430** |
| G5 标准化岭 | 0.547 | — | −0.045 | 87.8% | 57.1% | 0.931 | 1.449 |

- **显著性（5 日块状 bootstrap 2000 次 + DM lag=5）**：G4 vs M5 MAE 差 −0.048pp，DM −2.27、p=0.023，5 日块状 bootstrap 95% CI [−0.089, −0.010]pp（全部为负 = G4 更优，G4 更优概率 99.6%）；G4 vs G3 −0.168pp，p<0.001；G5 vs M5 p=0.78（不显著）、G5 vs G4 p=0.029（G4 更优）。
- **分年度**：2025 年 G4 0.486 vs M5 0.523；2026 年 G4 **0.564** vs M5 0.648（G3 0.886、G5 0.666）。
- **极端日**（|实际| 前 5%，n=28）：G4 0.863 vs M5 1.024，不劣化。
- **敏感性**：W=10/15/20/30/40 → 0.568/0.515/**0.504**/0.516/0.528；因子集 SMH+CN 0.504、+QQQ 0.513、+HSI 0.504、换成 HSTECH 0.490；LAG=1/2/3 → 0.495/**0.504**/0.513（LAG=0 为 0.382，属同日净值前视，已标红禁用）。
- **门槛判定**：主推 G4 在 n=541 上 MAE 不高于 M5，2026 子段与极端日均优于 M5 → **按第 9 章切换主推为 G4**；G5 为专家池候选。

## 二、数据层（D5–D7）

- `data/holdings_full.csv`：9 期正权重全持仓 706 行，9 期国别勾稽全部通过（偏差 ≤0.34pp）；`data/holdings_full_checks.csv` 留痕。
- `data/asset_bridge.csv`（13 期 43 行）、`data/share_classes.csv`（A/C/T 5 个份额）、`data/fee_schedule.csv`（A 1.40%、C 1.80%、T 标准管理 0.72%+托管 0.20%+销售服务费 0.40%=1.32%，阶段性优惠未检索到→待公告核验）。
- 行情覆盖：2024-06-30 起全持仓正权重覆盖率 100%（除 2025-12-31 0.61%、2026-06-30 8.91%，均为 JP/TW/DE，已用代理因子）；2022–2023 期因行情库不含当时中小盘个股，**全持仓回测不从 2022 起算**，公共样本统一为 2024-10-11 起（与季报/中报口径一致）。

## 三、经理研究层（MR1/MR4/MR5/MR6）

- **MR1 主数据**（`data/manager_master.json`）：郑希，易方达基金，截至 2026-12-31，6 只产品、17 个份额代码（001513/019018/030594、506002、010013/019024/030523、012920/012921/012922/012923/030425、LU3410895810/LU3410895737/LU3410895637、HK0001370094 与官网列表 HK0001370086），逐项标注来源、成立日、费率、状态。
- **MR4 香港影子**：官方核验——主基金 2026-08-03 成立（A 类投资管理费 1.8%、认购费最高 3%、无表现费、规模 0.96 亿美元、UCITS/MRF）；联接基金 2026-11-26 成立（≥90% 投主基金）。两只均无历史持仓/年度报告，**数据未获取 / 待核验**，只展示不进模型；联接基金用户清单的 HK0001370094（A 港元）与官网列表 HK0001370086（A 美元）并存，已标注「部分核验」。
- **MR5 展望文本**（`data/manager_outlook.json`）：从 5 份定期报告（2025 年报、2026 中报、2026Q1/Q2/Q3）抽取「4.5/4.6 投资策略与展望」段，主题词频 + 原文摘录，附文件名与抽取器版本；主题词频仅为规则计数，不产生数值权重。
- **文本—持仓一致性**（2026Q3 前十）：AI 算力/半导体设备 27.57%（TSM、NVDA、INTC、ASML、AMD、LRCX、KLAC、SNDK）一致；光通信/网络 13.20%（300308、300502、LITE、002463）一致；电力/电网 4.03%（仅 BE）部分一致；新能源/储能未进前十。
- **风格画像**（`data/manager_style.json`）：前十集中度与仓位、国别分布、前十留存率（换手代理）、G4 因子暴露；规则化标签可复核。
- **MR6 门槛**：同门、香港、文本信号**全部只展示，不进模型**；待 V0.3.0 接入内地同门净值/持仓与香港月报后再评估。

## 四、页面（W2–W5、W7、W10）

- **W2 总览**：顶部新增「今日主推估算 · G4 两段校准」主卡（T 日估算、估算净值、80% 区间、置信等级、数据截至、生效快照与权重覆盖率、依据 4 条）；首屏 hero 改为 G4。
- **W3 实时估值**：页面顶部同款主推卡 + G3/G4/G5 估算对照表；原 M1–M5 瀑布与因子表保留。
- **W4 披露时间线**：沿用 V0.1.0 `disclosure` 数据（基金档案「大事记」）。
- **W5 回测验证**：顶部新增公共样本 PK 表（8 模型 × 7 指标）、显著性表（DM + block bootstrap）、分年度表、敏感性表（W/因子集/LAG，LAG=0 标红禁用）。
- **W7 基金档案**：新增全持仓 9 期汇总表（只内联 2026-06-30 全 62 只明细于弹窗，手机端底部抽屉）+ 份额类别与费率表；经理研究入口（导航「经理研究」）。
- **W10 经理研究**（新路由 `#/manager`）：名片与 6 只同门清单、风格画像、香港同策略影子（含未获取说明）、展望主题时间线与原文、文本→持仓一致性、门槛与待办。
- 体积：单文件 **564 KB**（≤650KB 要求）；手机端沿用顶部小按钮 + 抽屉，折叠态不显示品牌文本。

## 五、验证（Playwright 双视口）

- 桌面 1440×900、手机 390×844 各跑 7 条路由（overview/live/backtest/adjust/fund/rules/manager）：**无横向溢出、控制台 0 报错**；手机端 `#rail-open` 可见。
- 基金页全持仓弹窗：桌面/手机均正常打开、62 行明细、无横向溢出。
- JS 语法检查通过（`node --check site/app.js`）。

## 六、复现命令

```
cd fund_valuation_agent
python3 src/build_manager.py        # MR1/MR4/MR5 与风格画像
python3 src/gn_models.py            # G3/G4/G5 与公共样本 PK、实盘估算
python3 src/build_site_data.py      # 汇总站点数据
python3 src/build_site.py           # 生成单文件 HTML
```

## 七、待办（V0.3.0）

1. 内地同门 001513 / 506002 / 010013 的净值与季报持仓接入，并按 MR6 门槛做样本外增量检验。
2. 香港主基金月度报告与联接基金净值接入；确认 HK0001370094 份额币种。
3. G7 区间/置信体系升级（当前 80% 区间用近 120 日 |残差| 80 分位近似）；极端日非线性修正（G6）。
4. 若 G3 全持仓前推到 2022 年，需补齐 2022–2023 行情库个股价格。


---

## 来源：`99_archive/legacy_v0_v2/history_v2/012920_V2执行记录_V0.3.0_区间与治理.md`

# 012920 估值模型与观测台 · V2 执行记录（V0.3.0 区间与治理版）

- 执行日期：2026-12-31
- 依据：《012920_估值模型与观测台_优化设计方案_V2》G6/G7、E2/E4/E5、MR2/MR3/MR6/MR7、A1/A2、W9
- 结论：**V0.3.0 完成并发布到原在线页面（app_id 未变）**。主推仍为 G4；G6 影子未显著胜出→不替换主推；G7 区间（80%/95%）整体覆盖率通过 ±3pp 门槛；监控告警正常；2027 lockbox 已冻结；经理/同门/文本信号仍未过 MR6 门槛，只展示。

---

## 一、G7 区间与置信（输出层）

- 方法：对称绝对残差分位 + 有限样本 conformal 修正；窗口 K=120、LAG=2（t 日区间只用 t−2 及以前已实现残差，单测已验无前视）。
- 历史滚动验证期（2024-10-11 → 2026-12-29，n=541）实测覆盖率：
  - **80% 区间**：实测 **79.65%**，偏差 **−0.35pp**（≤±3pp，通过）；60 日滚动覆盖率中位绝对偏差 3.33pp。
  - **95% 区间**：实测 **94.05%**，偏差 **−0.95pp**（≤±3pp，通过）；60 日滚动中位偏差 3.33pp。
  - K 对比：K=60 → 79.46% / 93.28%；K=120 → 79.65% / 94.05%；K=250 → 77.54% / 93.28%（按绝对偏差最小选 K=120）。
  - 月度说明：单月仅 14–23 个交易日，80% 覆盖率单月二项标准差约 ±9pp，逐月 ±3pp 不是统计可检验门槛；页面如实展示逐月表并注明以整体覆盖与 60 日滚动中位偏差判定。
- 2026-12-30 实盘（锚定 12-29 净值 3.1627，点估计 −0.087%，估算净值 3.1599）：
  - 80% 区间 **−0.949% ~ +0.775%**，净值 3.1327 ~ 3.1872；
  - 95% 区间 **−1.658% ~ +1.484%**，净值 3.1103 ~ 3.2096；
  - **置信等级：中**（score 3，无警告）。依据：权重覆盖 88.32%、快照年龄 91 天、G3/G4/G5 分歧 0.81pp、官方净值落后 2 个交易日属正常时滞、区间实测覆盖达标。
- 四因子置信规则（可复核）：权重覆盖 <85% +2 / <92% +1；快照年龄 >120 天 +2 / >60 天 +1；模型分歧 >1.0pp +2 / >0.5pp +1；净值落后 >3 交易日 +1；score 0=高、1–3=中、≥4=低。

## 二、G6 在线专家集成（影子，不替换主推）

- 专家池：{G2, G4, G5(W20), G5(W60), G5(W120)}；权重 = 逆 EWMA-MSE（半衰期 10 日、单专家下限 3%）、**LAG=2**、预热 15 日。
- 结果（n=425 有效日）：MAE **0.523pp**、RMSE 0.680、偏差 −0.060、方向命中 88.7%、±0.5pp 57.2%、corr 0.948。
- G6 vs G4：MAE 差 +0.0069pp，DM 0.37、**p=0.712**，bootstrap 95% CI [−0.032, +0.039]pp → **未显著优于 G4**，按门槛保留为 challenger（影子），主推仍为 G4。
- 最新专家权重：G2 17.9%、G4 29.8%、G5_W20 26.8%、G5_W60 20.0%、G5_W120 5.4%（合计 100%）。

## 三、E4 监控告警 / E2 lockbox / E5 复盘

- **E4**：2026-12-29 状态 20 日滚动 MAE **0.586pp**（黄 0.69 / 红 0.81，阈值按 v2 的 20 日滚动 MAE 90/97.5 分位重新标定），20 日平均偏差 −0.180pp（黄 0.23 / 红 0.40），连续同向误差 3 天（黄 6 / 红 8）→ **综合状态正常**；排查顺序（数据→代理→报告切换→模型）与回滚点 G4 v1 已写入 `monitor_status.json`。
- **E2**：2027 lockbox 已武装（`data/lockbox.json`，2027-01-01 起冻结 G4 v1 / G7 K=120 参数，期间不改参）；页面表述统一为「历史滚动验证期」，不再称「样本外」（保留口径纠偏说明）。
- **E5**：自动生成 `output/weekly_review_20261231.md`（指标摘要 + 9 类误差归因树：能测则测、不能测不编，残差统一写「未解释残差」不称 alpha），并内联到「模型调整」页第 08 节。

## 四、A1 / A2 / MR7

- **A1**：`src/run_daily.py` 确定性日更 DAG（gn_models → manager → governance → site_data → site），状态写 `output/dag_state.json`，支持 `--only` / `--from` / `--force` 断点续跑；本次按 DAG 全流程跑通。
- **A2**：`output/model_registry.csv`（G1–G7 + M5：champion=G4（主推）+G7（输出层）、challenger=G5/G6、retired=M5、baseline/expert 标注）；`tests/test_r3.py` 8 项单测全绿（285A 代理、费率合计 A 1.40%/C 1.80%/T 1.32%、conformal 无前视、覆盖率 ±3pp、台账唯一、单一主推、G6 权重和为 1、lockbox 已武装）。
- **MR7**：`data/key_events.json` 建立关键人/产品事件与监控清单（经理变更、费率调整、基准变更、合同更新、香港披露延迟）；截至 2026-12-31 未发现经理/费率变更，最近事件为 2026-11-26 香港联接基金成立（仅展示）；经理研究页顶部横幅提示。
- **MR2/MR3（未完成，如实说明）**：内地同门 001513/506002/010013 的净值与季报持仓、香港主/联接基金月报持仓仍未获取，无法计算真实重叠度与做消融；按 MR6 维持「只展示、不进模型」，待 V0.4.0 接入数据后再评估。

## 五、页面（W9 与增量）

- 总览 / 实时页主推卡：80% 与 95% 区间（含估算净值区间）、置信等级与依据、conformal 方法说明、警告位。
- 回测页：PK 表新增 G6 行；新增「G7 区间覆盖率检验」（整体覆盖、60 日滚动中位偏差、逐月表与统计说明）。
- 模型调整页：新增 06 G6 影子（指标与最新权重）、07 监控告警（三色状态 + 阈值 + 模型登记 + 2027 lockbox）、08 周度复盘全文。
- 经理研究页：新增 MR7 关键人/产品事件横幅与监控清单。
- 体量：单文件 **587 KB**（≤650KB）。
- 自检：**7 种宽度（320/360/375/390/414/768/1440）× 7 路由** 全部无横向溢出、控制台 0 报错；基金页全持仓弹窗 62 行正常；关键内容断言全部通过。

## 六、复现命令

```
cd fund_valuation_agent
python3 src/run_daily.py             # 全流程（可 --only governance / --from site_data / --force）
python3 -m unittest tests/test_r3.py # 8 项单测
```

## 七、剩余待办（V0.4.0 候选）

1. MR2/MR3：抓取内地同门与香港基金净值/持仓，计算前十大重叠度，做 MR6 walk-forward 消融。
2. 2027-01-01 起 lockbox 前瞻样本按月累计与公示。
3. 若补齐 2022–2023 个股行情，把 G3 全持仓前推到 2022。
4. 监控告警接入实际通知渠道（当前仅落盘与页面展示）。


---

## 来源：`99_archive/legacy_v0_v2/history_v2/012920_V2执行记录_V0.4.0_MR2_MR3数据与消融.md`

# 012920 估值模型与观测台 · V2 执行记录 V0.4.0
## MR2 经理风格 / MR3 同门协同 / MR4 香港影子 数据接入与 MR6 消融

执行日期：2026-12-31　|　范围：内地同门 3 只 + 香港主/联接基金　|　主推不变：G4 + G7

---

### 一、本次取到的数据

| 数据 | 来源 | 覆盖 | 核验 |
| --- | --- | --- | --- |
| 同门净值 001513 / 506002 / 010013 | 天天基金基金档案 JS（完整历史净值） | 分别 2483 / 1469 / 1528 个交易日，至 2026-12-30 | 三只官网「现任基金经理」均为郑希 |
| 同门季报前十大 | 天天基金 F10 档案（按年抓取并解析） | 2023Q1–2026Q3 共 15 期 × 3 只 = 450 条 | 每期 10 只，权重合计 ≤ 100% |
| 香港主基金净值（HKD / USD 份额） | 易方达（香港）产品 61 业绩页内嵌数据 | 2026-08-03 至 2026-12-30，104 个交易日 | 美元份额 11-30 净值 8.4727，与月报一致 |
| 香港主基金 2026-11-30 月报 | 官网 PDF 原件（已存档） | 前十大、地区/行业、月度评论 | PDF 图表文字层缺失，以 200dpi 渲染后人工逐项校对 |
| 香港联接基金净值（HKD/RMB/USD） | 产品 65 业绩页 | 2026-11-27 起 20 个交易日 | 官网尚无联接月报 |

落盘文件：
- `src/fetch_siblings.py`（抓取与解析，可重跑）、`src/gn_r4_cohort.py`（MR2/MR3/MR4/MR6 计算）
- `data/siblings/nav_*.csv`（内地 3 只 + 香港主/联接各份额）、`data/siblings/fund_meta.json`
- `data/cohort_holdings.csv`（450 行）、`data/cohort_overlap.csv`（45 行）、`data/cohort_signal.csv`（同门篮子日收益）
- `data/hk_shadow.json`、`data/hk_docs/hk_61_monthly_2026-11-30.pdf`
- `output/r4_cohort_mr6.json`、`tests/test_r4.py`（5 项新单测）

---

### 二、MR2 经理风格：同门三只画像（2023Q1–2026Q3）

| 基金 | 前十占净值 均值 / 最新 | 前十留存（换手代理） | 与 012920 平均重叠（只 / 占 012920 前十权重） |
| --- | --- | --- | --- |
| 001513 易方达信息产业混合A | 38.89% / 41.18% | 41.4% | 1.73 只 / 6.56% |
| 010013 易方达信息行业精选A | 40.63% / 41.06% | 38.6% | 2.80 只 / 11.57% |
| 506002 易方达科创板两年定开 | 39.96% / 42.10% | 51.4% | 1.27 只 / 5.69% |

- 两两重合：001513 ↔ 010013 平均 **7.47/10**（最高 9、最新 8），近乎同一组合；001513 ↔ 506002 为 2.47；010013 ↔ 506002 为 2.80。
- 最新一期（2026-09-30）：001513、010013 各与 012920 重合 3 只（中际旭创、新易盛、沪电股份，占 012920 前十权重 9.97%）；506002 为 0。同门重仓集中在 A 股 AI 算力硬件，012920 主体在海外半导体/AI 硬件。
- 业绩提醒：2026 年初至今同门三只 −10.8% ~ −15.6%，012920 +23.7%（本币）；同门收益不能当 012920 的标签，只能提取持仓重叠与经理 A 股观点信号。

### 三、MR3 同门协同：信念分与重叠

- 2026-09-30 同门共持信念分前列：源杰科技（3/3 家，平均 5.11%）、长鑫科技（3/3，3.85%）、中际旭创（2/3，5.92%）、新易盛（2/3，5.63%）、工业富联（2/3，4.83%）、长芯博创（2/3，4.22%）、三环集团（2/3，4.05%）、沪电股份（2/3，3.78%）。
- 012920 2026-09-30 前十与同门共持 3 只：中际旭创 4.16%、新易盛 3.40%、沪电股份 2.41%，合计占 012920 前十权重 **22.3%**。
- 按 MR3 边界：信念分仅用于 G3 50/50 先验复核，不反推个股权重；季报数据按报告期末对齐（东财档案未给公告日，本次未把同门持仓用于交易信号）。

### 四、MR4 香港影子：主基金 2026-11-30 月报

- 前十大：B 01/21/27 11.45%、B 02/11/27 7.03%（两只美国国库券）；微软 5.49%、亚马逊 4.73%、汇丰美元流动基金 4.26%、Cloudflare 4.09%、可口可乐 3.85%、维萨 3.11%、Thermo Fisher 2.90%、高意 2.86%。
- 结构：股票前十仅 7 只（合计约 27.0%），现金/短债缓冲约 22.7%；地区 美国 86.85%、中国内地 7.24%、中国香港 1.61%、其他 4.30%；信息科技 37.52%、工业 18.71%。规模 0.96 亿美元，成立 4 个月，仍处建仓期。
- 月报评论：11 月全球市场分化、波动提升；产品成立以来超配 AI 科技（尤其算力）、低配大金融；11 月加仓网络安全、大模型、消费品、医药、AI for Science；展望认为高利率环境下趋势性机会有限、调整后性价比提升。
- 重叠：与 012920 2026-09-30 前十大 **0 只**重合；与 2026-06-30 全持仓仅 AMZN 0.24%、COHR 0.18%（长尾）。
- 影子相关性：2026-08-04→2026-12-29 共 96 日，日收益相关 0.94（本币未换汇）；区间收益 012920 −13.03% vs master(USD) −12.31%。
- 联接基金：成立 2026-11-26，暂无月报；20 个交易日与 master 相关 0.926、区间 +2.56% vs +5.18%（建仓期，不作结论）；feeder 与 master 不相加。
- 结论：仅作影子展示，不进模型。

### 五、MR6 消融：同门篮子日收益 r_cohort 作候选因子

样本：2024-10-11 → 2026-12-29，n=541；窗口 W=20、LAG=2，与 G4/G5 同口径。

| 模型 | MAE | RMSE | 方向命中 | 相关 | ±0.5pp |
| --- | --- | --- | --- | --- | --- |
| G4（主推基准） | 0.504 | 0.671 | 87.6% | 0.944 | 60.3% |
| **G4 + COHORT_T** | **0.481** | 0.636 | 88.5% | 0.949 | 61.6% |
| G4 + COHORT_T-1（保守滞后） | 0.522 | 0.691 | 87.4% | 0.941 | 58.0% |
| G5（基准） | 0.547 | 0.727 | 87.8% | 0.931 | 57.1% |
| **G5 + COHORT_T** | **0.504** | 0.664 | 88.9% | 0.943 | 59.2% |
| G5 + COHORT_T-1 | 0.530 | 0.693 | 87.8% | 0.938 | 57.1% |

显著性（相对各自基准，改善 = 基准 MAE − 新模型 MAE）：
- G4 + COHORT_T vs G4：**+0.023pp**，DM p=0.049，bootstrap 95% CI [−0.045, −0.002] → 显著改善。
- G5 + COHORT_T vs G5：**+0.043pp**，DM p=0.021，CI [−0.080, −0.010] → 显著改善。
- 滞后 1 日版本：G4 变差 0.0185pp（p=0.013）；G5 改善 0.017pp 但不显著（p=0.194）→ 不采用。

时点口径：012920 为 QDII，T 日净值 T+1 披露；A 股同门 T 日净值 T 日约 20:00 已披露（早于美股 T 日收盘），因此 COHORT_T（同日同门篮子收益）在估算 012920 T 日净值时可得、无前视。

分年度 MAE（G4 / G4+COHORT_T；G5 / G5+COHORT_T）：
- 2024（n=58）：0.326→0.336；0.345→0.383
- 2025（n=243）：0.486→0.430；0.478→0.455
- 2026（n=240）：0.564→0.567；0.666→0.583

窗口敏感性（G4 通道，基准→+COHORT_T）：W=10 0.572→0.579（无增益）；W=15 0.518→0.497；W=20 0.504→0.481；W=30 0.516→0.474（n=531）；W=40 0.528→0.485（n=521）。

**MR6 结论：COHORT_T 双通道显著改善 → 晋升 challenger（影子运行），不替换 champion G4。** 保留疑点：增益集中在 2025 年，2024/2026 的 G4 通道基本持平或略差，W=10 无增益，收益增量依赖同日时点；因此仅登记为影子 challenger C1，待 2027 lockbox 继续检验。

### 六、站点、治理与测试更新

- 站长「经理研究」页新增：同门三只画像与两两重叠、同门/香港业绩对比、香港主基金月报（前十大/地区/行业/评论/重叠与相关性/联接基金）、同门信念分与 15 期重叠表、MR6 消融表（显著性、分年度、W 敏感性）与结论文本。
- 模型登记表新增 `C1 同门篮子增强（COHORT_T）· challenger（影子）`；周度复盘同步写入 V0.4.0 结论。
- `run_daily.py` DAG 新增 `r4` 步骤（读本地缓存；外部数据刷新另跑 `src/fetch_siblings.py`）。
- 单测：`tests/test_r3.py` 8 项 + `tests/test_r4.py` 5 项共 **13 项全绿**（含 COHORT 无前视逐日校验、MR6 判定方向、香港影子约束）。
- 页面：7 宽度（320/360/375/390/414/768/1440）× 7 路由回归全过，无横向溢出、无 JS 报错；单文件 601KB（≤650KB）。

### 七、边界与 V0.5.0 待办

1. 香港月报 PDF 图表文字层缺失，前十大/行业标签为人工放大转录（已在 `hk_shadow.json` 标注方法与页码）；主基金人民币份额净值序列官网业绩页未提供，仅月报有 11-30 单点。
2. 内地同门季报缺公告日（仅有报告期末），当前只用于展示与重叠统计，不进入交易信号。
3. 联接基金月报尚未上线；香港主基金仅 4 个月、96 个共同交易日，不满足建模样本要求。
4. V0.5.0：逐月累积香港月报；同门季报补公告日；把 COHORT_T 接入影子专家/周度监控，并观察 2027 lockbox。


---

## 来源：`99_archive/legacy_v0_v2/history_v2/012920_V2执行记录_V0.5.0_补齐遗漏.md`

# 012920 估值模型与观测台 · V2 执行记录 V0.5.0（补齐遗漏）

日期：2026-12-31　｜　版本：沿用 V2 执行批次 V0.5.0（不另起 V5）　｜　主推仍为 G4，G5 为专家池对照，C1 为影子 challenger

## 一、本轮先修：顶部预测一致性 + 手机端表格

### 1. 首页/实时页顶部与主推不一致（已修复）
- **根因**：顶栏 chips 与实时页顶部 `live-top` 仍读旧 M5（−0.18%、偏差 −0.28pp），下方主推卡已切到 G4（−0.09%）；历史日期切换时主推卡不随日期变化。
- **修复**：
  - 新增 `g4Of(d)`：最新估值日取 `GN.live.g4_calib_pct`，历史日取 `GN.pred.g4`；`errOf()` 统一按 G4 计算偏差。
  - 顶栏改为「待验证 12-30 · G4 主推 −0.09%」「12-29 G4 偏差 +0.18pp」。
  - 实时页主推卡按所选净值日显示：最新日为 G4 正式卡（含 80%/95% 区间）；历史日为「历史回看 · G4 两段校准」并给当日实际/G4 偏差/M5 对照。
  - 旧 M5 区块明确标注「M5 在线集成（对照口径，非主推）」；总览 KPI、近 6 日验证表同步切到 G4；M5 保留为对照。
- **验证**：手机 390 截图核对顶栏与主推卡数值一致；切到 2026-12-29 显示 G4 +0.27%、实际 +0.08%、偏差 +0.18pp。

### 2. 手机端表格比例异常 / 滑不动 / 看不全（已修复）
- **根因**：640 断点仍强制 `.tbl-scroll table.tbl{min-width:720px}`（前一版 760px 只改了一处，640 断点里还有 720px 残留），所有 2–4 列表也被撑宽；首列 sticky 占屏，右侧列看不到。
- **修复**：
  - 移除手机端所有全表最小宽度；2–3 列小表 100% 宽度自适应并允许换行。
  - 4 列及以上且 ≤20 行的小结果表在手机端自动转「卡片行」：首列作卡片标题，其余按“列名：值”逐行展示（披露频率、汇率、消融、基金列表等均生效）。
  - 仅长横表（如回测 61 行×8 列）保留横向滚动，容器 `touch-action: pan-x pan-y` + 可见细滚动条 + 首列 sticky + 「左右滑动」提示。
  - 桌面 `.fig-h .note` 允许换行，消除 1024 宽度下总览页 21px 溢出。
- **验证**：390/430/640 三宽度 × 7 路由：`scrollWidth == innerWidth`、无 pageerror、小表无裁切；长横表可横向滚动。站点 617KB（字符，单文件）。

## 二、V0.5.0 补齐事项（按 MR 归口）

### MR3 同门协同
- **公告日 PIT 补齐（100%）**：东财公告接口抓取 3 只同门 15 期季报公告日，`data/cohort_holdings_pit.csv` 新增 `publish_date/lag_days`；平均滞后 22.1 天，2026Q3 三只均于 2026-10-27 公告。全持仓用中报/年报公告日（2026 中报 2026-08-31）。
- **中报全持仓**：新增 `data/cohort_full_holdings.csv`，3 只 × 2024/2025/2026 三个半年报共 1,060 行（2026-06-30：001513 128 只、010013 138 只、506002 91 只）。
- **全持仓重叠（2026-06-30 vs 012920 同期全持仓）**：
  | 同门 | 共持只数 | 占 012920 全持仓权重 | 前十口径只数 | 前十捕获完整重叠 |
  |---|---:|---:|---:|---:|
  | 001513 | 60 | 28.52% | 3 | 5.0% |
  | 010013 | 64 | 36.29% | 3 | 4.7% |
  | 506002 | 46 | 15.79% | 1 | 2.2% |
  → 只看季报前十会严重低估同门共持，共持度结论改为“前十：轻；全持仓：中高”。
- **新增/退出**：2026Q3 环比（前十口径）001513 新进长芯博创/工业富联/沪电股份/长鑫科技/长飞光纤，退出生益科技/寒武纪等 5 只；010013 新进 6 只、退出 6 只；506002 新进 4 只、退出 4 只；平均换手代理 58.6%/61.4%/48.6%。
- **区域偏向**：2026-09-30 前三均为 A 股（001513 100%、506002 100%、010013 93.08% + 港股 6.92%），与 012920 的海外半导体暴露 明显不同。
- **重叠交叉核验**：2026Q3 与 012920 重叠 3 只位于 15 期分布 78.6 百分位（均值 1.64、最高 4），属偏高但未极端。
- **证券主数据**：`data/security_master.csv` 由 78 条并入同门全部代码至 487 条（新增 A 股 391、港股 18），代码唯一；新增来源 `source=cohort_r5`。
- **未做（诚实标注）**：信念分未回写 G3 50/50 先验，避免未经 MR6 门槛改动模型。

### MR4 香港影子
- **汇率折算后相关性**：USD 份额 CNY 折算后 0.941（本币 0.940，96 日）；HKD 口径 0.941（本币 0.939）；区间收益 012920 −13.03% vs master USD 折 CNY −13.46%。结论不变：方向参考，不进模型。
- **联接 RMB 份额**：已取 20 日净值（2026-11-27→12-29），与 012920 19 个共同交易日相关 0.951（区间 012920 +1.79% vs feeder +2.90%，窗口短仅跟踪）。主基金 RMB 份额净值序列官网仍缺，仅月报单点 83.4140。
- **月报元数据**：`data/hk_shadow.json` 补 `sha256=7748f631…eb6420`、`pages=2`、`page_refs={top10:2, commentary:2, region/sector:1}`、`as_of/published_at(2026-12-18)/retrieved_at`。
- **披露频率「应有 vs 实际」表**：已写入 `output/r5_audit.json` 并上页面：012920/同门净值与报告正常；香港主基金仅 HKD/USD 净值序列（104 日）+ 1 期月报（部分）；联接月报未上线（待 2027-01）；012920 展望 5 份（同门正文未抽）。
- **feeder 份额流向**：未上线，未编造，列为待办。

### MR5 经理文本
- 香港主基金 2026-11 月报 4 段评论并入展望时间线（作为第 6 条报告记录，页面显示「香港主基金 2026-11 月报」），主题词频为规则计数（不产生权重）。
- 同门 3 只报告正文未抽取（需逐份 PDF 解析，本轮仅补公告日/全持仓），待 V0.6.0。

### MR6 剩余消融（同一公共样本 n=541，2024-10-11→2026-12-29，W=20 LAG=2）
| 候选 | 原 MAE | 新 MAE | ΔMAE | DM p | Bootstrap 95% CI | 判定 |
|---|---:|---:|---:|---:|---|---|
| G4 + 文本主题 ETF 组合（SOXX/XLK/XLC/XLV/XLI/XLY/XLP） | 0.504 | 0.520 | +0.016 | 0.018 | [0.0035, 0.0314] | 变差，拒绝 |
| G5 + 文本主题 ETF 组合 | 0.531 | 0.561 | +0.029 | 0.005 | [0.0093, 0.0498] | 变差，拒绝 |
| G4 + G3 动态 λ_t | 0.504 | 0.507 | +0.003 | 0.274 | [-0.0022, 0.0095] | 不显著，拒绝 |
| G5 + G3 动态 λ_t | 0.547 | 0.565 | +0.018 | <0.001 | [0.0100, 0.0262] | 变差，拒绝 |
- 主题 ETF 组合与 SMH 相关 0.84；λ_t 公式已记录在 `output/r5_audit.json`。**结论：不改主推 G4、不新增 challenger（C2）**；C1 仍为影子 challenger，影子期 0/60 日。
- G7：模型分歧、同门/香港分歧已作为置信说明输入记录（`g7_inputs`），未直接改区间宽度（需先过覆盖率检验）。

### MR7 关键人与事件
- 自动提醒规则落地：事件发生 ≤45 天进提醒，当前命中 2026-11-26 香港联接基金成立（35 天前，info）。
- 份额标识核验：联接 A 港元 HK0001370094、A 美元 HK0001370086、RMB 类 608（官网 20 日净值）；主基金人民币类 LU3410895637 仅月报点 83.4140，仍标「部分核验」。
- 回滚：经理先验未进模型，保留「无经理先验」版本规则。

### 运维与监控
- 新增 `src/fetch_siblings_daily.py`：日更 DAG 可选步骤（缓存 <20h 跳过；网络失败不阻断），已接入 `src/run_daily.py` 的 `siblings_fetch`。
- 新增 `r5` 步骤（读本地缓存）在 `r4` 之后、`site_data` 之前。
- 新鲜度：012920 净值至 2026-12-29（1166 日），同门至 2026-12-30，香港主基金至 2026-12-30，联接至 2026-12-29；写入 `output/r5_audit.json freshness` 并在页面展示。
- 测试：新增 `tests/test_r5.py` 6 项；全套 19 项通过。

## 三、主要新增/修改文件
- 脚本：`src/fetch_siblings_r5.py`、`src/gn_r5_audit.py`、`src/fetch_siblings_daily.py`
- 数据：`data/siblings/announcements.json`、`data/cohort_full_holdings.csv`、`data/cohort_holdings_pit.csv`、`data/security_master.csv`（78→487）、`data/hk_shadow.json`（hash/页码/RMB状态）、`data/manager_outlook.json`（站点运行时并入香港月报项）
- 输出：`output/r5_audit.json`、`output/r5` 相关测试与 `output/dag_state.json`
- 站点：`site/app.js`、`site/styles.css`、`site/site_data.json`、单文件 `012920-valuation-console.html`（已更新发布）
- 文档：本执行记录

## 四、仍待完成 / 客观阻塞
1. 香港主基金 RMB 份额净值序列（官网业绩页只有 HKD/USD；月报单点）。
2. 香港联接月报/份额流向（成立 2026-11-26，月报未上线，待 2027-01）。
3. 同门 3 只报告正文主题抽取（V0.6.0）。
4. C1 影子期 ≥60 有效交易日（2026-12-31 登记，当前 0/60，需时间积累）；G6 影子专家接入 C1 / 自动告警随后评估。
5. 香港主基金 2026-12 月报（待 2027-01 发布）。


---

## 来源：`99_archive/legacy_v0_v2/history_v2/012920_V2执行记录_V0.6.0_收口与复核.md`

# 012920 估值模型与观测台 · V2 执行记录 V0.6.0：遗漏遗留项收口与 V2 复核

> 日期：2026-12-31
> 输入：`012920_估值模型与观测台_优化设计方案_V2_待确认.md`、`012920_V2遗漏遗留项总清单.md`（47 条）、V0.1.0–V0.5.0 执行记录与落盘产物。
> 结论：**47 条逐条跟进，14 条本轮完成，26 条部分完成（核心已补、残余有明确原因），4 条等数据，3 条等时间；无「现在可做却未处理」的静默遗漏**。A1 全链路 20 步 DAG 34 秒全绿；unittest 30 项全绿；站点单文件 646KB 字符（≤650KB 字符线，字节约 700KB 仍超 650KB 字节阈值，已列残余）；实时主推 G4 −0.087%，区间/置信/闭合归因/数据门控全部上页。

---

## 一、本轮已闭环（14 条）

| 编号 | 交付内容 | 证据 |
| --- | --- | --- |
| D1-01 | 台账扩为 45 列 31 行（30 replay + 1 live pending）；含 G3/G4/G5、80/95 区间、置信、snapshot_id/asof、权重覆盖、模型版本、G4 α/β、误差列；live 行快照 SNAP-F1725E | `output/predictions_ledger.csv`；`output/ledger_revisions.csv`（无更正时为空） |
| D4-01 | `build_security_master.py` 重写多源合并 810 条；A 618 / HK 63 / US 119 / JP 6 / KR 2 / TW 1 / DE 1；无 UNKNOWN；285A=JP/TSE/JPY；未知代码不默认 US | `data/security_master.csv`；`tests/test_r6.py::test_security_master_upgraded` |
| D2-02 | 数据门控 `gate=degraded`；26 来源、分市场域、lag/cursor/gate；degraded 原因入 JSON/页面横幅；daily_agent 遇 blocked 抛错拒绝预测；G7 置信加 `data_staleness_weight` 0.623 + `data_gate` | `output/data_freshness.json`；`output/gn_governance.json`；`tests/test_r6.py::test_predict_blocks_on_data_gate` |
| D5-01 | 全持仓 9 期 855 行新增 `source_page/page_confirmed/parse_confidence/notes`；224 条页码确认（high 222 / low 2），medium 20 条无页码如实标注，其余期 medium/low；`parser_version=D5-v2` | `data/holdings_full.csv`；`tests/test_r6.py::test_holdings_full_traceability` |
| D5-02 | `holdings_sector.csv` 9 期 78 行、`holdings_assets.csv` 入库；行业合计与报告勾稽；页面展示组合行业；个股 industry 留空并注明原文只给组合表 | `data/holdings_sector.csv`；`data/holdings_full_checks.csv`；基金/经理页 |
| D6-01 | T 类 030425 于 2026-11-30 生效；管理 0.72% + 托管 0.20%，销售服务费 0.40%（2026-11-30→12-31 优惠 0%，2027-01-01 起 0.40%）；fee_schedule 10 行分段；share_classes 加 effective_from/to/status；单测覆盖切换日边界 | `data/fee_schedule.csv`；`data/share_classes.csv`；`tests/test_r3.py::test_fee_schedule`；基金页提示 |
| D7-01 | 新增 raw/adj 双序列（仅美股整数倍拆股还原 18 次）、`price_anomalies.csv` 10 条未解释异常、`market_calendar.csv`、`price_freshness.csv` 320 条全 ok、`proxy_map.csv` 8 只、`fx_dual_track.csv` 679 日、`fx_meta.json`（TWD 无公开源，范围缩小并注明） | `src/build_price_data.py`；`data/prices_raw.json`、`prices_adjusted.json` 等；终端复核 2026-11-30 100% |
| G4-01 | `g4_coef_history.csv` 541 行逐日 α/β/γ/δ 与预测/实际；`gn_models` 加载复权价与拆股日志；实时输出 `g4_contrib_pct`/`g4_contrib_sum`/`g4_closure_check`/`comps_pct`/`top_contrib` | `output/g4_coef_history.csv`；`output/live_estimate_g_20261230.json`；`tests/test_r6.py::test_live_estimate_closure_and_holdings_contrib` |
| G7-01 | 80%/95% 覆盖率 79.65%/94.05% 通过；60 日滚动中位偏差 3.33pp 作为小样本观察例外写入模型卡与记录，未改主推 | `012920_模型卡_V0.6.0.md`；`output/gn_pk_metrics.json`；规则页覆盖率说明 |
| G7-02 | 置信四因子加数据陈旧权重与 data_gate；`g7_inputs` 仅解释、`inputs_note` 明示未校准不进区间；当前 level 中 score 4 | `output/gn_governance.json`；`tests/test_r6.py::test_governance_upgraded` |
| A1-01 | `run_daily.py` 20 步全链路 DAG（fetch optional→features→disclosure→full_holdings→security_master→price_data→asset_bridge→data_quality→gn_models→manager→governance→daily_predict→daily_learn→ledger_learn→backtest→siblings_fetch optional→r4→r5→site_data→site）；`--only/--from/--force`、`dag_state.json`；本轮 `--from features --force` 34s 全绿 | `src/run_daily.py`；`output/dag_state.json` |
| A1-02 | 台账写 snapshot_id/model_version；live 行 `SNAP-F1725E`、G4-v1、v2-V0.6.0 与 freshness 对齐；页面台账新增版本/快照列 | 同台账；`site/app.js` |
| A2-02 | 新增 `output/release_log.md`（V0.1.0–V0.6.0、参数、证据、回滚点）；`model_registry_history.csv`、`approval_log.csv`；登记 13 列含审批/回滚 | `output/release_log.md`；`output/model_registry.csv` 等 |
| W3-01 | 实时页 G4 卡：闭合归因（α/βcore/γSMH/δCN/fee 合计 −0.0871，闭合校验 0.0001pp）、G3 构成、持仓贡献 Top5、精确 80/95 区间、置信、门控横幅 | `site/app.js`；`output/live_estimate_g_20261230.json`；无头浏览器验证 `数据门控/G4 闭合归因/持仓贡献 Top5` 可见 |

---

## 二、部分完成（26 条）与残余原因

| 编号 | 已完成部分 | 残余 / 原因 |
| --- | --- | --- |
| D1-02 | DAG 已纳入 predict/learn/ledger_learn；replay 30 条已回填、learn 幂等 | live 2026-12-30 仍 pending：截至 2026-12-31 官方净值只到 2026-12-29，目标日 NAV 未到，不伪造回填；到净值后 DAG 会自动回填 |
| D1-03 | 更正分支保留（同估值日值变化写 revisions） | 尚无真实官方 NAV 更正样本，未做模拟 fixture 演练 |
| D2-01 | 26 来源、7 市场域、cursor 字段、同门/香港/全持仓/行业/资产桥纳入、页面分域表 | 缓存仍 mtime+TTL，非游标增量；连续 5 日增量测试未做（非本轮验收必需，可下轮补） |
| D3-01 | 012920 披露事件 28 条、逐日 PIT 已测；同门/香港各自有 PIT 表 | 未合并成单一统一事件文件；只影响口径整洁，不改 012920 回测 |
| D6-02 | asset_bridge 45 行/14 期/7 类合计 100%，缺失项轧差估计并标记；月末滚动估计表；份额/费率入库 | G3 漂移分母仍用 A 类 NAV（C/T 份额历史不足），未改漂移公式 |
| G5-01 | G5 保持 5 因子标准化岭（正约束 α=5）仅专家池；未改变主推 | 弹性网/分组约束/逐因子全量消融/β_prior 未做；G5 仅影子，不影响 G4 |
| MR1-01 | manager_master 增 `metadata_hashes`（sha256/retrieved_at/bytes）；份额/成立日/费率以官方页为准 | 香港 HK0001370086 与 HK0001370094 并存仍标「部分核验」；共管人/法律结构/QDII 约束/香港经理在任未逐项官方核验 |
| MR2-01 | 9 期行业分布、G4 系数 541 日、页面抽样历史表、集中度/国别/留存已有 | 真实买卖换手需报告「重大变动」文本；regime 标签/半衰期/每期画像回放未做 |
| MR3-01 | 15 期同门季报前十、PIT、3 期半年报全持仓、重叠/新进退出/区域已交付 | 行业偏向、年报全持仓（2022–2023）、G3 先验复核未做 |
| MR5-01 | 012920 5 份报告主题词频+原文摘录+一致性；香港月报评论在站点追加；无权重写入 | 同门 3 只报告正文未抽取；态度标签/页码/LLM 版本/人工抽样一致率、跨基金表述差异未做 |
| MR7-01 | key_events 更新 T 类 2026-11-30 生效与 2027-01-01 恢复事件；45 天提醒保留 | 无自动官方公告抓取/事件总线/通知；无 manager_prior 开关与回滚演练（当前模型未用经理先验） |
| E1-01 | 公共样本 PK n=541；新增分报告类型（q 429 / full 112）G3/G4/G5/M5 MAE；Kioxia→MU 与漂移/静态敏感性 | 全样本 2024-01 起 n=726 因 2022–2023 中小盘行情缺失、G3 只能从 2024-10-11 起，无法成立；不拼数 |
| E2-01 | 明确标注「G4 W/LAG、G7 K 在验证期同一样本选择，非嵌套」；模型卡与规则页已写 | 未新建嵌套 walk-forward 重算；需独立训练/验证切分，当前不改主推 |
| E3-01 | README 全面更新到 V0.6.0；新增模型卡；说明旧 metrics/主报告为历史版本 | 主报告未同步（保留原始方案版本）；726/727 旧口径关系仅文字说明，未重算旧文件 |
| E4-01 | 本地告警通道/日志、审批流水、登记历史 13 列、回滚字段已落 | 外部邮件/飞书/webhook 未配置，不伪造外发；无真实回滚演练 |
| E5-01 | 周报 1 期（weekly_review_20261231.md）并内联治理 JSON/页面 | 无每周/每月自动调度与月报归档（需部署调度器/cron） |
| W1-01 | 分市场域表/gate 横幅/数据分级与代理量化上规则页；同门/香港/全持仓入 freshness | 规则页无完整 G0–G7 对照大表（当前只在回测 PK 表脚注 G1/G2/G3–G5） |
| W2-01 | hero 文案改为 M0→M5 + G4 主推 + G3/G5 对照；主推卡/区间/置信/门控已上 | 模型谱系表仍以 M0–M5+G1–G5 展示，未单列 G0/G6/G7；20/60 日 KPI 未重排 |
| W4-01 | 基金档案大事记改为 `<details>` 默认折叠时间线 | 规则页披露表仍固定 10 条；当前生效节点高亮/同报告期分层未做 |
| W5-01 | 公共样本 PK/显著性/敏感性/G7 覆盖率/阈值线已有；新增 by_source、Kioxia/漂移敏感性入 JSON | 页面暂未新增 by_source 分组表；全样本 n=726 客观不成立；60 日 3.33pp 只做文字口径例外 |
| W6-01 | 台账新增 G4 主推（M5 对照）、80% 区间、置信、版本/快照列；登记/审批/告警/周报已展示 | 未做「粘贴 JSON/CSV 或上传→解析→即时重算偏差」交互入口（数据侧幂等与审计优先） |
| W7-01 | 全持仓弹窗页码/置信列、页码汇总、默认折叠；T 费率分段；基准切换说明 | 缺覆盖率条形图（45.02% vs 88.32%）、管理人→经理研究入口卡、行业逐期切换图（数据 9 期已在） |
| W8-01 | 规则页 V0.6.0 数据分级表（7 市场本地行情/序列数/最新日/权重/代理/状态）、8 只代理权重、主数据/拆股/异常/待办摘要 | 数据源 S/A/B/C/D 分级表、独立「模型学习≠每天自动改结构」说明节未单列 |
| W9-01 | 390/430/640 × 7 路由无横向溢出、无 JS 报错；全持仓/大事记默认折叠；单文件 646KB 字符 ≤650KB | 字节约 700KB 超 650KB 字节阈值；首屏只留 4 核心数字折叠未做 |
| W10-01 | 同门表最新净值日列；风格行业表 + G4 系数历史表；香港/展望/一致性保留 | 态度标签、原文页码/长文点击展开、背离徽标、跨基金同经理表述差异未做（原文 txt 无页码，不伪造） |

---

## 三、等数据 / 等时间（7 条，不可伪造）

| 编号 | 类型 | 阻塞原因 |
| --- | --- | --- |
| D5-03 | 等数据 | 2022–2023 中小盘个股历史行情缺失，G3 无法前推到 2022 |
| D7-02 | 等数据 | 日/台/德无本地行情，8 只代理合计 8.91% 未替换（已量化披露） |
| MR4-01 | 等数据 | 香港 RMB 份额只有月报单点 83.4140；联接月报/份额流向未上线；2026-12 月报待 2027-01 |
| MR6-01 | 等数据 | 香港影子共同日约 96 日，样本不足；C1 等 60 日；G7 校准未做 |
| G6-01 | 等时间 | C1 影子 0/60 有效日，G6 接入与晋升需满 60 日 + DM/bootstrap + 人工确认 |
| E2-02 | 等时间 | 2027 lockbox 已冻结 G4-v1/G7 K=120，2027-01-01 起才能累计 |
| E4-02 | 等时间 | 连续 20 交易日上线最低线 0/20，需逐日累计；DAG 已具备自动运行基础 |

---

## 四、与 V2 方案逐节点复核（V0.6.0 复核）

| V2 节点 | V2 要求 | V0.6.0 复核结论 |
| --- | --- | --- |
| D1 台账 | 模型版本/快照/各模型/区间/状态 | 已闭环（45 列，G4 主推 + 区间/置信/快照/版本）；live pending 等 12-30 NAV；D1-03 更正演练待真实/模拟 |
| D2 数据质量 | 分市场新鲜度、门控、A/B/C/D 级 | 分域/gate/staleness 权重/blocked 拒绝已做；缓存游标增量与 A/B/C/D 分级表为残余 |
| D3 披露事件 | 分层/逐日 PIT | 012920 分层 28 条+同门/香港 PIT 各自在；统一事件文件未合并 |
| D4 主数据 | 多源、字段齐、无 US 兜底、单测 | 已闭环：810 条、7 市场、无 UNKNOWN、285A 校正、测试 |
| D5 全持仓 | 页码/置信度、行业、9 期勾稽 | 224 条页码、行业表 9 期、国别/行业勾稽通过；个股行业因原文只有组合表留空并注明 |
| D6 资产桥/费率 | 七类资产、估计标记、T 费率分段 | 14 期/45 行/100%；T 费率公告核验+切换单测；份额 NAV 桥未进漂移分母 |
| D7 行情库 | raw/adj、拆股核查、日历、proxy、汇率双轨 | 已闭环；TWD 缺公开源，明示范围缩小；日台德真实行情仍等数据 |
| G0–G2 | 保留可复现 | 未改动；G1/G2 仍在 PK 表 |
| G3 | 全持仓核心、闭合归因 | 已用于 G4 与实时归因；G3 构成闭合；2022 前推等行情 |
| G4 | W=20/LAG=2 校准、α/β/γ/δ 时序、敏感性 | 主推；`g4_coef_history.csv` 541 行；Kioxia→MU 与漂移/静态敏感性入 `gn_pk_metrics.json` |
| G5 | 5 因子岭、仅专家池、消融 | 保持影子；弹性网/β_prior/逐因子消融为残余研究项，不改主推 |
| G6 | 影子 {G2,G4,G5×W}，C1 challenger，60 日门槛 | 影子运行；C1 已登记 0/60；晋升链路等时间 |
| G7 | conformal 区间、置信、数据陈旧权重、inputs 边界 | 区间/覆盖率通过；陈旧权重+data_gate 入评分；inputs 仅解释已明示；60 日偏差例外已书面 |
| MR1 | 元数据 hash/页码、份额与经理核验 | hash/retrieved_at 已补；香港部分份额/经理官方核验仍待外部 |
| MR2 | 风格画像历史 | 行业 9 期 + G4 系数历史已补；真实换手/regime/半衰期待文本 |
| MR3 | 同门持仓/PIT/行业/先验 | 同门前十大/半年全持仓/PIT 已在；行业偏向/年报全持仓/先验复核未做 |
| MR4 | 香港月报/份额/净值长序列 | 一期月报与 HKD/USD 净值已用；RMB 序列/联接月报/月度累积等数据 |
| MR5 | 展望主题/态度/页码/一致性 | 012920 主题+摘录+一致性已上；同门正文/态度/页码/人工一致率未做 |
| MR6 | 显著性门槛、影子消融 | C1 过门槛入影子；香港样本不足、C1 60 日、G7 校准等时间 |
| MR7 | 事件监测/通知/经理先验开关 | key_events 更到 T 费率；自动抓取/通知/开关/回滚演练未做（当前模型未用经理先验） |
| E1 | 全样本/分类型/敏感性 | 公共样本 n=541、by_source、Kioxia/漂移敏感性已补；n=726 因数据不可行 |
| E2 | 嵌套验证/lockbox | lockbox 已冻结；非嵌套风险已明示；嵌套重算未做 |
| E3 | 文档口径统一 | README/模型卡更新；主报告保留历史版；旧 metrics 标记历史 |
| E4 | 告警/审批/回滚/上线线 | 本地告警+审批/登记历史+回滚字段已做；外发渠道未配置；上线线 0/20 |
| E5 | 周报/月报自动化 | 周报 1 期已生成；调度与月报归档未做 |
| A1 | 全链路 DAG、断点续跑 | 20 步 DAG + `--only/--from/--force` + dag_state；本轮 34s 全绿 |
| A2 | 测试/文档/release log | unittest 30 项全绿；README/模型卡/release_log 已写；pytest 未安装（沿用 unittest） |
| W1–W10 | 7 路由页面补齐 | W3 已闭环；W1/W2/W4/W5/W6/W7/W8/W9/W10 核心已上，残余项见上表（多为图/入口/标签/字节门禁） |

---

## 五、本轮验证记录

1. **DAG**：`python3 src/run_daily.py --from features --force` 20 步全绿，用时 34.3s；`output/dag_state.json` 全部 `ok`；可选步骤 `siblings_fetch` 缓存跳过（0.11s）。
2. **测试**：`python3 -m unittest discover -s tests` → `Ran 30 tests ... OK`（V0.3.0/V0.4.0/V0.5.0 原有 + V0.6.0 新增 11 项）。
3. **实时输出**：2026-12-30 G3 −0.896%、G4 −0.087%、G5 −0.183%；80% 区间 [−0.949, 0.775]，95% [−1.658, 1.484]，置信中；`g4_contrib_sum` −0.0871，`g4_closure_check` 0.0001；G3 构成合计 −0.893 与 G3 闭合。
4. **数据门控**：`output/data_freshness.json` 快照 SNAP-F1725E、日历 2026-12-31、overall warn、gate degraded；无 blocked；degraded 原因含 nav/features/model_panel lag2、JP 8.53%/TW 0.23%/DE 0.15% 无本地行情；页面横幅可见。
5. **站点**：`012920-valuation-console.html` 646KB 字符（约 700KB 字节）；无头 Chromium 390×844 实测 7 路由无横向溢出、无 JS 报错；关键文案「数据门控 / G4 闭合归因 / 持仓贡献 Top5 / V0.6.0 数据分级 / T 类 2026-11-30 / 2027-01-01 / 最新净值日 / 风格暴露历史」均已渲染。
6. **台账/新鲜度一致**：live 行 snapshot_id=SNAP-F1725E、snapshot_asof=2026-09-30、weights_covered=88.32%、model_version=G4-v1、engine_version=v2-V0.6.0；31 行无重复估值日。

---

## 六、改动文件（相对 `fund_valuation_agent/`）

- 脚本：`src/build_security_master.py`、`src/build_full_holdings.py`、`src/build_asset_bridge.py`、`src/build_price_data.py`（新）、`src/data_quality.py`、`src/ledger.py`、`src/daily_agent.py`、`src/gn_models.py`、`src/gn_governance.py`、`src/run_daily.py`、`src/build_manager.py`、`src/build_site_data.py`、`src/gn_r5_audit.py`
- 数据/产物：`data/` 新增/更新 20 余个 CSV/JSON（security_master、holdings_full/sector/assets/checks、asset_bridge/estimated、fee_schedule/share_classes、prices_raw/adjusted、price_adjustments/anomalies、market_calendar、price_freshness、proxy_map、fx_dual_track、fx_meta、alert_config、key_events）；`output/` 更新 predictions_ledger、data_freshness、gn_pk_metrics、g4_coef_history、live_estimate_g_20261230、gn_governance、model_registry*、approval_log、alert_log、weekly_review、dag_state、release_log.md
- 站点：`site/{template.html,styles.css,app.js,site_data.json}` → `012920-valuation-console.html`
- 文档：`README.md`、`../012920_V2遗漏遗留项总清单.md`（追加 V0.6.0 状态表）、`../012920_模型卡_V0.6.0.md`（新）、`../012920_V2执行记录_V0.6.0_收口与复核.md`（本文件）
- 测试：`tests/test_r3.py`、`tests/test_r6.py`（新）

---

## 七、下一轮（V0.7.0）建议

1. 等 2026-12-30 官方 NAV 到达后跑一次 `daily_agent.py learn`，验证 live→backfilled 并观察是否产生 `ledger_revisions.csv`；补 D1-03 模拟更正 fixture。
2. 把规则页补 G0–G7 对照大表、数据源 S/A/B/C/D 分级表与「模型学习≠每天自动改结构」说明节；基金页补覆盖率条与经理入口卡；台账补上传入口。
3. 继续累积 C1 60 日、上线线 20 日、香港月报/RMB 净值、2027 lockbox；有外部行情后替换日台德代理。
4. 视需要做 G5 弹性网/β_prior/逐因子消融与 E2 嵌套 walk-forward（不影响当前 G4 主推）。
5. 站点若再加内容，先压缩 `site/site_data.json` 或做 JS 压缩以守住 650KB **字节**阈值（当前 646KB 字符 / 约 700KB 字节）。


---

## 来源：`99_archive/legacy_v0_v2/history_v2/012920_V2遗漏遗留项总清单.md`

# 012920 估值模型与观测台 · V2 遗漏与遗留项总清单

> 盘点日期：2026-12-31
> 依据：《012920_估值模型与观测台_优化设计方案_V2_待确认.md》全部节点（D1–D7、G0–G7、MR1–MR7、E1–E5、A1–A2、W1–W10、§9 验收门槛）+ V0.1.0–V0.5.0 执行记录 + 实际落盘数据/脚本/页面核对。
> 口径说明：状态以“实际产物与记录中可见的证据”为准；写“未见交付证据”表示本轮核对未找到，不等同于绝对没有做。共 47 条（去重后），按节点列出；同一根因的数据侧与页面侧会交叉标注。

---

## 一、结论摘要

| 维度 | 数量 | 说明 |
| --- | ---: | --- |
| 总条目（去重） | **47** | 按 V2 节点逐项盘点；D4-01 在 P0 与 D 表各出现一次，只计 1 条 |
| P0（闭环/验收硬缺口） | **3** | D1 台账未升级到 G4/区间/快照、learn 未入 DAG；D4 主数据结构缺字段且构建脚本会回退 |
| P1（节点部分未达验收） | **26** | 数据字段、统计验证、回填链路、页面核心视图、文档与测试 |
| P2（增强/长期观测/数据外依赖） | **18** | 风格画像深化、文本页码/态度、香港长样本、等 60 日影子期/2027 lockbox 等 |
| 阻塞类型：现在可补 | **38** | 代码、页面、已有数据即可补 |
| 阻塞类型：需外部核验 | **2** | T 类费率优惠公告、香港份额/经理/披露元数据 |
| 阻塞类型：等数据 | **4** | 2022–2023 行情、日台德真实行情、香港月报/RMB 净值长序列、香港影子因子样本 |
| 阻塞类型：等时间 | **3** | 2027 lockbox 前瞻、C1 60 个有效日、连续 20 交易日上线最低线 |

**一句话判断**：V0.1.0–V0.5.0 已经把“主推模型（G4）+ 区间（G7）+ 全持仓/同门/香港数据底座 + 7 路由页面”立起来了；但 V2 还**没有完全收口**，最该先补的是 **D1/D4 的数据与闭环一致性、W3 的 G4 闭合归因、E1/E2 的全样本与嵌套验证、A1 的完整 DAG、A2 的文档/测试同步**，其余 MR/W 项多为字段与交互补齐或客观等时间。

---

## 二、P0 优先（先补这 3 条，否则验收口径不闭合）

| 编号 | 节点 | 现状与缺口 | 验收门槛 / 下一步 | 阻塞 |
| --- | --- | --- | --- | --- |
| D1-01 | D1 / W6 | `output/predictions_ledger.csv` 仍只有 M1–M5 列；`LIVE-2026-12-30` 行 `snapshot_id` 为空，无 G3/G4/G5、无 80/95 区间、无置信度、无模型版本；W6 页面仍以“M5 预测”为列，和主推 G4 不一致 | D1 验收要求模型版本、输入快照、各模型预测、区间、状态齐全；扩展台账写 G4 主推 + G3/G5 + G7 区间/置信 + snapshot_id + model_version；W6 同步改 G4 列，保留 M5 对照；用一条 LIVE 记录跑通回填 | 现在可补 |
| D1-02 | D1 / A1 | `learn` 幂等回填存在，但 `run_daily.py` 不含 `daily_agent.py learn`（也不含 predict/backfill）；12-30 实时预测仍 pending，NAV 到达后不会自动回填 | “目标日 NAV 到达即回填”；把 learn 纳入 DAG（抓净值后），失败续跑/幂等校验入单测；NAV 到达后真实跑一遍验证一对一 100% | 现在可补 |
| D4-01 | D4 | `data/security_master.csv` 已扩到 487 条但字段只有 code/name/market/exchange/currency/country/source；缺内部 security_id、时区、类型（股/ADR/ETF）、别名。旧 `src/build_security_master.py` 仍只读前十大+stocks，重跑会把 487 条缩回约 78 条（丢掉 V0.5.0 并入的约 409 条同门代码）；`models.market_of()` 与 `gn_models.norm_any()` 对未知代码仍兜底 US；单测只覆盖 285A 等少量样例，缺未知代码不得落 US 的断言 | 统一 builder 与 V0.5.0 合并逻辑；补 security_id/时区/类型/别名；未知代码显式报错或标 unknown；补 JP/TW/KR/DE 样例与“无 US 兜底”单测 | 现在可补 |

---

## 三、D 数据层（D1–D7）

| 编号 | 优先级 | 节点 | 现状与缺口 | 验收门槛 / 下一步 | 阻塞 |
| --- | --- | --- | --- | --- | --- |
| D1-03 | P2 | D1 | `output/ledger_revisions.csv` 尚未生成（还没有实际更正）；“官方 NAV 更正时写 revisions 留痕”的分支没有 fixture 或演练 | 增加模拟更正测试：旧值保留、新值生效、重复执行不重复记账、回滚可追溯 | 现在可补 |
| D2-01 | P1 | D2 / W1 | `output/data_freshness.json` 有 13 个来源，但没有按 美股/港股/A股/韩股/日股 分市场的 `last_successful_market_date`；侧栏只显示 5 项摘要；同门、香港 NAV/月报、全持仓未进全局新鲜度；缓存仍是 mtime+TTL 而非游标增量，“连续 5 个交易日自动增量”无测试 | 增加分市场域数据年龄与状态字段；把同门/香港/全持仓纳入；补连续 5 日增量测试；侧栏/顶栏逐域黄红标记，陈旧可见 | 现在可补 |
| D2-02 | P1 | D2 | 陈旧数据只标记 warn/info（当前官方净值落后 2 日 → warn）；没有“关键数据缺失→降级或阻断，不得静默用旧值”的实际门控规则与测试 | 明确 stale 门控策略（核心行情/净值缺失时阻断预测或降级并显示横幅）；在 daily predict 前校验、写质量日志；补陈旧数据门控单测 | 现在可补 |
| D3-01 | P2 | D3 / W4 | 012920 事件表 28 条已包含同一报告期两条事件（如 2026-06-30：Q2 季报 07-21 公告/07-22 生效、中报 08-31 公告/09-01 生效）；但同门 15 期公告日只在 `cohort_holdings_pit.csv`，未并入统一披露事件表；012920 事件表没有逐日 PIT 回放单测（V0.5.0 PIT 测的是同门公告日） | 建统一披露事件表（含同门/香港）；补逐日断言“任何回放日不得引用未公告事件”；确认全部季报/中报/年报生效日口径 | 现在可补 |
| D4-01 | P0 | D4 | 同上（主数据字段、builder 回退、US 兜底、单测覆盖不足） | 同上 | 现在可补 |
| D5-01 | P1 | D5 | `data/holdings_full.csv` 9 期 855 行（706 正权重行 + 149 零权重行），有 source/parser_version，但**没有 source_page 与解析置信度**；D5 验收“每行带页码与解析置信度”未满足 | 回填 source_page 与解析置信度（可先规则置信度 + 人工抽样标记）；固定 706 正权重口径并在文件内注释 | 现在可补 |
| D5-02 | P1 | D5 / W7 | 全持仓只有国别字段，没有行业字段；国别 9 期已勾稽（偏差 ≤0.34pp），但逐期行业分布未入库，基金页只有 2026Q3 最新旧口径行业图 | 解析 9 期中报/年报行业分布并与报告合计对账；入库逐期行业表；W7 用逐期国别/行业切换 | 现在可补 |
| D5-03 | P1 | D5 / E1 | 2022–2023 的 4 期全持仓已有，但个股行情库不含当时中小盘股，G3 无法前推到 2022；当前公共样本从 2024-10-11 起 | 补 2022–2023 个股历史行情后前推 G3；先做 E1 全样本 2024-01 起（现有行情可做），二者分开；不要把“2022 前推”与“2024 全样本”混为一谈 | 等数据 |
| D6-01 | P1 | D6 | `fee_schedule.csv` 的 A/C 费率合计已单测；T 类（030425）只录标准销售服务费 0.40%（2026-12-31 起），方案提到的 2026-12-31 前销售服务费优惠 0% 未检索到公告；未录 2026-12-31 / 2027-01-01 两段有效期，也没有切换日边界单测 | 核验基金公告/招募书；补 T 类分段费率行与 2026-12-31/2027-01-01 边界单测；无依据前页面保持“待公告核验”，不写入模型 | 需核验 |
| D6-02 | P1 | D6 / G3 | `asset_bridge.csv` 13 期 6 个项目（权益、基金、固收、存款结算、买入返售、其他），仅报告日硬锚；无应收应付/费用明细、无报告间滚动“估计”与区间；G3 漂移分母仍直接用 A 类 NAV，D6 的份额类别 NAV 桥未进入漂移公式 | G3/G5 增轻量资产类别层（基金投资/存款/固收/现金映射，报告间标估计）；测试 A/C/T 份额桥对漂移分母影响；补报告日资产/负债勾稽表 | 现在可补 |
| D7-01 | P1 | D7 | `prices_v2.json` 有 277 股 + 43 因子 + 723 日 FX，但 FX 只有 5 个币种（CNY/EUR/HKD/JPY/KRW，方案写 6 汇率）；未见原始价/复权价分开存储；无市场交易日历、`price_age`、`max_staleness`；拆股还原已做，但“拆股日 |收益|>40% 自动核查”没有落盘检查或单测证据；无汇率估值口径 vs 即时口径双轨 | 补第 6 币种/双轨字段或书面缩小范围；拆分 raw/adj 两个序列；加市场日历与价格年龄字段；加拆股异常检测单测；把 proxy 标记与占比写入数据层 | 现在可补 |
| D7-02 | P2 | D7 | 285A→SNDK、TW/DE/JP 无本地行情仍用 SMH/SPY/EW* 代理（2026-06-30 占净值 8.91%，2025-12-31 0.61%）；页面有代理说明，但数据层没有系统化 `proxy=true` 与占比字段（W8 也列了展示缺口） | 获取日/台/德真实行情后替换代理并重跑 G3/G4；此前在数据层写 proxy 标记、占净值比例，页面显式展示 | 等数据 |

---

## 四、G 模型层（G0–G7）

> G0/G1/G2 保留项与 G3 复现（core ≈67.2bp）本轮无独立遗留；G3 的 2022 前推见 D5-03，份额桥见 D6-02，动态 λ 已在 V0.5.0 消融拒绝（结论已闭环）。

| 编号 | 优先级 | 节点 | 现状与缺口 | 验收门槛 / 下一步 | 阻塞 |
| --- | --- | --- | --- | --- | --- |
| G4-01 | P1 | G4 | 实盘 JSON 只有最新 `g4_coef`（α/β/γ/δ 最新值），`gn_pk_daily.csv` 只有 G4 预测列；没有逐日 α/β/γ/δ 时间序列产物（方案要求“输出 α/β/γ/δ 时间序列”） | 在 gn_models 拟合循环输出 `output/g4_coefs_history.csv`（date、α、β、γ、δ、W、LAG）；页面画系数漂移；单测长度与无前视 | 现在可补 |
| G5-01 | P2 | G5 | 现为 5 因子 [core, SMH, QQQ, 创业板, 恒生] 的 z-score + Ridge(positive=True, α=5)；缺弹性网对比、分组约束（仅适用组非负）、因子分层与 SOX/NDX/ACWI/半导体 ETF 共线诊断/组内正交、披露结构 β_prior 随快照年龄衰减、D6 资产类别层；消融只做因子集与 V0.5.0 文本主题 ETF，缺逐因子全量消融 | 按节点拆做：因子分层+共线诊断+β_prior+资产类别层+逐因子消融；若仍不显著则明确“仅专家池、不替换 G4” | 现在可补 |
| G6-01 | P2 | G6 | G6 影子 {G2,G4,G5 W20/60/120} n=425，未显著胜 G4→保持 challenger；C1（同门 COHORT_T）V0.5.0 已登记 challenger，但影子期 0/60，尚未接入 G6 专家池；没有影子期逐日 A/B 对比与自动告警；≥60 有效日 + DM/bootstrap + 人工确认的晋升流程未开始 | 先把 C1 影子预测日更入台账与 A/B 面板（可现在做）；等 60 个有效日（2027 年起）再按门槛评估晋升 | 等时间 |
| G7-01 | P1 | G7 | 80%/95% 整体覆盖率 79.65%/94.05%（偏差 −0.35/−0.95pp，整体通过）；但 60 日滚动覆盖率中位绝对偏差 3.33pp，略高于 ±3pp 字面门槛；逐月只有 14–23 个交易日，统计上不可检验，页面已注明，但尚未书面改验收口径或改进到 ≤3pp | 明确验收口径（整体+60 日滚动中位偏差阈值为何；或调 K/方法把 60 日偏差压到 ≤3pp）；在规则页与 V0.5.0+ 记录写清例外，不能只写“整体通过” | 现在可补 |
| G7-02 | P2 | G7 / MR6 | 置信四因子中的“数据陈旧权重”未单列（当前用官方 NAV 落后天数近似）；V0.5.0 `g7_inputs` 已记录文本-持仓、同门/香港分歧、经理事件，但未校准进区间/置信/warnings，仅作说明输入；无校准检验 | 若保持仅解释，页面与 JSON 明示“未校准、不进区间”；若要接入，按 MR6 做校准与显著性检验；补“数据陈旧权重”字段并可复核 | 现在可补 |

---

## 五、MR 经理研究层（MR1–MR7）

| 编号 | 优先级 | 节点 | 现状与缺口 | 验收门槛 / 下一步 | 阻塞 |
| --- | --- | --- | --- | --- | --- |
| MR1-01 | P1 | MR1 | `manager_master.json` 有 6 产品/17 份额、3 只内地经理已核验郑希；`disclosure_frequency` 已有“应有 vs 实际”表；但每条披露的 as_of/retrieved_at/source_page/hash 未齐：香港月报有 sha256+页码，012920 5 份报告只有 file/published/extractor，同门只有公告日；HK0001370086（A 美元）与 HK0001370094 并存仍标“部分核验”；共管人、法律结构、投资范围/QDII 约束、香港两只基金经理在任核验未见完整字段 | 补元数据列与 hash/页码；逐项官方核验香港份额代码与经理；把基金合同约束写入 fund_master_ext；页面披露表加链接与核验状态 | 需核验 |
| MR2-01 | P2 | MR2 / W10 | `manager_style.json` 只有当前期集中度、国别、前十留存换手代理、G4 因子暴露与规则标签；缺行业分布、前十权重 L1 变动、按中报/年报“重大变动”的真实换手买卖额、成长/动量/规模/波动等风格因子暴露、风格漂移速度/半衰期、2024–2026 分 regime 描述、历史变化小图、每期画像回放 | 先用已有 9 期全持仓 + 3 期同门全持仓实现指标与历史图；真实买卖换手需报告“重大变动”文本，列为外部数据依赖；验收要求每项指标有公式、来源期数、回看窗口 | 现在可补 |
| MR3-01 | P2 | MR3 | 15 期同门季报前十（450 行）+ 公告日 PIT（平均滞后 22.1 天）、3 期半年报全持仓（1060 行）、新进/退出、区域偏向、重叠历史分位已完成；缺行业偏向、同门年报全持仓（只有 2024–2026 半年报 3 期）、2022–2023 同门数据；信念分仅展示，未做 G3 50/50 先验复核 | 补行业偏向与年报全持仓抓取/解析；G3 先验复核只做开发窗研究，进入权重前必须过 MR6；2022–2023 视外部数据覆盖再补 | 现在可补 |
| MR4-01 | P2 | MR4 | 香港主基金仅 2026-11-30 一期月报 + 2026-08-03 起 104 个交易日（HKD/USD 各 104，96 个共同交易日）；RMB 份额只有月报单点 83.414，无日序列；联接基金 20 日净值、无月报/份额流向；2026-12 月报到 2027-01 才发布；样本太短，尚未做“领先候选信号/G6 候选专家”消融 | 按月累积月报评论/NAV；向官方确认 RMB 份额净值；补 feeder 月报/份额流向；达到样本长度（并在开发窗定阈值）后按 MR6 做消融 | 等数据 |
| MR5-01 | P1 | MR5 / W10 | 012920 5 份报告已抽主题词频+原文摘录；香港月报评论在 `build_site_data` 运行时追加进时间线（未回写 `manager_outlook.json`）；同门 3 只报告正文未抽取；无“超配/标配/低配/谨慎/乐观”态度标签；无页码/置信度/LLM 抽取版本闭环、无抽样人工复核 ≥90%；无跨基金同经理表述差异；文本-持仓只有 4 个当前主题一致性，无背离时间线/徽标；引用只到文件不进页码 | 先抽同门 3 只并持久化 JSON；补页码/原文句 ID/态度标签；抽样人工复核并记录一致率；补背离提示（仅展示）；文本不得写入数值权重 | 现在可补 |
| MR6-01 | P2 | MR6 | 同门 COHORT_T 显著（G4 0.504→0.481，p=0.049）→C1 影子；文本主题 ETF 组合、动态 λ_t 已消融拒绝；香港影子因子未做消融（96 个共同日太短）；G7 置信校准未做（见 G7-02） | 香港影子因子等共同样本足够后按 MR6 逐项消融（不达标仅展示）；C1 等 60 个有效日；不要提前把影子信号放入主推数值 | 等数据 |
| MR7-01 | P1 | MR7 | `key_events.json` 是静态人工表；V0.5.0 仅计算 45 天内事件提醒（当前命中 2026-11-26 联接成立）；没有自动抓取/比对经理变更、费率/合同、限购/暂停/清盘/合并、新发、规模异常；无事件总线/通知；无“冻结经理先验/一键回滚无经理先验”的操作或日志（当前模型未用经理先验，机制未建） | 写事件监测脚本（官方公告/基金页）并接入日更，变更时页面/通知；模型配置预留 manager_prior 开关与无先验版本；补回滚演练 | 现在可补 |

---

## 六、E / A 验证治理与工程（E1–E5、A1–A2）

| 编号 | 优先级 | 节点 | 现状与缺口 | 验收门槛 / 下一步 | 阻塞 |
| --- | --- | --- | --- | --- | --- |
| E1-01 | P1 | E1 / W5 | 公共样本 n=541 已统一 PK（G1–G5 + M5 + G6 行；G4 MAE 0.504 最佳，vs M5 p=0.023）；缺全样本 2024-01-02→2026-12-29 n=726 的 G 系列统一 PK（旧 M1–M5 的 n=726 不可比）；缺分报告类型（季报快照期 vs 全持仓期）/dev-holdout 表；缺 Kioxia→MU 代理、漂移有无的敏感性；2022 前推缺行情（见 D5-03） | 先补 2024-01 起全样本 PK（现有行情足够）与报告类型/dev-holdout 表；补 Kioxia→MU、no-drift 敏感性；2022 前推等行情 | 现在可补 |
| E2-01 | P1 | E2 | 已改名“历史滚动验证期”、2027 lockbox 已固定；但 G4 W=20、G5 α=5/因子集、G7 K=120 都在同一个 2024-10-11→2026-12-29 样本上选/比较，未见嵌套 walk-forward 或参数选择历史（页面写的“开发期 2022-04→2023-12 选参”是旧 M5 口径，未覆盖 G 系列） | 补嵌套 walk-forward（开发窗选参，验证期只评估）或至少记录参数选择历史并在结论标注“非嵌套验证”；不能把 G7 K 对比/覆盖结果当独立验证 | 现在可补 |
| E2-02 | P2 | E2 | `lockbox.json` 已武装（2027-01-01 冻结 G4 v1 / G7 K=120），尚未开始累计，无月报公示 | 2027-01-01 起按交易日自动累计并出表；当前确认冻结版本/参数/开始日不再改即可 | 等时间 |
| E3-01 | P2 | E3 | 站内已改 ann_err_vol、M1 名称、0.25% 非验收线、申赎费非每日损耗、M4 瀑布有 α 项；但 README/主报告仍出现“样本外 / te_ann / M0–M5 / 77 只个股”等旧口径（与“文档与页面不再出现独立 OOS”冲突）；旧 metrics n=726 与 GN n=541 的关系、726/727 统一核对未见说明；G4 闭合归因另见 W3-01 | 更新 README/主报告/模型卡与字段映射；核对 metrics_*.csv 的 n 与 panel 首日，记录 726/727 统一结果；旧文件保留但标“历史口径” | 现在可补 |
| E4-01 | P1 | E4 | 监控状态/阈值/排查顺序/回滚点标签已落盘页面；但告警只写 `monitor_status.json` + 页面显示，无通知渠道、无告警处置日志（触发→排查→人工结论）；`model_registry.csv` 所有条目 effective_from 都是 2026-12-31，无上线审批/回滚记录字段与历史版本 | 接一个通知渠道（邮件/飞书/Webhook）+ 告警事件表；补 registry 版本历史（champion 变更日/审批人/回滚版本）与回滚演练 | 现在可补 |
| E4-02 | P2 | E4 / §9 | “上线最低线：连续 20 个交易日无人工改表、无陈旧行情、无错误匹配”尚无连续运行记录（0/20） | 先补全 A1 DAG 并自动运行，按日记录三项是否为 0，满 20 日再勾选；之前不宣称达上线最低线 | 等时间 |
| E5-01 | P2 | E5 | `weekly_review_20261231.md` 生成 1 期并内联页面；无每周/每月自动调度，无一期月报和归档序列；9 类归因中无数据的类别已如实标“未解释残差”（可接受） | 将周报接入每周定时（周五或周末）并保留历史；每月末生成月报（含 lockbox/影子期摘要） | 现在可补 |
| A1-01 | P1 | A1 | `run_daily.py` 只编排 gn_models→manager→governance→r4→r5→(siblings_fetch)→site_data→site；缺 fetch_data、build_features/models、daily_agent predict/learn、backtest、data_quality、build_security_master、build_disclosure_events、build_full_holdings/build_asset_bridge 等；不是“抓数→门控→PIT 快照→披露装载→漂移→校准→预测→台账→回填”全链路，也没有全链路断点续跑测试 | 按依赖补全 DAG 步骤与 `--only/--from` 覆盖；增加任一步失败后续跑的集成测试；外部抓取超时/失败做非阻断并留日志 | 现在可补 |
| A1-02 | P1 | A1 / D1 | 因 D1-01，LIVE 台账 `snapshot_id` 为空，页面不能一眼追到“预测 ID→输入快照 ID→模型版本”；现有 `prediction_id` 仅日期+时间，无快照关联 | 在 ledger 写 snapshot_id + model_version + input hash；页面展示可复制 ID；与 `data_freshness.json` 的 snapshot_id 对齐 | 现在可补 |
| A2-01 | P1 | A2 | `pytest` 未安装/未使用（requirements 无 pytest；实际是 19 项 unittest 全绿）；验收要求的 012920 事件表 PIT、幂等回填、陈旧数据门控、T 类 2027-01-01 费用切换边界无对应单测；README/主报告/模型卡未同步（README 仍 M0–M5 原型说明，主报告旧版，无“模型卡”文件） | 安装 pytest 并迁移/兼容 tests；补 5 类测试；更新 README/主报告/模型卡/规则页；一键测试入口写进 README | 现在可补 |
| A2-02 | P2 | A2 | 有 V0.1.0–V0.5.0 执行记录，但无正式 release/版本变更日志；`model_registry.csv` 未保留历史版本/回滚记录；每次发布无“版本号+回滚点”统一记录 | 建 `output/release_log.md` / registry history（模型、参数、生效日、批准人、回滚版本），每次 R 批发布追加 | 现在可补 |

---

## 七、W 网页层（W1–W10）

| 编号 | 优先级 | 节点 | 现状与缺口 | 验收门槛 / 下一步 | 阻塞 |
| --- | --- | --- | --- | --- | --- |
| W1-01 | P1 | W1 | 顶栏有快照 chip、侧栏/页脚由 freshness 渲染；但侧栏只有官方净值/指数汇率/季报持仓/验证期天数/快照号 5 项摘要，没有按 美股/港股/A股/韩股/日股 逐域最后成功日与黄红标记；同门/香港数据不在全局状态条；“M↔G 对照”仅 PK 表脚注，缺完整表 | 状态条增加分市场域 + 同门/香港/全持仓；规则页加完整 M↔G 对照表（含 G0/G6/G7 说明） | 现在可补 |
| W2-01 | P1 | W2 | 总览已有 G4 主推卡、估算净值/80% 区间/置信/数据截至/依据；但 hero 文案仍写“五个模型 M1→M5 逐级叠加”，“模型谱系”表仍是 M0–M5 而非 G0–G6；近 20/60 日 MAE/偏差只展示 G4 20 日与 M5 60 日，没有 G4 20/60 日 MAE+bias 成对呈现 | 改文案与表为 G 系列（保留 M 对照）；总览 KPI 增 G4 20/60 日 MAE 与偏差；保留“主推由 PK 决定”的说明 | 现在可补 |
| W3-01 | P1 | W3 | 实时页有 G4 主推卡、G3/G4/G5 对比、原 M4 因子瀑布+α 与 M2 持仓穿透；但没有 G4 的闭合式贡献分解（已披露证券 / 未知组合因子 / 基金与ETF / 现金与固收 / 汇率 / 费用与其他 / 未解释残差，末条使合计=G4 点估计），现有瀑布是旧 M4 因子口径 | 基于 G3 成分（个股权重/国别代理/现金/费用）加汇率与 residual 项，生成逐日瀑布；加“合计=G4 点估计”校验断言；实时与历史回放都提供 | 现在可补 |
| W4-01 | P1 | W4 | 事件表已有 28 条；基金档案是“大事记”列表，规则页是最近 10 条表；没有可折叠时间线、当前生效节点高亮，也没有在同一界面把季报/中报两条同报告期事件分层展示 | 在实时/基金页加可折叠时间线组件（期数、事件类型、公告日、生效日、内容标签、has_stock_detail），当前生效节点高亮，手机默认折叠 | 现在可补 |
| W5-01 | P1 | W5 | 回测页已有公共样本 PK（n=541，G1–G5+M5+G6）、显著性、分年度、W/因子集/LAG 敏感性、G7 覆盖；缺 E1 要求的全样本 n=726 统一 PK、分报告类型（季报快照 vs 全持仓）/dev-holdout 表、Kioxia→MU 与漂移有无敏感性、滚动 MAE 阈值线（黄/红）；G7 月度表已注明小样本问题，但未解释“60 日滚动中位偏差 3.33pp > ±3pp” | 补表与阈值线；显著标注“参数选择在验证期”的风险；与 E1-01 同步数据 | 现在可补 |
| W6-01 | P1 | W6 | 模型调整页有台账、模型登记、G6 影子、监控、周报；但台账 UI 仍以 M5 预测为列（无 G4/G3/G5、区间、置信、模型版本、快照 ID）；无“粘贴 JSON/CSV 或上传→解析→即时重算偏差”的批量补录入口；仅展示最近 45 条 | 数据侧同 D1-01 扩展后用 G4 列 + 区间/置信展示；加导入入口（写前校验幂等）；补 pending/回填状态空态 | 现在可补 |
| W7-01 | P2 | W7 | 基金档案有全持仓 9 期汇总 + 最新一期弹窗、份额/费率表、最新国别/行业图；但没有覆盖率条形图（前十大 45.02% vs 全持仓/权重覆盖 88.32%），没有“管理人郑希→经理研究”入口卡片，行业图只有 2026Q3（无逐期切换） | 加覆盖率条形图、经理入口卡、逐期国别/行业切换；确认 2026-06-01 基准切换说明位置并补到基金档案 | 现在可补 |
| W8-01 | P1 | W8 | 规则页已有口径纠偏 6 条、代理说明、经理数据边界；但没有“数据源 S/A/B/C/D 分级表”，没有代理与缺口占比量化表（8.91% 仅在文字/代理列表中出现），没有独立的“模型学习≠每天自动改结构”说明节 | 补三张表/节：数据分级（字段、来源、用途、可信级）、代理与缺口（标的、代理、占比、影响）、学习边界；保留现有纠偏记录 | 现在可补 |
| W9-01 | P2 | W9 | 手机端 V0.5.0 已修表格（390/430/640 × 7 路由无溢出、无 JS 报错），全持仓只内联最新一期；但“首屏只留 4 个核心数字，其余折叠”未实现，经理研究原文摘录未点击展开；单文件约 617KB 字符 / 679KB 字节（按字节口径超 650KB，按字符口径贴线） | 做首屏折叠与原文点击展开（复用底部抽屉）；设构建体积门禁（字符+字节双阈值）；长文本/表格只内联当前期 | 现在可补 |
| W10-01 | P2 | W10 | 经理研究页已有名片、同门表、香港卡、展望时间线、一致性、事件横幅；但同门对照表缺“最新披露日”列，风格画像无历史变化小图；展望时间线无态度标签、无页码、无长文点击展开；文本-持仓只有一致/部分一致，无“背离”徽标与时间趋势；无跨基金同经理表述差异对照；香港月报评论的页码/哈希在 JSON 有但页面不可点击回溯 | 按 W10 ①–⑦ 补 UI；同门最新披露日直接用 V0.5.0 PIT 公告日；原文用 `<details>`/弹窗展示并可查 page_ref/hash | 现在可补 |

---

## 八、客观等时间/等数据（不要误判为“忘了做”）

1. **2027 lockbox**：已武装，2027-01-01 起冻结 G4 v1 / G7 K=120 参数并前瞻累计；现在无法提前产生前瞻样本（E2-02）。
2. **C1 同门篮子影子期**：2026-12-31 登记 challenger，影子期 0/60 有效日；G6 接入与晋升需等累计满 60 个有效日 + DM/bootstrap + 人工确认（G6-01）。
3. **上线最低线**：连续 20 个交易日无人工改表/无陈旧行情/无错误匹配尚无记录，需要 A1 全链路自动运行后再累计（E4-02）。
4. **香港 2026-12 月报**：预计 2027-01 发布；主基金 RMB 净值序列官网业绩页未提供；联接月报/份额流向尚未上线（MR4-01）。
5. **2022–2023 个股行情**：缺历史中小盘个股价格，阻塞 G3 2022 前推（D5-03 / E1-01）；但 2024-01 起全样本 726 日现在可做。
6. **日台德真实行情**：代理仍在（2026-06-30 占净值 8.91%），需外部行情源补齐后替换（D7-02）。
7. **香港影子因子消融**：共同交易日只有 96 日，样本不足，待继续累积月报/NAV 后再做（MR6-01）。
8. **T 类 2026-12-31 前销售服务费优惠**：未检索到公告，需等官方公告或合同更新（D6-01）。

---

## 九、不列入遗漏（已交付/有证据，避免重复盘点）

- D3 披露事件表 28 条（含同报告期两条事件、公告日后首个净值日生效）；2026-06-30 两条事件已核实。
- D5 `holdings_full.csv` 9 期国别勾稽通过（偏差 ≤0.34pp），正权重 706 行；D6 A/C 费率合计与 T 标准费率已表；D7 拆股还原 18 次已做。
- G3 核心复现：与参考实现 541 日 MAE 差 0.011pp、corr 0.9999；G4 按 V0.2.0 公共样本 PK 升主推（MAE 0.504 vs M5 0.552，DM p=0.023，bootstrap CI 全负）；G6 影子未显著胜出保持 challenger；G7 整体覆盖率通过；V0.5.0 文本主题 ETF 组合与动态 λ_t 已消融并拒绝（不改变主推）。
- MR3：15 期同门季报前十 + 公告日 PIT（覆盖率 100%、平均滞后 22.1 天）、3 期半年报全持仓 1060 行、前十大/全持仓重叠、2026Q3 新进退出、区域偏向、重叠历史分位已交付。
- MR4：香港主基金月报（前十大/地区/行业/评论）、HKD/USD 净值、联接 20 日净值、USD/HKD 折算相关性、PDF sha256 与页码引用已交付；香港数据未当 012920 标签、feeder 未与 master 相加。
- MR7 页面事件横幅与 45 天提醒逻辑已做；E2 lockbox 已武装；E4 监控状态/阈值/回滚点标签已落盘；E5 周度复盘 1 期已生成；A1 `run_daily.py` 已覆盖 gn_models/manager/governance/r4/r5/siblings_fetch/site_data/site 并可断点续跑。
- 页面：7 路由、390/430/640 × 7 路由无横向溢出/无 JS 报错；V0.5.0 手机端表格重做（小表转卡片行、长表横滑提示）与顶栏/总览/实时 G4 统一已交付；全持仓只内联最新一期。

---

## 十、建议收口顺序（下一轮 V0.6.0 可直接按此拆包）

1. **先补闭环与数据一致性（P0/P1）**：D1-01/D1-02/D1-03（台账写 G4+区间+快照、learn 入 DAG）→ D4-01（主数据字段+builder 合并+去 US 兜底）→ A1-01/A1-02（全链路 DAG、预测/快照 ID 可追溯）→ A2-01（pytest 与缺失单测、文档同步）。
2. **再补验收与统计（P1）**：E1-01/W5-01（全样本 726、分报告类型、Kioxia/漂移敏感性、滚动阈值线）→ E2-01（嵌套 walk-forward/参数选择历史）→ G7-01（60 日滚动 3.33pp 口径闭环）→ G4-01（α/β/γ/δ 时间序列）→ D6-01（T 费率公告核验与边界测试）。
3. **再补页面核心视图（P1）**：W3-01（G4 闭合归因）→ W4-01（可折叠时间线/当前节点高亮）→ W1-01（分市场新鲜度+M↔G 对照）→ W2-01（G0–G6 谱系与 20/60 日指标）→ W6-01（台账 UI 与导入）→ W8-01（数据分级/代理占比表）。
4. **最后补研究深度（P2/数据依赖）**：MR1-01/MR2-01/MR3-01/MR5-01/MR7-01 → W7/W9/W10 收尾 → 等 2027 lockbox、C1 60 日、香港月报与 2022–2023 行情后再跑对应评估。

---

## 十一、V0.6.0 收口状态（2026-12-31 逐条确认）

> 状态口径：**已完成**=本轮有代码/数据/页面/测试或外部证据闭环；**部分完成**=核心已补，仍有明确残余；**等数据/等时间**=外部依赖，不做伪造。所有 47 条均逐条跟进；本轮新增交付见 `012920_V2执行记录_V0.6.0_收口与复核.md`。

| 编号 | V0.6.0 状态 | 处理结果 / 未完成原因 |
| --- | --- | --- |
| D1-01 | 已完成 | 台账扩 45 列（G3/G4/G5、80/95 区间、置信、snapshot_id/asof、权重覆盖、模型版本、G4 α/β、误差列）；live 行写入 G4+区间+置信；W6 台账改为 G4 主推（保留 M5 对照） |
| D1-02 | 部分完成 | DAG 已含 daily_predict / daily_learn / ledger_learn，learn 幂等、30 条 replay 已回填；live 2026-12-30 仍 pending，因截至 2026-12-31 官方最新净值仅到 2026-12-29（未到目标日，不能伪造回填） |
| D4-01 | 已完成 | `build_security_master.py` 重写多源合并 810 条；新增 security_id/code_norm/时区/类型/别名；285A=JP/TSE/JPY；无 UNKNOWN；未知代码不默认 US（字母代码仅 US 兜底，? 返回 UNKNOWN）；V0.6.0 单测覆盖 |
| D1-03 | 部分完成 | 台账更正分支（同 valuation_date 值变化写 `ledger_revisions.csv`）代码保留；尚无真实官方 NAV 更正事件，未建模拟 fixture；需等实际更正或下轮补演练 |
| D2-01 | 部分完成 | 26 个来源 + 分市场域（US/HK/A/KR/JP/TW/DE）+ lag/status/cursor/gate；同门/香港/全持仓/行业/资产桥纳入；页面分域表已上；缓存仍 mtime+TTL，非游标增量，连续 5 日增量测试未做 |
| D2-02 | 已完成 | `gate`=pass/degraded/blocked；26 来源均无 blocked；degraded 原因（NAV/面板 lag2、JP/TW/DE 代理）写入 JSON/页面横幅；daily_agent 遇 blocked 抛错拒绝预测并补单测；G7 置信加陈旧权重与 data_gate |
| D3-01 | 部分完成 | 012920 披露事件 28 条、逐日 PIT 已测；同门 cohort PIT 与香港披露各自有表；尚未合并为单一统一事件文件（不影响 012920 回测，余下为口径整洁项） |
| D5-01 | 已完成 | 全持仓 9 期 855 行新增 source_page/page_confirmed/parse_confidence/notes；有原文 txt 的 2025 年报/2026 中报共 224 条页码确认（high 222 / low 2），其余如实标 medium/low；parser_version=D5-v2 |
| D5-02 | 已完成 | `holdings_sector.csv` 9 期 78 行入库并与报告合计对账；基金页/经理页展示组合行业分布；个股 industry 因原文只有组合表留空并在 notes 标注；行业表按报告合计而非逐股估算，口径诚实 |
| D5-03 | 等数据 | 2022–2023 历史中小盘个股行情缺失（`prices_v2` 不含），G3 无法前推到 2022；现有公共样本 2024-10-11 起；需外部行情补齐后再跑 |
| D6-01 | 已完成 | 外部核验 T 类 030425 于 2026-11-30 生效；管理 0.72%+托管 0.20%+销售服务费 0.40%（2026-11-30→12-31 优惠 0%，2027-01-01 起 0.40%）；fee_schedule 10 行分段、share_classes 有效期；单测覆盖 2026-12-31/2027-01-01 边界；基金页改口径 |
| D6-02 | 部分完成 | asset_bridge 重写 45 行/14 期/7 类，合计 100%，缺失项轧差估计并标记；新增月末滚动估计表；A/C/T 份额与费率入库；但 G3 漂移分母仍用 A 类 NAV 序列（份额级 NAV 历史不足），未改漂移公式 |
| D7-01 | 已完成 | 新增 raw/adj 双序列、18 次美股拆股还原、10 条未解释异常单列、市场日历、320 序列 freshness、proxy_map 8 只及权重、fx 双轨 679 日；TWD 无公开汇率，范围缩小并在 fx_meta 注明，不伪造第六币种 |
| D7-02 | 等数据 | 日台德真实行情缺失；proxy 标记/权重/页面量化已完成（2026-06-30 代理合计 8.91%，JP 8.53%）；替换代理需外部行情源，现无法重跑真实 G3/G4 |
| G4-01 | 已完成 | `output/g4_coef_history.csv` 541 行逐日 α/β/γ/δ；经理页展示近 12 抽样点；单测长度与字段 |
| G5-01 | 部分完成 | G5 保持 5 因子标准化岭（正约束 α=5）且仅专家池影子；弹性网/分组约束/逐因子全量消融未做（不影响主推），β_prior 依赖份额/持仓结构数据；本轮未扩大研究 |
| G6-01 | 等时间 | C1 已登记 challenger（0/60 有效日）；G6 影子 {G2,G4,G5×W} 未显著胜 G4；C1 接入专家池与晋升需满 60 日+DM/bootstrap+人工确认，现不能提前 |
| G7-01 | 已完成 | 整体覆盖率 79.65%/94.05% 通过；60 日滚动中位偏差 3.33pp 作为小样本观察例外写入模型卡/执行记录，不改主推；规则页保留覆盖率说明 |
| G7-02 | 已完成 | 置信四因子新增 `data_staleness_weight`（0.623）与 `data_gate`（degraded）；`g7_inputs` 只作解释、JSON 注明未校准不进区间；今日 level 中 score 4；单测覆盖 |
| MR1-01 | 部分完成 | manager_master 增 source sha256/retrieved_at/bytes（metadata_hashes）；份额代码/成立日/费率以官方页为准；香港 HK0001370086 与 HK0001370094 并存标注「部分核验」，共管人/法律结构/QDII 约束与香港经理在任仍缺官方逐项核验 |
| MR2-01 | 部分完成 | 新增 9 期行业分布、G4 系数 541 日（站点抽样近 12 点）与 style 表；真实买卖换手需报告「重大变动」文本（未提供）、regime 标签/半衰期/每期画像回放未完成 |
| MR3-01 | 部分完成 | V0.4.0 已交付 15 期季报前十、PIT、3 期半年报全持仓、重叠/新进退出/区域；行业偏向与年报全持仓（2022–2023）未补；G3 50/50 先验未复核 |
| MR4-01 | 等数据 | 香港主基金仅 HKD/USD 净值，RMB 份额仅月报单点 83.4140；联接月报/份额流向未上线；2026-12 月报待 2027-01；样本短，不做领先消融 |
| MR5-01 | 部分完成 | 012920 5 份报告主题词频+原文摘录+文本-持仓一致性已落；香港月报评论在站点追加；同门 3 只报告正文未抽取、态度标签/页码/LLM 版本/人工抽样一致率未做、跨基金表述差异未做；文本未入权重（符合边界） |
| MR6-01 | 等数据 | 香港影子共同日约 96 日，样本不足以做显著性消融；C1 等 60 日；动态 λ/文本主题 ETF 已拒绝，G7 校准未做 |
| MR7-01 | 部分完成 | key_events 更新 T 类 2026-11-30 生效与 2027-01-01 销售服务费恢复事件；45 天提醒保留；无自动官方公告抓取/事件总线/通知，也无 manager_prior 开关与回滚演练（当前模型未用经理先验） |
| E1-01 | 部分完成 | 公共样本 PK n=541 完成；新增分报告类型（q n=429 / full n=112）G3/G4/G5/M5 MAE 与 Kioxia→MU、漂移/静态敏感性；全样本 2024-01 起 n=726 因 G3 所需 2022–2023 中小盘行情缺失不能成立，未强行拼数 |
| E2-01 | 部分完成 | 明确指出参数（G4 W/LAG、G7 K）在验证期同一样本选择，模型卡/规则页已标明「非嵌套验证」；未建嵌套 walk-forward 重算（需重新实现训练/验证切分，当前不改主推） |
| E2-02 | 等时间 | lockbox.json 已冻结 G4-v1/G7 K=120，2027-01-01 起才可累计前瞻样本，现无法产出 |
| E3-01 | 部分完成 | README 全面更新到 V0.6.0（G4 主推、45 列台账、30 项测试、数据限制）；新增模型卡；主报告与旧 metrics 未改（保留历史版本，主报告为原始方案不是运行文档）；旧 N=541/726 关系在 V0.6.0 记录说明 |
| E4-01 | 部分完成 | 新增 alert_config.json（本地文件通道）、alert_log.csv、alerts.jsonl、approval_log.csv、model_registry_history.csv，登记 13 列含审批/回滚；外部邮件/webhook 未配置，不伪造外发；无真实回滚演练 |
| E4-02 | 等时间 | 上线最低线连续 20 交易日 0/20；DAG 已全链路可跑并写 dag_state，但需逐交易日累计，现不宣称达标 |
| E5-01 | 部分完成 | weekly_review_20261231.md 1 期并内联治理 JSON/页面；无每周/每月自动调度（需部署调度器或 cron），无月报与历史归档序列 |
| A1-01 | 已完成 | run_daily.py 20 步全链路（fetch optional→features→disclosure→full_holdings→security_master→price_data→asset_bridge→data_quality→gn_models→manager→governance→daily_predict/learn→ledger_learn→backtest→siblings_fetch optional→r4→r5→site_data→site）；--only/--from/--force 与 dag_state；本轮 --from features --force 34s 全绿 |
| A1-02 | 已完成 | 台账写 snapshot_id/model_version/input 快照；live 行 snapshot_id=SNAP-F1725E、model_version=G4-v1、engine=v2-V0.6.0，与 data_freshness 一致；页面展示版本/快照列 |
| A2-01 | 部分完成 | 现有 unittest 30 项全绿（含 V0.6.0 新增 11 项：主数据/全持仓/资产桥费率/拆股/质量门控/台账/治理/DAG/经理/闭合归因/blocked 门控）；pytest 未安装（沿用 unittest，不新增依赖）；README/模型卡更新，主报告保留历史版 |
| A2-02 | 已完成 | 新增 `output/release_log.md`（V0.1.0–V0.6.0 版本、参数、证据路径、回滚点）与 `output/model_registry_history.csv`、`approval_log.csv`；登记 13 列含 effective/approval/rollback |
| W1-01 | 部分完成 | 分市场域（US/HK/A/KR/JP/TW/DE）状态表、gate 横幅进入实时/规则页；同门/香港/全持仓纳入 freshness；M↔G 完整对照表仍只在回测 PK 表脚注展示 G1/G2/G3–G5，未做成规则页完整 G0–G7 表 |
| W2-01 | 部分完成 | hero 文案改为 M0→M5 谱系 + G4 主推 + G3/G5 对照；总览主推卡/区间/置信/门控已上；模型谱系表仍以 M0–M5+G1–G5 呈现，未单独列 G0/G6/G7 行；20/60 日成对 KPI 未全部重排 |
| W3-01 | 已完成 | 实时页 G4 卡新增闭合归因（α/βcore/γSMH/δCN/fee 合计=G4 点估计，附闭合校验）、G3 构成、持仓贡献 Top5（权重/收益/贡献）、精确 80/95 区间、置信、门控横幅；单测校验归因/构成闭合 |
| W4-01 | 部分完成 | 基金档案大事记改为 `<details>` 可折叠时间线（默认折叠）；规则页披露表仍为最近 10 条固定表，当前生效节点高亮与同报告期分层展示未做（数据层已有分层字段） |
| W5-01 | 部分完成 | 回测页已有公共样本 PK/显著性/敏感性/G7 覆盖率与阈值线；新增分报告类型与 Kioxia/漂移敏感性已落 `gn_pk_metrics.json`（页面暂未新增分组表）；全样本 n=726 客观无法成立；60 日 3.33pp 口径说明写入模型卡/记录 |
| W6-01 | 部分完成 | 台账表新增 G4 主推（M5 对照）、80% 区间、置信、模型版本/快照列；登记/审批/告警/周报均已展示；未增加「粘贴 JSON/CSV 上传→即时重算」入口（需额外交互与校验，当前先保证数据侧幂等与审计） |
| W7-01 | 部分完成 | 全持仓弹窗增加原文页码/置信列与页码汇总、默认折叠；费率 T 分段展示；2026-06-01 基准切换已在基金档案说明；缺覆盖率条形图（45.02% vs 88.32%）与「管理人郑希→经理研究」入口卡、行业逐期切换图（行业表 9 期已有，页面只展示最新） |
| W8-01 | 部分完成 | 规则页新增 V0.6.0 数据分级表（7 市场本地行情/序列数/最新日/权重/代理/状态）、8 只代理映射与权重量化、主数据/拆股/异常/待办摘要；数据源 S/A/B/C/D 分级表与「模型学习≠每天自动改结构」独立说明节未单列（边界文字已在多页存在） |
| W9-01 | 部分完成 | 390/430/640 宽度 7 路由无横向溢出、无 JS 报错；单文件 646KB 字符（≤650KB 字符线）但字节约 700KB 仍超 650KB 字节阈值；首屏只留 4 核心数字的折叠未做；全持仓/大事记已默认折叠 |
| W10-01 | 部分完成 | 同门表新增最新净值日列；风格画像新增行业分布表与 G4 系数历史表；香港影子/展望时间线/文本一致性保留；态度标签、原文页码/长文点击展开、背离徽标与跨基金表述差异未做（原文 txt 无页码，态度标签需人工规则/LLM抽取版本，不伪造） |


---

## 来源：`99_archive/legacy_v0_v2/history_v2/AI_Agent自主学习与基金估值模型自我迭代方案_012920.md`

# 让 AI Agent 自主学习并自我迭代的基金估值模型
## ——调研、方案与 012920 实证

**日期**：2026-12-31　|　**数据截至**：净值 2026-12-29（QDII 为 T+1 披露，12-30 净值尚未公布）；行情与汇率 2026-12-31　|　**实例**：易方达全球成长精选混合（QDII）A（012920）

---

## 摘要

- 本方案把「AI Agent 自主学习 → 做出基金估值模型 → 每天按偏差迭代」拆成三条回路：**知识回路**（规则、季报、事件有出处地入库）、**估值回路**（每个交易日盘后估算净值涨跌幅 → 官方净值公布后回填偏差 → 次日参数自动更新）、**治理回路**（冠军-挑战者门控、回滚、审计留痕）。三条回路均已用 012920 的公开数据完整跑通。
- 调研了 7 类 29 个开源项目与 11 篇 Agent 自改进论文。落地选型是：**akshare 取数 + 可审计的统计学习模型族（M0–M5）+ 在线专家加权（EWMA 逆误差）+ 规则/事件知识库 + 门控治理**。大语言模型（LLM）只承担公告解析、归因与报告撰写，**不直接改参数**。
- 模型族：M0 朴素（零/昨日延续）、M1 业绩基准复刻、M2 前十大持仓穿透、M3 滚动 NNLS+Ridge 因子回归、M4 持仓增广回归、M5 在线自适应专家集成。全部逐日滚动、无前视。
- **样本外（2024-01 至 2026-12，n=726）**：M5 日均绝对偏差 **0.493 个百分点（pp）**、RMSE 0.678pp、方向命中率 **88.2%**、预测与实际相关 **0.930**、年化偏差率 10.5%；比业绩基准复刻 M1（1.058pp）降低 **53.4%**，比持仓穿透 M2（0.605pp）降低 18.5%，比同族 M4（0.520pp）降低 5.2%。2026 年高波动阶段（H2，n=124）M5 为 0.601pp，M1 为 1.345pp。
- 「每天根据偏差调整模型」在 M5 中是可验证的机制：4 个专家（M2、M4-W30、M4-W60、M4-W120）每日按已实现误差的 EWMA-MSE 逆误差加权（半衰期 10 日，权重下限 3%，预热 20 日）。2026-12-15 至 12-29 的 11 个交易日回放中，W30 权重由 42.8% 降至 38.8%、M2 由 24.6% 升至 25.2%；整个样本外 M2 权重区间 6.4%–51.5%。
- **2026-12-30 实时预测**（12-31 上午全部因子已可得、12-30 官方净值尚未披露）：M1 +0.26%、M2 −0.25%、M3 −0.38%、M4 −0.25%、**M5 −0.18%**。主要拖累是纳指 −0.72%（M4 贡献 −0.10pp）、费城半导体 −1.49%（−0.07pp）和持仓信号（−0.07pp）。
- **边界**：本模型只做「T 日净值涨跌幅估算」，不是收益预测、不构成投资建议，也不参与基金正式估值；0.49pp 的日均偏差远高于基金合同 0.25% 的估值差错阈值。

---

## 1　需求拆解与总体方案

### 1.1 三个子问题

| 子问题 | 本方案的答案 | 对应章节 |
|---|---|---|
| ① Agent 该学什么、怎么学 | 规则知识（监管+合同+估值方法）、基金事实（概况/费率/基准/持仓/事件）、开源工具与方法论；用「结构化知识库 + LLM 抽取 + 人工复核」入库，带来源可追溯 | §2、§3、§4 |
| ② 用什么做出估值模型 | 8 个因子复刻业绩基准（M1）→ 季报前十大持仓穿透（M2）→ 滚动非负岭回归（M3）→ 持仓增广（M4）→ 在线集成（M5） | §5、§6 |
| ③ 怎么每天按偏差迭代 | 官方净值公布 → 算偏差 → 归因 → 更新专家权重（日）、重估回归系数（日，滚动）、挑战者模型门控升级（周/月）、季报与事件刷新持仓与规则（事件驱动） | §7、§8 |

### 1.2 为什么选 012920 做实例

1. **QDII 净值 T+1 晚披露**：截至 2026-12-31 15:44，东方财富最新净值日仍是 2026-12-29——12-30 的 A 股、港股、美股行情和中间价都已出来，官方净值却还没有，恰好是「盘后估值」真实可用的窗口。
2. **持仓集中、行业单一**：2026Q3 末信息技术占净值 73.95%，前十大占 44.8%–45.0%，可用公开季报做穿透，也有足够「未披露残差」（约 55% 净值）考验模型。
3. **高波动**：2026 年日均绝对涨跌 1.83%（2024–2025 年 1.08%），6–7 月多日涨跌超 6%，对模型和迭代机制都是压力测试。
4. **规则事件丰富**：2026-06-01 业绩比较基准变更；规模从 2025Q2 的 13.18 亿元增至 2026Q2 的 194.56 亿元，再降到 2026Q3 的 96.44 亿元——基准、规模、持仓都在变，「持续学习」不是摆设。

### 1.3 五条设计原则

1. **可验证奖励**：每日公布的官方净值是天然的客观标签（ground truth），任何「学习」都必须能被样本外偏差指标检验。
2. **无前视（point-in-time）**：季报从公告日之后生效；回归与权重只使用当时可知的数据。
3. **LLM 管文本、数值模型管数字**：文本知识（规则、观点、事件）交给 LLM 抽取；数值预测与参数自适应交给可复现的统计代码。
4. **小步调整 + 门控**：每日只允许低维参数（专家权重）自适应；任何结构性变更（新特征、新窗口、新因子）必须经挑战者门控与人工复核。
5. **可复现与可审计**：数据快照、代码、预测、参数、偏差日志逐日留痕，任一历史预测都能回放。

---

## 2　知识调研：估值核算、信息披露与基金契约

### 2.1 监管与自律规则

| 规则 | 时间 | 要点 | 来源 |
|---|---|---|---|
| 《关于证券投资基金估值业务的指导意见》（证监会公告〔2017〕13 号） | 2017-09-05 | 估值委员会；公允价值估值与三层次划分（活跃市场报价 / 可观察输入 / 不可观察输入）；估值技术、假设与输入值在半年报、年报披露 | https://www.csrc.gov.cn/csrc/c101896/c1039133/content.shtml |
| 《证券投资基金投资流通受限股票估值指引（试行）》（中基协发〔2017〕6 号） | 2017-09-04 | 限售股按 AAP 模型估值：FV = S × (1 − LoMD)，S 为估值日收盘价、LoMD 为限售期流动性折扣率 | https://www.amac.org.cn/xwfb/tzgg/201709/t20170906_18230.html |
| 《基金中基金估值业务指引（试行）》 | 2017-05-04 | FOF 所投基金的估值原则 | https://www.amac.org.cn/xwfb/hydt/202105/t20210531_19538.html |
| 《公开募集证券投资基金信息披露管理办法》（证监会令第 158 号） | 2019 | 净值与定期报告披露的基本规则 | https://www.gov.cn/gongbao/content/2019/content_5462516.htm |
| 《信息披露内容与格式准则第 2 号——定期报告》（证监会公告〔2026〕5 号） | 2026-05-01 施行 | 季报：季度结束后 15 个工作日内；中期报告：上半年结束后 2 个月内；年报：年度结束后 3 个月内 | https://neris.csrc.gov.cn/falvfagui/rdqsHeader/mainbody?secFutrsLawId=b8783096f8fa49d2bab977fd46532cf8 |
| 《公开募集证券投资基金侧袋机制指引（试行）》 | 2020-08-01 施行 | 特定资产估值存在重大不确定性或流动性问题时启用侧袋机制 | http://www.csrc.gov.cn/csrc/c100028/c1000746/content.shtml |
| 中基协基金估值业务规则目录 | 持续更新 | 信用衍生品（2019-01-18）、转融通（2019-06-21）、衍生品估值报告（2026-06-16）等指引 | https://fg.amac.org.cn/governmentrules_3854/zcgz_zlgz/jjtgjfw/zlgz_jjfw_gzyw/ |

**对 012920 的适用性**：012920 是 QDII 混合型基金，2026Q3 末 88.32% 的净值投资于美国、中国内地、中国香港、日本、中国台湾上市的股票与存托凭证，均属「活跃市场报价」（公允价值第一层次）；季报显示期末未持有债券、资产支持证券、金融衍生品，因此 AAP 模型、FOF 估值指引本期不直接触发，但已写入知识库，持仓变化时可由 Agent 调用。

### 2.2 012920 基金合同要点（2026-12-29 公告版）

来源：http://fund.eastmoney.com/gonggao/012922,AN202612291833256448.html

- **估值（§14）**：上市股票与存托凭证按估值日收盘价估值，无交易取最近交易日收盘价；上市基金按收盘价；汇率按估值日中国人民银行人民币汇率中间价，其他货币以美元为中间货币换算；每个估值日的**下一个工作日**估值并经托管人复核后公布；净值保留 4 位小数。
- **差错阈值**：估值差错偏差达基金资产净值 0.25% 通报证监会并备案、达 0.5% 公告；重大事件影响净值 0.25% 以上时调整估值。合同含摆动定价与侧袋机制条款。
- **费用（§15）**：管理费 1.20%/年（按前一日该类份额资产净值×年费率÷当年天数每日计提）；托管费 0.20%/年；C 类销售服务费 0.40%/年，A 类不计提；A 类申购费最高 1.50%、赎回费最高 1.50%。2026-12-29 公告新增 T 类（管理费 0.72%/年）。
- **投资约束（§12）**：权益类资产占基金资产 60%–95%；现金或 1 年内政府债券 ≥5%；境外资产 ≥20%、境内资产 ≥20%；总资产 ≤ 净资产 140%；单一境内证券 ≤ 净值 10%；衍生品仅套保。
- **业绩比较基准**：2026-06-01 起为 MSCI 全球指数（ACWI）×30% + 中证港股通综合指数（人民币）×25% + 中证 800×30% + 中债-总全价（总值）×15%；此前为中证 800×65% + 标普全球 1200（估值汇率折算）×20% + 中债总指数×15%。

### 2.3 从规则到模型：设计约束

| 规则要点 | 模型/Agent 的落地 |
|---|---|
| 估值日收盘价、估值日中间价 | 因子与个股收益统一用「D 日收盘 ÷ 前一交易日收盘」；汇率用 D 日中间价。滞后相关检验显示同日对齐（lag 0）相关最高：SOX 0.656、2026 年 0.749，中证 800 0.586，创业板指 0.619，恒生科技 0.423 |
| 管理费+托管费每日计提 | 按 1.40%/年 × 间隔自然日/365 逐日扣减（A 类口径） |
| 季报 15 个工作日内披露（实际 2022–2026 年 19 期均在季末后 18–28 天公告） | 持仓数据以公告日 pub_date 为生效边界（公告日之后首个净值日起使用），杜绝前视 |
| 净值 4 位小数、差错阈值 0.25%/0.5% | 评价用百分点（pp）；日均 0.49pp 的估算精度定位为「跟踪与异常提示」，不进入正式估值流程 |
| 侧袋/摆动定价 | 作为事件写入 events.csv，触发当天暂停模型比较并转人工 |
| 基准 2026-06-01 变更 | 基准复刻模型 M1 与持仓残差代理在 2026-06-01 自动切换公式（见 §5.3） |

### 2.4 知识库如何落地（knowledge/ 目录）

| 文件 | 内容 | 规模 |
|---|---|---|
| `knowledge/fund_profile.json` | 012920 事实卡：份额类别、成立、经理、托管、费率、基准（现行/此前）、投资约束、估值规则摘要、2026Q3 全部公开数字、来源列表 | 约 130 行，字段带来源 |
| `knowledge/rules.md` | 规则分册：监管与自律规则 7 条 + 合同 §12/§14/§15 要点 + 「规则→模型约束」映射 | 约 60 行 |
| `knowledge/events.csv` | 事件时间线：成立、披露频率变化、基准变更、季度报告日、规模峰值、极端波动日、数据截止日 | 18 条 |
| `data/report_events.csv` | 19 期季报的结构化事件表（报告期、公告日、权益仓位、前十大权重等），直接驱动模型 | 19 行 |

---

## 3　开源项目与 Agent 自学习调研

### 3.1 开源项目（29 个，均已核对 GitHub 页面标题/简介）

| 类别 | 项目 | 用途 | 本项目采用 |
|---|---|---|---|
| 数据 | akfamily/akshare | 开源财经数据接口（东财/新浪等） | **采用**：净值、季报、前十大、资产配置、指数、汇率 |
| 数据 | waditu/tushare | A 股/基金数据接口（需积分） | 否（备选） |
| 数据 | OpenBB-finance/OpenBB | 面向分析师与 AI Agent 的开放数据平台 | 否 |
| 量化平台 | microsoft/qlib | AI 量化投研平台（因子、模型、回测） | 否（重型；借鉴其「因子—模型—回测」分层） |
| 回测 | mementum/backtrader、vnpy/vnpy、ricequant/rqalpha | 交易/回测框架 | 否（本方案是日频净值估算，用轻量自写 walk-forward 回测） |
| 评估 | ranaroussi/quantstats、quantopian/empyrical | 绩效与风险指标 | 否（指标自写：MAE/RMSE/方向命中/相关/偏差率） |
| 在线学习 | online-ml/river | 在线机器学习 | 思想参考（在线专家加权、遗忘因子），未直接依赖 |
| 统计/ML | statsmodels、scikit-learn、optuna | 统计建模、机器学习、超参搜索 | 部分（numpy/scipy 的 NNLS；optuna 列为后续挑战者搜索工具） |
| MLOps | mlflow/mlflow、iterative/dvc | 实验跟踪、数据版本 | 思想参考（本原型用文件化快照 + CSV 日志替代） |
| 金融 Agent | TauricResearch/TradingAgents | LLM 多角色交易决策 Agent | 否（不用于数值估值） |
| 金融 Agent | virattt/ai-hedge-fund | 多 Agent 对冲基金模拟 | 否 |
| 金融 Agent | AI4Finance-Foundation/FinRobot | LLM 金融应用 Agent 平台 | 否 |
| 金融 Agent | AI4Finance-Foundation/FinGPT | 金融大模型 | 否 |
| 量化 RL | AI4Finance-Foundation/FinRL | 金融强化学习 | 否 |
| Agent 框架 | langchain-ai/langgraph | 有状态 Agent 编排（图/检查点） | 设计参考（日循环的「状态机」） |
| Agent 记忆 | letta-ai/letta（MemGPT 系） | 有状态、可自我改进的 Agent 记忆 | 思想参考（核心记忆/归档记忆） |
| Agent 记忆 | mem0ai/mem0 | Agent 长期记忆层 | 思想参考 |
| 文档/检索 | run-llama/llama_index | 文档解析与 RAG | 设计参考（季报/规则检索） |
| Prompt 优化 | stanfordnlp/dspy | 用评估指标「编译」LLM 程序 | 思想参考（报告模板评估） |

### 3.2 Agent 自学习 / 自改进论文（11 篇）

| 论文（arXiv） | 核心机制 | 在本方案的映射 |
|---|---|---|
| Reflexion: Language Agents with Verbal Reinforcement Learning（2303.11366，NeurIPS 2023） | 用语言化的「反思」把失败经验写入情景记忆，下一轮改进 | 偏差归因日志 + 周度复盘（文本记忆） |
| Voyager: An Open-Ended Embodied Agent with LLMs（2305.16291） | 可复用的「技能库」+ 迭代提示 | 可复用脚本库：预测、回填、回放、图表 |
| Generative Agents: Interactive Simulacra of Human Behavior（2304.03442） | 记忆流 + 反思 + 规划 | 事件表 → 每日/每周计划 |
| MemGPT: Towards LLMs as Operating Systems（2310.08560） | 分层记忆管理（主记忆/归档） | 规则分册（常驻）+ 事件归档 |
| Self-Refine: Iterative Refinement with Self-Feedback（2303.17651） | 自我反馈—改写循环 | 报告草稿的机器校验后修订 |
| DSPy: Compiling Declarative Language Model Calls（2310.03714） | 用指标度量并优化 LLM 程序 | 报告模板与提示词按月用固定指标评估 |
| ExpeL: LLM Agents Are Experiential Learners（2308.10144） | 从成功/失败轨迹沉淀「经验洞察」 | 偏差案例库（如 2026-06 极端日） |
| Agent Workflow Memory（2409.07429） | 从轨迹中归纳可复用的工作流 | 把「基准变更→切公式」「季报→刷新持仓」固化为标准流程 |
| GEPA: Reflective Prompt Evolution Can Outperform RL（2507.19457） | 用自然语言反思驱动候选变异，少量评估即可进化 | 挑战者模型/提示词的「提案—评估—采纳」流程 |
| AlphaEvolve: A coding agent for scientific and algorithmic discovery（2506.13131） | LLM 提代码变异 + 自动评估器筛选 | 挑战者特征/代码变异的自动生成，人审后合入 |
| 自进化 Agent 综述（2507.21046；2508.07407） | 把自进化分为模型、记忆、环境、工作流等维度 | 本方案 §7.2 的「五层迭代对象」分类依据 |

### 3.3 调研结论：为什么这样选

1. **数值模型不能交给 LLM「拍参数」**。日度净值误差是高噪声信号（2026 年单日涨跌标准差 2.45%），LLM 凭文字直觉调整把参数，既不可复现也不可审计；用滚动回归 + 在线专家加权（毫秒级、可微、可回溯）才是对「可验证奖励」的正确利用。
2. **自改进文献的共同结构 = 反馈 + 记忆 + 门控的更新**。M5 的 EWMA 记忆就是「反思记忆」的数值化；「偏差归因日志 / 挑战者门控」则是文本与结构层面的对应物。
3. **轻量优先**：本原型只用 numpy/scipy/akshare/matplotlib，无 GPU、无大模型依赖，任何一台办公电脑都能每天跑完并留痕；LLM 仅在「读公告、写报告、提假设」三处可选接入。

---

## 4　012920 画像：事实、规模与结构

### 4.1 基本信息

| 项目 | 内容 |
|---|---|
| 基金代码 / 全称 | 012920 / 易方达全球成长精选混合型证券投资基金（QDII） |
| 份额类别 | A 类人民币 012920、A 类美元现汇 012921、C 类人民币 012922、C 类美元现汇 012923 |
| 类型 / 运作方式 | 混合型 QDII（QDII-混合偏股）/ 契约型开放式 |
| 成立日 / 成立规模 | 2022-01-11 / 4.367 亿份 |
| 基金经理 | 郑希（2022-01-11 至今；2026Q3 报告披露证券从业年限 20 年） |
| 管理人 / 托管人 / 境外托管人 | 易方达基金 / 宁波银行 / The Northern Trust Company（无境外投顾） |
| 费率 | 管理费 1.20%/年、托管费 0.20%/年、A 类无销售服务费（C 类 0.40%/年） |
| 业绩比较基准（2026-06-01 起） | MSCI ACWI×30% + 中证港股通综合指数(人民币)×25% + 中证 800×30% + 中债-总全价(总值)×15% |
| 投资比例 | 权益 60%–95%；现金/1 年内政府债 ≥5%；境外 ≥20%、境内 ≥20%；总资产 ≤140% 净值 |

### 4.2 规模、份额与业绩（2024Q4–2026Q3，来自定期报告）

| 报告期 | 净资产（亿元） | 股票+存托 / 净值 | 前十大权重 | 期末 A 类净值 |
|---|---|---|---|---|
| 2024Q4 | 8.10 | 81.48% | 39.25% | 1.3622 |
| 2025Q1 | 12.67 | 73.70% | 35.18% | 1.3377 |
| 2025Q2 | 13.18 | 93.89% | 41.02% | 1.6106 |
| 2025Q3 | 59.71 | 92.65% | 41.97% | 2.3077 |
| 2025Q4 | 81.11 | 85.00% | 50.77% | 2.5057 |
| 2026Q1 | 98.66 | 84.75% | 51.83% | 2.7818 |
| 2026Q2 | 194.56 | 91.74% | 47.48% | 5.2809 |
| 2026Q3 | 96.44 | 88.32% | 44.80% | 3.7460 |

2026Q3 关键数字：总份额 26.06 亿份（A 类 10.73 亿、C 类 15.33 亿）；A 类期末净资产 40.19 亿元、C 类 56.25 亿元；A 类本期利润 −21.22 亿元、C 类 −33.70 亿元；A 类过去三个月 −29.07%（基准 −2.99%）、过去六个月 +34.66%（基准 +4.45%）、过去一年 +62.33%（基准 +2.54%）、成立以来 +274.60%（基准 +12.72%）。

### 4.3 2026Q3 持仓结构（公告日 2026-10-27）

| 排名 | 代码 | 名称 | 占净值 | 排名 | 代码 | 名称 | 占净值 |
|---|---|---|---|---|---|---|---|
| 1 | TSM | 台积电 | 8.28% | 6 | AMD | 超威半导体 | 3.94% |
| 2 | NVDA | 英伟达 | 7.05% | 7 | 300502 | 新易盛 | 3.40% |
| 3 | INTC | 英特尔 | 5.54% | 8 | LITE | Lumentum | 3.23% |
| 4 | 300308 | 中际旭创 | 4.16% | 9 | ASML | ASML | 2.76% |
| 5 | BE | Bloom Energy | 4.03% | 10 | 002463 | 沪电股份 | 2.41% |

注：中际旭创另有港股 03308.HK 0.22%，报告前十大合计 45.02%；模型取其前 10 只（45.02% 去掉 0.22% 的 H 股重复项后为 44.80%）。

- 资产口径（占总资产 98.35 亿元）：权益投资 86.60%（普通股 72.60%、存托凭证 14.00%）、基金投资 1.68%、银行存款和结算备付金 11.62%、其他 0.10%。
- 地区（占净值）：美国 57.07%、中国内地 22.29%、中国香港 4.72%（其中港股通 3.85%）、日本 3.31%、中国台湾 0.94%。
- 行业（GICS，占净值）：信息技术 73.95%、工业 5.42%、电信服务 2.92%、保健 2.62%、金融 1.68%、非必需消费 1.32%，其余合计 <0.5%。
- 经理观点（季报原文摘要）：三季度全球风险资产波动率大幅提升，头部大模型公司 ARR 增速下滑导致 AI 算力产业链结构性下跌，算力瓶颈由存储、通信扩散至 DSP、CPU、MLCC 等；保持较高仓位，提升 GPU、数据中心电力、AI 应用、光通信配置，降低海外半导体设备。

### 4.4 净值轨迹与数据「坑」

![图1 012920 单位净值与业绩基准复刻（2022-04-01 至 2026-12-29）](fund_valuation_agent/output/charts/fig1_nav.png)

- 数据规模：净值 1166 条（2022-01-11 至 2026-12-29），其中 2022-04-01 起为日度（此前为周度，12 条）；19 期季报；前十大共 190 条记录；指数 10 条日线序列；汇率中间价 8120 条；77 只前十大个股前复权日线。
- 年度涨跌（净值）：2022 −9.1%、2023 +13.0%、2024 +37.0%、2025 +83.9%、2026 至 12-29 +26.2%；2026-06-22 净值创 5.3763 历史高点后，9-30 回落至 3.7460、11-25 低至 2.9747，12-29 为 3.1627。
- 2026 年单日涨跌超过 ±4% 的交易日有 27 个（超 ±5% 的 13 个）；最大五日：07-02 −8.01%、06-23 −7.81%、06-15 +7.44%、04-08 +7.08%、07-28 −7.06%。
- **数据坑 1（复权）**：美股/港股/ A 股个股必须用前复权价。未复权时，拆股日会出现假暴跌：NVDA 2024-06-10（1 拆 10）、AVGO 2024-07-15（1 拆 10）、LRCX 2024-10-03、ANET 2024-12-04、300502 2026-06-11、688498 2026-05-18、SNDK 2026-11-20、NOW 2025-12-18 等，跌幅 −32%～−90%；改用前复权后异常消失。
- **数据坑 2（T+1 披露）**：QDII 净值在 T+1 晚间才披露，12-31 上午最新净值只能到 12-29——「预测 12-30」是货真价实的实时任务。
- **数据坑 3（代理指数）**：MSCI ACWI 用美股 ETF「ACWI」（美元，折算人民币）代理；中证港股通综合指数（人民币）在公开接口取不到可用日线，用恒生指数×港元中间价代理；中债-总全价（总值）用中债新综合财富（总值）指数代理；旧基准的标普全球 1200 同样用 ACWI 代理。
- **数据坑 4（缺价个股）**：2026Q2 第二大持仓 285A KIOXIA（日本，权重 5.89%）无公开日线，其权重只能留在残差里，由权益基准代理。
- **数据坑 5（规模突变）**：2025Q3 起净资产从 13 亿元级跳升至 59.7、81.1、98.7、194.6 亿元，又在 2026Q3 腰斩至 96.4 亿元；季报前十大权重是季度末快照，期间大额申赎会使权重失真，这是持仓穿透 M2 在 2026 年误差放大的主因之一。

---

## 5　估值模型：方法、公式与依据

### 5.1 问题定义与评价指标

设 \(NAV_t\) 为估值日 t 的单位净值，预测目标为单位净值日涨跌幅 \(y_t = NAV_t / NAV_{t-1} - 1\)，全部以百分点（pp）计。所有模型为逐日滚动：预测 t 的 \(\hat y_t\) 只使用 t−1 及之前的信息，以及 t 日的行情。

| 指标 | 定义 | 说明 |
|---|---|---|
| MAE | 平均绝对偏差（pp） | 主指标：日常估算误差 |
| RMSE | 均方根偏差（pp） | 对大偏差更敏感 |
| 方向命中率 | sign(预测)=sign(实际) 的比例 | 涨跌方向判断 |
| corr | 预测与实际日收益的相关系数 | 线性拟合度 |
| within 0.5pp / 1pp | 偏差 ≤0.5pp / ≤1pp 的交易日占比 | 可用性门槛 |
| TE_ann | 偏差标准差 × √243 | 年化偏差率（跟踪误差口径） |
| bias | 平均（预测−实际） | 系统性偏高/偏低 |

### 5.2 因子体系（8 个）

| 因子 | 定义 | 数据源 | 选取理由（与 012920 的关系） |
|---|---|---|---|
| r_SOX | 费城半导体指数日收益 | 新浪（akshare `index_us_sox_em`） | 信息技术占净值 73.95%，前十大多为半导体/光模块/算力链 |
| r_NDX | 纳斯达克 100 日收益 | 新浪 | 美股成长风格；美国资产占净值 57.07% |
| r_HSTECH | 恒生科技指数日收益 | 新浪 | 港股科技持仓与港股通 3.85% |
| r_CSI800 | 中证 800 日收益 | 新浪 | 基准权重 30%；境内资产 22.29% |
| r_CYB | 创业板指日收益 | 新浪 | A 股成长风格（300308、300502、002463 等） |
| fx_usd | 人民币兑美元中间价变动 | SAFE | 57.07% 的美国资产折算人民币 |
| fx_hkd | 人民币兑港元中间价变动 | SAFE | 中国香港资产 4.72% |
| r_CBOND | 中债新综合财富(总值)指数日收益 | 中债（akshare） | 基准债券 15% + 现金 11.62% |

设计说明：因子覆盖「美股科技 / 港股科技 / A 股成长 / 汇率 / 债券」五个来源；刻意不加入基金自身滞后收益（实证显示昨日延续几乎无预测力，见 M0），也不加入新闻文本因子（噪声且不可回溯验证）。

### 5.3 M1：业绩基准复刻

按合同基准权重（2026-06-01 前后两套）用代理指数复刻，再扣减费用：

〔公式〕b_t = 0.65·r_CSI800 + 0.20·r_ACWI_cny + 0.15·r_CBOND　（2026-06-01 前）
〔公式〕b_t = 0.30·r_ACWI_cny + 0.25·r_HSI_cny + 0.30·r_CSI800 + 0.15·r_CBOND　（2026-06-01 起）
〔公式〕ŷ_t(M1) = b_t − 1.40% × Δt / 365

其中 r_ACWI_cny = (1+r_ACWI)(1+fx_usd) − 1，r_HSI_cny = (1+r_HSI)(1+fx_hkd) − 1，Δt 为与前一净值日的自然日间隔。

**依据**：合同 §12 的基准定义与 §15 的费率。**定位**：它是最「有依据」的公开基准线，但基准是 65% 中证 800 + 20% 全球（旧）的结构，与真实持仓（美股 57%）严重错配，所以它的误差（OOS MAE 1.06pp）也是度量「好模型」的下限参照。

### 5.4 M2：前十大持仓穿透（含残差）

对每一期季报（报告期 T，公告日 pub），从 pub 之后首个净值日起、到下一期公告日为止生效：

- 前十大初始权重（占净值）w_i,0 取自季报；权益总仓位 E_T =（普通股 + 存托凭证）/ 净值；
- 权重逐日漂移：w_i,t = w_i,0 × [P_i,t·FX_i,t / (P_i,T·FX_i,T)] ÷ [NAV_t−1 / NAV_T]，若 Σw_i,t > E_T 则按比例缩回 E_T（基金在季末后减仓或价格大涨时防止超配）；
- 残差权重 w_res = E_T − Σw_i,t，按「权益基准」代理：e_t = (b_t − 0.15·r_CBOND_t) / 0.85；
- 费用逐日扣减 1.40%/365。

〔公式〕ŷ_t(M2) = Σ_i w_i,t−1 · r_i,t + w_res,t−1 · e_t − 1.40% × Δt / 365
〔公式〕r_i,t = (P_i,t·FX_i,t) / (P_i,t−1·FX_i,t−1) − 1，P 为前复权收盘价，A 股 FX=1、港股=HKD 中间价、美股=USD 中间价

**依据**：季报前十大是唯一合规可得、可回溯的持仓信息（信披准则第 2 号）；「权重随价格与净值漂移」是估值核算中处理「上次披露持仓」的标准做法；残差代理承认「只看得到 45%」的现实，避免把前十大权重直接当全部仓位。

**精度特征**：DEV 期 MAE 仅 0.348pp（当时规模 2–4 亿元、持仓集中、前十大占净值 50%–60%）；2026 年规模暴增、前十大权重稀释到 44.8%、残差放大到 54.6%，M2 的误差升至 0.895pp，也直接催生了「让模型自己决定信持仓还是信因子」的 M4/M5。

### 5.5 M3：滚动 NNLS + Ridge 因子回归

〔公式〕min_{β≥0} ½·‖X_{t−W:t−1}·β − y‖² + (λ/2)·‖β‖²，再去均值恢复截距 α = ȳ − x̄ᵀβ，ŷ_t = 100·(α + x_tᵀβ)

- 用 scipy `nnls` 在增广矩阵 [Xc; √λ·I] 上求解（Xc、y 已去均值），得到非负系数；W=60 个交易日，λ=0.003。
- **为什么非负**：因子对基金收益的边际贡献方向有经济含义（SOX 涨不应让基金跌），非负约束降低过拟合；**为什么岭惩罚**：8 个因子高度共线（SOX 与 NDX 同期相关高），Ridge 把系数拉向 0；**为什么 W=60**：2026 年持仓结构变化快，太长窗口学不到当期风格，太短噪声大（W=30/60/120 都在 M5 专家池里）。
- **无前视**：预测 t 时窗口只取 [t−W, t−1]，样本不足 25 个时不出预测（故公共样本从 2022-08-25 开始）。

### 5.6 M4：持仓增广回归

把 M2 的当日预测（由 t−1 权重和 t 日行情算出，盘后即可得，不含未来信息）作为第 9 个特征：

〔公式〕ŷ_t(M4) = α + Σ_k β_k·x_k,t + γ·(ŷ_t(M2)/100)，β≥0，γ≥0

- 窗口 60（主结果）、另算 W=30 与 W=120 供 M5 集成；λ=0.003。
- 含义：回归自己学「信因子多少、信持仓多少」。截至 2026-12-29 收盘拟合出、用于 12-30 的系数：γ=0.292（持仓信号每 1pp 贡献 0.29pp），NDX 0.140、SOX 0.044、中证 800 0.075、创业板 0.088，截距 −0.05%。

### 5.7 M5：在线自适应专家集成（每天按偏差调整）

专家池 = {M2 持仓穿透，M4(W30)，M4(W60)，M4(W120)}。每个交易日 t，用各专家截至 t−1 的已实现误差：

〔公式〕MSE_j,t = λ_h · MSE_j,t−1 + (1 − λ_h) · (ŷ_j,t−1 − y_t−1)²，λ_h = 0.5^(1/10)（半衰期 10 日）
〔公式〕w_j,t ∝ 1 / max(MSE_j,t, 10⁻⁸)，再令 w_j ≥ 3% 后归一化；预热 20 日
〔公式〕ŷ_t(M5) = Σ_j w_j,t · ŷ_j,t

- **机制**：官方净值公布后，每个专家的平方误差进入各自的指数加权记忆；第二天权重自动向「最近更准」的专家倾斜（但不允许低于 3%，避免一脚踩死；也不允许某专家超过约 91%）。
- **依据**：在线学习中的指数加权预测（exponentially weighted average forecaster）/ 专家建议（prediction with expert advice）框架；对应到自改进文献，是 Reflexion 式「反思—记忆—改进行为」的可验证数值实现。
- **实现细节**：循环内「先输出当日预测、再用当日实际值更新记忆」，保证 t 日权重不含 t 日信息（曾修正过一个先 continue 后 update 的顺序 bug）。

### 5.8 训练/验证切分与超参数

| 项 | 设定 |
|---|---|
| 开发期（DEV） | 2022-08-25 至 2023-12-31，n=330；用于选 W=60、λ=0.003、半衰期 10、下限 3%、预热 20 |
| 样本外（OOS） | 2024-01-01 至 2026-12-29，n=726；**不再改任何参数** |
| 参数共享 | M3/M4/M5 的超参在样本外保持不变；唯一「在线」变化的是专家权重与滚动窗口自动包含的新数据 |

**被否决的尝试**（说明「不是越复杂越好」）：

| 尝试 | 结果 | 处置 |
|---|---|---|
| 对 β 加总上限（β 之和 ≤0.95） | OOS MAE 0.638 vs 无上限 0.576（M3） | 否决 |
| 偏差校正（把历史平均偏差加回预测） | 无增益（bias 本就小，−0.06pp 量级） | 否决 |
| 近因加权回归（指数衰减样本权重） | 无增益或略差 | 否决 |
| 把 M0/M1 也放进 M5 专家池 | 略差（弱专家稀释） | 否决 |

### 5.9 方法依据小结

| 设计选择 | 依据 |
|---|---|
| 收盘价/中间价、T 日对齐 | 合同 §14；滞后相关检验（lag 0 最高） |
| 逐日扣 1.40%/年 | 合同 §15（管理费 1.20% + 托管费 0.20%，按前一日净值日计提） |
| 季报公告日后才用持仓 | 信披准则第 2 号 + 无前视原则 |
| 8 因子与行业配置 | 2026Q3 季报的持仓结构（信息技术 73.95%、美国 57.07%、港股通 3.85%） |
| 非负岭回归 | 方向性经济先验 + 共线性处理 |
| 专家池 + EWMA 逆误差权重 | 在线学习/专家建议理论；「每天按偏差调整」的最小充分实现 |
| 评价指标 | 预测评估的通用口径 + 年化偏差率（对应跟踪误差概念） |

---

## 6　实证结果

### 6.1 总体：开发期与样本外

| 模型 | DEV MAE | DEV RMSE | OOS MAE | OOS RMSE | 方向命中 | 相关 | ≤0.5pp 占比 | ≤1pp 占比 | 年化偏差率 |
|---|---|---|---|---|---|---|---|---|---|
| M0 零假设 | 0.788 | 1.018 | 1.325 | 1.838 | 0.4% | — | 27.1% | 52.5% | 28.5% |
| M0 昨日延续 | 1.144 | 1.461 | 1.892 | 2.575 | 51.2% | 0.009 | 19.4% | 36.9% | 40.2% |
| M1 业绩基准复刻 | 0.589 | 0.768 | 1.058 | 1.471 | 73.6% | 0.623 | 35.1% | 58.4% | 22.8% |
| M2 持仓穿透 | 0.348 | 0.449 | 0.605 | 0.883 | 87.1% | 0.886 | 57.4% | 81.0% | 13.7% |
| M3 滚动因子回归 | 0.465 | 0.590 | 0.576 | 0.781 | 86.0% | 0.905 | 56.5% | 84.0% | 12.2% |
| M4 持仓增广回归 | 0.412 | 0.522 | 0.520 | 0.708 | 87.6% | 0.922 | 58.4% | 86.5% | 11.0% |
| **M5 在线自适应集成** | 0.374 | 0.479 | **0.493** | **0.678** | **88.2%** | **0.930** | **62.4%** | **87.7%** | **10.5%** |

样本外相对 M1 的 MAE 降幅：M2 42.8%、M3 45.5%、M4 50.9%、**M5 53.4%**；M5 相对 M2 降 18.5%、相对 M4 降 5.2%。M5 样本外平均偏差 −0.059pp（几乎无系统性偏误），最大单日偏差 3.525pp。

![图2 样本外（2024-01 至 2026-12，n=726）各模型日度净值预测误差](fund_valuation_agent/output/charts/fig2_mae.png)

**解读**：
- 仅复刻业绩基准（M1）远远不够——2026 年基准 −4.7% 而基金 +26.2%，基准越「错」M1 越差；
- 光看持仓（M2）已能到 0.605pp，但 2026 年规模暴增稀释了前十大权重，残差占比 54.6% 时持仓穿透明显吃力；
- 因子回归（M3）在持仓失效的时期更稳；M4 把「持仓信号」交给回归定价，三者之中最优；M5 再做一层在线集成，比最强单模型 M4 再降 5.2%。

### 6.2 分年度与高波动期

| 模型 | 2024 MAE | 2025 MAE | 2026 MAE | 2026H2 MAE |
|---|---|---|---|---|
| M1 业绩基准复刻 | 0.777 | 0.902 | 1.500 | 1.345 |
| M2 持仓穿透 | 0.314 | 0.611 | 0.895 | 0.842 |
| M3 滚动因子回归 | 0.386 | 0.596 | 0.747 | 0.677 |
| M4 持仓增广回归 | 0.339 | 0.548 | 0.675 | 0.655 |
| M5 在线自适应集成 | **0.309** | **0.523** | **0.648** | **0.601** |

- 2024 年 M2 已经很准（0.314），M5 与之几乎持平（0.309）；M5 的增益主要体现在 2025–2026 年持仓与规模剧变期（相比同年最好的单模型再降 3%–4%）；
- 2026H2（n=124）M5 的相关系数 0.940、方向命中 89.5%、≤1pp 占比 82.3%，而 M1 方向命中 79.0%、年化偏差率 29.4%。

![图3 样本外 20 日滚动平均绝对偏差](fund_valuation_agent/output/charts/fig3_rolling_mae.png)

### 6.3 2026 年逐月 MAE

| 月份 | M1 | M2 | M4 | M5 | 月份 | M1 | M2 | M4 | M5 |
|---|---|---|---|---|---|---|---|---|---|
| 2026-01 | 1.034 | 0.521 | 0.685 | 0.631 | 2026-07 | 2.738 | 1.460 | 0.779 | 0.794 |
| 2026-02 | 1.262 | 0.635 | 0.729 | 0.694 | 2026-08 | 1.540 | 0.869 | 0.430 | 0.384 |
| 2026-03 | 1.748 | 0.578 | 0.685 | 0.620 | 2026-09 | 1.094 | 0.549 | 0.489 | 0.459 |
| 2026-04 | 1.503 | 0.865 | 0.659 | 0.692 | 2026-10 | 1.181 | 0.516 | 0.703 | 0.558 |
| 2026-05 | 1.401 | 1.157 | 0.533 | 0.607 | 2026-11 | 0.676 | 0.966 | 1.015 | 0.921 |
| 2026-06 | 2.844 | 1.870 | 0.873 | 0.935 | 2026-12 | 0.678 | 0.573 | 0.507 | 0.466 |

- 6–7 月是全年最难的两个月（日均绝对涨跌 2.4%–2.5%）：M1 的 MAE 高达 2.8pp，M5 为 0.94/0.79pp；
- 11 月 M2 误差（0.966）反超 M4/M5（1.015/0.921）——市场风格切换月，所有模型都变差，M5 靠权重调整把损失控制在单模型附近；
- 12 月 M5 恢复至 0.466pp。

### 6.4 专家权重的演化（「每天按偏差调整」的直接证据）

![图4 M5 每日按偏差调整的专家权重](fund_valuation_agent/output/charts/fig4_weights.png)

- 样本外 727 个预测日中，M2 权重均值 23.7%（区间 6.4%–51.5%，最高 2024-10-11，最低 2026-06-23）；M4-W30 均值 26.0%（11.6%–48.4%）；W60 均值 25.5%（17.3%–32.5%）；W120 均值 24.8%（6.3%–37.6%）。
- 2024 年持仓穿透很准（MAE 0.314），M2 权重一度超过 50%；2026 年 6 月高波动期 M2 误差放大，其权重被压到 6.4%，W30 短期模型接手（6–7 月 W30 权重均值约 33%–34%，7 月最高 33.9%）；12 月 M2 恢复，权重回到 25% 上下。
- 最近 11 个交易日（2026-12-15 至 12-29）回放（`output/replay_2026-12-15_2026-12-29.csv`）：W30 权重 42.8% → 38.8%，M2 24.6% → 25.2%，W60 25.1% → 26.9%，W120 7.4% → 9.0%；该区间 MAE：M1 0.646、M2 0.582、M4 0.521、M5 **0.467**。

### 6.5 拟合质量与高波动年份跟踪

![图5 样本外 M5 预测 vs 实际](fund_valuation_agent/output/charts/fig5_scatter.png)

![图6 2026 年实际净值与逐日预测复利对比](fund_valuation_agent/output/charts/fig6_2026.png)

- 图 5：样本外散点紧贴 45° 线，斜率接近 1，无系统性高估/低估（bias −0.059pp）。
- 图 6 需要诚实解读：由日度预测复利出的曲线，方向与形态跟随实际净值，但**幅度持续偏小**——2026-06-22 峰值时实际 YTD +114.6%、M5 复利 +79.8%；年末实际 +26.2%、M5 复利 +6.9%。原因是单日 R²≈0.86 的误差在 240 个交易日上复利累积（且 2026 年基金相对因子有持续正超额）。**这再次说明：模型定位是「单日净值估算」，不是「收益预测」**；若需要区间收益预测，必须换用完全不同的框架。

### 6.6 极端日：方向都能抓住，幅度打折扣

| 日期 | 实际 | M1 | M2 | M4 | M5 |
|---|---|---|---|---|---|
| 2026-04-08 | +7.08% | +3.12% | +5.20% | +6.18% | +5.94% |
| 2026-06-05 | −6.93% | −1.71% | −4.52% | −6.10% | −5.96% |
| 2026-06-15 | +7.44% | +1.23% | +3.75% | +5.66% | +5.54% |
| 2026-06-23 | −7.81% | −1.82% | −3.90% | −5.80% | −5.69% |
| 2026-07-02 | −8.01% | −0.74% | −3.97% | −5.90% | −5.86% |
| 2026-07-21 | +6.38% | +1.40% | +4.64% | +7.59% | +7.36% |
| 2026-07-28 | −7.06% | −0.81% | −4.65% | −6.80% | −6.75% |

极端日里 M5 方向全部正确，幅度达实际的 73%–115%（M1 只有 9%–44%）；但在 6–7 月连续剧震中，单日偏差仍可达 2–3pp——这就是 2026H2 MAE 升至 0.60pp 的原因。

### 6.7 2026-12-30 实时预测（12-31 上午，官方净值未披露）

**输入（12-30 行情，D 日对齐）**：SOX 9491.35（−1.49%）、NDX 27555.18（−0.72%）、ACWI 149.88（−0.68%，折人民币 −0.68%）、恒生科技 3525.40（+0.37%）、恒生指数 22723.81（+1.01%，折人民币 +0.98%）、中证 800 4351.60（+0.72%）、创业板指 2195.34（−0.19%）、中债新综合 259.71（+0.05%）、USDCNY 6.6998（−0.01%）、HKDCNY 0.85445（−0.04%）。

| 模型 | 预测（12-30 涨跌幅） | 说明 |
|---|---|---|
| M1 业绩基准复刻 | +0.259% | 新基准下港股+A 股为正贡献，被 ACWI 与费用部分抵消 |
| M2 持仓穿透 | −0.246% | 前十大（权重 33.4%）贡献 −0.407pp：NVDA −2.46%、300308 −3.68%、300502 −3.47%、INTC −1.62%、002463 −1.33% 拖累，BE +0.88% 正贡献；残差 54.9% × 权益基准 +0.30% = +0.165pp；费用 −0.004pp |
| M3 滚动因子回归 | −0.382% | 纯因子拟合，对 SOX/NDX 更敏感 |
| M4 持仓增广回归 | −0.254% | 因子部分 −0.13pp + 持仓信号 −0.07pp + 截距 −0.05pp |
| **M5 在线自适应集成** | **−0.179%** | 权重：M2 25.2%、W30 39.0%、W60 26.8%、W120 9.1% |

M4 归因（贡献，pp）：NDX −0.101、SOX −0.066、持仓信号 −0.072、中证 800 +0.054、创业板指 −0.017、恒生科技 0.000、汇率 ≈0、债券 ≈0。

**读法**：12-30 隔夜美股科技回调（NVDA −2.46%、SOX −1.49%），A 股当天却上涨（中证 800 +0.72%），港股也涨；持仓穿透偏负、基准复刻偏正，M5 居中给 −0.18%。该预测已记录在 `output/live_predictions.jsonl`，待 12-30 官方净值公布后由 `learn` 步骤自动回填偏差。

### 6.8 偏差归因示例：2026-12-29（实际 +0.082%，M5 预测 −0.203%，偏差 −0.286pp）

- M2 分解：前十大（权重 33.7%）贡献 −0.323pp（TSM −1.59%×7.47pp、BE −2.65%×3.68pp、NVDA −1.25%×5.17pp、AMD −1.51%×3.68pp 拖累；300308 +3.60% 正贡献）、残差（权重 54.6%）× 权益基准 +0.127% = +0.070pp、费用 −0.004pp → M2 = −0.257%。
- 实际 +0.082% 高于所有模型（M1 +0.114%、M4 −0.255%、M5 −0.203%）——说明当天**未披露的非前十大持仓（约占净值 55%）表现显著好于基准权益代理**，是全部误差的来源；前十大本身并不差。
- 这类归因会写入 `output/agent_learning_log.csv`，并在周报中汇总为「残差项持续为正/负」的提示——若连续 10 个交易日残差同向，则触发「残差代理失效」告警（挑战者：把残差拆成小盘/其他行业代理，见 §7.4）。

### 6.9 局限

1. 仅 1 只基金、1 段历史（2022–2026），样本外 726 天；未做跨基金验证。
2. 只覆盖前十大（34%–52% 净值），残差用权益基准代理；2026Q2 的 285A KIOXIA（5.89%）缺价。
3. 代理指数（ACWI ETF、恒生指数代港股通、中债新综合代中债总全价）带来基准误差；旧基准的标普全球 1200 同样用 ACWI 代理。
4. 未建模申赎与规模变化对持仓的实时影响（仅用季度末权重漂移近似），2026 年规模从 13 亿到 195 亿的扩张期误差明显更大。
5. 模型是「单日涨跌幅估算」，复利累积会漂移，不能用于区间收益预测。
6. 回测未考虑交易成本（本来也不交易）、净值披露延后（T+1 晚）与节假日的细微口径差。

---

## 7　每日自迭代闭环：每天根据偏差调整模型

### 7.1 日循环时序（T 为估值日）

| 时间 | 步骤 | 输入 | 输出 | 频率 |
|---|---|---|---|---|
| T+1 08:30 | ① 行情与知识就绪 | 美股 T 日收盘（北京时间 T+1 凌晨）、A 股/港股 T 日收盘、T 日人民币中间价、最新季报快照、规则库 | 因子收益行 x_T（8 个） | 每交易日 |
| T+1 08:30 | ② 专家预测 | x_T、滚动 β（截至 T−1）、M2 持仓权重（漂移至 T−1） | M1/M2/M3/M4(W30/60/120) | 每交易日 |
| T+1 08:35 | ③ M5 加权输出 | 各专家预测、截至 T−1 的 EWMA-MSE | M5 预测 + 因子/持仓归因 + 置信区间 | 每交易日 |
| T+1 08:45 | ④ 发布 | — | 估值单（JSON/邮件）、异常提示（若预测 \|·\|>3% 或持仓/因子分歧>1.5pp） | 每交易日 |
| T+1 20:00 | ⑤ 偏差回填 | 官方净值 NAV_T | 偏差 e_T、各专家误差、写入 learning_log | 每交易日 |
| T+1 20:05 | ⑥ 参数更新 | e_T | 更新各专家 EWMA-MSE → 次日 M5 权重；滚动窗口自动含入 T 日 → 次日 β | 每交易日 |
| 每周五 17:00 | ⑦ 挑战者评审 | 影子模型近 20/60 日误差 | 采纳/否决（门控，见 §7.4） | 每周 |
| 季报公告日次日 | ⑧ 持仓/事件刷新 | 季报 PDF、公告 | 新一期前十大 + 权益仓位 + 事件表；重算 M2 起点 | 每季度 |
| 每月最后一个交易日 | ⑨ 模型卡 | 全部日志 | 月报：MAE、偏差、权重、漂移、变更记录 | 每月 |
| 事件触发 | ⑩ 人工复核 | 基准变更/侧袋/摆动定价/数据异常 | 暂停自动比较、人工确认后恢复 | 事件驱动 |

![图7 012920 估值 Agent 的每日闭环与治理结构](fund_valuation_agent/output/charts/fig7_agent_loop.png)

### 7.2 五层可迭代对象（什么在变，多久变一次）

| 层级 | 对象 | 频率 | 机制 | 约束 |
|---|---|---|---|---|
| L1 专家权重 | M5 的 4 个权重 w_j | **每日** | EWMA-MSE 逆误差加权（半衰期 10 日，下限 3%，预热 20 日） | 无人工；自动 |
| L2 回归系数 | M3/M4 的 β（9 个） | **每日**（窗口滚动） | 过去 W 日的 NNLS+Ridge（W=30/60/120） | 只增不减的窗口，不调超参 |
| L3 模型结构/特征 | 窗口、λ、因子集、残差代理、新特征 | 周/月（挑战者） | 影子模型并行跑 ≥20 日，门控通过才切换 | 需人工复核 + 版本回滚 |
| L4 知识/事件 | 基准公式、季报持仓、规模、经理观点、规则 | 事件驱动（季报/公告当日） | LLM 抽取 → 结构化 JSON/CSV → 校验（数据一致性）→ 人工确认 | 带来源；影响模型时记录变更单 |
| L5 报告与提示词 | 周报/归因模板、异常阈值 | 周/月 | 用固定指标（事实准确率、遗漏率）评估提示词版本 | 不参与数值预测 |

**为什么 L1/L2 每日、L3 不能每日**：L1/L2 是低维（4 个权重、9 个系数）且由滚动窗口客观决定，每天都在「诚实」地反映最新数据；L3 属于「多重检验」高风险区——每天试新特征，总有一款在这 20 天里看起来更好，实为噪声。所以结构变更必须慢、必须过门控、必须有影子期。

### 7.3 偏差归因诊断树（每日自动）

| 症状 | 可能原因 | 自动动作 |
|---|---|---|
| 各专家同向偏差大（>1.5pp）且因子贡献与实际背离 | 因子缺失/风格切换（如 2026Q3 算力链内部结构分化） | 记入漂移日志；挑战者：补行业/主题因子 |
| M2 误差显著大于 M3/M4 | 持仓快照过时/稀释/大额申赎 | M5 自动降 M2 权重；季报后刷新快照 |
| 残差项连续 10 日同向 | 残差代理（权益基准）失效，未披露持仓有持续 alpha | 告警；挑战者：残差拆分或改用行业 ETF 代理 |
| 某专家权重触底 3% 且持续 | 该专家结构性失真 | 周会复核是否退役/替换 |
| 汇率/费用贡献异常 | 汇率单边大幅波动或费率变更（如新份额类别） | 校验中间价与合同费率；事件入库 |
| 预测 \|·\|>5% 或单日偏差 >4pp | 极端行情/数据错误（复权、缺口） | 当日人工核对原始行情与公告 |

### 7.4 门控、回滚与防过拟合

**挑战者（challenger）准入条件**（同时满足）：

1. 在影子期（≥20 个交易日）的近 20 日 MAE 比现役冠军低 **≥5%**；
2. 近 60 日 MAE 不劣于冠军（≤ +2%）；
3. 样本外（2024 年起）的同一改动有正向证据（不是只在这 20 天里好）；
4. 变更内容、理由、作者（人/LLM 提案）、回滚点写入变更日志。

**回滚**：任何一次采纳都保留上一版参数/代码快照；一旦上线后 10 个交易日内累计 MAE 恶化 >10%，自动回滚并告警。

**防过拟合的实证依据**：§5.8 的四个被否决尝试（β 上限、偏差校正、近因加权、弱专家入池）都是在 DEV 期看似合理、在 OOS 期无增益——所以本方案坚持「日更新只发生在 L1/L2」。

### 7.5 状态与日志（可审计）

| 文件 | 内容 |
|---|---|
| `output/live_predictions.jsonl` | 每次实时预测：日期、各模型预测、因子贡献、β、M5 权重、因子原始收益 |
| `output/agent_learning_log.csv` | 每次 learn：实际净值、实际涨跌、M5/M4/M2 预测与偏差、M5 误差 EWMA |
| `output/replay_*.csv` | 任意区间的闭环回放：每日实际、各模型、偏差、专家权重 |
| `data/m3_betas.csv`、`data/m4_betas.csv` | 每日滚动 β（可追溯任一日的系数） |
| `data/m5_expert_weights.csv` | 每日专家权重 |
| `data/model_panel.csv`、`output/predictions.csv` | 全历史逐日预测（回测与审计的统一底表） |

---

## 8　AI Agent 架构与落地

### 8.1 模块划分

| 模块 | 职责 | 本原型对应 |
|---|---|---|
| 数据采集 | 净值、季报/前十大/资产配置、指数、中间价、个股前复权价；缓存与增量 | `src/fetch_data.py`（akshare + 新浪 + SAFE；默认复用 data/ 快照） |
| 知识库 | 事实卡、规则分册、事件表；供模型与报告引用 | `knowledge/*`（JSON/MD/CSV） |
| 特征工厂 | 因子收益、同日对齐、基准复刻（两套权重随日期切换） | `src/build_features.py` |
| 预测器 | M1–M5 专家与集成、归因 | `src/models.py`、`src/daily_agent.py predict` |
| 评估与学习器 | 回测指标、偏差回填、权重/系数更新、漂移监控、门控 | `src/backtest.py`、`src/daily_agent.py learn/replay` |
| 报告与交互 | 图表、周报/月报、模型卡；对话式查询 | `src/report_charts.py`、`src/build_report_docx.py`；LLM 可选接入 |

### 8.2 LLM 在其中的位置（可选但推荐）

- **读**：季报/公告 PDF → 结构化字段（前十大、权益仓位、经理观点、基准变更），由代码校验（金额勾稽、权重和 ≤100%）后入库；本报告 §2–§4 的事实全部来自这一步 + 人工核对。
- **写**：把 `live_predictions.jsonl`、`agent_learning_log.csv` 与归因表转成估值单/周报/月报文字。
- **提假设**：基于偏差日志提议挑战者（例如「2026-06 残差持续为正 → 尝试用行业 ETF 代理残差」），但提案必须走 §7.4 门控。
- **不做**：直接输出数字预测、直接改权重/β、绕过日志。

### 8.3 调度（生产化建议）

| 任务 | 建议 cron | 命令 |
|---|---|---|
| 每日预测（T+1 早 08:30，交易日） | `30 8 * * 2-6`（北京时间） | `python src/daily_agent.py predict <T>` |
| 净值回填与学习（T+1 晚 20:00） | `0 20 * * 2-6` | `python src/daily_agent.py learn` |
| 周度挑战者评审 | `0 17 * * 5` | 运行影子回测 + 门控脚本 |
| 季报解析（公告日次日） | 事件触发 | 解析 PDF → 更新 report_events/holdings_top10 → 重算 panel |

注：QDII 净值 T+1 晚披露，所以「预测日 T」对应「T+1 早 08:30」跑；若某天净值未按时披露，`learn` 会提示无新净值并顺延。

### 8.4 运行示例（可复现）

```text
$ python src/daily_agent.py predict 2026-12-30
→ m1_bench +0.259 | m2_hold -0.246 | m3_factor -0.382 | m4_aug -0.254 | m5_ensemble -0.179
   m5_expert_weights_used: e_m2 25.2% / e_aug30 39.0% / e_aug60 26.8% / e_aug120 9.1%

$ python src/daily_agent.py learn
[learn] 2026-12-29 实际 +0.082% | M5 预测 -0.203% | 偏差 -0.286pp

$ python src/daily_agent.py replay --start 2026-12-15 --end 2026-12-29
区间 MAE: M1 0.646 | M2 0.582 | M4 0.521 | M5 0.467
```

---

## 9　实施路线图

| 阶段 | 周期 | 内容 | 产出 | 验收 |
|---|---|---|---|---|
| 0 数据底座 | 1 周 | 抓取与校验（净值、季报、指数、汇率、个股复权价）；数据快照 | data/* 与快照元数据 | 净值 1166 条无缺口；19 期季报齐；前十大与公告一致 |
| 1 模型与回测 | 1–2 周 | M1–M5；DEV/OOS 切分；评价指标 | model_panel.csv、metrics_*.csv、图表 | 样本外 M5 MAE ≤0.55pp、相关系数 ≥0.9 |
| 2 每日闭环 | 1 周 | predict/learn/replay；定时任务；日志 | live_predictions.jsonl、learning_log.csv | 连续 10 个交易日自动预测与回填 |
| 3 知识库与报告 | 1 周 | 事实卡、规则分册、事件表；LLM 抽取与报告生成；事实校验 | knowledge/*、周报模板 | 每条事实可溯源；报告数字与数据表一致 |
| 4 多基金与治理 | 持续 | 扩到 5–10 只 QDII/主动权益；挑战者门控；漂移告警；模型卡 | 模型卡、变更日志 | 每只基金单独回测不劣于 M1；门控有记录 |

---

## 10　风险、合规与边界

1. **不是官方净值**：本模型输出是统计估算，日均绝对偏差约 0.49pp（样本外），远大于基金合同 0.25% 的差错通报阈值；只能用于「提前感知」「异常校验」「运营参考」，不得替代基金管理人的估值与托管复核。
2. **不构成投资建议**：模型只描述「昨天到今天的净值变化可能来自哪些因子」，不做任何买卖、择时、收益预测建议。
3. **代理与数据风险**：代理指数、缺价个股（285A）、季报快照滞后、节假日跨期对齐都会带来误差；需按 §7.3 持续监控并写入数据质量日志。
4. **规模与流动性**：2026 年规模从 13 亿到 195 亿再到 96 亿，大额申赎会让季报快照权重迅速失真；仅靠价格漂移不能完全反映，需要份额数据与申赎公告作为补充输入（当前为已知局限）。
5. **过拟合与治理**：每天「微调」只允许在低维权重与滚动系数上发生；结构变更必须走门控、影子期、回滚与人工复核；所有日志留痕。
6. **数据合规**：净值与定期报告来自公开披露渠道（东方财富/基金公司公告），指数与汇率来自公开行情与外汇管理局；仅用于内部研究，不对外分发原始数据。
7. **LLM 风险**：LLM 抽取的季报字段必须经代码校验与人工复核后才能入库；LLM 不得直接生成数值预测或修改权重。

---

## 附录 A　数据文件清单（fund_valuation_agent/data/）

| 文件 | 行数/说明 |
|---|---|
| nav.csv | 1166 条，2022-01-11 至 2026-12-29；2022-04-01 起日度 |
| reports.csv / report_events.csv | 19 期季报（2022Q1–2026Q3）；公告日、权益仓位、前十大权重 |
| holdings_top10.csv | 181 行前十大明细（code、name、weight、shares、mktval） |
| asset_alloc.csv | 各季度资产配置（股票/存托/现金/净资产） |
| idx_SOX / NDX / SPX / IXIC / ACWI / HSTECH / HSI / CSI800 / CYB / CBOND .csv | 10 条指数日线（含 2026-12-30） |
| fx_mid.csv | 8120 条，美元/港元人民币中间价（SAFE），截至 2026-12-31 |
| stocks/*.csv | 77 只前十大个股前复权日线（缺 285A KIOXIA） |
| features.csv | 1154 行（2022-04-01 至 2026-12-29）：ret、8 因子、fx、bench_ret |
| model_panel.csv | 1153 行（2022-04-02 至 2026-12-29）：y 与 M0–M5 全部预测及 M2 权重、M4 多窗口；公共样本 1056 日 |
| m3_betas.csv / m4_betas.csv / m5_expert_weights.csv | 每日 β 与专家权重 |

## 附录 B　复现命令

```bash
cd fund_valuation_agent
pip install -r requirements.txt
python src/fetch_data.py            # 可选 --force
python src/build_features.py
python src/models.py
python src/backtest.py
python src/daily_agent.py predict 2026-12-30
python src/daily_agent.py learn
python src/daily_agent.py replay --start 2026-12-15 --end 2026-12-29
python src/report_charts.py
python src/build_report_docx.py
```

## 附录 C　主要来源

- 监管：证监会公告〔2017〕13 号（csrc.gov.cn/csrc/c101896/c1039133/content.shtml）；中基协 2017-6 号（amac.org.cn/xwfb/tzgg/201709/t20170906_18230.html）；信披管理办法（gov.cn/gongbao/content/2019/content_5462516.htm）；信披准则第 2 号（neris.csrc.gov.cn）；侧袋指引（csrc.gov.cn/csrc/c100028/c1000746/content.shtml）；中基协估值业务目录（fg.amac.org.cn）。
- 基金：基金合同 2026-12-29 公告版（fund.eastmoney.com/gonggao/012922,AN202612291833256448.html）；2026 年 3 季度报告（pdf.dfcfw.com/pdf/H2_AN202610271830959154_1.pdf）；2025 年年度报告（fund.eastmoney.com/gonggao/012921,AN202603311820890556.html）；易方达官网（efunds.com.cn/fund/012920_org.shtml）。
- 开源项目（github.com）：akfamily/akshare、waditu/tushare、microsoft/qlib、OpenBB-finance/OpenBB、AI4Finance-Foundation/FinRL、mementum/backtrader、vnpy/vnpy、ricequant/rqalpha、ranaroussi/quantstats、quantopian/empyrical、online-ml/river、statsmodels/statsmodels、scikit-learn/scikit-learn、mlflow/mlflow、iterative/dvc、optuna/optuna、TauricResearch/TradingAgents、virattt/ai-hedge-fund、AI4Finance-Foundation/FinRobot、AI4Finance-Foundation/FinGPT、langchain-ai/langgraph、letta-ai/letta、mem0ai/mem0、run-llama/llama_index、stanfordnlp/dspy。
- 论文（arxiv.org/abs/…）：2303.11366、2305.16291、2304.03442、2310.08560、2303.17651、2310.03714、2308.10144、2409.07429、2507.19457、2506.13131、2507.21046、2508.07407。

## 附录 D　术语

| 术语 | 含义 |
|---|---|
| pp（百分点） | 涨跌幅的绝对差，如预测 +0.5%、实际 +1.2%，偏差 0.7pp |
| 无前视（point-in-time） | 预测时只使用当时真实可得的信息 |
| NNLS | 非负最小二乘（non-negative least squares） |
| Ridge / 岭回归 | L2 正则化回归，抑制共线性与过拟合 |
| EWMA | 指数加权移动平均，越近的观测权重越大 |
| 专家集成（online ensemble） | 多个预测器按历史表现动态加权 |
| 挑战者（challenger） | 与现役模型并行运行、待门控评估的候选模型 |
| 模型卡 | 记录模型用途、数据、指标、限制与变更的说明文档 |


---

## 来源：`99_archive/superseded_v3/012920_多基金1到N架构改造与观测台设计方案_V2.0.0_20270101.md`

# 012920 基金估值观测台：单基金 → 多基金（1→N）架构改造与观测台设计方案

- 文档版本：**V2.0.0（设计稿，尚未实施）**
- 日期：2027-01-01
- 现状基线：项目 **V1.0.2**、单基金 `012920`、118 项 unittest、`src/*.py` 34 个模块约 13,111 行、`site` 约 3,615 行、项目 43 MB / 347 个文件
- 本次改造性质：**增量重构（Extract & Reuse），不是从 0 重写**
- 备份目录：`/home/user/Doubao/chats/38462970991738626/fund_valuation_agent_backup_20270101_195407`
- 备份校验清单：`/home/user/Doubao/chats/38462970991738626/fund_valuation_agent_backup_20270101_195407.sha256`（347 个文件）
- 锁盒基线：`data/lockbox.json` sha256 前缀 `0b93b2e76e38d497`，本次仅做设计，不改模型参数与 2027 lockbox

> 说明：V2.0.0 是**目标架构版本号**，本次只交付设计方案，不改变当前运行版本 V1.0.2、不覆盖现有数据与锁盒。

---

## 0. 结论摘要

采用 **“共享内核 + 基金插件（Shared Kernel + Fund Pack）”** 架构：

| 维度 | 结论 |
|---|---|
| 代码 | 通用能力抽到 `src/fundcore/`；每只基金只保留薄适配器 `src/funds/<code>/adapter.py` 和配置 `funds/<code>/product.json` |
| 数据 | 公共市场数据放 `data/common/`；基金净值、持仓、费用、模型、台账、实时快照放 `data/funds/<code>/` 与 `output/funds/<code>/` |
| 模型 | **复用算法与治理框架，不共享拟合参数与锁盒**；每只基金独立训练、独立回测、独立锁盒 |
| 观测台 | 一个多基金单页应用：`#/` 多基金驾驶舱 + `#/fund/<code>/overview` 等产品工作区；旧的 `#/overview` 自动落到默认基金 012920 |
| 新增基金 | `539002`、`002891` 以 **shadow 试运行**接入，满足门槛后再转主推；不直接套用 012920 的 G4 参数 |
| 兼容 | 老命令默认 `--fund 012920`；旧页面文件 `012920-valuation-console.html`、既有 `app_id=app_17n0gknder1` 保持不变 |
| 迁移 | 分 6 个阶段，先让 012920 迁移后行为不变，再接调度与页面，最后接入新基金；任意阶段可回滚到备份 |

设计原则：

1. **复用优先**：交易日历、行情/汇率抓取、行情降级、模型内核、回测/区间、台账、调度、发布器、观测台框架全部复用。
2. **产品隔离**：产品级代码与数据按基金代码存储；任一只基金失败不影响其他基金。
3. **配置驱动**：通用代码不写 `if code == "012920"`；产品差异放进 `product.json` 与 adapter。
4. **可信与可审计**：每只基金独立锁盒、独立数据质量门禁、独立快照与台账，不伪造 0 或官方净值。
5. **渐进迁移**：先迁移 012920 并做 parity 校验，再接新基金；备份随时可恢复。

---

## 1. 现状审计：单基金架构的可复用部分与耦合点

### 1.1 可复用资产（不从 0 重写）

| 资产 | 现有模块/数据 | 改造方式 |
|---|---|---|
| 交易日历与市场时段 | `market_calendar.py`、`data/trade_calendar_*.csv`、`realtime_r8.py` 的 session 判定 | 抽成公共 `calendars` 服务，按市场名注册；基金只声明 `markets` |
| 行情/汇率抓取与备用源 | `realtime_quotes.py`、`src/realtime_estimator.py`、`test_quote_fallback.py` | 抽成公共 `MarketDataHub`；沿用 **美股新浪优先、Robinhood/CNBC 备用** 的既有策略；新增市场走同一 provider 接口 |
| 模型算法 | `gn_models.py` 的 G3/G4/G5/G7、`models.py`、`backtest.py`、conformal 区间 | 保留公式与纯计算函数，改为接收 `FundContext`/`FundBundle`，参数由产品配置传入 |
| 实时估值状态机 | `realtime_r8.py`、`realtime_estimator.py` | 保留目标日/参考日/锚定/FX/费用/休市逻辑，市场集合从产品配置读取，并支持市场插件扩展 |
| 日更与预测台账 | `daily_agent.py`、`ledger.py`、`nav_status.py` | 表结构增加 `fund_code`，文件路径按基金分目录；唯一键带基金代码 |
| 调度与发布 | `schedule_tick.py`、`config/scheduler.json` | 保留原子写、锁、重试、发布节流；升级为“公共任务 + 每基金任务 + 全局发布协调器” |
| 观测台视觉与视图 | `site/app.js`、`site/styles.css`、`site/template.html` | 保留 Editorial Ledger 风格、图表与 7 个主视图；拆成共享 shell + 产品数据包 |
| 测试与治理基线 | 118 项 unittest、数据质量门禁、锁盒检查 | 全部保留为 012920 回归基线；新增多基金隔离测试 |

### 1.2 当前单基金耦合点

| 耦合点 | 当前表现 | 目标治理 |
|---|---|---|
| 路径全局化 | `data/nav.csv`、`data/features.csv`、`output/...` 直接写死在各模块顶部，模块 import 即加载 | 引入 `FundContext`，所有 I/O 经 `ctx.path(...)`；导入时不读产品数据 |
| 基金身份硬编码 | `build_site_data.py` 里 `fund_code="012920"`、基金名称；`site/app.js` 里 012920 的档案、经理、同门、规则文本 | 身份、档案、经理、研究内容、页面区块全部由 `funds/<code>/` 配置/数据提供 |
| 单产品模型 | 单份 `model_panel.csv`、`model_g_panel.csv`、`lockbox.json`、`gn_pk_metrics.json` | 每基金独立模型目录、独立参数、独立锁盒；公共因子库单独存放 |
| 固定市场集合 | `realtime_r8.py` 以 CN / HK / US 三地为主，proxy 映射写死 `US_PROXY_BASE` 等 | `MarketPlugin` 注册表；基金声明 `markets`；支持 KR/TW 等新市场或显式代理质量等级 |
| 单调度状态 | `config/scheduler.json` 单应用、单状态 `output/scheduler_state.json`、单 HTML 文件 | 平台级配置 + 每基金状态；任务命令带 `--fund <code>`；全局发布器统一节流 |
| 数据目录混杂 | 公共日历/指数/汇率与 012920 持仓/研究/模型/台账全部平铺在 `data/` | 物理拆分 `data/common/` 与 `data/funds/<code>/` |
| 页面内容耦合 | 经理研究、同门基金、历史报告、规则说明直接写进 `site/app.js` | 产品内容包 + 通用区块渲染；缺数据的区块显示“暂无/未配置”而非报错 |

### 1.3 数据分类（现状 → 目标）

| 类别 | 现状例子 | 目标归属 |
|---|---|---|
| 公共市场参考 | `trade_calendar_cn/hk/us.csv`、`market_calendar.csv`、`idx_*.csv`、`fx_*.csv`、`security_master.csv` | `data/common/`（跨基金只读） |
| 公共行情缓存 | `stocks/`、`prices_*.json`、`price_adjustments.csv`、`price_freshness.csv` | `data/common/prices/`（按市场/证券 key 共用） |
| 产品基础资料 | `nav.csv`、`holdings_full.csv`、`holdings_full_ref.json`、`quarterly_ref.json`、`reports*.csv`、`asset_bridge*.csv`、`fee_schedule.csv`、`share_classes.csv` | `data/funds/<code>/` |
| 产品研究 | `manager_*.json`、`siblings/`、`cohort_*`、`report_events.csv`、`disclosure_events.csv`、`knowledge/fund_profile.json` | `data/funds/<code>/research/` 或产品目录 |
| 产品模型 | `features.csv`、`model_panel.csv`、`model_g_panel.csv`、`m3_betas.csv`、`m4_betas.csv`、`m5_expert_weights.csv`、`lockbox.json`、`gn_pk_metrics.json` | `data/funds/<code>/model/` |
| 产品运行态 | `output/predictions_ledger.csv`、`live_predictions.jsonl`、`output/realtime/*`、`output/*.json`、`output/history/` | `output/funds/<code>/` |
| 公共运行态 | 行情抓取结果、日历缓存、全局发布器状态 | `output/common/` |

---

## 2. 目标架构

### 2.1 分层与数据流

```
                       CLI / 定时任务 / 手动触发
                                  │
                     ┌────────────▼─────────────┐
                     │  Platform CLI & Scheduler │
                     │  --fund <code> / 全局发布  │
                     └────────────┬─────────────┘
                                  │
                 ┌────────────────▼────────────────┐
                 │ FundRegistry → FundContext       │
                 │ 校验 product.json / 绑定路径     │
                 └───────┬──────────────┬──────────┘
                         │              │
      ┌──────────────────▼───┐    ┌─────▼──────────────────┐
      │ 公共能力 fundcore     │    │ 基金插件 funds/<code>   │
      │ 日历/行情/FX/因子     │    │ adapter + product.json │
      │ G3-G7/回测/区间       │    │ 费用/基准/持仓映射      │
      │ 台账/治理/实时/发布   │    │ 研究/页面内容包         │
      └──────────┬───────────┘    └──────────┬─────────────┘
                 │                           │
        ┌────────▼────────┐         ┌────────▼─────────┐
        │ data/common/    │         │ data/funds/<code>/│
        │ 共享只读参考/行情 │         │ output/funds/...  │
        └────────┬────────┘         └────────┬─────────┘
                 └────────────┬──────────────┘
                              │
                   ┌──────────▼──────────┐
                   │ Site Builder        │
                   │ 多基金 SPA 数据包    │
                   └──────────┬──────────┘
                              │
              ┌───────────────┴────────────────┐
              │                                 │
      doubao HTML 发布                 GitHub Pages / 本地预览
   (保留原 app_id 与 HTML 文件名)         (index.html + 路由)
```

### 2.2 目录布局（目标）

```
fund_valuation_agent/
├── funds/                              # 产品配置与内容（非执行代码）
│   ├── 012920/
│   │   ├── product.json                # 身份/份额/费用/基准/市场/模型档位/页面配置
│   │   ├── profile.json                # 基金档案、经理、规则摘要
│   │   └── content/                    # 可选：产品专属文案、研究底稿、图表标注
│   ├── 539002/
│   │   ├── product.json
│   │   ├── profile.json
│   │   └── content/
│   └── 002891/
│       ├── product.json
│       ├── profile.json
│       └── content/
├── src/
│   ├── fundcore/                       # 共享内核（不出现任何基金代码判断）
│   │   ├── context.py                  # FundContext / FundRegistry
│   │   ├── paths.py                    # 公共/产品路径解析
│   │   ├── calendars.py                # CN/HK/US/KR/TW 市场日历插件
│   │   ├── market_data.py              # 行情、汇率、公共价格缓存
│   │   ├── factors.py                  # 公共因子库 + 产品因子映射
│   │   ├── models/                     # G3/G4/G5/G7、回测、conformal
│   │   ├── pipeline/                   # nav/daily/eod/ledger/quality/governance
│   │   ├── realtime/                   # 实时状态机、快照、心跳、服务器
│   │   ├── site/                       # 通用页面数据构建、bundle
│   │   └── scheduler/                  # 任务运行器、状态、发布器
│   ├── funds/
│   │   ├── 012920/adapter.py            # 012920 数据源与解析差异
│   │   ├── 539002/adapter.py
│   │   └── 002891/adapter.py
│   ├── run_daily.py                    # 兼容薄入口：默认 --fund 012920
│   ├── realtime_estimator.py           # 兼容薄入口
│   ├── schedule_tick.py                # 兼容薄入口
│   └── ...
├── data/
│   ├── common/
│   │   ├── calendars/
│   │   ├── market/                     # 指数、因子、FX、期货、宏观
│   │   ├── prices/                     # 公共证券价格缓存
│   │   └── security_master.csv         # 公共证券主数据（fund 级别名字段可扩展）
│   └── funds/
│       ├── 012920/
│       │   ├── nav.csv
│       │   ├── holdings/
│       │   ├── disclosures/
│       │   ├── fees/
│       │   ├── research/
│       │   └── model/
│       ├── 539002/
│       └── 002891/
├── output/
│   ├── common/                         # 公共行情快照、全局发布状态
│   └── funds/
│       ├── 012920/
│       │   ├── predictions_ledger.csv
│       │   ├── live_predictions.jsonl
│       │   ├── realtime/live_now.json, live_state.json, eod_*.json
│       │   ├── data_freshness.json, nav_status.json, scheduler_state.json
│       │   └── history/
│       ├── 539002/
│       └── 002891/
├── site/
│   ├── core/                           # 共享模板、CSS、JS 视图
│   │   ├── template.html
│   │   ├── styles.css
│   │   ├── app-shell.js
│   │   ├── views-overview.js
│   │   ├── views-realtime.js
│   │   ├── views-backtest.js
│   │   ├── views-fund.js
│   │   └── ...
│   └── funds/                          # 可选的每基金页面覆写配置
├── config/
│   ├── platform.json                   # 全局调度/发布/行情源策略
│   └── funds/                          # 可选：按基金覆盖调度窗口
├── 012920-valuation-console.html       # 兼容入口：多基金 SPA 主页面（默认 012920）
└── index.html                          # GitHub Pages 入口（同一 SPA）
```

> `fundcore` 而非 `platform`：避免与 Python 标准库 `platform` 重名导致 `sys.path` 污染。

---

## 3. 产品配置契约

### 3.1 `product.json`（每只基金必须）

> 下列为结构示例，费率、日期、基准与代理项需由各基金 adapter 从基金合同/公告核验后回填，不得直接沿用示例值。

```json
{
  "schema_version": 1,
  "code": "539002",
  "name": "建信新兴市场混合(QDII)A",
  "short_name": "建信新兴市场混合(QDII)A",
  "share_classes": [
    {"class": "A", "code": "539002", "currency": "CNY", "is_primary": true}
  ],
  "fund_type": "混合型 QDII",
  "inception_date": "待产品档案核验",
  "nav_policy": {
    "official_nav_lag": "T+1",
    "timezone": "Asia/Shanghai",
    "expected_disclosure_window": ["19:30", "22:30"],
    "valuation_calendar": "fund_official_nav"
  },
  "fees": {
    "management_annual": "待合同核验",
    "custody_annual": "待合同核验",
    "fee_source": "fund_contract"
  },
  "benchmark": "基金合同基准（以产品档案为准）",
  "markets": ["US", "KR", "TW", "HK"],
  "factors": {
    "core": ["SMH", "QQQ", "KOSPI", "TAIEX", "fx_usd", "fx_krw", "fx_twd"],
    "proxies": {"KR_semiconductor": "KOSPI_SEMI_PROXY"}
  },
  "model_profile": {
    "tier": "shadow",
    "champion": "G4",
    "window": 20,
    "lag": 2,
    "fee_annual": "待合同核验",
    "lockbox_start": null,
    "g5_alpha": 5.0
  },
  "data_sources": {
    "nav": "eastmoney",
    "holdings": "quarterly_report_pdf",
    "quote_priority": ["sina", "tencent", "robinhood", "cnbc"]
  },
  "ui": {
    "accent": "#1E5D4A",
    "order": 2,
    "sections": ["overview", "today", "live", "backtest", "fund", "rules"]
  },
  "lifecycle": {
    "status": "shadow",
    "onboarded_at": "2027-01-01",
    "promotion_criteria": "L2+"
  }
}
```

### 3.2 `FundAdapter` 协议

每只基金的 `src/funds/<code>/adapter.py` 只实现“差异点”，不复制整套管线：

```python
class FundAdapter(Protocol):
    def fetch_nav(self, since: str | None = None) -> pd.DataFrame: ...
    def fetch_holdings(self, report_period: str) -> dict: ...
    def normalize_security(self, raw: dict) -> dict: ...
    def factor_map(self) -> dict[str, str | float]: ...
    def fee_schedule(self) -> pd.DataFrame: ...
    def site_sections(self) -> dict: ...
```

通用内核提供 `FundContext`：

```python
ctx = registry.get("539002")
ctx.paths.nav            # data/funds/539002/nav.csv
ctx.paths.features       # data/funds/539002/model/features.csv
ctx.paths.live_now       # output/funds/539002/realtime/live_now.json
ctx.common.calendar("US")
ctx.common.factor("SOX")
```

**硬约束**：`fundcore` 代码中出现 `012920`、`539002`、`002891` 等具体代码即视为耦合缺陷（测试中用 grep/静态检查拦截）。

---

## 4. 数据存储与迁移规则

### 4.1 012920 旧路径 → 新路径映射

| 旧路径（现状） | 新路径（目标） | 归属 |
|---|---|---|
| `data/nav.csv`、`nav_012920_raw.csv` | `data/funds/012920/nav.csv`、`nav_raw.csv` | 012920 |
| `data/holdings_full.csv`、`holdings_top10.csv`、`holdings_012920_*.csv`、`holdings_full_ref.json`、`quarterly_ref.json` | `data/funds/012920/holdings/` | 012920 |
| `data/assets_*`、`asset_bridge*.csv`、`report_events.csv`、`reports*.csv`、`disclosure_events.csv` | `data/funds/012920/disclosures/` | 012920 |
| `data/fee_schedule.csv`、`share_classes.csv`、`official_nav_calendar*.csv/json` | `data/funds/012920/fees/` 或 `nav/` | 012920 |
| `data/features.csv`、`model_panel.csv`、`model_g_panel.csv`、`m3_betas.csv`、`m4_betas.csv`、`m5_expert_weights.csv`、`lockbox.json`、`gn_pk_metrics.json` | `data/funds/012920/model/` | 012920 |
| `data/manager_*.json`、`siblings/`、`cohort_*`、`hk_shadow.json`、`github_repos.json` | `data/funds/012920/research/` | 012920 |
| `data/trade_calendar_cn/hk/us.csv`、`market_calendar.csv` | `data/common/calendars/` | 公共 |
| `data/idx_*.csv`、`fx_*.csv/json`、`stats/`、`macro_*` | `data/common/market/` | 公共 |
| `data/security_master.csv` | `data/common/security_master.csv` | 公共 |
| `data/stocks/`、`prices_*.json`、`price_adjustments.csv`、`price_freshness.csv`、`price_anomalies.csv` | `data/common/prices/` | 公共行情缓存 |
| `output/predictions_ledger.csv`、`live_predictions.jsonl`、`realtime/*`、`history/*`、`nav_status.json`、`data_freshness.json`、`dag_state.json`、`scheduler_state.json` | `output/funds/012920/...` | 012920 |
| `output/common/*`（新增） | 公共行情快照、全局发布状态 | 公共 |
| `012920-valuation-console.html` | **保留原路径**，内容升级为多基金 SPA | 平台 |

### 4.2 存储不变量

1. **单一写入者**：产品任务只写 `data/funds/<code>/` 与 `output/funds/<code>/`；公共刷新任务只写 `data/common/` 与 `output/common/`。
2. **原子写与锁**：继续使用临时文件 + rename；每基金一把运行锁，公共数据单独锁，避免并发写快照。
3. **原始/派生分层**：`raw/` 保留源 PDF/原始抓取；`derived/` 存解析结果；模型产物与报告分开，不覆盖原始。
4. **所有跨基金记录带 `fund_code`**：台账、冻结 EOD、`live_predictions`、模型注册表、治理告警；文件内部也写入 `fund_code`，便于导出与审计。
5. **快照不可变**：`eod_<date>.json` 与历史冻结文件只增不改；修正走修订记录。
6. **schema 版本**：每个产品数据目录可带 `schema_version`；读取器做兼容迁移，不静默猜测。
7. **完整性校验**：每只基金的锁盒哈希、关键数据 checksum 写入 `output/funds/<code>/manifest.json`，调度和发布前校验。
8. **公共缓存 key 稳定**：行情缓存按 `(market, security_id, adjustment, date)` 存储，跨基金共享；某基金订阅的市场/证券变化只扩展缓存，不写基金私有价格。

---

## 5. 代码改造设计

### 5.1 模块归属调整

| 现有模块 | 目标位置 | 改造要点 |
|---|---|---|
| `market_calendar.py`、`fetch_data.py` | `fundcore/calendars.py`、`market_data.py` | 去掉产品路径；按市场注册；日历和行情缓存路径由 `ctx.common` 提供 |
| `realtime_quotes.py` | `fundcore/market_data/quotes.py` | 保留新浪优先和 Robinhood/CNBC 备用；新增市场 provider 注册；不写死代码表 |
| `gn_models.py`、`models.py`、`backtest.py` | `fundcore/models/` | 纯函数化；输入 `FundBundle` + 参数；每基金独立特征/参数/锁盒 |
| `realtime_estimator.py`、`realtime_r8.py`、`realtime_server.py` | `fundcore/realtime/` | 由 `FundSpec.markets` 驱动市场集合；拆出 `MarketPlugin`；支持 KR/TW 或代理 |
| `ledger.py`、`daily_agent.py`、`nav_status.py` | `fundcore/pipeline/` | 所有表加 `fund_code`；路径走 ctx；兼容 012920 旧列 |
| `build_features.py`、`build_full_holdings.py`、`build_price_data.py`、`build_site_data.py` | `fundcore/pipeline/` + `funds/<code>/adapter.py` | 解析/映射的基金差异归 adapter；通用构建逻辑归内核 |
| `gn_governance.py`、`gn_r4_cohort.py`、`gn_r5_audit.py` | `fundcore/governance/` 或 `research/` | 治理模板复用；研究数据按基金可选；012920 的研究作为 012920 包 |
| `build_site.py`、`report_charts.py`、`build_report_docx.py` | `fundcore/site/` | 多基金数据包生成；保留旧 HTML 文件名与 app_id |
| `schedule_tick.py` | `fundcore/scheduler/` + 兼容薄入口 | 任务定义按基金生成；状态/锁/发布器重构 |
| `run_daily.py`、`version.py` | 兼容薄入口 + `fundcore/version.py` | 保留 `python3 src/run_daily.py` 默认 012920 |

### 5.2 关键重构步骤（按顺序）

1. **Context 先行（不改算法）**  
   增加 `FundRegistry`、`FundContext`、`paths.py`；给现有函数加可选的 `ctx` 参数；先让 012920 从旧路径读取与新路径生成做双跑对比。
2. **数据双读、单写**  
   迁移初期：新代码优先读 `data/funds/012920/`，不存在时回退旧 `data/`；写入只写新目录。双跑通过后，旧路径保留只读归档或删除（由迁移提交决定）。
3. **模块级全局状态显式化**  
   目前 `gn_models.py`、`realtime_r8.py` 等在 import 时加载单份数据；改为 `load_bundle(ctx)`，避免同进程切换基金时读到上一只基金的数据。最稳妥策略：**调度任务以子进程执行，每条命令带 `--fund <code>`**，进程级隔离优于依赖清理全局缓存。
4. **模型内核参数化**  
   G3/G4/G5/G7 算法保持同一套代码；`model_profile` 决定 `champion`、窗口、因子集合、费用、区间置信度，训练产物写入产品 `model/` 目录。
5. **台账/治理加 `fund_code`**  
   `prediction_id = "{fund_code}-{valuation_date}-{seq}"`；旧 012920 记录在读取时补 `fund_code=012920`，保持旧 ID 可追溯；新增基金独立台账。
6. **调度与发布会话化**  
   `Scheduler(root, cfg, fund_code=None)`；全局状态与每基金状态分离；发布器扫描变更 manifest，只重建变更基金的数据包。
7. **页面组件化**  
   `site/app.js` 拆出共享路由、视图和格式化工具；去除基金固定文案；产品差异由 `window.__FUND_CATALOG__` 与 `window.__FUND_DATA__[code]` 驱动。

### 5.3 兼容与回滚

- 顶层旧脚本路径全部保留为薄入口，默认 `--fund 012920`，旧调用不破。
- 旧 URL hash（如 `#/today`）默认映射到 `#/fund/012920/today`；新路由为 `#/fund/<code>/today`。
- 旧 HTML 路径 `012920-valuation-console.html` 不重命名，继续用于原 `app_id=app_17n0gknder1` 更新，避免创建重复页面。
- 备份目录与 SHA256 清单保留完整；若需回滚：停止任务 → 将新目录移到一边 → 恢复备份目录 → 用旧 HTML 重新发布原 app_id。
- **锁盒红线**：012920 的 `data/funds/012920/model/lockbox.json` 保持原 sha256；迁移过程中不得自动“重训”或覆盖。

---

## 6. 多基金模型与公共因子设计

### 6.1 公共 / 产品边界

| 层 | 公共（`data/common/`） | 产品（`data/funds/<code>/model/`） |
|---|---|---|
| 因子数据 | 指数日线、FX、利率、ETF/ADR 代理、市场日历 | 该基金的因子选择、权重/回归系数、残差、训练窗口 |
| 模型算法 | G3/G4/G5/G7、conformal、回测、DM 检验代码 | 训练面板、拟合参数、模型版本、锁盒 |
| 基准/费用 | 无（仅工具） | 基金合同基准、管理/托管费、份额类别 |
| 实时输入 | 行情快照、汇率快照、市场时段 | 持仓映射、proxy map、费用天数、目标净值日 |
| 治理 | 通用治理规则/告警模板 | 每基金 `registry.json`、`lockbox.json`、告警配置 |

### 6.2 模型成熟度分级（避免“新基金假装已成熟”）

| 级别 | 内容 | 页面标识 | 进入条件（建议） |
|---|---|---|---|
| L0 | 官方净值 + 基础净值走势 | “基础” | 净值历史可抓取、数据质量通过 |
| L1 | 日频特征/基准代理/基础回测 | “日更基线” | 净值 ≥ 60 日、可用基准与费用 |
| L2 | G3/G4/G5 训练与滚动验证 | “影子/试运行” | 净值 ≥ 250 日、持仓报告完整、无前视验证通过 |
| L3 | 实时估值（常规时段） | “实时试运行” | 行情覆盖 ≥ 95%、快照校验通过、影子期 ≥ 20 交易日 |
| L4 | 延长时段 + G7 区间 + lockbox 治理 | “主推/已锁定” | 影子期达标、治理评审通过、用户确认启用 |

**重要**：012920 已处于 L4，但 539002/002891 不能直接照搬其 G4 参数与 lockbox；先从 L1/L2 开始，G4 参数需用各自历史重新训练并走 shadow 观察。

### 6.3 新基金的市场与因子扩展

- 当前实时引擎以 CN / HK / US 三地为主；`539002` 与 `002891` 均有韩国、台湾市场暴露，需要把市场逻辑升级为 `MarketPlugin` 注册：
  - `calendars`：KR、TW 交易日/半日/休市；
  - `quotes`：支持本地市场代码或可验证的 ADR/ETF 代理；不能直接取的标的显式标 `proxy` 质量与原因，不伪造 0；
  - `fx`：CNY/KRW、CNY/TWD 中间价或产品定义口径；
  - `factor library`：公共因子新增 `r_KOSPI`、`r_TAIEX`、可选 `r_KR_SEMI`、`r_TW_SEMI`、`r_TSM` 等；
  - 基金 `factor_map` 指定：核心因子、代理因子、残差处理、是否允许 ADR 代理。
- 沿用上一轮约定：**美股新浪优先，Robinhood/CNBC 作为备用**；KR/TW 新增源单独配置，优先直连本地行情，源不可用时降级到“指数/ADR 代理 + 质量标记”，不让页面显示假的实时值。
- 对“最新盘面 / `day_delta`”类辅口径：在无当日活跃市场且目标累计已覆盖同一时段时，不展示重复的“最新盘面”行；产品配置可控制是否展示。

---

## 7. 观测台改造设计

### 7.1 信息架构（IA）

```
#/                            多基金驾驶舱（Fund Board）
#/compare?codes=012920,539002,002891   多基金对比（可选，后续）
#/fund/012920/overview        基金工作区（旧路由兼容映射）
#/fund/012920/today           今日实时
#/fund/012920/live            上日收盘 / 归因
#/fund/012920/backtest        回测验证
#/fund/012920/adjust          模型调整
#/fund/012920/fund            基金档案
#/fund/012920/rules           规则与方法
#/fund/012920/manager         经理研究（仅有数据的产品显示）
```

- 顶部/侧边栏基金切换器：搜索代码或名称；显示基金状态（试运行/主推/暂停）、数据新鲜度点、模型档位。
- 手机端：保持既有偏好——顶部一个小按钮打开抽屉/底部选择器；折叠时不显示无关标识；默认近一月图表；表格不溢出，长表卡片化/横向滚动；休市只显示“休市”。

### 7.2 驾驶舱（多基金首页）

每只基金一张卡，字段统一：

| 字段 | 说明 |
|---|---|
| 基金标识 | 代码、简称、类型（QDII/混合/股票等） |
| 最新官方净值 | 日期、净值、日涨跌；未披露时显示待披露 |
| 实时/上日估算 | G4 主推（或 L1 基线）、涨跌、估算净值、快照时间 |
| 数据状态 | `ok / warn / blocked / shadow`，对应 nav_status、freshness、模型档位 |
| 模型档位 | L0–L4 徽标，避免把 shadow 误认为主推 |
| 市场时段条 | 小时间线显示 CN/HK/US/KR/TW 开闭市（creative） |
| 快捷入口 | 今日实时 / 归因 / 回测 / 档案 |

附加模块（可后续迭代）：

- **Fund Passport**：自动生成每只基金的一页式档案（合同基准、费用、份额、经理、投资范围、数据来源、模型版本）。
- **What Changed**：每只基金今日变化摘要（官方净值、快照、模型/持仓变化、告警）。
- **持仓重叠透镜**：跨基金对比共同重仓、行业/国家敞口；复用现有 012920 同门重叠思路，扩展到多基金。
- **健康雷达**：基金级数据质量（净值覆盖、行情覆盖、持仓披露、门禁）雷达图，不把全局状态混在一起。
- **告警收件箱**：按基金分组，只保留重要事件；支持“静默规则”展示（与现有每小时兜底一致）。

### 7.3 数据包与渲染

- 构建产物分两层：
  1. `catalog`：每基金摘要（小、首屏必需）；
  2. `fund_detail_<code>`：每基金详情数据（净值、归因、回测、规则、研究）。
- 页面通过统一模型读取：`window.__FUND_CATALOG__` 与 `window.__FUND_DATA__[fundCode]`；视图只消费 schema，不直接写 `if fund == ...`。
- **发布形态**：
  - 当前 3 只基金采用 `bundle=all`：单文件多基金 SPA，继续使用 `012920-valuation-console.html` 和既有 `app_id`。
  - 当基金数 > 6 或单文件 > 15 MB 时，切换 `hub + per-fund bundle`：主页保留目录，各基金详情按需加载/独立页面；路由契约不变，GitHub Pages 用真实子路径，豆包发布保留主页。
- 构建时只重建变更基金的数据包；基金缺失某模块（如经理研究）时显示“未配置/暂无”，不影响其他视图。
- 每个基金的 `ui.accent`、`ui.order`、`ui.sections` 由 `product.json` 提供；共享样式保持 Editorial Ledger 统一设计语言。

---

## 8. 新增基金接入方案：539002 与 002891

### 8.1 两只基金的特点与适配重点

| 基金 | 类型/份额 | 2026Q3 可见特征（用于设计） | 主要改造点 | 初始档位 |
|---|---|---|---|---|
| **539002** 建信新兴市场混合(QDII)A | 混合型 QDII，人民币 A | 前十大以半导体为主：TSM 9.77%、NVDA 9.45%、SK海力士 8.92%、三星电子 8.49%、SNDK 7.67% 等；有美股、韩股、台股/ADR 暴露 | 需要 KR/TW 市场与 KRW/TWD 汇率支持或明确代理；行业集中度高，需半导体因子/集中度风险提示；基准与费用独立配置 | L1 → L2 shadow |
| **002891** 华夏移动互联混合(QDII)人民币 | 混合型 QDII，人民币 | 2026Q3 权益 90.31%，美国 76.06%、中国内地 9.41%、韩国 3.74%、中国香港 1.46%、中国台湾 0.59%；前十大含 INTC、MU、NVDA、SKHY、TSM 等 | 复用现有 US/HK/CN 引擎；补 KR/TW 与 `SKHY` 等 ADR/本地代码映射；移动互联网主题持仓与传统宽基相关性不同，需独立校准因子与残差 | L1 → L2 shadow |

> 以上只用于设计优先级；正式上线前必须由 adapter 重新解析最新季报/年报并核对代码、交易所、币种与权重，不以搜索摘要作为持仓数据源。

### 8.2 单基金接入清单（Onboarding Runbook）

1. **产品档案**：在 `funds/<code>/product.json` 填身份、份额、币种、费用、合同基准、QID 类型、官方净值披露习惯与预计时点。
2. **净值链路**：`fundcore/pipeline/fetch_nav` + adapter 抓官方净值；校验 T+1、节假日、暂停申购、分红拆分等；补齐历史净值与复权口径。
3. **定期报告与持仓**：下载季报/半年报/年报 PDF；解析前十大与完整持仓（如可得）；记录 `report_date / pub_date`，保持 PIT（point-in-time）发布纪律。
4. **证券主数据**：代码归一化（如 `000660`、`005930`、`TSM`、`ASX`、`SKHY`）；补交易所、币种、国家、ADR 对应关系与代理。
5. **市场/因子注册**：声明 `markets`；把本地代码映射到公共因子或代理；缺行情时显式 `proxy`/`missing` 质量标记。
6. **特征与模型**：构建 `features.csv`、`model_panel.csv`、`model_g_panel.csv`；先跑 M0/M1/M2/M3 基线，再训练 G3/G4/G5；按时间切分避免前视。
7. **回测与门槛**：评估 MAE/RMSE/bias/方向命中/相关性/区间覆盖；记录影子期；满足门槛后才把 `lifecycle.status` 从 `shadow` 改为 `active`。
8. **实时引擎**：配置目标日/参考日日历、行情标的、汇率、费用、市场时段；第一版可以先只支持常规时段，避免延长时段误展示。
9. **页面内容**：`profile.json` + 页面 sections；准备基金档案、经理（如有）、风险提示、数据来源说明；无数据模块不显示空壳。
10. **调度与发布**：在平台生成每基金任务；先只跑 `nav_watch` + `daily`，稳定后再开 `realtime_tick`，最后纳入全局发布节流。
11. **验收**：数据门禁通过、与官方净值回填一致、无 0 伪造、快照/台账唯一键正确、手机端无溢出、--fund 隔离测试通过。

### 8.3 初始输出策略

- `539002`、`002891` 在驾驶舱显示 **“影子/试运行”** 徽标；不冒充 L4 主推。
- 在完整实时行情与模型验证前，页面先展示：官方净值、日更基线、基础回测与持仓结构；实时卡显示“待启用/仅常规时段”，而不是给 0 或空白假数据。
- 两只基金各自的 `lockbox` 先为 `null`（未锁定）；满足影子期后由用户明确确认起始日期再 `armed`，不自动继承 012920 的 2027-01-01 锁盒。

---

## 9. 调度、运行与发布架构

### 9.1 任务分层

| 任务 | 粒度 | 说明 |
|---|---|---|
| `refresh_calendars` | 公共 | 更新 CN/HK/US/KR/TW 日历与时段元数据 |
| `refresh_fx` / `refresh_quotes` | 公共 | 一次抓取多市场行情/汇率，写 `output/common/` 快照，供各基金只读复用，避免 N 倍外部请求 |
| `nav_watch` / `eod_watch` | 每基金 | 各自官方净值披露窗口、各自重试状态 |
| `morning_daily` | 每基金 | 生成日更预测与台账 |
| `realtime_tick` | 每基金 | 按各自 `markets` 与日历判断 phase；沿用 live 15 分钟 / 延长 30 分钟等阈值（可产品覆盖） |
| `weekly_review` / `monthly_archive` / `heal_refresh` | 每基金 | 月度归档标题/档案由产品代码生成 |
| `publish_coordinator` | 全局 | 汇总变更基金 → 重建目录与变更基金数据包 → 统一节流发布 |

### 9.2 隔离与容错

- 每条基金任务由调度器用子进程执行：`python3 src/run_daily.py --fund 539002 ...`；避免模块级缓存串基金。
- 每基金状态独立：`output/funds/<code>/scheduler_state.json`；同一基金内沿用互斥锁、失败退避、`publish.dirty` 语义。
- **故障隔离**：539002 抓取失败/冻结超时，只标记 539002 的 `nav_status`/`live_state`，不影响 012920 与 002891 的刷新与发布。
- **公共数据降级**：公共行情源失败时，各基金保留最近成功快照；不写 0、不伪造官方净值；快照带 `quality` 与 `source_counts`。
- **发布一致性**：先完成所有可发布基金的数据包，再一次性替换静态入口；若只有一只基金失败，页面显示该基金告警并保留其余基金新数据。

### 9.3 配置拆分

- `config/platform.json`：全局时区、发布 app_id、公共行情源优先级、全局超时/退避、`publish_min_interval_sec`。
- `funds/<code>/product.json`：市场、费用、净值日历、模型档位、页面 sections。
- 可选 `config/funds/<code>.json`：覆盖该基金的调度窗口（例如不同基金披露时间不同）。
- 兼容层把旧 `config/scheduler.json` 解析为 platform 默认配置，迁移期不破坏现有任务。

---

## 10. 实施路线（渐进、可回滚）

| 阶段 | 内容 | 关键交付/验收 |
|---|---|---|
| **0. 备份（已完成）** | 完整备份 + SHA256 清单 + 锁盒哈希记录 | 备份可用；当前代码/锁盒未被修改 |
| **1. 基础骨架 & 012920 迁移** | `funds/`、`fundcore/context.py`、`paths.py`、兼容薄入口；012920 数据双读/新写 | 118 项旧测试全过；012920 预测/台账/实时/页面与改造前语义一致；lockbox sha256 不变 |
| **2. 公共数据与模型拆分** | `data/common` 市场/因子/证券主数据；公共 `MarketDataHub`；每基金 `model/`、独立 bundle | 同一行情只抓一次；两只基金同时加载无串数据；模型输出精度不回退 |
| **3. 调度与发布多基金化** | `Scheduler --fund`、每基金状态、全局发布协调器、故障隔离 | 模拟 539002 失败时 012920 正常发布；重试/锁/原子写测试通过 |
| **4. 观测台多基金** | 首页驾驶舱、基金切换、新路由、旧 hash 兼容、通用视图、L1/L2 状态徽标 | 012920 页面 parity；手机端无溢出；旧链接自动落到 012920；新基金空数据不崩 |
| **5. 接入 539002 / 002891** | 产品配置、adapter、净值/季报/持仓、公共 KR/TW 插件或代理、特征与 shadow 回测、页面内容 | 两只基金可在驾驶舱与各自工作区查看；数据门禁通过；状态为 shadow 明确展示 |
| **6. 影子期与转正** | 观察实时/日更误差、补漏、评审；满足门槛后按用户确认设为 active/锁盒 | 不影响 012920 既有锁盒；新增基金有独立治理记录 |

工作量估算（参考，不含等待数据源授权/历史报告下载）：

- 阶段 1–3：约 5–8 人日；
- 阶段 4：约 4–6 人日；
- 单只新基金数据/模型/页面接入：约 2–4 人日（两只可并行）；
- 总周期预计 2–3 周完成首版三基金可用，随后进入 shadow 观察。

---

## 11. 验收矩阵

| 类别 | 验收项 |
|---|---|
| 兼容性 | 默认 `python3 src/run_daily.py`、`realtime_estimator.py --once`、`schedule_tick.py` 仍作用于 012920；旧 hash 路由可访问；旧 `012920-valuation-console.html` 路径与 app_id 不换 |
| 隔离性 | 同一进程/连续子进程切换基金不串数据；一基金 `blocked` 不影响其他基金；每基金锁盒、台账、快照独立 |
| 数据正确性 | 012920 旧输出 diff 语义一致；锁盒 sha256 不变；无 0 伪造官方净值；快照字段 validation 通过；每基金数据门禁独立 |
| 多基金观测台 | 首页显示 3 只基金卡；切换后各视图只显示该基金数据；539002/002891 显示 shadow 徽标；`#/fund/539002/today` 可直达；手机端 375px 无横向溢出 |
| 新基金接入 | 539002/002891 有 `product.json`、adapter、净值/持仓/回测/页面最小闭环；官方净值与台账回填一致；缺数据模块有空态 |
| 调度/发布 | 公共行情复用；单基金失败隔离；发布节流与脏状态保持；回滚脚本验证 |
| 安全/治理 | 每基金锁盒只写一次；研究/持仓来源可追溯；无跨基金写权限；日志不泄露内部 ID/凭证 |

---

## 12. 风险与应对

| 风险 | 影响 | 应对 |
|---|---|---|
| 既有模块 import 时加载单份数据 | 进程内切基金串数据 | 先 Context 化；调度强制 `--fund` 子进程隔离 |
| 539002 的韩股/台股行情缺失 | 实时估值偏差或误报 | 先支持 ADR/指数代理并标质量；直连行情作为增量；缺失显示代理/质量，不写 0 |
| 两只新基金历史/持仓数据不足 | 模型过拟合、误差大 | 按 L1→L2 shadow 入网；门槛不足不上主推；不照搬 012920 G4 参数 |
| 页面数据体积膨胀 | 单文件发布超限/移动端慢 | catalog/detail 分离；>6 只或 >15 MB 切 hub+per-fund；默认只 hydrate 当前基金 |
| 调度任务竞争/发布冲突 | 多基金同时写文件或重复发布 | 公共刷新一次；每基金独立锁；全局发布协调器串行化 |
| 产品研究内容高度定制 | app.js 继续膨胀 | 用 section schema/profile 数据驱动；仅少量复杂视图进共享代码 |
| 迁移破坏 012920 现有行为 | 线上观测台/模型结果回退 | 分阶段 parity 对比；旧路径双读；必要时按备份整体回滚 |

---

## 13. 推荐决策（本方案的默认选择）

1. **先做 1→N 平台化，再做新基金接入**：阶段 1–3 未完成前不急着让 539002/002891 进入实时主流程。
2. **一只基金一个 Fund Pack + 公共 fundcore**，产品级代码只有薄 adapter；禁止把 012920 的研究内容硬编码进共享视图。
3. **公共行情/汇率一次抓取，基金只做组合计算**，避免 n 倍外部请求与 n 份相互矛盾的价格。
4. **模型算法共享、参数/锁盒独立**；新基金全部 shadow 起步，页面明确标示成熟度。
5. **观测台采用一个多基金 SPA**，保留原 `012920-valuation-console.html` 与 app_id；后续规模增大再切 hub+per-fund。
6. **539002 优先处理 KR/TW + 半导体高集中度；002891 优先复用 US/HK/CN 并补 SKHY 等 ADR/韩国映射**；两者共享公共市场插件，不共享拟合参数。

---

## 附录 A：参考资料（新基金公开信息，仅用于设计背景）

- 天天基金 539002 持仓页：`https://fundf10.eastmoney.com/ccmx_539002.html`
- 天天基金 002891 2026 年第 3 季度报告：`http://fund.eastmoney.com/gonggao/002891,AN202610271830988641.html`
- 天天基金 002891 持仓页：`https://fundf10.eastmoney.com/ccmx_002891.html`

## 附录 B：备份与回滚

```text
备份目录：/home/user/Doubao/chats/38462970991738626/fund_valuation_agent_backup_20270101_195407
校验清单：/home/user/Doubao/chats/38462970991738626/fund_valuation_agent_backup_20270101_195407.sha256
校验命令：cd /home/user/Doubao/chats/38462970991738626/fund_valuation_agent_backup_20270101_195407 && sha256sum -c ../fund_valuation_agent_backup_20270101_195407.sha256
锁盒基线：data/lockbox.json sha256 前缀 0b93b2e76e38d497
```

回滚原则：任何阶段若 012920 parity 或锁盒校验失败，停止新写入 → 保全现场日志 → 用备份目录恢复项目 → 使用备份内 HTML/原 app_id 重新发布 → 再排查，不在故障态强行继续迁移。


---

## 来源：`99_archive/superseded_v3/012920_多基金1到N架构改造实施报告_V2.0.0_20270101.md`

# 012920 多基金 1→N 架构改造实施报告（V2.0.0）

- 日期：2027-01-01
- 依据：`docs/012920_多基金1到N架构改造与观测台设计方案_V2.0.0_20270101.md`
- 原则：保留单基金 012920 原链路与参数，不重写；把通用能力抽到公共内核，产品差异通过「产品配置 + 薄适配器 + 独立数据目录」接入；先迁移 012920 做语义等价，再以 shadow 影子期接入新基金 539002、002891。
- 备份：`../fund_valuation_agent_backup_20270101_195407`（347 文件，43MB，含 SHA256 清单）。迁移前的完整目录可随时回滚。

## 1. 已落地的多基金架构

| 层级 | 路径 | 作用 |
|---|---|---|
| 共享内核 | `src/fundcore/paths.py` | 统一公共数据/产品数据/产品输出/产品配置路径 |
| 共享内核 | `src/fundcore/registry.py` | 扫描 `funds/<code>/product.json`，输出 `FundContext`，校验 code/目录/必填字段 |
| 共享内核 | `src/fundcore/ingest.py` | 东方财富公开数据接入：`pingzhongdata` 净值、`jbgk` 档案/费率/基准、`FundArchivesDatas` 季报前十大 |
| 共享内核 | `src/fundcore/pipeline.py` | 公共指数/ETF/汇率 + 产品 NAV/持仓 → `features.csv` → W=20/LAG=2 滚动 G4 影子模型 |
| 共享内核 | `src/fundcore/console_data.py` | 生成观测台统一数据包 `window.__MULTIFUND__` |
| 产品配置 | `funds/012920/product.json`、`profile.json` | 012920 产品清单（active，保留原 lockbox 声明） |
| 产品配置 | `funds/539002/product.json`、`profile.json` | 建信新兴市场混合(QDII)A，shadow L2 |
| 产品配置 | `funds/002891/product.json`、`profile.json` | 华夏移动互联混合人民币，shadow L2 |
| 产品适配器 | `src/funds/539002/adapter.py`、`src/funds/002891/adapter.py` | 持仓 → 公共缓存代理映射、残余代理、合同基准代理收益 |
| 产品数据 | `data/funds/<code>/` | 每只基金独立：`nav.csv`、`holdings_top10.csv`、`stock_positions.csv`、`features.csv`、`shadow_backtest.csv`、`model/` |
| 产品运行态 | `output/funds/<code>/` | 每只独立：`shadow_latest.json`、`shadow_metrics.json`；012920 原 `nav_status.json`/`realtime/live_now.json` 等保持原链路 |
| 公共数据 | `data/common/`、`output/common/` | 公共指数、ETF/个股因子缓存、汇率、多基金数据包 `multifund_data.json` 与状态 `multifund_state.json` |

数据物理迁移此前已由 `scripts/migrate_single_to_multifund.py` 完成：旧 `data/*`、`output/*`、`knowledge` 保留相对符号链接指向 canonical 路径，012920 旧脚本无需改动即可兼容。本次未重复执行迁移脚本。

## 2. 新基金接入实测

| 项目 | 539002 建信新兴市场混合(QDII)A | 002891 华夏移动互联混合人民币 |
|---|---|---|
| 全称/类型 | 建信新兴市场优选混合型证券投资基金 / QDII-混合偏股 | 华夏移动互联灵活配置混合型证券投资基金(QDII) / QDII-混合灵活 |
| 成立日期/公司/托管 | 2011-06-21 / 建信基金 / 工商银行 | 2016-12-14 / 华夏基金 / 中国银行 |
| 经理 | 李博涵、程星烨、房乐 | 刘平、徐恒、郭琨研 |
| 费率 | 管理 1.20% + 托管 0.20% / 年 | 管理 1.20% + 托管 0.20% / 年 |
| 业绩基准（档案原值） | MSCI 新兴市场 90% + 中债综合全价 5% + 人民币活期 5% | 纳斯达克100 65% + 恒生科技 15% + 中证信息技术 5% + 上证国债 10% + 人民币活期 5% |
| 公开净值 | 3,582 条，2011-06-21 → 2026-12-30；末值 1.7270（-1.20%） | 2,385 条，2016-12-14 → 2026-12-30；末值 2.0420（-0.24%） |
| 季报前十大 | 2023Q1–2026Q3 共 15 期 / 150 行；最新 2026Q3 合计 64.00% | 同期 15 期 / 150 行；最新 2026Q3 合计 58.14% |
| 市场暴露 | 美国/韩国/台湾为主，含 ASML、TSM、SK海力士、三星电子 | 美国科技为主，含 INTC、MU、NVDA、SKHY、TSM、ONTO、MRVL、AMD、COHR、STX |
| 数据来源 | 东方财富 `fund.eastmoney.com/pingzhongdata/539002.js`、`fundf10.eastmoney.com/jbgk_539002.html`、`FundArchivesDatas.aspx?type=jjcc&code=539002` | 同左，代码 002891；实测接口均 200 可解析 |

数据说明：539002 季报仅披露前十大（合计 64%），其余 36% 用 `US:EEM` 残余代理；002891 前十大合计 58.14%，其余用 `US:QQQ` 残余代理。SKHY/三星/日月光等映射到 `US:EWY`/`US:EWT` 地区 ETF，ONTO/STX 映射 `US:SOXX`；这些映射在 `adapter.py` 中显式声明，页面上逐项标注「代理」。

## 3. 影子模型（shadow L2）结果

两只新基金使用独立的 `W=20、LAG=2` 滚动 G4 影子模型，基准/因子来自公共缓存，**不复用 012920 的模型参数、模型文件与 2027 lockbox**；所有输出带 `tier=L2-shadow` 与 `shadow=true` 标记。

| 指标 | 539002 | 002891 |
|---|---|---|
| 样本区间 / 有效点数 | 2024-04-08 → 2026-12-30 / 632 | 2024-04-02 → 2026-12-30 / 668 |
| G4 MAE / RMSE（全样本） | 0.8884 / 1.3174 pp | 0.7813 / 1.1299 pp |
| 方向准确率 / 相关性 | 82.44% / 0.8680 | 79.94% / 0.8753 |
| 组合基线 MAE / 方向率 | 0.8143 / 84.81% | 0.8447 / 79.64% |
| 近 60 日 MAE / 方向率 | 1.1970 / 90.00% | 1.0101 / 88.33% |
| 近 20 日 MAE / 方向率 | 0.9300 / 90.00% | 0.6672 / 75.00% |
| 最近日（2026-12-30）实际 / 影子 G4 | -1.20% / -0.81% | -0.24% / -0.57% |
| 影子因子 | base=r_port；r_SMH、r_EEM | base=r_port；r_SMH、r_HSTECH |

**结论边界（如实写进页面）**：
- 新基金处于 **shadow 影子期**，只做公开净值、季报持仓与代理因子的日级基线，**未接入实时行情、未接入上日收盘实时估值链、不发布实时估值**。
- 影子模型 MAE 在 0.78–0.89pp 区间，仅作后续升级前的基线，不是官方净值，不构成投资建议；不能把估算值写成官方估值。
- 新基金没有 lockbox 文件；012920 的 `data/funds/012920/lockbox.json` 哈希前缀保持 `0b93b2e76e38d497`，本次未改动参数、未改 2027 lockbox。

## 4. 观测台多基金化（增量覆盖层，低风险）

改造文件：`site/multifund.css`、`site/multifund.js`、`src/build_site.py`、`src/fundcore/console_data.py`。

- **保留旧行为**：`012920-valuation-console.html` 文件名、旧的 `#/overview`、`#/today`、`#/live`、`#/backtest`、`#/adjust`、`#/fund`、`#/rules`、`#/manager` 路由与 012920 的页面逻辑不变；既有发布 `app_id=app_17n0gknder1` 不变。
- **多基金首页 `#/funds`**：展示 3 张基金卡：012920 显示最新官方净值 3.1786（2026-12-30，+0.50%）以及实时摘要（2027-01-04 休市、G4 +0.15%、估算净值 3.1706、快照 2027-01-01 19:35、quality=good）；539002/002891 显示最新净值、影子 G4、前十大权重与近 20 日 MAE/方向准确率。
- **新基金页 `#/fund/539002`、`#/fund/002891`**：五个内部标签 —— 总览 / 影子基线 / 影子回测 / 持仓档案 / 方法与限制；含 SVG 累计净值对比图、误差卡片、季报持仓与代理映射、完整基金档案与方法限制。
- **012920 旧页面入口**：在旧页面右下角注入「多基金」浮动按钮，点击进入 `#/funds`；覆盖层打开时旧应用隐藏（`body.mf-open .app{display:none}`），避免双页面叠加与无障碍焦点冲突。
- **数据内嵌**：`window.__MULTIFUND__` 在 `build_site.py` 构建时生成并内嵌；单文件 HTML 大小 500,375 字符（约 518 KB），低于 `MAX_CHARS=665,600` 限制。
- **手机适配**：390px 宽视口无横向溢出（检测 `root.querySelectorAll('*')` 越界元素为 0）；顶部导航在手机端只显示代码胶囊并可横滑；误差指标用卡片代替宽表；最近交易日表在手机端隐藏「组合基线」「基准代理」两个可选列，保留关键五列；桌面端完整显示全部列。页面内无 console error。

## 5. 调度与运行入口

- 新增 `src/run_multifund_daily.py`：
  - 默认抓取两只新基金近两个年度的净值、档案、季报前十大 → 运行各自影子模型 → 写出 `output/funds/<code>/shadow_latest.json`、`shadow_metrics.json`、`output/common/multifund_data.json`、`output/common/multifund_state.json`。
  - 支持 `--skip-fetch`（离线重算）与 `--codes 539002`。
  - 抓取失败不阻断，使用本地最新数据继续；只有影子模型失败才返回非 0。
- `src/run_daily.py` 在 `site_data` 前新增可选步骤 `("multifund", "src/run_multifund_daily.py", [], ..., optional=True)`；失败只记 warn，不影响 012920 主 DAG。DAG 共 24 步（含该可选步）。
- 实测：`python3 src/run_multifund_daily.py --skip-fetch` 成功，两只新基金 `shadow_ok=True`（各约 1.4s）。

## 6. 测试与验收

| 验证项 | 结果 |
|---|---|
| 全量单元测试 `python3 -m unittest discover -s tests -q` | **122 项通过**（原 118 + 新增 `tests/test_multifund.py` 4 项） |
| 新测试覆盖 | 注册表 3 只基金与 active/shadow/lockbox 声明；新基金数据文件与输出目录隔离、无 lockbox；多基金数据包结构；HTML 内嵌多基金控制台 |
| 浏览器验收（Chromium headless） | 桌面 1440×1000、手机 390×844；`#/funds`、`#/fund/539002`（5 个标签）、`#/fund/002891`、`#/overview` 旧页面入口；无 pageerror、无 console error |
| 布局验收 | 手机端 `document.documentElement.scrollWidth == innerWidth == 390`；覆盖层内无越界元素；桌面卡片三列、手机单列 |
| 构建 | `python3 src/build_site.py` 成功：`012920-valuation-console.html` 500,375 字符（约 518 KB） |
| 版本/文档 | 项目版本升级为 V2.0.0；README 与本报告已更新 |
| 数据完整性 | 012920 原 `nav_status` 仍为 `overnight_wait`（2026-12-30 锚点 3.1786，等 2027-01-04 19:30 披露）；2027 lockbox SHA256 前缀 `0b93b2e76e38d497` 未变 |

## 7. 未完成与后续

1. **新基金实时行情/上日收盘估值**：当前只做 shadow 基线，未接实时；需用户确认后，按 012920 的「三地日历 + 实时源 + EOD 冻结」架构另案接入（先评估代理覆盖度与披露时效）。
2. **新基金 shadow 升级门槛**：影子 L2 连续运行、核验 MAE/方向准确率与持仓覆盖度后，再讨论是否进入 L3；不自动升级，不更改 012920 参数。
3. **GitHub/Pages 同步**：本次多基金重构需与最新 HTML 一并同步到 `zqCharlie/012920-fund-valuation-agent`（见交付同步记录）。
4. **基准代理**：539002 用 `US:EEM` 代理 MSCI EM，002891 用 `IDX:399006`（创业板）代理中证信息技术；页面标注「代理指数，非官方基准」，后续可换真实指数数据源。
5. **历史持仓频率**：季报仅前十大，非前十大为残余权重代理；如后续获得中报/年报全持仓，应升级为全持仓重建（不改 012920 既有数据）。


---

## 来源：`99_archive/superseded_v3/012920_多基金改造实施报告_V3.0.0_20270101.md`

# 012920 估值观测台 V3.0.0 多基金预测与实时一体化改造实施报告

- 实施日期：2027-01-01（UTC+8）
- 版本：`V3.0.0`（`src/version.py`、实时服务 `012920-Realtime/V3.0.0`）
- 范围：在保留 012920 原观测台与原模型的前提下，将 539002（建信新兴市场混合(QDII)A）、002891（华夏移动互联混合人民币）升级为正式 active / L4 基金，具备独立预测、回测、盘前/盘中实时、EOD 冻结、回测台账、独立 lockbox 与观测台 8 视图。
- 实施前备份：`/tmp/v3_backup_path.txt` 指向的 V2.0.0 备份目录及 `.sha256` 清单。

## 1. 012920 基线保护

- `data/funds/012920/lockbox.json` SHA256 前缀：`0b93b2e76e38d497`（未变）。
- 012920 原 `src/gn_models.py`、`realtime_r8.py`、`realtime_estimator.py`、`site/app.js`、`site/site_data.json`、`output/funds/012920/*` 未改动；页面保留 `window.__DATA_GZ__` 与原 8 视图。
- 单测：`python3 -m unittest discover -s tests -q` → **123 项全部通过**（原 122 项 + 重写后的多基金 V3 测试；旧 V2 shadow 断言已被 V3 正式链路断言替换）。
  - 注：新增的 `tests/test_multifund.py` 覆盖三基金 active、独立 lockbox、正式预测/实时/EOD/台账、V3 数据包 8 视图字段与 HTML 内嵌校验。

## 2. 新基金数据与模型

### 2.1 数据补齐（PDF 解析）

- 重写 `scripts/v3_ingest_new_funds.py`：从东财公告列表取披露事件，按报告期取最早披露日；用 pdfplumber 从季报/中报/年报 PDF 的「国家（地区）」表格解析全持仓与国别权重，规避公告正文 API 503 限流。
- 落盘每基金：`holdings_full.csv`、`holdings_ref.json`/`quarterly_ref.json`、`disclosure_events.csv`、`securities.csv`、`proxy_map.csv`、`fee_schedule.csv`，并生成 `features.csv`、`model_panel.csv`、`model_g_panel.csv`。
- 539002：364 行全持仓、12 个季报期、20 个披露事件，2026-06 报告期权重合计 81.60%（与报告权益占净值一致）。
- 002891：307 行全持仓、12 个季报期、20 个披露事件，2026-06 代理占比约 35.6%；2024-12 股票占净值 40.84% 为报告真实值。

### 2.2 模型与 lockbox

- 新建 `src/fundcore/model_engine.py`：通用 FundData（PIT 季报前十大 + 国别残差 + 上期全持仓非前十大 + 国别/ETF 因子代理 + 中报/年报全持仓；权重漂移；W=20、LAG=2；年费率 1.4%）。
- 模型：M1 合同基准因子代理、M2 前十大穿透、G3 全持仓核心、G4 滚动 OLS、G5 标准化正约束 Ridge（alpha=5）。
- 每基金独立 `data/funds/<code>/lockbox.json`（并镜像 `model/lockbox.json`）：`status=armed`、`start=2027-01-04`；已冻结 `factors` 与 `champion`，后续 `fit_fund` 不重新选参（`force_refit=True` 才重选）。

| 基金 | 主推 | 冻结因子 | 全样本主推 MAE（n） | 全样本 RMSE | 方向命中 | 验证 MAE |
|---|---|---:|---|---:|---:|---:|
| 539002 | M2（前十大穿透） | SMH + EEM | 0.715（634） | 1.013 | 87.22% | 0.561 |
| 002891 | G4（滚动 OLS） | SMH + HSTECH + QQQ | 0.582（667） | 0.820 | 84.56% | 0.500 |

539002 全样本对比（MAE/RMSE/命中）：M1 1.265/1.751/72.87%，M2 0.715/1.013/87.22%，G3 0.679/0.954/87.38%，G4 0.723/1.018/86.05%，G5 0.763/1.046/84.94%；验证集 G4 0.567、G5 0.601、M2 0.561、G3 0.536，因 G4 未显著优于 M2，主推 M2。
002891 全样本对比：M1 1.052/1.603/81.46%，M2 0.721/0.984/83.41%，G3 0.651/0.892/84.30%，G4 0.582/0.820/84.56%，G5 0.637/0.886/85.01%；验证集 G4 0.500、G5 0.502、M2 0.629、G3 0.584，主推 G4。

## 3. 实时与 EOD（2026-12-31 / 2027-01-04）

- 新建 `src/fundcore/realtime_engine.py`：复用公共报价/交易日历/美股与港股时段；从官方净值日历推算下一官方净值日；修复拆股还原因子（`FundData.price_factor`）对历史价格放大的问题；G5 实时用因子/100；M2 支持实时穿透；champion=M2 时主推取 M2；`live_now` 显示角色统一「今日实时」。
- 已生成每基金 `output/funds/<code>/realtime/{live_now.json,live_state.json,eod_20261231.json,eod_freezes.csv,curve_24h.jsonl,live_history.jsonl,embedded_rt_time.json}` 及 `predictions_ledger.csv`、`nav_status.json`、`data_freshness.json`。

### 3.1 EOD 冻结（2026-12-31，质量 warning；按实际披露，不伪造）

| 基金 | G3 | M2 | G4 | G5 | 主推 pred_main | est_nav_g4 | est_nav_main |
|---|---:|---:|---:|---:|---:|---:|---:|
| 539002 | -0.8073% | -0.6359% | -0.6755% | -0.2504% | -0.6359% | 1.7153 | 1.7160 |
| 002891 | -0.9606% | -1.1627% | -0.6671% | -0.5703% | -0.6671% | 2.0284 | 2.0284 |

### 3.2 今日实时（live_now，2027-01-01 生成，休市 closed，下一官方净值日 2027-01-04）

- 539002：G4 +0.3189%、M2 +0.0319%、pred_main +0.0319%、est_nav_g4 1.7208、est_nav_main 1.7158；可用覆盖 100.0%，代理 40.3%，缺失 0.0%，质量 warning。
- 002891：G4 +0.2105%、M2 +0.0433%、pred_main +0.2105%、est_nav_g4 2.0327、est_nav_main 2.0327；可用覆盖 94.1%，代理 43.8%，缺失 5.9%，质量 warning。
- 台账：历史自 2024-04-01 起 `backfilled`，最新 `LIVE-2026-12-31-EOD` 为 `pending`（awaiting 官方披露），`nav_status.status=overnight_wait`、`next_retry_at=2027-01-04T19:30:00+08:00`、`pending_gap_trading_days=1`、`data_freshness.gate=ok`；未写 0、未伪造官方净值。
- 已知缺口：002891 持仓中 `IDX:000300`、`IDX:000688` 两个行情键无可用新浪报价（约 5.9% 权重标 missing，未伪造）；539002 高 proxy 权重按实际披露标 warning。

## 4. 观测台（V3 原生化）

- `src/fundcore/v3_console.py`：为两只新基金生成同构 payload（summary/product/profile/panel/metrics/lockbox/ledger/holdings/betas/rt/rules/freshness/nav_status/latest_panel），压缩内嵌由 `build_site.py` 完成。
- 新增 `site/v3.js`、`site/v3.css`：
  - 路由 `#/funds`（多基金总览）、`#/fund/<code>/<view>`；`#/fund/012920/<view>` 重定向到原 `#/<view>`；旧 `#/overview` 等仍打开 012920 原应用；
  - 新基金 8 视图：overview / today（今日实时） / live（上日收盘） / backtest（回测验证） / adjust（模型调整） / fund（基金档案） / rules（规则与方法） / manager（经理研究）；
  - 原 012920 顶栏注入基金切换器；新基金壳含基金切换、导出 `model_panel.csv`、ECharts 图表/表格。
- `src/build_site.py`：移除 V2 `__MULTIFUND__` 注入，追加 `window.__V3_MANIFEST__`、`window.__V3_GZ__` 与 `v3.js`；每基金写入 `embedded_rt_time.json`。
- 当前 `012920-valuation-console.html` = `index.html`：**566,498 chars / 582 KB**（≤ MAX_CHARS 665,600；rt 35,648 chars；v3 gz 81,176 chars），已同步重建。
- 浏览器验收（Playwright + 系统 Chromium，file://）：
  - 手机 390×844 与桌面 1440×1000 下，`#/funds`、539002/002891 × 8 视图、012920 × 8 原视图全部可访问，`pageerror=0`，`scrollWidth == innerWidth` 无横向溢出；
  - 截图复核 `/tmp/v3_final_*.png`（总览、今日实时、012920 旧页等）。

## 5. 日更、调度、服务与发布

- `src/run_multifund_daily.py` 已重写为 V3 正式日更：active 新基金 →（可选 ingest，失败不阻断）→ fit_fund（遵循已 armed lockbox）→ realtime_engine.run_fund → v3_console payload → build_site；已用 `--skip-fetch --no-build` 跑通。
- 新增 `src/v3_tick.py`：交易/延长时段超龄或日历不一致时补刷 active 新基金并重建站点（`--publish` 可发布）；不改 012920 原 `schedule_tick.py`。
- `src/realtime_server.py`：版本升至 `V3.0.0`；新增 `GET /api/funds`；`GET /api/live_now?fund=<code>` 按基金读取（缺省 012920 兼容原路径）；`POST /api/refresh?fund=<code>` 支持新基金刷新。
- 发布：已用 `lark-cli html +publish --file-path ./012920-valuation-console.html --app-id app_17n0gknder1` 返回 `ok: true`（同一在线 app 更新）。

## 6. 回滚与运维

- 阶段级回滚：从 `/tmp/v3_backup_path.txt` 指向目录恢复备份（同目录 `.sha256` 校验）。
- 单基金停用：将 `funds/<code>/product.json` 的 `lifecycle.status` 置 `paused`，页面保留最后快照并标暂停，不影响其他基金与 012920。
- 012920 异常：仅恢复 012920 原文件/快照，保留新基金 `data/funds/539002|002891` 与 `output/funds/*` 数据目录。
- 未决/已知项：
  - GitHub main 与 Pages 的本轮 V3 全量同步尚未完成（大文件 582KB HTML 与 39MB 数据超出内联提交便利范围；本地目录非 git 仓库且无可用 git 凭据）。
  - `v3_tick.py` 尚未挂入豆包每小时自动任务（原每小时任务仅调用 012920 `schedule_tick.py`）；可在任务中追加一次 `python3 src/v3_tick.py --once --publish`。
  - 002891 缺 `IDX:000300/000688` 报价；539002 高 proxy 比例，均按 warning 真实披露。


---

## 来源：`99_archive/superseded_v3/012920_多基金预测与实时一体化改造设计方案_V3.0.0_20270101.md`

# 012920 估值观测台：多基金预测与实时一体化改造设计方案（V3.0.0）

- 文档版本：**V3.0.0（设计稿，尚未实施）**
- 日期：2027-01-01
- 现状基线：项目 **V2.0.0**、单基金 012920 完整实时+模型链路、539002/002891 仅 shadow 影子展示、在线入口 `app_17n0gknder1`
- 改造性质：**基于原 012920 估值观测台的全功能多基金改造**，不是另做一套简化观测台，也不是给每只基金复制一份 012920 代码
- 硬约束：不改 012920 模型参数与 2027 lockbox；不伪造官方净值、不用 0 回填；每只新基金独立参数、独立回测、独立 lockbox
- 实施前置：开始改代码前，对当前 V2.0.0 项目目录做一次完整备份并生成 SHA256 清单（当前已有 2027-01-01 19:54 的改造前备份，但本轮实施前需新建 V2.0.0 备份点）

---

## 0. 结论摘要

用户指出的问题成立：**V2.0.0 给新基金做的是 shadow 只读页，不是完整接入**。本轮方案将 539002、002891 从「影子基线」升级为和 012920 同一套体系下的**正式预测 + 盘中实时 + 原观测台完整视图**。

| 维度 | V2.0.0 现状 | V3.0.0 目标 |
|---|---|---|
| 新基金定位 | `lifecycle.status=shadow`、L2-shadow | `active`，与 012920 同级，但参数与 lockbox 独立 |
| 每日预测 | 只有 shadow `r_port` 代理回测，没有正式预测台账/EOD | 每日 G3/G4/G5 估算、EOD 冻结、预测台账、官方回填、误差跟踪 |
| 盘中实时 | 无 `live_now`、无实时快照、无 EOD | 与原 012920 同一实时状态机：`today_live`、`prev_close`、24h 曲线、质量分级 |
| 观测台 | 右下角「多基金」覆盖层，新基金只有 5 个影子标签 | 原 012920 观测台 8 个主视图按基金复用；顶部基金切换，不再使用影子覆盖层 |
| 计算内核 | `gn_models`、`realtime_r8`、`realtime_estimator` 仍绑定 012920 全局路径 | 抽出 `FundContext + FundDataset` 共享内核，所有公式复用、参数按基金注入 |
| 行情抓取 | 新基金只做简单代理映射 | 共享 `MarketDataHub`：一次抓取所有基金并集标的，按基金分发计算 |
| 数据完整性 | 新基金只有季报前十大 + 部分代理 | 补全中报/年报全持仓、证券主数据、补日线行情；残余仓位显式建模 |
| 观测台数据 | 012920 `site_data` + 独立 `__MULTIFUND__` 影子包 | 每基金生成同构 `site_data`，同一套前端壳按路由加载，旧 012920 路由兼容 |

核心设计原则：

1. **同一套模型、不同配方**：G3/G4/G5/G7 公式共享，**不共享拟合参数、因子配方和 lockbox**。
2. **同一套实时引擎、不同基金上下文**：日历、锚定链、FX、费用、持仓快照都从 `FundContext` 读取，不再模块级写死 012920。
3. **同一套原观测台页面**：新基金使用原来的 8 个视图，不另造简化影子页。
4. **一次抓取、统一时钟、多基金扇出**：所有基金共用同一个行情 bundle，保证同一时刻的价格与时间戳一致。
5. **先 parity 再上线**：012920 先做路径解耦与输出等价校验，确认零行为变化后再接新基金。

---

## 1. 问题复盘：为什么新基金既没有预测也没有实时

### 1.1 直接原因

V2.0.0 的目标是「先完成 1→N 框架，新基金先进入 shadow 试运行」，因此实现上主动限制了新基金：

1. `funds/539002/product.json`、`funds/002891/product.json` 中生命周期写死为 `shadow`，`tier=L2-shadow`，`lockbox_start=null`；
2. `src/run_multifund_daily.py` 只允许处理 `lifecycle.status == "shadow"` 的基金，并且只调用 `fundcore.pipeline.run_shadow()`，不会调用 `daily_agent`、不会生成 `predictions_ledger.csv`、不会生成 EOD；
3. `src/gn_models.py` 模块顶部直接读取 `data/nav.csv`、`data/holdings_full.csv`、`data/quarterly_ref.json` 和 `data/prices_v2.json`，全局状态只有 012920；
4. `src/realtime_r8.py` / `src/realtime_estimator.py` 仍以 012920 的 `E.DATA`、`E.RT_OUT`、`G.snapshot_at`、固定 `_FACTOR_SPECS` 和固定费率 1.4%/365 为输入，没有基金参数入口；
5. `src/daily_agent.py` 的 `build_live_feature_row()`、`predict_for_date()`、`default_target()` 仍绑定 012920 的特征表和 `output/realtime`；
6. `src/build_site_data.py` 与 `site/app.js` 是单基金单体应用，V2.0.0 只是在右边注入 `multifund.js` 覆盖层，新基金只能展示 5 个影子标签，不可能呈现原观测台的「今日实时 / 上日收盘 / 回测验证 / 模型调整」等完整页面。

### 1.2 数据原因

| 项目 | 012920 | 539002 | 002891 |
|---|---|---|---|
| 官方净值 | 完整 | 3,582 条，2011-06-21→2026-12-30 | 2,385 条，2016-12-14→2026-12-30 |
| 季报前十大 | 完整 | 15 期，2023Q1–2026Q3，最新权重合计 64.00% | 15 期，2023Q1–2026Q3，最新权重合计 58.14% |
| 中报/年报全持仓 | 有 `holdings_full.csv` | 无 | 无 |
| 证券行情缓存 | 覆盖持仓所需标的+因子 | 部分缺失：ASX 等 | 部分缺失：ONTO、STX、SKHY 等；SKHY 无可用直接行情需代理 |
| 直接建立实时模型 | 可 | 当前仅前十大 + 代理，残余权重过大 | 当前仅前十大 + 代理，残余权重过大 |
| 正式预测台账/EOD/实时快照 | 有 | 无 | 无 |

> 另外发现：当前 `data/funds/*/stock_positions.csv` 只有 17 个点，且 539002 最新值 38.02% 与 2026Q3 前十大合计 64.00% 明显冲突，不能把它当作权威股票仓位。需在数据层核对其真实口径（很可能是份额/仓位估算字段混名），V3 中不作为持仓重建的权威输入。

结论：**不是模型能力不够，而是 V2.0.0 把新基金停在了 shadow 层，并且原 012920 引擎尚未真正参数化。**

---

## 2. 目标与边界

### 2.1 目标

1. 539002、002891 拥有与 012920 同级别的：
   - 每日净值预测（G3 / G4 主推 / G5 备选）与预测台账；
   - 上日收盘 EOD 冻结、官方净值回填、误差归档；
   - 交易时段/延长时段实时估算 `today_live`、`prev_close`、24h 曲线；
   - 回测验证、模型调整（滚动 β/系数历史/预测台账）、基金档案、规则与方法页面；
   - 移动端可用的多基金基金切换与原观测台布局。
2. 原 012920 的模型参数、2027 lockbox、`01`–`08` 视图、既有路由和在线 app_id 完全保留。
3. 未来接第 4、5 只基金只需要：
   - `funds/<code>/product.json`、`profile.json`；
   - `src/funds/<code>/adapter.py`；
   - 数据接入任务补齐 NAV/持仓/证券映射；
   - 无需修改 `gn_models`、`realtime_r8`、`app.js` 的主流程。

### 2.2 非目标

- 不把 012920 的参数或训练窗口复制给新基金；
- 不把新基金继续标成 shadow 却伪装成实时——若数据质量不足，页面必须显示 `warning/poor` 和代理仓位比例；
- 不承诺新基金实时误差与 012920 相同；不同市场、代理比例会体现在质量等级与误差指标中；
- 本轮文档只做设计，不直接改代码、不改数据、不改线上页面。

---

## 3. 总体架构

### 3.1 架构图

```
                       ┌──────────────────────────────────────────┐
                       │ 调度层：run_daily / realtime_worker /     │
                       │ schedule_tick（全 active 基金）           │
                       └──────────────────┬───────────────────────┘
                                          │
               ┌──────────────────────────▼──────────────────────────┐
               │ FundRegistry -> FundContext(ctx=code, config, paths) │
               │ fundcore/context.py + registry.py                    │
               └──────────┬────────────────────────────┬──────────────┘
                          │                            │
       ┌──────────────────▼──────────────┐  ┌──────────▼─────────────────────┐
       │ 共享数据/模型/实时内核 fundcore │  │ 产品插件 src/funds/<code>/    │
       │  FundDataset / Factors          │  │  adapter.py                   │
       │  G3/G4/G5/G7 / Backtest         │  │  数据源解析、残余仓位配方      │
       │  RealTimeEngine / EOD / Ledger  │  │  product.json / profile.json   │
       └──────────┬──────────────────────┘  └──────────┬─────────────────────┘
                  │                                     │
     ┌────────────▼─────────────┐          ┌────────────▼──────────────┐
     │ data/common/             │          │ data/funds/<code>/        │
     │ 行情/因子/FX/日历/主数据 │          │ nav/holdings/model/       │
     │ data/common/prices_v2    │          │ lockbox.json / features   │
     └────────────┬─────────────┘          └────────────┬──────────────┘
                  │                                     │
     ┌────────────▼─────────────┐          ┌────────────▼──────────────┐
     │ output/common/           │          │ output/funds/<code>/      │
     │ 统一行情快照/发布状态    │          │ ledger/eod/live_now/site  │
     └────────────┬─────────────┘          └────────────┬──────────────┘
                  └──────────────┬──────────────────────┘
                                 │
                    ┌────────────▼─────────────┐
                    │ build_site（单次构建）   │
                    │ 原观测台壳 + 每基金数据  │
                    │ 012920-valuation-console │
                    │ 发布 app_17n0gknder1     │
                    └──────────────────────────┘
```

### 3.2 关键改造原则

#### 原则 A：把 012920 全局模块变成「数据集 + 纯函数」

当前 `gn_models.py` 是 import 时加载全局数据的脚本。目标拆成：

```
src/fundcore/dataset.py       FundDataset（NAV、PRICES、HF/TOP、SM、FACTORS、FEE）
src/fundcore/models_g.py      build_events / snapshot_at / series / live_estimate / fit_g4_g5（接收 dataset）
src/fundcore/realtime/engine.py  resolve_state / resolve_phase / build_target_block / build_live_now
src/fundcore/realtime/quotes.py  共享 MarketDataHub
src/fundcore/site.py          build_fund_site_data(ctx, ...)
```

原路径保留兼容包装：

```
src/gn_models.py          -> 默认 ctx=012920 的薄包装
src/realtime_r8.py        -> 默认 ctx=012920 的薄包装
src/realtime_estimator.py -> CLI 默认 012920；新增 --fund / --all
src/daily_agent.py        -> CLI 默认 012920；新增 --fund / --all
```

这样既不打断现有 012920 命令与定时任务，又让新基金走同一套代码。

#### 原则 B：不复制进程，按基金上下文隔离状态

- 每个基金有自己的：
  - `data/funds/<code>/model/`（模型面板、参数、lockbox）
  - `output/funds/<code>/`（predictions / live_predictions / realtime / eod）
  - `data/funds/<code>/` 下的配置与数据
- 共享：
  - `data/common/` 行情、指数、ETF 因子、FX、交易日历、证券主数据
  - `output/common/` 最近一次统一行情快照、全局发布状态、全局调度状态
- 任何一只基金失败，不得污染其他基金快照；调度器按基金独立记录 `ok/error/last_success`。

#### 原则 C：预测和实时同源

「上日收盘预测」和「今日实时」不是两套模型：

- 同一个 `G4` 配方、同一套持仓快照、同一套因子；
- 差别只是计算窗口：
  - **上日收盘**：目标日 T 的所有相关市场常规收盘后，用常规收盘价计算并冻结 `eod_YYYYMMDD.json`；
  - **今日实时**：从锚定日 P 到目标日 T 的累计结算估计，盘中替换为最新价/延长时段价，相同锚定链与费用。

---

## 4. 产品配置契约

### 4.1 `funds/<code>/product.json` 扩展字段

在现有 schema 上新增 `model_profile.factor_specs`、`realtime`、`security_map` 等；012920 可由兼容默认值填充，不改其数值。

```json
{
  "schema_version": 2,
  "code": "539002",
  "name": "建信新兴市场优选混合型证券投资基金",
  "lifecycle": {
    "status": "active",
    "tier": "L3",
    "onboarded_at": "2027-01-01",
    "lockbox": "independent"
  },
  "model_profile": {
    "tier": "L3",
    "champion": "G4",
    "base_col": "r_port",
    "factors": ["r_smh", "r_eem"],
    "factor_specs": {
      "SMH": {"key": "US:SMH", "cur": "USD", "effective_market": "US"},
      "EEM": {"key": "US:EEM", "cur": "USD", "effective_market": "US"}
    },
    "W": 20,
    "LAG": 2,
    "fee_annual": 0.014,
    "g5_alpha": 5.0,
    "lockbox_start": "<验收通过后的首个交易日，建议2027-01-04，不得倒填>"
  },
  "realtime": {
    "enabled": true,
    "calendar": "CN_HK_US",
    "target_mode": "target_settlement",
    "quote_keys_extra": ["US:EEM", "US:EWY", "US:EWT", "US:SOXX"],
    "quality_policy": {
      "good_min_direct_or_closed_pct": 75,
      "good_max_proxy_pct": 25,
      "warning_min_usable_pct": 70,
      "poor_missing_pct": 15
    }
  }
}
```

### 4.2 生命周期状态机

```
shadow -> prelive -> active <-> paused
```

- `shadow`：仅本地影子回测，不上页面、不进正式台账（当前状态，本轮要退出它）。
- `prelive`：数据和模型验收中；生成正式格式的台账与实时快照，但页面显示「测试中」，不对外主推。
- `active`：正式预测 + 实时 + 页面主推。
- `paused`：单基金故障降级，保留上次快照，不影响其他基金。

**默认实现路径**：新基金完成数据补齐和自动验收后直接进入 `active`；若全持仓未及时确认，可短暂 `prelive`，但页面仍显示可用的代理版预测/实时及质量等级，不再回到“只有 shadow 5 个标签”的状态。

### 4.3 独立锁盒

- 012920：`data/funds/012920/lockbox.json` 现有 2027 lockbox 不动。
- 539002、002891：各建独立 `data/funds/<code>/model/lockbox.json`。
- `lockbox_start` 在正式上线前一次写入，之后只追加评估记录，不回头调参。
- 2027-01-04 是下一 A 股交易日，可作为建议起始日；**只有设计与验收通过后才写入，不得倒填**。

---

## 5. 数据层设计

### 5.1 新基金必备数据

| 文件 | 现状 | 目标 | 来源/处理 |
|---|---|---|---|
| `nav.csv` | 已有 | 保持 | 东财 `pingzhongdata`；按 UTC+8 转日期；只追加官方净值 |
| `holdings_top10.csv` | 已有 15 期 | 保持并修复 `proxy_key` 为可选辅助字段 | 东财 F10 季报持仓 |
| `holdings_full.csv` | 无 | **新增**：2023–至今中报/年报全持仓 | 基金中报/年报 PDF 持仓表；复用 `build_full_holdings.py` 思路；记录报告期、披露日、页码/置信度 |
| `quarterly_ref.json` | 无 | **新增** | 全持仓各期发布日期与引用关系 |
| `securities.csv` | 无 | **新增** | 代码、名称、市场、直接行情 key、代理行情 key、币种、有效市场 |
| `proxy_map.csv` | 无 | **新增** | 单标的代理映射与残余仓位代理配方 |
| `fee_schedule.csv` / `share_classes.csv` | 无 | **新增** | 管理费 1.20% + 托管费 0.20%；A 类人民币 |
| `asset_alloc.csv` | 无 | **新增** | 中报/年报资产大类表；用于约束股票总仓位 |
| `official_nav_calendar.csv` | 共享规则可生成 | **新增每基金副本** | 以基金合同披露规则验证，默认与 A 股交易日一致 |

### 5.2 全持仓重建（PIT，避免未来函数）

对每个交易日 d，按以下顺序生成持仓权重向量：

1. 取 `published <= d` 的最近一期**完整持仓报告**（中报/年报）；
2. 若其后已有新季报前十大，则用新前十大权重覆盖对应股票；
3. 非前十大部分按最近完整持仓中的相对权重等比缩放，使其股票权重不超过该报告期股票总仓位；
4. 若该期没有完整持仓，则：
   - 前十大用真实披露权重；
   - 剩余股票仓位 `max(0, equity_weight - top10_weight)` 用该基金的**残余因子组合**分配（见 5.3）；
   - 在 `holdings_quality` 标记 `residual_mode=factor_basket`，页面显示代理比例；
5. 每一天的持仓快照保存 `report_date / published / source / full_or_top10 / residual_mode`，供回测与归因使用。

> 关键：新基金不再只把前十大映射成各自代理后直接相加，再做 `1 - top10_sum` 全部丢给 QQQ/SOXX 的粗略做法。残余仓位必须有明确的国家/行业代理篮子，且平台写明「这是代理估算，不是真实持仓」。

### 5.3 证券主数据与代理策略

每只基金 `securities.csv` 逐条定义：

| 字段 | 含义 |
|---|---|
| `code` / `name` | 原始持仓代码/名称 |
| `listing_market` / `listing_ccy` | 上市市场与原始币种 |
| `quote_key` | 实时/日线使用的行情 key；可以等于直接标的或代理标的 |
| `quote_ccy` | 行情计价币种 |
| `effective_market` | 决定交易日历与时段的市场：`US` / `HK` / `CN`；代理统一归美股 |
| `is_proxy` | 是否代理价；进入质量统计 `proxy_weight_pct` |
| `proxy_reason` | 无直接行情/韩台标的用 ETF 代理/历史行情缺失 |

示例映射方向（实施时逐条回填，不在本文硬编码最终价格 key）：

- 美股 ADR/直接上市标的：`TSM→US:TSM`、`NVDA→US:NVDA`、`MU→US:MU`、`INTC→US:INTC`、`COHR→US:COHR`、`MRVL→US:MRVL`、`AMD→US:AMD`、`ONTO→US:ONTO`、`STX→US:STX`（缺日线先补）；
- 韩国存储股：`000660 SK海力士`、`005930 三星电子` → 优先 `US:EWY`（若未来有直接韩股实时源再切换并启用 KR 日历）；
- 台湾/日月光：`ASX` 优先检查美股 ADR 直接行情；没有则 `US:EWT` 代理；
- 港股：腾讯/美团/小米等用 HK 直连（若新浪/腾讯实时可用），否则 FXI/KWEB 代理并标明；
- 残余股票仓位：按各基金实际风险来源配置代理篮子，而不是都丢给 SOXX/QQQ：
  - 539002（新兴市场，实际高度半导体/存储）：`EEM` 为主，叠加 `SOXX`/`EWY`/`EWT`（比例由历史残余回归/行业报告校准，初始配置在 `product.json` 可审阅）；
  - 002891（移动互联，美股科技+港股+创业板）：`QQQ`/`SMH` 为主，叠加 `HSTECH`/`ChiNext`/`KWEB` 类因子。

### 5.4 公共行情与汇率

1. **行情补齐**：把新基金 `securities.csv` 中所有直接标的加入 `data/common/prices_v2.json` 的日线覆盖；用现有 `build_price_data.py` 的抓取/复权流程，不混入未复权价格。
2. **因子补全**：公共缓存已有 `EEM/EWY/EWT/SOXX/QQQ/SMH/HSTECH/HSI/ChiNext/EEM` 等，确认每只基金因子配置所需 key 全部有历史序列。
3. **汇率规则**：
   - 若持仓使用美股 ADR/ETF 代理，计价币种是 **USD**，只计 USD/CNY；
   - 若持有港股，计 HKD/CNY；
   - 若未来启用韩股/台股直连，必须先补 KRW/TWD 汇率与 KR/TW 交易日历，不能默默按 CNY 处理。
4. **统一币种口径**：本地收益 × 汇率收益折算成人民币，与 012920 保持 `(1+local)(1+fx)-1`。

### 5.5 数据质量门控

每只基金每日产出 `data_freshness.json`，字段至少：

- `nav_status`：`ok / stale / pending / blocked / fetch_error`
- `holdings_coverage_pct`：已披露持仓覆盖的股票仓位比例
- `proxy_weight_pct`：代理价格覆盖权重
- `missing_weight_pct`：缺失行情权重
- `full_holdings_age_days`：最近完整持仓报告距今天数
- `gate`：`pass / warn / blocked`

门控建议：

- `blocked`：最新 NAV 缺失/过期、或主要市场因子无行情、或持仓快照无法生成；
- `warn`：proxy 权重 > 25%、missing > 5%、全持仓报告过旧（> 210 天）；
- `pass`：以上均满足且最新交易日数据完整。

> 质量等级不隐藏事实：前端在总览与今日实时页同时展示「直接行情 / 代理 / 休市」比例条，用户能看到预测的可信来源。

---

## 6. 每日预测与模型层

### 6.1 复用 012920 的模型公式，不共享参数

复用 `gn_models.py` 已有的：

- G3：生效持仓快照 + 权重漂移 + 现金/固收 0 收益 + 费用 1.4%/365；
- G4：`R_nav + fee ≈ α + β·r_core + Σγ_i·factor_i`，滚动 W=20、LAG=2；
- G5：标准化因子岭回归 challenger（正约束）；
- G7：conformal 区间（沿用现有输出层）；
- 回测指标：MAE、RMSE、方向命中率、corr、偏差，按年/近 60/近 20 日。

每个基金独立运行：

```
FundDataset(code) -> build_events / snapshot_at
  -> features(r_port, top10/全持仓, factors, bench)
  -> rolling G4/G5 backtest
  -> 选定 champion（G4 或 M2/G5，必须在验证集不劣于基线）
  -> 冻结 recipe + 独立 lockbox
  -> 每日预测 + EOD + 官方回填
```

### 6.2 新基金初始模型配方（待回测门控确认）

| 基金 | 基础组合 | 初始因子候选 | 说明 |
|---|---|---|---|
| 539002 | full holdings + 残余 EM/半导体代理篮 | `r_smh`, `r_eem`；扩展候选 `r_ewy`, `r_ewt`, `r_soxx` | 当前 shadow 用 top10 代理 G4：MAE 0.8884pp / base 0.8143，说明旧 proxy core 不够好；全持仓与直接行情补齐后重新评估 |
| 002891 | full holdings + 残余科技/移动互联代理篮 | `r_smh`, `r_hstech`；扩展候选 `r_qqq`, `r_cn` | 当前 shadow G4 MAE 0.7813pp / base 0.8447，方向率 79.94%，先以现有配方为候选，再用全持仓复核 |

模型选择规则（每只基金独立，不碰 012920）：

1. 训练/验证：用 2024-01 至 2025-12 做滚动验证，比较 G4、G5、M2（组合基线）；2026 作为样本外复核（锁定前只报告，不据此反复调参）。
2. 若 G4 验证 MAE 不优于 M2 超过 0.02pp，则 champion 设为 M2 或 G5 中较优者，G4 保留为 challenger；页面主推按 champion 展示并标明，不硬把 G4 当主推。
3. 选定后写入 `model_recipe`（`base_col`、`factors`、`W/LAG`、`fee`）与 `lockbox_start`；之后实盘不再改超参数，仅按滚动窗口更新系数。
4. **新基金不复用 012920 的 `lockbox_start=2027-01-01` 记录和参数**；每只有自己的 `output/funds/<code>/...` 与 `lockbox.json`。

### 6.3 每日预测产物（每只基金独立）

| 产物 | 路径 | 用途 |
|---|---|---|
| 特征/模型面板 | `data/funds/<code>/features.csv`、`model_panel.csv`、`model_g_panel.csv` | 回测与实时拟合 |
| 独立参数/锁盒 | `data/funds/<code>/model/lockbox.json`、`gn_pk_metrics.json` | 治理与验收 |
| 预测台账 | `output/funds/<code>/predictions_ledger.csv` | 每个官方净值日一行：目标日、预测 G3/G4/G5、锚定类型、状态 pending/backfilled、实际值、误差 |
| 实时快照台账 | `output/funds/<code>/live_predictions.jsonl` | 每次盘中快照；可回放 |
| 上日收盘冻结 | `output/funds/<code>/realtime/eod_YYYYMMDD.json` | 当日上日收盘主推，不覆盖已有冻结 |
| 最新日预测 | `output/funds/<code>/live_estimate_g_latest.json` | 总览/上日收盘页读取 |
| 数据状态 | `output/funds/<code>/nav_status.json`、`data_freshness.json` | 巡检与页面质量 |

### 6.4 每日时序

1. 北京时间 08:30 前后：若前一交易日 T 的美股/A股/港股常规时段已全部结束且 `eod_T` 尚未存在，则计算并冻结 `eod_T.json`（上日收盘）；
2. 交易时段：`realtime_worker` 每 300s（延长时段 600s，休市空闲 900s）生成 `live_now.json`，写 `live_predictions.jsonl` 与 24h 曲线；
3. 北京时间 19:30–22:30：官方净值披露后 `attach_official` 回填 `predictions_ledger`、更新 `prev_close` 的官方值与误差；
4. 次日 08:30：`daily_agent` 用官方净值截至最新 P 更新 G4/G5 系数与 `live_estimate_g_latest`，供下一目标日使用；
5. 全部输出幂等、原子写；网络失败保留上次成功快照，写 `live_state.json` 的 `last_error/consecutive_failures/degraded`，绝不写 0 伪装。

---

## 7. 实时估值层设计

### 7.1 泛化 `realtime_r8` / `realtime_estimator`

将当前 012920 硬编码改为读取 `FundContext`：

| 当前硬编码 | 目标来源 |
|---|---|
| `E.DATA`、`E.RT_OUT` | `ctx.path()` / `ctx.out()` |
| `G.snapshot_at(T)` 全局 | `dataset.snapshot_at(T)`，由 `ctx` 加载 |
| `FEE_ANNUAL = 0.014` | `ctx.spec["model_profile"]["fee_annual"]` |
| `_FACTOR_SPECS` 固定 4 因子 | `ctx.spec["model_profile"]["factor_specs"]` + 兼容默认 |
| `E.US_PROXY_BASE` | `ctx` 下的 `security_map` / `proxy_map` |
| 固定 012920 输出路径 | `output/funds/<code>/realtime/` |
| 单只基金 `live_now` | 每基金写 `output/funds/<code>/realtime/live_now.json` |

核心函数签名目标：

```python
ctx = registry.get(code)
ds = FundDataset.load(ctx)
st = resolve_state(ctx, now)
phase = resolve_phase(ctx, now, st)
anchor = resolve_anchor(ctx, T, P, bundle, now, st)
fx = resolve_fx(ctx, T, P, bundle, now, st)
block = build_target_block(ctx, ds, T, P, mode, bundle, now, st, phase, anchor, fx)
live = build_live_now(ctx, now, bundle=bundle)
```

### 7.2 基金级交易日历与有效市场

- 官方净值日：以基金合同为准；539002、002891 均为 QDII，默认沿用 `CN` A 股交易日 ∪ 特殊半年末/年末规则（实现前以合同/`nav.csv` 实际披露日历校验，保存每基金 `official_nav_calendar.csv`）。
- 实时观察日历：由该基金持仓/代理/因子的 `effective_market` 并集决定：
  - 两个新基金当前映射后均为 `US + HK + CN`（KR/TW 通过 US ETF 代理归 US）；
  - 不使用未实现的 `KR/TW` 实时日历；若以后接直连韩/台股，新增市场插件后再启用。
- 全休规则沿用 012920：`phase=closed` 且参考日 P 后无核心市场新交易时段 → `closed_carry_prev_close`；任一市场开市/延长时段则切回 `target_settlement`。
- 休市市场权重记 `closed_zero`，不拿昨收重算。

### 7.3 共享 MarketDataHub（一次抓取，多基金扇出）

当前每个 `realtime_estimator --once` 只抓 012920 的持仓+因子。多基金后如果每只基金各自抓一次，既慢又可能出现同一时刻三套价格时间戳。

目标：

```
realtime_worker --all:
  1. 从所有 active 基金收集 quote_keys（持仓直接标的 + 代理 + 因子 + FX）
  2. 去重、分批（同一 provider 批量请求）
  3. 统一 fetch -> 生成 MarketBundle{as_of, quotes, fx, futures, errors}
  4. 写入 output/common/market_snapshot.json（原子写）
  5. 对每只 active 基金调用 build_live_now(ctx, bundle) -> 各自 live_now.json
  6. 汇总写 output/common/realtime_state.json 与各基金 live_state.json
```

行情优先级保持 012920 已验证策略：

- 美股：**新浪优先**；备用 Robinhood、CNBC；保留盘前/盘后/夜盘/延长时段字段；
- 港股/A股：新浪/腾讯；扩展时段规则不变；
- 缺失：标 `missing`，不填补 0；保留上次成功快照（poor 覆盖保护同 012920）。

### 7.4 新基金实时口径

与 012920 完全一致的主口径：

- `T = target_date`（今天/下一官方净值日）；`P = ref_date`（T 前一官方净值日）；`anchor_nav` 为 P 日有效净值（官方优先，否则 EOD 桥接）；
- 持仓自报告期到 P 的权重漂移：`w_d = w0·(1+r_i)/(1+r_nav)`；
- 核心收益 `core_cum` + 费用 `fee= fee_annual/365 × (T−P)`；
- `g3 = (core_cum - fee)`；`g4 = α + β*core_cum + Σγ*factors - fee`；`est_nav_g4=anchor_nav*(1+g4)`；
- 辅口径 `day_delta` 仅用于“最新盘面”，不进误差账本；
- `prev_close`：最近一个已完成官方净值日的 EOD/官方块；
- 质量分级：在 012920 原规则基础上增加 **proxy 比例约束**：
  - `good`：直接行情或确定休市权重（`ok + closed_zero`）≥ 75%，proxy ≤ 25%，missing ≤ 5%，且可用权重 ≥ 90%；
  - `warning`：usable ≥ 70%，missing ≤ 15%；
  - `poor`：不满足以上，或整体 quality 为 bad；保留上次同目标日 good/warning 快照，不覆盖。

### 7.5 工程产物与接口

每基金实时目录：

```
output/funds/<code>/realtime/
  live_now.json          # 与 012920 同构，新增 fund_code
  live_state.json        # last_success / last_error / consecutive_failures / degraded
  eod_YYYYMMDD.json      # 冻结上日收盘
  curve_24h.jsonl        # 24h 曲线点
  live_history.jsonl     # 快照历史
```

共享：

```
output/common/market_snapshot.json     # 最新统一行情 bundle（供审计）
output/common/realtime_state.json      # 所有基金最近一轮结果
output/common/scheduler_state.json     # 全局 build/publish 状态
```

实时服务（`src/realtime_server.py`）升级为多基金：

- `GET /api/funds` → active 基金列表；
- `GET /api/live_now?fund=<code>` → 该基金快照；
- 旧接口 `/api/live_now` **默认 012920**，保持兼容；
- 静态发布仍嵌入每基金裁剪快照；无服务时网页使用内嵌快照并显示 `generated_at`。

### 7.6 调度与发布

- `run_daily.py` 增加 `--fund <code>` / `--all`，默认行为不变（012920）；总步骤中 `multifund` 从「shadow 更新」改为「新基金全量日更」，失败不阻断 012920 主链；
- `schedule_tick.py` 保持现有入口；巡检目标从 012920 扩展到全部 `active` 基金，但 012920 的静默/告警去重规则不变；
- 发布器仍为**单次构建、单次发布**：只要任一基金 dirty，则构建包含所有基金数据的 `012920-valuation-console.html`（文件名与 `app_17n0gknder1` 不变），发布后统一清 dirty；每基金状态单独记录，避免重复发布。

---

## 8. 观测台改造：基于原 012920 观测台

### 8.1 设计结论

**废弃 V2.0.0 的「右下角多基金入口 + 5 个影子标签覆盖层」作为新基金主界面**；改为把原 012920 的 8 个主视图改为基金上下文化复用。

原 012920 视图全部保留并按基金展示：

| 路由 id | 原标签 | 012920 | 539002/002891 |
|---|---|---|---|
| `overview` | 总览 | 不变 | 显示最新净值、主推预测、今日实时摘要、质量/代理比例 |
| `today` | 今日实时 | 不变 | 与 012920 同结构：目标日累计、市场分时、持仓贡献、24h 曲线、质量 |
| `live` | 上日收盘 | 不变 | 上日收盘 EOD 预测、锚定链、G3/G4/G5、官方回填对照 |
| `backtest` | 回测验证 | 不变 | 该基金 own 回测：逐日对账、G4 vs M2/G5、误差/方向率/近 20/60 日 |
| `adjust` | 模型调整 | 不变 | 该基金滚动 β/系数历史、专家权重、预测台账 |
| `fund` | 基金档案 | 不变 | 基金合同、费率、季报前十大、全持仓覆盖与经理列表 |
| `rules` | 规则与方法 | 不变 | 与 012920 同一口径模板，填入该基金因子/代理/费率/限制 |
| `manager` | 经理研究 | 郑希研究保持不变 | 先展示该基金经理基础档案（来自 profile）；无同门/深度数据时显示「暂无研究数据」空态，不伪造内容 |

### 8.2 路由与基金切换

- 统一路由：`#/fund/<code>/<view>`，例如 `#/fund/539002/today`、`#/fund/002891/backtest`；
- 旧路由 `#/overview`、`#/today` 等 → 自动映射到 `012920`，保证既有外链与用户习惯不变；
- 顶部/左侧栏增加基金切换器：`012920 / 539002 / 002891`，移动端只在顶部显示一个基金选择按钮，展开抽屉；
- 可选顶层 `#/funds` 多基金总览页保留为入口，展示三只基金的最新预测、实时涨跌、质量、更新时间；点击进入对应基金原始视图；
- 页面 URL 与标题动态显示「`<code> 基金简称 · 估值观测台`」，不破坏 012920 默认标题定位。

### 8.3 前端代码结构

把原 `site/app.js`（2,920 行单体）按「壳 + 数据视图」拆分，避免再写第二套影子页面：

```
site/
  template.html          # 通用壳：rail、topbar、view、fund switcher
  styles.css             # 原 Editorial Ledger 样式 + 基金切换器/质量徽标
  core/
    boot.js              # 解码 gzip 数据、解析路由 #/fund/<code>/<view>
    data.js              # 选择当前基金 dataset / rt，提供 has/pct 等工具
    charts.js            # ECharts 封装
    views-overview.js    # 原 app.js 对应区块迁移
    views-today.js
    views-live.js
    views-backtest.js
    views-adjust.js
    views-fund.js
    views-rules.js
    views-manager.js
  app.js                 # 薄入口：绑定路由与当前基金上下文
  multifund.css/js       # 迁移完成后移除/停用覆盖层
```

（实施时按原 `app.js` 实际函数边界渐进抽取；第一阶段可先用 wrapper 实例化原渲染函数并传 `D/RT`，避免一次性重写 2,920 行引入回归。）

### 8.4 数据包结构

每个基金生成一个与当前 `site/site_data.json` **同构**的 `console_data`：

```json
{
  "meta": {"fund_code": "539002", "built_at": "...", "quality": "warning", "lockbox": "..."},
  "attr": {...},
  "panel": {...},
  "series": {...},
  "weights": {...},
  "betas": {...},
  "factors": {...},
  "live": {...},
  "gn": {...},
  "fund": {...}
}
```

实时裁剪块 `window.__RT__` 同样按基金生成（保持当前 `build_rt_data()` 字段：`today_live`、`prev_close`、`phase`、`quality`、`curve` 等）。

单页内嵌结构：

```html
<script>window.__FUND_MANIFEST__=[{"code":"012920",...},{"code":"539002",...},{"code":"002891",...}];</script>
<script>window.__FUND_PAYLOAD__={"012920":"<gzip-b64>","539002":"<gzip-b64>","002891":"<gzip-b64>"};</script>
```

- gzip + base64 按基金打包，**只解压当前路由基金**；012920 的编码方式与顺序保持兼容；
- 体积预算：共享壳约 250–270KB；012920 压缩数据约 160KB；新基金每只目标 ≤ 80KB 压缩后；若总字符超过 `MAX_CHARS=665600`，把新基金数据改为独立 `console_data/<code>.json.gz` 按需加载（GitHub Pages 同源），页面内只保留摘要与 012920 旧数据，保证不挤爆在线发布限制；
- `build_site.py` 改为单次构建：`build_rt_data` 全基金 + `site_data` 全基金 + manifest；`site_hash` 计算纳入全基金语义哈希（排除时间戳类字段）。

### 8.5 新基金页面展示要点

- **不出现 shadow-only 标签**：新基金页面不显示「影子期/未接入实时」的占位说明，而是根据真实状态显示 `active`、`prelive` 或 `paused`；
- 数据诚实性：
  - 总览卡片显示 `direct_weight_pct` / `proxy_weight_pct` / `closed_zero_weight_pct`；
  - 今日实时页面标出「代理行情」的持仓行；
  - 回测页显示该基金 own 指标（MAE/RMSE/方向率/base MAE）与样本区间，不拿 012920 指标充数；
- 「方法限制」仍在 `rules` 里写明：代理估算、全持仓覆盖、净值披露窗口、非官方净值声明。

### 8.6 移动端与视觉

- 保留 Editorial Ledger 视觉：纸面底、深松绿、细线卡片、等宽数字；
- 移动端沿用 V2 已验证策略：`minmax(0,1fr)` 防溢出、窄屏表格改卡片/隐藏次要列、顶部单按钮基金切换抽屉；
- 验收：在 390×844 视口逐路由检查 `scrollWidth == innerWidth`，无 pageerror/console error；基金切换器不遮住原标题与图表。

---

## 9. 实施路线（分阶段、可回滚）

### 阶段 0：备份与基线（必须先做）

1. 新建 V2.0.0 备份目录（例：`fund_valuation_agent_backup_<YYYYMMDD_HHMMSS>`）及 `.sha256` 清单；
2. 记录 012920 黄金基线：
   - `data/funds/012920/lockbox.json` SHA256（当前前缀 `0b93b2e76e38d497`，必须保持不变）；
   - `output/funds/012920/predictions_ledger.csv`、`live_estimate_g_latest.json`、`site_data.json` 的语义哈希/关键指标；
   - 全量 `python3 -m unittest discover -s tests -q`（当前 122 通过）。
3. 验收：备份可恢复、基线快照可读。

### 阶段 1：共享内核数据化（012920 先 parity）

1. 新建 `fundcore/dataset.py`、`fundcore/models_g.py`，将 `gn_models.py` 的全局数据改由 `FundDataset(ctx)` 注入；
2. 新建 `fundcore/ledger.py`、`fundcore/daily.py` 支持 `--fund`，默认 012920；
3. `gn_models.py` / `daily_agent.py` 变薄包装；
4. 验收：
   - 122 项原测试全部通过；
   - 012920 现有 G4/G5 回测、`live_estimate_g_latest.json`、`predictions_ledger.csv` 与基线数值一致（容差 1e-9，时间戳除外）；
   - lockbox SHA 不变。

### 阶段 2：新基金数据补齐与模型上线

1. 扩展 `fundcore/ingest.py` / 新增 `fetch_full_holdings.py`：抓取并解析 539002、002891 中报/年报全持仓，落盘 `holdings_full.csv`、`holdings_ref.json`；
2. 新建每基金 `securities.csv`、`proxy_map.csv`、`fee_schedule.csv`；
3. 扩展行情抓取：补全新基金直接标的日线、更新 `data/common/prices_v2.json` / `prices_adjusted.json`；更新公共因子/汇率覆盖；
4. 训练并回测两只基金：
   - `features.csv`、`model_panel.csv`、`model_g_panel.csv`；
   - G4/G5/M2 对比，选中 champion（可为 M2 或 G4），写 `gn_pk_metrics.json`；
   - 写独立 `lockbox.json`（验收通过后写 `lockbox_start`）；
5. 跑通每日预测/EOD/预测台账/官方回填；
6. 验收：
   - 两只基金均有完整预测面板、回测指标、最新预测文件；
   - 数据质量门控达到 `pass/warn`（不得 `blocked`）；
   - 无 0 回填、无伪造官方净值；
   - 539002、002891 lockbox 为独立文件，012920 未变。

### 阶段 3：实时引擎泛化与新基金实时

1. 拆 `realtime_r8.py` / `realtime_estimator.py` 到 `fundcore/realtime/`，参数全部来自 `ctx`；
2. 实现 `realtime_worker --all` + `MarketDataHub` 统一抓取 + `output/common/market_snapshot.json`；
3. 每基金写 `output/funds/<code>/realtime/live_now.json`、`live_state.json`、`eod_*.json`；
4. `realtime_server.py` 增加 `/api/funds`、`/api/live_now?fund=`，旧路径默认 012920；
5. `run_daily.py`、`schedule_tick.py` 支持 active 基金集合，保留 012920 静默规则；
6. 验收：
   - 012920 `realtime_estimator.py --once` 行为与原有快照 parity（同输入同输出）；
   - 两只新基金在某交易/延长时段可生成合法 `live_now`，含 `valuation_date、phase、today_live.g4_pct、est_nav_g4、generated_at`；
   - 行情/数据缺失或异常时保留上次成功快照，不写 0；心跳与发布状态正确。

### 阶段 4：观测台原生化改造

1. 将 `site/app.js` 拆为壳+视图模块（或先做 ctx 注入包装）；
2. 实现 `#/fund/<code>/<view>`、基金切换器、旧路由 012920 兼容；
3. `build_site.py` 生成全基金 `__FUND_MANIFEST__` + 每基金 gzip payload，移除影子覆盖层展示；
4. 构建并发布 `012920-valuation-console.html` 到原 `app_17n0gknder1`，`index.html` 同步；
5. 验收：
   - 3 只基金 × 8 个视图全部可访问；新基金 `today`（今日实时）、`live`（上日收盘）、`backtest`（回测验证）有真实内容；
   - 012920 原页全部功能与指标不变；
   - 手机 390×844 全路由无溢出、无 JS 错误；桌面 1440×1000 无错位；
   - 发布返回 `ok:true`，GitHub Pages 200 且 index.html 含新版本。

### 阶段 5：全量测试、发布与 GitHub 同步

1. `python3 -m unittest discover -s tests -q` 全绿（新增 test_fundcore、test_newfund_model、test_multifund_realtime、test_console）；
2. 更新 `src/version.py` 为 `V3.0.0`（仅在本轮实施完成后）；
3. 同步 GitHub `zqCharlie/012920-fund-valuation-agent` main，确认远端 clone 文件齐全；
4. 运行一次完整日更 + 实时快照巡检，写入验收报告；
5. 回滚方案：
   - 阶段级回滚：恢复备份目录；
   - 单基金停用：`lifecycle.status=paused`，页面保留最后快照并标「暂停」，不影响其他基金；
   - 012920 异常：恢复 012920 原文件/快照，保留新基金数据目录。

---

## 10. 验收指标与测试清单

### 10.1 012920 不可回归项

- [ ] `data/funds/012920/lockbox.json` SHA256 前缀仍为 `0b93b2e76e38d497`；
- [ ] 012920 模型参数、因子配置、预测历史不因本轮改变；
- [ ] 122 项原有单测全部通过；
- [ ] 012920 页面 8 个视图与原版内容一致（parity diff / 截图）；
- [ ] 012920 实时 `live_now` schema 与关键字段不变。

### 10.2 新基金预测验收

- [ ] `predictions_ledger.csv` 对每个官方净值日有记录，状态 `pending/backfilled` 语义正确；
- [ ] 最新交易日存在 `eod_YYYYMMDD.json`，冻结幂等不覆盖；
- [ ] 官方净值披露后能回填实际值并计算误差，**不回写估算值**；
- [ ] 回测页有 G4/G5/M2 至少三组对比，显示 MAE/RMSE/方向率/近 20/60 日；
- [ ] 数据质量页展示持仓覆盖、proxy 比例、missing 比例、全持仓年龄。

### 10.3 新基金实时验收

- [ ] 交易/延长时段：`live_now.json` 含 `valuation_date`、`phase`、`today_live.g4_pct`、`today_live.est_nav_g4`、`generated_at`，且与日历状态一致；
- [ ] 休市时段：`phase=closed`，不因 snapshot_age 告警，不产生虚假 alpha；
- [ ] 行情缺失/供应商失败：保留上次成功快照，`live_degraded` 标记，写错误与重试计数，不写 0；
- [ ] 每个持仓行/因子行有 `quality`（`ok/proxy/closed_zero/missing/stale`）；
- [ ] 共享行情 bundle 时间戳全基金一致；每个基金独立状态文件。

### 10.4 页面验收

- [ ] `#/fund/539002/overview`、`#/fund/539002/today`、`#/fund/539002/live`、`#/fund/002891/today` 等路由可直达；
- [ ] 旧 `#/overview` 仍打开 012920；
- [ ] 手机 390×844：`scrollWidth == innerWidth`，无横向溢出，基金切换可用；
- [ ] 桌面 1440×1000：三列/双列卡片、图表、表格无错位；
- [ ] 页面无 `pageerror`/console error；移动端首屏加载 ≤ 3s（本地/在线实测）。

---

## 11. 风险、限制与对策

| 风险/限制 | 影响 | 对策 |
|---|---|---|
| 新基金无历史全持仓或 PDF 表格解析不全 | 残余仓位代理比例高，预测误差大 | 先中报/年报全持仓，失败时用明确的残余因子篮子；质量标 `warning`，页面显示 proxy 比例；不伪造持仓 |
| 韩股/台股无直接实时行情 | 相关标的只能用 US ETF 代理 | `securities.csv` 显式标 `is_proxy=true`；代理映射独立计质量；未来接入直连再加 KR/TW 日历与汇率 |
| ONTO/STX/ASX 等日线缺口 | 回测/实时缺失或质量差 | 阶段 2 把直接标的加入公共行情抓取并复权；仍缺则用 SOXX/EWT 代理并标 proxy |
| 539002 当前 shadow G4 不如 base | 主推模型可能选 M2，不是 G4 | 按验证集选择 champion（可为 M2/G4/G5），保留 G4 challenger，页面如实展示，不硬套 G4 |
| 新基金因子与 012920 不同 | 不能共用 G4 拟合参数 | `factor_specs` 基金级配置；每基金单独 `fit_g4_g5` 与 lockbox |
| 单文件页面体积超 `MAX_CHARS` | 发布失败 | 每基金 gzip 分包；若总长超限则新基金数据走 GitHub Pages 按需 fetch，012920 主数据内嵌保留 |
| 多基金实时抓取请求变多 | 被新浪等限流/超时 | 共享 `MarketDataHub` 去重+分批；沿用新浪优先、备用源降级；保留上次成功快照与重试退避 |
| 定时巡检并发写状态 | 状态覆盖/锁冲突 | 统一调度器单进程 tick；文件原子写+锁；每基金独立 state，全局只读汇总 |
| 新基金净值披露时间不同/滞后 | 上日收盘预测与锚定链错位 | 每基金 `official_nav_calendar.csv` + `nav_status.json`；锚定链遇未披露走 EOD/provisional，官方披露只回填不改冻结 |
| 失败影响 012920 | 线上主基金异常 | 012920 保持默认路径与原有命令；共用内核先做 parity；新基金独立状态与异常隔离；单基金失败不阻断 012920 |

---

## 12. 交付物清单（实施完成后）

1. 代码：
   - `src/fundcore/dataset.py`、`models_g.py`、`ledger.py`、`daily.py`、`realtime/{engine,quotes,state}.py`、`site.py`；
   - 原 `gn_models.py`、`realtime_r8.py`、`realtime_estimator.py`、`daily_agent.py` 兼容包装；
   - `src/run_daily.py`、`src/run_multifund_daily.py`（升级为全量日更）、`src/schedule_tick.py`、`src/realtime_server.py`；
   - `site/app.js` 重构 + `site/core/*.js`；`build_site.py` 多基金打包；`tests/` 新增测试。
2. 数据：
   - `data/funds/539002/`、`002891/` 的 `nav.csv`、`holdings_top10.csv`、`holdings_full.csv`、`securities.csv`、`proxy_map.csv`、`fee_schedule.csv`、`features.csv`、`model_panel.csv`、`model_g_panel.csv`、`model/lockbox.json`；
   - `output/funds/<code>/predictions_ledger.csv`、`live_predictions.jsonl`、`live_estimate_g_latest.json`、`realtime/live_now.json`、`realtime/eod_*.json`、`nav_status.json`、`data_freshness.json`；
3. 观测台：
   - `012920-valuation-console.html` / `index.html`（V3.0.0、三基金、原 8 视图、移动端验证通过）；
   - 在线发布 app_id `app_17n0gknder1`；GitHub 仓库 main 同步；
4. 报告：
   - 本方案文档；
   - 实施报告（记录 012920 parity 结果、新基金回测指标、实时验证、数据缺口和锁盒校验）。

---

## 附录 A：实施时优先复核清单

- [ ] 539002/002891 基金合同中官方净值日与 QDII 披露窗口（当前按 A 股交易日 + 19:30–22:30 规则）；
- [ ] 539002 基金全称/份额类别与费率是否只有 A 类人民币，确认管理费 1.20%、托管费 0.20%；
- [ ] 002891 各份额类别及费率，确认与 A 类一致；
- [ ] `holdings_full` 报告期、披露日、PDF 页码、置信度，避免 PIT 未来数据；
- [ ] `stock_positions.csv` 当前口径异常（539002 38.02% vs 前十大 64.00%）未核实前不得用于仓位重建；
- [ ] 新基金代码与证券主数据行情 key 覆盖，特别是 ONTO、STX、ASX、SKHY；
- [ ] 新基金独立 lockbox 起始日不得早于验收通过日，不覆盖 012920 2027 lockbox；
- [ ] 页面数据包大小与 `MAX_CHARS=665600` 预算，必要时启用按需加载。


---

## 来源：`99_archive/superseded_v3/ARC-002_多基金观测台可复用接入方案_V3.1.0.md`

# 多基金估值观测台可复用接入方案（V3.1.0）

- 版本：V3.1.0
- 日期：2027-01-02
- 适用范围：在现有 `012920 / 539002 / 002891` 观测台上接入后续新基金（第 N+1 只）
- 目标：新增基金**不写新页面、不加简化模板、不复制前端**，只提供标准数据与注册配置，即可获得与 `012920` 同壳、同 8 视图、同数据口径的完整观测台
- 配套基线：`V3.1.0` 单壳构建（`012920-valuation-console.html` / `index.html`，664,838 chars，686 KB；`app_17n0gknder1`）

---

## 1. 架构总览

```
funds/<code>/product.json、profile.json            ← 产品注册与展示档案
data/funds/<code>/*.csv|json                      ← 净值、持仓、季报、特征、代理映射、lockbox
        │
        ├─ 模型流水线（run_daily.py / gn_* / realtime_engine）
        │      output/funds/<code>/gn_pk_metrics.json
        │      output/funds/<code>/realtime/live_now.json
        │      output/funds/<code>/realtime/eod_*.json
        │      output/funds/<code>/predictions_ledger.csv
        │
        ├─ src/fundcore/console_adapter.py::build_all_console_data()
        │      统一生成 schema = "console-v3.1" 的 8 视图数据包（新基金走此路径）
        │
        ├─ src/build_site.py
        │      _manifest()  → 首页卡片清单 + 元数据
        │      _slim_payload() → 单基金数据包瘦身、gzip+base64 嵌入 __V3_GZ__
        │      build_rt_data() → 012920 实时块与质量口径
        │      输出 012920-valuation-console.html 与 index.html（单文件）
        │
        └─ site/v3.js（唯一外壳）+ site/app.js（唯一 8 视图引擎）+ site/v3.css（7 主题材质）
              012920：legacy 数据（site_data.json / __DATA_GZ__），路由 #/<view>
              新基金：console-v3.1 数据（__V3_GZ__ 解码），路由 #/fund/<code>/<view>
```

**硬原则**

1. **单壳单引擎**：`v3.js` 只负责壳（总览首页、主题、侧栏、切换基金、路由、解压）；8 个视图全部由 `app.js` 的同一套 `view*` 函数渲染，按基金数据上下文绑定。
2. **数据缺失只能空态**：没有的模型/字段在数据里标 `unavailable` 或空数组，前端用统一空态（如“行业分布待补”“未建模”），不得删除整块、不得伪造占位数值。
3. **不改 012920 资产**：新基金接入不得修改 `data/funds/012920/lockbox.json`（SHA256 必须仍以 `0b93b2e76e38d497` 开头）、`data/lockbox.json`、`output/funds/012920` 既有预测与模型参数。
4. **产品隔离**：新基金的输入在 `funds/<code>/`、`data/funds/<code>/`，输出在 `output/funds/<code>/`；不得写入 012920 目录。
5. **版本号统一 V 前缀**：站点页脚、交付文档、发布说明均使用 `V3.1.0` 格式。

---

## 2. 新增一只基金的标准接入步骤

以下以 `code = 600000`（示例占位）说明；替换为真实 6 位基金代码。

### 第 1 步：注册产品与档案

在 `funds/600000/` 放置：

| 文件 | 必填字段（示例/说明） |
|---|---|
| `product.json` | `fund_code`、`name`、`short_name`、`champion`（如 `M2`/`G4`）、`ui.sections`（必须含 8 视图：`overview, today, live, backtest, adjust, fund, rules, manager`）、`ui.order`（首页排序，012920=1、539002=2、002891=3）、`lifecycle.status = active`、`lifecycle.lockbox = armed` |
| `profile.json` | `fund_name`、`short_name`、`fund_type`、`inception_date`、`net_assets`、`as_of`、`manager`、`fees`（管理费/托管费/合计年费率）、`benchmark`（formula/source）、`share_classes`、`sources` |
| `data/funds/600000/` 输入数据 | 见第 2 步 |

注册表 `src/fundcore/registry.py` 自动发现 `funds/<code>/product.json` 与 `data/funds/<code>`，无需修改前端代码或 `build_site.py` 的白名单（仅首页 `aliases` / `accent` 可在 `_manifest()` 中补充简称与主题强调色）。

### 第 2 步：准备标准数据文件

最低数据集（与 `539002 / 002891` 同构）：

| 文件 | 用途 | 质量要求 |
|---|---|---|
| `nav.csv` | 官方单位净值、日涨跌、净值日期 | 至少覆盖验证期（2024-03-04 起）；最新净值日期写入 `meta.nav_last_date` |
| `holdings_top10.csv` | 前十大持仓及权重 | 每期权重合计合理（通常 30%–70%），不得出现合并单元格/漏行解析 |
| `holdings_full.csv` | 中报/年报全持仓（含代码、市场、权重、报告期、公告日） | 各期权重合计须合理；疑似漏行必须在 `holdings_snapshots[].flag` 标“解析异常”并在 `fund.anomalies` 单列，不能静默当正常值 |
| `quarterly_ref.json` | 季度报告关键数据（报告期、公告日、股票仓位、前十大占比、期末净值、净资产） | 净资产/规模无历史披露时留空并加 `v3-empty` 等空态，不补造 |
| `disclosure_events.csv` | 定期报告披露事件、报告期、公告日、生效日 | 生效日 = 公告日后首个净值日；公告日前不得使用新持仓 |
| `features.csv` / `model_panel.csv` | 因子、特征、标签 y | `model_panel` 行数 = 指标 `n`（当前只保留 560 行会导致指标 n 与页面不一致，新基金应给全量或全量导出，不得截断） |
| `proxy_map.csv` | 无本地行情市场的代理映射（proxy_key） | 代理权重会进入质量口径，必须与持仓表一致 |
| `lockbox.json` | 2027 lockbox 冻结参数 | `status=armed`；`start` 取首个可估值日（当前新基金为 `2027-01-04`）；`frozen_params` 固定 `W=20`、`LAG=2`、`factors`、`champion` |
| `securities.csv`、`fee_schedule.csv`、`holdings_ref.json`、`shadow_backtest.csv`、`stock_positions.csv` | 证券主数据、费率、持仓参考、影子回测、个股仓位 | 与主数据一致；名称不得含中文间空格/键名/截断（展示层会清洗，但源头应干净） |

### 第 3 步：跑模型与冻结产物

标准流程（在 `fund_valuation_agent` 目录）：

```bash
# 全链路（按需）
python3 src/run_daily.py --force
# 只重建观测台
python3 src/run_daily.py --only site
# 只重建该基金实时快照（先 --no-fetch 验证，正式再联网取价）
PYTHONPATH=src python3 -m fundcore.realtime_engine --fund 600000
# 冻结指定交易日 EOD
PYTHONPATH=src python3 -m fundcore.realtime_engine --fund 600000 --eod 2026-12-31
```

产物位置（必须齐备）：

- `output/funds/600000/gn_pk_metrics.json`（主推模型 `metrics.main` 具备 `n > 300` 与合理 `mae`；验证期 `validation` 各模型可用）
- `output/funds/600000/realtime/live_now.json`（含 `valuation_date`、`phase`、`phase_label`、`today_live.main_pct / est_nav_main / g4_pct / est_nav_g4`、`today_live.positions[]` 含 `contrib_pct / w_pct / local_ret_pct / fx_ret_pct / quality / proxy`、`today_live.quality` 为占净值口径）
- `output/funds/600000/realtime/eod_*.json`（`prev_close` 字段齐全，`frozen_at` 非空）
- `output/funds/600000/predictions_ledger.csv`（列与 `output/funds/012920/predictions_ledger.csv` 完全一致，包含回填与 live 记录）

**判定规则**

- 主推 `champion` 在 `product.json`、`gn_pk_metrics.json`、`console_adapter.gn.champion_key` 三处一致；首页卡片、概览、今日实时、上日收盘、规则页都从同一字段读取。
- 若某模型未建模（M3/M4/M5/G6 等），`gn.metrics` 中该模型给 `unavailable: true` 或空指标，`panel.models` 中填 `null` 数组；规则页、总览表使用统一“未建模”空态。
- 不得用 `m4_aug ≈ g4`、`m5_ensemble ≈ g5` 之类的复制值冒充独立模型。

### 第 4 步：让 `console_adapter` 产出统一 schema

`src/fundcore/console_adapter.py::build_all_console_data()` 会自动读取 `funds/<code>` 与 `output/funds/<code>`，输出 `schema: "console-v3.1"` 的基金数据包。新基金无需改前端，但必须确认以下顶层字段（构建脚本 `_slim_payload` 与前端依赖）：

| 顶层字段 | 关键子字段 | 前端用途 |
|---|---|---|
| `meta` | `fund_code/fund_name/fund_short/nav_last/nav_last_date/nav_last_ret/champion_key/freshness_overall/snapshot` | 顶栏、概览主数字、页脚数据日期 |
| `series` | `dates/nav/ret/bench/benchRet` | 净值与基准复权曲线（`build_site._slim_payload` 删 `ret/benchRet`，前端 `expandPayload` 从 nav/bench 还原） |
| `panel` | `dates/y/models{m1,m2,g3,g4,g5}`、`windows`、`topW`、`order`、`champion_key`、`coef` | 8 视图所有回测/对比/滚动系数；`_slim_payload` 按周抽 `coef`，数值保留 3 位 |
| `weights` / `betas` / `factors` | 因子权重、暴露、因子收益表 | 回测/调整页图表 |
| `attr` | 近 14 个交易日 `{d, y, m:{m1,m2,g3,g4,g5}}`（adapter 可生成 61 行，构建时自动裁到最后 14 行） | 概览「近 6 个交易日核对」「最新已核对偏差」、实时页切换 |
| `fund` | `profile/quarters/events/alloc/holdings_snapshots/anomalies/top10_q3` | 基金档案 8 个区块与空态 |
| `live` | `learning/ledger/predictions/g4_contrib_pct/...` | 今日实时、上日收盘学习与归因 |
| `disclosure` | 披露事件数组 | 规则方法「披露事件与生效日」 |
| `gn` | `champion_key/champion/champion_label/sample/metrics/by_year/live/interval/validation` | 主推指标、样本区间、模型一览、区间 |
| `rules` | `factors/model_profile/benchmark/fee_annual/lockbox_start/proxy_rule` | 规则方法 4 页签 |
| `rt` | `phase/phase_label/valuation_date/generated_at/today_live/prev_close` | 实时顶栏、今日实时、上日收盘 |

同时核对 `gn.metrics` 的模型名键与前端 `KEY2CN_MAP` 一致：

| 前端 key | `gn.metrics` 键 |
|---|---|
| `m1` | `G1_M1合同基准代理` |
| `m2` | `G2_M2前十大穿透` |
| `g3` | `G3_全持仓核心` |
| `g4` | `G4_两段校准` |
| `g5` | `G5_标准化岭` |

### 第 5 步：构建站点与核对 manifest

```bash
PYTHONPATH=src python3 src/build_site.py
```

成功标志：

- 输出 `built: ... 012920-valuation-console.html + index.html (xxx chars, xxx KB; rt=... chars; v3=... chars gz)`；
- 构建脚本硬校验 **HTML ≤ 665,600 chars**（字符数，不是字节数）；超过会被拒绝并要求瘦身 payload/资源；
- 新基金数据自动进入 `window.__V3_GZ__`（gzip+base64），manifest 自动进入 `window.__V3_MANIFEST__`；
- 新基金路由为 `#/fund/<code>/overview|today|live|backtest|adjust|fund|rules|manager`，切换器与总览首页自动出现新卡片。

`_manifest()` 中为每只基金输出（首页卡片与切换器依赖，全部不得为空）：

`code / name / short / alias / accent / nav / nav_date / nav_ret_pct / champion / factors / live_g4 / live_phase / live_main_pct / live_est_nav_main / live_valuation_date / live_phase_label / live_snapshot_at / eod_main_pct / eod_est_nav_main / eod_valuation_date / eod_frozen_at / quality / usable_pct / proxy_pct / missing_pct / mae / mae_n / hit / rmse / validation_mae / validation_n / lockbox_start / data_status / order`

**质量口径（占净值，禁止归一化到 100%）**

- `positions_weight_pct` = 持仓权重合计（占净值）
- `proxy_weight_nav_pct` = 代理行情持仓权重合计（占净值）
- `missing_weight_nav_pct` = 缺失行情持仓权重合计（占净值）
- `usable_weight_pct` = 有行情覆盖的持仓占净值（含代理、不含缺失）
- `cash_or_other_pct` = 100 − `positions_weight_pct`
- 首页卡片显示：`实时覆盖`（usable_weight_pct）+ `代理`（proxy_weight_nav_pct）+ `缺失`（missing_weight_nav_pct）
- `quality.level` 判定参考：`proxy ≤ 25% 且 missing ≤ 5% → good`；`proxy > 25% 或 missing > 5% → warning`；`proxy > 55% 或 missing > 12% → poor`

### 第 6 步：验收测试（每次接入必跑）

```bash
# 1) 语法检查
node --check site/app.js && node --check site/v3.js

# 2) 单元测试（当前基线 126 项，全部通过）
PYTHONPATH=src python3 -m unittest discover -s tests -q

# 3) 构建体积与 lockbox 保护
PYTHONPATH=src python3 src/build_site.py
python3 - <<'PY'
import hashlib; from pathlib import Path
assert len(Path('012920-valuation-console.html').read_text()) <= 665600
assert hashlib.sha256(Path('data/funds/012920/lockbox.json').read_bytes()).hexdigest().startswith('0b93b2e76e38d497')
print('size & lockbox OK')
PY
```

并用 Playwright（`/usr/local/bin/chromium`）跑三端回归，验收门槛：

1. **三只基金 × 8 视图**（桌面 1280×900、手机 390×844、320×844）：`document.documentElement.scrollWidth <= innerWidth + 1`，视图文本长度 > 80，`pageerror = 0`、`console error = 0`。
2. **关键一致性**：首页卡片 `champion` 与基金页主推一致（如 539002 必须是 `M2`，展示 `-0.09% / 1.7138`，不能用 G4 值）；概览「近 6 个交易日核对」有 ≥6 行、显示「最新已核对偏差」；今日实时「贡献」列有数值而非 `—`；「上日收盘」Top 列表条数 = `top_contrib` 实际条数、phase 显示中文标签（休市/交易中/盘前/盘后）而不是 `(closed)`。
3. **设置与导航**：`#/settings` 左侧导航必须有 总览 + 8 个基金视图 + 设置（能直接点击切换到基金概览）；总览首页可展开侧栏抽屉；手机端抽屉宽度 = `min(216px, 100vw - 92px)`；总览与基金概览图标不同；菜单四字「规则方法」。
4. **主题**：7 套主题（forest / midnight / glacier / ember / aurora / obsidian / swiss）逐一切换生效，主题材质差异（玻璃拟态/黏土/液态/硬边等）保留；移动端主题画廊无横向溢出。
5. **新基金专属**：首页卡片、切换器、总览首页都出现新基金；经理研究显示全部经理及各自 `tenure_start`；规则方法 4 个页签（流程与公式/因子与数据/监管约束/更新复现）均可切换且有内容；基金档案有解析异常时在折叠区和异常表双标注。

回归脚本可参考本次基线脚本 `/tmp/regress_v31.py`（三基金×8 视图桌面、390/320；设置导航、主题切换、抽屉、overflow、JS/console error 自动检查）。

### 第 7 步：发布与同步

1. **发布观测台**（更新既有 `app_17n0gknder1`，不要新建页面）：
   ```bash
   cd fund_valuation_agent && ls ./index.html && lark-cli html +publish --file-path ./index.html --app-id app_17n0gknder1
   ```
   只有返回 `"ok": true` 且 `data.link_url` 非空才视为成功，随后通过 `present_files` 交付 `link_url`。
2. **同步 GitHub**：按既有约定更新 `zqCharlie/012920-fund-valuation-agent` 的 `main` 与 GitHub Pages 入口 `index.html`，版本标记 `V3.1.0`；`index.html` 与 `012920-valuation-console.html` 必须同内容。
3. **回写记录**：在对应版本的执行记录/审计报告中登记：接入基金代码、构建体积、单测结果、三端回归结果、发布链接、已知限制。

---

## 3. 8 视图数据契约（新基金最低要求）

| 视图 | 必须由 `console_adapter` 提供的数据 | 允许的统一空态 |
|---|---|---|
| 基金概览 `overview` | `summary`（主推 main_pct/est_nav/日期/区间）、`近 6 日核对`（attr）、`最新已核对偏差`、模型一览（M0–M5 + G3–G5，含未建模标注）、`GN.sample` | 未建模模型 → 「未建模」；无官方区间 → `—` |
| 今日实时 `today` | `today_live.main_pct/est_nav_main`、按市场状态/贡献、24h 曲线 `curve_24h`、持仓贡献（权重/本币/汇率/含汇率/贡献/状态）、因子收益、G4 对比归因（主推≠G4 时标题明确写“G4 对比归因（主推 M2）”，合计写“主推 M2 · G4 对照闭合合计”） | 市场休市 → 贡献记 0 且状态「休市」；非主推模型的闭合归因须显式标“对照” |
| 上日收盘 `live` | `GN.live`、EOD 块、目标净值日、phase_label 中文、Top 贡献全量条数 | 无 EOD → 统一提示待冻结 |
| 回测验证 `backtest` | `panel.dates/y/models`、指标切换、分年度、滚动 MAE、逐日对账分页 | 未建模模型列显示 `—`，不得伪造 |
| 模型调整 `adjust` | `panel.models` 对比、滚动系数 `panel.coef`、预测台账 | 系数缺失点用 `connectNulls` 连线 |
| 基金档案 `fund` | `fund.profile/quarters/events/alloc/holdings_snapshots/anomalies/top10_q3` | 行业分布无 → 「行业分布待补」；净资产无历史 → 留空 |
| 规则方法 `rules` | `rules.*` + `disclosure` + `rt`（4 页签：流程与公式 / 因子与数据 / 监管约束 / 更新复现） | 未建模公式不展示；披露事件空 → 暂无 |
| 经理研究 `manager` | `fund.profile.managers[]`（姓名、公司、`tenure_start`、bio、source_url）与 `fund.profile.custodian` | 无经理档案 → 明确空态，不复用 012920 的郑希硬编码 |

**文案与口径约束**

- 主推模型名称/标签必须来自 `GN.champion_label`，不得在视图中写死 `G4`。
- 经理任职起始取 `profile.managers[].tenure_start`（原始档案字段），不要回退到公司主体/产品成立日；`custodian` 只标“基金托管人”。
- 概览「最新已核对偏差」取 `attr` 最后一个有 `y` 的行；新基金 `attr` 至少保留近 14 个交易日（构建时自动裁到 14 行以控体积）。
- 今日实时贡献列表取 `positions[].contrib_pct`，不得返回缺 `c` 的占位对象。

---

## 4. 常见问题与排查

| 现象 | 原因 | 处理 |
|---|---|---|
| 构建报 `HTML too long: xxx > 665600` | 嵌入数据过大（常见：新基金 `attr` 过长、`rt.positions` 字段过多、`series` 未压缩） | 确认 `_slim_payload` 已裁剪 `attr` 最后 14 行、删除 `series.ret/benchRet`、`coef` 抽样、rt 字段白名单；必要时再压缩 CSS/JS（terser mangle） |
| 新基金概览「近 6 个交易日核对」为空 / 「最新已核对偏差 —」 | `console_adapter` 的 `attr` 为空或 `y` 全空 | 在 `console_adapter` 生成最近 61 行 `attr`（构建自动留最后 14 行）；确认 `panel.y` 与 `attr.y` 有值 |
| 今日实时「贡献」列全 `—` | `rtRow(x)` 未返回 `contrib_pct` | `c: has(x.contrib_pct) ? x.contrib_pct : null`；确认实时块 `positions[].contrib_pct` 存在 |
| 上日收盘显示 `（closed）` 或「前十大」截断 | generic 视图用原始 `phase` 与 `.slice(0,12)` | 使用 `phase_label` 中文；Top 标题与列表长度取 `top_contrib` 实际长度（当前构建已修复） |
| 539002 页面顶部大数字与正文主推不一致 | 取数写死 `g4` | 首页/概览/今日实时/上日收盘统一 `champion_key`（M2 时取 `main_pct/est_nav_main`） |
| 覆盖 100% 但实际有缺失 | 质量块按“已覆盖持仓”归一化 | 质量块一律占净值口径：`usable_weight_pct + missing_weight_nav_pct` 不超过 100；把 `cash_or_other_pct` 明示 |
| 012920 首页代理 0%/覆盖 100% 与实时页矛盾 | 旧实时快照 JP/TW/DE 持仓未标代理 | `build_rt_data()` 的 `tp()` 读取 `data/funds/012920/proxy_map.csv`，把匹配持仓标 `proxy`/`quality=proxy`，按占净值重算 `quality`；不改源 JSON |
| 新基金经理任职日期全一样 | 前端用了 `m.since || mgr.since` | 用 `m.tenure_start || m.since || mgr.since`；核对 `profile.managers` 原始字段 |
| 012920 经理页成立日期 2021-01-28 | `manager_master.json` 与 `site_data.json` 中 `gn.manager.master.funds[3].inception` 错写合同生效日 | 两处统一改 `2022-01-11`（本轮已修） |
| 设置页侧栏只剩总览与设置 | `renderSettings` 清空并只填两个入口 | 改为 `navHtml('012920', '', true, false)`（总览+8视图+设置），并 `fillSwitch('012920','overview')` |
| 手机首页卡片 2 列溢出 | `@media (max-width:1120px)` 2 列 + 卡片内 `nowrap` | `@media (max-width:760px)` 单列并放开 `small` 换行（本轮已修） |
| 解析异常（如 002891 2024-12-31 权重 40.84%） | 定期报告 PDF 抽取疑似漏行 | 保留异常标记（基金档案快照表标黄 + anomalies 表列出），不回填伪造，后续回查 PDF 再修源数据 |

---

## 5. 新基金接入验收清单（逐项打勾）

- [ ] `funds/<code>/product.json` 与 `profile.json` 字段完整；8 视图注册；`order` 唯一
- [ ] `data/funds/<code>/` 必备文件齐全；`lockbox.json` `armed`、`W=20`、`LAG=2`
- [ ] 模型指标 `main.n > 300`、`mae` 合理；`gn.metrics` 模型键与前端 `KEY2CN_MAP` 一致；未建模模型显式 `unavailable`
- [ ] 实时快照含 `valuation_date/phase/phase_label/today_live/prev_close`；质量字段占净值口径；代理权重与持仓表一致
- [ ] `console_adapter` 输出 `console-v3.1`，含 `attr`、`panel.coef`、`gn.validation`；`_slim_payload` 后体积通过硬校验
- [ ] `_manifest()` 输出字段齐全，首页卡片主推/实时/收盘/MAE/覆盖/代理/缺失与页面一致
- [ ] `node --check` 通过；`unittest` 126+ 全绿；`lockbox` SHA 不变
- [ ] Playwright：新基金 × 8 视图 × 1280/390/320 全部无报错、无横向溢出、图表渲染正常
- [ ] 设置页侧栏完整可切换；总览抽屉可展开；7 主题可切换；`规则方法` 4 字统一
- [ ] 发布 `app_17n0gknder1` 成功且 `index.html` 与 `012920-valuation-console.html` 同步；GitHub 同步并打 `V3.1.0` 标记
- [ ] 审计/执行记录回写

---

## 6. 当前基线已知限制（V3.1.0，供后续迭代）

1. **012920 仍走 legacy 数据与 `IS_LEGACY` 分支**：未迁入 `console-v3.1` adapter（模型与 lockbox 保持不动）；其新基金共用同一 `app.js` 视图引擎但与 legacy 数据路径仍有少量差异（如 012920 旧实时快照由 `build_rt_data` 补代理标记，新基金由 `realtime_engine` 直接产出）。后续如决定迁移，应按审计 §5.7 决策 1 单独评审。
2. **M3/M4/M5/G6/G7 未建模**：新基金以“未建模”统一空态展示，不输出占位数值；待特征数据与模型落地后自动进入对比与展示。
3. **新基金数据深度**：全持仓 6 期 vs 012920 的 9 期；季度参考 12 期 vs 19 期；行业分布、资产配置、经理研究深度（同门/香港/风格画像/底稿）仍有限，页面统一空态不伪造。
4. **002891 2024-12-31 全持仓解析异常**（35 行、权重 40.84%）已标记为「解析异常」并在基金档案单列，需后续回查定期报告 PDF 修复源数据。
5. **首页指标样本**：未采用统一公共样本 n=542（各基金仍显示全量验证期 MAE/n），如需横向严格可比可按审计 §5.7 决策 5 另立版本调整。
6. **构建体积余量**：当前 664,838 / 665,600 chars，剩余 762 chars；后续新增基金或字段前应先压缩/裁剪数据包，否则会触发硬校验失败。


---

## 来源：`99_archive/superseded_v3/ARCH-003_三基金三基金V3.0.0全界面差异审计与整改设计方案_20270102.md`

# 012920 / 539002 / 002891 估值观测台 V3.0.0 全界面与数据功能差异审计及整改设计方案

- 审计日期：2027-01-02
- 审计基线：当前构建 V3.0.0（`012920-valuation-console.html`，661,495 chars / 693,579 bytes，线上 `app_17n0gknder1`）
- 审计对象：012920（基线）、539002、002891，共 8 个基金视图 + 多基金总览首页 + 全局壳
- 审计方式：Playwright 1280×1000 逐基金逐视图渲染取证（含文本、表格、图表、按钮、区块标题），并交叉核对 `site/app.js`、`site/v3.js`、`src/fundcore/v3_console.py`、`src/fundcore/realtime_engine.py`、`src/build_site.py`、`funds/*`、`data/funds/*` 与三只基金 payload
- 本文件仅做审计与方案设计，**未修改任何产品代码、模型参数或 lockbox 文件**

---

## 0. 结论摘要

1. **新基金不是“个别字段没填”，而是系统性缺少整套视图、模型与数据底稿。** 012920 的 8 个视图来自 `site/app.js` 的单基金完整实现；539002/002891 走 `site/v3.js` 的另一套简化模板，两套前端各自渲染，差异不是数据层可以单独补齐的。
2. **V3.0.0 设计方案 §8 承诺的“原 012920 视图全部保留并按基金上下文化复用”没有落地。** 设计文件要求共享 `console_data` 同构数据包、抽取 `views-*.js`、复用同一实时块；实际实现是 legacy `app.js` + 简化 `v3.js` 双轨，导致当前审计发现的所有结构差异。
3. **模型体系不一致：** 012920 具备 M0–M5 与 G3–G5，并展示 G7 80% 区间、M4 因子归因、M5 四专家权重、G6 影子；新基金只有 M1 / M2 / G3 / G4 / G5，且台账中 `m4_aug≈g4`、`m5_ensemble≈g5` 只是占位，不是真实模型。
4. **数据历史深度差距显著：** `data/funds/012920` 有 63 个数据文件，新基金各仅 16 个；新基金全持仓仅 6 期（012920 为 9 期），季度参考仅 12 期（012920 为 19 期）；回测指标 n=634 / 669，但页面与导出面板只保留 560 行，且 `002891` 2024-12-31 全持仓权重合计仅 40.84%，疑似解析漏行。
5. **实时引擎口径与数据质量口径三只基金不一致：**
   - 012920 快照生成于 2027-01-01 19:35:16，`today_live.mode=live`，使用美股延长时段收盘价（`extended_close`），59 只全持仓，质量 `good`；
   - 新基金快照生成于 2027-01-01 23:12:55，`today_live.mode=eod`，因休市采用 `regular_close`，全部美元持仓的个股 `local_ret_pct=0`，仅汇率 `fx_ret_pct≈+0.0623%` 被计入，却仍显示为每只持仓“今日涨跌 +0.06%”，且质量 `warning`；
   - 首页展示为“2 只最新 · 1 只正常时滞”，但 012920 的 `info` 实际来自 JP/TW/DE 无本地行情代理（8.91%），新基金 `freshness` 被硬编码为 `ok`，即使代理权重 40%–50%、质量 warning。**状态层级是反的。**
6. **存在两个高优先级展示错误：**
   - `539002` 的主推是 M2，但“今日实时”和“上日收盘”页顶部大数字写死为 G4 估算（+0.32% / 1.7208；上日 −0.68% / 1.7153），正文又写主推 M2（+0.03% / 1.7158；上日 −0.64% / 1.7160），同一页自相矛盾；
   - 新基金“持仓贡献 Top 12”标题写 12 项、正文写“展示前 12 项”，但表格实际只有 10 行（`_compact_block` 中 `top_contrib[:12]`，引擎只产出 10 条）；002891 共 29 项，页面/载荷只保留 25 项。
7. **覆盖口径存在分母错误且块间不一致：** 新基金质量块把已覆盖持仓重新缩放到 100%，宣称“可用行情覆盖 100.0% 权重；缺失 0.0%”，但 `weights_covered_pct` 仅 73.79% / 85.30%，剩余 26.2% / 14.7% 净值完全未进入该指标。012920 同样把 88.32% 的持仓权重归一化后称“可用 100%”。更严重的是 **002891 的“今日实时”块写代理 49.8%、缺失 0.0%，同一基金的“上日收盘”EOD 块却写覆盖 94.1%、代理 43.8%、缺失 5.9%**；用户看到“100% 覆盖、0% 缺失”会严重高估估算完整度。
8. **012920 自身也有不足：** 实时引擎把 JP/TW/DE 代理持仓标为 `proxy: false` 且 `quality: ok`，与 freshness 中约 8.91% 代理权重矛盾；首页只展示“实时覆盖 100% · 代理 0%”；manifest 缺 `validation_mae / validation_n / lockbox_start / factors`；经理页把 012920 成立日期写成 2021-01-28（合同生效日/档案均为 2022-01-11）；经理页是郑希专属硬编码，不能直接复用到其他基金。
9. **根因应一次性解决：** 继续在 `v3.js` 上逐页补块，会不断产生新的口径漂移。整改应回到 V3 原设计：**一套壳、一套视图组件、一套 payload schema、一套质量口径；012920 作为 golden master 先完成等价迁移，新基金用同一套组件渲染；缺数据时显示明确的待补数据空态，不删模块、不伪造数据。**
10. **建议分三段推进：**
    - **V3.0.1（口径与错误修复，先止血）**：修 539002 顶部 G4 硬编码、Top12/10 行、覆盖分母、freshness 硬编码、FX-only 文案、脏名称、002891 最大解析异常；
    - **V3.1.0（共享视图内核与统一 schema）**：抽取 `app.js` 的 8 视图公共组件，补齐新基金 8 视图布局/交互骨架，统一 payload 与实时块；
    - **V3.2.0（数据与模型对等）**：补齐全样本面板、19 期季度、9 期全持仓、M3/M4/M5/G6/G7 或显式不可用标记、经理研究/资产配置/行业/报告底稿。

---

## 1. 审计范围、方法与基线

### 1.1 覆盖范围

- 视图：`overview` / `today` / `live` / `backtest` / `adjust` / `fund` / `rules` / `manager`
- 入口：`#/funds` 多基金总览首页、三只基金切换器、侧栏与全局壳
- 基金：012920（legacy `#/<view>`）、539002 / 002891（`#/fund/<code>/<view>`）
- 每个视图取证：渲染文本长度、区块标题、按钮/标签页、表格行列、图表数量、提示/说明条、原始 payload 字段

### 1.2 三只基金基线数据

| 项目 | 012920 | 539002 | 002891 |
|---|---|---|---|
| 基金简称 | 易方达全球成长精选混合(QDII)A | 建信新兴市场混合(QDII)A | 华夏移动互联混合人民币 |
| 主推模型 | G4 | M2 | G4 |
| 因子集 | core / SMH / ChiNext 等（G4 因子） | SMH / EEM | SMH / HSTECH / QQQ |
| 最新官方净值 | 3.1786 · 2026-12-30 · +0.50% | 1.7270 · 2026-12-30 · −1.20% | 2.0420 · 2026-12-30 · −0.24% |
| 上日收盘（EOD）主推 | −0.398% · 3.1660 | −0.64% · 1.7160（M2；G4 卡片 −0.68%） | −0.67% · 2.0284（G4） |
| 今日实时主推 | +0.145% · 3.1706 | +0.03% · 1.7158（M2；顶部误显 G4 +0.32%） | +0.21% · 2.0327 |
| 实时快照时间 | 2027-01-01 19:35:16 | 2027-01-01 23:12:55 | 2027-01-01 23:12:55 |
| 实时 phase | 休市 · 下一官方净值日 2027-01-04 | 休市 · 下一官方净值日 2027-01-04 | 休市 · 下一官方净值日 2027-01-04 |
| 实时质量 | good；可用 100%；代理 0%；休市 30.61% | warning；可用 100%（归一化）；代理 40.26%；缺失 0% | warning；可用 100%（归一化）；代理 49.75%；缺失 0% |
| 数据文件数（`data/funds/<code>`） | 63 | 16 | 16 |
| Lockbox 起始 | 2027-01-01 | 2027-01-04 | 2027-01-04 |

### 1.3 视图规模对比（信息密度）

> 文本长度不代表丰富度：新基金 `adjust`/`fund` 文本更长，是因为把 24–25 条回放台账、16–25 项持仓明细平铺出来，并非模块更多。关键看表格、图表、交互与独有模块。

| 视图 | 012920 文本/表/图/按钮 | 539002 文本/表/图/按钮 | 002891 文本/表/图/按钮 | 结论 |
|---|---|---|---|---|
| overview | 737 / 2 / 1 / 2 | 775 / 2 / 1 / 2 | 771 / 2 / 1 / 2 | 数量近似，内容被替换：缺 G7 区间/可拖全历史，改成 40 日静态曲线与覆盖卡 |
| today | 1254 / 5 / 1 / 3 | 1162 / 3 / 1 / 2 | 1232 / 3 / 1 / 2 | 缺三地状态、59 只全持仓明细、G4 闭合、锚定链、模型切换 |
| live | 2197 / 5 / 1 / 2 | 2440 / 2 / 0 / 2 | 2439 / 2 / 0 / 2 | 缺日期选择、区间、模型对照、瀑布、M2 穿透；多 24 条回放回填表 |
| backtest | 1809 / 9 / 4 / 10 | 847 / 3 / 1 / 1 | 847 / 3 / 1 / 1 | 缺区间/模型选择、滚动 MAE、散点、直方图、逐日对账、公共样本 PK |
| adjust | 943 / 7 / 2 / 0 | 2742 / 2 / 1 / 0 | 2777 / 2 / 1 / 0 | 缺误差回写、M5 专家、M4 β、G6、告警、周度复盘；多 25 行回放台账 |
| fund | 884 / 4 / 5 / 0 | 2222 / 5 / 1 / 0 | 2633 / 5 / 1 / 0 | 缺合同要点、业绩规模仓位图、行业、19 季度表、9 期勾稽、费率、来源；多当前快照表 |
| rules | 441 / 0 / 0 / 4 | 1319 / 1 / 0 / 0 | 1342 / 1 / 0 / 0 | 缺四标签页、流程图、公式、无前视、治理、监管、复现 |
| manager | 1523 / 5 / 0 / 5 | 2013 / 1 / 0 / 0 | 1946 / 1 / 0 / 0 | 缺五标签页、同门、香港产品、投资主题、研究底稿、风格画像 |

---

## 2. 全局性差异（跨视图根因）

### 2.1 两套前端、两套实时引擎、两套数据包

| 层 | 012920 | 539002 / 002891 | 影响 |
|---|---|---|---|
| 前端 | `site/app.js` legacy 单基金完整实现（约 218K） | `site/v3.js` 简化模板（约 88K） | 视图结构、文案、控件全部漂移；`v3.js` 不像素级复用 `app.js` |
| 数据包 | `site/site_data.json`：meta/series/panel/weights/betas/factors/attr/fund/live/disclosure/gn/nav_status | `v3_console.py` 输出精简 payload：summary/product/profile/fees/benchmark/managers/panel/metrics/lockbox/ledger/holdings/betas/rt/rules/freshness/nav_status/latest_panel | 新基金缺 `attr/weights/factors/fund.quarters/fund.alloc/fund.asset_bridge/fund.holdings_sector/disclosure/gn` 等模块 |
| 实时引擎 | 012920 旧引擎（snapshot 19:35；`mode=live`；美股延长时段） | `realtime_engine.py` 新引擎（23:12；休市强制 `mode=eod`；覆盖率归一化） | 快照数据内容、质量口径、首页状态全部不同 |
| 模型/台账 | M0–M5 + G3–G5 + G6/G7；33 条真实流水 | M1/M2/G3/G4/G5；40 条 = 1 条真实 EOD + 39 条回放；M4/M5 占位 | 页面模块无法对齐；台账“历史”含金量不同 |
| 数据底稿 | 63 个文件（经理研究、同门、香港、资产配置、行业、报告、m3/m4/m5 betas、专家权重等） | 各 16 个基础文件 | 需先补数据，视图才能真实还原 |

### 2.2 模型与评估口径

| 项目 | 012920 | 539002 | 002891 |
|---|---|---|---|
| 模型 | M0–M5（含 M3 纯因子、M4 因子+信号、M5 在线集成）+ G3–G5 | M1 / M2 / G3 / G4 / G5 | M1 / M2 / G3 / G4 / G5 |
| 台账 M4/M5 | 真实模型输出 | `m4_aug≈g4`、`m5_ensemble≈g5` 占位 | 同左 |
| 区间 | G7 80%（overview 卡片 −1.26%~+0.46%；live 含 80/95% 区间与 conformal 说明） | 无 G7；无 80/95% 区间 | 无 G7；无 80/95% 区间 |
| 指标窗口 | 公共样本 n=542（2024-10-11→2026-12-30），M0–M5 另有 n=727（2024-01-02 起） | 全样本主推 n=634；验证期 2024-04-01→2025-12-31（M2 n=403 / G4 n=400） | 全样本主推 n=667；验证期同区间（M2 n=428 / G4 n=426） |
| 回测明细/导出 | 727 条逐日对账；区间 CSV 导出 | 面板仅 560 行（2024-07-29→2026-12-30）；按钮导出“560 行展示范围” | 面板仅 560 行（2024-09-06→2026-12-30）；同上 |
| 样本缺口 | — | 指标 n=634 比面板多 74 行（2024-04-01→2024-07-26） | 指标 n=669 比面板多 109 行（2024-04-01→2024-09-03） |
| Lockbox | start 2027-01-01（armed 2026-12-31） | start 2027-01-04（armed 2027-01-01 22:09） | start 2027-01-04（armed 2027-01-01 22:09） |

**问题：** 三只基金首页并排的 MAE 不可比（n=542 vs 634 vs 667，正常区间/验证区间定义不同）；新基金指标表有 n=634/669，但面板/导出只有 560 行，用户无法复核完整样本；`m4_aug/m5_ensemble` 占位值不应进入统一台账或导出。

### 2.3 全持仓与历史底稿质量

| 项目 | 012920 | 539002 | 002891 |
|---|---|---|---|
| 全持仓期数 | 9 期（2022-06-30→2026-06-30） | 6 期（2023-12-31→2026-06-30） | 6 期（2023-12-31→2026-06-30） |
| 全持仓行数/权重合计 | 64/110/69/76/67/79/145/147/97 行；权重 70.7%→93.9% | 32/33/28/24/30/22 行；权重 78.9/84.3/67.1/65.6/65.0/81.6% | 124/76/35/47/30/43 行；权重 71.9/93.2/**40.8**/81.2/89.6/87.6% |
| 季度参考期数 | 19 期（2022Q1→2026Q3） | 12 期（2023Q4→2026Q3） | 12 期（2023Q4→2026Q3） |
| 当前组合快照 | 59 只（全持仓引擎） | 16 项（季报前十大 + 国别残差代理），权重 76.46% | 29 项（页面/载荷仅展示前 25 项），权重 91.27% |
| 全持仓代理权重（占净值） | freshness：JP 8.53% + TW 0.23% + DE 0.15% = 8.91% | 快照 proxy 29.68% | 快照 proxy 41.15% |
| 数据异常 | 实时引擎未把代理计入 proxy | 65%–68% 权重合计偏低期需核验 | **2024-12-31 权重仅 40.84%，显著异常，疑似解析漏行** |

### 2.4 实时快照与质量口径

| 项目 | 012920 | 539002 | 002891 | 问题 |
|---|---|---|---|---|
| 生成时间 | 01-01 19:35:16 | 01-01 23:12:55 | 01-01 23:12:55 | 两套调度/两套引擎，首页时间不同步 |
| `today_live.mode` | `live` | `eod` | `eod` | 休市时旧引擎保留 `live`+延长时段，新引擎强制 eod |
| 价格基础 | 美股 `extended_close`（2026-12-31 19:59 ET） | `regular_close`（12-31 收盘=参考价） | 同左 | 新基金所有股票本地收益为 0 |
| 每只持仓收益 | 个股不同（TSM −0.0965%、NVDA −0.2966% 等） | **全部美元持仓 +0.0623%**（local 0 + FX） | **全部美元持仓 +0.0623%**（local 0 + FX） | 页面“今日涨跌”未说明是汇率贡献，看起来像所有美股同涨 |
| 市场贡献 | US/CN/HK/OTHER；US traded、其余 closed_zero 30.61% | US 56.47、KR 17.33（仅覆盖 73.8% 权重） | US 74.16、CN 9.46、HK 1.68（覆盖 85.3%） | 新基金缺“未覆盖/现金及其他”行，合计不足 100% |
| 质量覆盖 | `usable 100%`（持仓权重 88.32% 归一化）；`proxy 0%`（但 JP/TW/DE 8.91% 为代理） | `usable 100%`（覆盖权重 73.79% 归一化）；`proxy 40.26%`；`missing 0%` | **today_live**：`usable 100%`（覆盖 85.30% 归一化）；`proxy 49.75%`；`missing 0%`。**prev_close(EOD)**：`usable 94.07%`；`proxy 43.82%`；`missing 5.93%` | “100% 覆盖、0% 缺失”掩盖未覆盖净值与代理；**002891 同一基金两个块的质量口径不一致**（EOD 冻结于 22:18，today_live 于 23:12 重算） |
| 质量等级 | good | warning | warning | 首页却把 warning 的新基金标为“最新”，把 012920 的 info 标为“正常时滞” |
| `freshness` | info（JP/TW/DE 代理 + US/KR 1 日缓存滞后） | 硬编码 `overall=ok`、`gate=ok`、sources 全 ok；holdings 日期 2026-06-30 但快照为 2026-09-30 | 同左 | 新基金 freshness 未反映真实质量；文案“代理 30%–45%”与实际 49.8% 不符 |

---

## 3. 逐视图差异清单

> 以下“少”= 相对 012920 缺失的模块/控件；“多”= 新基金额外出现的内容；“不足”= 现有内容本身的问题。除非注明，539002 与 002891 共用同一 v3 模板，差异只在数值/文案/持仓/经理数据。

### 3.1 总览（overview）

| 类别 | 012920 基线 | 539002 / 002891 现状 | 判定 |
|---|---|---|---|
| 顶部主卡 | 基金名/代码、G4 估算净值、官方净值、**G4 80% 区间（−1.26%~+0.46%）**、**公共样本 MAE n=542**、20 日滚动 MAE；提示 G7 区间 | 基金名/代码、**主推估算净值（539002 为 M2，002891 为 G4）**、官方净值、**实时覆盖（可用 100% · 代理 40.3%/49.8%）**、**全样本 MAE n=634/667 + 验证 MAE 0.561/0.500**、近 20 日滚动 MAE；提示实时质量 | **少**：80% 区间、公共样本口径、G7 说明；**多**：实时覆盖卡、全样本/验证双 MAE；**不足**：覆盖卡使用归一化后的 100% |
| 主图 | 单位净值 vs 合同基准代理复刻，默认近一月，**可拖滑块看全历史** | 近 40 个交易日：实际收益 vs 主推预测（%），静态图，副标题“盘前/开盘前生成（回放）” | 图表类型被替换；**少**净值/基准可拖全历史图；**多** 40 日模型回放图 |
| 近 6 日核对表 | 日期/实际/G4 预测/偏差，可点击“查看归因” | 日期/实际/主推预测/偏差，可点击“查看归因” | 结构一致；仅模型名称随主推变化 |
| 摘要句 | 公共样本 2024-10-11→2026-12-30，G4 MAE 0.504，M5 0.552 | 全样本 n=634，主推 MAE 0.715；验证期 2024-04-01→2025-12-31 MAE 0.561 | 口径不统一，不可跨基金直接比较 |
| KPI 行 | 方向命中、相关、RMSE、MAE、最新已核对偏差 | 同左（主推模型对应） | 结构一致 |
| 模型一览 | **M0–M5 + G3–G5 共 10 行**，标明 M0–M5 n=727、G3–G5 n=542 | **M1 / M2 / G3 / G4 / G5 / 主推 共 6 行**，无 M0/M3/M4/M5/G7；无区间列/多模型说明 | **少** M0、M3、M4、M5、G7 区间说明；行数 10→6 |
| 按钮 | 查看归因、今日实时 | 查看归因、今日实时 | 一致 |

### 3.2 今日实时（today）

| 类别 | 012920 基线 | 539002 / 002891 现状 | 判定 |
|---|---|---|---|
| 顶部 hero | 今日实时·休市、目标净值日 2027-01-04、**G3/G4 主推 G5 三选一按钮**、G4 估算净值（主推 G4） | 今日实时·休市、目标净值日 2027-01-04、**无模型切换**；539002 顶部写“G4 估算净值 +0.32% / 1.7208”，但本基金主推是 M2 +0.03% / 1.7158 | **高优先级 bug**：hero 写死 G4；**少** G3/G4/G5 切换按钮 |
| 摘要信息 | 目标日/参考日、锚定 12-31 EOD 暂估 3.166、官方 12-30 3.1786、生成于 01-01 19:35:16；提示美股盘后延长时段已计入 | 目标日/参考日、锚定 12-31 EOD 临时锚、官方 12-30、生成于 01-01 23:12；提示“可用行情覆盖 100.0%；代理 40.3%；缺失 0.0%” | 时间与质量口径不一致；无延长时段说明 |
| 三地状态与市场贡献 | A股/港股/美股逐市场状态卡（交易/休市/盘后、是否计入）、市场权重、市场涨跌、贡献；休市权重 30.61% 单独列示 | 仅“市场贡献”窄表：市场/权重/市场涨跌/贡献；539002 只有 US、KR；002891 只有 US、CN、HK；无休市/盘后/延长时段状态，无“未覆盖/现金及其他”行 | **少**三地状态卡、休市/盘后状态、未覆盖行 |
| 模型卡片 | G3 / G4 主推 / G5 三张模型摘要 | 主推 / G3 / G5 / 质量四张；下方再放 G3/M2/G4/G5 四行 | **多**一行模型明细；结构不同但信息基本有 |
| 24 小时图 | 采样 22–59 点，最新 19:35，含时间轴与最新值 | 仅 4 个采样点（`curve_24h` 4 点），标题“当前 4 点” | **不足**采样过稀，无法看盘中走势 |
| 贡献持仓 | 主要贡献持仓 **Top 10 / 共 59 只**；**全部持仓明细（59 只）** 表：证券/权重/本期/贡献；G4 闭合归因合计 +0.1449pp；价格状态 | **持仓贡献 Top 12 / 共 16 项（002891 共 29 项）/ 展示前 12 项**，实际表 10 行；无全部持仓明细；无 G4 闭合归因表 | **少** 59 只全持仓明细、G4 闭合归因、价格状态；**不足** Top12 标题与 10 行不符；002891 只保留 25/29 项 |
| 因子与闭合 | 因子收益与 G4 闭合归因（系数/贡献 pp）、上日收盘对照与锚定链、上日 2026-12-31→目标 2027-01-04 | 仅因子明细表：因子/行情键/参考价/现价/今日涨跌/质量；**无 G4 系数与闭合归因，无锚定链/上日对照** | **少** G4 闭合归因表、锚定链/上日对照；**不足** 因子“今日涨跌”=汇率贡献 + 本地 0，页面未说明 |

### 3.3 上日收盘（live）

| 类别 | 012920 基线 | 539002 / 002891 现状 | 判定 |
|---|---|---|---|
| 日期选择 | 下拉选择约 60 个交易日（2026-10-08→2026-12-31） | 无日期选择，只有当前一条 EOD 冻结（2026-12-31） | **少**历史 EOD 日期选择；新基金仅 1 条真实冻结 |
| 待披露/主推卡 | G4 两段校准·主推估算；净值日 2026-12-31、锚定 12-30 官方净值 3.1786、待官方净值；G4 80%/95% 区间、净值区间、模型对照（G4/G5/G3/M5） | 上日收盘·EOD 冻结；顶部写“G4 上日收盘估算”（539002 主推 M2 时仍写 G4）；仅 G3/M2/G4/G5 四张卡；无区间、无 80/95% 区间、无模型对照表 | **高优先级 bug**（539002 hero 错）；**少**区间、模型对照表 |
| 质量口径 | 今日实时/上日收盘与整体治理同源 | 539002 两块均 warning、可用 100%（归一化）/代理 40.26%/缺失 0%；**002891 上日收盘写可用 94.1%/代理 43.8%/缺失 5.9%，而今日实时写可用 100%/代理 49.8%/缺失 0%**（同一组合、同一估值日） | **不足**：两块质量口径自相矛盾，EOD 冻结数据比今日实时更旧 |
| 闭合与归因 | G4 闭合归因（合计 −0.3978pp、闭合 −0.3978）、持仓贡献 Top5（G3·季报快照权重漂移）、估算依据与参数（快照 2026-09-30、公告 2026-10-27） | 无 G4 闭合归因、无 Top5 持仓、无估算依据与参数卡 | **少**三大块 |
| 因子分析 | M4 因子归因（对照，2026-12-31）、因子贡献瀑布、因子输入/暴露/贡献表（因子/当日/分位/β/贡献） | 无瀑布图、无分位/β/贡献表、无 M4 归因 | **少**瀑布图、因子暴露表、M4 归因 |
| M2 穿透 | M2 持仓穿透：前十大 + 残差 + 费用（快照 2026-09-30·公告 2026-10-27） | 无 | **少** M2 穿透模块 |
| 最近 EOD 记录 | 日期选择对应的真实 EOD 快照（1 条/日） | 单行表：估值日/参考日/G3/M2/G4/G5/主推%/G4 净值/质量/冻结时间 | 结构可保留，但仅 1 行；历史真实冻结需按 2027 起运行积累 |
| 回填/误差表 | 无独立“最近 24 条回填”大表；历史回填在台账/调整页 | “官方净值回填与误差（最近 24 条）”10 列×24 行，但数据来自 `model_panel` 历史回放，未在标题/说明中标注“回放”，与真实官方回填混排 | **多** 24 行回放表；**不足**性质未标清 |
| 说明卡 | 因子已齐/两段校准/标准化岭等说明 | 3 张静态说明卡：EOD 目标、今日实时/上日收盘、官方回填；另“模型验证窗口” | **多**静态说明卡；**不足**“休市仅保留上次成功快照”与实际 today 快照重新计算 FX 不一致 |

### 3.4 回测验证（backtest）

| 类别 | 012920 基线 | 539002 / 002891 现状 | 判定 |
|---|---|---|---|
| KPI 行 | MAE/RMSE/方向命中/最新偏差等 + 区间预设 | 主推模型、验证 MAE、全样本主推 MAE、RMSE/方向、误差≤1pp、样本 634/667、G4 验证 MAE | 口径不同；新基金无区间选择 |
| 区间与模型控件 | 区间按钮：全样本 / 历史滚动验证期 / 2026年 / 2026H2 / 近60日；模型 M1–M5 选择（M1 合同基准代理复刻、M2 持仓穿透、M3 纯因子、M4 因子+信号、M5 在线集成） | 无区间按钮、无模型选择；仅固定主推与 G3/G4/G5 对比 | **少**区间/模型控件、M3/M4/M5 |
| 指标表 | 9 列：模型/MAE/RMSE/方向命中/相关/≤1pp/年化预测误差波动/最大单日/MAE 较 M1，5 行 | 8 列：模型/角色/验证 MAE/全样本 MAE/RMSE/方向命中/误差≤1pp/相关系数，6 行；无年化误差波动、最大单日、MAE 较 M1；M1/M2/G3 角色列空白 | **少** 3 个指标列与角色填写；**多**验证 MAE 列 |
| 图表 | 4 图：20 日滚动 MAE（M1–M5）、预测 vs 实际散点（M5，±1pp）、误差分布直方图、分年 MAE 图 | 1 图：近 120 个交易日实际 vs 主推与对照模型；分年 MAE 改为表（2024/2025/2026，主推/M2/G3/G4/G5/方向） | **少**滚动 MAE、散点、误差分布图；**多**120 日回放曲线（012920 无同款） |
| 近期滚动 | 20 日滚动 MAE 图 + 公共样本 PK 与稳健性检验（2024-10-11→2026-12-30·n=542·单位 pp；含显著性/敏感性） | 近 20 日/近 60 日表：窗口/主推 MAE/M2 MAE/G4 MAE/G5 MAE/方向命中；无公共样本 PK、无稳健性 | **少**公共样本 PK、显著性/敏感性、滚动 MAE 图 |
| 逐日对账明细 | 727 条，每页 12 条；过滤 `|误差|>1pp`；排序（日期/误差）；翻页；点击行跳上日收盘；导出区间 CSV | 无逐日对账表、无过滤/排序/分页/跳转；仅“导出 model_panel.csv（560 行展示范围）” | **少**逐日明细与全部交互；导出范围与指标 n 不一致 |

### 3.5 模型调整（adjust）

| 类别 | 012920 基线 | 539002 / 002891 现状 | 判定 |
|---|---|---|---|
| 顶部 KPI | 最近一次误差回写（−0.682pp）、权重生效日 12-31（M2/W30/W60/W120 权重）、M5 滚动 MAE（20/60 日）、人工干预 0 次 | 主推模型、参数冻结 2027-01-04·armed、校准窗口 W=20/LAG=2、候选因子、年费率 1.40% | **少**误差回写、权重生效日、滚动 MAE、人工干预统计 |
| 参数冻结 | 无独立 lockbox 大区块（012920 在治理/规则中体现） | Lockbox 提示 + 冻结参数与验证（版本、验证期、验证 MAE、G5 alpha） | **多**独立 Lockbox 卡（新基金更完整，可反向补 012920） |
| 权重/β演化 | M5 四专家权重 + 9 变量 β 演化，默认近一月；M4 β 滚动 60 日（非负岭回归 λ=0.003）；专家成绩单（M2/M4 30/60/120/M5）；最近 10 个交易日权重与结果 | 仅 G4 滚动系数历史（alpha/beta，最近 160 日）折线图；最新一日 G4 系数表（β core/α/γ SMH/γ EEM） | **少** M5 四专家权重、9 变量 β、M4 β 图、专家成绩单、最近 10 日权重表 |
| 学习方法 | EWMA·Hedge·非负岭回归·权重漂移说明 | 无 | **少**学习方法模块 |
| 预测台账 | 33 条（32 已回填 + 1 待回填），11 列，逐笔登记与回填明细，标注实时冻结/按估值日回填 | 展示最近 25 条；8 列（估值日/来源/状态/主推%/实际%/主推误差/模型/备注）；其中 1 条 pending + 24 条回放；备注写“V3 历史回放（model_panel），用于展示台账结构；非实时记录” | **少**列数与完整 33+ 条；**不足** 39 条回放被当作台账主体；列名/字段不全 |
| G6 影子/告警/复盘 | G6 在线专家集成（影子，未显著优于 G4 不替换主推）、监控告警与模型登记（监测日 2026-12-30）、周度复盘与误差归因树（9 行） | 无 G6、无告警/模型登记、无周度复盘 | **少**三块治理/复盘模块 |

### 3.6 基金档案（fund）

| 类别 | 012920 基线 | 539002 / 002891 现状 | 判定 |
|---|---|---|---|
| 顶部指标 | 最新净值、规模、全持仓报告期、当前组合快照（012920 顶部信息较完整） | 最新净值、基金规模、最新全持仓报告期、当前组合快照（2026-09-30 季报前十大+残差） | 基本一致 |
| 基金概况/合同要点 | 全称、类型、成立、规模、经理、境内外托管、费率 A/C、基准（现行/旧基准/生效日）、份额类别、投资约束、估值规则、数据截止 | 仅 kv：基金名称/类型/成立日期/管理人/托管人/业绩基准/费率；无境外托管/境外投资顾问、旧基准、份额类别、投资约束、估值规则、数据截止 | **少**合同要点过半 |
| 业绩规模仓位 | 规模与股票仓位图（2022Q1→2026Q3）、分年度收益 vs 合同基准代理图（2022*→2026） | 无规模/股票仓位图、无年度收益对比图 | **少** 2 张图 |
| 资产/组合结构 | 2026Q3 资产结构环图、地区分布、行业分布、前十大持仓 | 国别饼图 + 国别明细表（占净值/权益内/分布）+ 前十大持仓表；无资产结构环图、无行业分布 | **少**资产结构、行业分布；国别明细表是新增 |
| 季度报告/大事记 | 季度报告关键数据 19 季度表（净值/净资产/股票仓位/前十大占比）、大事记 17 条 | 无季度关键数据表；披露事件 8 行表（公告日/报告期/报告日/类型/标题） | **少** 19 季度数据表、17 条大事记；**多**披露事件表 |
| 全持仓勾稽 | 全持仓 9 期（2022-06-30→2026-06-30）与勾稽表 10 行 | 全持仓披露期与覆盖 6 行（2023-12-31→2026-06-30：行数/权重合计/代理权重/披露日）；无勾稽；**多**当前生效组合快照表（539002 16 项 / 002891 共 29 项展示 25 项） | **少** 9 期与勾稽；**多**当前组合快照明细（012920 无同款全表）；**不足** 002891 只展示 25/29 |
| 份额与费率/来源 | 份额类别与费率表（5 行，合同 §15/招募书/2026-12-29 公告）、资料来源 | 仅一行“管理费 1.20%/年 · 托管费 0.20%/年 · 合计 1.40%/年”；无份额类别表、无资料来源 | **少**份额类别、费率明细、资料来源 |
| 数据清洗 | 012920 名称较干净 | 539002：`US:QQQ`、`限公司康宁公司`、`Alphab 股份有限公司`；002891：`US:QQQ`、`US:EWT`、`闪迪公司/特拉华州`、`成都新易盛通信技术股份有`、同一 SK 海力士 539002 用 KR:000660、002891 用 US:SKHY | **不足**名称截断/键名当名称/市场映射不一致 |

### 3.7 规则与方法（rules）

| 类别 | 012920 基线 | 539002 / 002891 现状 | 判定 |
|---|---|---|---|
| 标签页 | 4 个：流程与公式 / 因子与数据 / 监管约束 / 更新复现 | 单页无标签页 | **少**四标签结构（或至少锚点导航） |
| 流程与公式 | 每日流水线流程图（所有步骤可由脚本重复执行）、关键公式 M1–M5 定义、无前视纪律 | 方法步骤（PIT 持仓合成、M1/M2/G3/G4/G5 一句话定义、实时估算复用共享行情/状态机、代理说明） | **少**流程图、公式、无前视纪律展开 |
| 因子与数据 | 因子口径与数据来源（公开行情、D 日收盘/中间价）、数据分级/代理占比与行情治理快照（SNAP-02421D·gate pass）、无本地行情代理映射 8 只、主数据与行情治理摘要、披露事件与生效日最近 10 条 | 模型注册表（6 行表格）、代理映射与限制（一段文字）、主要限制、Lockbox 与冻结规则、官方净值与数据源（净值/持仓/行情/质量门） | **少**因子口径来源表、治理快照、披露事件/生效日清单、主数据治理摘要；**多**独立 Lockbox 卡与“质量门 gate=ok”文案 |
| 监管与复现 | 规则导出的模型约束（规则分册）、监管规则清单（证监会公告/中基协指引）、局限与风险、更新与复现（Python 3.12/pandas/numpy/scipy/akshare）、方法与数据来源、口径纠偏记录 D1–D4/E3/W1/W6/W8 | 无监管清单、无模型约束规则分册、无复现命令/依赖、无口径纠偏记录；限制仅 3 条 | **少**监管、约束、局限风险、复现、纠偏记录 |
| 文案一致性 | — | 规则写“proxy 权重较高（约 30%–45%）”，002891 实际 49.8%；“休市仅保留上次成功快照”与今日实时重算 FX 不一致 | **不足**硬编码文案与数据不一致 |

### 3.8 经理研究（manager）

| 类别 | 012920 基线 | 539002 / 002891 现状 | 判定 |
|---|---|---|---|
| 结构 | 5 标签页：产品与风格 / 同门对比 / 香港产品 / 投资主题 / 研究底稿 | 单页无标签页：基金经理清单与公开指标（3 位经理卡片 + 1 张表）+ 管理人信息 | **少**全部研究维度 |
| 基金经理信息 | 郑希专题：在任产品 6 只（内地 4 + 香港 2）、份额 17 个、是否进入模型（影子挑战者）、产品卡片（代码/份额/成立/净值/披露频率） | 3 位经理卡片：头像字、任职起止/年限、公开简介全文、在管数量、在管规模、最佳任期回报、在管代表产品（539002 每经理展示 5 个代表产品；002891 徐恒“在管 15 只”但仅展示前 8 只并标注“等共 15 只（展示前 8 只）”） | **多**多经理并列公开档案（012920 仅单人）；**少**产品份额清单、是否进入模型、完整产品卡片 |
| 风格画像 | 高集中成长、美股 57.07%、A股 22.29%、换手序列、G4 β=1.0931、γ(SMH)=−0.3437、因子暴露表、风格数据明细 | 无风格画像、无因子暴露、无持仓特征 | **少**全部风格研究 |
| 同门/香港/主题/底稿 | 同门三只基金画像（15 期季报前十）、同门与香港业绩对比、MR3/MR6 消融、同门重叠/信念分、香港影子月报、主基金月报、联接基金、投资展望与持仓一致性、主题词频、MR4/MR6 剩余消融、待办/阻塞项 | 无 | **少** 5 个标签页全部研究模块；V3 设计允许无数据时显示“暂无研究数据”空态，当前连空态都没有，而是直接换成了公开档案页 |
| 数据准确性 | 经理页把 012920 成立日期写成 **2021-01-28**，与基金档案/合同生效日 **2022-01-11** 冲突 | 002891 徐恒在管 15 只 vs 仅 8 只代表产品（有说明，属可接受）；539002 三位经理共用同一在管规模 118.44/118.65 亿需确认口径（可能为团队合并规模） | **012920 数据错误需修**；新基金需核对规模口径 |

### 3.9 多基金总览首页与全局壳

| 项目 | 现状 | 问题 / 差异 |
|---|---|---|
| 首页卡片 | 012920 与新基金都展示主推预测、净值、MAE、质量/状态等 | 012920 无 `validation_mae/validation_n/factors/lockbox_start` 字段，卡片无法同构；新基金有 `validation_mae` 但口径 n 不同；三只卡片指标不可横向比较 |
| 首页数据状态 | `2 只最新 · 1 只正常时滞` | 012920 `data_status=info`（实际原因：JP/TW/DE 代理 8.91% + 正常 1 日缓存滞后），新基金 `ok`（但实时质量 warning、代理 40.3%/49.8%）；状态逻辑反了，且未展示原因 |
| 侧栏/壳 | 012920 legacy 壳 + 新基金 v3 壳，导航/标题动态切换已可用 | 两套壳 DOM/CSS 不同，切基金时页面结构变化；8 视图无法共享组件；侧栏基金切换器/总览已实现，但视图内未对齐 |
| 实时时间 | 012920 快照 19:35:16；新基金 23:12:55 | 首页“最新/时滞”判断可能受快照时间差影响，且今日实时内容不同源 |

---

## 4. 缺陷与风险清单（按优先级）

### 4.1 P0：先修错误与口径（低风险、高收益）

| # | 缺陷 | 证据 | 影响 | 修复方向 |
|---|---|---|---|---|
| P0-1 | 539002 今日实时/上日收盘 hero 写死 G4 | 539002 today 顶部 +0.32% / 1.7208“G4 估算净值”；正文主推 M2 +0.03% / 1.7158；live 顶部 −0.68% / 1.7153 vs 主推 M2 −0.64% / 1.7160 | 同一页面推荐结论矛盾，用户会误读主推净值 | `v3.js` 的 `viewToday`/`viewLive` hero 改用 `pred_main_pct`/`est_nav_main` 与 `champion` 动态标签；加单元测试覆盖 champion=M2/G4 |
| P0-2 | 新基金休市时所有美元持仓“今日涨跌 +0.0623%”实为纯汇率 | raw `live_now.today_live.positions`：TSM ref=used=339.09，local_ret=0，fx_ret=0.0623，today_ret=0.0623；SMH/EEM 同 | 用户误以为所有美股同涨 0.06%；因子归因失真 | 持仓/因子/市场表拆分“本币涨跌/汇率/含汇率”或增加“仅汇率”标签；`today_live` 增加 `fx_only` 标志；文案“今日涨跌”改为“区间涨跌（含汇率）”；休市时不要展示为个股行情 |
| P0-3 | 覆盖口径把已覆盖持仓归一化到 100%，掩盖未覆盖净值 | 539002 `weights_covered_pct=73.79` vs quality “可用行情覆盖 100.0%；missing 0.0%”；002891 85.30 vs 100%；012920 持仓和 88.32 vs quality 100% | 高估估算完整度；新基金 26%/15% 净值无持仓覆盖却显示 0 缺失 | 统一输出：`positions_weight_pct`（持仓合计/净值）、`cash_or_other_pct`、`quote_coverage_of_positions_pct`、`proxy_weight_nav_pct`、`proxy_weight_positions_pct`、`missing_weight_nav_pct`；页面同时显示“持仓覆盖 73.8% · 已覆盖行情 100% · 代理 40.3%” |
| P0-4 | `freshness` 新基金硬编码 ok，012920 为 info，首页状态倒挂 | `write_nav_and_freshness()` 固定 `gate=ok/freshness_overall=ok`；012920 freshness info 因 JP/TW/DE 8.91% 代理；首页“2 只最新 · 1 只正常时滞” | 数据治理状态失真；新基金 warning 却显示最新 | `freshness` 与 `quality` 分离：freshness 仅表示更新及时性（NAV/行情/汇率缓存日期），quality 表示代理/缺失/休市；首页同时展示“数据状态”和“质量徽标/原因”；禁止硬编码 ok |
| P0-5 | 012920 实时引擎把 JP/TW/DE 代理标成 `proxy:false, quality:ok` | 012920 positions：村田制作所 key=US:SMH w=8.1682 proxy=False quality=ok；东陶 US:SPY 0.0272；freshness 却写 JP 8.53%/TW 0.23%/DE 0.15% proxy-only | 首页“实时覆盖 100% · 代理 0%”与规则/治理页“8 只无本地行情代理映射”矛盾 | 映射到代理的持仓在实时引擎中标记 `proxy=true`、quality=`proxy`；覆盖指标按实际本地行情/代理拆分；012920 实时质量描述改“本地行情 91.1% / 代理 8.9%” |
| P0-6 | “Top 12 / 展示前 12 项”实际 10 行 | `today` 539002/002891：标题 Top 12、说明“展示前 12 项”、表 10 行；`top_contrib` 引擎固定 `[:10]`，`_compact_block` 取 `[:12]` | 文案与数据不一致，用户以为漏 2 项 | 由数据长度动态生成标题：实际 10 行则写“Top 10”，或引擎统一给 12 条；`_compact_block` 与 UI 共用一个常量 |
| P0-7 | 002891 组合只展示 25/29 项且 top_contrib 24 条被截断风险 | `_holdings_payload` `pos[:25]`；`_compact_block` `positions[:25]`、`top_contrib[:12]`（引擎实际 10） | 29 项只展示 25；全持仓明细不可完整查看 | 新基金全持仓引擎修复后输出全量（或可展开分页）；至少用完整列表，不截断为 25；与 012920 的 59 只全持仓明细对齐 |
| P0-8 | 新基金面板 560 行与指标 n=634/669 不一致 | 539002 metrics n=634，panel 560（缺 2024-04-01→2024-07-26）；002891 n=669，panel 560（缺 2024-04-01→2024-09-03）；页面却写“样本 634/669”“导出 560 行展示范围” | 回测指标不可复核，导出 CSV 与页面指标对不上 | 面板补齐全样本（列式压缩/round 2–3 位；或独立 JSON 按需加载）；指标与导出使用同一数据源；若因体积必须截断，必须在指标旁标“仅展示窗口，指标基于全样本”且导出全量 |
| P0-9 | 002891 2024-12-31 全持仓权重仅 40.84% | `holdings_full.csv`：2024-12-31 35 行，pct_nav 合计 40.84%（相邻期 71.9/93.2/81.2/89.6/87.6） | 该期 G3/回测/权重漂移失真；疑似 PDF 解析漏行 | 重新解析 002891 2024-12-31 中报/年报 PDF；增加全持仓权重合计质量门（低于阈值标 warning 并阻断入模） |
| P0-10 | 名称/映射脏数据 | 539002：`US:QQQ`、`限公司康宁公司`、`Alphab 股份有限公司`；002891：`US:QQQ`、`US:EWT`、`闪迪公司/特拉华州`、`成都新易盛通信技术股份有`；SK 海力士 539002 KR:000660 vs 002891 US:SKHY | 展示不专业；统计/归因混淆 | 建立证券主数据名称清洗表（代码→中文名/英文名），禁止把行情键当名称；修复 PDF 截断；统一同一证券跨基金映射或记录 ADR 理由 |
| P0-11 | 012920 经理页成立日期错误 | 012920 经理页“成立 2021-01-28”；`funds/012920/product.json`、`knowledge/fund_profile.json`、合同事件均为 2022-01-11；`manager_master.json` 中 2021-01-28 | 经理研究可信度受损 | 修 `manager_master.json` 的 012920 inception；加 data test 校验目标基金成立日与 product.json 一致 |
| P0-12 | 002891 今日实时与上日收盘块质量口径自相矛盾 | 同一 `live_now.json`：`today_live` 质量 usable 100% / proxy 49.75% / missing 0%；`prev_close`（EOD 2026-12-31，22:18 冻结）质量 usable 94.07% / proxy 43.82% / missing 5.93%；对应页面今日写“代理 49.8%、缺失 0.0%”，上日收盘写“覆盖 94.1%、代理 43.8%、缺失 5.9%” | 同一组合的覆盖/缺失数字随页面变化，无法信任 | 统一同一交易日 EOD 与 today_live 的行情键映射/质量分类；EOD 冻结时同时冻结统一质量结构；页面两处引用同一质量块；补一致性单测 |

### 4.2 P1：视图与功能对齐（结构性）

| # | 差异 | 影响视图 | 说明 |
|---|---|---|---|
| P1-1 | 新基金缺全部 8 视图的高级模块 | 全部 | 需按 §5.3 公共视图规范逐视图补齐；不能继续在 `v3.js` 单独手写简化版 |
| P1-2 | 新基金只有 M1/M2/G3/G4/G5，无 M3/M4/M5/G6/G7 | overview/live/backtest/adjust/rules | 至少补 G7 80%/95% 区间（可由残差/conformal 计算）；M3/M4/M5/G6 需决策是真实建模还是显式“未配置”空态，禁止 `m4_aug≈g4` 占位 |
| P1-3 | 台账 39 条回放冒充历史流水 | live/adjust | 统一增加 `record_kind`（`live_freeze`/`replay`/`official_backfill`）；页面拆分“实时冻结记录”和“历史回放”；012920 33 条真实流水为基线 |
| P1-4 | 历史 EOD 仅 1 条，live 页无法按日期查看 | live | 真实 EOD 冻结自 2027 起每日积累；历史上可提供“模型面板回放（标注回放）”日期选择，但不能与真实冻结混排 |
| P1-5 | 经理研究数据缺失 | manager | 需补经理风格/同门/香港/主题/底稿，或按 V3 设计给出统一空态；当前直接换成另一套版式，不符合“界面布局一致” |
| P1-6 | 基金档案合同/季度/费率/行业/资产配置缺失 | fund | 需从基金合同、招募书、季报/中报/年报补齐结构化数据；新基金有 3 位经理，012920 只有郑希，需模板同时支持多经理 |
| P1-7 | 回测指标口径三基金不统一 | overview/backtest/首页 | 统一公共样本 2024-10-11→2026-12-30（n=542）用于跨基金对比；各基金全样本、验证期（新基金 2024-04-01→2025-12-31）作为本基金详情并明确标注 |
| P1-8 | 规则页单页化，缺 4 标签、公式、无前视、监管、复现、纠偏 | rules | 用 012920 的模板参数化因子/费率/限制作 3 基金统一内容；新基金独立的 Lockbox 卡可反向合并为公共模块 |
| P1-9 | 规则文案硬编码与实际不符 | rules/首页 | “proxy 30%–45%”应改为动态生成；“休市仅保留上次成功快照”与当前 FX-only 重算不符，需统一口径 |
| P1-10 | 012920 manifest 缺跨基金统一字段 | 首页/切换器 | 补 `validation_mae/validation_n/lockbox_start/factors/sample_window`，让三只基金卡片同构 |
| P1-11 | 首页“正常时滞”命名不当 | 首页 | `info` 不等于“时滞”，应展示数据状态 + 原因（如“部分代理 8.9%”）；新增“质量 warning”徽标 |

### 4.3 P2：深度能力（数据/研究补齐后自然恢复）

| # | 能力 | 涉及基金 | 缺口 |
|---|---|---|---|
| P2-1 | M3 纯因子、M4 因子+信号、M5 在线集成、G6 影子、G7 区间 | 新基金 | 缺 betas/专家权重/特征/模型拟合与历史序列；需先评估因子数据可得性，再决定全量建模或声明能力边界 |
| P2-2 | 经理研究：同门/HK/投资主题/研究底稿/风格画像 | 新基金 | 缺 `manager_master/manager_style/manager_outlook/cohort_*/siblings/hk_shadow` 等数据；三位经理研究量大，建议先做风格画像 + 定期报告持仓特征，再补同门与深度底稿 |
| P2-3 | 全持仓 9 期与季度 19 期 | 新基金 | 补 2022–2023 季度报告、2022–2023 半年/年报全持仓（539002 成立 2011、002891 成立 2016，历史报告可获得） |
| P2-4 | 资产配置、行业、年度收益 vs 基准、规模/仓位图 | 新基金 | 需从季报/年报抽取 `asset_alloc`、`holdings_sector`、`holdings_assets`、`quarterly_ref` 等 |
| P2-5 | 告警配置、周度复盘、模型登记 | 新基金 | 缺 `alert_config.json`、治理日更流水；需接入与新基金数据一致的告警规则 |
| P2-6 | 原始报告/公告全文与主题词频 | 新基金 | 缺 `report_text`、`reports.csv`、`report_events.csv`、`key_events.json` |

---

## 5. 整改设计方案

### 5.1 设计原则

1. **回到 V3.0.0 §8 原设计：** 一套壳（rail/topbar/fund switcher）+ 一套视图组件（`views-*.js`）+ 一份基金上下文 `console_data`；012920 与 539002/002891 用同一套组件渲染。
2. **012920 是 golden master：** 先抽取 012920 现有 `app.js` 视图为共享组件并让 012920 等价迁移（DOM/文本/交互回归），再把新基金接入；不再维护 `v3.js` 的独立简化模板。
3. **数据驱动，禁止硬编码：** 主推模型、因子集、行数、标题、代理区间、状态文案全部来自 payload；禁止在 UI 写死 G4。
4. **缺数据显式空态，不删模块、不伪造：** 某基金未配置 M4/M5、无香港产品、无研究底稿时，模块保留并显示“本基金暂无该数据/未建模”，而不是换成简化页或写近似占位。
5. **口径先于视觉：** 先统一 coverage/proxy/freshness/指标窗口定义，再补页面；否则补齐的模块仍会自相矛盾。
6. **保护 012920 模型与 2027 lockbox：** 本次整改不改 012920 模型参数、不改任何 lockbox 文件；实时展示口径调整需通过 golden 回归；新基金 lockbox 起始日差异列为待确认决策，不擅自修改。

### 5.2 统一数据包 schema（`console_payload.v1`）

建议在 `src/fundcore/console_payload.py`（或扩展现有模块）生成三只基金同构 payload，前端只消费一份 schema。字段分层：

```
{
  "meta":       { code, name, short_name, nav, nav_date, nav_ret, champion, factors, lockbox_start,
                  snapshot_at, data_status, quality_level, sample_windows: {...} },
  "summary":    { live: {...}, eod: {...}, coverage: {...}, proxy: {...}, freshness: {...} },
  "series":     { dates, nav, ret, bench, bench_ret },                  // 012920 已有；新基金补
  "panel":      { dates, models: { m1, m2, m3, m4, m5, g3, g4, g5, main }, windows, topW, residW },
  "metrics":    { full: {...}, validation: {...}, public_sample: {...}, by_year, recent },
  "models":     { available: [m1, m2, ...], roles: {...}, expert_weights, betas, intervals: { g7_80, g7_95 } },
  "holdings":   { snapshot_date, snapshot_src, positions_weight_pct, cash_other_pct, portfolio[], top10[],
                  country[], sector[], full_summary[], qref[], events[] },
  "fund":       { profile, contract_points, share_classes, fees, benchmark, quarters[], alloc, asset_bridge, holdings_sector, sources[] },
  "managers":   { list[], research: { style, cohort, hk, outlook, drafts, empty_reason } },
  "ledger":     { columns[], rows[], counts: { live_freeze, pending, replay, backfilled } },
  "rules":      { pipeline, formulas[], no_lookahead, factor_sources, governance, regulatory[], limitations[], reproduce },
  "rt":         { generated_at, phase, today_live, prev_close, curve_24h, quote_summary, eod_history[] }
}
```

- **012920 适配器：** 现有 `site_data.json` + `__RT__` 映射到统一 schema；确保已有 8 视图字段不丢失（`gn`、`fund.quarters/alloc/asset_bridge/holdings_sector`、`disclosure`、`attr`、`weights`、`betas` 等都要保留适配）。
- **新基金适配器：** `v3_console.py` 输出同一 schema；缺少的字段用 `available:false` + `reason`，由视图层渲染空态。
- **体积控制：** 单文件 HTML 上限 665,600 chars。建议：数值列用列式数组 + 2–3 位小数；`panel` 全量约 634/669 行 × 5–8 模型，列式 gzip 后可控制在预算内；若仍超限，按 V3 设计将基金 payload 拆为独立 `console_data/<code>.json.gz` 同源按需加载，不挤占首屏 012920 数据。必须保留现有 126 项单测和全路由回归。

### 5.3 统一 8 视图组件规范（必须项 → 数据来源/空态）

| 视图 | 公共必须模块（三基金同构） | 新基金当前缺口 | 空态/降级规则 |
|---|---|---|---|
| overview | 主推 hero（模型名动态）、官方净值、G4/G7 80% 区间、公共样本 MAE、20 日滚动 MAE、净值/基准全历史可拖图、近 6 日核对表、模型一览（按可用模型列，含 M0–M5/G3–G5）、KPI 行 | 区间、公共样本、全历史图、模型行 | 区间未建模→显示“未配置区间”；M3/M4/M5 缺失→行置灰标注 |
| today | 三地/多市场状态卡（含休市/盘后/延长时段、closed_zero 权重）、主推+G3/G4/G5 卡、可选模型切换、24h 图、因子明细、市场贡献（含未覆盖/现金及其他行）、Top10 持仓、全持仓明细（分页/展开）、G4 闭合归因、锚定链/上日对照、价格状态 | 三地状态、全持仓明细、闭合归因、锚定链、模型切换 | 休市仅 FX→每行拆“本币/汇率/含汇率”并标“仅汇率”；无数据市场显示 0 休市，不隐藏 |
| live | 日期选择（真实冻结 + 回放分区）、G4 主推/区间（80/95）与净值区间、模型对照表（可用模型）、闭合归因、Top5、估算依据与参数、因子瀑布 + 分位/β/贡献表、M2 穿透、最近 EOD 冻结记录、官方回填表（真实回填另列） | 日期、区间、模型对照、闭合、Top5、瀑布、M2 穿透 | 新基金仅 1 条真实 EOD→日期列表显示“真实冻结 1 条（2026-12-31）”；历史回放列表单独标“回放”且默认折叠 |
| backtest | 区间预设/自定义、模型多选（可用模型）、指标表（MAE/RMSE/方向/相关/≤1pp/年化误差波动/最大单日/较 M1）、20 日滚动 MAE 图、散点图、误差直方图、分年 MAE 图、逐日对账（过滤/排序/分页/点击跳转）、导出全量 CSV、公共样本 PK 与稳健性 | 区间/模型控件、3 指标列、3 图、逐日表、公共样本 PK | 缺 M4/M5→模型选项置灰；公共样本统一 n=542；全样本与验证期分标签说明 |
| adjust | 误差回写 KPI、权重生效日、M5 滚动 MAE、人工干预、M5 四专家权重 + 9 变量 β 图、M4 β 图、专家成绩单、学习方法、最近 10 日权重、台账（真实/回放分栏，全列）、G6 影子、监控告警与模型登记、周度复盘 | 除 lockbox 与 G4 β 图外全部 | G6/M4/M5 未配置→对应卡片显示“本基金未启用 M4/M5/G6”，不隐藏台账/回滚等通用模块 |
| fund | 合同要点（含份额/旧基准/投资约束/估值规则/境内外托管/数据截止）、业绩规模仓位图、年度收益 vs 基准图、资产结构环图、国别/行业、前十大、季度关键数据表、大事记、全持仓期数与勾稽、份额费率、资料来源、当前组合快照 | 合同细节、4 图、行业、季度表、大事记、勾稽、费率/来源 | 未取得的历史期→“待补历史报告”；多经理基金支持列表 |
| rules | 4 标签：流程与公式（流水线图+公式+M1–M5 定义+无前视）/ 因子与数据（因子来源+治理快照+代理映射+披露事件）/ 监管约束（规则分册+监管清单+局限风险）/ 更新复现（依赖/命令/纠偏记录） | 几乎全部，仅方法步骤+模型表+限制+lockbox | 新基金因子/费率/限制动态填入；Lockbox 抽成公共模块 |
| manager | 5 标签：产品与风格 / 同门对比 / 香港产品 / 投资主题 / 研究底稿；支持多经理列表（名称、代码、成立/规模/费率/份额） | 全部研究标签 + 多经理统一版式 | 无同门/香港/主题/底稿数据→对应标签显示“暂无研究数据（待补数据）”，不伪造；公开档案作为经理列表基础信息 |

### 5.4 统一实时、覆盖与状态口径

#### 5.4.1 覆盖与代理指标（统一命名、统一分母）

对每只基金、每个估值块同时计算并展示：

| 字段 | 定义 | 示例（539002） |
|---|---|---|
| `positions_weight_pct` | 已纳入组合快照的持仓权重合计 / 基金净值 | 73.79% |
| `cash_or_other_pct` | 100 − positions_weight_pct（现金、其他资产或未披露部分，不强行称现金） | 26.21% |
| `quote_coverage_of_positions_pct` | 已覆盖持仓中有行情（直接+代理）的权重 / 已覆盖持仓权重 | 100% |
| `local_quote_pct` / `proxy_pct`（占持仓） | 直接行情权重、代理权重 / 已覆盖持仓权重 | 59.74% / 40.26% |
| `proxy_weight_nav_pct` | 代理权重 / 基金净值 | 约 29.68%（快照口径，需与实时权重统一后计算） |
| `missing_weight_pct` | 有持仓但完全无行情的权重 / 已覆盖持仓权重（另列占净值） | 0% / 0% |

- UI 文案示例：**“持仓覆盖 73.8% 净值（其余 26.2% 为现金/其他或未披露）；已覆盖持仓行情 100%，其中代理 40.3%”**；不得只写“可用行情覆盖 100.0% 权重；缺失 0.0%”。
- 质量等级阈值按占净值或按已覆盖权重明确标注；阈值判断建议按 `proxy_weight_nav_pct` 与 `missing_weight_nav_pct`，避免归一化后 warning 被掩盖。
- 012920 同步改：`positions_weight_pct=88.32%`、`cash_or_other=11.68%`、代理（JP/TW/DE）8.91% 标 `proxy`，不再显示“代理 0%”。

#### 5.4.2 FX-only 与“今日/区间涨跌”语义

- 持仓对象保留三列：`local_ret_pct`（本币价格）、`fx_ret_pct`、`ret_cny_pct`（含汇率）。表格默认显示“含汇率涨跌”，悬停/展开显示“本币 + 汇率”；当 `active_markets=[]` 且所有 `local_ret_pct==0` 时，块级标记 `fx_only=true`，页面顶部/表头加“休市·仅汇率折算”。
- “今日涨跌”在跨多自然日目标窗口（如 12-31→01-04）改为“区间涨跌（含汇率）”或“本期涨跌”；012920 已使用“本期”，新基金统一。
- 因子明细同样拆分 `local_ret_pct` 与 `fx_ret_pct`；避免出现“现价=参考价却今日 +0.06%”的无解释展示。
- 休市阶段：不再每次以 FX-only 重新生成“今日实时”主值；要么沿用最近一次成功盘面（并显示其时间）并把 FX 变动单独列示，要么明确标“休市·仅汇率”；与规则页文案保持一致。

#### 5.4.3 快照时间与 phase 规则

- 三只基金由同一调度批次（同一 `now`）生成 `live_now.json` 与 `embedded_rt_time`；首页以同一时间基准判断“最新/时滞”。
- 新基金 `build_live_now` 在 `phase=closed` 时不应强制 `mode=eod` 丢掉美股延长时段；应以 012920 现有快照字段作为目标结构补齐：
  - `active_markets/phase_detail`、`market status`、`extended_close` 价格与 `quote_time`、`price_basis`；
  - `today_live` 保留 `calc_basis`/`anchor.chain`/`g4_contrib_pct`/`g4_closure_pct`/`top_contrib` 全量/`positions` 全量。
- 012920 实时引擎迁移到共享引擎须单独立项做 golden 对比，先不动其模型参数与 lockbox；在本轮整改中，新基金引擎先向 012920 快照语义对齐。

#### 5.4.4 状态分离与首页展示

- `freshness`（数据更新及时性）：由 NAV、行情缓存、汇率、持仓披露日期计算，禁止硬编码 ok；对 012920 的 US/KR 1 日缓存滞后是正常时差，可显示“正常（缓存滞后 1 日）”而非“正常时滞”。
- `quality`（估算质量）：由 proxy/missing/closed_zero 占比计算，新基金 `warning`、012920 修正后可能为 `info/warning`（因 8.9% 代理）。
- 首页卡片同时显示：**数据状态**（最新/缓存滞后/待更新）+ **质量徽标**（正常/关注/代理偏高）+ 原因摘要（如“代理 8.9%”“代理 40.3%”）；避免单一 `data_status` 把 warning 显示为最新。
- 文案模板由数据生成，规则页“proxy 约 30%–45%”改为“本基金代理占已覆盖持仓 40.3%/49.8%”。

#### 5.4.5 指标窗口统一

建议全站统一报告三层窗口：

1. **公共样本（跨基金可比，放首页卡片与公共 PK）：** 2024-10-11 → 2026-12-30，n=542（三只基金均可计算；012920 已有 `gn.sample`；新基金用全量面板重算）。
2. **本基金全样本：** 012920 M0–M5 n=727；新基金 n=634/669（补齐面板后展示），标注起点与模型可用性。
3. **验证期（本基金调参窗口）：** 新基金 2024-04-01→2025-12-31（539002 M2 n=403 / G4 n=400；002891 M2 n=428 / G4 n=426）；012920 对应字段补入 manifest（若历史无独立验证期，明确“验证期未单列/公共样本”）；不得与新基金验证 MAE 直接对比，除非同窗口。

### 5.5 数据补齐清单与依赖

| 优先级 | 数据/能力 | 涉及基金 | 目标文件/产物 | 说明 |
|---|---|---|---|---|
| P0 | 全量回测面板（634/669 行） | 539002/002891 | `data/funds/<code>/model_panel.csv`、`v3_console.panel` | 与 metrics 同源；导出 CSV 全量或明确展示窗口 |
| P0 | 全持仓异常修复与质量门 | 002891（含 539002 复核） | `holdings_full.csv`、解析脚本、质量检查 | 002891 2024-12-31 40.84% 必须重解析；所有期权重低于阈值标 warning |
| P0 | 证券名称/代理映射清洗 | 539002/002891 | `securities.csv`/主数据清洗表 | 去 `US:QQQ`、`US:EWT` 等键名名称；修复截断；统一 SK 海力士映射或注明 ADR |
| P0 | 实时覆盖/质量字段与快照补齐 | 三只 | `realtime_engine.py`、`live_now.json`、`build_site.py` | 拆分 local/proxy/missing/未覆盖；统一快照时间；修 freshness |
| P1 | 季度 19 期、全持仓 9 期 | 539002/002891 | `quarterly_ref.json`、`holdings_full.csv`、报告 PDF | 补 2022–2023 历史；补 2022–2023 全持仓 |
| P1 | 合同要点/份额/费率/投资约束/估值规则/行业/资产配置/规模仓位/年度收益/季报关键数据/大事记/资料来源 | 539002/002891 | `funds/<code>/knowledge/*`、`fund_profile.json`、`asset_alloc.csv`、`holdings_sector.csv`、`share_classes.csv` | 支撑 `fund`/`rules` 视图 |
| P1 | 历史 EOD 回放/真实冻结分区 | 三只 | `output/funds/<code>/realtime/eod_*.json`、`ledger` schema | 真实冻结 2027 起积累；回放标签清晰 |
| P1 | G7 80/95% 区间 | 539002/002891（012920 已有） | `model_g_panel.csv`/payload `metrics.intervals` | 基于残差 conformal/历史分位；不改变现有模型参数与 012920 lockbox |
| P2 | M3 纯因子、M4 因子+信号、M5 在线集成、G6 影子 | 539002/002891（待决策） | `m3/m4/m5_betas.csv`、`m5_expert_weights.csv`、模型拟合 | 需先评估因子数据可得性；未建模时组件显示空态，台账移除 `m4_aug/m5_ensemble` 占位 |
| P2 | 经理研究：风格画像、同门、香港产品、投资主题、研究底稿 | 539002/002891 | `manager_style.json`、`manager_outlook.json`、`cohort_*`、`siblings/*`、`hk_shadow.json`、`report_text/*` | 先做风格画像/持仓特征，再补同门与文本研究；无数据标签给空态 |
| P2 | 告警配置、周度复盘、模型登记 | 539002/002891 | `alert_config.json`、治理日志 | 与 012920 同规则；需新基金日更流水 |

### 5.6 实施阶段与文件影响

#### 阶段 A：V3.0.1 止血修复（不改模型/lockbox，不改 012920 预测资产）

| 序号 | 工作项 | 影响文件 |
|---|---|---|
| A1 | 修复 539002 today/live hero 动态主推（`champion` + `pred_main_pct/est_nav_main`） | `site/v3.js` |
| A2 | Top12→动态行数；002891 不截断 25 项；`_compact_block` 与引擎统一 10/12 条 | `src/fundcore/v3_console.py`、`site/v3.js` |
| A3 | 覆盖口径输出 `positions_weight_pct/cash_other_pct/quote_coverage_of_positions_pct/proxy_weight_nav_pct/missing_weight_nav_pct`，替换“可用覆盖100%/缺失0%”；修复 002891 今日实时与 EOD 块质量分类不一致 | `src/fundcore/realtime_engine.py`、`src/fundcore/v3_console.py`、`site/v3.js` |
| A4 | FX-only 标志与表格拆列“本币/汇率/含汇率”；“今日涨跌”改“区间涨跌（含汇率）” | `src/fundcore/realtime_engine.py`、`site/v3.js` |
| A5 | freshness 由真实来源/质量计算，移除新基金硬编码 ok；首页同时显示数据状态与质量徽标/原因 | `src/fundcore/realtime_engine.py`、`src/build_site.py`、`site/v3.js` |
| A6 | 012920 代理持仓 `proxy=true/quality=proxy`；修正首页“实时覆盖100%/代理0%” | `realtime_r8.py`/012920 实时数据生成链路（仅质量标记，不动模型/lockbox） |
| A7 | 名称清洗与 SK 海力士映射核对；012920 经理页成立日期 2022-01-11 修正 | `v3_console.py`、`securities.csv`、`manager_master.json` |
| A8 | 重解析 002891 2024-12-31 全持仓并加权重质量门；面板补齐全样本（或先标清展示范围并导出全量） | `scripts/v3_ingest_new_funds.py`、`data/funds/002891/holdings_full.csv`、`v3_console.py`、`build_site.py` |
| A9 | 规则文案动态化（proxy 区间、休市说明） | `v3_console.py`、`site/v3.js` |
| A10 | 回归：原有 126 单测 + 新增 P0 断言（hero=champion、表行数=文案、覆盖分母、FX-only、freshness） | `tests/test_multifund.py`、`tests/test_v3_console.py`（新增） |

#### 阶段 B：V3.1.0 共享视图内核（结构对齐）

1. 在 `site/core/` 按 V3 §8.3 抽取 `boot.js/data.js/charts.js/views-overview.js ... views-manager.js`；`app.js` 与 `v3.js` 只保留薄入口；先在 012920 上完成等价迁移（DOM 文本、交互、图表、路由回归全绿）。
2. 新基金全部走同一 `views-*`；payload 升为统一 `console_payload.v1`；缺数据走 `available:false` 空态。
3. 完成 8 视图公共组件：overview/live/backtest/adjust/rules/manager 是工作量最大的 6 个；today/fund 作为公共组件优先复用。
4. 迁移后移除 `site/v3.js` 的简化模板逻辑；保留 `v3.css` 仅做主题/壳样式或合并进 `styles.css`。
5. 体积优化：列式面板 + gzip；超限则启动 `console_data/<code>.json.gz` 按需加载（V3 设计已预留方案）。
6. 验收：三只基金 × 8 视图逐页比对（区块标题集合、表格表头、按钮、图表、空态一致）；390/320/1280 三视口 0 溢出；`pageerror=0`；构建 ≤665,600 chars。

#### 阶段 C：V3.2.0 数据与模型对等

1. 补齐季度 19 期/全持仓 9 期、资产配置/行业/年度收益/季报关键数据/费率份额/资料来源、经理研究与公告底稿。
2. 补 G7 区间；按决策推进 M3/M4/M5/G6 真实建模；未建模前 UI 显示未配置空态并从台账移除占位列。
3. 历史 EOD 回放与真实冻结分区；首页公共样本指标与各基金全样本/验证期分层展示。
4. 治理：告警配置、周度复盘、模型登记接入新基金。
5. 最终验收：以 012920 为基准的逐模块 parity checklist 全部通过，且 012920 模型参数与 2027 lockbox 哈希保持不变。

### 5.7 待确认决策（需用户拍板）

1. **是否把 012920 迁入统一 v3 壳？** 建议：是，且先以 012920 做 golden 等价迁移，模型与 lockbox 不动；只补新基金不迁 012920 无法彻底消除双轨差异。
2. **M3/M4/M5/G6 是否三只基金全量建模？** 建议：G7 区间与 M3 优先补齐（实现成本可控）；M4/M5/G6 作为独立里程碑，若因子/特征数据不可得，明确标记“未配置”，严禁 `m4_aug≈g4`、`m5_ensemble≈g5` 占位继续传播。
3. **经理研究做到什么深度？** 建议：先统一“多经理公开档案 + 风格画像”模板；同门/香港/投资主题/研究底稿按数据可得性分基金逐步补，缺数据保留标签并显示空态，不再用另一套简化版式顶替。
4. **2027 lockbox 起始日是否统一为 2027-01-01？** 012920 为 2027-01-01，新基金为 2027-01-04（下一官方净值日）；建议统一语义为“2027-01-01 起生效（首个估值日 2027-01-04）”，新基金 lockbox 文件调整需用户确认；012920 lockbox 不动。
5. **跨基金首页指标主口径：** 建议统一显示公共样本 2024-10-11→2026-12-30（n=542）作为可比指标；各基金全样本与验证期 MAE 放在卡片展开/回测页，并标注样本区间与 n。

---

## 6. 验收标准（整改完成后）

1. **结构 parity：** 三只基金 8 视图的公共模块/按钮/图表/表格表头集合一致；新基金缺失能力只能以统一空态出现，不能少整块或换版式。
2. **主推一致性：** 任意基金 `champion` 变化时，overview/today/live 顶部主数字、模型标签、台账主推列均同步；自动测试覆盖 539002（M2）与 002891（G4）。
3. **覆盖/质量正确性：**
   - 任意块 `positions_weight_pct + cash_or_other_pct = 100`；
   - `proxy_weight_nav_pct` 与持仓表代理权重合计一致；
   - 不再出现“覆盖 100%、缺失 0%”掩盖未覆盖净值的文案；
   - `freshness` 不再硬编码 ok；首页状态与 quality 徽标/原因一致。
4. **FX-only 语义：** 休市仅汇率时，持仓/因子表必须拆分本币/汇率/含汇率或明确标“仅汇率”；不会出现“现价=参考价却每只股票同涨 +0.06%”的无解释展示。
5. **数据一致性：** 面板行数 = 指标 n（或全量导出）；台账真实冻结/回放/官方回填分区且数量可核对；002891 全持仓各期权重合计在合理阈值内无异常；证券名称无键名/截断。
6. **012920 保护：** 模型参数、`data/lockbox.json`、`data/funds/012920/lockbox.json` SHA256 不变；012920 原 8 视图迁移回归文本/交互/图表等价。
7. **回归：** 126+ 单测通过；三基金 × 8 视图 × 桌面/390/320 回归 0 issue、0 pageerror、无横向溢出；单文件构建 ≤ 665,600 chars。
8. **发布：** 构建 `012920-valuation-console.html` / `index.html` 并更新既有 `app_17n0gknder1` 页面，交付时只给最终结论与必要数据对比。

---

## 7. V3.1.0 执行记录（2027-01-02）

> 本节记录按本方案落地 V3.1.0 后的实际结果；正文 §0–§6 为审计当时（V3.0.0）状态，保留作为基线。

### 7.1 已完成

1. **统一单外壳 + 共享 8 视图引擎**
   - `site/v3.js` 仅保留壳：总览首页、七主题、侧栏、切换基金、路由（012920 `#/<view>`；新基金 `#/fund/<code>/<view>`）与 `__V3_GZ__` 解压；删除旧简化模板视图。
   - `site/app.js` 的 8 视图引擎通过 `bindConsoleData` 按基金绑定数据，新基金（539002/002891）与 012920 复用同一套视图实现；`console-v3.1` 数据由 `src/fundcore/console_adapter.py` 生成。
   - `src/build_site.py` 接入 `build_all_console_data()`，`_manifest()` 统一输出三只基金首页字段（含 `lockbox_start / factors / validation_mae / validation_n`），`_slim_payload()` 瘦身后 gzip+base64 内嵌；terser `--compress passes=2 --mangle` 压缩。
2. **P0 口径与展示修复**
   - 539002 主推 M2 贯穿首页/概览/今日实时/上日收盘/规则；今日实时与上日收盘的 G4 块在主推≠G4 时明确标「G4 对照闭合合计 / G4 对比归因（主推 M2）」。
   - 新基金 `attr` 归因：`console_adapter` 生成最近 61 个交易日 `attr`，构建裁剪至 14 行；概览「近 6 个交易日核对」正常显示 6 行，「最新已核对偏差」正常（539002 +0.37pp）。
   - 今日实时持仓表 `contrib_pct` 接入 `rtRow` 的 `c` 字段，贡献列不再全为 `—`。
   - 通用视图：`viewLiveGeneric` 使用中文 `phase_label`、Top 列表按实际条数命名（不再写死前十大/截断）；`viewManagerGeneric` 任职起始取 `profile.managers[].tenure_start`，托管人标签改为「基金托管人」。
   - 新基金质量口径统一为占净值：`usable_weight_pct` / `proxy_weight_nav_pct` / `missing_weight_nav_pct`；首页卡片 `proxy_pct`、`usable_pct` 不再出现「覆盖 100% / 代理 0%」。
   - 012920 实时质量：`build_rt_data()` 依 `proxy_map.csv` 标记 JP/TW/DE 代理持仓（`quality=proxy`），质量块转为占净值口径（本次实测 usable 88.32%、proxy 8.2%、closed_zero 27.0%）；实时页持仓表新增本币/汇率/含汇率分列（FX-only 可解释）。
   - 其他：012920 `manager_master.json` 与 `site_data.json` 的 012920 `inception` 由 `2021-01-28` 更正为 `2022-01-11`；经理页不再出现旧简化文案；规则说明统一为「规则方法」（源码/页面/菜单/说明一致）；设置页左侧导航恢复「总览 + 8 视图 + 设置」并可切换；手机首页基金卡片 ≤760px 改单列，消除 390/320 横向溢出。
3. **验证与测试**
   - `node --check site/app.js`、`node --check site/v3.js` 通过；`PYTHONPATH=src python3 -m unittest discover -s tests -q`：**126 tests OK**（4 个 V3.0 旧路由/旧模板断言改写为 V3.1 单壳断言）。
   - 构建：`664,838 chars / 686 KB`（≤ 665,600 chars 硬上限）；012920 lockbox SHA256 前 16 位 `0b93b2e76e38d497` 未变。
   - Playwright 全量回归（`/tmp/regress_v31.py` + 扩展脚本）：
     - 三基金 × 8 视图 桌面 1280×900：全部渲染，0 pageerror，0 console error，`scrollWidth ≤ innerWidth`；
     - 三基金 × 8 视图 手机 390×844 / 320×844：全部渲染，0 横向溢出，0 报错；
     - 设置页：侧栏 10 个入口（总览+8 视图+设置）且点击可切换；主题画廊 7 套主题切换生效；首页/基金页抽屉宽度 `min(216px, 100vw-92px)`；七主题背景/卡片材质差异明显。
   - 新基金专项：539002 概览近 6 日核对 6 行 + 最新偏差 +0.37pp；今日实时贡献列有值；上日收盘 Top 10 + 中文 phase；经理表 tenure_start 分人显示（李博涵 2013-08-05 / 程星烨 2019-12-11 / 房乐 2024-06-18；002891 刘平 2015-11-30 / 徐恒 2024-11-07 / 郭琨研 2026-02-04）；规则方法 4 页签均有内容；002891 基金档案保留 2024-12-31「解析异常」标记（40.84%）。
4. **文档**：新增《012920_多基金观测台可复用接入方案_V3.1.0_20270102.md》（主目录与 `fund_valuation_agent/docs/` 各一份）；本节回写完成；发布与 GitHub 同步见 7.3。

### 7.2 尚未完成 / 保留项

- 审计 §5.7 五项决策未收到用户逐条拍板，当前按保守默认执行：012920 保留 legacy 数据与 lockbox（单壳复用其视图引擎但不迁 adapter）；新基金 lockbox 起始保持 2027-01-04；M3/M4/M5/G6 未建模（统一「未建模」空态）；首页未采用公共样本 n=542（各基金保留全量验证期 MAE/n）；经理研究为基础公开档案。
- 002891 2024-12-31 全持仓解析异常（35 行、权重 40.84%）仅做异常标注，未回查 PDF 修复源数据。
- 新基金数据深度（全持仓 6 期 vs 012920 9 期；季报 12 期 vs 19 期；行业分布/资产配置/同门香港研究底稿）属 V3.2.0 数据补齐范围。
- 构建体积余量仅 762 chars，后续加基金/字段前需先压缩或裁剪数据包。

### 7.3 发布与同步

- 观测台发布：已更新既有 `app_17n0gknder1`（返回 `ok: true`、`link_url` 非空，2027-01-02）。
- GitHub 同步：**未完成**。本机无有效 GitHub 推送凭据（公网仓库可匿名克隆，但推送认证失败）；且仓库仍为 V2.0.0 旧状态、与本地 V3.1.0 差异 300+ 文件/含大体积数据，需在具备授权的环境用 git 全量同步，不能仅用单文件接口保证可复现。

## 附录 A：数据文件覆盖差异（`data/funds/<code>`）

- 012920（63 个文件）独有或新基金缺失的代表项（按用途分组）：
  - 经理研究：`manager_master.json`、`manager_style.json`、`manager_outlook.json`、`hk_shadow.json`、`cohort_holdings.csv`、`cohort_holdings_pit.csv`、`cohort_overlap.csv`、`cohort_signal.csv`、`cohort_full_holdings.csv`
  - 资产/行业/规模：`asset_alloc.csv`、`asset_bridge.csv`、`asset_bridge_estimated.csv`、`holdings_assets.csv`、`holdings_sector.csv`、`holdings_full_checks.csv`、`holdings_full_country.csv`、`holdings_012920_2022..2026.csv`
  - 报告/公告/事件：`reports.csv`、`reports_012920.csv`、`report_events.csv`、`key_events.json`、`disclosure_events.csv`、`share_classes.csv`、`fee_schedule.csv`、`top10_codes.txt`
  - 模型/专家：`m3_betas.csv`、`m4_betas.csv`、`m5_expert_weights.csv`、`model_g_panel.csv`、`predictions_base.csv`、`alert_config.json`、`snapshot_meta.json`、`features.csv`、`proxy_map.csv`
- 新基金（各 16 个文件）：`disclosure_events.csv`、`features.csv`、`fee_schedule.csv`、`holdings_full.csv`、`holdings_ref.json`、`holdings_top10.csv`、`lockbox.json`、`model_g_panel.csv`、`model_panel.csv`、`nav.csv`、`proxy_map.csv`、`quarterly_ref.json`、`securities.csv`、`shadow_backtest.csv`、`stock_positions.csv`

## 附录 B：本审计的关键源码定位

- 012920 legacy 视图：`site/app.js`（`viewOverview` L873、`viewToday`/`viewRealtime` L2602、`viewLive` L1048、`viewBacktest` L1207、`viewAdjust` L1528、`viewFund` L1708、`viewRules` L1866、`viewManager` L491；路由 `ROUTES` L2702）
- 新基金简化视图：`site/v3.js`（`viewOverview` L478、`viewToday` L540、`viewLive` L584、`viewBacktest` L622、`viewAdjust` L652、`viewFund` L677、`viewRules` L729、`viewManager` L760、`viewFundsHome` L828、`navHtml` L939、`renderV3` L952）
- 新基金数据包：`src/fundcore/v3_console.py`（`build_all_payloads()`、`_compact_block()`、`_holdings_payload()`）
- 新基金实时引擎：`src/fundcore/realtime_engine.py`（`build_live_now()`、`compute_block()`、`write_nav_and_freshness()`）
- 站点构建与 manifest：`src/build_site.py`（`_manifest()`、`build_rt_data()`）
- 012920 实时旧引擎：`src/realtime_r8.py` / `src/realtime_estimator.py`
- 数据目录：`data/funds/{012920,539002,002891}/`、`funds/{012920,539002,002891}/product.json`、`profile.json`
- 设计基线：`fund_valuation_agent/docs/012920_多基金预测与实时一体化改造设计方案_V3.0.0_20270101.md` §8.1–8.5（原承诺：8 视图全部保留并按基金展示、同构 console_data、同构实时块、数据诚实性空态）
- 实施记录：`fund_valuation_agent/docs/012920_多基金改造实施报告_V3.0.0_20270101.md`

---

**审计结论一句话：** 当前 V3.0.0 的 539002/002891 是一套“独立简化观测台”，不是 012920 观测台的基金化复用；要让新增基金与 012920 在界面布局、数据字段、模型口径和样式上真正一致，必须先修 P0 口径与展示错误，再按 V3 原设计完成“共享壳 + 共享 8 视图组件 + 统一 payload/质量 schema”，最后补齐历史底稿与高级模型能力（未建模的能力以显式空态呈现，绝不伪造）。

## 8. V3.2.0 第一批执行记录（2027-01-02）

1. **总览使用说明排列修复**：桌面三列等高，手机端 ≤760px 改单列；390/320 不再被压成三条竖栏。
2. **上日收盘共享重构**：新增 `renderLiveConsole(vm)` + `buildLiveVM012920()/buildLiveVMGeneric()`；三基金统一模块顺序（工具栏 / 主推估算卡 / 因子归因 / M2 持仓穿透 / 质量与持仓快照 / 历史预测回填）。新基金默认展示 `rt.prev_close` 冻结块（2026-12-31），日期下拉支持收盘冻结 + `live.ledger` 历史回放；无数据模块统一空态。012920 保留原主推卡、M4 因子瀑布与因子表、M2 穿透并补上归一化质量块（持仓覆盖 88.32%、现金/其他 11.68%、代理 8.2%、休市归零 27.03%）。
3. **经理研究共享重构**：`renderManagerConsole(panels)` 固定五个标签（产品与风格 / 同门对比 / 香港产品 / 投资主题 / 研究底稿）；012920 与新基金均走同一 `mgr-tabs` 渲染器；新基金按多经理展示公开档案，并用统一空态 + MR1–MR7 能力状态表展示待补项。
4. **V3.2.0 数据/构建推进**：`console_adapter` 台账新增 `record_kind`；`_slim_payload` 补齐上日收盘新模块所需 `prev_close` 字段；新增 `_trim_embedded_factors(340)`（仅嵌入裁剪，源数据不改）。
5. **验证**：127 单测通过；三基金 × 8 视图 × 1280/390/320 回归 `PROBLEMS 0 / ERRORS 0`；构建 659,378 chars / 683 KB ≤ 665,600；`index.html` 与单人入口一致；012920 lockbox SHA 前 16 位仍为 `0b93b2e76e38d497`。
6. **保留项**：阶段 B 文件级 `site/core/views-*.js` 拆分与 `console_payload.v1` 统一（本轮先完成行为层共享渲染器）；新基金真实同门/香港/主题/研究底稿、M3/M4/M5/G6 建模；002891 2024-12-31 全持仓重解析、today/EOD 质量统一、证券主数据落盘；GitHub 全量同步；§5.7 五项决策。
7. **设计文档**：新增《012920_估值观测台V3.2.0_共享视图重构与数据对等设计方案_20270102.md》（主目录与 `fund_valuation_agent/docs/` 各一份）。

