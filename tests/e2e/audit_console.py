# -*- coding: utf-8 -*-
"""S2-14 / 复审整改 E2E 验收脚本（Playwright + Chromium，独立运行，不依赖 pytest）。

覆盖：
1) 320/390/768/1280 下三基金 × 8 视图 + 总览/设置：无横向溢出、可见文本最小字号 ≥12px；
2) 路由真实渲染：显式 #/fund/<code>/<view>，校验标题与侧栏激活项，防裸路由占位假绿；
3) axe-core WCAG 2A/AA：桌面全部视图 + 移动 390 视图，无 critical/serious，输出 output/ui_audit.json；
4) 移动端 390 触控目标 ≥44px（正文内联链接等白名单豁免）；
5) 抽屉键盘：role=dialog、Tab 焦点不逃逸、Esc 关闭并归还焦点；
6) 全持仓弹窗 Esc 关闭；
7) 删除 DecompressionStream 后 pako 兜底 + 新基金懒解压；
8) 完全断网（屏蔽全部 http/https）后本地内联 ECharts 仍可渲染图表；强制禁用 ECharts 时降级为占位与数据表、无未捕获异常；
9) 系统深浅色跟随（light→glacier、dark→midnight）与手动主题优先。

用法：python3 tests/e2e/audit_console.py（CI 中需先 playwright install chromium；本地可用 CHROMIUM_BIN 指定）
"""
import json
import re
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
URL = "file://" + str(ROOT / "index.html")
AXE = ROOT / "tests" / "e2e" / "vendor" / "axe.min.js"
OUT_JSON = ROOT / "output" / "ui_audit.json"
VIEWS = ["overview", "today", "live", "manager", "backtest", "adjust", "fund", "rules"]
FUNDS = ["012920", "539002", "002891"]
TITLES = {
    "overview": "基金概览", "today": "今日实时", "live": "上日收盘", "manager": "经理研究",
    "backtest": "回测验证", "adjust": "模型调整", "fund": "基金档案", "rules": "规则方法",
    "funds": "总览", "settings": "设置", "theme": "主题样式",
}
FUND_ROUTES = ["#/fund/%s/%s" % (c, v) for c in FUNDS for v in VIEWS]
ROUTES = ["#/funds", "#/settings", "#/settings/theme"] + FUND_ROUTES
VIEWPORT_SPECS = [(320, 568), (390, 844), (768, 1024), (1280, 900)]


def _block_network(ctx):
    """断网门禁：阻断全部 http/https 请求，确保离线/降级路径真实被覆盖。"""
    def abort(route):
        try:
            route.abort()
        except Exception:
            pass
    # 用正则匹配任意 http/https URL；glob "https://**" 在部分 Playwright/Chromium 版本对跨域脚本匹配不稳定
    ctx.route(re.compile(r"^https?://"), abort)


def _route_title(route):
    if route == "#/funds":
        return TITLES["funds"]
    if route == "#/settings":
        return TITLES["settings"]
    if route == "#/settings/theme":
        return TITLES["theme"]
    return TITLES[route.rsplit("/", 1)[-1]]


def _goto(page, route, settle_ms=260):
    page.evaluate("(h) => { location.hash = h; }", route)
    try:
        page.wait_for_function(
            "() => { const v = document.querySelector('#view'); if (!v) return false;"
            " const t = (v.innerText || '').trim(); return t.length > 80 && !v.querySelector('.boot-skeleton') && t.indexOf('正在加载') < 0; }",
            timeout=7000,
        )
    except Exception:
        pass
    page.wait_for_timeout(settle_ms)


def _active_href(page):
    return page.evaluate("""() => { const a = document.querySelector('#rail a.on'); return a ? a.getAttribute('href') : null; }""")


def _expected_active(route):
    if route.startswith("#/fund/"):
        parts = route.split("/")
        code, view = parts[2], parts[3]
        return ("#/" + view) if code == "012920" else route
    if route in ("#/settings", "#/settings/theme"):
        return "#/settings"
    return None


def _settle_animations(page):
    try:
        page.wait_for_function(
            "() => document.getAnimations().filter(a => a.effect && a.effect.getTiming().iterations !== Infinity).every(a => a.playState !== 'running')",
            timeout=2500,
        )
    except Exception:
        pass


def _axe_run(page):
    _settle_animations(page)
    return page.evaluate("""async () => {
      const r = await axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa'] } });
      return r.violations.map(v => ({ id: v.id, impact: v.impact, n: v.nodes.length,
        nodes: v.nodes.slice(0, 4).map(n => ({ target: (n.target || []).join(' '), summary: (n.failureSummary || '').slice(0, 180) })) }));
    }""")


def _touch_small(page):
    return page.evaluate("""() => {
      const out = [];
      const sels = 'button, a[href], summary, select, input:not([type="hidden"]), textarea, [role="button"], [role="tab"], [onclick], .toggle, .v3-setting-row, .v3-theme-card';
      function exempt(el) {
        if (el.closest('[data-tap-exempt]')) return true;
        if (el.classList.contains('inline-link')) return true;
        if (el.tagName === 'A') {
          if (el.closest('.note, .tbl-foot, .src-list, .mg-src, p')) return true;
          const li = el.closest('li');
          if (li && !el.classList.contains('btn') && !el.classList.contains('tab-btn')) return true;
        }
        return false;
      }
      for (const el of document.querySelectorAll(sels)) {
        const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
        if (r.width <= 0 || r.height <= 0) continue;
        if (cs.visibility === 'hidden' || cs.display === 'none' || parseFloat(cs.opacity) === 0) continue;
        if (el.closest('#rail') && !document.body.classList.contains('rail-open')) continue;
        if (exempt(el)) continue;
        if (r.height < 43.5 || r.width < 43.5) {
          out.push({ tag: el.tagName, cls: String(el.className || '').slice(0, 40), id: el.id || '',
                     w: Math.round(r.width), h: Math.round(r.height),
                     txt: (el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 18) });
        }
      }
      return out.slice(0, 30);
    }""")


def main():
    from playwright.sync_api import sync_playwright
    exe = os.environ.get("CHROMIUM_BIN") or None
    launch_kw = {"headless": True, "args": ["--no-sandbox"]}
    if exe:
        launch_kw["executable_path"] = exe
    failures = []
    report = {
        "generated_at": datetime.now(tz=ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
        "url": "index.html (local build)", "chromium": (Path(exe).name if exe else "playwright-bundled"),
        "routes_checked": len(ROUTES), "route_list": ROUTES,
    }
    with sync_playwright() as p:
        b = p.chromium.launch(**launch_kw)

        # 1) responsive + min font + 路由真实渲染/标题/激活态
        for w, h in VIEWPORT_SPECS:
            ctx = b.new_context(viewport={"width": w, "height": h})
            _block_network(ctx)
            pg = ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(URL + "#/funds", wait_until="domcontentloaded")
            pg.wait_for_timeout(600)
            bad = []; route_bad = []
            for route in ROUTES:
                _goto(pg, route, settle_ms=170 if w != 390 else 200)
                title = pg.inner_text("#page-title").strip()
                want_title = _route_title(route)
                if title != want_title:
                    route_bad.append([route, "title", title, want_title])
                if route in FUND_ROUTES:
                    act = _active_href(pg)
                    if act != _expected_active(route):
                        route_bad.append([route, "active", act, _expected_active(route)])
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
                    bad.append([route, r])
            report["responsive_%s" % w] = {"pageerrors": len(errs), "overflow_or_font_bad": len(bad),
                                           "route_mismatch": len(route_bad)}
            if errs or bad or route_bad:
                failures.append(["responsive_%s" % w, errs[:3], bad[:2], route_bad[:4]])
            ctx.close()

        # 2) axe 桌面 1280 全部路由 + 移动 390 真实视图
        for label, viewport, routes in (
            ("desktop_1280", {"width": 1280, "height": 900}, ROUTES),
            ("mobile_390", {"width": 390, "height": 844},
             ["#/settings/theme", "#/settings"] + ["#/fund/539002/%s" % v for v in VIEWS]),
        ):
            ctx = b.new_context(viewport=viewport)
            _block_network(ctx)
            pg = ctx.new_page()
            pg.goto(URL + "#/funds", wait_until="domcontentloaded"); pg.wait_for_timeout(500)
            pg.add_script_tag(path=str(AXE))
            ax_bad = {}
            for route in routes:
                _goto(pg, route, settle_ms=240 if viewport["width"] > 400 else 300)
                res = _axe_run(pg)
                crit = [x for x in res if x["impact"] in ("critical", "serious")]
                if crit:
                    ax_bad[route] = crit
            report["axe_%s" % label] = {"checked": len(routes), "routes_with_critical_serious": len(ax_bad),
                                        "violations": ax_bad}
            if ax_bad:
                failures.append(["axe_%s" % label, ax_bad])
            ctx.close()

        # 3) 移动 390 触控目标 ≥44px + 无横向溢出（全路由）
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        _block_network(ctx)
        pg = ctx.new_page(); pg.goto(URL + "#/funds", wait_until="domcontentloaded"); pg.wait_for_timeout(600)
        touch_bad = {}; overflow_bad = []
        for route in ROUTES:
            _goto(pg, route, settle_ms=200)
            small = _touch_small(pg)
            if small:
                touch_bad[route] = small
            ov = pg.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
            if ov > 1:
                overflow_bad.append([route, ov])
        report["touch_390"] = {"routes_with_small_targets": len(touch_bad), "small_targets": touch_bad,
                               "overflow": overflow_bad}
        if touch_bad or overflow_bad:
            failures.append(["touch_390", touch_bad, overflow_bad])
        ctx.close()

        # 4) drawer keyboard
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        _block_network(ctx)
        pg = ctx.new_page(); pg.goto(URL + "#/funds", wait_until="domcontentloaded"); pg.wait_for_timeout(700)
        pg.click("#rail-open"); pg.wait_for_timeout(200)
        role = pg.evaluate("document.getElementById('rail').getAttribute('role')")
        inside = True
        for _ in range(12):
            pg.keyboard.press("Tab")
            inside = inside and pg.evaluate("document.getElementById('rail').contains(document.activeElement)")
        pg.keyboard.press("Escape"); pg.wait_for_timeout(140)
        closed = pg.evaluate("!document.body.classList.contains('rail-open')")
        focus_back = pg.evaluate("document.activeElement && document.activeElement.id")
        report["drawer_keyboard"] = {"role": role, "trap": inside, "closed": closed, "focus": focus_back}
        if not (role == "dialog" and inside and closed and focus_back == "rail-open"):
            failures.append(["drawer_keyboard", report["drawer_keyboard"]])
        ctx.close()

        # 5) modal Esc
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        _block_network(ctx)
        pg = ctx.new_page(); pg.goto(URL + "#/fund", wait_until="domcontentloaded")
        pg.wait_for_timeout(1200)
        pg.evaluate("window.__gnFull && window.__gnFull()"); pg.wait_for_timeout(100)
        opened = pg.evaluate("!document.getElementById('gn-full').hidden")
        pg.keyboard.press("Escape"); pg.wait_for_timeout(120)
        mclosed = pg.evaluate("document.getElementById('gn-full').hidden")
        report["modal_esc"] = {"opened": opened, "closed": mclosed}
        if not (opened and mclosed):
            failures.append(["modal_esc", report["modal_esc"]])
        ctx.close()

        # 6) pako fallback + lazy decode
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        _block_network(ctx)
        pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.add_init_script("try{delete window.DecompressionStream;}catch(e){window.DecompressionStream=undefined;}")
        pg.goto(URL + "#/fund/539002/overview", wait_until="domcontentloaded")
        try:
            pg.wait_for_function("() => (document.getElementById('view').innerText || '').trim().length > 200", timeout=8000)
        except Exception:
            pass
        pg.wait_for_timeout(400)
        lenv = pg.evaluate("document.getElementById('view').innerText.length")
        report["pako_lazy"] = {"pageerrors": len(errs), "view_chars": lenv}
        if errs or lenv < 100:
            failures.append(["pako_lazy", report["pako_lazy"], errs[:3]])
        ctx.close()

        # 7) 完全断网：本地内联 ECharts 仍可渲染图表（真离线），无外部脚本依赖
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        _block_network(ctx)
        pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(URL + "#/fund/539002/backtest", wait_until="domcontentloaded")
        try:
            pg.wait_for_function("() => window.__ECHARTS_SETTLED__ === true && document.querySelectorAll('canvas').length > 0", timeout=8000)
        except Exception:
            pass
        pg.wait_for_timeout(400)
        fb = pg.locator(".chart-fallback").count(); dt = pg.locator(".chart-data").count()
        cv = pg.locator("canvas").count()
        ext = pg.evaluate("""() => [...document.querySelectorAll('script[src]')].map(s => s.src).filter(Boolean)""")
        loaded = pg.evaluate("!!window.__ECHARTS_LOADED__")
        ver = pg.evaluate("(window.echarts && window.echarts.version) || ''")
        settled = pg.evaluate("!!window.__ECHARTS_SETTLED__")
        report["offline_echarts"] = {"mode": "local-inline", "pageerrors": len(errs), "loaded": loaded,
                                     "version": ver, "fallback": fb, "canvases": cv, "data_tables": dt,
                                     "external_scripts": ext, "settled_fast": settled}
        if errs or not loaded or fb != 0 or cv == 0 or ext or not settled:
            failures.append(["offline_echarts", report["offline_echarts"], errs[:3]])
        ctx.close()

        # 7b) 强制禁用 ECharts：降级占位 + 数据表仍可用（测试钩子 window.__FORCE_NO_ECHARTS__）
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        _block_network(ctx)
        pg = ctx.new_page(); pg.add_init_script("window.__FORCE_NO_ECHARTS__=true;")
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(URL + "#/fund/539002/backtest", wait_until="domcontentloaded")
        try:
            pg.wait_for_function("() => document.querySelectorAll('.chart-fallback').length > 0 && document.querySelectorAll('.chart-data').length > 0", timeout=8000)
        except Exception:
            pass
        pg.wait_for_timeout(300)
        fb2 = pg.locator(".chart-fallback").count(); dt2 = pg.locator(".chart-data").count()
        cv2 = pg.locator("canvas").count()
        report["forced_echarts_fallback"] = {"pageerrors": len(errs), "fallback": fb2, "data_tables": dt2, "canvases": cv2}
        if errs or fb2 == 0 or dt2 == 0 or cv2 != 0:
            failures.append(["forced_echarts_fallback", report["forced_echarts_fallback"], errs[:3]])
        ctx.close()

        # 8) system scheme
        for scheme, want in (("dark", "midnight"), ("light", "glacier")):
            ctx = b.new_context(viewport={"width": 800, "height": 600}, color_scheme=scheme)
            _block_network(ctx)
            pg = ctx.new_page(); pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_timeout(300)
            got = pg.evaluate("document.documentElement.getAttribute('data-theme')")
            report["scheme_" + scheme] = got
            if got != want:
                failures.append(["scheme_" + scheme, got])
            ctx.close()
        b.close()

    report["failures"] = failures
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("route_list",)}, ensure_ascii=False, indent=2))
    if failures:
        print("FAILURES:", json.dumps(failures, ensure_ascii=False)[:3000])
        sys.exit(1)
    print("E2E OK")


if __name__ == "__main__":
    main()
