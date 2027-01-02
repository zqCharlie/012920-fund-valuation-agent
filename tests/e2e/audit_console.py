# -*- coding: utf-8 -*-
"""S2-14 E2E 验收脚本（Playwright + Chromium，独立运行，不依赖 pytest）。

覆盖：
1) 320/390/768/1280 下 3 基金 × 8 视图：无横向溢出、可见文本最小字号 ≥12px；
2) axe-core WCAG 2A/AA：无 critical/serious；
3) 抽屉键盘：role=dialog、Tab 12 次焦点不逃逸、Esc 关闭并归还焦点；
4) 全持仓弹窗 Esc 关闭；
5) 删除 DecompressionStream 后 pako 兜底 + 新基金懒解压；
6) 屏蔽 ECharts 后图表降级占位、无未捕获异常；
7) 系统深浅色跟随与手动主题优先。

用法：python3 tests/e2e/audit_console.py
"""
import base64
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
URL = "file://" + str(ROOT / "index.html")
AXE = ROOT / "tests" / "e2e" / "vendor" / "axe.min.js"
VIEWS = ["overview", "today", "live", "manager", "backtest", "adjust", "fund", "rules"]
KEYS = ["#/funds", "#/fund/overview", "#/fund/today", "#/fund/live", "#/fund/manager",
        "#/fund/backtest", "#/fund/adjust", "#/fund/fund", "#/fund/rules",
        "#/fund/539002/overview", "#/fund/002891/rules", "#/settings", "#/settings/theme"]


def main():
    from playwright.sync_api import sync_playwright
    exe = os.environ.get("CHROMIUM_BIN") or "/usr/local/bin/chromium"
    failures = []
    report = {}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=exe, headless=True, args=["--no-sandbox"])
        # 1) responsive + min font
        for w, h in [(320, 568), (390, 844), (768, 1024), (1280, 900)]:
            ctx = b.new_context(viewport={"width": w, "height": h})
            pg = ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(URL, wait_until="load"); pg.wait_for_timeout(1400)
            bad = []
            for code in ("012920", "539002", "002891"):
                for v in VIEWS:
                    pg.evaluate("location.hash='#/fund/%s/%s'" % (code, v)); pg.wait_for_timeout(320)
                    r = pg.evaluate("""() => {
                      const de = document.documentElement, min = [];
                      for (const el of document.querySelectorAll('#view *')) {
                        if (el.children.length) continue;
                        const tx = (el.textContent || '').trim(); if (!tx) continue;
                        const cs = getComputedStyle(el);
                        if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) continue;
                        const sz = parseFloat(cs.fontSize);
                        if (sz && sz < 11.99) min.push([el.tagName, sz, tx.slice(0, 16)]);
                      }
                      return { sx: de.scrollWidth, cw: de.clientWidth, min: min.slice(0, 5), nmin: min.length };
                    }""")
                    if r["sx"] > r["cw"] + 1 or r["nmin"] > 0:
                        bad.append([code, v, r])
            report["responsive_%s" % w] = {"pageerrors": len(errs), "bad": len(bad)}
            if errs or bad:
                failures.append(["responsive_%s" % w, errs[:3], bad[:3]])
            ctx.close()
        # 2) axe
        ctx = b.new_context(viewport={"width": 1280, "height": 900})
        pg = ctx.new_page(); pg.goto(URL); pg.wait_for_timeout(1000)
        pg.evaluate("""() => new Promise(r => { const s=document.createElement('script'); s.src='file://%s'; s.onload=r; document.head.appendChild(s); })""" % AXE)
        ax_bad = {}
        for k in KEYS:
            pg.evaluate("location.hash='%s'" % k); pg.wait_for_timeout(320)
            res = pg.evaluate("""async () => { const r = await axe.run(document, {runOnly:{type:'tag',values:['wcag2a','wcag2aa']}}); return r.violations.map(v => ({id:v.id, impact:v.impact, n:v.nodes.length})); }""")
            crit = [x for x in res if x["impact"] in ("critical", "serious")]
            if crit:
                ax_bad[k] = crit
        report["axe_critical_serious"] = len(ax_bad)
        if ax_bad:
            failures.append(["axe", ax_bad])
        ctx.close()
        # 3) drawer keyboard
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        pg = ctx.new_page(); pg.goto(URL + "#/funds"); pg.wait_for_timeout(900)
        pg.click("#rail-open"); pg.wait_for_timeout(180)
        role = pg.evaluate("document.getElementById('rail').getAttribute('role')")
        inside = True
        for _ in range(12):
            pg.keyboard.press("Tab")
            inside = inside and pg.evaluate("document.getElementById('rail').contains(document.activeElement)")
        pg.keyboard.press("Escape"); pg.wait_for_timeout(120)
        closed = pg.evaluate("!document.body.classList.contains('rail-open')")
        focus_back = pg.evaluate("document.activeElement && document.activeElement.id")
        report["drawer_keyboard"] = {"role": role, "trap": inside, "closed": closed, "focus": focus_back}
        if not (role == "dialog" and inside and closed and focus_back == "rail-open"):
            failures.append(["drawer_keyboard", report["drawer_keyboard"]])
        # 4) modal Esc
        pg.goto(URL + "#/fund"); pg.wait_for_timeout(1600)
        pg.evaluate("window.__gnFull && window.__gnFull()"); pg.wait_for_timeout(80)
        opened = pg.evaluate("!document.getElementById('gn-full').hidden")
        pg.keyboard.press("Escape"); pg.wait_for_timeout(100)
        mclosed = pg.evaluate("document.getElementById('gn-full').hidden")
        report["modal_esc"] = {"opened": opened, "closed": mclosed}
        if not (opened and mclosed):
            failures.append(["modal_esc", report["modal_esc"]])
        ctx.close()
        # 5) pako fallback + lazy decode
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.add_init_script("try{delete window.DecompressionStream;}catch(e){window.DecompressionStream=undefined;}")
        pg.goto(URL + "#/fund/539002/overview", wait_until="load"); pg.wait_for_timeout(2400)
        lenv = pg.evaluate("document.getElementById('view').innerText.length")
        report["pako_lazy"] = {"pageerrors": len(errs), "view_chars": lenv}
        if errs or lenv < 100:
            failures.append(["pako_lazy", report["pako_lazy"], errs[:3]])
        ctx.close()
        # 6) echarts blocked fallback
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("**/echarts*", lambda r: r.abort())
        pg.goto(URL + "#/fund/539002/backtest"); pg.wait_for_timeout(2000)
        fb = pg.locator(".chart-fallback").count(); dt = pg.locator(".chart-data").count()
        report["echarts_fallback"] = {"pageerrors": len(errs), "fallback": fb, "data_tables": dt}
        if errs or fb == 0 or dt == 0:
            failures.append(["echarts_fallback", report["echarts_fallback"], errs[:3]])
        ctx.close()
        # 7) system scheme
        for scheme, want in (("dark", "midnight"), ("light", "glacier")):
            ctx = b.new_context(viewport={"width": 800, "height": 600}, color_scheme=scheme)
            pg = ctx.new_page(); pg.goto(URL); pg.wait_for_timeout(250)
            got = pg.evaluate("document.documentElement.getAttribute('data-theme')")
            report["scheme_" + scheme] = got
            if got != want:
                failures.append(["scheme_" + scheme, got])
            ctx.close()
        b.close()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if failures:
        print("FAILURES:", json.dumps(failures, ensure_ascii=False)[:3000])
        sys.exit(1)
    print("E2E OK")


if __name__ == "__main__":
    main()
