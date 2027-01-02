# 基金估值观测台文档中心

> 统一入口：`fund_valuation_agent/docs/`（对话根目录 `docs` 为软链）。
> 规范：多基金通用文档不以 `012920` 开头；单基金专用文档保留 `012920`。当前版本 **V3.3.4**（2027-01-02 全部质检通过；GitHub main 已同步，线上观测台页与 GitHub Pages 已更新）。

## 先看这几份

1. **总设计方案（总纲，先看这篇）**：[DES-000](02_design/DES-000_多基金估值观测台总体设计方案_V3.3.4.md)
2. **当前架构/代码地图**：[ARC-001](01_architecture/ARC-001_多基金估值观测台当前架构与实现_V3.3.4.md)
3. **新增基金可复用接入方案**：[ARC-002](01_architecture/ARC-002_多基金观测台可复用接入方案_V3.4.0.md)
4. **分支设计：V3.2.0 共享视图重构**：[DES-001](02_design/DES-001_观测台V3.2.0_共享视图重构与数据对等设计方案.md)
5. **分支设计：V3.3.0–V3.4.0 数据建模补齐与统一架构**：[DES-002](02_design/DES-002_观测台V3.3.0-V3.4.0_数据建模全量补齐与统一架构设计方案.md)
6. **分支设计：V3.3.4 全基金实时刷新与定时调度（含口令）**：[DES-003](02_design/DES-003_多基金实时刷新与定时调度设计方案_V3.3.4.md)
7. **本轮完整实施/验收报告**：[RPT-001](05_reports/RPT-001_V3.3.0-V3.3.4实施报告_20270102.md)
8. **专项验收记录**：[RPT-002](05_reports/RPT-002_三基金经理研究与统一契约验收_20270102.md)
9. **发布前全局质检与发布清单**：[RPT-003](05_reports/RPT-003_发布前全局质检报告与发布清单_20270102.md)
10. **多基金模型/锁盒状态**：[MOD-003](03_model_data/MOD-003_多基金模型与2027锁盒状态说明_V3.3.4.md)
11. **数据质量与口径**：[DATA-001](03_model_data/DATA-001_三基金数据质量与口径说明_V3.3.4.md)
12. **文档治理/发布规范**：[OPS-001](04_operations/OPS-001_文档治理与发布规范.md)
13. **完整登记表（含归档映射）**：[DOCUMENT_REGISTER.md](DOCUMENT_REGISTER.md)

## 分类目录
- `01_architecture/` 架构与接入（ARC）
- `02_design/` 设计方案（DES）
- `03_model_data/` 模型、模型卡、数据口径（MOD / DATA）
- `04_operations/` 流程规范（OPS）
- `05_reports/` 实施与验收报告（RPT）
- `99_archive/legacy_v0_v2/` 单基金 V0.x–V2 历史
- `99_archive/superseded_v3/` 被取代的 V2.0.0–V3.1.0 方案与报告（含旧 ARC-002 V3.1.0）

## 发布与验证（V3.3.4 收尾基线）

```bash
cd fund_valuation_agent
PYTHONPATH=src python3 -m unittest discover -s tests -q   # 151 tests OK
node --check site/core/fv_core.js && node --check site/core/manager.js \
  && node --check site/app.js && node --check site/v3.js
PYTHONPATH=src python3 src/build_site.py                 # 778,541 chars (819,316 bytes / 800 KB)
python3 /tmp/regress_v34.py                              # 0 problems / 0 errors
```

说明：V3.3.2 历史回填与经理研究 MR1–MR7 已完成（539002 MR2/MR4/MR6 经核查不适用；002891 MR2 partial、MR6 未过门槛；012920 MR3 partial）；539002 公共样本 n=515 的 27 天官方 NAV 休市缺口按不可抗力如实披露，未伪造补齐。`DES-002` 仅为 V3.3.0–V3.4.0 分支设计，全项目总设计见 `DES-000`。
