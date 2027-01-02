# NOTICE / 第三方内容说明

本项目代码以 Apache License 2.0 发布（见 `LICENSE`）。以下第三方内容仅用于公开信息研究与页面展示，不随代码许可证改变其原始权利归属：

- **公募基金定期报告**：`data/funds/*/knowledge/reports/`、`report_text/` 中的 PDF/文本来源于基金管理人依法公开披露的定期报告。版权归原基金管理人所有，本项目仅作研究引注与信息抽取；引用时保留 `source_pdf`、公告/发布日期与页码。若需再分发，请自行核对原报告的使用条款或改用“仅保留元数据 + 简短摘录”。
- **行情、指数、汇率、交易日历与基金净值**：来自公开市场数据与基金管理人披露页面；交易日历元数据保留 NYSE / HKEX 等公告编号与链接（见 `trade_calendar_*_meta.json`）。本项目不保证第三方数据的完整性、及时性与准确性，不构成投资建议。
- **证券主数据**：基于公开披露与项目内规则清洗整理（`security_master.csv`），仅用于同一基金持仓映射与展示。
- **ECharts**：页面图表使用 ECharts 5.6.0（Apache-2.0）按实际使用模块 tree-shaking 后的本地精简构建（`site/vendor/echarts.custom.min.js`，由 `scripts/build_echarts.mjs` 生成并内联），不再请求 CDN；极端加载失败时展示数据表/空态而不是静默失败。
- **Python 依赖**：pandas、numpy、scipy、scikit-learn 等按其各自许可证使用（直接依赖见 `requirements.txt`，可复现安装版本与哈希见 `requirements.lock` / `requirements-e2e.lock`）。
- **字体**：页面使用系统字体栈，不再加载第三方字体 CDN。

数据与模型输出是统计估算，**不是官方净值，不构成投资建议**。发现数据口径或权利问题请通过仓库 Issue 反馈。
