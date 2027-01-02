# -*- coding: utf-8 -*-
"""
build_site.py — 把 site/template.html + styles.css + app.js + site_data.json + 实时快照
组装成单文件站点 valuation-console.html（全部内联，可离线打开）。

- site_data.json 经 gzip + base64 内嵌，浏览器用 DecompressionStream 解压后再启动原应用
  （把约 48 万字符的历史数据压到约 16.6 万字符，给内嵌「今日实时」标签腾出空间）。
- output/realtime/live_now.json 裁剪后内嵌为 window.__RT__，作为今日实时标签的离线快照；
  用本地 realtime_server.py --port 8765 打开 /console 时可连接 /api/live_now 自动刷新。

用法：python src/build_site.py
"""
import argparse
import base64
import gzip
import hashlib
import json
import math
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
import sys
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
SITE = ROOT / "site"
OUT = ROOT / "valuation-console.html"
RT_JSON = ROOT / "output" / "realtime" / "live_now.json"
SITE_HASH = ROOT / "output" / "site_hash.txt"
EMBEDDED_RT = ROOT / "output" / "realtime" / "embedded_rt_time.json"
MAX_HTML_GZIP_BYTES = 440_000  # 页面壳 gzip 预算（terser 路径；单独计量，不含内联 ECharts；V3.3.5 健康度模块 +15KB）
MAX_HTML_GZIP_BYTES_LIGHT = 455_000  # 页面壳 gzip 预算（无 terser 的轻压缩路径；V3.3.5 +15KB）
MAX_ECHARTS_GZIP_BYTES = 205_000  # 本地 ECharts 精简构建 gzip 预算（与页面壳分开计量）
ECHARTS_VENDOR = SITE / "vendor" / "echarts.custom.min.js"
BUILD_REPORT = ROOT / "output" / "build_report.json"
BUILD_FAILURE = ROOT / "output" / "build_failure.json"
BJ = ZoneInfo("Asia/Shanghai")
_VOLATILE_KEYS = {"generated_at", "last_checked_at", "first_checked_at", "fetched_at",
                  "mtime", "retries", "gen", "fetched", "as_of", "built_at", "embedded_at"}


def _is_volatile_key(k: str) -> bool:
    """时间戳/抓取/重试类键不属于语义内容；按规则覆盖 *_at、*_time、fetched*、checked*、retry*。"""
    if k in _VOLATILE_KEYS:
        return True
    low = k.lower()
    if low.endswith("_at") or low.endswith("_time"):
        return True
    return low.startswith(("fetched", "checked", "retry"))


def _strip_volatile(obj, path=()):
    """语义哈希：去掉纯时间/重试计数等易变字段，保留业务内容。"""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if _is_volatile_key(k):
                continue
            if path == ("meta",) and k == "snapshot":
                continue
            out[k] = _strip_volatile(v, path + (k,))
        return out
    if isinstance(obj, list):
        return [_strip_volatile(v, path) for v in obj]
    return obj


def _semantic_trees(data_obj, rt, extra=None):
    rt_sem = dict(rt or {})
    rt_sem.pop("gen", None)
    if isinstance(rt_sem.get("q"), dict):
        rt_sem["q"] = {k: v for k, v in rt_sem["q"].items() if k != "fetched"}
    rt_sem.pop("curve", None)
    trees = {"site": _strip_volatile(data_obj), "rt": _strip_volatile(rt_sem)}
    if extra is not None:
        trees["multi"] = _strip_volatile(extra)
    return trees


def _canonical_hash(obj) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_site_hash(data_obj, rt, extra=None) -> str:
    """对 site_data（去时间戳）、内嵌 RT（去 gen/fetched/curve 时间点）与多基金包做语义哈希。"""
    return _canonical_hash(_semantic_trees(data_obj, rt, extra))


def compute_hash_inputs_digest(data_obj, rt, extra=None) -> dict:
    """输出各语义子树摘要，便于定位哈希漂移来源。"""
    trees = _semantic_trees(data_obj, rt, extra)
    out = {k: _canonical_hash(v) for k, v in trees.items()}
    if isinstance(extra, dict):
        if "manifest" in extra:
            out["multi.manifest"] = _canonical_hash(_strip_volatile(extra["manifest"]))
        if isinstance(extra.get("funds"), dict):
            for code, payload in extra["funds"].items():
                out["multi.funds.%s" % code] = _canonical_hash(_strip_volatile(payload))
    return out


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
    # 012920 代理映射（JP/TW/DE 无本地行情 → 代理 ETF）：实时持仓同步标记 proxy/quality，避免“代理 0%”矛盾
    proxy_keys = set()
    try:
        import csv as _csv
        _pm = ROOT / "data" / "funds" / "012920" / "proxy_map.csv"
        if _pm.exists():
            with _pm.open(encoding="utf-8-sig", newline="") as _f:
                for _row in _csv.DictReader(_f):
                    k = str(_row.get("proxy_key") or "").strip()
                    if k:
                        proxy_keys.add(k)
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
        pass

    def _clean_nm(v):
        return re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", str(v or ""))

    def tp(x):
        y = {k: x.get(k) for k in (
            "key", "code", "name", "market", "effective_market", "w0_pct", "w_pct",
            "ret_cny_pct", "today_ret_pct", "local_ret_pct", "fx_ret_pct", "contrib_pct",
            "fx_only", "quality", "proxy", "market_status", "closed_zero", "price_basis",
        )}
        y["name"] = _clean_nm(y.get("name"))
        mk = str(x.get("market") or "").strip(); cd = str(x.get("code") or "").strip()
        if (mk + ":" + cd) in proxy_keys:
            y["proxy"] = True
            if y.get("quality") == "ok":
                y["quality"] = "proxy"
        return y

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
            "main": (b.get("main_pct") if b.get("main_pct") is not None else (b.get("pred_main_pct") if b.get("pred_main_pct") is not None else b.get("g4_pct"))),
            "navMain": (b.get("est_nav_main") if b.get("est_nav_main") is not None else b.get("est_nav_g4")),
            "i80": b.get("interval_80"), "i95": b.get("interval_95"), "champ": b.get("champion") or "G4",
            "fee": b.get("fee_pct"), "fe": b.get("fee_days"), "fr": b.get("factor_returns_pct"),
            "fd": b.get("factor_detail"),
            "coef": b.get("g4_coef"), "contrib": b.get("g4_contrib_pct"), "closure": b.get("g4_closure_pct"),
            "tw": b.get("train_window"), "fxm": b.get("fx_meta"), "comps": b.get("comps_pct"),
            "quality": b.get("quality"), "note": b.get("note"), "official": b.get("official"),
            "day": b.get("day_delta"), "bym": b.get("by_market"), "bridge": b.get("by_market_bridge"),
            "tm": b.get("target_meta"),
        }
        if full:
            r["top"] = [tp(x) for x in (b.get("top_contrib") or [])]
            r["pos"] = [tp(x) for x in (b.get("positions") or [])]
            # 质量口径：按已覆盖持仓拆出代理权重；持仓覆盖按占净值口径（pos 权重合计）
            q = dict(r.get("quality") or {})
            pos = r["pos"]
            if q and pos:
                tot = sum(float(x.get("w0_pct") or 0) for x in pos)
                pw = sum(float(x.get("w0_pct") or 0) for x in pos if x.get("proxy"))
                qq = dict(q.get("quote_quality_weight_pct") or {})
                if tot > 0 and pw > 0:
                    pshare = round(pw / tot * 100.0, 2)
                    old_ok = float(qq.get("ok") or 0)
                    nq = {"ok": round(max(0.0, old_ok - pshare), 2), "proxy": round(float(qq.get("proxy") or 0) + pshare, 2),
                          "missing": round(float(qq.get("missing") or 0), 2), "stale": round(float(qq.get("stale") or 0), 2),
                          "prev_close": round(float(qq.get("prev_close") or 0), 2), "closed_zero": round(float(qq.get("closed_zero") or 0), 2)}
                    # 转为占净值口径（与 V3.1 新基金质量口径一致）
                    navq = {k: round(v * tot / 100.0, 2) for k, v in nq.items()}
                    q["quote_quality_weight_pct"] = navq
                    q["usable_weight_pct"] = round(tot - navq.get("missing", 0.0), 2)
                    q["missing_weight_pct"] = navq.get("missing", 0.0)
                    q["proxy_weight_pct"] = navq.get("proxy", 0.0)
                    q["stale_weight_pct"] = navq.get("stale", 0.0)
                    q["closed_zero_weight_pct"] = navq.get("closed_zero", 0.0)
                    q["proxy_weight_nav_pct"] = navq.get("proxy", 0.0)
                    q["positions_weight_pct"] = round(tot, 2)
                    q["cash_or_other_pct"] = round(max(0.0, 100.0 - tot), 2)
                    q["quote_coverage_of_positions_pct"] = 100.0 if navq.get("missing", 0.0) <= 0 else round((tot - navq["missing"]) / tot * 100.0, 2)
                    q["note"] = ("持仓 %.1f%% 净值；本地 %.1f%% / 代理 %.1f%% / 休市归零 %.1f%% / 缺失 %.1f%%（均占净值）。") % (
                        tot, navq.get("ok", 0.0), navq.get("proxy", 0.0), navq.get("closed_zero", 0.0), navq.get("missing", 0.0))
                    if navq.get("proxy", 0.0) > 55.0 or navq.get("missing", 0.0) > 12.0:
                        q["level"] = "poor"
                    elif navq.get("proxy", 0.0) > 25.0 or navq.get("missing", 0.0) > 5.0:
                        q["level"] = "warning"
                    else:
                        q["level"] = "good"
                r["quality"] = q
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
  function fail(msg){
    var el=document.getElementById('view');
    if(el) el.innerHTML='<div class="v3-notice" role="alert">站点数据加载失败：'+String(msg||'未知错误')+' <button class="btn" type="button" onclick="location.reload()">重新加载</button></div>';
  }
  function done(text){
    try {
      window.__DATA__ = JSON.parse(text);
      var sk=document.getElementById('boot-skeleton'); if(sk && sk.parentNode) sk.parentNode.removeChild(sk);
      window.__runConsole();
    } catch(e) { fail(e && e.message ? e.message : e); }
  }
  try {
    var bin = atob(window.__DATA_GZ__ || '');
    var bytes = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    if (window.DecompressionStream && window.Response && window.Blob) {
      var stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
      new Response(stream).text().then(done).catch(function(e){ console.warn('gzip stream failed, trying pako', e); if(window.pako && window.pako.ungzip){ try{ done(window.pako.ungzip(bytes,{to:'string'})); }catch(e2){ fail(e2 && e2.message ? e2.message : e2); } } else fail(e && e.message ? e.message : e); });
    } else if (window.pako && window.pako.ungzip) {
      done(window.pako.ungzip(bytes, {to:'string'}));
    } else {
      throw new Error('浏览器不支持数据解压（缺少 DecompressionStream 与 pako）');
    }
  } catch(e) { fail(e && e.message ? e.message : e); }
})();"""


def _manifest(data_obj, rt, payloads):
    meta = data_obj.get("meta") or {}
    tl = (rt or {}).get("t") or {}
    rp = (rt or {}).get("p") or {}
    q0 = tl.get("quality") or {}
    gn = data_obj.get("gn") or {}
    m4 = (gn.get("metrics") or {}).get("G4_两段校准") or {}
    man = [{
        "code": "012920", "name": meta.get("fund_short") or "易方达全球成长精选混合（QDII）A",
        "short": "易方达全球成长精选混合(QDII)A", "alias": "易方达全球成长精选",
        "accent": "#1E5D4A", "nav": meta.get("nav_last"), "nav_date": meta.get("nav_last_date"),
        "nav_ret_pct": meta.get("nav_last_ret"), "champion": "G4",
        "live_g4": tl.get("g4"), "live_phase": (rt or {}).get("phase") or "closed",
        "live_main_pct": tl.get("g4"), "live_est_nav_main": tl.get("nav4"),
        "live_valuation_date": (rt or {}).get("vd"), "live_phase_label": (rt or {}).get("phl"),
        "live_snapshot_at": tl.get("as_of") or (rt or {}).get("gen"),
        "eod_main_pct": rp.get("g4"), "eod_est_nav_main": rp.get("nav4"),
        "eod_valuation_date": rp.get("vd"), "eod_frozen_at": rp.get("as_of"),
        "quality": q0.get("level") or "good", "usable_pct": q0.get("usable_weight_pct"),
        "proxy_pct": q0.get("proxy_weight_pct", 0), "missing_pct": q0.get("missing_weight_pct", 0),
        "mae": m4.get("mae"), "mae_n": m4.get("n"), "hit": m4.get("hit"), "rmse": m4.get("rmse"),
        "validation_mae": m4.get("mae"), "validation_n": m4.get("n"),
        "lockbox_start": "2027-01-01",
        "factors": list((((data_obj.get("gn") or {}).get("gov") or {}).get("factors") or ["SMH", "创业板指"])) if isinstance((((data_obj.get("gn") or {}).get("gov") or {}).get("factors")), list) else ["SMH", "创业板指"],
        "data_status": meta.get("freshness_overall") or "ok",
        "order": 1,
    }]
    # 012920 首页质量口径：持仓覆盖（占净值）+ 代理占净值（来自 freshness 的 proxy_only_weight_pct 汇总，缺失 0）
    try:
        _q = (tl.get("quality") or {})
        if _q.get("proxy_weight_nav_pct") is not None:
            man[0]["proxy_pct"] = _q.get("proxy_weight_nav_pct")
        if _q.get("usable_weight_pct") is not None:
            man[0]["usable_pct"] = _q.get("usable_weight_pct")
        if _q.get("level"):
            man[0]["quality"] = _q.get("level")
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
        pass
    aliases = {"539002": "建信新兴市场混合", "002891": "华夏移动互联混合"}
    for code, d in payloads.items():
        if not isinstance(d, dict) or d.get("error"):
            continue
        mt = d.get("meta") or {}
        gn_ = d.get("gn") or {}
        rules = d.get("rules") or {}
        live = d.get("live") or {}
        rt_ = d.get("rt") or {}
        tl_ = rt_.get("today_live") or {}
        pc_ = rt_.get("prev_close") or {}
        q_ = tl_.get("quality") or (gn_.get("live") or {}).get("quality") or {}
        ch = str(gn_.get("champion_key") or mt.get("champion_key") or rules.get("champion") or "").upper()
        chk = str(gn_.get("champion_key") or rules.get("champion") or "g4").lower()
        mm = ((gn_.get("metrics") or {}).get({"G4": "G4_两段校准", "M2": "G2_M2前十大穿透", "G3": "G3_全持仓核心", "G5": "G5_标准化岭", "M1": "G1_M1合同基准代理"}.get(ch, "G4_两段校准")) or {})
        main_m = mm or (gn_.get("metrics") or {}).get("G4_两段校准") or {}
        val = (gn_.get("validation") or {}) or {}
        mv = val.get(chk) or {}
        order = 9
        try:
            prod = json.loads((ROOT / "funds" / code / "product.json").read_text(encoding="utf-8"))
            order = int(((prod.get("ui") or {}).get("order")) or 9)
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError):
            pass
        lp = tl_.get("main_pct") if tl_.get("main_pct") is not None else tl_.get("g4_pct")
        ln = tl_.get("est_nav_main") if tl_.get("est_nav_main") is not None else tl_.get("est_nav_g4")
        ep = pc_.get("main_pct") if pc_.get("main_pct") is not None else pc_.get("g4_pct")
        en = pc_.get("est_nav_main") if pc_.get("est_nav_main") is not None else pc_.get("est_nav_g4")
        man.append({
            "code": code, "name": mt.get("fund_name") or code, "short": mt.get("fund_short") or mt.get("fund_name") or code,
            "alias": aliases.get(code) or mt.get("fund_short") or code,
            "accent": {"539002": "#7A5A2E", "002891": "#2F5D8A"}.get(code, "#2F5D4A"),
            "nav": mt.get("nav_last"), "nav_date": mt.get("nav_last_date"), "nav_ret_pct": mt.get("nav_last_ret"),
            "champion": ch or "G4", "factors": rules.get("factors"),
            "live_g4": tl_.get("g4_pct"), "live_phase": rt_.get("phase") or "closed",
            "live_main_pct": lp, "live_est_nav_main": ln,
            "live_valuation_date": rt_.get("valuation_date") or tl_.get("valuation_date"),
            "live_phase_label": rt_.get("phase_label") or tl_.get("phase_label"),
            "live_snapshot_at": rt_.get("generated_at") or tl_.get("as_of"),
            "eod_main_pct": ep, "eod_est_nav_main": en,
            "eod_valuation_date": pc_.get("valuation_date"), "eod_frozen_at": pc_.get("frozen_at") or pc_.get("as_of"),
            "quality": q_.get("level") or "warning",
            "usable_pct": q_.get("usable_weight_pct") if q_.get("usable_weight_pct") is not None else q_.get("positions_weight_pct"),
            "proxy_pct": q_.get("proxy_weight_nav_pct") if q_.get("proxy_weight_nav_pct") is not None else q_.get("proxy_weight_pct"),
            "missing_pct": q_.get("missing_weight_nav_pct") if q_.get("missing_weight_nav_pct") is not None else q_.get("missing_weight_pct"),
            "mae": main_m.get("mae"), "mae_n": main_m.get("n"), "hit": main_m.get("hit"), "rmse": main_m.get("rmse"),
            "validation_mae": main_m.get("mae"),
            "validation_n": main_m.get("n"),
            "lockbox_start": rules.get("lockbox_start"), "data_status": mt.get("freshness_overall") or "ok",
            "live": {"g4_pct": tl_.get("g4_pct"), "est_nav_g4": tl_.get("est_nav_g4"), "phase": rt_.get("phase")},
            "order": order,
        })
    man.sort(key=lambda x: x["order"])
    return man

def _slim_payload(d):
    """嵌入式新基金数据包瘦身：去掉可由其它数组推导的冗余序列，系数序列按周抽样（前端连接），面板数值保留 3 位。"""
    import copy
    x = copy.deepcopy(d)
    ser = x.get("series") or {}
    if isinstance(ser, dict):
        ser.pop("ret", None); ser.pop("benchRet", None)
    gn = x.get("gn") or {}
    if isinstance(gn, dict):
        keep_gn = {"champion", "champion_key", "champion_cn", "champion_label", "sample", "metrics",
                   "by_year", "significance", "sensitivity", "live", "gov", "interval"}
        for k in list(gn.keys()):
            if k not in keep_gn:
                gn.pop(k, None)
    # 历史净值：2024 年前按旬抽样（模型验证期 2024 起保留逐日），前端净值曲线仍可画全历史
    ser2 = x.get("series") or {}
    if isinstance(ser2, dict) and ser2.get("dates"):
        dts = ser2["dates"]
        keep = [i for i, z in enumerate(dts) if z >= "2024-01-01" or i % 15 == 0]
        if keep[-1] != len(dts) - 1:
            keep.append(len(dts) - 1)
        for kk in ("dates", "nav", "bench"):
            if ser2.get(kk):
                ser2[kk] = [ser2[kk][i] for i in keep]
    pn = x.get("panel") or {}
    if isinstance(pn, dict):
        cd = pn.get("coef") or {}
        for k, v in list(cd.items()):
            n = len(v)
            cd[k] = [v[i] if (i % 10 == 9 or i == n - 1) else None for i in range(n)]
        md = pn.get("models") or {}
        for k, v in list(md.items()):
            if k in ("m0", "g6"):
                md.pop(k, None)
                continue
            md[k] = [round(z, 3) if z is not None else None for z in v]
        pn["y"] = [round(z, 3) if z is not None else None for z in (pn.get("y") or [])]
        # M4 三窗口仅保留最近 220 日，前面用 null 对齐日期（图表仍按完整 dates 绘制，控制单文件体积）
        for wk in ("w30", "w60", "w120"):
            arr = pn.get("windows", {}).get(wk) if isinstance(pn.get("windows"), dict) else None
            if isinstance(arr, list) and len(arr) > 220:
                pn["windows"][wk] = [None] * (len(arr) - 220) + arr[-220:]
        # V3.3.4：保留 M3/M4/M5/G6 的真实序列；仅去掉未在页面使用的长治理序列
        gov = gn.get("gov") or {}
        if isinstance(gov, dict):
            g6 = gov.get("g6") or {}
            if isinstance(g6, dict):
                for kk in ("dates", "pred", "weights_series"):
                    g6.pop(kk, None)
    rt = x.get("rt") or {}
    if isinstance(rt, dict) and isinstance(rt.get("prev_close"), dict):
        pc = rt["prev_close"]
        # V3.2 共享上日收盘页需要的冻结块字段（区间 / 模型 / 因子 / 闭合 / 持仓穿透）
        keep_pc = ("valuation_date", "target_date", "ref_date", "g3_pct", "g4_pct", "g5_pct", "m2_pct",
                   "pred_main_pct", "main_pct", "est_nav_g3", "est_nav_g4", "est_nav_g5", "est_nav_main",
                   "official", "as_of", "frozen_at", "phase", "phase_label", "calc_basis", "snapshot", "anchor",
                   "quality", "weights_covered_pct", "weights_effective_pct", "train_window", "fx_meta", "day_delta",
                   "factor_returns_pct", "g4_coef", "g4_contrib_pct", "g4_closure_pct", "g4_closure_check",
                   "comps_pct", "top_contrib", "positions", "fee_pct", "fee_days", "interval_80", "interval_95",
                   "actual_ret_pct", "actual_nav", "source", "champion", "champion_label", "champion_key", "note", "date")
        rt["prev_close"] = {k: pc.get(k) for k in keep_pc if k in pc}
    if isinstance(x.get("attr"), list):
        x["attr"] = x["attr"][-14:]
    x["_slim"] = 1
    return x


def _compact_css(text):
    # CSS 压缩：去掉注释、折叠空白及 {}:;, 两侧空白；保留 calc() 内运算符两侧空格
    text = re.sub(r"/\*[\s\S]*?\*/", "", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s*([{}:;,])\s*", r"\1", text)
    text = text.replace(";}", "}")
    return text.strip()



def _find_terser():
    local = ROOT / "node_modules" / ".bin" / "terser"
    if local.exists():
        return str(local)
    return shutil.which("terser")


def _light_min_js(text):
    """无 terser 时的确定性轻量压缩（仅做无副作用变换，保证产物可复现）。"""
    text = re.sub(r"/\*[\s\S]*?\*/", "", text)
    lines = [l.lstrip() for l in text.splitlines() if l.strip()]
    text = "\n".join(lines)
    text = re.sub(r"\s*\|\|\s*", "||", text)
    text = re.sub(r"\s*&&\s*", "&&", text)
    text = re.sub(r"'([^'\"\\\n]*)'", r'"\1"', text)
    return text


def _minify_js(text, require_terser=False):
    """用 terser 压缩并混淆局部变量；不可用时回退到去注释/缩进，返回 (text, minifier)。"""
    exe = _find_terser()
    if exe:
        try:
            r = subprocess.run([exe, "--compress", "passes=2", "--mangle"], input=text,
                               text=True, capture_output=True, timeout=90)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip(), "terser"
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration, subprocess.SubprocessError) as exc:
            if require_terser:
                raise RuntimeError(f"terser failed: {exc}") from exc
    if require_terser:
        raise RuntimeError("terser is required but not found; install with `npm ci` or drop --require-terser")
    print("[build_site] WARNING: terser not found; using light minifier (larger gzip output)", file=sys.stderr)
    return _light_min_js(text), "light"


def _trim_embedded_factors(data_obj, keep=340):
    """单文件体积控制：012920 因子矩阵仅用于上日收盘页的 252 日分位，
    嵌入时保留最近 340 个交易日即可覆盖全部 61 个回看日；源 site_data.json 不改。"""
    fac = data_obj.get("factors") or {}
    dates = fac.get("dates") or []
    rows = fac.get("rows") or []
    if len(dates) > keep and len(rows) == len(dates):
        fac["dates"] = dates[-keep:]
        fac["rows"] = rows[-keep:]
    return data_obj


def _write_failure_report(exc):
    """失败报告必须原子覆盖，禁止把旧成功指标与 failure 合并造成自相矛盾。"""
    msg = str(exc)
    fail = {
        "ok": False,
        "error": msg,
        "error_type": type(exc).__name__,
        "failed_at": datetime.now(tz=BJ).isoformat(timespec="seconds"),
        "budget": {
            "terser_max": MAX_HTML_GZIP_BYTES,
            "light_max": MAX_HTML_GZIP_BYTES_LIGHT,
        },
    }
    atomic_write_text(BUILD_FAILURE, json.dumps(fail, ensure_ascii=False, indent=2))
    atomic_write_text(BUILD_REPORT, json.dumps(fail, ensure_ascii=False, indent=2))


def main(argv=None):
    from fundcore.logging_setup import configure_logging, record_failure
    configure_logging(ROOT, "build_site")
    require_terser = False
    if argv is not None:
        ap = argparse.ArgumentParser(description="构建多基金单文件观测台")
        ap.add_argument("--require-terser", action="store_true", help="缺少 terser 时构建失败（CI 用）")
        args = ap.parse_args(argv)
        require_terser = bool(args.require_terser)
    try:
        return _main_impl(require_terser=require_terser)
    except (Exception, SystemExit) as exc:
        record_failure("build_site", exc, root=ROOT)
        try:
            _write_failure_report(exc)
        except OSError as inner:
            print(f"[build_site] 写失败记录失败: {inner}", file=sys.stderr)
        raise


def _main_impl(require_terser=False):
    tpl = (SITE / "template.html").read_text(encoding="utf-8")
    css = (SITE / "styles.css").read_text(encoding="utf-8")
    from fundcore.console_adapter import build_all_console_data
    from fundcore.payload.v1_builder import build_v1_payload
    from fundcore.model_health import write_model_health
    from version import __version__ as APP_VERSION
    try:
        write_model_health()
    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError, ImportError, AttributeError, ArithmeticError, StopIteration) as _e:
        print(f"[build_site] WARNING: model_health generation failed: {type(_e).__name__}: {_e}", file=sys.stderr)
    core_js = "\n".join((SITE / "core" / f).read_text(encoding="utf-8") for f in ("fv_core.js", "manager.js"))
    from bundle_site_js import bundle_app_js
    app_js = bundle_app_js(SITE, check=False)
    js = core_js + "\n" + app_js
    v3_css = (SITE / "v3.css").read_text(encoding="utf-8")
    v3_js = (SITE / "v3.js").read_text(encoding="utf-8")
    payloads = build_all_console_data()
    payloads = _clean(payloads)
    payloads = {code: build_v1_payload(code, p) for code, p in payloads.items()}
    # 去注释并压缩 JS（terser 不改名），CSS 紧凑压缩，控制单文件体积便于手机加载
    js, js_minifier = _minify_js(js, require_terser=require_terser)
    css = _compact_css(css)
    v3_css = _compact_css(v3_css)
    v3_js, v3_minifier = _minify_js(v3_js, require_terser=require_terser)
    minifier = "terser" if (js_minifier == "terser" and v3_minifier == "terser") else "light"
    tpl = "\n".join(l.strip() for l in tpl.splitlines() if l.strip())

    rt = build_rt_data()
    data_obj = _clean(json.loads((SITE / "site_data.json").read_text(encoding="utf-8")))
    data_obj = _trim_embedded_factors(data_obj, keep=340)
    data_obj = build_v1_payload("012920", data_obj, rt)
    data_text = json.dumps(data_obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    data_gz = base64.b64encode(gzip.compress(data_text.encode("utf-8"), compresslevel=9)).decode("ascii")
    # V3 新基金数据包：独立 gzip 压缩，浏览器按当前基金按需解压
    v3_gz = {}
    for code, p in payloads.items():
        tx = json.dumps(_slim_payload(p), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        v3_gz[code] = base64.b64encode(gzip.compress(tx.encode("utf-8"), compresslevel=9)).decode("ascii")
    manifest = _manifest(data_obj, rt, payloads)

    html = tpl.replace("__CSS_INLINE__", css + "\n" + v3_css)
    html = html.replace("__JS_INLINE__", js)
    html = html.replace("__RT_INLINE__", _safe_json(rt))
    html = html.replace("__DATA_GZ_B64__", data_gz)
    pako_js = (SITE / "vendor" / "pako.min.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
    html = html.replace("__PAKO_JS__", pako_js)
    if not ECHARTS_VENDOR.exists():
        raise SystemExit("missing site/vendor/echarts.custom.min.js; run `npm run build:echarts` first")
    echarts_raw = ECHARTS_VENDOR.read_text(encoding="utf-8")
    echarts_js = "if (!window.__FORCE_NO_ECHARTS__) {\n" + echarts_raw.replace("</script", "<\\/script") + "\n}"
    html = html.replace("__ECHARTS_JS__", echarts_js)
    html = html.replace("__BOOT_SCRIPT__", BOOT_SCRIPT)
    # V3 多基金：保留原 012920 应用与数据完全不动；追加新基金数据包、路由/8 视图 V3 脚本
    v3_data_js = ("<script>window.__APP_VERSION__=" + _safe_json(APP_VERSION) + ";</script>\n"
                  "<script>window.__V3_MANIFEST__=" + _safe_json(manifest) + ";</script>\n"
                  "<script>window.__V3_GZ__=" + _safe_json(v3_gz) + ";</script>\n"
                  "<script>\n" + v3_js + "\n</script>\n")
    html = html.replace("</body>", v3_data_js + "</body>")
    for ph in ("__CSS_INLINE__", "__JS_INLINE__", "__RT_INLINE__", "__DATA_GZ_B64__", "__BOOT_SCRIPT__", "__DATA_INLINE__", "__PAKO_JS__", "__ECHARTS_JS__"):
        assert ph not in html, f"placeholder left: {ph}"
    html_gzip_bytes = len(gzip.compress(html.encode("utf-8"), compresslevel=9))
    echarts_inline_bytes = len(echarts_js.encode("utf-8"))
    echarts_gzip_bytes = len(gzip.compress(echarts_js.encode("utf-8"), compresslevel=9))
    shell_html = html.replace(echarts_js, "")
    shell_gzip_bytes = len(gzip.compress(shell_html.encode("utf-8"), compresslevel=9))
    payload_gzip_bytes = {"012920": len(base64.b64decode(data_gz))}
    for code, b64 in v3_gz.items():
        payload_gzip_bytes[code] = len(base64.b64decode(b64))
    shell_limit = MAX_HTML_GZIP_BYTES if minifier == "terser" else MAX_HTML_GZIP_BYTES_LIGHT
    total_limit = shell_limit + MAX_ECHARTS_GZIP_BYTES
    report = {
        "ok": True,
        "minifier": minifier,
        "html_chars": len(html),
        "html_bytes": len(html.encode("utf-8")),
        "html_gzip_bytes": html_gzip_bytes,
        "shell_gzip_bytes": shell_gzip_bytes,
        "echarts_inline_bytes": echarts_inline_bytes,
        "echarts_gzip_bytes": echarts_gzip_bytes,
        "echarts_sha256": hashlib.sha256(echarts_raw.encode("utf-8")).hexdigest(),
        "echarts_mode": "local-inline",
        "pako_inline_bytes": len(pako_js.encode("utf-8")),
        "payload_gzip_bytes": payload_gzip_bytes,
        "payload_gzip_total_bytes": sum(payload_gzip_bytes.values()),
        "first_screen_js_bytes": len(js.encode("utf-8")),
        "budget": {
            "path": minifier,
            "html_gzip_bytes_max": total_limit,
            "shell_gzip_bytes_max": shell_limit,
            "chart_gzip_bytes_max": MAX_ECHARTS_GZIP_BYTES,
            "terser_max": MAX_HTML_GZIP_BYTES,
            "light_max": MAX_HTML_GZIP_BYTES_LIGHT,
        },
    }
    if shell_gzip_bytes > shell_limit:
        raise SystemExit(f"HTML shell gzip too large ({minifier}): {shell_gzip_bytes} > {shell_limit}; trim payloads or assets")
    if echarts_gzip_bytes > MAX_ECHARTS_GZIP_BYTES:
        raise SystemExit(f"ECharts bundle gzip too large: {echarts_gzip_bytes} > {MAX_ECHARTS_GZIP_BYTES}; slim ECharts components")
    if html_gzip_bytes > total_limit:
        raise SystemExit(f"HTML total gzip too large ({minifier}): {html_gzip_bytes} > {total_limit}; trim payloads or assets")
    atomic_write_text(OUT, html)
    # GitHub Pages 入口 index.html 与单人入口保持同一份内容（文件名/路径不变）
    atomic_write_text(ROOT / "index.html", html)
    hash_extra = {"manifest": manifest, "funds": payloads}
    report["site_hash"] = compute_site_hash(data_obj, rt, extra=hash_extra)
    report["hash_inputs_digest"] = compute_hash_inputs_digest(data_obj, rt, extra=hash_extra)
    atomic_write_text(BUILD_REPORT, json.dumps(report, ensure_ascii=False, indent=2))
    site_hash = report["site_hash"]
    atomic_write_text(SITE_HASH, site_hash + "\n")
    now_iso = datetime.now(tz=BJ).isoformat(timespec="seconds")
    atomic_write_text(EMBEDDED_RT, json.dumps({
        "embedded_at": now_iso,
        "rt_generated_at": rt.get("gen"),
        "rt_valuation_date": rt.get("vd"),
        "rt_phase": rt.get("phase"),
        "site_hash": site_hash,
    }, ensure_ascii=False, indent=2))
    # 每个新基金独立记录内嵌实时快照时间，供巡检判断发布同步
    for code, p in payloads.items():
        rt_ = p.get("rt") or {}
        f = ROOT / "output" / "funds" / code / "realtime" / "embedded_rt_time.json"
        atomic_write_text(f, json.dumps({
            "embedded_at": now_iso, "rt_generated_at": rt_.get("generated_at"),
            "rt_valuation_date": rt_.get("valuation_date"), "rt_phase": rt_.get("phase"),
            "site_hash": site_hash, "html": OUT.name,
        }, ensure_ascii=False, indent=2))
    print(f"built: {OUT.relative_to(ROOT)} + index.html  ({len(html)} chars, {len(html.encode('utf-8')) / 1024:.0f} KB, gzip={html_gzip_bytes / 1024:.0f} KB = shell {shell_gzip_bytes / 1024:.0f} + echarts {echarts_gzip_bytes / 1024:.0f}; minifier={minifier}; payload_gzip={report['payload_gzip_total_bytes'] / 1024:.0f} KB; rt={len(_safe_json(rt))} chars)")
    if RT_JSON.exists():
        print(f"embedded realtime snapshot: {rt.get('gen')} vd={rt.get('vd')} phase={rt.get('phl')}")


if __name__ == "__main__":
    main(sys.argv[1:])
