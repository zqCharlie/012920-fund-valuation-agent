# fund-valuation-agent · 多基金 QDII 估值观测台

[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11.9-3776AB.svg?logo=python&logoColor=white)](requirements.lock)
[![Version](https://img.shields.io/badge/version-V3.3.5-2ea44f.svg)](docs/05_reports/RPT-005_S3工程治理整改验收报告_20270102.md)
[![Tests](https://img.shields.io/badge/tests-221%20passing-brightgreen.svg)](tests/)
[![HTML gzip](https://img.shields.io/badge/html%20gzip-608%20KB-9cf.svg)](output/build_report.json)

**公开可复现的多基金 QDII 净值估值研究平台。** 以一只真实 QDII 基金为起点，抽取公共内核并扩展到三只基金：**012920 / 539002 / 002891**。每只基金拥有独立的数据、模型、锁盒（lockbox）、实时快照、EOD 冻结块与预测台账，同时复用同一套 `console_payload.v1` 契约和单文件观测台外壳。

> **免责声明**：本项目所有估值、区间、排名与回测均为统计估算，**不是官方净值，不构成任何投资建议**。官方净值以基金管理人披露为准；行情、费率、持仓等公开数据可能存在滞后或缺口。
>
> 代码许可：Apache License 2.0（[`LICENSE`](LICENSE)）；数据与报告版权说明见 [`NOTICE.md`](NOTICE.md)。

## 目录

- [项目简介](#项目简介)
- [核心特性](#核心特性)
- [功能截图](#功能截图)
- [系统架构](#系统架构)
- [基金与模型](#基金与模型)
- [实时估值与数据口径](#实时估值与数据口径)
- [部署指南](#部署指南)
- [使用指南](#使用指南)
- [项目结构](#项目结构)
- [测试与质量](#测试与质量)
- [文档](#文档)
- [约束与已知限制](#约束与已知限制)
- [License 与第三方内容](#license-与第三方内容)

## 项目简介

QDII 基金的官方净值通常按 T+1/T+2 披露，且底层资产横跨 A 股、港股、美股及其他市场。本项目尝试回答一个具体问题：

> 在官方净值尚未披露之前，能否用公开持仓、基准、因子、汇率与行情，给出**可解释、可回测、可追溯、明确承认不确定性**的当日净值估算？

项目不是简单的“涨跌预测脚本”，而是一套完整的研究闭环：

- **数据层**：三只基金 2022–2026 年净值、定期报告持仓、前十大、季报参考、全持仓重建、费率/份额、行情/汇率/交易日历；
- **模型层**：M0–M5 基线族、G3–G7 全持仓/校准/区间族、MR1–MR7 经理研究框架；
- **实时层**：多市场交易日并集驱动、美股 23/5 延长时段、EOD 冻结、实时台账、质量门禁；
- **产品层**：统一契约、单文件离线数据观测台（离线可看数据与图表；ECharts 5.6.0 精简构建本地内联，极端失败时自动降级为数据表/占位）、8 个视图、7 套主题、移动端抽屉；
- **模型治理层**：主推模型健康度只读检查（`model_health.json`）与复核触发（连续两月后 1/3 + 合并窗口 DM p<0.01），默认不自动切换主推；
- **治理层**：lockbox 参数冻结、challenger 晋升门槛、不可变 012920 golden master、不伪造/不 0 回填；
- **工程层**：pydantic/pandera 契约、结构化日志与失败落盘、模块化前端、仓库卫生测试、CI 语义哈希门禁。

## 核心特性

- **三基金同构，而非三套简化版**：012920、539002、002891 共享同一外壳、同一 `console_payload.v1` 契约与 8 个视图；每只基金独立模型、独立 lockbox、独立实时/EOD 与台账。
- **多模型对照而非单一路径**：M0–M5、G3–G7 全部落盘；页面同时展示主推、对照模型、区间与排名，不隐藏“主推不是最优”的事实。
- **区间与不确定性显式化**：G7 conformal 区间输出 80%/95% 区间、覆盖率、置信评分与解释原因。
- **实时链路全基金统一**：`refresh_all_realtime.py` 一次刷新所有 active 基金；单基金失败隔离并保留上次成功快照，不写 0、不伪造行情。
- **单文件离线数据观测台**：构建为 `index.html` / `valuation-console.html`，无运行时多文件依赖，离线可看数据与图表；内嵌 gzip+base64 payload 与 `pako` 兜底；ECharts 5.6.0 按实际图表类型 tree-shaking 后本地内联（无 CDN 请求），加载异常时自动降级为数据表/占位。
- **主推健康度治理**：三基金均输出 `output/funds/<code>/model_health.json`（`model_health.v2`），按月检查主推排名、Newey-West HAC DM 显著性与近 6 个月趋势；539002 主推 M2 触发“需复核”，完整健康度模块位于「模型调整」页首，可切换查看候选模型、跳转回测与查看 8 项检查清单；`auto_switch=false`，不改变冻结主推与 lockbox。
- **七套主题 + 响应式**：森林、极夜、冰川、暖砂、极光、曜石、瑞士网格；桌面侧栏 / 手机抽屉、无横向溢出、键盘可操作。
- **可复现工程**：221 项单元测试、E2E 浏览器审计（27 条显式路由 + axe WCAG 2A/AA + 390px 触控审计）、构建体积分档预算（页面壳 gzip ≤ 440,000 bytes + ECharts 内联 ≤ 205,000 bytes，总计 ≤ 645,000 bytes；light 回退壳 ≤ 455,000 / 总计 ≤ 660,000；CI 以 `--require-terser` 强制 terser）、语义哈希同源门禁（忽略时间/抓取类易变字段，附 `hash_inputs_digest`）；Python 3.11.9 / Node 22 锁定，`requirements.lock` 与 `requirements-e2e.lock` 全量哈希安装。

## 功能截图

> 以下截图来自当前 V3.3.5 构建（`python3 src/build_site.py --require-terser` 生成，Chromium 1440×1000 桌面视口，冰川蓝主题）。

### 基金概览

以 539002 为例：主推模型（M2）估算净值与当日估算涨跌、80%/95% 区间、近 6 个交易日核对、单位净值与合同基准代理复刻曲线，以及全模型表现表入口。

![基金概览 539002](docs/assets/view-overview-539002.png)

### 今日实时

展示目标净值日、三地市场状态（A 股 / 港股 / 美股）、主推与对照模型、24 小时估算走势、贡献持仓与归因。实时页面严格区分“实时行情”与“收盘行情”，休市市场贡献记 0，状态标签统一为“盘后/休市”。

![今日实时 539002](docs/assets/view-today-539002.png)

### 上日收盘

展示收盘冻结与历史回放：主推区间卡、因子归因瀑布、M2 穿透、G4 闭合/Top、质量块与台账最近记录；冻结块只显示实际保存模型，回放无数据时给出明确空态，不标注“未建模”。

![上日收盘 539002](docs/assets/view-live-539002.png)

### 回测验证

按时间区间与模型筛选，展示指标表、20 日滚动 MAE、散点/误差分布、分年 MAE 与逐日对账；公共样本与全样本分开展示，模型不可用或样本不足时显式置灰并给出原因。

![回测验证 539002](docs/assets/view-backtest-539002.png)

### 模型调整

页首为主推模型健康度完整模块：结论与状态路径、4 项 KPI、8 项检查清单、近 6 月趋势、触发项、全部候选排名图/表（可切换查看模型并跳转对应回测）、已选模型 6 项 KPI 与趋势、评估口径与显著性检验折叠区；其后为误差回写、权重生效日、M3 β、M4 三窗口 β、M5 四专家权重、G6 影子模型、告警/登记与周度复盘；主推与 challenger 分栏展示，lockbox 参数只读。

![模型调整 539002](docs/assets/view-adjust-539002.png)

### 经理研究

MR1–MR7 框架，五标签：产品与风格、同门对比、香港产品、投资主题、研究底稿。每个结论保留来源、页码与 `available / partial / not_applicable` 状态，不编造未披露信息。

![经理研究 539002](docs/assets/view-manager-539002.png)

### 规则方法

集中展示流程与公式、因子与数据、监管约束、更新与复现步骤；文案动态读取配置，包含 M1–M5 / G3–G7 公式、无前视纪律、代理映射、lockbox 与复现命令。

![规则方法 002891](docs/assets/view-rules-002891.png)

## 系统架构

```mermaid
flowchart TB
    subgraph Data["数据层"]
        D1["公共行情：行情 / 汇率 / 日历 / 证券主数据"]
        D2["基金数据：NAV / 持仓 / 模型面板 / lockbox"]
        D3["产品注册：funds 产品配置"]
    end

    subgraph Model["模型与研究"]
        M1["模型引擎：M0-M5 / G3-G7"]
        M2["经理研究：MR1-MR7"]
        M3["质量引擎：good / warning / poor"]
        M1 --> M3
    end

    subgraph Runtime["实时与调度"]
        R1["触发：cron / systemd / HTTP API"]
        R2["全基金刷新：check / once / eod"]
        R3["快照：实时 / EOD / 预测台账"]
        R1 --> R2 --> R3
    end

    subgraph Console["观测台交付"]
        C1["契约校验：pydantic + pandera"]
        C2["适配层：console_payload.v1"]
        C3["单文件构建：build_site"]
        C4["浏览器：8 视图 / 7 主题 / 移动端"]
        C1 --> C2 --> C3 --> C4
    end

    Data --> Model
    Data --> Console
    Model --> Console
    Runtime --> Console
```

**运行链路（从数据到页面）**

1. `registry.py` 扫描 `funds/*/product.json`，确定 active 基金与 `ui.order`；
2. `pipeline.py` / `model_engine.py` / `model_suite.py` 生成特征、模型面板、主推、lockbox、指标与治理文件；
3. `quality_engine.build_quality` 统一生成质量块（`good / warning / poor`）；
4. `realtime_engine` / `realtime_refresh` 生成实时快照、EOD 冻结、`nav_status` 与预测台账；
5. `console_adapter` + `v1_builder` 组装并校验 `console_payload.v1`；
6. `build_site.py` 调用 `bundle_site_js.py` 打包前端模块（`site/src/**` → `site/app.js`），内联为单文件 `index.html` / `valuation-console.html`；
7. `schedule_tick.py`（cron/systemd 每 2 分钟触发）按 `config/scheduler.json` 判定实时刷新、EOD 巡检、构建与节流发布。

## 基金与模型

### 当前三只基金

| 基金代码 | 基金名称 | 主推 | 因子 / W / LAG | lockbox | 全量评估样本 n | 主推 MAE |
|---|---|---|---|---|---:|---:|
| `012920` | 易方达全球成长精选混合（QDII）A | **G4** | 原 G4 参数未动（W=20, LAG=2） | 原文件，SHA 前缀 `0b93b2e76e38d497` | 542 | 0.504pp |
| `539002` | 建信新兴市场优选混合（QDII）A | **M2** | SMH / EEM，W=20，LAG=2 | `lockbox.v2`，armed | 689 | 0.731pp |
| `002891` | 华夏移动互联灵活配置混合（QDII）人民币 | **G4** | SMH / HSTECH / QQQ，W=20，LAG=2 | `lockbox.v2`，armed | 727 | 0.670pp |

> 012920 作为不可变 golden master，其模型、历史输出、台账原行与 2027 lockbox 文件字节不得修改；新基金独立估计、独立冻结、独立回测。

### 模型族

| 模型 | 定位 | 关键口径 | 角色 |
|---|---|---|---|
| **M0** | 零收益 / 昨日收益基线 | `m0_zero` / `m0_prev` | baseline |
| **M1 / G1** | 合同基准代理复刻 | 按基金合同基准与费率口径 | baseline |
| **M2 / G2** | 前十大穿透 + 国别残差 | 前十大持仓穿透与国别残差 | 539002 主推 / 其他对照 |
| **M3** | 8 因子滚动 NNLS + Ridge | W=60，LAG=2，λ=0.003，β≥0，目标 `ret+fee` | baseline / reference |
| **M4** | 8 因子 + M2 第 9 变量 | 三窗口 W=30/60/120，页面主口径 W60 | baseline / reference |
| **M5** | 在线专家集成 | 专家池 `{M2, M4_W30, M4_W60, M4_W120}`，EWMA-MSE 半衰期 10，LAG=2 | reference / retired |
| **G3** | 全持仓核心 | 季报/中报/年报持仓 + 权重漂移 + 扣费 | baseline / 对照 |
| **G4** | 两段式滚动校准 | 按各基金 lockbox 冻结因子与 W=20/LAG=2 | **012920 / 002891 主推** |
| **G5** | 标准化正约束岭回归 | 主窗口 + W20/W60/W120 专家序列 | challenger / reference |
| **G6** | 在线专家集成（影子） | 专家池 `{M2, G4, G5_W20, G5_W60, G5_W120}`，warmup=15 | shadow，不改主推 |
| **G7** | conformal 区间与置信 | 对主推残差取最近 K=120 个已实现残差，有限样本分位给 80%/95% 区间 | reference 区间 |
| **C1 / MR6** | 同门篮子研究信号 | 仅在研究层展示，未过门槛不晋升 | 研究层 |

**晋升规则**：challenger 需满足 ≥60 个有效影子交易日、DM 检验 `p<0.05`、bootstrap 95% CI 不跨 0，并经过人工审批；lockbox 期间不改 champion / W / LAG / 因子 / λ / G7 K。

**当前实测指标（2027-01-02 重算）**

| 基金 | 样本 n | 主推 | 主推 MAE | M2 MAE | M3 MAE | M4(W60) MAE | M5 MAE | G4 MAE | G6 MAE | G7 80% 覆盖 | G7 95% 覆盖 |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 012920 | 542 | G4 | 0.504 | 0.699 | 0.643 | 0.581 | 0.552 | 0.504 | 0.523（n=426） | 79.46%（n=521） | 93.86%（n=521） |
| 539002 | 689 | M2 | 0.731 | 0.731 | 0.737 | 0.638 | 0.635 | 0.763 | 0.693 | 75.85%（n=501） | 93.21%（n=501） |
| 002891 | 727 | G4 | 0.670 | 0.742 | 0.673 | 0.623 | 0.592 | 0.670 | 0.605 | 79.51%（n=527） | 92.98%（n=527） |

> 指标为全量评估段结果；G7 覆盖率统一按现有 G7 边际区间口径（K=120、LAG=2）在 FULL 窗口 **2024-11-01 → 2026-12-30** 统计，与 `gn_governance.g7.coverage`、`g7_conditional_*.json` 的旧基线完全一致。G7 80% 覆盖率在三只基金均低于名义 80%，作为 reference 如实披露，不通过调参遮掩。
>
> **S1-04 条件覆盖收口（2027-01-02）**：完成一轮有限网格条件覆盖试验（216 组参数，训练期选择/留出期评估）。三只基金硬约束 `overall` 均未通过（012920 仅 80%/95% pinball 劣于旧区间；539002 月度波动与 pinball 未过；002891 月度波动未过），结论明确为 **不采用条件覆盖、保留现有 G7 边际区间**；页面 G7 区块展示试验状态与未通过项，`gn_governance.g7.coverage` 与 `g7_conditional_*.json` 旧基线数值统一。

**评估与防前视**

- 选型窗口与汇报窗口硬隔离：selection `2024-04-01 → 2025-12-31`，reporting `2026-01-01 → 2026-12-30`，两窗口无交集；
- 所有特征与训练标签使用 `t−LAG` 及以前已实现数据；`LAG=2`；
- 公共样本固定 `2024-10-11 → 2026-12-30`，用于跨基金横比；G7 覆盖率旧基线统一使用同一 FULL 窗口 `2024-11-01 → 2026-12-30`；
- 前瞻评估协议见 [`MOD-002`](docs/03_model_data/MOD-002_前瞻评估协议.md)，台账区分 `replay`、`live_freeze`、`official_backfill`。

### 数据与质量

- **公共数据**（`data/common/`）：行情、指数、汇率、交易日历、`security_master.csv`（1189 行，覆盖 A/US/HK/JP/TW/KR/DE）；
- **产品数据**（`data/funds/<code>/`）：`nav.csv`、`features.csv`、`model_panel.csv`、`holdings_full.csv`、`holdings_top10.csv`、`quarterly_ref.json`、`disclosure_events.csv`、`lockbox.json`、经理研究 JSON、定期报告文本等；
- **质量门禁**：`quality_engine.build_quality` 为唯一入口，等级 `good / warning / poor`；`poor` 快照不覆盖同目标 `good/warning` 快照；
- **数据契约**：`pydantic` 校验 `console_payload.v1`；`pandera` 校验 fee / nav / security_master / model_panel 等表，读入即报错，禁止静默降级。

## 实时估值与数据口径

| 主题 | 现行口径 |
|---|---|
| 目标净值日 | `target_date` 与 `valuation_date` 独立；盘前/盘中/盘后/夜盘/美股 23/5 延长时段都按归属交易日累计 |
| 交易日历 | 中国 ∪ 香港 ∪ 美国交易日并集；休市市场贡献严格记 0；全休沿用上日收盘 carry |
| 行情源优先级 | 新浪第一优先 → 腾讯 `qt.gtimg.cn` → 美股延长时段回落 Robinhood / CNBC |
| 状态标签 | 盘后统一显示“盘后”；休市只显示“休市”，不追加 `0`；区分实时行情与收盘行情 |
| EOD 冻结 | `eod_YYYYMMDD.json` 同日只写一次；已存在不覆盖；缺失时按完整交易日条件补冻结 |
| 预测台账 | `predictions_ledger.csv` 45 列 + `record_kind`（`replay` / `live_freeze` / `official_backfill`） |
| 失败处理 | 单基金失败隔离、保留上次成功快照、记录 `failures.jsonl`；不写 0、不伪造实时价或官方净值 |
| 新闻/发布 | 调度器支持 `FV_PUBLISHER=none` 只构建不发布；发布前检查测试、构建报告与摘要 |

## 部署指南

### 环境要求

- **Python 3.11.9**（`requirements.lock` 按 Python 3.11.9 生成并带全量 sha256 哈希；需满足 akshare ≥3.11.5 的版本要求）；
- 运行时无需 Node.js；构建完整站点需 Node.js 22 + `npm ci`（`terser` 压缩 + ECharts 精简构建校验；`site/vendor/echarts.custom.min.js` 已入库，仅重建时需 `npm run build:echarts`）；
- 可选：`playwright` + Chromium（仅 E2E 浏览器审计需要；对应锁文件 `requirements-e2e.lock`）；
- 首次安装依赖：

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install --require-hashes -r requirements.lock
# 需要跑 E2E 时追加：pip install --require-hashes -r requirements-e2e.lock
# Node 构建依赖（terser + ECharts 重建校验）
npm ci
```

### 本地构建与预览

```bash
# 1) 全量单元测试（221 tests）
PYTHONPATH=src python3 -m unittest discover -s tests -q

# 2) 构建单文件观测台（生成 index.html 与 valuation-console.html；CI 要求 terser）
PYTHONPATH=src python3 src/build_site.py --require-terser

# 3) 可选：检查前端语法
node --check site/app.js && node --check site/v3.js

# 4) 直接用浏览器打开
open index.html          # macOS
# xdg-open index.html    # Linux
```

构建输出位于 `output/build_report.json`（`ok`、`minifier`、`html_gzip_bytes`、`shell_gzip_bytes`、`echarts_gzip_bytes`、`budget`、`site_hash`、`hash_inputs_digest` 等）与 `output/site_hash.txt`。页面壳与内联 ECharts 分账计量：壳 gzip ≤ 440,000、ECharts ≤ 205,000、总计 ≤ 645,000（light 回退壳 ≤ 455,000、总计 ≤ 660,000）；未安装 terser 时 `build_site.py` 自动回退轻压缩并记录 `minifier=light`，传入 `--require-terser` 时缺失 terser 将直接失败。仓库根目录已提交最新构建产物，克隆后可直接打开 `index.html`。

### Docker 部署（可选 HTTP 服务）

仓库提供 `Dockerfile` 与 `docker-compose.yml`，用于运行 `src/realtime_server.py` 实时估值 HTTP 服务：

```bash
# 方式 A：docker run（默认仅本机回环访问）
docker build -t fund-valuation-agent .
docker run --rm -p 127.0.0.1:8765:8765 \
  -e FV_API_TOKEN=change-me \
  fund-valuation-agent

# 方式 B：docker compose
FV_API_TOKEN=change-me docker compose up -d --build
```

- 服务默认监听容器内 `0.0.0.0:8765`，compose 仅映射到宿主机 `127.0.0.1:8765`；如需对外暴露，请务必设置强 `FV_API_TOKEN`；
- 端点：`GET /api/health`、`GET /api/funds`、`GET /api/live_now`、`POST /api/refresh`（需要 `X-FV-Token: <FV_API_TOKEN>`；未设置 token 时仅允许本机访问）；
- 镜像默认 `--host 0.0.0.0 --port 8765`，按需挂载 `data/`、`output/` 目录持久化快照。

### 定时调度（cron / systemd）

**crontab（推荐）**

```bash
bash bin/install_cron.sh     # 幂等安装，每 2 分钟触发一次 schedule_tick
crontab -l | grep fund-valuation-agent
```

脚本会按仓库实际路径生成 `*/2 * * * * <repo>/bin/run_schedule_tick.sh`，并设置 `CRON_TZ=Asia/Shanghai`。可通过环境变量 `FV_ENV_FILE` 指定环境文件（默认 `~/.config/fv/env.sh`）。

**systemd timer（可选）**

```bash
# 按实际部署目录修改 bin/fv-scheduler.service 中的 WorkingDirectory / ExecStart
sudo cp bin/fv-scheduler.service bin/fv-scheduler.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now fv-scheduler.timer
```

常用环境变量：

- `FV_PUBLISHER=none`：只构建、不执行外部发布（默认 `auto`）；
- `FV_API_TOKEN`：HTTP 服务刷新接口令牌；
- `FV_APP_ID` / `FV_LARK_CLI`：若使用外部发布器时配置。

### GitHub Pages 部署

仓库根目录的 `index.html` 是自包含单文件页面，不依赖后端。进入仓库 **Settings → Pages**，选择 **Deploy from a branch → `main` → `/ (root)`** 即可发布；启用后访问地址为：

```text
https://zqcharlie.github.io/fund-valuation-agent/
```

> 页面使用 hash 路由（如 `#/fund/539002/overview`），GitHub Pages 无需额外 404 重写规则。

### 恢复研究用 PDF（可选）

定期报告 PDF 体积约 50MB，按 `data_assets_manifest.json` 白名单移出 git，**不影响构建、测试与观测台运行**；仅在重新抽取报告文本或核对原文时需要恢复：

```bash
python3 scripts/hydrate_data.py --check                   # 校验本地现有资产
python3 scripts/hydrate_data.py --source /path/to/data    # 从完整 data 备份恢复
python3 scripts/hydrate_data.py --tarball assets.tar.gz   # 或从离线压缩包恢复
```

## 使用指南

### 观测台页面

打开 `index.html`（或部署后的 Pages 地址），左侧/抽屉导航包含：

| 入口 | 路由 | 说明 |
|---|---|---|
| 总览 | `#/funds` | 三基金横向对比、实时/上日收盘摘要、主推与质量状态 |
| 基金概览 | `#/fund/<code>/overview` | 主推估算、80/95 区间、近期核对、净值与基准曲线、模型表现表 |
| 今日实时 | `#/fund/<code>/today` | 三地市场状态、目标净值日、24h 估算走势、贡献持仓与归因 |
| 上日收盘 | `#/fund/<code>/live` | 收盘冻结/历史回放、主推区间卡、因子归因、台账最近记录 |
| 回测验证 | `#/fund/<code>/backtest` | 区间/模型筛选、指标、滚动 MAE、散点/误差分布、逐日对账 |
| 模型调整 | `#/fund/<code>/adjust` | 主推健康度完整模块（结论/检查/趋势/候选切换/回测跳转）、误差回写、M3/M4/M5 系数、G6 影子、告警/登记 |
| 基金档案 | `#/fund/<code>/fund` | 合同要点、份额/费率、规模/仓位、基准、资产结构、前十大 |
| 规则方法 | `#/fund/<code>/rules` | 公式、因子与数据、约束、复现步骤（评估口径与候选排名已迁至「模型调整」健康度模块） |
| 经理研究 | `#/fund/<code>/manager` | MR1–MR7 五标签：产品与风格 / 同门对比 / 香港产品 / 投资主题 / 研究底稿 |
| 设置 | `#/settings` | 7 套主题切换（本地持久化）、显示设置 |

**基本操作**

1. 在总览页点击基金卡片进入单基金概览；
2. 右上角“切换基金”可在三只基金间切换并保留当前视图；
3. 左侧栏在桌面端可折叠；手机端使用顶部按钮打开抽屉，`Esc` 关闭并归还焦点；
4. 主题在“设置 → 主题”中切换，立即生效且刷新后保持；
5. 图表已本地内联，离线可直接渲染；极端加载失败时仍可查看数据表/空态降级。

### 常用命令

```bash
# 只读检查全部基金实时快照
PYTHONPATH=src python3 src/refresh_all_realtime.py --check

# 刷新全部 active 基金实时快照（真实流程；失败单基金隔离）
PYTHONPATH=src python3 src/refresh_all_realtime.py --once

# 全基金冻结指定日期 EOD
PYTHONPATH=src python3 src/refresh_all_realtime.py --eod 2027-01-02

# 启动 HTTP 估值服务（默认 127.0.0.1:8765）
PYTHONPATH=src python3 src/realtime_server.py --host 127.0.0.1 --port 8765

# 调度器：只计算到期动作
PYTHONPATH=src python3 src/schedule_tick.py --dry-run

# 调度器：只构建站点（不发布）
FV_PUBLISHER=none PYTHONPATH=src python3 src/schedule_tick.py --only build_site

# 可选：浏览器 E2E / a11y 审计（需要 Playwright + Chromium）
python3 tests/e2e/audit_console.py
```

### 关键输出

| 路径 | 说明 |
|---|---|
| `index.html`、`valuation-console.html` | 构建后的单文件观测台（两份同内容） |
| `output/build_report.json`、`output/site_hash.txt` | 构建报告与语义哈希（CI 门禁） |
| `output/common/realtime_refresh_summary.json` | 全基金实时刷新摘要（`all_ok/ok_count/funds`） |
| `output/common/eod_refresh_summary.json` | 全基金 EOD 冻结摘要 |
| `output/funds/<code>/realtime/live_now.json` | 今日实时快照（含 24h 曲线、质量块） |
| `output/funds/<code>/realtime/eod_YYYYMMDD.json` | 指定日期 EOD 冻结块（只写一次） |
| `output/funds/<code>/predictions_ledger.csv` | 预测台账（replay / live_freeze / official_backfill） |
| `output/funds/<code>/gn_pk_metrics.json`、`gn_governance.json` | 模型指标、角色与治理记录 |
| `output/funds/<code>/model_health.json`、`decision_log.json` | 主推模型健康度只读检查结果与决策日志（默认无决策） |
| `output/logs/run_<run_id>.log`、`output/logs/failures.jsonl` | 运行日志与失败落盘（运行时生成，不入 git） |

## 项目结构

```text
fund-valuation-agent/
├── index.html / valuation-console.html   # 构建产物：单文件离线数据观测台
├── site/
│   ├── src/                              # 前端模块源码（core / data / charts / views）
│   ├── modules.json                      # 模块打包顺序
│   ├── app.js、v3.js、v3.css、multifund.css
│   ├── core/fv_core.js、manager.js       # 共享内核与经理研究渲染
│   └── template.html
├── src/
│   ├── build_site.py、bundle_site_js.py  # 站点构建与前端模块打包
│   ├── refresh_all_realtime.py、realtime_server.py、schedule_tick.py
│   ├── build_site_data.py、realtime_estimator.py
│   └── fundcore/                         # 公共内核：契约、数据契约、模型引擎、实时引擎、质量、研究、适配器
├── data/
│   ├── common/                           # 共享行情、汇率、日历、security_master
│   └── funds/<code>/                     # 分基金数据、model_panel、lockbox、报告文本
├── funds/<code>/product.json、profile.json
├── output/                               # 实时快照、EOD、台账、指标、治理、构建报告
├── scripts/                              # 历史回填、报告抽取、台账刷新、数据资产恢复等
├── bin/                                  # cron / systemd / 调度包装脚本
├── tests/                                # 单元、契约、仓库卫生、S3 治理与 E2E
├── docs/                                 # 12 篇现行文档（历史归档合并）
├── Dockerfile、docker-compose.yml
├── requirements.txt、requirements.lock、requirements-e2e.lock
├── scripts/build_echarts.mjs             # ECharts 精简构建（产物入库 site/vendor/）
├── config/champion_policy.json           # 主推健康度与复核阈值（auto_switch=false）
├── data_assets_manifest.json             # 外部大文件（PDF）清单
├── LICENSE、NOTICE.md
└── README.md
```

## 测试与质量

```bash
# 全量单元测试（当前 221 项）
PYTHONPATH=src python3 -m unittest discover -s tests -q

# 仓库卫生：断链 / 绝对链接 / 关键数据 / 个人路径 / 语义哈希
PYTHONPATH=src python3 -m unittest tests.test_repo_hygiene -q

# 构建（体积预算：页面壳 terser ≤ 440,000 bytes、light ≤ 455,000 bytes；ECharts 内联 ≤ 205,000 bytes；总计 ≤ 645,000 / 660,000 bytes）
PYTHONPATH=src python3 src/build_site.py --require-terser

# E2E / axe（可选：Playwright + Chromium）
python3 tests/e2e/audit_console.py
```

当前验收基线（2027-01-02 增量整改后）：

- **单元测试**：221 tests OK；
- **构建**：`ok=true`，`minifier=terser`，`html_chars=1,476,130`，`html_gzip_bytes=622,522`（页面壳 432,161 ≤ 440,000 + 内联 ECharts 191,364 ≤ 205,000；总计预算 645,000），`echarts_mode=local-inline`，`site_hash=326041a2afec8f3c5e98a9a57e06acf11dcc2e1fc68dd5dc3aced2fb0e45b3e7`；`hash_inputs_digest` 覆盖 site / rt / multi / manifest / 各基金子树；
- **模型健康度**：`012920=healthy`（1/8）、`539002=review_required`（9/12，最佳 M4_W120，当前窗口 DM p=0.000404，11 月/12 月均 9/12，合并窗口 p=0.0084）、`002891=healthy`（1/12）；`model_health.v2` 模块位于「模型调整」页首，支持候选切换与回测跳转；`auto_switch=false`，012920 lockbox 前缀 `0b93b2e76e38d497` 不变；
- **E2E**：27 条显式路由（`#/funds`、`#/settings`、`#/settings/theme` + 三基金 × 八视图）× 320/390/768/1280 四视口无横向溢出、无页面错误；axe 桌面 27 路由 + 移动 390 共 10 路由 critical/serious = 0；移动端触控目标 ≥44px；抽屉键盘、弹窗 Esc、pako 懒加载、断网本地 ECharts 渲染（loaded=true / canvases=4 / fallback=0）与强制降级（fallback=4 / data_tables=3）、系统深浅色均通过，结果落盘 `output/ui_audit.json`；
- **CI**：`.github/workflows/ci.yml` 在 push/PR 时安装 Node 22 `npm ci`（terser + ECharts）并校验 `npm run build:echarts` 重建一致，按 `requirements.lock` + `requirements-e2e.lock` 全量哈希安装 Python 依赖并通过 `scripts/check_env.py --strict`，执行全量 unittest、`node --check site/app.js && node --check site/v3.js`、`refresh_all_realtime.py --check --structural-only --json`、`build_site.py --require-terser`、`git diff --exit-code output/site_hash.txt`、E2E 审计，并上传 `output/ui_audit.json` 工件。

## 文档

全库仅保留 12 篇现行 Markdown（历史原文合并归档），建议阅读顺序：

1. [文档索引](docs/README.md) · [文档登记表](docs/DOCUMENT_REGISTER.md)
2. [DES-000 多基金估值观测台总体设计方案（总纲）](docs/02_design/DES-000_多基金估值观测台总体设计方案_V3.3.4.md)
3. [ARC-001 架构、接入与运行说明](docs/01_architecture/ARC-001_多基金估值观测台架构与接入运行说明_V3.3.4.md)
4. [MOD-001 012920 估值模型与锁盒档案](docs/03_model_data/MOD-001_012920估值模型与锁盒档案_V3.3.4.md)
5. [MOD-002 前瞻评估协议](docs/03_model_data/MOD-002_前瞻评估协议.md)
6. [DATA-001 三基金数据质量与口径说明](docs/03_model_data/DATA-001_三基金数据质量与口径说明_V3.3.4.md)
7. [OPS-001 文档治理与发布规范](docs/04_operations/OPS-001_文档治理与发布规范.md)
8. [RPT-004 诊断与整改任务书逐条核对与验收报告](docs/05_reports/RPT-004_诊断与整改任务书逐条核对与验收报告_20270102.md)
9. [RPT-005 S3 工程治理整改验收报告](docs/05_reports/RPT-005_S3工程治理整改验收报告_20270102.md)
10. [CHANGELOG 历史报告合并与已知问题清单](docs/05_reports/CHANGELOG.md)
11. [ARCHIVE 历史设计与旧版归档](docs/99_archive/ARCHIVE.md)

## 约束与已知限制

**研究红线**

1. 不伪造数据、不写 0 占位、不伪造官方净值；缺失显式标注 `partial / pending / not_applicable / not_yet_disclosed` 及原因；
2. 不改 012920 的 `lockbox.json`、`model_panel`、`model_g_panel`、`metrics_*.csv` 与台账原行；新基金不改 `frozen_params`；
3. 新模型只作 baseline / reference / challenger / shadow，不自动改主推；晋升需满足影子期 + 统计显著 + 人工审批；
4. 巡检无重要情况完全静默；不得由巡检修改模型参数或 lockbox；
5. 所有实时/预测均为统计估算，不构成投资建议。

**如实披露的已知限制**

- `539002` 公共样本 n=515，比另外两只少 27 天，原因是官方 NAV 在美/港休市日不发布；不插值、不前填；
- G7 80% 区间覆盖率在三只基金均低于名义 80%（79.46% / 75.85% / 79.51%，统一 FULL 窗口 K=120 旧基线），作为 reference 区间披露，不据此调参；条件覆盖一轮 216 组有限试验三基金均未通过硬约束，结论为不采用条件覆盖、保留现有 G7 边际区间；
- `002891` 同门全持仓仅 schema（MR2 partial），MR6 同门信号未过晋升门槛（`promote_to_challenger=false`）；`539002` 公共样本期无同门产品（MR2/MR4/MR6 为 `not_applicable`）；012920 MR3 为 partial（仅现有报告文本）；
- 当前主推模型并非在所有指标上都是最优，页面和报告均公开模型排名与显著性，不隐藏差异；
- 前端性能五指标与视觉回归基线尚未全量自动化入库；外部 PDF 采用 manifest + `hydrate_data.py` 校验恢复，而非 DVC/git-lfs；
- 更多历史与遗留项见 [`RPT-004`](docs/05_reports/RPT-004_诊断与整改任务书逐条核对与验收报告_20270102.md) §6、[`RPT-005`](docs/05_reports/RPT-005_S3工程治理整改验收报告_20270102.md) §4 与 [`CHANGELOG.md`](docs/05_reports/CHANGELOG.md) §0。

## License 与第三方内容

- 代码：[Apache License 2.0](LICENSE)；
- 第三方数据、定期报告、ECharts 与依赖许可说明：[NOTICE.md](NOTICE.md)；
- 定期报告 PDF 版权归原基金管理人所有，仅用于研究引注；本项目不保证第三方数据的完整性、及时性与准确性。

欢迎通过 Issue 反馈数据口径、复现问题或模型建议。
