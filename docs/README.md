# 多基金估值观测台（012920 / 539002 / 002891）文档入口

> 文档治理：S3-06 起**全库仅保留 12 篇 Markdown**（`find docs -name "*.md" | wc -l` = 12）。
> 历史设计与报告已合并保留：`05_reports/CHANGELOG.md`、`99_archive/ARCHIVE.md`。
> 现行验收与已知问题：`05_reports/RPT-004`、`05_reports/RPT-005`。

## 推荐阅读顺序

1. **全项目总设计（总纲）**：[DES-000 多基金估值观测台总体设计方案 V3.3.4](02_design/DES-000_多基金估值观测台总体设计方案_V3.3.4.md)
2. **现行架构 / 接入 / 运行**：[ARC-001 架构、接入与运行说明 V3.3.4](01_architecture/ARC-001_多基金估值观测台架构与接入运行说明_V3.3.4.md)
3. **模型与锁盒档案**：[MOD-001 012920 模型与多基金锁盒状态 V3.3.4](03_model_data/MOD-001_012920估值模型与锁盒档案_V3.3.4.md)
4. **前瞻评估协议**：[MOD-002 前瞻评估协议](03_model_data/MOD-002_前瞻评估协议.md)
5. **数据质量与口径**：[DATA-001 三基金数据质量与口径说明 V3.3.4](03_model_data/DATA-001_三基金数据质量与口径说明_V3.3.4.md)
6. **运维 / 文档治理 / 发布**：[OPS-001](04_operations/OPS-001_文档治理与发布规范.md)
7. **现行验收报告**：[RPT-004 诊断整改逐条核对](05_reports/RPT-004_诊断与整改任务书逐条核对与验收报告_20270102.md)、[RPT-005 S3 工程治理验收](05_reports/RPT-005_S3工程治理整改验收报告_20270102.md)
8. **历史报告合并**：[CHANGELOG.md](05_reports/CHANGELOG.md)（RPT-001/002/003 原文 + 已知问题清单）
9. **历史设计与旧版归档**：[ARCHIVE.md](99_archive/ARCHIVE.md)（DES-001/002/003 + 99_archive 全部原文）
10. **文档登记表**：[DOCUMENT_REGISTER.md](DOCUMENT_REGISTER.md)

## 快速验证

```bash
# 1) 单测（当前 200 tests）
PYTHONPATH=src python3 -m unittest discover -s tests -q
# 2) 前端模块打包 + 站点构建（自动调用 src/bundle_site_js.py，内联单文件）
PYTHONPATH=src python3 src/build_site.py
# 3) E2E / axe
python3 tests/e2e/audit_console.py
# 4) 数据资产校验/恢复（新 clone 如缺少大文件）
python3 scripts/hydrate_data.py --check
python3 scripts/hydrate_data.py --source /path/to/full/data
# 5) 刷新入口（产生 output/logs/run_<run_id>.log）
PYTHONPATH=src python3 src/refresh_all_realtime.py --once
```

## 现行口径要点

- 012920 模型、2027 lockbox、predictions_ledger 与实时快照结构保持锁定；新基金复用统一观测台外壳与 8 视图。
- 评估口径：selection `2024-04-01→2025-12-31`、reporting `2026-01-01→2026-12-30`，两窗口硬断言无交集。
- 已知限制：见 `RPT-004` §6 与 `CHANGELOG.md` §0，不在本文粉饰。
