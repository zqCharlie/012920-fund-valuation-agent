# -*- coding: utf-8 -*-
"""
build_site.py — 把 site/template.html + styles.css + app.js + site_data.json + 实时快照
组装成单文件站点 012920-valuation-console.html（全部内联，可离线打开）。

- site_data.json 经 gzip + base64 内嵌，浏览器用 DecompressionStream 解压后再启动原应用
  （把约 48 万字符的历史数据压到约 16.6 万字符，给内嵌「今日实时」标签腾出空间）。
- output/realtime/live_now.json 裁剪后内嵌为 window.__RT__，作为今日实时标签的离线快照；
  用本地 realtime_server.py --port 8765 打开 /console 时可连接 /api/live_now 自动刷新。

用法：python src/build_site.py
"""
import base64
import gzip
import hashlib
import json
import math
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
import sys
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
SITE = ROOT / "site"
OUT = ROOT / "012920-valuation-console.html"
RT_JSON = ROOT / "output" / "realtime" / "live_now.json"
SITE_HASH = ROOT / "output" / "site_hash.txt"
EMBEDDED_RT = ROOT / "output" / "realtime" / "embedded_rt_time.json"
MAX_CHARS = 665600
BJ = ZoneInfo("Asia/Shanghai")
_VOLATILE_KEYS = {"generated_at", "last_checked_at", "first_checked_at", "fetched_at",
                  "mtime", "retries", "gen", "fetched", "as_of"}


def _strip_volatile(obj, path=()):
    """语义哈希：去掉纯时间/重试计数等易变字段，保留业务内容。"""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in _VOLATILE_KEYS:
                continue
            if path == ("meta",) and k == "snapshot":
                continue
            out[k] = _strip_volatile(v, path + (k,))
        return out
    if isinstance(obj, list):
        return [_strip_volatile(v, path) for v in obj]
    return obj


def compute_site_hash(data_obj, rt, extra=None) -> str:
    """对 site_data（去时间戳）、内嵌 RT（去 gen/fetched/curve 时间点）与多基金包做语义哈希。"""
    rt_sem = dict(rt or {})
    rt_sem.pop("gen", None)
    if isinstance(rt_sem.get("q"), dict):
        rt_sem["q"] = {k: v for k, v in rt_sem["q"].items() if k != "fetched"}
    rt_sem.pop("curve", None)
    payload = {"site": _strip_volatile(data_obj), "rt": _strip_volatile(rt_sem)}
    if extra is not None:
        payload["multi"] = _strip_volatile(extra)
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _clean(o):
    """JSON.parse 不认 NaN/Infinity：统一转 null（页面用 has() 判空，NaN 与 null 等价）。"""
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    return o


def _safe_json(obj) -> str:
    s = json.dumps(_clean(obj), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return s.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def build_rt_data():
    """把 live_now.json 裁剪成原观测台「今日实时」标签所需的最小 V0.8.0 快照。"""
    if not RT_JSON.exists():
        return {}
    d = json.loads(RT_JSON.read_text(encoding="utf-8"))

    def tp(x):
        return {k: x.get(k) for k in (
            "key", "code", "name", "market", "effective_market", "w0_pct",
            "ret_cny_pct", "today_ret_pct", "local_ret_pct", "contrib_pct",
            "quality", "proxy", "market_status", "closed_zero", "price_basis",
        )}

    def blk(b, full=False):
        if not isinstance(b, dict):
            return {}
        r = {
            "vd": b.get("valuation_date"), "td": b.get("target_date"), "rd": b.get("ref_date"),
            "wd": b.get("window_days"), "calc": b.get("calc_basis"), "carry": b.get("carry_from"),
            "as_of": b.get("as_of"), "mode": b.get("mode"),
            "phase": b.get("phase"), "phl": b.get("phase_label"), "live": b.get("is_live"),
            "detail": b.get("phase_detail"), "active": b.get("active_markets"),
            "anchor": b.get("anchor"), "snap": b.get("snapshot"),
            "wc": b.get("weights_covered_pct"), "we": b.get("weights_effective_pct"),
            "g3": b.get("g3_pct"), "g4": b.get("g4_pct"), "g5": b.get("g5_pct"),
            "nav3": b.get("est_nav_g3"), "nav4": b.get("est_nav_g4"), "nav5": b.get("est_nav_g5"),
            "fee": b.get("fee_pct"), "fe": b.get("fee_days"), "fr": b.get("factor_returns_pct"),
            "fd": b.get("factor_detail"),
            "coef": b.get("g4_coef"), "contrib": b.get("g4_contrib_pct"), "closure": b.get("g4_closure_pct"),
            "tw": b.get("train_window"), "fxm": b.get("fx_meta"), "comps": b.get("comps_pct"),
            "quality": b.get("quality"), "note": b.get("note"), "official": b.get("official"),
            "day": b.get("day_delta"), "bym": b.get("by_market"), "bridge": b.get("by_market_bridge"),
            "tm": b.get("target_meta"),
        }
        if full:
            r["top"] = [tp(x) for x in (b.get("top_contrib") or [])[:10]]
            r["pos"] = [tp(x) for x in (b.get("positions") or [])]
        return r

    qs = d.get("quote_summary") or {}
    c = d.get("curve_24h") or {}
    pts = []
    for p in (c.get("points") or []):
        if isinstance(p, dict):
            pts.append([p.get("t"), p.get("g3"), p.get("g4"), p.get("g5")])
    return {
        "gen": d.get("generated_at"), "today": d.get("today"), "vd": d.get("valuation_date"),
        "td": d.get("target_date"), "rd": d.get("ref_date"),
        "phase": d.get("phase"),
        "phl": d.get("phase_label"), "live": d.get("is_live"), "detail": d.get("phase_detail"),
        "cal_stale": d.get("calendar_stale"),
        "is_off": d.get("is_official_nav_day"), "open_day": d.get("open_day"),
        "since": d.get("sessions_since_ref"), "active": d.get("active_markets"),
        "ext": bool(d.get("us_ext_post")),
        "cal": d.get("calendar"),
        "sessions": {"a": qs.get("a_session"), "hk": qs.get("hk_session"), "us": qs.get("us_session")},
        "q": {
            "counts": qs.get("counts"), "fetched": qs.get("quotes_fetched_at"),
            "missing": (qs.get("missing_keys") or [])[:12],
            "errors": (qs.get("fetch_errors") or [])[:6], "fx": qs.get("fx"),
        },
        "hkcal": d.get("hk_calendar"),
        "t": blk(d.get("today_live"), True),
        "p": blk(d.get("prev_close"), False),
        "curve": {
            "from": c.get("from"), "to": c.get("to"), "points": pts,
            "max_points": c.get("max_points"), "note": c.get("note"),
        },
    }


BOOT_SCRIPT = """(function(){
  function fail(msg){ var el=document.getElementById('view'); if(el) el.innerHTML='<p style="padding:30px 0">'+msg+'</p>'; }
  try {
    if (!window.DecompressionStream || !window.Response) throw new Error('浏览器不支持数据解压');
    var bin = atob(window.__DATA_GZ__ || '');
    var bytes = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    var stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
    new Response(stream).text().then(function(text){
      window.__DATA__ = JSON.parse(text);
      window.__runConsole();
    }).catch(function(e){ console.error(e); fail('站点数据解压失败：' + (e && e.message ? e.message : e)); });
  } catch(e) { console.error(e); fail('站点数据解压失败：' + (e && e.message ? e.message : e)); }
})();"""


def main():
    tpl = (SITE / "template.html").read_text(encoding="utf-8")
    css = (SITE / "styles.css").read_text(encoding="utf-8")
    js = (SITE / "app.js").read_text(encoding="utf-8")
    mf_css = (SITE / "multifund.css").read_text(encoding="utf-8")
    mf_js = (SITE / "multifund.js").read_text(encoding="utf-8")
    from fundcore.console_data import build_multifund_data
    multifund = build_multifund_data()
    # 去注释、行首缩进与空行，压缩交付单文件体积，便于手机加载
    js = re.sub(r"/\*[\s\S]*?\*/", "", js)
    css = re.sub(r"/\*[\s\S]*?\*/", "", css)
    js = "\n".join(l.lstrip() for l in js.splitlines() if l.strip())
    css = "\n".join(l.lstrip() for l in css.splitlines() if l.strip())
    mf_css = "\n".join(l.lstrip() for l in mf_css.splitlines() if l.strip())
    mf_js = "\n".join(l.lstrip() for l in mf_js.splitlines() if l.strip())
    tpl = "\n".join(l.strip() for l in tpl.splitlines() if l.strip())

    data_obj = _clean(json.loads((SITE / "site_data.json").read_text(encoding="utf-8")))
    data_text = json.dumps(data_obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    data_gz = base64.b64encode(gzip.compress(data_text.encode("utf-8"), compresslevel=9)).decode("ascii")
    rt = build_rt_data()

    html = tpl.replace("__CSS_INLINE__", css + "\n" + mf_css)
    html = html.replace("__JS_INLINE__", js)
    html = html.replace("__RT_INLINE__", _safe_json(rt))
    html = html.replace("__DATA_GZ_B64__", data_gz)
    html = html.replace("__BOOT_SCRIPT__", BOOT_SCRIPT)
    # 多基金数据包与增量脚本：独立于旧应用的覆盖层，先于旧 console 启动
    mf_data_js = "<script>window.__MULTIFUND__=" + _safe_json(multifund) + ";</script>\n<script>\n" + mf_js + "\n</script>\n"
    html = html.replace("</body>", mf_data_js + "</body>")
    for ph in ("__CSS_INLINE__", "__JS_INLINE__", "__RT_INLINE__", "__DATA_GZ_B64__", "__BOOT_SCRIPT__", "__DATA_INLINE__"):
        assert ph not in html, f"placeholder left: {ph}"
    assert len(html) <= MAX_CHARS, f"HTML too long: {len(html)} > {MAX_CHARS}"
    atomic_write_text(OUT, html)
    # GitHub Pages 入口 index.html 与单人入口保持同一份内容（文件名/路径不变）
    atomic_write_text(ROOT / "index.html", html)
    site_hash = compute_site_hash(data_obj, rt, extra=multifund)
    atomic_write_text(SITE_HASH, site_hash + "\n")
    atomic_write_text(EMBEDDED_RT, json.dumps({
        "embedded_at": datetime.now(tz=BJ).isoformat(timespec="seconds"),
        "rt_generated_at": rt.get("gen"),
        "rt_valuation_date": rt.get("vd"),
        "rt_phase": rt.get("phase"),
        "site_hash": site_hash,
    }, ensure_ascii=False, indent=2))
    print(f"built: {OUT} + index.html  ({len(html)} chars, {len(html.encode('utf-8')) / 1024:.0f} KB; rt={len(_safe_json(rt))} chars)")
    if RT_JSON.exists():
        print(f"embedded realtime snapshot: {rt.get('gen')} vd={rt.get('vd')} phase={rt.get('phl')}")


if __name__ == "__main__":
    main()
