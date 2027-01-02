# fund-valuation-agent · 多基金估值观测台

**公开可复现的多基金 QDII 净值估值研究原型。** 统一观测台外壳，每只基金独立产品数据、模型与锁盒；覆盖 012920 / 539002 / 002891 三只基金，实时快照、EOD 冻结、预测台账与回测均可追溯。

> **免责声明**：本项目所有估值、区间与排名均为统计估算，**不是官方净值，不构成投资建议**。官方净值以基金管理人披露为准；费率、持仓、资产配置等公开数据可能存在滞后或缺口。
>
> 代码许可：Apache License 2.0（见 `LICENSE`）；数据与报告版权说明见 `NOTICE.md`。

![观测台桌面总览](docs/assets/console-desktop.png)

<p align="center"><img src="docs/assets/console-mobile-390.png" width="300" alt="观测台手机 390px 总览"></p>

## 快速开始

```bash
python3 -m pip install -r requirements.txt
PYTHONPATH=src python3 -m unittest discover -s tests -q     # 全量测试
PYTHONPATH=src python3 src/build_site.py                    # 生成 index.html + valuation-console.html
node --check site/core/fv_core.js && node --check site/core/manager.js && node --check site/app.js && node --check site/v3.js
```

- 查看页面：直接打开 `index.html`（与 `valuation-console.html` 同源同内容）。
- 全基金实时刷新：`PYTHONPATH=src python3 src/refresh_all_realtime.py --check`（只读校验）或 `--once`（实际刷新）。
- 调度器只构建不发布：`FV_PUBLISHER=none PYTHONPATH=src python3 src/schedule_tick.py --only build_site`。

## 当前状态

- **基金**：012920 易方达全球成长精选 A（legacy 链路未改）、539002 建信新兴市场 A（主推 M2）、002891 华夏移动互联人民币（主推 G4）。
- **前端**：单文件多基金统一外壳，8 个视图（总览、基金概览、今日实时、上日收盘、回测验证、模型调整、基金档案、规则方法、经理研究）；三基金共享渲染器与 `console_payload.v1` 契约。
- **数据/模型**：M0–M5、G4–G7 及经理研究 MR1–MR7 落盘；未改 012920 原模型、历史输出和 2027 锁盒；不伪造净值、不 0 回填。
- **测试与构建**：测试见 `tests/`（含仓库卫生、日历守卫、排名/区间/主题与前端静态检查）；构建护栏为 **HTML gzip ≤ 420,000 bytes**，构建报告写入 `output/build_report.json`。

## 目录

| 路径 | 内容 |
|---|---|
| `src/` | 数据构建、模型、实时引擎、站点生成、调度与校验脚本 |
| `site/` | `app.js`（legacy 012920 渲染器）、`v3.js`（新基金渲染器）、核心共享模块与样式 |
| `data/` | 三只基金产品数据、模型面板、锁盒、公开披露与公共主数据 |
| `output/` | 实时快照、预测台账、审计报告、站点构建报告 |
| `docs/` | 总纲、分支设计、架构、模型数据、运维、报告与归档（从 `docs/README.md` 进入） |
| `tests/` | 单元、契约、仓库卫生与前端静态/端到端测试 |

## 文档入口

- 文档中心：`docs/README.md`、`docs/DOCUMENT_REGISTER.md`
- **总纲**：`docs/02_design/DES-000_多基金估值观测台总体设计方案_V3.3.4.md`
- 架构与复用：`docs/01_architecture/ARC-001...`、`ARC-002...`
- 分支设计：`docs/02_design/DES-001...`、`DES-002...`、`DES-003...`
- 模型/数据：`docs/03_model_data/`
- 运维与发布：`docs/04_operations/`
- 实施与质检报告：`docs/05_reports/`
- 历史归档：`docs/99_archive/`

## 约束

1. 不伪造数据、不 0 回填、不给休市日补净值；空缺如实标注。
2. 不改 012920 的 `lockbox.json`、`model_panel`、`model_g_panel`、`metrics_*.csv` 与台账；新基金不改 `frozen_params`。
3. 新模型只作 baseline/reference/challenger；实时估值仅研究估算。
4. 巡检无重要情况完全静默；不得由巡检改模型参数或 lockbox。
