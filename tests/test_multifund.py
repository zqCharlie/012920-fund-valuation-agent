# -*- coding: utf-8 -*-
"""V3.0.0 多基金 1→N 架构测试：产品注册、正式模型/实时/EOD/台账、独立 lockbox 与观测台数据包。"""
import gzip
import hashlib
import json
import re
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fundcore.registry import get_registry  # noqa: E402
from fundcore.v3_console import build_all_payloads  # noqa: E402
import pandas as pd  # noqa: E402

VIEWS = ["overview", "today", "live", "backtest", "adjust", "fund", "rules", "manager"]


class MultiFundV3Test(unittest.TestCase):
    def test_registry_has_three_active_funds(self):
        reg = get_registry(root=ROOT)
        self.assertEqual(set(reg.codes()), {"012920", "539002", "002891"})
        self.assertEqual([c.code for c in reg.values()], ["012920", "539002", "002891"])
        for code in ("012920", "539002", "002891"):
            f = reg.get(code)
            self.assertEqual(f.spec["lifecycle"]["status"], "active")
            self.assertEqual(f.spec["lifecycle"].get("lockbox"), "armed")
            self.assertEqual(set(f.spec["ui"]["sections"]), set(VIEWS))
            self.assertTrue(f.data_dir.exists())
            self.assertEqual(f.data_dir, ROOT / "data" / "funds" / code)
            self.assertTrue(f.config_dir.exists())
        self.assertTrue((ROOT / "funds" / "012920" / "product.json").exists())

    def test_new_funds_have_formal_data_and_independent_lockbox(self):
        reg = get_registry(root=ROOT)
        for code in ("539002", "002891"):
            ctx = reg.get(code)
            for rel in ("nav.csv", "holdings_top10.csv", "holdings_full.csv", "quarterly_ref.json",
                        "disclosure_events.csv", "features.csv", "model_panel.csv", "lockbox.json"):
                self.assertTrue(ctx.path(rel).exists(), f"{code} missing {rel}")
            lock = json.loads((ctx.data_dir / "lockbox.json").read_text(encoding="utf-8"))
            self.assertEqual(lock["fund_code"], code)
            self.assertEqual(lock["status"], "armed")
            self.assertTrue(lock["start"] >= "2027-01-04")
            self.assertEqual(lock["frozen_params"]["W"], 20)
            self.assertEqual(lock["frozen_params"]["LAG"], 2)
            self.assertTrue(lock["frozen_params"]["factors"])
            # 独立模型指标/预测/实时/EOD/台账
            m = json.loads(ctx.out("gn_pk_metrics.json").read_text(encoding="utf-8"))
            self.assertEqual(m["fund_code"], code)
            self.assertGreater(m["metrics"]["main"]["n"], 300)
            self.assertIsNotNone(m["metrics"]["main"]["mae"])
            lp = json.loads(ctx.out("realtime", "live_now.json").read_text(encoding="utf-8"))
            self.assertIn("valuation_date", lp)
            self.assertIn("phase", lp)
            self.assertIn("g4_pct", lp["today_live"])
            self.assertIn("est_nav_g4", lp["today_live"])
            self.assertGreaterEqual(len(lp["today_live"].get("positions") or []), 10)
            self.assertGreaterEqual(len(ctx.out("realtime").glob("eod_*.json").__iter__().__length_hint__() if False else list(ctx.out("realtime").glob("eod_*.json"))), 1)
            led = pd.read_csv(ctx.out("predictions_ledger.csv"), dtype=str)
            ref = pd.read_csv(ROOT / "output/funds/012920/predictions_ledger.csv", nrows=1)
            self.assertEqual(list(led.columns), list(ref.columns) + ["record_kind", "evidence"])
            self.assertTrue((led["status"] == "backfilled").any())
            self.assertTrue((led["source"] == "live").any())
            # 不写入 012920 输出目录
            self.assertTrue(str(ctx.output_dir).endswith(f"output/funds/{code}"))

    def test_012920_lockbox_not_touched_by_v3_pipeline(self):
        p = ROOT / "data/funds/012920/lockbox.json"
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        self.assertTrue(h.startswith("0b93b2e76e38d497"), h)
        reg = get_registry(root=ROOT)
        self.assertEqual(reg.get("012920").spec["lifecycle"]["status"], "active")

    def test_v3_console_payload_has_eight_views_data(self):
        ps = build_all_payloads(root=ROOT)
        self.assertEqual(set(ps.keys()), {"539002", "002891"})
        for code, p in ps.items():
            self.assertEqual(p["code"], code)
            self.assertEqual(p["schema_version"], 3)
            self.assertIn("summary", p)
            self.assertIn("metrics", p)
            self.assertIn("holdings", p)
            self.assertIn("rt", p)
            self.assertIn("rules", p)
            self.assertIn("ledger", p)
            self.assertGreaterEqual(len(p["panel"]["dates"]), 300)
            self.assertGreaterEqual(len(p["holdings"]["top10"]), 10)
            self.assertGreaterEqual(len(p["holdings"]["country"]), 2)
            self.assertTrue(p["rules"]["method_steps"])
            self.assertTrue(p["holdings"]["full_summary"])
            self.assertTrue(p["rt"]["today_live"].get("positions"))


    def test_v3_selfcheck_gaps_closed(self):
        """本轮自检修复项回归：m1 验证、持仓全量/名称、经理档案、指数映射与同构外壳。"""
        from realtime_quotes import sina_symbol_for_key
        self.assertEqual(sina_symbol_for_key("IDX:000300"), "sh000300")
        self.assertEqual(sina_symbol_for_key("IDX:000688"), "sh000688")
        ps = build_all_payloads(root=ROOT)
        for code, p in ps.items():
            val = p["metrics"]["validation"]
            self.assertIn("m1", val)
            self.assertGreater(val["m1"]["n"], 0)
            self.assertIsNotNone(val["m1"]["mae"])
            h = p["holdings"]
            self.assertIn("snapshot_kind", h)
            self.assertTrue(h.get("last_full") and h["last_full"].get("report_date"))
            self.assertGreaterEqual(h["portfolio_total"], len(h["portfolio"]))
            self.assertTrue(all(x.get("name") and x["name"] != "-" for x in h["portfolio"]))
            self.assertFalse(any(re.search(r"[\u4e00-\u9fff]\s+[\u4e00-\u9fff]", x["name"]) for x in h["portfolio"]))
            self.assertTrue(p["managers"])
            for m in p["managers"]:
                self.assertTrue(m.get("bio"), f"{code} manager missing bio: {m.get('name')}")
                self.assertTrue(str(m.get("source_url", "")).startswith("https://fund.eastmoney.com/manager/"))
            tl = p["rt"]["today_live"]
            self.assertTrue(tl.get("quality", {}).get("note")); self.assertIn("quality_note", p["summary"].get("live", {}))
            self.assertTrue(all(x.get("name") and x["name"] != "-" for x in (tl.get("positions") or [])))
        self.assertEqual(ps["002891"]["holdings"]["portfolio_total"], 29)
        self.assertGreater(len(ps["002891"]["holdings"]["portfolio"]), 0)
        html = (ROOT / "valuation-console.html").read_text(encoding="utf-8")
        for token in ("v3-rail-collapsed", "v3-switch-wrap", "v3-main", "v3-foot", "v3-sw-btn", "v3-empty", "fund-switch"):
            self.assertIn(token, html)

    def test_settings_theme_gallery_and_sidebar_nav(self):
        """V3.1 单壳：设置页、主题画廊、侧栏导航与统一动效。"""
        html = (ROOT / "valuation-console.html").read_text(encoding="utf-8")
        js = (ROOT / "site" / "v3.js").read_text(encoding="utf-8")
        css = (ROOT / "site" / "v3.css").read_text(encoding="utf-8")
        self.assertNotIn('<span class="nav-label">跨基金</span>', js)
        self.assertNotIn("侧栏“跨基金”", html)
        for token in ("#/settings", "settings-theme", "fund_console_theme", "fund_console_theme",
                      "v3-settings-wrap", "v3-theme-grid", "v3-theme-card", "v3-tp-line",
                      "松林台账", "极夜霓虹", "冰川蓝", "暖砂赤陶", "极光紫晶", "曜石液态", "瑞士网格",
                      "--chart-tooltip-bg", "--rail-bg-image", "--chart-grid", "--primary-bg"):
            self.assertTrue(token in html or token in js or token in css, token)
        # 单壳源码：设置页保留完整基金导航（总览 + 当前基金 8 视图 + 设置），不再只剩两项
        for token in ("function viewSettings()", "function viewThemeSettings()", "function bindThemeSettings(scope)",
                      "function navHtml(code, active, settingsActive, homeActive)", "settingsGroupHtml(!!settingsActive)",
                      "navHtml(ctx, '', false, true)", "navHtml('012920', '', true, false)",
                      "function setRailOpen(open)", "document.body.classList.contains('v3-home-mode')",
                      "lastFundCode", "fundHref(code, view)", "var VIEWS = [", "var NAV_GROUPS = [",
                      "v3-nav-multi", "iconSvg('all')", "iconSvg('settings')"):
            self.assertIn(token, js, token)
        # 七套主题与预览
        for tid in ("forest", "midnight", "glacier", "ember", "aurora", "obsidian", "swiss"):
            self.assertIn('html[data-theme="%s"]' % tid, html)
        for token in (".v3-tp-obsidian", ".v3-tp-swiss", ".v3-tp-midnight", ".v3-tp-glacier",
                      ".v3-tp-ember", ".v3-tp-aurora"):
            self.assertIn(token, css, token)
        for token in ("backdrop-filter", "perspective(1000px)", "玻璃拟态", "黏土 3D",
                      "液态玻璃", "新粗野主义"):
            self.assertTrue(token in html or token in js or token in css, token)
        # 侧栏宽度/折叠/玻璃与主题材质
        for token in (".rail { inset: 0 auto 0 0; width: 204px;", "width: 64px;",
                      "min(216px, calc(100vw - 92px))", "body.v3-rail-collapsed .v3-app .rail",
                      "body.v3-rail-collapsed .v3-app .main { margin-left: 64px; width: calc(100% - 64px); }",
                      "body.v3-home-mode .v3-app .rail", "body.v3-home-mode .v3-app .main { margin-left: 0; width: 100%; }"):
            self.assertTrue(token in css or token in (ROOT / "site" / "styles.css").read_text(encoding="utf-8"), token)
        # 总览与基金概览使用不同图标；规则菜单统一四字「规则方法」
        self.assertIn("iconSvg('all')", js)
        self.assertIn("all: '<rect", js)
        self.assertNotIn("规则说明", html)
        self.assertNotIn("规则说明", js)
        self.assertNotIn("规则与方法", js)
        self.assertIn("规则方法", html)
        for gone_txt in ("调整观测台的视觉风格与使用偏好", "更多设置项将在后续逐步加入",
                         "点击任意主题即可立即应用", "调整界面配色与视觉风格，共 "):
            self.assertNotIn(gone_txt, js)
        # 全局统一动效系统
        for token in ("--motion-fast", "--motion-base", "--motion-slow", "--motion-page", "--motion-drawer",
                      "--ease-move", "--ease-out", "--ease-drawer", "v3ViewIn", "v3MenuIn",
                      ".v3-view.view-enter, #view.view-enter", "prefers-reduced-motion"):
            self.assertIn(token, css, token)
        self.assertIn("function playViewEnter(el)", js)
        self.assertIn("if (routeChanged) playViewEnter(viewEl);", (ROOT / "site" / "app.js").read_text(encoding="utf-8"))

    def test_multifund_overview_manifest_and_dynamic_titles(self):
        """V3.1 单壳多基金总览：动态标题/描述、首页主推口径与 manifest 对比字段。"""
        html = (ROOT / "valuation-console.html").read_text(encoding="utf-8")
        self.assertIn("<title>基金估值观测台</title>", html)
        self.assertNotIn("<title>012920 估值观测台</title>", html)
        self.assertNotIn("多基金估值观测台", html)
        self.assertNotIn("原观测台", html)
        self.assertNotIn("多基金总览", html)
        self.assertIn("body.v3-home-mode .v3-app .rail", html)
        js = (ROOT / "site" / "v3.js").read_text(encoding="utf-8")
        self.assertIn("var h = location.hash || '#/funds';", js)
        self.assertIn("h === '#/' || h === '#/funds'", js)
        self.assertRegex(html, r'location\.hash\|\|"#/funds"')
        css = (ROOT / "site" / "v3.css").read_text(encoding="utf-8")
        self.assertIn(".v3-sw-btn .fs-code { display: none; }", css)
        self.assertIn('property="og:title"', html)
        self.assertIn('name="apple-mobile-web-app-title"', html)
        for token in ("setSiteMeta", "setFundMeta"):
            self.assertIn(token, js, token)
        for token in ("切换基金", "v3-home-mode", "v3-guide-card", "全样本 MAE", "实时覆盖", "收盘估值", "实时估值", "快照", "冻结", "v3-fund-official", "基金概览", "质量需关注", "质量良好"):
            self.assertIn(token, html)
        m = re.search(r"window\.__V3_MANIFEST__=(\[.*?\]);</script>", html, re.S)
        self.assertTrue(m, "manifest script not found")
        by = {x["code"]: x for x in json.loads(m.group(1))}
        self.assertEqual(set(by), {"012920", "539002", "002891"})
        for code, f in by.items():
            self.assertTrue(f.get("alias"), code)
            self.assertTrue(f.get("champion"), code)
            self.assertIsNotNone(f.get("live_main_pct"), code)
            self.assertIsNotNone(f.get("live_est_nav_main"), code)
            self.assertIsNotNone(f.get("mae"), code)
            self.assertIsNotNone(f.get("mae_n"), code)
            self.assertIsNotNone(f.get("validation_mae"), code)
            self.assertIsNotNone(f.get("usable_pct"), code)
            self.assertTrue(f.get("live_phase_label"), code)
            self.assertTrue(f.get("data_status"), code)
            self.assertTrue(f.get("live_snapshot_at"), code)
            self.assertIsNotNone(f.get("eod_main_pct"), code)
            self.assertIsNotNone(f.get("eod_est_nav_main"), code)
            self.assertTrue(f.get("eod_valuation_date"), code)
            self.assertTrue(f.get("eod_frozen_at"), code)
            self.assertTrue(f.get("lockbox_start"), code)
            self.assertNotIn("tag", f, code)
        # 539002 主推 M2；002891 主推 G4；012920 主推 G4 且 2027 lockbox 起始不变
        self.assertEqual(by["539002"]["champion"], "M2")
        self.assertAlmostEqual(by["539002"]["live_main_pct"], -0.0878, places=4)
        self.assertAlmostEqual(by["539002"]["live_est_nav_main"], 1.7138, places=4)
        self.assertGreater(by["539002"]["proxy_pct"], 20)
        self.assertAlmostEqual(by["539002"]["mae"], 0.731, places=3)  # V3.3.2 历史回填后重算基线（原 0.715）
        self.assertEqual(by["002891"]["champion"], "G4")
        self.assertAlmostEqual(by["002891"]["mae"], 0.670, places=3)  # V3.3.2 历史回填后重算基线（原 0.582）
        self.assertEqual(by["012920"]["alias"], "易方达全球成长精选")
        self.assertEqual(by["012920"]["champion"], "G4")
        self.assertEqual(by["012920"]["lockbox_start"], "2027-01-01")
        self.assertGreater(by["012920"]["proxy_pct"], 0)
        self.assertLess(by["012920"]["usable_pct"], 95)
        # 收盘估值（EOD）与实时快照时间均进入总览数据
        self.assertAlmostEqual(by["539002"]["eod_main_pct"], -0.6359, places=4)
        self.assertAlmostEqual(by["539002"]["eod_est_nav_main"], 1.7160, places=4)
        self.assertEqual(by["539002"]["eod_valuation_date"], "2026-12-31")
        live539 = json.loads((ROOT / "output" / "funds" / "539002" / "realtime" / "live_now.json").read_text(encoding="utf-8"))
        self.assertEqual(by["539002"]["live_snapshot_at"], live539["generated_at"])
        self.assertTrue(by["539002"]["eod_frozen_at"].startswith("2027-01-01T22:18"))
        self.assertAlmostEqual(by["012920"]["eod_main_pct"], -0.398, places=4)
        self.assertAlmostEqual(by["012920"]["eod_est_nav_main"], 3.1660, places=4)
        self.assertEqual(by["012920"]["eod_valuation_date"], "2026-12-31")
        live0 = json.loads((ROOT / "output" / "realtime" / "live_now.json").read_text(encoding="utf-8"))
        self.assertEqual(by["012920"]["live_snapshot_at"], live0["generated_at"])
        # 新基金与 012920 复用同一外壳：源码存在单壳入口与 8 视图
        self.assertIn("label: '基金概览'", js)
        self.assertIn("label: '规则方法'", js)
        self.assertIn("window.__V3_GZ__", html)

    def test_site_html_embeds_v3_multifund_console(self):
        """V3.1 单壳产物：体积合规、三基金同壳与八视图、嵌入数据包。"""
        html = (ROOT / "valuation-console.html").read_text(encoding="utf-8")
        gz = len(gzip.compress(html.encode("utf-8"), compresslevel=9))
        rep = json.loads((ROOT / "output" / "build_report.json").read_text(encoding="utf-8"))
        budget = (rep.get("budget") or {}).get("html_gzip_bytes_max") or 425000
        self.assertLessEqual(gz, budget, f"HTML gzip {gz} 超出 {budget} 传输预算")
        self.assertIn("window.__V3_MANIFEST__=", html)
        self.assertIn("window.__V3_GZ__=", html)
        self.assertIn("v3-app", html)
        self.assertIn("fund-switch", html)
        self.assertNotIn("v3-mode", html)
        for code in ("012920", "539002", "002891"):
            self.assertIn(code, html)
        for label in ("总览", "今日实时", "上日收盘", "回测验证", "模型调整", "基金档案", "规则方法", "经理研究"):
            self.assertIn(label, html)
        self.assertNotIn("window.__MULTIFUND__=", html)
        self.assertIn("window.__runConsole", html)
        self.assertIn("window.__DATA_GZ__", html)
        # 新基金数据包走 console_adapter schema（含 attr 归因与 coef），不再走旧简化模板
        self.assertIn("console-v3.1", __import__("gzip").decompress(__import__("base64").b64decode(
            re.search(r"window\.__V3_GZ__=(\{.*?\});", html, re.S).group(1).split('"539002":"')[1].split('"')[0])).decode("utf-8")[:200])

    def test_v32_shared_live_manager_and_mobile_guide(self):
        """V3.2：上日收盘/经理研究共用同一渲染器；总览说明手机端单列；台账带 record_kind。"""
        app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
        v3css = (ROOT / "site" / "v3.css").read_text(encoding="utf-8")
        self.assertIn("function renderLiveConsole(vm)", app)
        self.assertIn("function buildLiveVMGeneric()", app)
        self.assertIn("function buildLiveVM012920()", app)
        self.assertIn("function renderManagerConsole(panels)", app)
        self.assertIn("var MGR_TABS = ['产品与风格', '同门对比', '香港产品', '投资主题', '研究底稿'];", app)
        self.assertIn("function managerPanelsGeneric()", app)
        self.assertIn("function managerPanels012920()", app)
        # 新基金上日收盘默认使用 prev_close 冻结块 + ledger 回放
        self.assertIn("var pc = rt.prev_close || {};", app)
        self.assertIn("record_kind", (ROOT / "src" / "fundcore" / "console_adapter.py").read_text(encoding="utf-8"))
        # 手机端使用说明单列 + 等高卡片
        self.assertIn(".v3-guide-grid { grid-template-columns: 1fr; gap: 10px; }", v3css)
        self.assertIn("align-items: stretch", v3css)
        from fundcore.console_adapter import build_all_console_data
        payloads = build_all_console_data()
        for code in ("539002", "002891"):
            rows = payloads[code]["live"]["ledger"]
            self.assertTrue(rows)
            self.assertTrue(all(r.get("record_kind") in ("live_freeze", "replay", "official_backfill") for r in rows))
            self.assertEqual(payloads[code]["rt"]["prev_close"]["valuation_date"], "2026-12-31")


if __name__ == "__main__":
    unittest.main()
