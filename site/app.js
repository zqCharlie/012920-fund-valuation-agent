/* ==========================================================================
   基金估值观测台 · app.js
   纯前端单页：hash 路由 + ECharts 图表 + 全部数据内联（window.__DATA__）
   ========================================================================== */
(function () {
  'use strict';

  /* ============================================================
     0. 数据
     ============================================================ */
  /* V3.3：单一观测台引擎，可按基金切换数据上下文（012920 / 539002 / 002891 ...） */
  var D, A, P, S, W, B, F, M, FUND, LIVE, GN, N;
  var CUR_CODE = '012920';
  var IS_LEGACY = true;
  var CHAMP = 'g4', CHAMP_SHORT = 'G4', CHAMP_LABEL = 'G4 两段校准';
  var ORDER = ['m1', 'm2', 'm3', 'm4', 'm5'];
  var BASE_MC = { m0: '#C8CFC9', m1: '#97A19A', m2: '#3F8797', m3: '#74649A', m4: '#B0782A', m5: '#226B5A', g3: '#74649A', g4: '#B0782A', g5: '#226B5A' };
  var BASE_MN = { m1: 'M1 合同基准代理复刻', m2: 'M2 持仓穿透', m3: 'M3 纯因子', m4: 'M4 因子+信号', m5: 'M5 在线集成', g3: 'G3 全持仓核心', g4: 'G4 两段校准', g5: 'G5 标准化岭' };
  var BASE_MS = { m1: 'M1', m2: 'M2', m3: 'M3', m4: 'M4', m5: 'M5', g3: 'G3', g4: 'G4', g5: 'G5' };
  var BASE_MSUB = { m1: '合同基准代理复刻', m2: '持仓穿透', m3: '纯因子', m4: '因子+信号', m5: '在线集成', g3: '全持仓核心', g4: '两段校准', g5: '标准化岭' };
  var MC = {}, MN = {}, MS = {}, MSUB = {};
  var KEY2CN_MAP = { m1: 'G1_M1合同基准代理', m2: 'G2_M2前十大穿透', m3: 'M3_纯因子', m4: 'M4_因子+信号', m5: 'M5_在线集成', g3: 'G3_全持仓核心', g4: 'G4_两段校准', g5: 'G5_标准化岭' };
  var oosIdx = 0, MM = {}, ROLL20 = {}, ROLL60 = {}, ATTR = {}, latestA = null, validA = [], prevA = null, LEARN = {}, prevErr = null;
  var LASTYR = '', PRESETS = [];
  function safeMetrics(pred, y, i0, i1) { if (!pred || !pred.length) return null; return metrics(pred, y, i0, i1); }
  function metricEmpty(m) { return !m || !m.n ? { n: 0, mae: null, rmse: null, hit: null, corr: null, in05: null, in1: null, bias: null, maxae: null, te: null } : m; }
  function championShort() { return CHAMP_SHORT || 'G4'; }
  function championLabel() { return CHAMP_LABEL || championShort(); }
  function mainOf(d) {
    if (CHAMP === 'g4') return g4Of(d);
    var i = (P && P.dates) ? P.dates.indexOf(d) : -1;
    if (i >= 0 && P.models && P.models[CHAMP]) return P.models[CHAMP][i];
    return null;
  }
  function bindConsoleData(data, code) {
    var _prevCode = CUR_CODE;
    if (window.FV && window.FV.contract) data = window.FV.contract.normalize(data);
    D = data || {};
    CUR_CODE = code || D.code || (D.meta && D.meta.fund_code) || '012920';
    if (state && _prevCode !== CUR_CODE) { state.health = { model: '' }; state.bt._q = ''; }
    IS_LEGACY = !!(D.caps && D.caps.legacy) || CUR_CODE === '012920';
    A = D.attr || [];
    P = D.panel || { dates: [], y: [], models: {}, windows: {} };
    S = D.series || { dates: [], nav: [], ret: [], bench: [], benchRet: [] };
    W = D.weights || {}; B = D.betas || { cols: [], rows: [] }; F = D.factors || { names: [], dates: [], rows: [] };
    M = D.meta || {}; FUND = D.fund || {}; LIVE = D.live || {}; GN = D.gn || {};
    N = (P.dates || []).length;
    CHAMP = String((P.champion_key || GN.champion_key || D.champion_key || 'g4')).toLowerCase();
    CHAMP_SHORT = String((GN.champion || D.champion || CHAMP)).toUpperCase();
    if (CHAMP_SHORT !== CHAMP.toUpperCase()) CHAMP_SHORT = CHAMP.toUpperCase();
    CHAMP_LABEL = GN.champion_label || ({ m1: 'M1 基准代理', m2: 'M2 持仓穿透', g3: 'G3 全持仓核心', g4: 'G4 两段校准', g5: 'G5 标准化岭' }[CHAMP] || CHAMP.toUpperCase());
    ORDER = (P.order && P.order.length) ? P.order.slice() : ['m1', 'm2', 'm3', 'm4', 'm5'];
    MC = {}; MN = {}; MS = {}; MSUB = {};
    Object.keys(BASE_MC).forEach(function (k) { MC[k] = BASE_MC[k]; MN[k] = BASE_MN[k]; MS[k] = BASE_MS[k]; MSUB[k] = BASE_MSUB[k]; });
    oosIdx = 0;
    while (oosIdx < N && P.dates[oosIdx] < '2024-01-01') oosIdx++;
    MM = {};
    ORDER.forEach(function (k) { MM[k] = metricEmpty(safeMetrics(P.models && P.models[k], P.y, oosIdx, N - 1)); });
    MM.m0z = metricEmpty(metrics(P.y.map(function () { return 0; }), P.y, oosIdx, N - 1));
    MM.m0p = metricEmpty(metrics(P.y.map(function (v, i) { return i > 0 ? P.y[i - 1] : null; }), P.y, oosIdx, N - 1));
    ROLL20 = {}; ROLL60 = {};
    ORDER.forEach(function (k) {
      if (P.models && P.models[k]) { ROLL20[k] = rollMAE(P.models[k], P.y, 20); ROLL60[k] = rollMAE(P.models[k], P.y, 60); }
      else { ROLL20[k] = new Array(N).fill(null); ROLL60[k] = new Array(N).fill(null); }
    });
    ATTR = {}; A.forEach(function (x) { ATTR[x.d] = x; });
    latestA = A.length ? A[A.length - 1] : { d: N ? P.dates[N - 1] : '', y: null, m: {} };
    validA = A.filter(function (x) { return has(x.y); });
    prevA = validA.length ? validA[validA.length - 1] : latestA;
    LEARN = {};
    (LIVE.learning || []).forEach(function (r) { LEARN[r.date] = r; });
    prevErr = errOf(prevA);
    LASTYR = String((P.dates && P.dates[N - 1]) || (M.nav_last_date || '')).slice(0, 4);
    PRESETS = [['all', '全样本'], ['oos', '历史滚动验证期'], ['y', LASTYR + '年'], ['h2', LASTYR + 'H2'], ['r60', '近60日']];
    if (state) {
      state.liveDate = (GN.live && GN.live.valuation_date) || M.live_date || (D.rt && (D.rt.target_date || D.rt.valuation_date)) || '';
      state.bt.from = (P.dates && P.dates.length) ? (P.dates[0] >= '2024-01-01' ? P.dates[0] : '2024-01-01') : '';
      state.bt.to = (P.dates && P.dates.length) ? P.dates[N - 1] : '';
      state.bt.models = ORDER.slice();
      state.bt.focus = ORDER.indexOf(CHAMP) >= 0 ? CHAMP : (ORDER.indexOf('g4') >= 0 ? 'g4' : (ORDER[0] || 'm1'));
      state.bt.page = 0; state.bt.flag = false; state.bt.sort = 'date';
    }
    if (RS) {
      RS.data = rtNormalize(D.rt || window.__RT__ || {});
      RS.metric = (CHAMP === 'g4') ? 'g4' : (CHAMP === 'g3' ? 'g3' : (CHAMP === 'g5' ? 'g5' : 'g4'));
      RS.autoOn = !RT_STATIC && CUR_CODE === '012920';
      if (state && !state.liveDate) state.liveDate = (RS.data && (RS.data.td || RS.data.vd)) || '';
    }
  }

  /* ============================================================
     1. 工具
     ============================================================ */
  function has(v) { return v !== null && v !== undefined && !(typeof v === 'number' && isNaN(v)); }
  function f(v, d) { d = (d === undefined ? 2 : d); return has(v) ? Number(v).toFixed(d) : '—'; }
  function sg(v, d) {
    d = (d === undefined ? 2 : d);
    if (!has(v)) return '—';
    var s = Math.abs(Number(v)).toFixed(d);
    if (Number(s) === 0) return s;
    return (v > 0 ? '+' : '−') + s;
  }
  function pct(v, d) { return has(v) ? sg(v, d) + '%' : '—'; }
  function epp(v, d) { d = (d === undefined ? 2 : d); return has(v) ? sg(v, d) + 'pp' : '—'; }
  function fn(v, d) { d = (d === undefined ? 2 : d); return has(v) ? Number(v).toFixed(d) : '—'; }
  function cls(v) { return !has(v) ? 'flat' : (v > 0.0005 ? 'up' : (v < -0.0005 ? 'down' : 'flat')); }
  function mini(v, d) { return (!has(v)) ? '—' : (Math.abs(v) < 0.001 ? '0.00' : (v > 0 ? '+' : '−') + Math.abs(v).toFixed(d || 2)); }

  function _tagLum(hex) {
    var m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(String(hex || '').trim());
    if (!m) return null;
    var h = m[1]; if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    var r = parseInt(h.slice(0, 2), 16) / 255, g = parseInt(h.slice(2, 4), 16) / 255, b = parseInt(h.slice(4, 6), 16) / 255;
    function lin(x) { return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); }
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
  }
  function _tagResolveColor(bg) {
    var s = String(bg || '').trim();
    var m = /var\(\s*(--[\w-]+)\s*\)/.exec(s);
    if (m) { try { var cv = getComputedStyle(document.documentElement).getPropertyValue(m[1]).trim(); if (cv) return cv; } catch (e) { /* ignore */ } }
    return s;
  }
  function tagStyle(bg) {
    if (!bg) return '';
    if (String(bg).indexOf('color:') >= 0) return bg;
    var lum = _tagLum(_tagResolveColor(bg));
    var fg = '#fff';
    if (lum !== null) {
      var whiteC = 1.05 / (lum + 0.05), blackC = (lum + 0.05) / 0.05;
      fg = blackC >= whiteC ? '#000' : '#fff';
    }
    return 'background:' + bg + ';color:' + fg;
  }
  function foldSec(title, meta, body, open) {
    return '<details class="fold"' + (open ? ' open' : '') + '><summary><span class="fold-title">' + title + '</span>' + (meta ? '<span class="fold-meta">' + meta + '</span>' : '') + '</summary><div class="fold-body">' + body + '</div></details>';
  }
  function ledgerEvidenceOf(r) {
    var v = String((r && (r.evidence || r.record_kind)) || '').trim();
    if (v === 'replay' || v === 'shadow' || v === 'live_freeze') return v;
    var src = String((r && (r.src || r.source)) || '').trim();
    if (src === 'replay') return 'replay';
    if (src === 'live') return String((r && (r.d || r.valuation_date)) || '').slice(0, 10) >= '2026-12-31' ? 'live_freeze' : 'shadow';
    return 'shadow';
  }
  function ledgerForwardBanner(LG, LSUM) {
    LSUM = LSUM || {};
    var liveRows = (LG || []).filter(function (r) { return ledgerEvidenceOf(r) === 'live_freeze'; });
    var n = (typeof LSUM.live === 'number') ? LSUM.live : liveRows.length;
    var ds = liveRows.map(function (r) { return String(r.d || r.valuation_date || '').slice(0, 10); }).filter(Boolean).sort();
    var fs = LSUM.forward_start || (ds.length ? ds[0] : '');
    var tail = n >= 60 ? ' · 已达 60 个交易日评估门槛' : ' · 尚不足以评估模型';
    return '<div class="ledger-forward">真实前瞻样本：' + n + ' 条' + (fs ? '（' + fs + ' 起）' : '') + tail + '</div>';
  }
  function ledgerEvidenceNote(LSUM) {
    LSUM = LSUM || {};
    return '回放 ' + (LSUM.replay || 0) + ' · 影子 ' + (LSUM.shadow || 0) + ' · 真实前瞻 ' + (LSUM.live || 0);
  }
  function tabSet(id, tabs) {
    var btns = tabs.map(function (t, i) {
      return '<button type="button" role="tab" id="' + id + '-tab-' + i + '" aria-selected="' + (i === 0 ? 'true' : 'false') + '" aria-controls="' + id + '-' + i + '" class="tab-btn' + (i === 0 ? ' on' : '') + '" onclick="__tab(this,\'' + id + '\',' + i + ')">' + t.label + '</button>';
    }).join('');
    var panels = tabs.map(function (t, i) {
      return '<div class="tab-panel' + (i === 0 ? ' on' : '') + '" role="tabpanel" id="' + id + '-' + i + '" aria-labelledby="' + id + '-tab-' + i + '" data-tab-panel="' + id + '-' + i + '">' + t.html + '</div>';
    }).join('');
    return '<div class="tabset" data-tabset="' + id + '"><div class="tabbar" role="tablist">' + btns + '</div>' + panels + '</div>';
  }
  window.__tab = function (btn, id, idx) {
    var root = btn.closest ? btn.closest('[data-tabset]') : null;
    if (!root) return;
    var bs = root.querySelectorAll('.tab-btn'), ps = root.querySelectorAll('.tab-panel');
    for (var i = 0; i < bs.length; i++) { bs[i].classList.toggle('on', i === idx); bs[i].setAttribute('aria-selected', i === idx ? 'true' : 'false'); }
    for (var j = 0; j < ps.length; j++) ps[j].classList.toggle('on', j === idx);
    if (typeof enhanceTables === 'function') setTimeout(enhanceTables, 0);
    setTimeout(function () { CHARTS.forEach(function (c) { try { c.resize(); } catch (e) { /* ignore */ } }); }, 30);
  };
  function statStrip(items, extra) {
    return '<div class="stats ' + (extra || '') + '">' + items.map(function (x) {
      return '<div class="stat"><div class="k">' + x.k + '</div><div class="v ' + (x.c || '') + '">' + x.v + '</div>' + (x.s ? '<div class="s">' + x.s + '</div>' : '') + '</div>';
    }).join('') + '</div>';
  }

  /* ============================================================
     2. 指标与缓存
     ============================================================ */
  function metrics(pred, y, i0, i1) {
    var n = 0, sae = 0, sse = 0, hit = 0, in05 = 0, in1 = 0, me = 0, m2 = 0, maxae = 0;
    var sx = 0, sy = 0, sxx = 0, syy = 0, sxy = 0;
    for (var i = i0; i <= i1; i++) {
      var p = pred[i], a = y[i];
      if (!has(p) || !has(a)) continue;
      var e = p - a;
      n++; sae += Math.abs(e); sse += e * e; me += e; m2 += e * e;
      if (Math.abs(e) <= 1) in1++;
      if (Math.abs(e) <= 0.5) in05++;
      if (Math.abs(e) > maxae) maxae = Math.abs(e);
      if (Math.sign(p) === Math.sign(a)) hit++;
      sx += p; sy += a; sxx += p * p; syy += a * a; sxy += p * a;
    }
    if (!n) return null;
    var mae = sae / n, rmse = Math.sqrt(sse / n);
    var vx = sxx / n - (sx / n) * (sx / n), vy = syy / n - (sy / n) * (sy / n);
    var cov = sxy / n - (sx / n) * (sy / n);
    var corr = (vx > 1e-12 && vy > 1e-12) ? cov / Math.sqrt(vx * vy) : NaN;
    var meanE = me / n;
    var varE = n > 1 ? Math.max((m2 - n * meanE * meanE) / (n - 1), 0) : 0;
    return { n: n, mae: mae, rmse: rmse, hit: hit / n, corr: corr, in05: in05 / n, in1: in1 / n, bias: meanE, maxae: maxae, te: Math.sqrt(varE * 243) };
  }

  function rollMAE(pred, y, win) {
    var out = new Array(pred.length).fill(null);
    var buf = [], sum = 0, nulls = 0;
    for (var i = 0; i < pred.length; i++) {
      var ok = has(pred[i]) && has(y[i]);
      var e = ok ? Math.abs(pred[i] - y[i]) : null;
      buf.push(e);
      if (ok) sum += e; else nulls++;
      if (buf.length > win) { var old = buf.shift(); if (old === null) nulls--; else sum -= old; }
      if (buf.length === win && nulls === 0) out[i] = sum / win;
    }
    return out;
  }

  function g4Of(d) {
    if (GN.live && d === GN.live.valuation_date) return GN.live.g4_calib_pct;
    var gi = (GN.dates || []).indexOf(d);
    if (gi >= 0 && GN.pred && GN.pred.g4) return GN.pred.g4[gi];
    var pi = (P.dates || []).indexOf(d);
    if (pi >= 0 && P.models && P.models.g4) return P.models.g4[pi];
    return null;
  }
  function g4Roll20() {
    // G4 主推近 20 日滚动 MAE（%）
    var p = ((GN.pred || {}).g4) || ((P.models || {}).g4) || [], arrY = (GN.y && GN.y.length ? GN.y : (P.y || [])), errs = [];
    for (var i = p.length - 1; i >= 0 && errs.length < 20; i--) {
      if (has(p[i]) && has(arrY[i])) errs.push(Math.abs(p[i] - arrY[i]));
    }
    if (!errs.length) return null;
    return errs.reduce(function (a, b) { return a + b; }, 0) / errs.length;
  }
  function errOf(a) {
    if (!a || !has(a.y)) return null;
    var g = mainOf(a.d);
    if (has(g)) return g - a.y;
    if (LEARN[a.d] && has(LEARN[a.d].err)) return LEARN[a.d].err;
    if (a.m) {
      if (has(a.m[CHAMP])) return a.m[CHAMP] - a.y;
      if (has(a.m.m5)) return a.m.m5 - a.y;
      if (has(a.m.g4)) return a.m.g4 - a.y;
    }
    return null;
  }
  function predOf(a) {
    var g = mainOf(a.d);
    if (has(g)) return g;
    if (a.m) {
      if (has(a.m[CHAMP])) return a.m[CHAMP];
      if (has(a.m.m5)) return a.m.m5;
      if (has(a.m.g4)) return a.m.g4;
    }
    return null;
  }
  function liveVal() {
    var g = GN.live || {};
    var st = g.status || (LIVE && LIVE.status) || 'pending';
    var bf = st === 'backfilled' && has(g.actual_ret_pct);
    var actual = bf ? g.actual_ret_pct : null;
    var err = bf ? (has(g.err_g4_pct) ? g.err_g4_pct : (has(g.g4_calib_pct) ? g.g4_calib_pct - actual : null)) : null;
    return { status: st, backfilled: bf, actual: actual, actualNav: g.actual_nav, err: err, labelAt: g.label_available_at || '' };
  }

  /* ============================================================
     3. 图表基础设施
     ============================================================ */
  var C = { red: '#B84638', green: '#1C765A', navy: '#1B3329', teal: '#1E5D4A', amber: '#99661D', slate: '#97A19A', indigo: '#74649A', grid: '#E8EBE6', axis: '#CBD3CC', ink: '#17201B', ink2: '#4D5952', ink3: '#7B857E' };
  var FONT = '"Inter","PingFang SC","HarmonyOS Sans SC","Noto Sans SC","Microsoft YaHei",system-ui,-apple-system,sans-serif';
  var TIPBASE = { backgroundColor: '#17201B', borderWidth: 0, padding: [9, 11], textStyle: { color: '#F7F5EE', fontSize: 12 }, extraCssText: 'border-radius:7px;box-shadow:0 8px 22px rgba(16,26,21,.18)' };
  var LEGBASE = { type: 'scroll', textStyle: { color: '#55625B', fontSize: 12 }, itemWidth: 10, itemHeight: 8, icon: 'roundRect', itemGap: 14, pageIconColor: '#226B5A', pageIconSize: 10, pageTextStyle: { color: '#7C877F', fontSize: 12 } };
  function aCssVar(name, fb) {
    try { var v = getComputedStyle(document.documentElement).getPropertyValue(name).trim(); return v || fb; } catch (e) { return fb; }
  }
  function aChartColor(i, fb) { return aCssVar('--chart-' + i, fb); }
  function refreshChartTheme() {
    C.red = aCssVar('--up', '#B84638'); C.green = aCssVar('--down', '#1C765A');
    C.navy = aCssVar('--chart-navy', '#1B3329'); C.teal = aCssVar('--green', '#1E5D4A');
    C.amber = aCssVar('--amber', '#99661D'); C.slate = aChartColor(6, '#97A19A');
    C.indigo = aCssVar('--chart-indigo', '#74649A'); C.grid = aCssVar('--chart-grid', '#E8EBE6');
    C.axis = aCssVar('--chart-axis', '#CBD3CC'); C.ink = aCssVar('--ink', '#17201B');
    C.ink2 = aCssVar('--ink-2', '#4D5952'); C.ink3 = aCssVar('--chart-axis-text', '#7B857E');
    MC.m0 = aCssVar('--model-m0', '#C8CFC9'); MC.m1 = aCssVar('--model-m1', '#97A19A');
    MC.m2 = aCssVar('--model-m2', '#3F8797'); MC.m3 = aCssVar('--model-m3', '#74649A');
    MC.m4 = aCssVar('--model-m4', '#B0782A'); MC.m5 = aCssVar('--model-m5', '#226B5A');
    TIPBASE.backgroundColor = aCssVar('--chart-tooltip-bg', '#17201B');
    TIPBASE.borderColor = aCssVar('--chart-tooltip-border', 'transparent'); TIPBASE.borderWidth = 1;
    TIPBASE.textStyle.color = aCssVar('--chart-tooltip-fg', '#F7F5EE');
    LEGBASE.textStyle.color = aCssVar('--chart-text', '#55625B');
    LEGBASE.pageIconColor = C.teal; LEGBASE.pageTextStyle.color = C.ink3;
  }
  function minusDays(iso, n) {
    var p = iso.split('-');
    var d = new Date(Date.UTC(+p[0], +p[1] - 1, +p[2]) - n * 86400000);
    var mm = d.getUTCMonth() + 1, dd = d.getUTCDate();
    return d.getUTCFullYear() + '-' + (mm < 10 ? '0' : '') + mm + '-' + (dd < 10 ? '0' : '') + dd;
  }
  // 长历史默认只显示最近 30 天（滑块与滚轮仍可看全部历史）
  function monthStartPct(dates) {
    if (!dates || dates.length < 2) return 0;
    var cut = minusDays(dates[dates.length - 1], 30);
    var i = 0;
    while (i < dates.length - 1 && dates[i] < cut) i++;
    if (i > dates.length - 6) i = Math.max(0, dates.length - 6);
    return i / (dates.length - 1) * 100;
  }
  function zoomCfg(dates) {
    var st = monthStartPct(dates);
    return [
      { type: 'inside', start: st, end: 100 },
      { type: 'slider', start: st, end: 100, height: 12, bottom: 4, borderColor: 'transparent', backgroundColor: aCssVar('--paper-2', '#EEF1EC'), fillerColor: aCssVar('--chart-fill', 'rgba(30,93,74,.13)'), handleStyle: { color: C.teal, borderColor: C.teal }, moveHandleStyle: { color: C.teal }, textStyle: { color: C.ink3, fontSize: 12 }, dataBackground: { lineStyle: { color: aCssVar('--line', '#CFD8D1') }, areaStyle: { color: aCssVar('--paper-2', '#E3ECE6') } }, selectedDataBackground: { lineStyle: { color: C.teal }, areaStyle: { color: aCssVar('--green-soft', '#D3E3DA') } } }
    ];
  }

  var CHARTS = [];
  function _escAttr(v) { return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function chartDataTableHtml(opt) {
    try {
      var ax = Array.isArray(opt.xAxis) ? opt.xAxis[0] : opt.xAxis;
      var xs = ax && ax.data;
      var ss = opt.series || [];
      if (!xs || !xs.length || !ss.length) return '';
      var start = xs.length > 200 ? xs.length - 120 : 0;
      var head = '<tr><th class="l">项目</th>' + ss.map(function (s) { return '<th>' + _escAttr(s.name || '') + '</th>'; }).join('') + '</tr>';
      var rows = '';
      for (var i = start; i < xs.length; i++) {
        var row = '<tr><td class="l">' + _escAttr(Array.isArray(xs[i]) ? xs[i][0] : xs[i]) + '</td>';
        for (var j = 0; j < ss.length; j++) {
          var raw = ss[j].data && ss[j].data[i];
          if (raw && typeof raw === 'object') raw = (raw.value !== undefined ? raw.value : '');
          row += '<td>' + (has(raw) ? _escAttr(Number(raw).toFixed(3)) : '—') + '</td>';
        }
        rows += row + '</tr>';
      }
      return '<details class="chart-data"><summary>数据表</summary><div class="tbl-scroll"><table class="tbl"><thead>' + head + '</thead><tbody>' + rows + '</tbody></table></div></details>';
    } catch (e) { return ''; }
  }
  function chart(id, opt) {
    var el = document.getElementById(id);
    if (!el) return null;
    if (!window.echarts) {
      el.className += ' xs';
      el.innerHTML = '<div class="chart-fallback" role="status">图表库未加载（ECharts 离线），下方表格数据仍可查看。</div>' + chartDataTableHtml(opt || {});
      return null;
    }
    try {
      if (opt && opt.tooltip) {
        if (Array.isArray(opt.tooltip)) opt.tooltip.forEach(function (t) { t.confine = true; if (t.axisPointer) t.axisPointer.snap = true; });
        else { opt.tooltip.confine = true; if (opt.tooltip.axisPointer) opt.tooltip.axisPointer.snap = true; }
      }
      if (opt && opt.legend) {
        if (Array.isArray(opt.legend)) opt.legend.forEach(function (l) { l.type = l.type || 'scroll'; });
        else opt.legend.type = opt.legend.type || 'scroll';
      }
      var c = echarts.init(el, null, { devicePixelRatio: Math.min(window.devicePixelRatio || 1, 2) });
      try { c.setOption(opt); } catch (e2) { console.error('chart error', id, e2); el.innerHTML = '<div class="chart-fallback" role="status">该图渲染失败</div>'; return null; }
      CHARTS.push(c);
      if (opt) { var wrap = el.parentNode; var old = wrap && wrap.querySelector ? wrap.querySelector('.chart-data') : null; if (old) old.parentNode.removeChild(old); var html = chartDataTableHtml(opt); if (html) { if (el.insertAdjacentHTML) el.insertAdjacentHTML('afterend', html); else el.parentNode.insertAdjacentHTML('beforeend', html); } }
      return c;
    } catch (e) { console.error('chart error', id, e); el.innerHTML = '<div class="chart-fallback" role="status">该图渲染失败</div>'; return null; }
  }
  function disposeCharts() {
    CHARTS.forEach(function (c) { try { c.dispose(); } catch (e) { /* ignore */ } });
    CHARTS = [];
  }
  var _chartResizeT = null;
  function resizeCharts() {
    clearTimeout(_chartResizeT);
    _chartResizeT = setTimeout(function () { CHARTS.forEach(function (c) { try { c.resize(); } catch (e) { /* ignore */ } }); }, 100);
  }
  window.addEventListener('resize', resizeCharts);
  window.addEventListener('orientationchange', resizeCharts);
  if (window.visualViewport && window.visualViewport.addEventListener) window.visualViewport.addEventListener('resize', resizeCharts);
  if (document.fonts && document.fonts.ready && document.fonts.ready.then) {
    document.fonts.ready.then(function () { CHARTS.forEach(function (c) { try { c.resize(); } catch (e) { /* ignore */ } }); });
  }

  function axCat(data, extra) {
    var o = { type: 'category', data: data, boundaryGap: false, axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 12, hideOverlap: true, interval: 'auto', rotate: 0 } };
    if (extra) Object.assign(o, extra);
    return o;
  }
  function axVal(extra) {
    var o = { type: 'value', axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 12 }, splitLine: { lineStyle: { color: C.grid, type: 'dashed' } }, nameTextStyle: { color: C.ink3, fontSize: 12 } };
    if (extra) Object.assign(o, extra);
    return o;
  }
  function vfpp(v) { return has(v) ? Number(v).toFixed(3) + 'pp' : '—'; }

  /* ============================================================
     4. 视图：总览
     ============================================================ */
  /* ---- G 系列（V0.2.0）：主推 G4、公共样本 PK、全持仓、费率 ---- */
  function navBanner() {
    var ns = D.nav_status || {};
    if (!ns.status || ns.status === 'published') return '';
    var lbl = { not_published_yet: '官方净值待披露', fetch_error: '净值抓取异常', overnight_wait: '官方净值待披露', stale_anchor: '含未回填日', blocked: '净值缺口阻塞' }[ns.status] || ns.status;
    var reasonMap = { awaiting_expected_disclosure_day: '等待预计披露日', not_published_yet: '已过预计时点仍未披露', morning_retry: '次日早间补查', stale_anchor: '披露超期', gap_ge_3_trading_days: '缺口≥3个交易日', fetch_nav_failed: '净值抓取失败', nav_source_blocked: '净值源受阻' };
    var rsn = ns.reason ? (reasonMap[ns.reason] || ns.reason) : '';
    var nrt = ns.next_retry_at ? String(ns.next_retry_at) : '';
    var nrtTxt = nrt ? '，下次检查 ' + nrt.slice(5, 10) + ' ' + nrt.slice(11, 16) : '';
    var exp = ns.expected_disclosure_date ? '，预计 ' + String(ns.expected_disclosure_date).slice(5) + ' 披露' : '';
    var danger = ns.status === 'blocked' || ns.status === 'fetch_error';
    return '<div class="notice' + (danger ? '' : ' info') + '"><span class="notice-mark" aria-hidden="true"></span><div><b>' + lbl + '</b>：目标日 ' + (ns.valuation_date || '—') + exp + '，最新净值 ' + (ns.anchor_nav_date || '—') + (rsn && rsn !== '等待预计披露日' ? '（' + rsn + '）' : '') + nrtTxt + '。</div></div>';
  }
  function gateBanner() {
    var nb = navBanner();
    var f = M.freshness || {};
    if (!f.gate || f.gate === 'pass') return nb;
    var dr = (f.degraded_reasons || []).slice(0, 3).join('；');
    return nb + '<div class="notice"><span class="notice-mark" aria-hidden="true"></span><div><b>数据门控 ' + f.gate + '</b>：' + (dr || '部分来源降级') + '。估算置信度已按数据时效扣分。</div></div>';
  }
  function gnCondStatusHtml(compact) {
    var c = GN.gov && GN.gov.g7 && GN.gov.g7.conditional;
    if (!c) return '';
    var exp = c.experiment || {};
    var nameMap = {
      pinball_not_worse_80: '80% pinball 不劣于旧区间',
      pinball_not_worse_95: '95% pinball 不劣于旧区间',
      monthly_sd_le_0_095: '月度覆盖率标准差 ≤ 0.095',
      monthly_min_ge_0_60: '月度最低覆盖率 ≥ 0.60',
      consecutive_below_0_68_eq_0: '连续两月低于 0.68 次数为 0',
      marginal_80_within_2sigma: '80% 覆盖偏差在 2σ 内',
      marginal_95_within_2sigma: '95% 覆盖偏差在 2σ 内'
    };
    var failed = (c.failed_checks || []).map(function (k) { return nameMap[k] || k; });
    var st = exp.status === 'completed' ? '已完成' : (exp.status || '—');
    var base = '<b>G7 条件覆盖试验</b>：' + (c.label || '—') + '（' + st + ' · 第 ' + (exp.rounds || 1) + ' 轮有限网格 ' + (exp.grid_size || '—') + ' 组）';
    if (compact) return base + '。';
    return base + (failed.length ? '；本基金未通过：' + failed.join('、') : '；本基金硬约束全部通过') + '。';
  }
  function gnLiveCard(date) {
    var g = GN.live;
    if (!g) return '';
    var lv = liveVal(); var bf = lv.backfilled;
    if (date && date !== g.valuation_date) {
      var hv = g4Of(date); if (!has(hv)) return '';
      var hi = (GN.dates || []).indexOf(date);
      var hy = hi >= 0 ? GN.y[hi] : null;
      var he = has(hy) ? hv - hy : null;
      return '<section class="sec">'
        + '<div class="sec-h"><h3>历史回看 · G4 两段校准</h3><span class="meta">净值日 ' + date + ' · 按当日可见信息复现</span></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">' + date + ' 主推估算</span><span class="note">研究回放，非官方净值</span></div>'
        + '<div class="lh-num ' + cls(hv) + '">' + sg(hv, 2) + '<span class="pc">%</span></div>'
        + '<div class="lh-sub">' + (has(hy) ? '官方实际 <b class="' + cls(hy) + '">' + pct(hy) + '</b> · G4 偏差 <b class="' + cls(he) + '">' + epp(he) + '</b>' : '官方净值未披露') + ' · 同日 M5 对照 ' + pct((ATTR[date] || {}).m ? ATTR[date].m.m5 : null) + '</div>'
        + '</div></section>';
    }
    var m = GN.metrics || {};
    var g4 = m['G4_两段校准'] || {}, m5 = m['M5_在线集成'] || {};
    var est = has(g.est_nav_g4) ? g.est_nav_g4 : (has(g.anchor_nav) ? g.anchor_nav * (1 + g.g4_calib_pct / 100) : null);
    var lo = Array.isArray(g.interval_80) ? g.interval_80[0] : (has(g.interval80) ? g.g4_calib_pct - g.interval80 : null);
    var hi = Array.isArray(g.interval_80) ? g.interval_80[1] : (has(g.interval80) ? g.g4_calib_pct + g.interval80 : null);
    var lo95 = Array.isArray(g.interval_95) ? g.interval_95[0] : (has(g.interval95) ? g.g4_calib_pct - g.interval95 : null);
    var hi95 = Array.isArray(g.interval_95) ? g.interval_95[1] : (has(g.interval95) ? g.g4_calib_pct + g.interval95 : null);
    var hasBand = lo !== null && hi !== null;
    var hasBand95 = lo95 !== null && hi95 !== null;
    var loNav = hasBand && has(g.anchor_nav) ? g.anchor_nav * (1 + lo / 100) : null;
    var hiNav = hasBand && has(g.anchor_nav) ? g.anchor_nav * (1 + hi / 100) : null;
    var loNav95 = hasBand95 && has(g.anchor_nav) ? g.anchor_nav * (1 + lo95 / 100) : null;
    var hiNav95 = hasBand95 && has(g.anchor_nav) ? g.anchor_nav * (1 + hi95 / 100) : null;
    var cf = g.confidence || null;
    var conf = cf ? cf.level : '—';
    var warn = cf && cf.warnings && cf.warnings.length ? '<div class="notice" style="margin:10px 0 0"><span class="notice-mark"></span><div>' + cf.warnings.join('；') + '</div></div>' : '';
    var modelRows = [
      ['G4', '两段校准 · 主推', g.g4_calib_pct, g.est_nav_g4, true],
      ['G5', '标准化岭 · 专家池', g.g5_ridge_pct, g.est_nav_g5, false],
      ['G3', '全持仓核心 · 未校准', g.g3_core_pct, null, false]
    ].map(function (r) {
      return '<tr class="' + (r[4] ? 'hl' : '') + '"><td class="l"><b>' + r[0] + '</b> <span class="note">' + r[1] + '</span></td><td class="' + cls(r[2]) + '">' + pct(r[2]) + '</td><td>' + (has(r[3]) ? fn(r[3], 4) : '—') + '</td></tr>';
    }).join('');
    var m5Val = (ATTR[g.valuation_date] || {}).m ? ATTR[g.valuation_date].m.m5 : (g.m5_pct !== undefined ? g.m5_pct : null);
    if (has(m5Val)) modelRows += '<tr><td class="l"><b>M5</b> <span class="note">在线集成 · 对照</span></td><td class="' + cls(m5Val) + '">' + pct(m5Val) + '</td><td>—</td></tr>';
    var fac = g.factor_returns_pct || {};
    var sig = (GN.significance || {}).G4_vs_M5 || {};
    var __yk = Object.keys(GN.by_year || {}).sort(); var __yr = __yk.length ? __yk[__yk.length - 1] : ''; var by26 = (GN.by_year || {})[__yr] || {};
    var gc = g.g4_contrib_pct || null;
    var closure = '';
    if (gc) {
      closure = '<div class="fig"><div class="fig-h"><span class="cap">G4 闭合归因</span><span class="note">合计 ' + sg(g.g4_contrib_sum, 4) + 'pp · 闭合 ' + sg(g.g4_closure_check, 4) + '</span></div>'
        + '<table class="tbl"><thead><tr><th class="l">分项</th><th>贡献</th></tr></thead><tbody>'
        + [['alpha', 'α 截距'], ['beta_core', 'β · G3 核心'], ['gamma_smh', 'γ · SMH'], ['delta_cn', 'δ · 创业板'], ['fee', '费用']].map(function (x) {
          return '<tr><td class="l">' + x[1] + '</td><td class="' + cls(gc[x[0]]) + '">' + epp(gc[x[0]], 3) + '</td></tr>';
        }).join('')
        + '</tbody></table>'
        + (g.comps_pct ? '<div class="note" style="margin-top:8px">G3 构成：' + Object.keys(g.comps_pct).map(function (k) { return k + ' ' + epp(g.comps_pct[k], 3); }).join(' · ') + '</div>' : '')
        + '</div>';
    }
    var tc = (g.top_contrib || []).slice(0, 5);
    var topHtml = tc.length ? '<div class="fig"><div class="fig-h"><span class="cap">持仓贡献 Top 5</span><span class="note">G3 · 季报快照权重漂移</span></div>'
      + '<div class="tbl-scroll"><table class="tbl tbl-fit"><thead><tr><th class="l">证券</th><th>权重</th><th>当日</th><th>贡献</th></tr></thead><tbody>'
      + tc.map(function (x) { return '<tr><td class="l t"><b>' + x.name + '</b> <span class="note">' + x.code + '</span></td><td>' + fn(x.wd_pct, 1) + '%</td><td class="' + cls(x.ret_pct) + '">' + pct(x.ret_pct) + '</td><td class="' + cls(x.contrib_pct) + '">' + epp(x.contrib_pct, 3) + '</td></tr>'; }).join('')
      + '</tbody></table></div></div>' : '';
    var basis = '<div class="kv-grid">'
      + '<div class="kv"><span>生效快照</span><b>' + g.snapshot_asof + ' · 覆盖 ' + fn(g.weights_covered, 2) + '%</b></div>'
      + '<div class="kv"><span>G4 参数</span><b>W=20 · LAG=2</b></div>'
      + '<div class="kv"><span>当前系数 α / β / γ / δ</span><b>' + fn(g.g4_coef.alpha_pct, 2) + '% / ' + fn(g.g4_coef.beta_core, 2) + ' / ' + fn(g.g4_coef.gamma_smh, 2) + ' / ' + fn(g.g4_coef.delta_cn, 2) + '</b></div>'
      + '<div class="kv"><span>样本 MAE（G4/M5）</span><b>' + fn(g4.mae, 3) + ' vs ' + fn(m5.mae, 3) + 'pp</b></div>'
      + '</div>'
      + '<div class="note" style="margin-top:9px">G3 核心：' + pct(g.g3_core_pct) + '（SMH ' + pct(fac.SMH) + ' · QQQ ' + pct(fac.QQQ) + ' · 创业板 ' + pct(fac.ChiNext) + ' · 恒生 ' + pct(fac.HSI) + '），已扣费 ' + fn(g.fee_pct, 4) + '%。G4 用 r<sub>nav</sub>+fee 对 G3 核心、SMH、创业板做滚动校准，当前系数只使用 t−2 及以前已披露净值。公共样本 ' + GN.sample.start + ' → ' + GN.sample.end + '（n=' + GN.sample.n + '），优于 M5 的 DM p=' + fn(sig.dm ? sig.dm.p_value : null, 3) + '；' + (__yr ? __yr + ' 子段 ' : '') + 'G4 ' + fn(by26['G4_两段校准'], 3) + 'pp 对 M5 ' + fn(by26['M5_在线集成'], 3) + 'pp。' + (cf && cf.reasons && cf.reasons.length ? ' 置信依据：' + cf.reasons.join('；') + '。' : '') + '</div>';
    return '<section class="sec">'
      + gateBanner()
      + '<div class="sec-h"><h3>G4 两段校准 · 主推估算</h3><span class="meta">净值日 ' + g.valuation_date + ' · 锚定 ' + g.anchor_nav_date + ' 官方净值 ' + fn(g.anchor_nav, 4) + ' · ' + (bf ? '已回填官方净值' : '待官方净值') + '</span></div>'
      + '<div class="live-top">'
      + '  <div>'
      + '    <div class="lh-tag">T 日涨跌幅估算 · 80% / 95% 区间</div>'
      + '    <div class="lh-num ' + cls(g.g4_calib_pct) + '">' + sg(g.g4_calib_pct, 2) + '<span class="pc">%</span></div>'
      + '    <div class="lh-sub">估算净值 <b>' + fn(est, 4) + '</b> · 置信等级 <b>' + conf + '</b></div>'
      + '    <div class="lh-status">'
      +        (bf ? '<span class="hero-pill ok">已回填官方净值</span><span>官方实际 <b class="' + cls(lv.actual) + '">' + pct(lv.actual) + '</b></span><span>G4 偏差 <b class="' + cls(lv.err) + '">' + epp(lv.err) + '</b></span>' : '<span class="hero-pill">待官方净值</span><span>研究估算，非官方净值</span>')
      + '    </div>'
      + '    <div class="kv-grid" style="margin-top:12px">'
      + '      <div class="kv"><span>80% 区间</span><b>' + (hasBand ? pct(lo) + ' ~ ' + pct(hi) : '—') + '</b></div>'
      + '      <div class="kv"><span>80% 净值区间</span><b>' + (hasBand && loNav !== null ? fn(loNav, 4) + ' ~ ' + fn(hiNav, 4) : '—') + '</b></div>'
      + '      <div class="kv"><span>95% 区间</span><b>' + (hasBand95 ? pct(lo95) + ' ~ ' + pct(hi95) : '—') + '</b></div>'
      + '      <div class="kv"><span>95% 净值区间</span><b>' + (hasBand95 && loNav95 !== null ? fn(loNav95, 4) + ' ~ ' + fn(hiNav95, 4) : '—') + '</b></div>'
      + '    </div>'
      + warn
      + '  </div>'
      + '  <div>'
      + '    <table class="tbl"><thead><tr><th class="l">模型</th><th>T 日估算</th><th>估算净值</th></tr></thead><tbody>' + modelRows + '</tbody></table>'
      + '    <div class="note" style="margin-top:8px">' + (g.g7_method ? g.g7_method + '。' : 'G7 区间不可用。') + ' ' + gnCondStatusHtml(true) + '</div>'
      + '  </div>'
      + '</div>'
      + ((closure || topHtml) ? '<div class="g g-2 mt">' + closure + topHtml + '</div>' : '')
      + foldSec('估算依据与参数', '快照 ' + g.snapshot_asof + ' · 公告 ' + g.snapshot_published, basis, false)
      + '</section>';
  }

  function gnCovBlock() {
    var g7 = GN.gov && GN.gov.g7;
    if (!g7 || !g7.coverage) return '';
    var c = g7.coverage;
    var m80 = c['0.8'].monthly || [], m95 = c['0.95'].monthly || {};
    var mono = c['0.8'].monthly || [];
    var rows = mono.map(function (x, i) {
      var y = (c['0.95'].monthly || [])[i] || {};
      return '<tr><td class="l">' + x.month + '</td><td>' + x.n + '</td><td>' + fn(x.cov * 100, 1) + '%</td><td>' + fn((y.cov || 0) * 100, 1) + '%</td></tr>';
    }).join('');
    var head = '<tr><td class="l t"><b>80% 区间</b> 名义 80%：实测 <b>' + fn(c['0.8'].empirical * 100, 1) + '%</b>（' + sg(c['0.8'].dev_pp, 1) + 'pp）；60 日滚动中位偏差 ' + fn(c['0.8'].rolling60_median_dev_pp, 1) + 'pp</td>'
      + '<td class="l t"><b>95% 区间</b> 名义 95%：实测 <b>' + fn(c['0.95'].empirical * 100, 1) + '%</b>（' + sg(c['0.95'].dev_pp, 1) + 'pp）；60 日滚动中位偏差 ' + fn(c['0.95'].rolling60_median_dev_pp, 1) + 'pp</td></tr>';
    var condHtml = gnCondStatusHtml(false);
    return '<div class="sec mt"><div class="sec-h"><span class="no">G7</span><h3>区间覆盖率检验（K=' + g7.K + '，LAG=2）</h3><span class="meta">历史滚动验证期逐日滚动，不在当天使用当天残差</span></div>'
      + (condHtml ? '<div class="note" style="margin:0 0 8px">' + condHtml + '</div>' : '')
      + '<div class="tbl-wrap"><table class="tbl"><tbody>' + head + '</tbody></table>'
      + '<div class="tbl-foot">' + (c.monthly_note || '') + ' 80%/95% 整体覆盖率偏差均 ≤±3pp 门槛。</div></div>'
      + '<div class="tbl-wrap mt"><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">月份</th><th>交易日</th><th>80% 覆盖</th><th>95% 覆盖</th></tr></thead><tbody>' + rows + '</tbody></table></div></div></div>';
  }

  function gnPkBlock() {
    if (!GN.metrics) return '';
    var order = ['G1_M1合同基准代理', 'G2_M2前十大穿透', 'M3_纯因子', 'M4_因子+信号', 'M5_在线集成', 'G3_全持仓核心', 'G4_两段校准', 'G5_标准化岭'];
    if (!IS_LEGACY && GN.metrics['G6_在线专家集成']) order.push('G6_在线专家集成');
    var avail = order.filter(function (k) { var x = GN.metrics[k]; return x && !x.unavailable && has(x.mae); });
    var best = {};
    avail.forEach(function (k) {
      ['mae', 'rmse', 'p95_abs', 'bias'].forEach(function (f) { if (!has(best[f]) || GN.metrics[k][f] < best[f]) best[f] = GN.metrics[k][f]; });
      ['hit', 'within_0.5pp', 'corr'].forEach(function (f) { if (!has(best[f]) || GN.metrics[k][f] > best[f]) best[f] = GN.metrics[k][f]; });
    });
    var mainCn = KEY2CN_MAP[CHAMP] || '';
    var rows = order.map(function (k) {
      var x = GN.metrics[k] || {};
      if (x.unavailable || !has(x.mae)) {
        return '<tr class="mut-row"><td class="l t">' + k.replace('_', ' · ') + ' <span class="v3-badge">暂无指标</span></td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td></tr>';
      }
      return '<tr class="' + (k === mainCn ? 'hl' : '') + '"><td class="l t">' + k.replace('_', ' · ') + (k === mainCn ? ' <span class="v3-badge v3-b-main">主推</span>' : '') + '</td>'
        + '<td class="' + (x.mae === best.mae ? 'best' : '') + '">' + fn(x.mae, 3) + '</td>'
        + '<td class="' + (x.rmse === best.rmse ? 'best' : '') + '">' + fn(x.rmse, 3) + '</td>'
        + '<td>' + fn(x.bias, 3) + '</td>'
        + '<td class="' + (x.hit === best.hit ? 'best' : '') + '">' + fn(x.hit * 100, 1) + '%</td>'
        + '<td class="' + (x['within_0.5pp'] === best['within_0.5pp'] ? 'best' : '') + '">' + fn(x['within_0.5pp'] * 100, 1) + '%</td>'
        + '<td class="' + (x.corr === best.corr ? 'best' : '') + '">' + fn(x.corr, 3) + '</td>'
        + '<td>' + fn(x.p95_abs, 3) + '</td></tr>';
    }).join('');
    var g6m = (GN.gov && GN.gov.g6) ? GN.gov.g6.metrics : null;
    if (g6m) rows += '<tr><td class="l t">G6 · 在线专家集成（影子）</td><td>' + fn(g6m.mae, 3) + '</td><td>' + fn(g6m.rmse, 3) + '</td><td>' + fn(g6m.bias, 3) + '</td><td>' + fn(g6m.hit * 100, 1) + '%</td><td>' + fn(g6m['within_0.5pp'] * 100, 1) + '%</td><td>' + fn(g6m.corr, 3) + '</td><td>' + fn(g6m.p95_abs, 3) + '</td></tr>';
    var sig = GN.significance || {};
    var srows = Object.keys(sig).map(function (k) {
      var d = sig[k].dm, b = sig[k].boot;
      return '<tr><td class="l">' + k.replace('_vs_', ' vs ') + '</td><td>' + fn(d.mean_diff_pp, 3) + '</td><td>' + fn(d.dm_stat, 2) + '</td><td>' + fn(d.p_value, 4) + '</td><td>' + fn(b.ci_lo, 3) + ' ~ ' + fn(b.ci_hi, 3) + '</td><td>' + fn(b.prob_better * 100, 1) + '%</td></tr>';
    }).join('');
    var yr = GN.by_year || {};
    var __yrs = Object.keys(yr).sort();
    var ycols = IS_LEGACY ? ['M5_在线集成', 'G3_全持仓核心', 'G4_两段校准', 'G5_标准化岭'] : ['G2_M2前十大穿透', 'G3_全持仓核心', 'G4_两段校准', 'G5_标准化岭', 'G6_在线专家集成'];
    var ycolsLabels = IS_LEGACY ? ['M5', 'G3', 'G4', 'G5'] : ['M2', 'G3', 'G4', 'G5', 'G6'];
    var yrows = __yrs.map(function (y) {
      var r = yr[y] || {};
      return '<tr><td class="l">' + y + '（n=' + (r.n || 0) + '）</td>' + ycols.map(function (c) { return '<td>' + fn(r[c], 3) + '</td>'; }).join('') + '</tr>';
    }).join('');
    var sens = GN.sensitivity || {};
    var wrows = Object.keys(sens.W || {}).map(function (k) { return '<tr><td class="l">W=' + k + '</td><td>' + fn(sens.W[k], 3) + '</td></tr>'; }).join('');
    var frows = Object.keys(sens.factors || {}).map(function (k) { return '<tr><td class="l">' + k + '</td><td>' + fn(sens.factors[k], 3) + '</td></tr>'; }).join('');
    var lrows = Object.keys(sens.lag || {}).map(function (k) {
      return '<tr' + (k === '0' ? ' style="background:var(--red-bg,#F7E7E3)"' : '') + '><td class="l">LAG=' + k + (k === '0' ? ' ⚠ 同日净值可见（前视，禁止实盘）' : '') + '</td><td>' + fn(sens.lag[k], 3) + '</td></tr>';
    }).join('');
    var pkSample = M.metrics_window || (IS_LEGACY ? (GN.sample || {}) : (metricSample(GN.metrics[order[2]] || GN.metrics['G4_两段校准'] || {}) || GN.sample || {}));
    var bestName = '';
    avail.forEach(function (k) { if (GN.metrics[k].mae === best.mae) bestName = k.replace('_', ' · '); });
    var foot = IS_LEGACY
      ? 'G1=原 M1 合同基准代理复刻，G2=原 M2 前十大穿透，G3 全持仓重建核心，G4 两段式滚动校准（W=20、LAG=2），G5 标准化因子扩展岭回归（正约束、α=5）。加粗为列最优；方向命中与 ±0.5pp 命中均来自 walk-forward 回放样本，不等于真实前瞻（真实前瞻见模型调整页台账）。<b>G4 在公共样本 MAE 最低，且最近年度子段与极端日（|实际| 前 5%）均优于 M5，按方案第 9 章门槛升为主推；G5 留作专家池，不替换主推。</b>'
      : '当前基金主推为 <b>' + championLabel() + '</b>；MAE 最低：' + (bestName || '—') + '。M3 / M4 / M5 / G6 均已建模并纳入同口径验证；G6 为 challenger，G7 提供区间；经理研究作为独立研究层展示。方向命中与 ±0.5pp 命中均来自 walk-forward 回放样本，不等于真实前瞻（真实前瞻见模型调整页台账）。';
    var body = ''
      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl"><thead><tr><th>模型</th><th>MAE</th><th>RMSE</th><th>平均偏差</th><th>方向命中<small style="font-weight:400"> · walk-forward 回放</small></th><th>±0.5pp 命中</th><th>相关</th><th>|误差| P95</th></tr></thead><tbody>' + rows + '</tbody></table></div>'
      + '  <div class="tbl-foot">' + foot + '</div></div>'
      + '<div class="g g-2 mt">'
      + '  <div class="fig"><div class="fig-h"><span class="cap">显著性检验：MAE 差（正=前者更优）</span><span class="note">DM（Newey–West lag=5）+ 5 日块状 bootstrap 2000 次</span></div>'
      + (srows ? '<div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">比较</th><th>MAE 差 pp</th><th>DM 统计量</th><th>p 值</th><th>95% CI</th><th>更优概率</th></tr></thead><tbody>' + srows + '</tbody></table></div>' : '<div class="v3-empty">暂无 DM / bootstrap 显著性检验结果；当前仅输出 MAE、RMSE、命中率等基础指标。</div>')
      + '</div>'
      + '  <div class="fig"><div class="fig-h"><span class="cap">分年度 MAE（同口径）</span><span class="note">' + (pkSample.start ? pkSample.start + ' → ' + pkSample.end : '—') + '</span></div>'
      + '    <div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">年度</th>' + ycolsLabels.map(function (x) { return '<th>' + x + '</th>'; }).join('') + '</tr></thead><tbody>' + (yrows || '<tr><td colspan="5" class="l t">暂无分年度指标</td></tr>') + '</tbody></table></div></div>'
      + '</div>';
    if (wrows || frows || lrows) {
      body += '<div class="g g-2 mt">'
        + '  <div class="fig"><div class="fig-h"><span class="cap">敏感性：G4 窗口 W</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">参数</th><th>MAE</th></tr></thead><tbody>' + (wrows || '<tr><td colspan="2" class="l t">暂无</td></tr>') + '</tbody></table></div></div>'
        + '  <div class="fig"><div class="fig-h"><span class="cap">敏感性：因子集 / 标签滞后</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">参数</th><th>MAE</th></tr></thead><tbody>' + (frows || '') + (lrows || '') + ((frows || lrows) ? '' : '<tr><td colspan="2" class="l t">暂无</td></tr>') + '</tbody></table></div></div>'
        + '</div>';
    } else if (!IS_LEGACY) {
      body += '<div class="note" style="margin-top:10px">当前基金未生成窗口 / 因子集 / LAG 敏感性网格；已展示全量验证窗口模型 PK 与分年度 MAE。</div>';
    }
    body += gnCovBlock();
    return '<details class="fold"><summary><span class="fold-title">' + (IS_LEGACY ? '公共样本 PK 与稳健性检验（全量窗口）' : '全量验证窗口模型 PK 与稳健性检验') + '</span><span class="fold-meta">' + ((pkSample.short_label || pkSample.label || '全量窗口') + (pkSample.start ? ' · ' + pkSample.start + ' → ' + pkSample.end + ' · n=' + pkSample.n : ' · —')) + ' · 单位 pp</span></summary><div class="fold-body">' + body + '</div></details>';
  }

  function holdingsBlock() {
    var snaps = GN.snapshots || [];
    if (!snaps.length) return '';
    var srows = snaps.slice().reverse().map(function (s) {
      var top = (s.top5 || []).map(function (x) { return x[1] + ' ' + fn(x[2], 1) + '%'; }).join('、');
      return '<tr class="' + (s.asof === '2026-06-30' ? 'hl' : '') + '"><td class="l">' + s.asof + '</td><td>' + s.n + '</td><td>' + (s.page_confirmed || 0) + ' 条</td><td class="l t sm">' + top + '</td></tr>';
    }).join('');
    var cur = snaps.filter(function (s) { return s.rows; })[0];
    var n = cur ? cur.rows.length : 0;
    var rrows = cur ? cur.rows.map(function (r, i) {
      var pg = (cur.row_pages && cur.row_pages[i]) || [null, 'low', '0'];
      return '<tr><td class="l">' + r[0] + '</td><td class="l">' + r[1] + '</td><td>' + r[2] + '</td><td>' + fn(r[3], 2) + '%</td><td>' + (pg[0] || '—') + '</td><td>' + pg[1] + '</td></tr>';
    }).join('') : '';
    return '<section class="sec">'
      + foldSec('全持仓 ' + snaps.length + ' 期（中报 / 年报）与勾稽', '2022-06-30 → 2026-06-30 · 仅正权重持仓', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep tbl-wide"><thead><tr><th>报告期</th><th>正权重只数</th><th>页码可核验</th><th class="l">前 5 大（占净值）</th></tr></thead><tbody>' + srows + '</tbody></table></div>'
      + '    <div class="tbl-foot">' + snaps.length + ' 期均与报告国别合计勾稽通过（偏差 ≤ 0.34pp）；季报仅披露前十大，2026Q3 前十占净值 45.02%。页码仅 2025 年报 / 2026 中报可按原文核验（共 ' + snaps.reduce(function (a, s) { return a + (s.page_confirmed || 0); }, 0) + ' 条），其余期如实标注 medium / low。</div></div>'
      + (cur ? '<div style="margin-top:10px"><button class="btn" onclick="__gnFull()">展开 2026-06-30 全部 ' + n + ' 只持仓 →</button></div>'
        + '<div id="gn-full" class="gn-modal" hidden role="dialog" aria-modal="true" aria-labelledby="gn-full-title" onclick="if(event.target===this)__gnClose()"><div class="gn-sheet"><button class="gn-close" aria-label="关闭全持仓弹窗" onclick="__gnClose()">关闭</button><h4 id="gn-full-title">2026-06-30 全持仓（正权重 ' + n + ' 只）</h4><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">代码</th><th class="l">名称</th><th>市场</th><th>占净值</th><th>原文页码</th><th>置信</th></tr></thead><tbody>' + rrows + '</tbody></table></div></div></div>' : ''), false)
      + '</section>';
  }

  function feeBlock() {
    var sh = GN.shares || [], fe = GN.fees || [];
    if (!sh.length && !fe.length) return '';
    var shRows = sh.map(function (r) { return '<tr><td class="l">' + r.share_class + '</td><td>' + r.code + '</td><td>' + r.currency + '</td><td class="l t sm">' + (r.note || '') + '</td></tr>'; }).join('');
    var feRows = fe.map(function (r) {
      return '<tr><td class="l">' + r.share_class + '</td><td>' + r.fee_item + '</td><td>' + fn(Number(r.annual_rate) * 100, 2) + '%</td><td class="l sm">' + (r.effective_from || '—') + (r.effective_to ? ' → ' + r.effective_to : '') + '</td><td class="l t sm">' + (r.note || '') + '</td></tr>';
    }).join('');
    return '<section class="sec">'
      + foldSec('份额类别与费率', '基金合同 §15 · 招募说明书 · 2026-12-29 公告', '<div class="g g-2">'
        + '<div class="fig"><div class="fig-h"><span class="cap">份额类别</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">类别</th><th>代码</th><th>币种</th><th class="l">说明</th></tr></thead><tbody>' + shRows + '</tbody></table></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">费率表（年化）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">类别</th><th>费用项</th><th>年费率</th><th class="l">生效区间</th><th class="l">说明</th></tr></thead><tbody>' + feRows + '</tbody></table></div></div>'
        + '</div>'
        + '<div class="note" style="margin-top:8px">回测口径：A 类合计 1.40%/年，按 1.40%/365 × 自然日天数逐日扣减。T 类（030425）2026-11-30 生效：管理 0.72% + 托管 0.20%；销售服务费 0.40%/年，2026-11-30 至 2026-12-31（含）优惠 0%，2027-01-01 起恢复 0.40%。</div>', false)
      + '</section>';
  }

  var __gnPrevFocus = null;
  window.__gnFull = function () {
    var el = document.getElementById('gn-full'); if (!el) return;
    __gnPrevFocus = document.activeElement; el.hidden = false;
    document.body.style.overflow = 'hidden';
    var btn = el.querySelector('.gn-close'); if (btn) btn.focus();
  };
  window.__gnClose = function () {
    var el = document.getElementById('gn-full'); if (!el) return;
    el.hidden = true; document.body.style.overflow = '';
    if (__gnPrevFocus && __gnPrevFocus.focus) __gnPrevFocus.focus();
  };
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape' && e.key !== 'Esc') return;
    var el = document.getElementById('gn-full');
    if (el && !el.hidden) { window.__gnClose(); return; }
  });

  /* ============================================================
     8.5 视图：基金经理研究（W10 / MR1–MR7）
     ============================================================ */
  var MGR_TABS = ['产品与风格', '同门对比', '香港产品', '投资主题', '研究底稿'];
  function mgrEmpty(title, meta, reason) {
    return '<section class="sec" style="margin-top:0"><div class="sec-h"><h3>' + title + '</h3><span class="meta">' + meta + '</span></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">模块状态</span><span class="note">不伪造结论</span></div>'
      + '<div class="note" style="line-height:1.8">' + reason + '</div></div></section>';
  }
  function renderManagerConsole(panels) {
    var tabs = MGR_TABS.map(function (label, i) {
      var p = panels && panels[i];
      var body = p && typeof p === 'object' ? p.html : p;
      return { label: label, html: body || mgrEmpty(label, '暂无数据', '本基金暂无该模块数据；接入后将自动展示。') };
    });
    return { html: tabSet('mgr-tabs', tabs), mount: function () {} };
  }

  function managerPanelsGeneric() {
    if (D && D.research && window.FV && window.FV.managerPanels) {
      var ps = window.FV.managerPanels(D.research);
      if (ps && ps.length) return ps;
    }
    return [mgrEmpty('经理研究', '暂无数据', '本基金暂无经理研究数据。'), '', '', '', ''];
  }

  function managerPanels012920() {
    var mg = GN.manager || {};
    var master = mg.master || {}, outlook = mg.outlook || {}, style = mg.style || {};
    if (!master.funds || !master.funds.length) {
      return ['<div class="fig">经理研究数据尚未生成，请先运行 <code class="inline">src/build_manager.py</code>。</div>', '', '', '', ''];
    }
    var r4 = GN.r4 || null;
    var m = master.manager || {};
    var nClass = 0;
    master.funds.forEach(function (f) { nClass += (f.classes || []).length; });
    var tags = (style.tags || []).map(function (t) { return '<span class="tag" style="background:var(--chip-blue-bg);color:var(--chip-blue-fg);margin:0 6px 6px 0">' + t + '</span>'; }).join('');
    function v2(x, suf) { return (x === null || x === undefined) ? '—' : fn(x, 2) + (suf || ''); }

    var fsx = (GN.r5 || {}).freshness || {};
    function latestD(f) {
      if (f.id === '012920') return fsx.nav_012_latest || '—';
      if (f.id === 'LU3410895810') return fsx.hk_master_nav_latest || '—';
      if (f.id === 'HK0001370094') return fsx.hk_feeder_nav_latest || '—';
      return (fsx.sibling_nav_latest || {})[f.id] || '—';
    }
    var frows = master.funds.map(function (f) {
      var cls = (f.classes || []).map(function (c) { return c.code + '<small>（' + c.cls + '）</small>'; }).join('<br>');
      var hk = f.market.indexOf('香港') === 0;
      var stTxt = f.status || '', stShort = stTxt, stRest = '';
      if (hk) {
        var cut = stTxt.indexOf('：');
        if (cut < 0) cut = stTxt.indexOf('（');
        if (cut < 0) cut = stTxt.length;
        stShort = stTxt.slice(0, cut);
        stRest = stTxt.slice(cut).replace(/^[：:（(]/, '').replace(/）$/, '');
      }
      var stTag = hk ? '<span class="tag" style="background:' + (stShort.indexOf('部分') === 0 ? 'var(--q-warn-bg);color:var(--q-warn-fg)' : 'var(--q-good-bg);color:var(--q-good-fg)') + '">' + stShort + '</span>' : '';
      return '<tr class="' + (f.id === '012920' ? 'hl' : '') + '"><td class="l t"><b>' + f.name + '</b><br><span class="note">' + f.id + ' · ' + f.type + '</span></td>'
        + '<td class="l sm">' + f.market + '<br>' + f.role + '</td>'
        + '<td class="l sm">' + cls + '</td>'
        + '<td>' + (f.inception || '—') + '</td><td>' + latestD(f) + '</td>'
        + '<td class="l sm">' + f.disclosure + '</td>'
        + '<td class="l sm">' + stTag + (hk ? '<span class="note">' + (stRest || '—') + '</span>' : f.status) + '<br><span class="note">' + (f.source || '') + (f.fee ? ' · ' + f.fee : '') + (f.size_usd_yi ? ' · 规模 ' + f.size_usd_yi + ' 亿美元' : '') + '</span></td></tr>';
    }).join('');

    var rp = (outlook.reports || []).slice().reverse();
    var orows = rp.map(function (r) {
      var th = (r.themes || []).slice(0, 6).map(function (t) { return '<span class="tag" style="background:var(--chip-blue-bg);color:var(--chip-blue-fg);margin:0 4px 4px 0">' + t.t + ' ×' + t.n + '</span>'; }).join('');
      var q = (r.quotes || []).map(function (x) { return '「' + x + '」'; }).join('<br>');
      return '<tr><td class="l t"><b>' + r.label + '</b><br><span class="note">' + r.published + ' · ' + r.file + '</span></td>'
        + '<td class="l">' + th + '<div class="note" style="margin-top:6px">' + q + '</div></td></tr>';
    }).join('');

    var cons = (style.consistency || []).map(function (c) {
      return '<tr><td class="l">' + c.theme + '</td><td>' + fn(c.w, 2) + '%</td><td><span class="tag" style="background:' + (c.verdict === '一致' ? 'var(--q-good-bg);color:var(--q-good-fg)' : (c.verdict === '部分一致' ? 'var(--q-warn-bg);color:var(--q-warn-fg)' : 'var(--q-poor-bg);color:var(--q-poor-fg)')) + '">' + c.verdict + '</span></td><td class="l sm">' + c.note + '</td></tr>';
    }).join('');

    var conc = (style.concentration || []).slice().reverse().slice(0, 6).map(function (x) {
      return '<tr><td class="l">' + x.d + '</td><td>' + fn(x.top10, 2) + '%</td><td>' + fn(x.eq, 2) + '%</td></tr>';
    }).join('');
    var cty = (style.countries || []).slice(-1)[0] || { v: {} };
    var ctyRows = Object.keys(cty.v).map(function (k) { return '<tr><td class="l">' + k + '</td><td>' + fn(cty.v[k], 2) + '%</td></tr>'; }).join('');
    var turn = (style.turnover || []).slice().reverse().slice(0, 6).map(function (x) { return '<tr><td class="l">' + x.d + '</td><td>' + x.overlap + ' / 10</td><td>' + fn(x.kept * 100, 0) + '%</td></tr>'; }).join('');
    var fc = style.factor && style.factor.coef ? style.factor.coef : null;

    var kev = (GN.gov && GN.gov.key_events) || null;
    var banner = kev ? '<div class="fig" style="margin-bottom:12px;border-left:3px solid var(--amber)"><div class="note" style="line-height:1.75"><b>关键人 / 产品事件（MR7）：</b>' + kev.alert_banner + '<br><span class="note">监控项：' + (kev.watch || []).join('；') + '</span></div></div>' : '';
    var enterTxt = (r4 && r4.mr6 && r4.mr6.verdict.promote_to_challenger)
      ? '影子挑战者<small>同门篮子 COHORT_T 过 MR6 门槛，challenger 影子运行；主推仍 G4</small>'
      : '否<small>经理 / 同门 / 文本信号未过 MR6 门槛，只展示</small>';

    // ---- V0.4.0 同门画像（MR2）
    var sibBlock = '';
    if (r4) {
      var pf = r4.mr2.per_fund || [];
      var sibRows = pf.map(function (f) {
        var ob = (r4.mr2.overlap_by_fund || {})[f.code] || {};
        var top = (f.top_theme || []).slice(0, 5).map(function (t) { return t.name + ' ' + fn(t.pct_nav, 1) + '%'; }).join('、');
        return '<tr><td class="l t"><b>' + f.name + '</b><br><span class="note">' + f.code + ' · ' + f.periods + ' 期季报</span></td>'
          + '<td>' + fn(f.cr10_mean, 1) + '% / <b>' + fn(f.cr10_last, 1) + '%</b></td>'
          + '<td>' + fn(f.turnover_proxy_mean * 100, 0) + '%</td>'
          + '<td>' + fn(ob.mean_shared, 2) + ' 只<small>（占 012920 前十 ' + fn(ob.mean_target_weight, 1) + '%）</small></td>'
          + '<td class="l sm">' + top + '</td></tr>';
      }).join('');
      var pw = r4.mr2.pairwise || {};
      var pwTxt = Object.keys(pw).map(function (k) {
        var x = pw[k]; return k.replace('_vs_', ' ↔ ') + ' 平均重合 <b>' + fn(x.mean_shared, 2) + '/10</b>（最高 ' + x.max + '，最新 ' + x.last + '）';
      }).join('；');
      var pp = (r4.perf && r4.perf.periods) || [['ytd', '年初至今'], ['1y', '近 1 年'], ['hk', '香港产品成立起']];
      var perfRows = (r4.perf && r4.perf.rows || []).map(function (x) {
        return '<tr' + (x.code === '012920' ? ' class="hl"' : '') + '><td class="l t"><b>' + x.name + '</b><br><span class="note">' + x.code + '</span></td>'
          + '<td class="' + (x.ytd > 0 ? 'up' : (x.ytd < 0 ? 'dn' : '')) + '">' + v2(x.ytd, '%') + '</td>'
          + '<td class="' + (x['1y'] > 0 ? 'up' : (x['1y'] < 0 ? 'dn' : '')) + '">' + v2(x['1y'], '%') + '</td>'
          + '<td class="' + (x.hk > 0 ? 'up' : (x.hk < 0 ? 'dn' : '')) + '">' + v2(x.hk, '%') + '</td></tr>';
      }).join('');
      sibBlock = ''
        + '<div class="fig mt"><div class="fig-h"><span class="cap">同门三只基金画像（2023Q1–2026Q3 · 15 期季报前十，东财公开披露）</span><span class="note">均经官网接口核验现由郑希管理</span></div>'
        + '<div class="tbl-scroll"><table class="tbl tbl-keep tbl-wide"><thead><tr><th class="l">同门基金</th><th>前十占净值<br>均值 / 最新</th><th>前十留存<br>（换手代理）</th><th>与 012920 平均重叠</th><th class="l">最新重仓（2026-09-30）</th></tr></thead><tbody>' + sibRows + '</tbody></table></div>'
        + '<div class="tbl-foot">两两重合：' + pwTxt + '。001513 与 010013 近乎同一组合（同一经理、A 股信息产业/AI 硬件主线），506002 偏科创板、与前者差异大；012920 与同门只在 A 股算力硬件（中际旭创、新易盛、沪电股份）上有交集，主体仓位在海外半导体/AI 硬件。</div></div>'
        + '<div class="fig mt"><div class="fig-h"><span class="cap">同门与香港产品业绩对比（本币、未换算汇率）</span><span class="note">起点不同收益不可直接横比；香港主基金/联接成立晚，跨期为空</span></div>'
        + '<div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">基金 / 份额</th><th>' + pp[0][1] + '</th><th>' + pp[1][1] + '</th><th>' + pp[2][1] + '</th></tr></thead><tbody>' + perfRows + '</tbody></table></div>'
        + '<div class="tbl-foot">本币口径的跨基金收益仅作背景，起点不同、市场不同，不能当作 012920 的标签；模型只从中提取持仓重叠与经理 A 股观点信号。</div></div>';
    }

    // ---- V0.4.0 香港影子（MR4）
    var hkBlock = '';
    if (r4 && r4.mr4) {
      var h = r4.mr4;
      var hkTop = (h.top10 || []).map(function (x) {
        return '<tr><td>' + x.rank + '</td><td class="l"><b>' + x.name + '</b><br><span class="note">' + x.code + '</span></td><td>' + fn(x.weight, 2) + '%</td></tr>';
      }).join('');
      var regTxt = Object.keys(h.region || {}).map(function (k) { return k + ' <b>' + fn(h.region[k], 2) + '%</b>'; }).join(' · ');
      var secTxt = Object.keys(h.sector || {}).filter(function (k) { return k !== '注'; }).map(function (k) { return k + ' ' + fn(h.sector[k], 2) + '%'; }).join(' · ');
      var cm = h.commentary || {};
      var cmHtml = [['市场回顾', cm.market], ['组合定位', cm.positioning], ['11 月调整', cm.adjustment], ['市场展望', cm.outlook]].map(function (x) {
        return '<div style="margin-top:6px"><b>' + x[0] + '：</b>' + (x[1] || '') + '</div>';
      }).join('');
      var ovl = h.overlap || {};
      var ovlFull = (ovl.with_012920_full_2026_06_30 || []).map(function (x) { return x.name_cn + ' ' + fn(x.pct_nav, 2) + '%'; }).join('、') || '无';
      var hp = h.performance || {};
      var fp = h.feeder_perf || {};
      hkBlock = ''
        + '<div class="fig"><div class="fig-h"><span class="cap">主基金月报（2026-11-30，成立以来第 4 个月）</span><span class="note">易方达（香港）官网 PDF · 图表文字层缺失，人工放大逐项校对</span></div>'
        + '<div class="g g-2" style="margin-top:8px">'
        + '  <div><div class="note" style="margin-bottom:6px"><b>前十大（% 净值）</b></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th>#</th><th class="l">持仓</th><th>权重</th></tr></thead><tbody>' + hkTop + '</tbody></table></div></div>'
        + '  <div><div class="note" style="margin-bottom:6px"><b>地区分布：</b>' + regTxt + '</div>'
        + '    <div class="note" style="margin-bottom:6px"><b>行业：</b>' + secTxt + '</div>'
        + '    <div class="note" style="line-height:1.7"><b>结构解读：</b>前十大中仅 7 只为股票（合计约 27.0%），另含 2 只美国国库券 18.48% 与汇丰美元流动基金 4.26%，现金/短债缓冲约 22.7%；股票篮子以美股大盘 AI/消费/医药为主（MSFT、AMZN、NET、KO、V、TMO、COHR），与 012920 的高集中半导体算力结构差异明显。成立 4 个月、规模 0.96 亿美元，建仓期与低仓位会稀释与 012920 的联动。</div>'
        + '    <div class="note" style="margin-top:8px;line-height:1.7"><b>01/21–02/11 美债：</b>2026-11-30 报表口径为短债现金管理，不参与股票风格暴露。</div></div>'
        + '</div></div>'
        + '<div class="fig mt"><div class="fig-h"><span class="cap">月度市场评论（原文摘录，来自月报第 2 页）</span></div><div class="note" style="line-height:1.75">' + cmHtml + '</div></div>'
        + '<div class="g g-2 mt">'
        + '  <div class="fig"><div class="fig-h"><span class="cap">影子对照：与 012920 的重叠和相关性</span></div><ul class="bullets">'
        + '    <li><b>持股重叠：</b>与 012920 2026-09-30 前十大 <b>0 只</b>重合；与 2026-06-30 全持仓仅 ' + ovlFull + '（长尾仓位）。</li>'
        + '    <li><b>主题交集：</b>同在 AI 科技，但 master 偏美股大盘 AI 应用/软件（MSFT、NET）与消费医药，012920 偏半导体/AI 硬件（TSM、NVDA、INTC、ASML）。</li>'
        + '    <li><b>净值相关（方向参考）：</b>' + fn((hp.corr_daily_usd_local || 0) * 100, 0) + '%（' + hp.common_start + ' → ' + hp.common_end + '，' + hp.n + ' 个共同交易日）；区间收益 012920 ' + fn(hp.cum_012920, 2) + '% vs master(USD) ' + fn(hp.cum_hk_master_usd, 2) + '%。</li>'
        + '    <li><b>不作标签：</b>币种不同（人民币 vs 美元）、样本仅 ' + (hp.n || '—') + ' 日、master 仍在建仓，未过 MR6 不进入模型。</li></ul></div>'
        + '  <div class="fig"><div class="fig-h"><span class="cap">联接基金（feeder，HK0001370094）</span></div><ul class="bullets">'
        + '    <li>成立 2026-11-26，官网仅有招募说明书/产品资料概要，<b>月报尚未上线</b>；净值自 2026-11-27 起 20 个交易日（HKD/RMB/USD 三类）。</li>'
        + '    <li>与 master(HKD) 日收益相关 ' + fn((fp.corr || 0) * 100, 0) + '%；区间收益 feeder ' + fn(fp.cum_feeder, 2) + '% vs master ' + fn(fp.cum_master, 2) + '%（成立初期建仓/现金拖累，样本 20 日，不作结论）。</li>'
        + '    <li>按规则 feeder 与 master <b>不相加</b>，均只作为影子观察。</li></ul></div>'
        + '</div>';
    } else {
      var hk = master.funds.filter(function (f) { return f.market.indexOf('香港') === 0; });
      hkBlock = hk.map(function (f) {
        return '<div class="fig" style="margin-top:10px"><div class="fig-h"><span class="cap">' + f.name + '</span><span class="note">' + f.id + ' · 成立 ' + (f.inception || '—') + '</span></div>'
          + '<div class="note" style="line-height:1.75">' + (f.disclosure || '') + '<br>' + (f.fee || '') + (f.size_usd_yi ? ' · 产品规模 ' + f.size_usd_yi + ' 亿美元' : '') + '</div></div>';
      }).join('');
    }

    // ---- V0.4.0 同门协同与 MR6 消融
    var mr6Block = '';
    if (r4) {
      var co = (r4.mr3.coheld || []);
      var coMap = {}; co.forEach(function (x) { coMap[x[0]] = x; });
      var convRows = (r4.mr3.conviction || []).slice(0, 8).map(function (x) {
        var fw = x.funds || {};
        var mark = coMap[x.code] ? '<span class="tag" style="background:var(--q-good-bg);color:var(--q-good-fg)">012920 前十 ' + fn(coMap[x.code][2], 2) + '%</span>' : '<span class="note">—</span>';
        return '<tr><td class="l t"><b>' + x.name + '</b><br><span class="note">' + x.code + '</span></td><td>' + x.n + ' / 3</td><td>' + fn(x.avg_w, 2) + '%</td>'
          + '<td>' + v2(fw['001513'], '%') + '</td><td>' + v2(fw['010013'], '%') + '</td><td>' + v2(fw['506002'], '%') + '</td><td>' + mark + '</td></tr>';
      }).join('');
      var ovRows = (r4.mr3.overlap_series || []).slice().reverse().map(function (r) {
        function cell(c) { var x = r[c]; return x ? (x.n + ' 只 · ' + fn(x.w, 1) + '%') : '—'; }
        return '<tr' + (r.d === '2026-09-30' ? ' class="hl"' : '') + '><td class="l">' + r.d + '</td><td>' + cell('001513') + '</td><td>' + cell('010013') + '</td><td>' + cell('506002') + '</td></tr>';
      }).join('');
      var mm = r4.mr6.metrics || {};
      var mrows6 = [['G4_base', 'G4 主推（基准）'], ['G4+COHORT_T', 'G4 + 同门篮子（同日）'], ['G4+COHORT_T-1', 'G4 + 同门篮子（滞后 1 日）'],
                    ['G5_base', 'G5 岭回归（基准）'], ['G5+COHORT_T', 'G5 + 同门篮子（同日）'], ['G5+COHORT_T-1', 'G5 + 同门篮子（滞后 1 日）']].map(function (x) {
        var v = mm[x[0]]; if (!v) return '';
        return '<tr class="' + (x[0].indexOf('COHORT_T') > 0 && x[0].indexOf('T-1') < 0 ? 'hl' : '') + '"><td class="l t">' + x[1] + '</td><td>' + fn(v.mae, 3) + '</td><td>' + fn(v.rmse, 3) + '</td><td>' + fn(v.hit * 100, 1) + '%</td><td>' + fn(v.corr, 3) + '</td><td>' + fn(v.within_0_5 === undefined ? v['within_0.5pp'] * 100 : v.within_0_5, 1) + '%</td></tr>';
      }).join('');
      var sg = r4.mr6.significance || {};
      var sgRows = [['G4+COHORT_T_vs_G4', 'G4 + 同门（同日） vs G4'], ['G5+COHORT_T_vs_G5', 'G5 + 同门（同日） vs G5'],
                    ['G4+COHORT_T-1_vs_G4', 'G4 + 同门（滞后 1 日） vs G4'], ['G5+COHORT_T-1_vs_G5', 'G5 + 同门（滞后 1 日） vs G5']].map(function (x) {
        var v = sg[x[0]]; if (!v) return '';
        var ok = v.significant_better;
        var judged = ok ? '显著改善' : (v.improvement_pp > 0 ? '正向但未过门槛' : '变差');
        return '<tr><td class="l t">' + x[1] + '</td><td>' + (v.improvement_pp >= 0 ? '+' : '') + fn(v.improvement_pp, 4) + 'pp</td><td>' + fn(v.dm.p_value, 4) + '</td>'
          + '<td>[' + fn(v.boot.ci_lo, 4) + ', ' + fn(v.boot.ci_hi, 4) + ']</td><td><span class="tag" style="background:' + (ok ? 'var(--q-good-bg);color:var(--q-good-fg)' : (v.improvement_pp > 0 ? 'var(--q-warn-bg);color:var(--q-warn-fg)' : 'var(--q-poor-bg);color:var(--q-poor-fg)')) + '">' + judged + '</span></td></tr>';
      }).join('');
      var byRows = Object.keys(r4.mr6.by_year || {}).map(function (y) {
        var v = r4.mr6.by_year[y];
        return '<tr><td class="l">' + y + '<span class="note"> n=' + v.n + '</span></td><td>' + fn(v.g4, 3) + '</td><td>' + fn(v.g4_cohort_sameday_info, 3) + '</td><td>' + fn(v.g5, 3) + '</td><td>' + fn(v.g5_cohort_sameday_info, 3) + '</td></tr>';
      }).join('');
      var wRows = Object.keys(r4.mr6.sensitivity_W || {}).map(function (w) {
        var v = r4.mr6.sensitivity_W[w];
        return '<tr><td class="l">W=' + w + '<span class="note"> n=' + v.n + '</span></td><td>' + fn(v.base, 3) + '</td><td>' + fn(v.cohort, 3) + '</td><td class="' + (v.cohort < v.base ? 'up' : 'dn') + '">' + (v.cohort < v.base ? '−' : '+') + fn(Math.abs(v.base - v.cohort), 3) + '</td></tr>';
      }).join('');
      var verdict = r4.mr6.verdict || {};
      mr6Block = foldSec('同门协同（MR3）与 MR6 因子消融', '2026-09-30 季报 · ' + (r4.mr6.sample ? r4.mr6.sample.start + '→' + r4.mr6.sample.end : '—') + ' · n=' + (r4.mr6.sample ? r4.mr6.sample.n : '—'), ''
        + '<div class="g g-2">'
        + '    <div class="fig"><div class="fig-h"><span class="cap">同门信念分（3 只基金季报前十大共持，2026-09-30）</span></div>'
        + '      <div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">股票</th><th>持有同门</th><th>平均权重</th><th>001513</th><th>010013</th><th>506002</th><th>012920</th></tr></thead><tbody>' + convRows + '</tbody></table></div>'
        + '      <div class="tbl-foot">同门共持最强的源杰科技、长鑫科技各被 3 只同门持有；012920 2026-09-30 前十中有 <b>' + r4.mr3.coheld_n + ' 只</b>与同门共持（中际旭创、新易盛、沪电股份），合计占 012920 前十权重 <b>' + fn(r4.mr3.coheld_w, 1) + '%</b>。按 MR3 规则：信念分只用于 G3 50/50 先验复核，<b>不反推个股权重</b>。</div></div>'
        + '    <div class="fig"><div class="fig-h"><span class="cap">012920 与同门前十大重叠（季报，15 期）</span><span class="note">只数 · 占 012920 前十权重</span></div>'
        + '      <div class="tbl-scroll" style="max-height:300px;overflow:auto"><table class="tbl"><thead><tr><th class="l">报告期</th><th>001513</th><th>010013</th><th>506002</th></tr></thead><tbody>' + ovRows + '</tbody></table></div></div>'
        + '  </div>'
        + '  <div class="fig mt"><div class="fig-h"><span class="cap">MR6 消融：同门篮子日收益 r_cohort 作为候选因子（同窗口 W=20、LAG=2、同一公共样本）</span></div>'
        + '    <div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">模型</th><th>MAE</th><th>RMSE</th><th>方向命中<small style="font-weight:400"> · walk-forward 回放</small></th><th>相关</th><th>≤0.5pp</th></tr></thead><tbody>' + mrows6 + '</tbody></table></div>'
        + '    <div class="tbl-scroll mt"><table class="tbl"><thead><tr><th class="l">显著性（相对各自基准）</th><th>MAE 改善</th><th>DM p</th><th>Bootstrap 95% CI</th><th>判定</th></tr></thead><tbody>' + sgRows + '</tbody></table></div>'
        + '    <div class="note" style="margin-top:8px;line-height:1.7"><b>时点口径：</b>' + (r4.mr6.timing_note || '') + '</div>'
        + '  </div>'
        + '  <div class="g g-2 mt">'
        + '    <div class="fig"><div class="fig-h"><span class="cap">分年度 MAE（G4 / G5 通道）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">年份</th><th>G4</th><th>G4+COHORT_T</th><th>G5</th><th>G5+COHORT_T</th></tr></thead><tbody>' + byRows + '</tbody></table></div></div>'
        + '    <div class="fig"><div class="fig-h"><span class="cap">窗口 W 敏感性（G4 通道）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">窗口</th><th>G4</th><th>+COHORT_T</th><th>差</th></tr></thead><tbody>' + wRows + '</tbody></table></div></div>'
        + '  </div>'
        + '  <div class="fig mt" style="border-left:3px solid ' + (verdict.promote_to_challenger ? 'var(--green)' : 'var(--up)') + '"><div class="note" style="line-height:1.8"><b>MR6 结论：</b>'
        + (function () {
          var s4 = (r4.mr6.significance || {})['G4+COHORT_T_vs_G4'] || {};
          var s5 = (r4.mr6.significance || {})['G5+COHORT_T_vs_G5'] || {};
          var txt = 'COHORT_T 在 G4 通道（MAE ' + fn(r4.mr6.metrics.G4_base.mae, 3) + '→' + fn(r4.mr6.metrics['G4+COHORT_T'].mae, 3) + '，DM p=' + fn((s4.dm || {}).p_value, 4) + '，' + (s4.significant_better ? '显著改善' : '未过显著性门槛') + '）与 G5 通道（' + fn(r4.mr6.metrics.G5_base.mae, 3) + '→' + fn(r4.mr6.metrics['G5+COHORT_T'].mae, 3) + '，DM p=' + fn((s5.dm || {}).p_value, 4) + '，' + (s5.significant_better ? '显著改善' : '未过显著性门槛') + '）表现分化。';
          if (verdict.promote_to_challenger) {
            txt += (s4.significant_better && s5.significant_better)
              ? '按规则两条通道均过门槛 → <b>晋升 challenger（影子运行）</b>，不替换 champion G4。'
              : ((s5.significant_better ? '仅 G5 通道过门槛' : (s4.significant_better ? '仅 G4 通道过门槛' : '未达双门槛')) + '；按规则（任一通道显著即可）<b>晋升 challenger（影子运行）</b>，不替换 champion G4。');
          } else {
            txt += '未通过显著性门槛，仅作解释性信号。';
          }
          return txt;
        })()
        + ' 需保留的疑点：增益主要集中在 2025 年（G4 0.486→0.430），2024 与 2026 的 G4 通道基本持平或略差；W=10 时无增益（W≥15 才为正）；滞后 1 日的保守版本不显著。故只进入影子专家/监控，待 2027 lockbox 继续检验。</div></div>'
        + '', false);
    }

    // ---- V0.5.0 补齐：公告日 / 全持仓 / 汇率 / 披露频率 / 剩余消融
    var r5 = GN.r5 || null;
    var r5Block = '';
    if (r5) {
      var f26 = (r5.cohort_full_overlap || {})['2026-06-30'] || {};
      var fnames = { '001513': '001513 信息产业', '010013': '010013 信息行业精选', '506002': '506002 科创板定开' };
      var fullRows = Object.keys(fnames).map(function (fc) {
        var v = f26[fc] || {};
        return '<tr><td class="l t"><b>' + fnames[fc] + '</b></td><td>' + (v.full_n || '—') + '</td><td><b>' + (v.shared_n || '—') + '</b></td>'
          + '<td>' + fn(v.shared_weight_in_012920_pct, 2) + '%</td><td>' + (v.top10_shared_n || 0) + ' 只<small>（' + fn((v.top10_recall_of_full_overlap || 0) * 100, 1) + '%）</small></td></tr>';
      }).join('');
      var trans = r5.transitions || {};
      var trRows = Object.keys(fnames).map(function (fc) {
        var t = (trans[fc] || {}).latest || {};
        return '<tr><td class="l t"><b>' + fnames[fc] + '</b><span class="note"> ' + (t.from || '') + '→' + (t.to || '') + '</span></td>'
          + '<td class="l sm">' + ((t.new || []).join('、') || '—') + '</td><td class="l sm">' + ((t.exit || []).join('、') || '—') + '</td><td>' + fn((t.turnover || 0) * 100, 0) + '%</td></tr>';
      }).join('');
      var cb = r5.country_bias || {};
      var cbRows = Object.keys(fnames).map(function (fc) {
        var l = (cb[fc] || {}).latest || {};
        return '<tr><td class="l">' + fnames[fc] + '</td><td>' + fn(l.A, 2) + '%</td><td>' + fn(l.HK, 2) + '%</td><td>' + fn(l.US, 2) + '%</td><td>' + fn(l.JP, 2) + '%</td></tr>';
      }).join('');
      var fxo = r5.mr4_fx || {};
      var fxRows = [['master_usd_cny', '香港主基金 USD→CNY'], ['master_hkd_cny', '香港主基金 HKD→CNY']].map(function (x) {
        var v = fxo[x[0]]; if (!v) return '';
        return '<tr><td class="l">' + x[1] + '</td><td>' + v.n + ' 日</td><td>' + fn(v.corr_local, 3) + '</td><td><b>' + fn(v.corr_cny, 3) + '</b></td><td>' + fn(v.cum_012, 2) + '% / ' + fn(v.cum_hk_cny, 2) + '%</td></tr>';
      }).join('');
      var fr = fxo.feeder_rmb_vs_012920;
      if (fr) fxRows += '<tr><td class="l">联接 RMB 份额 vs 012920</td><td>' + fr.n + ' 日</td><td>—</td><td><b>' + fn(fr.corr, 3) + '</b></td><td>' + fn(fr.cum_012, 2) + '% / ' + fn(fr.cum_feeder, 2) + '%</td></tr>';
      var freq = r5.disclosure_frequency || [];
      var freqRows = freq.map(function (x) {
        return '<tr><td class="l t"><b>' + x.product + '</b></td><td class="l sm">' + x.nav + '</td><td class="l sm">' + x.report + '</td><td><span class="tag" style="background:' + (x.status === '正常' ? 'var(--q-good-bg);color:var(--q-good-fg)' : 'var(--q-warn-bg);color:var(--q-warn-fg)') + '">' + x.status + '</span>' + (x.gap ? '<div class="note" style="margin-top:4px">' + x.gap + '</div>' : '') + '</td></tr>';
      }).join('');
      var mr = r5.mr6_r5 || {};
      var ab = [];
      function abRow(label, v) {
        if (!v) return '';
        var ok = v.significant_better;
        return '<tr><td class="l t">' + label + '</td><td>' + fn(v.old_mae, 3) + '</td><td>' + fn(v.new_mae, 3) + '</td><td class="' + (v.delta_pp < 0 ? 'up' : 'dn') + '">' + (v.delta_pp >= 0 ? '+' : '') + fn(v.delta_pp, 3) + 'pp</td><td>' + fn(v.dm_p, 4) + '</td><td>[' + fn(v.boot_ci[0], 4) + ', ' + fn(v.boot_ci[1], 4) + ']</td><td><span class="tag" style="background:' + (ok ? 'var(--q-good-bg);color:var(--q-good-fg)' : 'var(--q-poor-bg);color:var(--q-poor-fg)') + '">' + (ok ? '显著改善' : '不显著/变差') + '</span></td></tr>';
      }
      if (mr.theme_etf) {
        ab.push(abRow('G4 + 文本主题 ETF 组合', mr.theme_etf.G4_plus_theme));
        ab.push(abRow('G5 + 文本主题 ETF 组合', mr.theme_etf.G5_plus_theme));
      }
      if (mr.g3_dynamic_lambda) {
        ab.push(abRow('G4 + G3 动态 λ_t 收缩', mr.g3_dynamic_lambda.G4_dyn));
        ab.push(abRow('G5 + G3 动态 λ_t 收缩', mr.g3_dynamic_lambda.G5_dyn));
      }
      var pend = (r5.pending || []).map(function (x) {
        return '<li><b>' + x.item + '</b>：' + x.status + '<span class="note">（' + x.owner + '）</span></li>';
      }).join('');
      var fs = r5.freshness || {};
      var pit = r5.pit || {};
      var metaHk = (r5.mr7 && r5.mr7.share_class_ids) || {};
      r5Block = foldSec('V0.5.0 补齐：公告日、全持仓、汇率折算与剩余消融', '同门 PIT 公告覆盖 ' + (pit.coverage || '—') + ' · 最新 2026Q3 公告 ' + ((pit.latest_publish || {})['001513'] || '—'), ''
        + '<div class="fig"><div class="fig-h"><span class="cap">同门 2026-06-30 全持仓 vs 012920 同报告期全持仓（中报）</span><span class="note">前十仅覆盖全持仓重叠的 2%–5%，只看前十会严重低估共持度</span></div>'
        + '    <div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">同门基金</th><th>全持仓只数</th><th>与 012920 共持只数</th><th>占 012920 权重</th><th>前十捕获重叠</th></tr></thead><tbody>' + fullRows + '</tbody></table></div>'
        + '    <div class="tbl-foot">PIT：季报公告日平均滞后 ' + fn(((pit.mean_lag_days || {})['001513'] || 0), 1) + ' 天，15 期覆盖率 ' + (pit.coverage || '—') + '；全持仓来自半年报（公告日 2026-08-31），季报前十与中报全持仓分别按各自公告日生效。</div></div>'
        + '  <div class="g g-2 mt">'
        + '    <div class="fig"><div class="fig-h"><span class="cap">最新一季新进 / 退出（2026Q3，前十环比）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">基金</th><th class="l">新进</th><th class="l">退出</th><th>换手代理</th></tr></thead><tbody>' + trRows + '</tbody></table></div></div>'
        + '    <div class="fig"><div class="fig-h"><span class="cap">同门前十区域偏向（2026-09-30，按代码市场）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">基金</th><th>中国内地</th><th>中国香港</th><th>美国</th><th>日本</th></tr></thead><tbody>' + cbRows + '</tbody></table></div></div>'
        + '  </div>'
        + '  <div class="g g-2 mt">'
        + '    <div class="fig"><div class="fig-h"><span class="cap">MR4 补齐：本币 vs 汇率折算（CNY）后相关性</span></div>'
        + '      <div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">口径</th><th>样本</th><th>本币相关</th><th>CNY 折算相关</th><th>区间收益（012920 / 对应）</th></tr></thead><tbody>' + fxRows + '</tbody></table></div>'
        + '      <div class="tbl-foot">换算用 fx_mid（USD/CNY、HKD/CNY）；折算后相关性由 0.940 升至 0.941，结论不变（方向参考，不进模型）。月报 PDF ' + ((r5.mr7 || {}).share_class_ids ? '已补 sha256 与页码引用' : '') + '。</div></div>'
        + '    <div class="fig"><div class="fig-h"><span class="cap">披露频率「应有 vs 实际」</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">产品</th><th class="l">净值</th><th class="l">定期报告</th><th>状态 / 缺口</th></tr></thead><tbody>' + freqRows + '</tbody></table></div></div>'
        + '  </div>'
        + '  <div class="fig mt"><div class="fig-h"><span class="cap">MR6 剩余消融：文本主题 ETF 组合、G3 动态 λ_t（同一公共样本 n=' + (GN.sample ? GN.sample.n : (r4.mr6.sample ? r4.mr6.sample.n : '—')) + '，W=20 LAG=2）</span><span class="note">DM p 与 bootstrap 双门槛；未显著 → 不改主推 G4</span></div>'
        + '    <div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">候选</th><th>原 MAE</th><th>新 MAE</th><th>ΔMAE</th><th>DM p</th><th>Bootstrap 95% CI</th><th>判定</th></tr></thead><tbody>' + ab.join('') + '</tbody></table></div>'
        + '    <div class="tbl-foot">文本主题 ETF 组合（SOXX/XLK/XLC/XLV/XLI/XLY/XLP）与 SMH 相关 0.84，加入后 G4 MAE 0.504→0.520、G5 0.531→0.561（均变差）；动态 λ_t 对 G4 0.504→0.507 不显著、G5 变差。结论：' + ((mr.verdict || {}).action || '不改主推') + '。</div></div>'
        + '  <div class="fig mt"><div class="fig-h"><span class="cap">V0.5.0 待办与客观阻塞项</span></div><ul class="bullets">' + pend + '</ul>'
        + '    <div class="note" style="margin-top:6px">数据新鲜度：012920 净值至 ' + (fs.nav_012_latest || '—') + '，同门净值至 ' + ((fs.sibling_nav_latest || {})['001513'] || '—') + '，香港主基金至 ' + (fs.hk_master_nav_latest || '—') + '，联接至 ' + (fs.hk_feeder_nav_latest || '—') + '。份额核验：' + (metaHk.note || '') + '。</div></div>'
        + '', false);
    }

    var mgCards = master.funds.map(function (f) {
      var cls = (f.classes || []).map(function (c) { return c.code + '<small>' + c.cls + '</small>'; }).join(' · ');
      return '<div class="mg-card' + (f.id === '012920' ? ' hl' : '') + '">'
        + '<div class="mg-top"><b>' + f.name + '</b><span class="mg-code">' + f.id + '</span></div>'
        + '<div class="mg-sub">' + f.type + ' · ' + f.market + ' · ' + f.role + '</div>'
        + '<div class="mg-classes">' + cls + '</div>'
        + '<div class="mg-meta"><span>成立 ' + (f.inception || '—') + '</span><span>净值 ' + latestD(f) + '</span><span>' + (f.disclosure || '') + '</span></div>'
        + (function () {
          var st = f.status || '';
          if (st.indexOf('用户清单') === 0) return '';
          if (st.indexOf('已核验') === 0) st = '本站主数据 · 已核验';
          else if (st.indexOf('官方核验') === 0) st = '官方资料核验';
          else if (st.indexOf('部分核验') === 0) st = '份额代码待核验';
          return st ? '<div class="mg-status">' + st + '</div>' : '';
        })()
        + ((f.fee || f.size_usd_yi) ? '<div class="mg-src">' + [f.fee, (f.size_usd_yi ? '规模 ' + f.size_usd_yi + ' 亿美元' : '')].filter(Boolean).join(' · ') + '</div>' : '')
        + '</div>';
    }).join('');

    var fh = (style.factor_history || []).slice(-12).reverse();
    var fhr = fh.map(function (x) { return '<tr><td class="l">' + x.d + '</td><td>' + fn(x.alpha, 2) + '%</td><td>' + fn(x.beta, 2) + '</td><td>' + fn(x.gamma, 2) + '</td><td>' + fn(x.delta, 2) + '</td></tr>'; }).join('');
    var ind = (style.industry || []).slice(-1)[0] || { v: {} };
    var indr = Object.keys(ind.v || {}).sort(function (a, b) { return ind.v[b] - ind.v[a]; }).slice(0, 6).map(function (k) { return '<tr><td class="l">' + k + '</td><td>' + fn(ind.v[k], 2) + '%</td></tr>'; }).join('');

    var styleTables = '<div class="g g-3">'
      + '<div class="fig"><div class="fig-h"><span class="cap">前十集中度与股票仓位</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">季度</th><th>前十占净值</th><th>股票仓位</th></tr></thead><tbody>' + conc + '</tbody></table></div></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">最新国别分布（' + ((style.countries || []).slice(-1)[0] || {}).d + '）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">国家 / 地区</th><th>占净值</th></tr></thead><tbody>' + ctyRows + '</tbody></table></div></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">前十留存（换手代理）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">季度</th><th>留存只数</th><th>留存率</th></tr></thead><tbody>' + turn + '</tbody></table></div></div>'
      + '</div>'
      + '<div class="g g-2 mt">'
      + '<div class="fig"><div class="fig-h"><span class="cap">风格暴露历史：G4 滚动系数（抽样 ' + (style.factor_history_n || 0) + ' 日中近 12 点）</span></div><div class="tbl-scroll"><table class="tbl tbl-keep tbl-wide"><thead><tr><th class="l">日期</th><th>α/日</th><th>β core</th><th>γ SMH</th><th>δ 创业板</th></tr></thead><tbody>' + fhr + '</tbody></table></div></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">最新行业分布（' + ind.d + '，报告行业表口径）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">行业</th><th>占净值</th></tr></thead><tbody>' + indr + '</tbody></table></div><div class="note" style="margin-top:6px">行业表为报告组合层面；个股行业字段因原文仅提供组合表而留空。</div></div>'
      + '</div>';

    var bannerCompact = kev ? '<div class="notice"><b>关键人 / 产品事件</b> ' + kev.alert_banner + '</div>' : '';

    var notesBody = '<ul class="bullets">'
      + '<li><b>MR6 门槛</b>：同门、香港、文本信号必须先在同一公共样本上显著降低误差（DM p&lt;0.05 且 bootstrap 95% CI 不跨 0），未过门槛只展示、不进模型。</li>'
      + (r4 && r4.mr6.verdict.promote_to_challenger
        ? (function () {
            var mm6 = r4.mr6.metrics, sg6 = r4.mr6.significance || {};
            var s4 = sg6['G4+COHORT_T_vs_G4'] || {}, s5 = sg6['G5+COHORT_T_vs_G5'] || {};
            var win = s4.significant_better && s5.significant_better ? 'G4 / G5 双通道' : (s5.significant_better ? 'G5 通道' : (s4.significant_better ? 'G4 通道' : '边缘通道'));
            return '<li><b>V0.4.0 结果</b>：同门篮子 COHORT_T 在 <b>' + win + '</b> 显著改善（G4 ' + fn(mm6.G4_base.mae, 3) + '→' + fn(mm6['G4+COHORT_T'].mae, 3) + '，p=' + fn((s4.dm || {}).p_value, 3) + '；G5 ' + fn(mm6.G5_base.mae, 3) + '→' + fn(mm6['G5+COHORT_T'].mae, 3) + '，p=' + fn((s5.dm || {}).p_value, 3) + '），按任一通道显著规则晋升 <b>challenger 影子</b>；champion 仍为 G4 + G7。2027 lockbox 继续验证。</li>';
          })()
        : '<li><b>V0.4.0 结果</b>：同门篮子未过门槛，仅解释性展示。</li>')
      + '<li><b>香港影子</b>：master 月报前十大与 012920 2026Q3 前十零重叠；净值相关 ' + fn(((r4 && r4.mr4 && r4.mr4.performance && r4.mr4.performance.corr_daily_usd_local) || 0) * 100, 0) + '%（' + ((r4 && r4.mr4 && r4.mr4.performance && r4.mr4.performance.n) || '—') + ' 日，本币），仅作方向参考，币种不同、建仓期短，不进模型。</li>'
      + '<li><b>份额代码核验</b>：联接基金 A 类累积港元为 HK0001370094；官网列表另显示 A 类累积美元 HK0001370086。份额代码与币种标注「部分核验」，待官网文件再确认。</li>'
      + '</ul>';

    var panels = [
      { label: '产品与风格', html: '<section class="sec" style="margin-top:0">'
        + '<div class="sec-h"><h3>基金经理与在管产品</h3><span class="meta">截至 ' + m.as_of + '</span></div>'
        + '<div class="facts">'
        + '  <div class="fact w2"><div class="k">基金经理</div><div class="v">' + m.name + '<small>' + m.company + ' · ' + m.titles + '</small></div></div>'
        + '  <div class="fact"><div class="k">在任产品</div><div class="v">' + master.funds.length + ' 只<small>内地公募 4 只 + 香港 2 只</small></div></div>'
        + '  <div class="fact"><div class="k">份额代码</div><div class="v">' + nClass + ' 个<small>含 A/C/T、美元/港元/人民币份额</small></div></div>'
        + '  <div class="fact"><div class="k">进入模型？</div><div class="v">' + enterTxt + '</div></div>'
        + '</div>'
        + '<div class="mg-grid mt">' + mgCards + '</div>'
        + '<div class="note" style="margin-top:8px">来源：基金合同、定期报告、基金公司官网；披露与净值日期截至 ' + String(master.retrieved_at || '').replace('T', ' ').slice(0, 16) + '。</div>'
        + '</section>'
        + '<section class="sec">'
        + '<div class="sec-h"><h3>风格画像</h3><span class="meta">由持仓与因子暴露计算</span></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">风格标签</span></div><div style="margin-top:8px">' + tags + '</div>'
        + (fc ? '<div class="note" style="margin-top:8px">G4 因子暴露（' + style.factor.as_of + '）：α ' + fn(fc.alpha_pct, 2) + '%/日 · β(core) ' + fn(fc.beta_core, 2) + ' · γ(SMH) ' + fn(fc.gamma_smh, 2) + ' · δ(创业板) ' + fn(fc.delta_cn, 2) + '。β&lt;1 表示持仓篮子波动小于官方净值；γ 为负表示 SMH 上涨日净值相对核心略弱。</div>' : '')
        + '</div>'
        + foldSec('风格数据明细', '集中度 · 国别 · 换手代理 · 暴露历史 · 行业分布', styleTables, false)
        + '</section>'
      },
      { label: '同门对比', html: (sibBlock || '<div class="note">暂无同门数据</div>') + mr6Block },
      { label: '香港产品', html: '<section class="sec" style="margin-top:0">'
        + '<div class="sec-h"><h3>香港同策略影子</h3><span class="meta">月报 2026-11-30 · 未进模型 · 仅影子观察</span></div>' + hkBlock + '</section>' },
      { label: '投资主题', html: '<section class="sec" style="margin-top:0">'
        + '<div class="sec-h"><h3>投资展望与持仓一致性</h3><span class="meta">' + (outlook.reports || []).length + ' 份定期报告 · ' + (outlook.caveat || '') + '</span></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">文本主题 → 持仓一致性（2026Q3 前十）</span><span class="note">文本提到 ≠ 已配置</span></div>'
        + '<div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">主题</th><th>前十权重</th><th>判定</th><th class="l">说明</th></tr></thead><tbody>' + cons + '</tbody></table></div></div>'
        + foldSec('历次报告主题词频与原文摘录', (outlook.reports || []).length + ' 份报告 · 规则计数，不产生权重', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">报告</th><th class="l">主题词频与原文摘录</th></tr></thead><tbody>' + orows + '</tbody></table></div></div>', false)
        + '</section>' },
      { label: '研究底稿', html: bannerCompact
        + r5Block
        + foldSec('门槛与待办', 'MR6 / MR2 / MR3 / MR4', notesBody, false) }
    ];

    return panels;
  }

  function viewManager() {
    var mr = (D && D.research) || null;
    if (mr && window.FV && window.FV.managerPanels) {
      var ps = window.FV.managerPanels(mr);
      if (ps && ps.length) return renderManagerConsole(ps);
    }
    return renderManagerConsole(IS_LEGACY ? managerPanels012920() : managerPanelsGeneric());
  }

  function mainRoll20() {
    var errs = [];
    for (var i = validA.length - 1; i >= 0 && errs.length < 20; i--) {
      var pv = predOf(validA[i]), y = validA[i].y;
      if (has(pv) && has(y)) errs.push(Math.abs(pv - y));
    }
    return errs.length ? errs.reduce(function (a, b) { return a + b; }, 0) / errs.length : null;
  }
  function metricSample(m) {
    if (!m || !has(m.n)) return null;
    var n = Number(m.n);
    if (!isFinite(n) || n <= 0 || n > N) return null;
    return { start: P.dates[N - n] || '', end: P.dates[N - 1] || '', n: n };
  }
  function overviewLive() {
    var rt = RS.data || {}, tb = rt.t || {}, gl = GN.live || {};
    var date = tb.vd || gl.valuation_date || M.live_date || '';
    var useT = !!tb.vd && (tb.vd !== (gl.valuation_date || '') || has(tb.main) || has(tb[CHAMP]));
    var pctV = null, est = null, i80 = null, i95 = null;
    if (useT) {
      pctV = has(tb.main) ? tb.main : tb[CHAMP];
      est = has(tb.navMain) ? tb.navMain : (CHAMP === 'g4' ? tb.nav4 : null);
      i80 = tb.i80; i95 = tb.i95;
    }
    var sameDate = date === (gl.valuation_date || '');
    if (!has(pctV)) pctV = has(gl.main_pct) ? gl.main_pct : (CHAMP === 'g4' ? gl.g4_calib_pct : null);
    if (!has(est)) est = has(gl.est_nav_main) ? gl.est_nav_main : (CHAMP === 'g4' ? gl.est_nav_g4 : null);
    if (!has(pctV) && !useT) pctV = predOf(latestA);
    if (!has(i80) && sameDate) i80 = gl.interval_80;
    if (!has(i95) && sameDate) i95 = gl.interval_95;
    return { date: date, pct: pctV, est: est, i80: i80, i95: i95, sameDate: sameDate };
  }
  function rankingBadgeHtml() {
    var rk = (M && M.ranking) || {};
    if (!rk.champion_rank || !rk.n_candidates) return '';
    var sig = rk.significance || {};
    var win = rk.window || {};
    var wShort = win.short_label || win.label || '汇报窗口';
    var wn = has(win.n) ? win.n : rk.n_days;
    var sigTxt = sig.status === 'ok' ? '；DM p=' + fn(sig.dm_p_value, 3) + ' / bootstrap p=' + fn(sig.bootstrap_p_value, 3) : '';
    var txt = '主推 ' + rk.champion + ' 排名 ' + rk.champion_rank + '/' + rk.n_candidates
      + '（' + wShort + (has(wn) ? ' · n=' + wn : '') + '）'
      + (rk.champion_is_best ? ' · 汇报窗口最佳' : (' · 落后最佳 ' + (rk.best || '—') + ' ' + fn(rk.delta_mae_pp, 3) + 'pp'));
    return '<a class="v3-badge v3-eval-badge v3-link-badge" href="' + hrefFor('adjust') + '?section=health&model=' + encodeURIComponent(rk.champion || '') + '" title="' + (win.label || '独立汇报窗口（walk-forward，选型期之后）') + sigTxt + '">' + txt + ' <span class="v3-link-arrow">→</span></a>';
  }
  function modelHealthBadgeHtml() {
    var h = (M && M.model_health) || {};
    if (!h.status) return '';
    var st = h.status === 'review_required' ? 'review' : (h.status === 'watch' ? 'watch' : (h.status === 'healthy' ? 'healthy' : 'unknown'));
    var lbl = h.status === 'review_required' ? '需复核' : (h.status === 'watch' ? '观察' : (h.status === 'healthy' ? '正常' : '数据不足'));
    var cur = h.current || {};
    var rank = cur.champion_rank ? (' · ' + (h.champion || '') + ' ' + cur.champion_rank + '/' + (cur.n_candidates || '—')) : '';
    var tips = (h.triggers || []).map(function (t) { return t.text || ''; }).filter(Boolean).join('；');
    if (!tips) tips = '最近两个完整月与当前汇报窗口未触发复核阈值；自动切换关闭。';
    return '<a class="v3-badge v3-health-badge v3-link-badge v3-health-' + st + '" href="' + hrefFor('adjust') + '?section=health&model=' + encodeURIComponent(h.champion || '') + '" title="' + String(tips + ' ' + (h.recommended_action || '')).replace(/"/g, '&quot;') + '">主推健康：' + lbl + rank + ' <span class="v3-link-arrow">→</span></a>';
  }
  function viewOverview() {
    var la = latestA;
    var lv = liveVal();
    var gl = GN.live || {};
    var ov = overviewLive();
    var mainPct = ov.pct;
    var mainEst = ov.est;
    var mainDate = ov.date;
    var champMetric = (GN.metrics || {})[KEY2CN_MAP[CHAMP] || 'G4_两段校准'] || MM[CHAMP] || MM.m5;
    var fullM = champMetric;
    var fullMs = M.metrics_window || metricSample(fullM) || GN.sample || {};
    var repM = (M.reporting_metrics && has(M.reporting_metrics.mae)) ? M.reporting_metrics : fullM;
    var g4m = repM;
    var ms = (g4m.window && g4m.window.start) ? g4m.window : (metricSample(g4m) || fullMs);
    var msShort = ms.short_label || ms.label || '汇报窗口';
    var nmain = mainPct;
    var mainKey = championShort();
    var ns = D.nav_status || {};
    var expDate = ns.expected_disclosure_date ? String(ns.expected_disclosure_date).slice(5) : '';
    var statusLine;
    if (ov.sameDate && lv.backfilled) {
      statusLine = '官方净值已回填：实际 ' + pct(lv.actual) + '，' + mainKey + ' 偏差 ' + epp(lv.err) + '。';
    } else if (expDate) {
      statusLine = '官方净值预计 ' + expDate + ' 晚间披露，披露后自动回填。';
    } else {
      statusLine = '官方净值尚未披露，披露后自动回填。';
    }
    var loArr = Array.isArray(ov.i80) ? ov.i80 : null;
    var rangeTxt = loArr ? pct(loArr[0]) + ' ~ ' + pct(loArr[1]) : '—';
    var lo95 = ov.i95;
    var range95 = Array.isArray(lo95) ? pct(lo95[0]) + ' ~ ' + pct(lo95[1]) : '—';

    var recent = validA.slice(-6).reverse().map(function (x) {
      var pv = predOf(x), e = has(pv) && has(x.y) ? pv - x.y : null;
      return '<tr class="clickable js-row" onclick="__go(\'live\',\'' + x.d + '\')"><td class="l">' + x.d.slice(5) + '</td><td class="' + cls(x.y) + '">' + pct(x.y) + '</td><td class="' + cls(pv) + '">' + pct(pv) + '</td><td>' + epp(e) + '</td></tr>';
    }).join('');

    function mrow(label, x, clsName, missing) {
      if (missing) {
        return '<tr class="mut-row"><td class="l">' + label + ' <span class="v3-badge">暂无指标</span></td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td></tr>';
      }
      x = x || {};
      var within = has(x.in1) ? x.in1 : x['within_1pp'];
      return '<tr class="' + (clsName || '') + '"><td class="l">' + label + '</td>'
        + '<td>' + fn(x.mae, 3) + '</td><td>' + fn(x.rmse, 3) + '</td>'
        + '<td>' + (has(x.hit) ? fn(x.hit * 100, 1) + '%' : '—') + '</td>'
        + '<td>' + (has(x.corr) ? fn(x.corr, 3) : '—') + '</td>'
        + '<td>' + (has(within) ? fn(within * 100, 1) + '%' : '—') + '</td>'
        + '<td>' + (has(x.n) ? x.n : '—') + '</td></tr>';
    }
    var mrows = '';
    if (IS_LEGACY) {
      mrows += mrow('M0 零基线', MM.m0z) + mrow('M0 前值', MM.m0p)
        + mrow('M1 合同基准代理', MM.m1) + mrow('M2 持仓穿透', MM.m2)
        + mrow('M3 纯因子', MM.m3) + mrow('M4 因子+信号', MM.m4) + mrow('M5 在线集成', MM.m5);
      [['G3_全持仓核心', 'G3 全持仓核心'], ['G4_两段校准', 'G4 两段校准（主推）'], ['G5_标准化岭', 'G5 标准化岭']].forEach(function (r) {
        var x = (GN.metrics || {})[r[0]];
        if (x) mrows += mrow(r[1], x, r[0] === 'G4_两段校准' ? 'hl' : '');
      });
    } else {
      mrows += mrow('M0 零基线', MM.m0z) + mrow('M0 前值', MM.m0p);
      [['G1_M1合同基准代理', 'M1 合同基准代理'], ['G2_M2前十大穿透', 'M2 持仓穿透'],
       ['M3_纯因子', 'M3 纯因子'], ['M4_因子+信号', 'M4 因子+信号'], ['M5_在线集成', 'M5 在线集成'],
       ['G3_全持仓核心', 'G3 全持仓核心'], ['G4_两段校准', 'G4 两段校准'], ['G5_标准化岭', 'G5 标准化岭'],
       ['G6_在线专家集成', 'G6 在线专家集成']].forEach(function (r) {
        var x = (GN.metrics || {})[r[0]] || {};
        var isMain = r[0] === (KEY2CN_MAP[CHAMP] || '');
        mrows += mrow(r[1] + (isMain ? '（主推）' : ''), x, isMain ? 'hl' : '', !!x.unavailable);
      });
    }

    var alertHtml = (ns.status && ['blocked', 'fetch_error', 'stale_anchor'].indexOf(ns.status) >= 0) ? gateBanner() : '';
    var fundShort = M.fund_short || (FUND.profile && FUND.profile.short_name) || CUR_CODE;
    var mainForChart = has(nmain) ? nmain : 0;
    var g4r = mainRoll20();

    var html = ''
      + alertHtml
      + '<section class="summary">'
      + '  <div class="summary-main">'
      + '    <div class="eyebrow"><span>' + fundShort + '</span><span>·</span><span>' + CUR_CODE + '</span></div>'
      + '    <div class="headline-row">'
      + '      <div class="headline ' + cls(mainPct) + '">' + sg(mainPct, 2) + '%</div>'
      + '      <div class="headline-sub"><b>' + (mainEst != null ? fn(mainEst, 4) : '—') + '</b><span>' + mainKey + ' 估算净值 · ' + mainDate + '</span></div>'
      + '    </div>'
      + '    <p class="summary-desc">' + statusLine + ' 当前主推：' + championLabel() + (IS_LEGACY ? '；G3 / G4 / G5 为对照模型，区间为历史残差 80% / 95% 分位。' : '；其余候选模型（含 M3 / M4 / M5 / G6）仅作对照，区间为历史残差 80% / 95% 分位。') + '</p>'
      + '    <div class="summary-rank" style="margin:6px 0 2px">' + rankingBadgeHtml() + modelHealthBadgeHtml() + '</div>'
      + '    <div class="summary-actions">'
      + '      <a class="btn primary" href="' + hrefFor('live') + '">查看归因</a>'
      + '      <a class="btn" href="' + hrefFor('today') + '">今日实时</a>'
      + '    </div>'
      + '  </div>'
      + '  <div class="summary-side">'
      + '    <div class="kv"><span>官方净值 · ' + String(M.nav_last_date || '').slice(5) + '</span><b class="' + cls(M.nav_last_ret) + '">' + fn(M.nav_last, 4) + ' · ' + pct(M.nav_last_ret) + '</b></div>'
      + '    <div class="kv"><span>' + mainKey + ' 80% 区间</span><b>' + rangeTxt + '</b></div>'
      + '    <div class="kv"><span>' + mainKey + ' 95% 区间</span><b>' + range95 + '</b></div>'
      + '    <div class="kv"><span>' + msShort + ' MAE · n=' + (g4m.n || '—') + '</span><b>' + fn(g4m.mae, 3) + 'pp</b></div>'
      + '    <div class="kv"><span>' + mainKey + ' 20 日滚动 MAE</span><b>' + fn(g4r, 3) + 'pp</b></div>'
      + '  </div>'
      + '</section>'

      + '<div class="g g-main">'
      + '  <figure class="fig">'
      + '    <div class="fig-h"><span class="cap">单位净值与合同基准代理复刻</span><span class="note">默认近一月 · 可拖滑块看全历史</span></div>'
      + '    <div id="c-nav" class="chart h340"></div>'
      + '  </figure>'
      + '  <div class="fig">'
      + '    <div class="fig-h"><span class="cap">近 6 个交易日核对</span><span class="note">' + mainKey + ' 预测 vs 实际 · 点击看归因</span></div>'
      + '    <table class="tbl tbl-fit"><thead><tr><th class="l">日期</th><th>实际</th><th>' + mainKey + ' 预测</th><th>偏差</th></tr></thead><tbody>' + recent + '</tbody></table>'
      + '    <div class="note" style="margin-top:8px">' + msShort + ' ' + (ms.start || '—') + ' → ' + (ms.end || '—') + '（n=' + (ms.n || '—') + '），' + mainKey + ' MAE ' + fn(g4m.mae, 3) + 'pp。</div>'
      + '  </div>'
      + '</div>'

      + '<div class="mt">' + statStrip([
        { k: mainKey + ' · 方向命中', v: has(g4m.hit) ? fn(g4m.hit * 100, 1) + '%' : '—', s: msShort + ' · n=' + (g4m.n || '—') + ' · ' + (has(g4m.hit) ? Math.round(g4m.hit * g4m.n) + ' / ' + g4m.n + ' 日' : '—') },
        { k: mainKey + ' · 预测与实际相关', v: fn(g4m.corr, 3), s: 'RMSE ' + fn(g4m.rmse, 3) + 'pp' },
        { k: mainKey + ' · RMSE', v: fn(g4m.rmse, 3) + '<span style="font-size:12px;font-weight:400;color:var(--ink-3)"> pp</span>', s: 'MAE ' + fn(g4m.mae, 3) + 'pp' },
        { k: '最新已核对偏差', v: epp(prevErr, 2), s: prevA.d + ' · ' + mainKey + ' ' + pct(predOf(prevA)) + ' vs 实际 ' + pct(prevA.y) }
      ]) + '</div>'

      + foldSec(IS_LEGACY ? '模型一览：M0–M5 与 G3–G5' : '模型一览：M0 与全部模型',
        IS_LEGACY ? ('M0–M5 n=' + (MM.m5 && MM.m5.n || MM.m2 && MM.m2.n || '—') + ' · G3–G5 n=' + (GN.sample ? GN.sample.n : '—') + ' · 单位 pp') : ('M0–M5 与 G3–G6 全量验证期 n=' + (fullMs.n || '—') + ' · 单位 pp'),
        '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
        + '<thead><tr><th class="l">模型</th><th>MAE</th><th>RMSE</th><th>方向命中<small style="font-weight:400"> · walk-forward 回放</small></th><th>相关</th><th>≤1pp</th><th>n</th></tr></thead>'
        + '<tbody>' + mrows + '</tbody></table></div>'
        + '<div class="tbl-foot">' + (IS_LEGACY ? 'M0–M5 为 2024-01-02 起全量验证；G3–G5 为同一公共样本（' + (GN.sample ? GN.sample.start + ' → ' + GN.sample.end : '—') + '），两组样本区间不同，不直接横比。高亮为主推 G4。' : '各模型共用全量验证期 ' + (fullMs.start || '—') + ' → ' + (fullMs.end || '—') + '（n=' + (fullMs.n || '—') + '）。M3 / M4 / M5 / G6 均已按统一口径建模；G6 为 challenger，G7 提供区间，不改变主推 ' + mainKey + '。主指标与排名见上方汇报窗口卡。') + '</div></div>', false);

    return { html: html, mount: function () { chartNav(); } };
  }

  function ladderHtml(m) {
    var vals = ORDER.map(function (k) { return m[k]; }).filter(has);
    var mx = Math.max.apply(null, [0.05].concat(vals.map(function (v) { return Math.abs(v); })));
    return ORDER.map(function (k) {
      var v = m[k];
      var w = has(v) ? Math.max(Math.abs(v) / mx * 50, 1.2) : 0;
      var left = (v >= 0) ? 50 : 50 - w;
      var bg = v >= 0 ? 'var(--red)' : 'var(--green)';
      return '<div class="lad ' + (k === 'm5' ? 'focus' : '') + '">'
        + '<span class="tag" style="' + tagStyle(MC[k]) + '">' + MS[k] + '</span>'
        + '<span class="nm">' + MSUB[k] + '</span>'
        + '<span class="tr"><span class="bar" style="left:' + left + '%;width:' + w + '%;background:' + bg + '"></span></span>'
        + '<span class="v ' + cls(v) + '">' + pct(v) + '</span>'
        + '</div>';
    }).join('');
  }

  function chartNav() {
    var dates = S.dates, nav = S.nav, bench = S.bench, ret = S.ret, bret = S.benchRet;
    var benchIdx = dates.indexOf(M.benchmark_change);
    if (benchIdx < 0) { for (var j = 0; j < dates.length; j++) { if (dates[j] >= M.benchmark_change) { benchIdx = j; break; } } }
    chart('c-nav', {
      animationDuration: 600,
      textStyle: { fontFamily: FONT },
      tooltip: Object.assign({
        trigger: 'axis', confine: true,
        formatter: function (p) {
          var i = p[0].dataIndex;
          return '<b>' + dates[i] + '</b><br>单位净值 ' + fn(nav[i], 4) + ' 元　当日 ' + pct(ret[i]) + '<br>合同基准代理复刻 ' + fn(bench[i], 4) + '　当日 ' + pct(bret[i]);
        }
      }, TIPBASE),
      legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
      grid: { left: 8, right: 10, top: 34, bottom: 46, containLabel: true },
      xAxis: axCat(dates),
      yAxis: [
        axVal({ scale: true, axisLabel: { color: C.ink3, fontSize: 11, formatter: function (v) { return v.toFixed(2); } } }),
        { type: 'value', scale: true, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 11, formatter: function (v) { return v.toFixed(2); } }, splitLine: { show: false } }
      ],
      dataZoom: zoomCfg(dates),
      series: [
        {
          name: '单位净值', type: 'line', data: nav, showSymbol: false,
          lineStyle: { width: 2, color: C.navy }, itemStyle: { color: C.navy },
          areaStyle: { color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: 'rgba(30,93,74,.10)' }, { offset: 1, color: 'rgba(30,93,74,0)' }] } },
          markLine: {
            silent: true, symbol: 'none', lineStyle: { color: C.amber, type: 'dashed', width: 1 },
            label: { formatter: '基准变更 ' + M.benchmark_change.slice(5), position: 'insideEndTop', color: C.amber, fontSize: 11 },
            data: [{ xAxis: benchIdx }]
          }
        },
        { name: '合同基准代理复刻', type: 'line', data: bench, yAxisIndex: 1, showSymbol: false, lineStyle: { width: 1.6, color: C.amber, type: 'dashed' }, itemStyle: { color: C.amber } }
      ]
    });
  }

  /* ============================================================
     5. 视图：上日收盘
     ============================================================ */
  var FACT_UI = ['SOX 费城半导体', '纳斯达克 100', '恒生科技', '中证 800', '创业板指', '美元兑人民币', '港元兑人民币', '中债（债券）'];

  function pctile(dateStr, fi, val) {
    if (!has(val)) return null;
    var lo = 0, hi = F.dates.length - 1, idx = -1;
    while (lo <= hi) { var mid = (lo + hi) >> 1; if (F.dates[mid] <= dateStr) { idx = mid; lo = mid + 1; } else hi = mid - 1; }
    if (idx < 0) return null;
    var from = Math.max(0, idx - 251), n = 0, less = 0;
    for (var i = from; i <= idx; i++) {
      var v = F.rows[i][fi];
      if (v === null) continue;
      n++; if (v <= val) less++;
    }
    return n ? less / n * 100 : null;
  }

  function liveEmptyBlock(title, meta, reason) {
    return '<div class="fig"><div class="fig-h"><span class="cap">' + title + '</span><span class="note">' + (meta || '未接入') + '</span></div>'
      + '<div class="note" style="line-height:1.8">' + reason + '</div></div>';
  }

  function liveQualitySection(q, snap, extraNote) {
    q = q || {};
    var rows = [
      ['持仓覆盖（占净值）', q.positions_weight_pct],
      ['现金 / 其他（未披露）', q.cash_or_other_pct],
      ['已覆盖持仓行情覆盖率', q.quote_coverage_of_positions_pct],
      ['代理行情占净值', has(q.proxy_weight_nav_pct) ? q.proxy_weight_nav_pct : q.proxy_weight_pct],
      ['行情缺失占净值', has(q.missing_weight_nav_pct) ? q.missing_weight_nav_pct : q.missing_weight_pct],
      ['休市归零占净值', has(q.closed_zero_weight_nav_pct) ? q.closed_zero_weight_nav_pct : q.closed_zero_weight_pct]
    ].map(function (r) {
      return '<tr><td class="l">' + r[0] + '</td><td>' + (has(r[1]) ? fn(r[1], 2) + '%' : '—') + '</td></tr>';
    }).join('');
    return '<section class="sec"><div class="sec-h"><h3>数据质量与持仓快照</h3><span class="meta">快照 ' + (snap || '—') + ' · 口径为占净值</span></div>'
      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl"><tbody>' + rows + '</tbody></table></div>'
      + '<div class="tbl-foot">' + (q.note || extraNote || '覆盖与代理均按占净值口径；缺失与休市归零单独列示，不做归一化放大。') + '</div></div></section>';
  }

  function liveLedgerSection() {
    var rows = (LIVE.ledger || []).slice().sort(function (a, b) { return String(b.d || '').localeCompare(String(a.d || '')); }).slice(0, 15);
    // 同一日期同时存在 live 与 replay 时把实时冻结排在前面，便于区分
    rows.sort(function (a, b) { return String(b.d || '').localeCompare(String(a.d || '')) || ((a.src === 'live' ? 0 : 1) - (b.src === 'live' ? 0 : 1)); });
    var body = rows.map(function (r) {
      var val = has(r.main) ? r.main : r.g4;
      var err = has(r.err) ? r.err : (has(val) && has(r.y) ? val - r.y : null);
      var kind = r.record_kind === 'live_freeze' ? '实时' : (r.record_kind === 'replay' ? '回放' : (r.src === 'live' ? '实时' : '回放'));
      return '<tr><td class="l">' + (r.d || '—') + '</td><td>' + kind + '</td><td class="' + cls(val) + '">' + pct(val) + '</td><td class="' + cls(r.y) + '">' + pct(r.y) + '</td><td>' + epp(err, 3) + '</td><td>' + (r.status === 'pending' ? '待回填' : '已回填') + '</td></tr>';
    }).join('');
    return foldSec('历史预测与回填（最近 15 条）', '实时冻结与历史回放分列显示 · 完整台账见「模型调整」',
      '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl"><thead><tr><th>估值日</th><th>来源</th><th>主推估算</th><th>当日实际</th><th>偏差</th><th>状态</th></tr></thead><tbody>' + (body || '<tr><td colspan="6" class="l t">暂无</td></tr>') + '</tbody></table></div>'
      + '<div class="tbl-foot">「实时」为当日冻结记录；「回放」为模型面板历史复现，不代表当时实时流水。</div></div>', false);
  }

  function renderLiveConsole(vm) {
    var options = vm.dates.map(function (x) {
      return '<option value="' + x.v + '"' + (x.v === vm.sel ? ' selected' : '') + '>' + x.label + '</option>';
    }).join('');
    var html = '<div class="toolbar">'
      + '<label class="tl">净值日 <select id="live-date">' + options + '</select></label>'
      + '<span class="note">' + vm.dateNote + '</span>'
      + '<span class="sp"></span><a class="btn btn-sm" href="' + hrefFor('backtest') + '">去回测验证</a></div>'
      + vm.heroHtml
      + '<section class="sec"><div class="sec-h"><h3>因子归因 · 对照</h3><span class="meta">' + vm.factorMeta + '</span></div>' + vm.factorHtml + '</section>'
      + foldSec(vm.m2Title, vm.m2Meta, vm.m2Body, false)
      + (vm.extraHtml || '')
      + (vm.qualityHtml || '')
      + (vm.ledgerHtml || '');
    return {
      html: html,
      mount: function () {
        if (vm.mount) vm.mount();
        var sel = document.getElementById('live-date');
        if (sel) sel.onchange = function () { state.liveDate = sel.value; render(); };
      }
    };
  }

  function livePanelVal(key, date) {
    var i = (P.dates || []).indexOf(date);
    if (i < 0 || !P.models || !P.models[key]) return null;
    return P.models[key][i];
  }

  function liveAnchorBefore(date) {
    var ds = S.dates || [], nv = S.nav || [];
    for (var i = ds.length - 1; i >= 0; i--) {
      if (ds[i] < date && has(nv[i])) return { nav: nv[i], d: ds[i] };
    }
    return { nav: null, d: '—' };
  }

  function liveFactorCoef(coef, name) {
    if (!coef) return null;
    if (has(coef['gamma_' + name])) return coef['gamma_' + name];
    var lower = String(name).toLowerCase();
    var keys = Object.keys(coef);
    for (var i = 0; i < keys.length; i++) {
      if (keys[i].toLowerCase() === 'gamma_' + lower) return coef[keys[i]];
    }
    if (has(coef['beta_' + lower])) return coef['beta_' + lower];
    return null;
  }

  function liveGenericHero(pc, mode, date, row) {
    var isReplay = mode === 'replay';
    var mainPct, estNav, anchorNav, anchorD, lo80 = null, hi80 = null, lo95 = null, hi95 = null;
    var actual = null, err = null, frozenAt = '', source = '', intervalNote = '';
    var modelVals = {};
    if (!isReplay) {
      mainPct = has(pc.pred_main_pct) ? pc.pred_main_pct : pc.main_pct;
      estNav = pc.est_nav_main;
      var an = pc.anchor || {};
      anchorNav = has(an.effective_nav) ? an.effective_nav : an.official_nav;
      anchorD = an.effective_nav_date || an.official_nav_date || '—';
      if (Array.isArray(pc.interval_80)) { lo80 = pc.interval_80[0]; hi80 = pc.interval_80[1]; }
      if (Array.isArray(pc.interval_95)) { lo95 = pc.interval_95[0]; hi95 = pc.interval_95[1]; }
      actual = pc.actual_ret_pct;
      frozenAt = pc.frozen_at || '';
      source = pc.source || 'eod_freeze';
      modelVals = { m2: pc.m2_pct, g3: pc.g3_pct, g4: pc.g4_pct, g5: pc.g5_pct };
      intervalNote = '上日收盘冻结块，评估日 ' + date;
    } else {
      var anc = liveAnchorBefore(date);
      anchorNav = anc.nav; anchorD = anc.d;
      actual = livePanelVal('__y__', date);
      var idx = (P.dates || []).indexOf(date);
      if (idx >= 0) actual = P.y[idx];
      mainPct = row && has(row.main) ? row.main : (row && has(row.g4) ? row.g4 : livePanelVal(CHAMP, date));
      modelVals = { m1: livePanelVal('m1', date), m2: livePanelVal('m2', date), m3: livePanelVal('m3', date), m4: livePanelVal('m4', date), m5: livePanelVal('m5', date), g3: livePanelVal('g3', date), g4: livePanelVal('g4', date), g5: livePanelVal('g5', date), g6: livePanelVal('g6', date) };
      if (!has(mainPct)) mainPct = modelVals[CHAMP] != null ? modelVals[CHAMP] : modelVals.g4;
      estNav = has(anchorNav) && has(mainPct) ? anchorNav * (1 + mainPct / 100) : null;
      err = has(mainPct) && has(actual) ? mainPct - actual : null;
      intervalNote = '历史回放（模型面板），该日期未保存区间';
    }
    var champKey = CHAMP;
    var modelDefs = isReplay ? [
      ['M1', '合同基准代理', 'm1'], ['M2', '前十大穿透', 'm2'], ['M3', '纯因子', 'm3'], ['M4', '因子+信号', 'm4'],
      ['M5', '在线集成', 'm5'], ['G3', '全持仓核心', 'g3'], ['G4', '两段校准', 'g4'], ['G5', '标准化岭', 'g5'], ['G6', '在线专家集成（challenger）', 'g6']
    ] : [
      ['M2', '前十大穿透', 'm2'], ['G3', '全持仓核心', 'g3'], ['G4', '两段校准', 'g4'], ['G5', '标准化岭', 'g5']
    ];
    var rows = modelDefs.map(function (d) {
      var v = has(modelVals[d[2]]) ? modelVals[d[2]] : null;
      var isMain = d[2] === champKey;
      var nav = has(v) && has(anchorNav) ? anchorNav * (1 + v / 100) : null;
      return '<tr' + (isMain ? ' class="hl"' : '') + '><td class="l"><b>' + d[0] + '</b> <span class="note">' + d[1] + '</span>' + (isMain ? ' <span class="v3-badge v3-b-main">主推</span>' : '') + '</td><td class="' + cls(v) + '">' + pct(v) + '</td><td>' + (has(nav) ? fn(nav, 4) : '—') + '</td></tr>';
    }).join('');
    var loNav = has(lo80) && has(anchorNav) ? anchorNav * (1 + lo80 / 100) : null;
    var hiNav = has(hi80) && has(anchorNav) ? anchorNav * (1 + hi80 / 100) : null;
    var loNav95 = has(lo95) && has(anchorNav) ? anchorNav * (1 + lo95 / 100) : null;
    var hiNav95 = has(hi95) && has(anchorNav) ? anchorNav * (1 + hi95 / 100) : null;
    var status = '';
    if (isReplay) {
      status = '<span class="hero-pill">历史回放</span>'
        + (has(actual) ? '<span>官方实际 <b class="' + cls(actual) + '">' + pct(actual) + '</b></span><span>偏差 <b class="' + cls(err) + '">' + epp(err, 3) + '</b></span>' : '<span>官方净值未披露</span>');
    } else {
      status = '<span class="hero-pill">收盘冻结</span><span>' + (frozenAt ? ('冻结于 ' + String(frozenAt).replace('T', ' ').slice(0, 16)) : ('来源 ' + source)) + '</span><span>研究估算，非官方净值</span>';
    }
    return '<section class="sec">'
      + '<div class="sec-h"><h3>' + championLabel() + ' · 主推估算</h3><span class="meta">净值日 ' + date + ' · 锚定 ' + anchorD + ' 官方净值 ' + fn(anchorNav, 4) + (isReplay ? ' · 历史回放' : ' · 上日收盘') + '</span></div>'
      + '<div class="live-top">'
      + '  <div>'
      + '    <div class="lh-tag">T 日涨跌幅估算 · 80% / 95% 区间</div>'
      + '    <div class="lh-num ' + cls(mainPct) + '">' + sg(mainPct, 2) + '<span class="pc">%</span></div>'
      + '    <div class="lh-sub">估算净值 <b>' + fn(estNav, 4) + '</b> · 区间<span class="note"> ' + intervalNote + '</span></div>'
      + '    <div class="lh-status">' + status + '</div>'
      + '    <div class="kv-grid" style="margin-top:12px">'
      + '      <div class="kv"><span>80% 区间</span><b>' + (has(lo80) ? pct(lo80) + ' ~ ' + pct(hi80) : '未保存') + '</b></div>'
      + '      <div class="kv"><span>80% 净值区间</span><b>' + (has(loNav) ? fn(loNav, 4) + ' ~ ' + fn(hiNav, 4) : '—') + '</b></div>'
      + '      <div class="kv"><span>95% 区间</span><b>' + (has(lo95) ? pct(lo95) + ' ~ ' + pct(hi95) : '未保存') + '</b></div>'
      + '      <div class="kv"><span>95% 净值区间</span><b>' + (has(loNav95) ? fn(loNav95, 4) + ' ~ ' + fn(hiNav95, 4) : '—') + '</b></div>'
      + '    </div>'
      + '  </div>'
      + '  <div>'
      + '    <table class="tbl"><thead><tr><th class="l">模型</th><th>T 日估算</th><th>估算净值</th></tr></thead><tbody>' + rows + '</tbody></table>'
      + '    <div class="note" style="margin-top:8px">' + (isReplay ? '历史回放按模型面板展示全部模型；主推 ' + championLabel() + '。' : '冻结块保存 M2 / G3 / G4 / G5；M1、M3、M4、M5、G6 在回测验证与模型调整中按面板回放展示，不在此处补造实时值。') + '</div>'
      + '  </div>'
      + '</div></section>';
  }

  function liveFactorGeneric(pc, mode) {
    if (mode === 'replay') {
      return liveEmptyBlock('因子归因', '回放日期无因子明细', '历史回放来自模型面板，只保存模型预测结果，未保存当日因子收益与暴露；不补造瀑布图或因子贡献。');
    }
    var rets = pc.factor_returns_pct || {};
    var coef = pc.g4_coef || {};
    var contrib = pc.g4_contrib_pct || {};
    var keys = Object.keys(rets);
    if (!keys.length && !has(contrib.core)) {
      return liveEmptyBlock('因子归因', '当前冻结块无因子明细', '当前冻结块没有因子收益或 G4 贡献分解。');
    }
    var betaCore = has(coef.beta_core) ? coef.beta_core : coef.beta;
    var rows = '<tr><td class="l t"><b>G3 核心</b><span class="note"> β core</span></td><td>—</td><td>' + fn(betaCore, 3) + '</td><td class="' + cls(contrib.core) + '">' + epp(contrib.core, 3) + '</td></tr>';
    keys.forEach(function (k) {
      var beta = liveFactorCoef(coef, k);
      var ret = rets[k];
      var c = has(beta) && has(ret) ? beta * ret : null;
      rows += '<tr><td class="l t"><b>' + k + '</b></td><td class="' + cls(ret) + '">' + pct(ret) + '</td><td>' + fn(beta, 3) + '</td><td class="' + cls(c) + '">' + epp(c, 3) + '</td></tr>';
    });
    rows += '<tr><td class="l t">α 截距<span class="note"> 滚动残差</span></td><td>—</td><td>' + fn(coef.alpha, 4) + '</td><td class="' + cls(contrib.alpha) + '">' + epp(contrib.alpha, 3) + '</td></tr>';
    rows += '<tr><td class="l t">费用</td><td>—</td><td>—</td><td class="' + cls(contrib.fee) + '">' + epp(contrib.fee, 3) + '</td></tr>';
    var chartFig = '<figure class="fig"><div class="fig-h"><span class="cap">G4 因子贡献瀑布</span><span class="note">贡献 = β × 当日因子收益 · 单位 pp</span></div><div id="c-wf-gen" class="chart h260"></div></figure>';
    var tableFig = '<div class="fig"><div class="fig-h"><span class="cap">G4 闭合中的因子贡献</span><span class="note">冻结块因子构成 · 主推 ' + championShort() + '</span></div>'
      + '<div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">项目</th><th>当日涨跌</th><th>暴露系数</th><th>贡献 pp</th></tr></thead><tbody>' + rows + '</tbody></table></div>'
      + '<div class="note" style="margin-top:8px">因子贡献 = β × 当日因子收益；β 为当日冻结 G4 系数，合计因子贡献 ' + epp(contrib.factors, 3) + '。' + (CHAMP === 'g4' ? '' : '主推为 ' + championShort() + '，本块仅展示 G4 对照闭合。') + '</div></div>';
    return '<div class="g g-2">' + chartFig + tableFig + '</div>';
  }

  function chartFactorWaterfallGeneric(pc) {
    var el = document.getElementById('c-wf-gen');
    if (!el) return;
    var coef = pc.g4_coef || {}, rets = pc.factor_returns_pct || {}, contrib = pc.g4_contrib_pct || {};
    var items = [];
    if (has(contrib.core)) items.push(['G3核心', contrib.core]);
    Object.keys(rets).forEach(function (k) {
      var b = liveFactorCoef(coef, k), r = rets[k];
      if (has(b) && has(r)) items.push([k, b * r]);
    });
    if (has(contrib.alpha)) items.push(['α', contrib.alpha]);
    if (has(contrib.fee)) items.push(['费用', contrib.fee]);
    var total = has(pc.g4_pct) ? pc.g4_pct : (has(pc.g4_calib_pct) ? pc.g4_calib_pct : null);
    if (!items.length) { el.className = 'v3-empty'; el.textContent = '暂无因子贡献数据'; return; }
    if (!has(total)) total = items.reduce(function (s, x) { return s + Number(x[1] || 0); }, 0);
    var base = [], val = [], colors = [], labels = [], tips = [], lblPos = [], cats = [];
    var cum = 0, lo = 0, hi = 0;
    function barLabel(v) { var av = Math.abs(v); if (av < 0.005) return '0'; return (v > 0 ? '+' : '−') + av.toFixed(2); }
    items.forEach(function (it) {
      var v = Number(it[1] || 0);
      base.push(Math.min(cum, cum + v)); val.push(Math.abs(v));
      colors.push(v >= 0 ? C.red : C.green);
      labels.push(barLabel(v)); lblPos.push(v < 0 ? 'bottom' : 'top');
      tips.push(it[0] + '：' + sg(v, 3) + 'pp'); cats.push(it[0]);
      cum += v; lo = Math.min(lo, cum); hi = Math.max(hi, cum);
    });
    base.push(Math.min(0, total)); val.push(Math.abs(total)); colors.push(C.navy);
    labels.push(barLabel(total)); lblPos.push('top'); tips.push('G4 合计：' + sg(total, 3) + 'pp'); cats.push('合计');
    var span = Math.max(hi - lo, 0.01);
    var step = [0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.5, 1].filter(function (x) { return span / x <= 4.5; })[0] || 1;
    var yMin = Math.floor(lo / step - 1e-9) * step, yMax = Math.ceil(hi / step + 1e-9) * step;
    var mobWf = window.innerWidth <= 720;
    chart('c-wf-gen', {
      animationDuration: 400,
      textStyle: { fontFamily: FONT },
      tooltip: Object.assign({ trigger: 'item', confine: true, formatter: function (p) { return tips[p.dataIndex] || ''; } }, TIPBASE),
      grid: { left: 4, right: 10, top: 24, bottom: 2, containLabel: true },
      xAxis: { type: 'category', data: cats, axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 10, interval: 0, rotate: cats.length > 5 ? 45 : 0, margin: 7 } },
      yAxis: {
        type: 'value', min: yMin, max: yMax, interval: step,
        axisLabel: { color: C.ink3, fontSize: 10.5, formatter: function (v) { return Math.abs(v) < 1e-9 ? '0' : v.toFixed(step < 0.1 ? 2 : 1); } },
        splitLine: { lineStyle: { color: C.grid, type: 'dashed' } }, axisLine: { show: false }
      },
      series: [
        { type: 'bar', stack: 'w', stackStrategy: 'all', silent: true, itemStyle: { color: 'rgba(0,0,0,0)' }, data: base, barWidth: mobWf ? '52%' : '46%', barMaxWidth: 26 },
        {
          type: 'bar', stack: 'w', stackStrategy: 'all', barWidth: mobWf ? '52%' : '46%', barMaxWidth: 26,
          data: val.map(function (v, i) { return { value: v, itemStyle: { color: colors[i] }, label: { position: lblPos[i] || 'top' } }; }),
          label: { show: true, position: 'top', fontSize: 10, color: C.ink2, distance: 3, formatter: function (p) { return labels[p.dataIndex]; } }
        }
      ]
    });
  }

  function liveM2Generic(pc, mode) {
    if (mode === 'replay') {
      return liveEmptyBlock('持仓穿透', '回放日期无持仓快照', '历史回放来自模型面板，未保存当日持仓权重与个股涨跌；不输出前十大穿透明细。');
    }
    var ps = pc.positions || [];
    if (!ps.length) {
      return liveEmptyBlock('持仓穿透', '无持仓快照', '当前冻结块未包含持仓明细。');
    }
    var top = ps.slice(0, 10), rest = ps.slice(10);
    function sum(arr, k) { var s = 0; arr.forEach(function (x) { if (has(x[k])) s += x[k]; }); return s; }
    var topW = sum(top, 'w_pct'), topC = sum(top, 'contrib_pct');
    var restW = sum(rest, 'w_pct'), restC = sum(rest, 'contrib_pct');
    var allC = sum(ps, 'contrib_pct');
    var q = pc.quality || {};
    var cash = has(q.cash_or_other_pct) ? q.cash_or_other_pct : (has(q.positions_weight_pct) ? 100 - q.positions_weight_pct : null);
    var fee = has(pc.fee_pct) ? Math.abs(pc.fee_pct) : 0;
    var body = top.map(function (x) {
      var nm = (x.name || x.code || '—');
      return '<tr><td class="l t m2h"><b class="code">' + (x.code || '—') + '</b><span class="nm">' + nm + '</span></td><td>' + fn(x.w_pct, 2) + '</td><td class="' + cls(x.today_ret_pct) + '">' + pct(x.today_ret_pct) + '</td><td class="' + cls(x.contrib_pct) + '">' + epp(x.contrib_pct, 3) + '</td></tr>';
    }).join('');
    body += '<tr class="sum"><td class="l t m2h">前十大合计（' + top.length + ' 只）</td><td>' + fn(topW, 2) + '</td><td>—</td><td class="' + cls(topC) + '">' + epp(topC, 3) + '</td></tr>';
    if (rest.length) {
      body += '<tr><td class="l t m2h">其余持仓<span class="nm sec">非前十大（' + rest.length + ' 只）</span></td><td>' + fn(restW, 2) + '</td><td>—</td><td class="' + cls(restC) + '">' + epp(restC, 3) + '</td></tr>';
    }
    body += '<tr><td class="l t m2h">现金 / 其他<span class="nm sec">未披露或不计行情</span></td><td>' + (has(cash) ? fn(cash, 2) : '—') + '</td><td>—</td><td>—</td></tr>';
    body += '<tr><td class="l t m2h">费用<span class="nm sec">按日计提</span></td><td>—</td><td>—</td><td>' + epp(-fee, 3) + '</td></tr>';
    body += '<tr class="hl"><td class="l t m2h">持仓贡献合计</td><td>' + fn(sum(ps, 'w_pct'), 2) + '</td><td>—</td><td class="' + cls(allC - fee) + '">' + epp(allC - fee, 3) + '</td></tr>';
    return '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">持仓</th><th>权重 %</th><th>当日涨跌 %</th><th>贡献 pp</th></tr></thead><tbody>' + body + '</tbody></table></div>'
      + '<div class="tbl-foot">前十大 / 其余持仓按最新披露持仓与冻结行情计算；未单列「残差」收益，现金/其他不参与行情贡献；持仓贡献合计（未计残差）不等于主推估算。</div></div>';
  }

  function liveExtraGeneric(pc, mode) {
    if (mode === 'replay') return '';
    var gc = pc.g4_contrib_pct || {};
    var sumGc = ['core', 'factors', 'alpha', 'fee'].reduce(function (s, k) { return s + (has(gc[k]) ? Number(gc[k]) : 0); }, 0);
    var gcRows = [
      ['G3 核心贡献', gc.core], ['因子调整', gc.factors], ['截距 alpha', gc.alpha], ['费用', gc.fee], ['G4 校准合计', has(gc.core) ? sumGc : null]
    ].map(function (r) { return '<tr><td class="l">' + r[0] + '</td><td class="' + cls(r[1]) + '">' + epp(r[1], 3) + '</td></tr>'; }).join('');
    var comps = pc.comps_pct || {};
    var compRows = Object.keys(comps.factors || {}).map(function (k) { return '<tr><td class="l">因子 ' + k + '</td><td class="' + cls(comps.factors[k]) + '">' + pct(comps.factors[k]) + '</td></tr>'; }).join('');
    var top = (pc.top_contrib || []).slice(0, 10);
    var trows = top.map(function (x) {
      var fxOnly = x.fx_ret_pct && Math.abs(x.local_ret_pct || 0) < 1e-9 ? ' <span class="v3-badge">仅汇率</span>' : '';
      return '<tr><td class="l">' + x.name + '<span class="sm"> ' + x.code + '</span></td><td>' + x.market + '</td><td>' + fn(x.w_pct, 2) + '%</td><td class="' + cls(x.local_ret_pct) + '">' + pct(x.local_ret_pct) + '</td><td class="' + cls(x.fx_ret_pct) + '">' + pct(x.fx_ret_pct) + '</td><td class="' + cls(x.contrib_pct) + '"><b>' + epp(x.contrib_pct, 3) + '</b></td><td>' + (x.proxy ? '代理' : (x.closed_zero ? '休市归零' : (x.quality === 'ok' || x.market_status === 'traded' ? '本地' : '—'))) + fxOnly + '</td></tr>';
    }).join('');
    var mainNote = CHAMP === 'g4' ? '主推为 G4' : ('主推为 ' + championShort() + '，G4 仅作对照');
    return '<section class="sec"><div class="sec-h"><h3>G4 闭合校验与贡献分解</h3><span class="meta">' + mainNote + ' · 闭合 ' + epp(pc.g4_closure_check != null ? pc.g4_closure_check : pc.g4_closure_pct, 3) + '</span></div>'
      + '<div class="g g-2"><div class="fig"><div class="fig-h"><span class="cap">G4 两段式校准贡献</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">部分</th><th>贡献</th></tr></thead><tbody>' + gcRows + '</tbody></table></div><div class="tbl-foot">系数取自当日冻结值；' + mainNote + '。</div></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">核心与因子拆分</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">项目</th><th>贡献</th></tr></thead><tbody>'
      + '<tr><td class="l">G3 核心</td><td class="' + cls(comps.g3_core) + '">' + pct(comps.g3_core) + '</td></tr>' + compRows
      + '<tr><td class="l">费用</td><td class="' + cls(comps.fee) + '">' + pct(comps.fee) + '</td></tr></tbody></table></div></div></div></section>'
      + (top.length ? '<section class="sec"><div class="sec-h"><h3>持仓贡献 Top ' + top.length + '（估算）</h3><span class="meta">按占净值权重排序 · 共 ' + top.length + ' 条 · 单位 %</span></div>'
        + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep tbl-wide"><thead><tr><th class="l">持仓</th><th>市场</th><th>占净值</th><th>本币涨跌</th><th>汇率</th><th>含汇率贡献</th><th class="l">取价</th></tr></thead><tbody>' + trows + '</tbody></table></div>'
        + '<div class="tbl-foot">贡献 = 占净值权重 × 含汇率涨跌；代理行情、休市归零与仅汇率持仓单独标注。</div></div></section>' : '');
  }

  function buildLiveVMGeneric() {
    var rt = D.rt || {};
    var pc = rt.prev_close || {};
    var defDate = pc.valuation_date || ((GN.live || {}).valuation_date) || M.live_date || '';
    var led = (LIVE.ledger || []).slice().sort(function (a, b) { return String(b.d || '').localeCompare(String(a.d || '')); });
    var replayMap = {};
    led.forEach(function (r) { if (r.d && r.d !== defDate) replayMap[r.d] = r; });
    var sel = state.liveDate;
    if (!(sel === defDate || replayMap[sel])) sel = defDate;
    var mode = sel === defDate ? 'freeze' : 'replay';
    var row = mode === 'replay' ? replayMap[sel] : null;
    var dates = [{ v: defDate, label: defDate + ' · 收盘冻结' }];
    Object.keys(replayMap).sort().reverse().forEach(function (d) { dates.push({ v: d, label: d + ' · 回放' }); });
    var dateNote = mode === 'freeze'
      ? '上日收盘冻结 · 主推 <b>' + championLabel() + '</b> · 冻结于 ' + String(pc.frozen_at || '').replace('T', ' ').slice(0, 16)
      : '历史回放：来自模型面板，按当日可见信息复现，非实时记录';
    var q = mode === 'freeze' ? (pc.quality || (rt.today_live || {}).quality || {}) : null;
    var qualityHtml = mode === 'freeze'
      ? liveQualitySection(q, pc.as_of || pc.frozen_at || sel, pc.note || '')
      : '<section class="sec"><div class="sec-h"><h3>数据质量与持仓快照</h3><span class="meta">回放日期无质量块</span></div>' + liveEmptyBlock('数据质量与持仓快照', '历史回放', '模型面板回放未保存当日覆盖与代理质量字段；此处不沿用当前快照冒充历史质量。') + '</section>';
    return {
      dates: dates, sel: sel, dateNote: dateNote,
      heroHtml: liveGenericHero(pc, mode, sel, row),
      factorMeta: mode === 'freeze' ? ('G4 因子贡献 · ' + sel) : ('历史回放 · ' + sel),
      factorHtml: liveFactorGeneric(pc, mode),
      m2Title: 'M2 持仓穿透：前十大 + 残差 + 费用',
      m2Meta: mode === 'freeze' ? ('冻结块 ' + sel + ' · 公告持仓') : ('回放 ' + sel + ' · 无持仓快照'),
      m2Body: liveM2Generic(pc, mode),
      extraHtml: liveExtraGeneric(pc, mode),
      qualityHtml: qualityHtml,
      ledgerHtml: liveLedgerSection(),
      mount: function () { if (mode === 'freeze') chartFactorWaterfallGeneric(pc); }
    };
  }

  function buildLiveVM012920() {
    var a = ATTR[state.liveDate] || A[A.length - 1];
    var dates = A.map(function (x) { return x.d; }).reverse().map(function (d) { return { v: d, label: d + ' · 因子回放' }; });
    var dateNote = (a.d === M.live_date ? ('因子已齐（' + a.d + ' 收盘）' + (has(a.y) ? ' · 官方已回填 ' + pct(a.y) : '')) : '历史回放：按当日盘前可见信息复现');
    var frows = '';
    for (var i = 0; i < 8; i++) {
      var x = a.x[i], b = a.beta[i], c = a.c[FACT_NAMES[i]];
      var pk = pctile(a.d, i, x);
      frows += '<tr><td class="l t">' + FACT_UI[i] + '</td><td>' + pct(x) + '</td><td>' + (has(pk) ? fn(pk, 0) + '%' : '—') + '</td><td>' + fn(b, 3) + '</td><td class="' + cls(c) + '">' + epp(c, 3) + '</td></tr>';
    }
    frows += '<tr><td class="l t">持仓信号（M2）</td><td>' + pct(a.m.m2) + '</td><td>—</td><td>' + fn(a.beta[8], 3) + '</td><td class="' + cls(a.c.m2sig) + '">' + epp(a.c.m2sig, 3) + '</td></tr>';
    frows += '<tr><td class="l t">α 截距</td><td>—</td><td>—</td><td>—</td><td class="' + cls(a.c.alpha) + '">' + epp(a.c.alpha, 3) + '</td></tr>';
    frows += '<tr class="sum hl"><td class="l t">M4 合计</td><td>—</td><td>—</td><td>—</td><td class="' + cls(a.m.m4) + '">' + epp(a.m.m4, 3) + '</td></tr>';

    var factorHtml = '<div class="g g-main">'
      + '  <figure class="fig">'
      + '    <div class="fig-h"><span class="cap">因子贡献瀑布</span><span class="note">贡献 = β × 当日因子收益 · 单位 pp</span></div>'
      + '    <div id="c-wf" class="chart h300"></div>'
      + '  </figure>'
      + '  <div class="fig">'
      + '    <div class="fig-h"><span class="cap">因子输入、暴露与贡献</span><span class="note">近一年分位 = 252 日位置</span></div>'
      + '    <div class="tbl-scroll"><table class="tbl tbl-x"><thead><tr><th class="l">因子</th><th>当日</th><th>分位</th><th>β</th><th>贡献</th></tr></thead><tbody>' + frows + '</tbody></table></div>'
      + '    <div class="note" style="margin-top:8px">β 由 [t−60, t−1] 去均值 + 岭回归 + 非负约束拟合；α 为窗口均值残差。</div>'
      + '  </div>'
      + '</div>';

    var m2Body = '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
      + '<thead><tr><th class="l">持仓</th><th>权重 %</th><th>当日涨跌 %</th><th>贡献 pp</th></tr></thead>'
      + '<tbody>' + m2Table(a) + '</tbody></table></div>'
      + '<div class="tbl-foot">残差 = 股票仓位 88.32% 中未被前十大覆盖的部分，收益用 (基准 − 15%×中债) / 85% 代理；费用 = 1.40%/年 × 自然日间隔 / 365。逐项四舍五入到 0.001pp，合计可能有 ±0.003pp 舍入误差。</div></div>';

    var rt = RS.data || D.rt || window.__RT__ || {};
    var q = (rt.t && rt.t.quality) || ((rt.today_live || {}).quality) || {};
    var snapv = rt.t && rt.t.snap;
    if (snapv && typeof snapv === 'object') snapv = snapv.asof || snapv.as_of || snapv.date || '';
    var qsnap = (rt.t && rt.t.as_of) || snapv || q.snapshot_asof || (GN.live || {}).snapshot_asof || '—';
    var qhtml = liveQualitySection(q, qsnap, '');
    return {
      dates: dates, sel: a.d, dateNote: dateNote,
      heroHtml: gnLiveCard(a.d),
      factorMeta: 'M4 仅作对照，主推仍 G4 · ' + a.d,
      factorHtml: factorHtml,
      m2Title: 'M2 持仓穿透：前十大 + 残差 + 费用',
      m2Meta: '持仓快照 2026-09-30 · 公告 2026-10-27',
      m2Body: m2Body,
      extraHtml: '',
      qualityHtml: qhtml,
      ledgerHtml: liveLedgerSection(),
      mount: function () { chartWaterfall(a); }
    };
  }

  function viewLive() {
    return renderLiveConsole(IS_LEGACY ? buildLiveVM012920() : buildLiveVMGeneric());
  }

  var FACT_NAMES = ['SOX', 'NDX', 'HSTECH', 'CSI800', 'CYB', 'USD', 'HKD', 'CBOND'];

  function m2Table(a) {
    var sw = 0, sc = 0;
    var rows = a.top.map(function (t) {
      sw += t.w; sc += t.c;
      return '<tr><td class="l t m2h"><b class="code">' + t.code + '</b><span class="nm">' + t.name + '</span></td><td>' + fn(t.w, 2) + '</td><td class="' + cls(t.r) + '">' + pct(t.r) + '</td><td class="' + cls(t.c) + '">' + epp(t.c, 3) + '</td></tr>';
    }).join('');
    rows += '<tr class="sum"><td class="l t m2h">前十大合计（' + a.top.length + ' 只）</td><td>' + fn(sw, 2) + '</td><td>—</td><td class="' + cls(sc) + '">' + epp(sc, 3) + '</td></tr>';
    rows += '<tr><td class="l t m2h">残差<span class="nm sec">非前十大，股票基准代理</span></td><td>' + fn(a.resid.w, 2) + '</td><td>' + pct(a.resid.r) + '</td><td class="' + cls(a.resid.c) + '">' + epp(a.resid.c, 3) + '</td></tr>';
    rows += '<tr><td class="l t m2h">费用<span class="nm sec">管理 1.20% + 托管 0.20% / 年</span></td><td>—</td><td>—</td><td>' + epp(-a.fee, 3) + '</td></tr>';
    rows += '<tr class="hl"><td class="l t m2h">M2 持仓穿透 合计</td><td>—</td><td>—</td><td class="' + cls(a.m.m2) + '">' + epp(a.m.m2, 3) + '</td></tr>';
    return rows;
  }

  function chartWaterfall(a) {
    var items = [
      ['alpha', 'α 截距'], ['SOX', 'SOX 费半'], ['NDX', '纳指 100'], ['HSTECH', '恒生科技'], ['CSI800', '中证 800'],
      ['CYB', '创业板指'], ['USD', '美元'], ['HKD', '港元'], ['CBOND', '中债'], ['m2sig', '持仓信号']
    ];
    var base = [], val = [], colors = [], labels = [], tips = [], lblPos = [];
    var cum = 0, lo = 0, hi = 0;
    function barLabel(v) {
      var av = Math.abs(v);
      if (av < 0.005) return '0';
      return (v > 0 ? '+' : '−') + av.toFixed(2);
    }
    items.forEach(function (it) {
      var v = a.c[it[0]] || 0;
      base.push(Math.min(cum, cum + v));
      val.push(Math.abs(v));
      colors.push(v >= 0 ? C.red : C.green);
      labels.push(barLabel(v));
      lblPos.push(v < 0 ? 'bottom' : 'top');
      tips.push(it[1] + '：' + sg(v, 3) + 'pp');
      cum += v;
      lo = Math.min(lo, cum); hi = Math.max(hi, cum);
    });
    base.push(Math.min(0, cum)); val.push(Math.abs(cum)); colors.push(C.navy);
    labels.push(barLabel(cum));
    lblPos.push('top');
    tips.push('M4 合计：' + sg(cum, 2) + '%');
    // y 轴按实际数据取整刻度，避免上下大段空白
    var span = Math.max(hi - lo, 0.01);
    var step = [0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.5, 1].filter(function (x) { return span / x <= 4.5; })[0] || 1;
    var yMin = Math.floor(lo / step - 1e-9) * step, yMax = Math.ceil(hi / step + 1e-9) * step;
    var cats = ['α', 'SOX', '纳指100', '恒生科技', '中证800', '创业板', '美元', '港元', '中债', '信号', '合计'];
    var mobWf = window.innerWidth <= 720;
    chart('c-wf', {
      animationDuration: 500,
      textStyle: { fontFamily: FONT },
      tooltip: Object.assign({ trigger: 'item', confine: true, formatter: function (p) { return tips[p.dataIndex] || ''; } }, TIPBASE),
      grid: { left: 4, right: 10, top: 24, bottom: 2, containLabel: true },
      xAxis: { type: 'category', data: cats, axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 10, interval: 0, rotate: 90, margin: 7, lineHeight: 12 } },
      yAxis: {
        type: 'value', min: yMin, max: yMax, interval: step,
        axisLabel: { color: C.ink3, fontSize: 10.5, formatter: function (v) { return Math.abs(v) < 1e-9 ? '0' : v.toFixed(step < 0.1 ? 2 : 1); } },
        splitLine: { lineStyle: { color: C.grid, type: 'dashed' } }, axisLine: { show: false }
      },
      series: [
        { type: 'bar', stack: 'w', stackStrategy: 'all', silent: true, itemStyle: { color: 'rgba(0,0,0,0)' }, data: base, barWidth: mobWf ? '52%' : '46%', barMaxWidth: 26 },
        {
          type: 'bar', stack: 'w', stackStrategy: 'all', barWidth: mobWf ? '52%' : '46%', barMaxWidth: 26,
          data: val.map(function (v, i) { return { value: v, itemStyle: { color: colors[i] }, label: { position: lblPos[i] || 'top' } }; }),
          label: { show: true, position: 'top', fontSize: 10, color: C.ink2, distance: 3, formatter: function (p) { return labels[p.dataIndex]; } }
        }
      ]
    });
  }

  /* ============================================================
     6. 视图：回测验证
     ============================================================ */
  function presetRange(p) {
    var last = P.dates[N - 1];
    if (p === 'all') return [P.dates[0], last];
    if (p === 'oos') return ['2024-01-01', last];
    if (p === 'y') return [LASTYR + '-01-01', last];
    if (p === 'h2') return [LASTYR + '-07-01', last];
    if (p === 'r60') return [P.dates[N - 60], last];
    return [P.dates[0], last];
  }
  function idxGE(d) {
    for (var i = 0; i < N; i++) if (P.dates[i] >= d) return i;
    return N - 1;
  }
  function idxLE(d) {
    for (var i = N - 1; i >= 0; i--) if (P.dates[i] <= d) return i;
    return 0;
  }

  function applyBacktestQuery() {
    var q = healthQuery();
    var hasQ = q.focus || q.from || q.to || q.models;
    if (!hasQ) { state.bt._q = ''; return; }
    var sig = [q.focus || '', q.from || '', q.to || '', q.models || ''].join('|');
    if (state.bt._q === sig) return;
    state.bt._q = sig;
    if (q.from) state.bt.from = q.from;
    if (q.to) state.bt.to = q.to;
    if (q.from && q.to && q.from > q.to) { state.bt.from = q.to; state.bt.to = q.from; }
    var f = String(q.focus || '').toLowerCase();
    if (f && ORDER.indexOf(f) >= 0) state.bt.focus = f;
    if (q.models === 'all') state.bt.models = ORDER.slice();
    else if (q.models) {
      var ms = q.models.split(',').filter(function (k) { return ORDER.indexOf(k) >= 0; });
      if (ms.length) state.bt.models = ms;
    }
    state.bt.page = 0; state.bt.flag = false;
  }
  function viewBacktest() {
    applyBacktestQuery();
    var bt = state.bt;
    var i0 = idxGE(bt.from), i1 = idxLE(bt.to);
    if (i1 < i0) i1 = i0;
    var sel = ORDER.filter(function (k) { return bt.models.indexOf(k) >= 0; });
    if (!sel.length) sel = [ORDER.indexOf(CHAMP) >= 0 ? CHAMP : (ORDER[0] || 'm1')];
    var ms = sel.map(function (k) { var m = metrics(P.models[k], P.y, i0, i1); if (!m) m = { n: 0, mae: null, rmse: null, hit: null, corr: null, in05: null, in1: null, bias: null, maxae: null, te: null }; m.k = k; return m; });
    var m1m = metrics(P.models.m1, P.y, i0, i1);
    var fk = bt.focus;
    var fd = P.models[fk];

    function mnOf(key) { var a = ms.map(function (x) { return x[key]; }).filter(has); return a.length ? Math.min.apply(null, a) : null; }
    function mxOf(key) { var a = ms.map(function (x) { return x[key]; }).filter(has); return a.length ? Math.max.apply(null, a) : null; }
    var best = { mae: mnOf('mae'), rmse: mnOf('rmse'), hit: mxOf('hit'), corr: mxOf('corr'), in1: mxOf('in1'), te: mnOf('te'), maxae: mnOf('maxae') };

    var mrows = ms.map(function (x) {
      var rel = (has(x.mae) && has(m1m.mae) && m1m.mae) ? 1 - x.mae / m1m.mae : null;
      return '<tr class="' + (x.k === CHAMP ? 'hl' : '') + '">'
        + '<td class="l t"><span class="tag" style="' + tagStyle(MC[x.k]) + '">' + MS[x.k] + '</span>' + MSUB[x.k] + '</td>'
        + '<td class="' + (x.mae === best.mae ? 'best' : '') + '">' + fn(x.mae, 3) + '</td>'
        + '<td class="' + (x.rmse === best.rmse ? 'best' : '') + '">' + fn(x.rmse, 3) + '</td>'
        + '<td class="' + (x.hit === best.hit ? 'best' : '') + '">' + fn(x.hit * 100, 1) + '%</td>'
        + '<td class="' + (x.corr === best.corr ? 'best' : '') + '">' + fn(x.corr, 3) + '</td>'
        + '<td class="' + (x.in1 === best.in1 ? 'best' : '') + '">' + fn(x.in1 * 100, 1) + '%</td>'
        + '<td class="' + (x.te === best.te ? 'best' : '') + '">' + fn(x.te, 2) + '%</td>'
        + '<td class="' + (x.maxae === best.maxae ? 'best' : '') + '">' + fn(x.maxae, 2) + '</td>'
        + '<td>' + (x.k === 'm1' || !has(m1m.mae) || !has(x.mae) ? '—' : ((rel >= 0 ? '−' : '+') + fn(Math.abs(rel) * 100, 1) + '%')) + '</td>'
        + '</tr>';
    }).join('');

    // 逐日明细
    var rowsIdx = [];
    for (var i = i0; i <= i1; i++) rowsIdx.push(i);
    function ferr(i) { return (has(fd[i]) && has(P.y[i])) ? fd[i] - P.y[i] : null; }
    if (bt.flag) rowsIdx = rowsIdx.filter(function (i) { var e = ferr(i); return e !== null && Math.abs(e) > 1; });
    if (bt.sort === 'abs') rowsIdx.sort(function (a, b) { return Math.abs(ferr(b) || 0) - Math.abs(ferr(a) || 0); });
    else rowsIdx.reverse();
    var total = rowsIdx.length;
    var PAGE = 12;
    var pages = Math.max(1, Math.ceil(total / PAGE));
    if (bt.page >= pages) bt.page = pages - 1;
    if (bt.page < 0) bt.page = 0;
    var slice = rowsIdx.slice(bt.page * PAGE, bt.page * PAGE + PAGE);
    var drows = slice.map(function (i) {
      var d = P.dates[i], e = ferr(i), y = P.y[i];
      if (LEARN[d]) e = LEARN[d].err;
      var canGo = IS_LEGACY ? !!ATTR[d] : (d === (GN.live && GN.live.valuation_date) || !!ATTR[d]);
      var liveHref = hrefFor('live');
      var tds = '<td class="l">' + (canGo ? '<a href="' + liveHref + '" onclick="__go(\'live\',\'' + d + '\');return false;" style="border-bottom:1px dashed var(--acc);color:var(--acc-2);font-weight:600">' + d + '</a>' : d) + '</td>'
        + '<td class="' + cls(y) + '">' + pct(y) + '</td>';
      ORDER.forEach(function (k) {
        tds += '<td class="' + cls(P.models[k][i]) + '">' + pct(P.models[k][i]) + '</td>';
      });
      tds += '<td>' + epp(e, 3) + '</td>';
      tds += '<td>' + (e === null ? '—' : (Math.abs(e) > 1 ? '<span class="badge">&gt;1pp</span>' : '<span class="badge ok">≤1pp</span>')) + '</td>';
      return '<tr>' + tds + '</tr>';
    }).join('');

    var presetBtns = PRESETS.map(function (p) {
      var r = presetRange(p[0]);
      var on = (r[0] === bt.from && r[1] === bt.to);
      return '<button data-p="' + p[0] + '" class="' + (on ? 'on' : '') + '">' + p[1] + '</button>';
    }).join('');
    var toggles = ORDER.map(function (k) {
      var on = bt.models.indexOf(k) >= 0;
      return '<span class="toggle ' + (on ? 'on' : '') + '" data-k="' + k + '"><i style="background:' + MC[k] + '"></i>' + MS[k] + '</span>';
    }).join('');
    var focusOpts = ORDER.map(function (k) { return '<option value="' + k + '"' + (k === fk ? ' selected' : '') + '>' + MN[k] + '</option>'; }).join('');

    var html = ''
      + '<div class="toolbar">'
      + '  <div class="seg" id="bt-presets">' + presetBtns + '</div>'
      + '  <span class="tl">区间</span><input type="date" id="bt-from" aria-label="回测区间起始日期" value="' + bt.from + '" min="' + P.dates[0] + '" max="' + P.dates[N - 1] + '">'
      + '  <span class="tl">至</span><input type="date" id="bt-to" aria-label="回测区间结束日期" value="' + bt.to + '" min="' + P.dates[0] + '" max="' + P.dates[N - 1] + '">'
      + '  <span class="sp"></span>'
      + '  <span class="tl">模型</span><div class="chips" id="bt-models" style="justify-content:flex-start">' + toggles + '</div>'
      + '  <label class="tl">散点 / 直方图 <select id="bt-focus">' + focusOpts + '</select></label>'
      + '  <button class="btn" id="bt-export">导出区间 CSV</button>'
      + '</div>'

      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
      + '<thead><tr><th>模型</th><th>MAE</th><th>RMSE</th><th>方向命中<small style="font-weight:400"> · walk-forward 回放</small></th><th>相关</th><th>≤1pp</th><th>年化预测误差波动</th><th>最大单日</th><th>MAE 较 M1</th></tr></thead>'
      + '<tbody>' + mrows + '</tbody></table></div>'
      + '<div class="tbl-foot">区间 ' + P.dates[i0] + ' → ' + P.dates[i1] + '（' + (i1 - i0 + 1) + ' 个交易日，有效 ' + ms[0].n + ' 天）。MAE / RMSE / 最大单日误差 单位 pp；年化预测误差波动 = 误差标准差 × √243；MAE 较 M1 = 1 − MAE / M1.MAE（负号 = 更小）。绿色加粗为该列最优。</div>'
      + '</div>'

      + '<div class="g g-main mt">'
      + '  <figure class="fig"><div class="fig-h"><span class="cap">20 日滚动 MAE（' + ms.map(function (x) { return MS[x.k]; }).join(' / ') + '）</span><span class="note">单位 pp · 默认近一月 · 窗口在区间外仍有效</span></div>'
      + '    <div id="c-roll" class="chart h300"></div></figure>'
      + '  <figure class="fig"><div class="fig-h"><span class="cap">预测 vs 实际 · ' + MS[fk] + '</span><span class="note">横轴 实际 % · 纵轴 预测 % · 虚线 y=x 两侧 ±1pp</span></div>'
      + '    <div id="c-scatter" class="chart h300"></div></figure>'
      + '</div>'

      + '<div class="g g-2 mt">'
      + '  <figure class="fig"><div class="fig-h"><span class="cap">' + MS[fk] + ' 误差分布（0.25pp 分组）</span><span class="note">预测 − 实际 · 纵轴为天数</span></div>'
      + '    <div id="c-hist" class="chart h260"></div></figure>'
      + '  <figure class="fig"><div class="fig-h"><span class="cap">分年 MAE（全样本，不随区间变化）</span><span class="note">单位 pp · 2022* 自 08-25 起</span></div>'
      + '    <div id="c-year" class="chart h260"></div></figure>'
      + '</div>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>逐日对账明细</h3><span class="meta">' + total + ' 条 · 每页 ' + PAGE + ' 条</span></div>'
      + '  <div class="tbl-wrap">'
      + '    <div class="toolbar" style="margin:12px 14px 4px;border:0;padding:2px 0;background:transparent">'
      + '      <label class="toggle ' + (bt.flag ? 'on' : '') + '" id="bt-flag-lbl" style="cursor:pointer"><input type="checkbox" id="bt-flag" ' + (bt.flag ? 'checked' : '') + ' style="display:none">仅看 |误差| &gt; 1pp</label>'
      + '      <label class="tl">排序 <select id="bt-sort"><option value="date"' + (bt.sort === 'date' ? ' selected' : '') + '>日期（新→旧）</option><option value="abs"' + (bt.sort === 'abs' ? ' selected' : '') + '>|误差|（大→小）</option></select></label>'
      + '      <span class="sp"></span>'
      + '      <div class="pager"><button class="btn" data-pg="-1"' + (bt.page <= 0 ? ' disabled' : '') + '>← 上一页</button><span><b>' + (bt.page + 1) + '</b> / ' + pages + '</span><button class="btn" data-pg="1"' + (bt.page >= pages - 1 ? ' disabled' : '') + '>下一页 →</button></div>'
      + '    </div>'
      + '    <div class="tbl-scroll"><table class="tbl">'
      + '      <thead><tr><th>日期</th><th>实际</th>' + ORDER.map(function (k) { return '<th>' + MS[k] + '</th>'; }).join('') + '<th>' + MS[fk] + ' 误差</th><th>判读</th></tr></thead>'
      + '      <tbody>' + (drows || '<tr><td colspan="9" class="l t">该条件下没有交易日</td></tr>') + '</tbody></table></div>'
      + '    <div class="tbl-foot">点击日期可跳到「上日收盘」查看当日归因（仅最近 61 个交易日支持）。误差 = 预测 − 实际；「&gt;1pp」为绝对偏差超过 1 个百分点。</div>'
      + '  </div>'
      + '</section>'
      + (typeof GN !== 'undefined' ? gnPkBlock() : '');

    return {
      html: html,
      mount: function () {
        // charts
        var xd = P.dates.slice(i0, i1 + 1);
        chart('c-roll', {
          animation: false,
          textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'axis', confine: true, valueFormatter: vfpp }, TIPBASE),
          legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
          grid: { left: 6, right: 14, top: 32, bottom: 42, containLabel: true },
          xAxis: axCat(xd),
          yAxis: axVal({ scale: true }),
          dataZoom: zoomCfg(xd),
          series: sel.map(function (k) {
            return { name: MS[k], type: 'line', data: ROLL20[k].slice(i0, i1 + 1), showSymbol: false, lineStyle: { width: k === 'm5' ? 2.2 : 1.3, color: MC[k] }, itemStyle: { color: MC[k] } };
          })
        });

        var pts = [], lo = 0, hi = 0, hasPt = false;
        for (var i = i0; i <= i1; i++) {
          var p = fd[i], y = P.y[i];
          if (!has(p) || !has(y)) continue;
          pts.push([y, p, i]);
          if (!hasPt) { lo = Math.min(y, p); hi = Math.max(y, p); hasPt = true; }
          lo = Math.min(lo, y, p); hi = Math.max(hi, y, p);
        }
        var pad = Math.max(0.4, (hi - lo) * 0.07);
        var mn = hasPt ? Math.floor(lo - pad) : -2, mx = hasPt ? Math.ceil(hi + pad) : 2;
        chart('c-scatter', {
          animation: false,
          textStyle: { fontFamily: FONT },
          tooltip: Object.assign({
            trigger: 'item', confine: true,
            formatter: function (pp) {
              var v = pp.value;
              if (!v || v.length < 3) return '';
              return '<b>' + P.dates[v[2]] + '</b><br>实际 ' + pct(v[0]) + ' · 预测 ' + pct(v[1]) + '<br>偏差 ' + epp(v[1] - v[0], 3);
            }
          }, TIPBASE),
          legend: Object.assign({ top: 0, left: 0, right: 0, data: ['预测散点', '完美预测', '±1pp 带'] }, LEGBASE),
          grid: { left: 6, right: 16, top: 32, bottom: 6, containLabel: true },
          xAxis: { type: 'value', min: mn, max: mx, splitNumber: 5, axisLabel: { color: C.ink3, fontSize: 11, formatter: function (v) { return Math.abs(v - Math.round(v)) < 1e-9 ? String(v) : v.toFixed(1); } }, splitLine: { lineStyle: { color: C.grid, type: 'dashed' } } },
          yAxis: { type: 'value', min: mn, max: mx, splitNumber: 5, axisLabel: { color: C.ink3, fontSize: 11, formatter: function (v) { return Math.abs(v - Math.round(v)) < 1e-9 ? String(v) : v.toFixed(1); } }, splitLine: { lineStyle: { color: C.grid, type: 'dashed' } } },
          series: [
            { name: '±1pp 带', type: 'line', data: [[mn, mn + 1], [mx, mx + 1], null, [mn, mn - 1], [mx, mx - 1]], showSymbol: false, silent: true, lineStyle: { color: C.axis, width: 1, type: 'dashed' }, itemStyle: { color: '#CBD3CC' }, tooltip: { show: false } },
            { name: '完美预测', type: 'line', data: [[mn, mn], [mx, mx]], showSymbol: false, silent: true, lineStyle: { color: C.slate, width: 1.2 }, itemStyle: { color: C.slate }, tooltip: { show: false } },
            { name: '预测散点', type: 'scatter', data: pts, symbolSize: 5, itemStyle: { color: MC[fk], opacity: 0.55 } }
          ]
        });

        // 误差直方图
        var errs = [];
        for (var j = i0; j <= i1; j++) { if (has(fd[j]) && has(P.y[j])) errs.push(fd[j] - P.y[j]); }
        var LO = -4, HI = 4, ST = 0.25, NB = Math.round((HI - LO) / ST);
        var cnt = new Array(NB).fill(0);
        errs.forEach(function (e) {
          var b = Math.floor((Math.max(LO, Math.min(HI - 1e-9, e)) - LO) / ST);
          if (b < 0) b = 0; if (b >= NB) b = NB - 1;
          cnt[b]++;
        });
        var hdata = cnt.map(function (c, i) {
          var center = LO + (i + 0.5) * ST;
          return { value: c, itemStyle: { color: Math.abs(center) <= 1 ? C.teal : C.amber } };
        });
        chart('c-hist', {
          animation: false,
          textStyle: { fontFamily: FONT },
          tooltip: Object.assign({
            trigger: 'item', confine: true,
            formatter: function (pp) {
              var i = pp.dataIndex;
              return '误差 ' + (LO + i * ST).toFixed(2) + '% ~ ' + (LO + (i + 1) * ST).toFixed(2) + '%<br>' + cnt[i] + ' 天';
            }
          }, TIPBASE),
          grid: { left: 6, right: 12, top: 18, bottom: 6, containLabel: true },
          xAxis: {
            type: 'category', data: cnt.map(function (_, i) { return (LO + i * ST).toFixed(2); }),
            axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false },
            axisLabel: { color: C.ink3, fontSize: 10.5, interval: 3, formatter: function (v) { return Number(v).toFixed(1); } }
          },
          yAxis: axVal({ minInterval: 1 }),
          series: [{ type: 'bar', data: hdata, barWidth: '82%' }]
        });

        // 分年 MAE
        var YRS = [];
        for (var yi = 0; yi < N; yi++) { var yy = P.dates[yi].slice(0, 4); if (YRS.indexOf(yy) < 0) YRS.push(yy); }
        var yseries = sel.map(function (k) {
          var arr = YRS.map(function (yr) {
            var s = 0, n = 0;
            for (var i = 0; i < N; i++) {
              if (P.dates[i].slice(0, 4) !== yr) continue;
              var p = P.models[k][i], y = P.y[i];
              if (has(p) && has(y)) { s += Math.abs(p - y); n++; }
            }
            return n ? s / n : null;
          });
          return { name: MS[k], type: 'bar', data: arr, itemStyle: { color: MC[k] }, barGap: '12%', barMaxWidth: 22 };
        });
        chart('c-year', {
          animation: false,
          textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'axis', confine: true, valueFormatter: vfpp }, TIPBASE),
          legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
          grid: { left: 6, right: 12, top: 30, bottom: 6, containLabel: true },
          xAxis: { type: 'category', data: YRS.map(function (y, i) { return y + (i === 0 && P.dates[0].slice(5, 10) > '04-01' ? '*' : ''); }), axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 12 } },
          yAxis: axVal({}),
          series: yseries
        });

        // controls
        document.querySelectorAll('#bt-presets button').forEach(function (b) {
          b.onclick = function () { var r = presetRange(b.dataset.p); bt.from = r[0]; bt.to = r[1]; bt.page = 0; render(); };
        });
        var fin = document.getElementById('bt-from'), tin = document.getElementById('bt-to');
        fin.onchange = function () { if (fin.value) { bt.from = fin.value; if (bt.from > bt.to) bt.to = bt.from; bt.page = 0; render(); } };
        tin.onchange = function () { if (tin.value) { bt.to = tin.value; if (bt.to < bt.from) bt.from = bt.to; bt.page = 0; render(); } };
        document.querySelectorAll('#bt-models .toggle').forEach(function (el) {
          el.onclick = function () {
            var k = el.dataset.k, i = bt.models.indexOf(k);
            if (i >= 0) { if (bt.models.length > 1) bt.models.splice(i, 1); } else bt.models.push(k);
            render();
          };
        });
        document.getElementById('bt-focus').onchange = function (e) { bt.focus = e.target.value; render(); };
        var flagEl = document.getElementById('bt-flag');
        flagEl.onchange = function () { bt.flag = flagEl.checked; bt.page = 0; render(); };
        document.getElementById('bt-sort').onchange = function (e) { bt.sort = e.target.value; bt.page = 0; render(); };
        document.querySelectorAll('[data-pg]').forEach(function (b) {
          b.onclick = function () { bt.page += Number(b.dataset.pg); render(); };
        });
        document.getElementById('bt-export').onclick = function () {
          var rows = [['date', 'y_actual_pct'].concat(ORDER)];
          for (var i = i0; i <= i1; i++) { var rr = [P.dates[i], P.y[i]]; ORDER.forEach(function (k) { rr.push(P.models[k][i]); }); rows.push(rr); }
          downloadCSV(CUR_CODE + '_backtest_' + P.dates[i0] + '_' + P.dates[i1] + '.csv', rows);
        };
        // note: #bt-models wraps toggles
      }
    };
  }

  function downloadCSV(name, rows) {
    var csv = '\ufeff' + rows.map(function (r) {
      return r.map(function (x) { return '"' + String(x === null || x === undefined ? '' : x).replace(/"/g, '""') + '"'; }).join(',');
    }).join('\n');
    var blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  }

  /* ============================================================
     7. 视图：模型调整
     ============================================================ */
  function gnGovBlock() {
    var gov = GN.gov;
    if (!gov) return '';
    var g6 = gov.g6 || {}, mon = gov.monitor || {}, reg = gov.registry || [], lb = gov.lockbox || {};
    var wl = g6.weights_last || {};
    var wrows = Object.keys(wl).map(function (k) { return '<tr><td class="l">' + k + '</td><td>' + fn(wl[k], 1) + '%</td></tr>'; }).join('');
    var g6m = g6.metrics || {};
    var sigMap = g6.significance || {};
    var sigKey = Object.keys(sigMap)[0] || 'G6_vs_G4';
    var sig = sigMap[sigKey] || {};
    var sigDm = sig.dm || sig;
    var regRows = reg.map(function (r) {
      var st = r.status || '';
      var col = st.indexOf('champion') === 0 ? 'var(--q-good-bg);color:var(--q-good-fg)' : (st.indexOf('challenger') === 0 ? 'var(--q-warn-bg);color:var(--q-warn-fg)' : 'var(--paper-2);color:var(--ink-2)');
      return '<tr><td class="l t"><b>' + r.model + '</b> ' + r.name + ' <span class="sm">' + r.params + '</span></td><td class="l sm">' + r.effective_from + ' · ' + (r.version || '') + '</td><td><span class="tag" style="' + tagStyle(col) + '">' + st + '</span></td><td class="l sm">' + (r.approval_status || r.note || '') + (r.evidence ? ' · 依据：' + r.evidence : '') + '</td></tr>';
    }).join('');
    var ms = mon.status || {};
    var dot = function (x) { return x === 'red' ? 'var(--up)' : (x === 'yellow' ? 'var(--amber)' : 'var(--green)'); };
    var thr = mon.thresholds || {};
    var monStats = '<div class="stats stats-4">'
      + '<div class="stat"><div class="k"><i class="dot" style="background:' + dot(ms.mae) + '"></i> 20 日滚动 MAE</div><div class="v">' + fn(mon.rolling20_mae_pp, 3) + ' pp</div><div class="s">黄 ' + fn(thr.mae_yellow, 2) + ' / 红 ' + fn(thr.mae_red, 2) + '</div></div>'
      + '<div class="stat"><div class="k"><i class="dot" style="background:' + dot(ms.bias) + '"></i> 20 日平均偏差</div><div class="v">' + epp(mon.rolling20_bias_pp, 3) + '</div><div class="s">黄 &gt;' + fn(thr.bias_yellow, 2) + ' / 红 &gt;' + fn(thr.bias_red, 2) + '</div></div>'
      + '<div class="stat"><div class="k"><i class="dot" style="background:' + dot(ms.streak) + '"></i> 连续同向误差</div><div class="v">' + (mon.same_sign_streak || 0) + ' 天</div><div class="s">黄 &gt;' + (thr.streak_yellow || 6) + ' / 红 &gt;' + (thr.streak_red || 8) + '</div></div>'
      + '<div class="stat"><div class="k">综合状态</div><div class="v">' + ({ ok: '正常', yellow: '关注', red: '告警' }[ms.overall] || '—') + '</div><div class="s">回滚点：G4 v1</div></div>'
      + '</div>';

    var al = gov.alert_log || [], ac = gov.alert_config || {}, ap = gov.approval_log || [];
    var alr = al.slice(-3).map(function (x) { return '<tr><td class="l">' + x.checked_at + '</td><td class="l">' + x.overall + '</td><td>' + fn(x.mae, 3) + '</td><td>' + (x.delivery || '') + (String(x.external_delivery).toLowerCase() === 'false' ? '（未外发）' : '') + '</td></tr>'; }).join('');

    var html = '';
    html += foldSec('G6 在线专家集成（影子）', '未显著优于 G4 · 不替换主推', '<div class="g g-main">'
      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">指标</th><th>值</th></tr></thead><tbody>'
      + '<tr><td class="l">有效样本 / MAE</td><td>' + (g6m.n || '—') + ' 日 / <b>' + fn(g6m.mae, 3) + 'pp</b></td></tr>'
      + '<tr><td class="l">RMSE / 偏差</td><td>' + fn(g6m.rmse, 3) + ' / ' + fn(g6m.bias, 3) + 'pp</td></tr>'
      + '<tr><td class="l">方向命中 / ±0.5pp<span class="sm">（walk-forward 回放）</span></td><td>' + fn(g6m.hit * 100, 1) + '% / ' + fn(g6m['within_0.5pp'] * 100, 1) + '%</td></tr>'
      + '<tr><td class="l">G6 vs 主推（DM p）</td><td>' + fn(sigDm.dm_stat, 2) + ' · p=' + fn(sigDm.p_value, 3) + '</td></tr>'
      + '</tbody></table></div><div class="tbl-foot">G6 在公共样本上未显著优于 G4，保留为主推挑战者（影子）。需 ≥60 个有效估值日 + DM/bootstrap 显著 + 人工确认。</div></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">G6 最新专家权重</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">专家</th><th>权重</th></tr></thead><tbody>' + wrows + '</tbody></table></div></div>'
      + '</div>', false);

    html += foldSec('监控告警与模型登记', '监测日 ' + (mon.as_of || '—') + ' · 主推 ' + (mon.model || ''), monStats
      + (thr.note ? '<div class="note" style="margin:8px 0 4px">' + thr.note + ' · 触发排查顺序：' + (mon.triage_order || []).join(' → ') + '</div>' : '')
      + '<div class="tbl-wrap mt"><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">模型</th><th>生效日 / 版本</th><th>状态</th><th class="l">审批 / 说明</th></tr></thead><tbody>' + regRows + '</tbody></table></div></div>'
      + (lb.rule ? '<div class="note" style="margin-top:8px"><b>2027 lockbox：</b>' + lb.rule + '</div>' : '')
      + '<div class="tbl-wrap mt"><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">告警检查</th><th>状态</th><th>20 日 MAE</th><th class="l">通道/投递</th></tr></thead><tbody>' + (alr || '<tr><td colspan="4" class="l t">暂无</td></tr>') + '</tbody></table></div>'
      + '<div class="tbl-foot">告警通道：本地文件日志已启用；邮件/webhook 未配置（不伪造外发）。' + (ac.note ? ' ' + ac.note : '') + ' 审批流水 ' + ap.length + ' 条，模型登记历史 ' + ((gov.registry_history || []).length) + ' 条；G4/G7 状态为「研究口径系统复核通过；待人工签署」。</div></div>', false);

    html += foldSec('周度复盘与误差归因树', gov.weekly_review ? '自动生成' : '尚未生成', '<div class="note" style="white-space:pre-wrap;line-height:1.8">' + (gov.weekly_review || '尚未生成') + '</div>', false);
    return html;
  }

  function viewAdjustGeneric() {
    var champArr = (P.models && P.models[CHAMP]) || [];
    var m20 = metrics(champArr, P.y, N - 20, N - 1) || {};
    var m60 = metrics(champArr, P.y, N - 60, N - 1) || {};
    var learn = (LIVE.learning || []).slice();
    var l0 = learn.length ? learn[learn.length - 1] : null;
    var gl = GN.live || {};
    var lock = (GN.gov && GN.gov.lockbox) || {};
    var rules = D.rules || {};
    var h = healthModuleHtml();
    h += statStrip([
      { k: '最近一次误差回写', v: l0 ? epp(l0.err, 3) : '—', s: l0 ? l0.date.slice(5) + ' · 实际 ' + pct(l0.y) + ' · ' + championShort() + ' ' + pct(l0.main) : '—' },
      { k: '权重生效日（目标净值日）', v: String(M.live_date || '').slice(5), s: '冻结参数 W=' + ((rules.model_profile || {}).W || 20) + ' · LAG=' + ((rules.model_profile || {}).LAG || 2) + ' · ' + championLabel() },
      { k: championShort() + ' 滚动 MAE', v: fn(m20.mae, 3) + ' pp', s: '近 20 日 · 近 60 日 ' + fn(m60.mae, 3) + 'pp' + (has(m20.mae) && has(m60.mae) ? ' · ' + (m20.mae <= m60.mae ? '近期更准' : '近期走弱') : '') },
      { k: '人工干预', v: '0 次', s: '主推预测全部由脚本按冻结参数自动生成' }
    ], 'stats-4');

    // 系数演化 + 主推 vs 实际
    h += '<section class="sec"><div class="sec-h"><h3>主推模型与滚动系数演化</h3><span class="meta">G4 校准系数 · ' + championShort() + ' 预测 vs 实际 · 默认近一月</span></div>'
      + '<div class="g g-2">'
      + '<figure class="fig"><div class="fig-h"><span class="cap">G4 滚动校准系数</span><span class="note">alpha / beta / gamma · 来自 model_panel</span></div><div id="c-adj-coef" class="chart h260"></div></figure>'
      + '<figure class="fig"><div class="fig-h"><span class="cap">主推预测 vs 当日实际（近 30 日）</span><span class="note">' + championLabel() + ' · 单位 %</span></div><div id="c-adj-main" class="chart h260"></div></figure>'
      + '</div></section>';

    // 模型成绩单
    var order = ['G1_M1合同基准代理', 'G2_M2前十大穿透', 'M3_纯因子', 'M4_因子+信号', 'M5_在线集成', 'G3_全持仓核心', 'G4_两段校准', 'G5_标准化岭', 'G6_在线专家集成'];
    var mainCn = KEY2CN_MAP[CHAMP] || '';
    var msAdj = metricSample((GN.metrics || {})[mainCn] || (GN.metrics || {})['G4_两段校准'] || (GN.metrics || {})['G5_标准化岭']) || GN.sample || {};
    var mrows = order.map(function (k) {
      var x = (GN.metrics || {})[k] || {};
      if (x.unavailable || !has(x.mae)) {
        return '<tr class="mut-row"><td class="l t">' + k.replace('_', ' · ') + ' <span class="v3-badge">暂无指标</span></td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td class="l t sm">当前数据未提供该模型指标</td></tr>';
      }
      return '<tr class="' + (k === mainCn ? 'hl' : '') + '"><td class="l t">' + k.replace('_', ' · ') + (k === mainCn ? ' <span class="v3-badge v3-b-main">主推</span>' : '') + '</td>'
        + '<td>' + fn(x.mae, 3) + '</td><td>' + fn(x.rmse, 3) + '</td><td>' + (has(x.hit) ? fn(x.hit * 100, 1) + '%' : '—') + '</td><td>' + fn(x.corr, 3) + '</td><td>' + (has(x.n) ? x.n : '—') + '</td>'
        + '<td class="l t sm">' + (k === mainCn ? '当前主推：目标净值日以冻结参数生成正式预测' : (k.indexOf('G') === 0 ? (k.indexOf('G6') === 0 ? 'challenger，参与同口径对比' : '对照模型，参与回测对比') : '基础模型')) + '</td></tr>';
    }).join('');
    h += '<section class="sec"><div class="sec-h"><h3>模型成绩单</h3><span class="meta">评价期 ' + (msAdj.start || '—') + ' → ' + (msAdj.end || '—') + ' · n=' + (msAdj.n || '—') + '</span></div>'
      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">模型</th><th>MAE</th><th>RMSE</th><th>方向命中<small style="font-weight:400"> · walk-forward 回放</small></th><th>相关</th><th>n</th><th class="l">说明</th></tr></thead><tbody>' + mrows + '</tbody></table></div>'
      + '<div class="tbl-foot">' + championLabel() + ' 为当前冻结主推（lockbox 起始 ' + (lock.start || rules.lockbox_start || '—') + '）。M3 / M4 / M5 / G6 均已建模并纳入同口径对比；G6 为 challenger，G7 提供区间，不改变主推。</div></div>'
      + foldSec('调整规则：误差如何进入下一次预测', '冻结参数 · 不自动改参 · 不碰 2027 lockbox', '<ul class="bullets">'
        + '<li><b>冻结参数</b>：W=' + ((rules.model_profile || {}).W || 20) + '，LAG=' + ((rules.model_profile || {}).LAG || 2) + '，因子集 ' + (((rules.model_profile || {}).factors || []).join(' / ') || '—') + '，主推 ' + championLabel() + '；参数在 lockbox 期内保持不变。</li>'
        + '<li><b>误差回写</b>：官方净值披露后按估值日回填预测台账，记录误差用于事后复核；冻结期内不自动重训、不自动修改冻结参数。</li>'
        + '<li><b>权重漂移</b>：持仓权重按季报/中报/年报快照与净值漂移；季报公告前沿用旧快照，公告后生效。</li>'
        + '<li><b>复盘入口</b>：回测验证页可按区间、模型切换查看逐日对账；模型调整不改变历史预测。</li>'
        + '</ul>', false)
      + '</section>';

    // 最近 10 日
    var rows10 = [];
    for (var i = Math.max(0, N - 10); i < N; i++) {
      var pv = champArr[i], yy = P.y[i], er = (has(pv) && has(yy)) ? pv - yy : null;
      rows10.push('<tr><td class="l">' + P.dates[i] + '</td>'
        + ORDER.map(function (k) { return '<td class="' + cls(P.models[k][i]) + '">' + pct(P.models[k][i]) + '</td>'; }).join('')
        + '<td class="' + cls(pv) + '"><b>' + pct(pv) + '</b></td><td class="' + cls(yy) + '">' + pct(yy) + '</td><td>' + epp(er, 3) + '</td></tr>');
    }
    h += foldSec('最近 10 个交易日：各模型预测与实际', '单位 % · ' + P.dates[Math.max(0, N - 10)] + ' → ' + P.dates[N - 1],
      '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl"><thead><tr><th>日期</th>' + ORDER.map(function (k) { return '<th>' + MS[k] + '</th>'; }).join('') + '<th>' + championShort() + '（主推）</th><th>当日实际</th><th>偏差</th></tr></thead><tbody>' + rows10.join('') + '</tbody></table></div></div>', false);

    // 台账（S1-05 三态：replay / shadow / live_freeze；真实前瞻固定置顶，回放默认折叠）
    var LG = LIVE.ledger || [];
    var LSUM = LIVE.ledger_summary || { n: LG.length, backfilled: 0, pending: 0, pending_dates: [] };
    function ledgerRow(r) {
      var ev = ledgerEvidenceOf(r);
      var isLive = ev === 'live_freeze';
      var sc = isLive ? '<span class="pflag live">真实前瞻</span>' : (ev === 'shadow' ? '<span class="pflag shadow">影子</span>' : '<span class="pflag replay">回放</span>');
      var st = r.status === 'pending' ? '<span class="pflag pending">待回填</span>' : '<span class="pflag done">已回填</span>';
      var mainVal = has(r.main) ? r.main : (r.champ === 'M2' ? null : r.g4);
      return '<tr class="' + (r.status === 'pending' ? 'pendrow' : '') + '"><td class="l">' + r.d + '</td><td>' + sc + '</td>'
        + '<td class="l t sm">' + (isLive ? (String(r.created || '').slice(5, 16).replace('T', ' ') + (r.snap ? ' ' + r.snap : '')) : '固定回放') + '</td>'
        + '<td>' + fn(r.anchor, 4) + (r.anchor_d ? '<span class="sm"> ' + String(r.anchor_d).slice(5) + '</span>' : '') + '</td>'
        + '<td><b class="' + cls(mainVal) + '">' + pct(mainVal) + '</b><span class="sm"> ' + r.champ + '</span></td>'
        + '<td>' + st + '</td><td class="' + cls(r.y) + '">' + pct(r.y) + '</td><td>' + epp(r.err, 3) + '</td>'
        + '<td class="l t sm">V3-' + r.champ + (r.snap ? ' · ' + r.snap : '') + '</td></tr>';
    }
    var liveLedger = LG.filter(function (r) { return ledgerEvidenceOf(r) === 'live_freeze'; });
    var histLedger = LG.filter(function (r) { return ledgerEvidenceOf(r) !== 'live_freeze'; });
    var liveRows = liveLedger.map(ledgerRow).join('');
    var histRows = histLedger.slice(0, 45).map(ledgerRow).join('');
    var lh = '台账 ' + LSUM.n + ' 条 · 已回填 ' + LSUM.backfilled + ' · 待回填 ' + LSUM.pending
      + (LSUM.pending_dates && LSUM.pending_dates.length ? '（' + LSUM.pending_dates.join('、') + ' 出官方净值后回填）' : '')
      + ' · ' + ledgerEvidenceNote(LSUM);
    var ledgerHeadTbl = '<thead><tr><th>估值日</th><th>来源</th><th class="l">预测冻结 / 快照</th><th>锚定净值</th><th>主推估算</th><th>状态</th><th>实际</th><th>偏差</th><th class="l">版本 / 快照</th></tr></thead>';
    h += '<section class="sec"><div class="sec-h"><h3>预测台账</h3><span class="meta">' + lh + '</span></div>'
      + ledgerForwardBanner(LG, LSUM)
      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">' + ledgerHeadTbl
      + '<tbody>' + (liveRows || '<tr><td colspan="9" class="l t">暂无真实前瞻冻结记录</td></tr>') + '</tbody></table></div>'
      + '<div class="tbl-foot">真实前瞻 = 按预注册协议在估值日冻结的 live_freeze 记录，官方净值披露后按目标日精确回填；重复执行幂等。</div></div>'
      + foldSec('历史回放与影子记录（replay / shadow，默认折叠）', ledgerEvidenceNote(LSUM) + ' · 最近 45 条', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
        + ledgerHeadTbl
        + '<tbody>' + (histRows || '<tr><td colspan="9" class="l t">暂无</td></tr>') + '</tbody></table></div>'
        + '<div class="tbl-foot">回放 = 历史 model_panel 补齐（walk-forward 回放）；影子 = 非预注册实时记录；均仅展示台账结构与误差分布，不纳入真实前瞻评估。</div></div>', false)
      + '</section>';

    // 模型登记与 lockbox
    var lockRule = '<div class="kv-grid">'
      + '<div class="kv"><span>主推模型</span><b>' + championLabel() + '（' + ((lock.version || rules.lockbox_version) || 'V3') + '）</b></div>'
      + '<div class="kv"><span>Lockbox 起始</span><b>' + (lock.start || rules.lockbox_start || '—') + '</b></div>'
      + '<div class="kv"><span>冻结参数</span><b>W=' + ((rules.model_profile || {}).W || 20) + ' · LAG=' + ((rules.model_profile || {}).LAG || 2) + '</b></div>'
      + '<div class="kv"><span>费率口径</span><b>年化 ' + fn((rules.fee_annual || 0.014) * 100, 2) + '% · 自然日/365</b></div>'
      + '</div><div class="note" style="margin-top:9px">2027 lockbox 期内不修改冻结参数、不更改主推；M3 / M4 / M5 / G6 已建模并纳入验证，G6 为 challenger、G7 提供区间；经理研究作为独立研究层展示。</div>';
    h += foldSec('模型登记与 2027 lockbox', '冻结版本 ' + ((lock.version || rules.lockbox_version) || 'V3') + ' · ' + (lock.start || rules.lockbox_start || '—') + ' 起', lockRule, false);

    return {
      html: h,
      mount: function () {
        mountHealthModule(document.getElementById('view'));
        var cd = P.coef || {};
        var ckeys = Object.keys(cd);
        var cnames = { g4_alpha: 'alpha', g4_beta: 'beta' };
        var cols = [aChartColor(1, '#226B5A'), C.navy, C.amber, C.indigo, C.red];
        if (ckeys.length) {
          chart('c-adj-coef', {
            animation: false, textStyle: { fontFamily: FONT },
            tooltip: Object.assign({ trigger: 'axis', confine: true, valueFormatter: function (v) { return has(v) ? Number(v).toFixed(4) : '—'; } }, TIPBASE),
            legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
            grid: { left: 6, right: 14, top: 32, bottom: 44, containLabel: true },
            xAxis: axCat(P.dates), yAxis: axVal({ scale: true }), dataZoom: zoomCfg(P.dates),
            series: ckeys.map(function (k, j) {
              return { name: cnames[k] || k.replace(/^g4_/, ''), type: 'line', showSymbol: false, connectNulls: true, data: cd[k], lineStyle: { width: 1.5, color: cols[j % cols.length] }, itemStyle: { color: cols[j % cols.length] } };
            })
          });
        } else { var el = document.getElementById('c-adj-coef'); if (el) { el.className = 'v3-empty'; el.textContent = '暂无滚动系数序列'; } }
        var i0 = Math.max(0, N - 30);
        chainPush('c-adj-main', P.dates.slice(i0), [
          { name: '当日实际', data: P.y.slice(i0), color: C.navy },
          { name: championShort() + ' 预测', data: champArr.slice(i0), color: aChartColor(1, '#226B5A') }
        ]);
      }
    };
  }
  function chainPush(id, xs, defs) {
    var el = document.getElementById(id);
    if (!el) return;
    if (!window.echarts) { el.textContent = '图表库未加载（ECharts 离线）'; return; }
    var c = echarts.init(el);
    c.setOption({
      animation: false, textStyle: { fontFamily: FONT },
      tooltip: Object.assign({ trigger: 'axis', confine: true, valueFormatter: function (v) { return has(v) ? Number(v).toFixed(2) + '%' : '—'; } }, TIPBASE),
      legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
      grid: { left: 6, right: 14, top: 32, bottom: 12, containLabel: true },
      xAxis: axCat(xs), yAxis: axVal({ scale: true, axisLabel: { color: C.ink3, fontSize: 11, formatter: function (v) { return Number(v).toFixed(1) + '%'; } } }),
      series: defs.map(function (d) { return { name: d.name, type: 'line', showSymbol: false, data: d.data, lineStyle: { width: 1.8, color: d.color }, itemStyle: { color: d.color } }; })
    });
    CHARTS.push(c);
  }

  function viewAdjust() {
    if (!IS_LEGACY) return viewAdjustGeneric();
    var wNow = [LIVE.weights.e_m2 * 100, LIVE.weights.e_aug30 * 100, LIVE.weights.e_aug60 * 100, LIVE.weights.e_aug120 * 100];
    var PREV_I = Math.max(0, N - 6);
    var wPrev = [W.e_m2[PREV_I], W.e_aug30[PREV_I], W.e_aug60[PREV_I], W.e_aug120[PREV_I]];
    var EXP = [
      { key: 'e_m2', name: 'M2 持仓穿透', short: 'M2 穿透', desc: '季报前十大权重漂移 + 残差代理', color: C.teal, arr: P.models.m2 },
      { key: 'e_aug30', name: 'M4 · 30 日窗口', short: 'M4·30日', desc: '9 变量 NNLS，近 30 日拟合', color: C.indigo, arr: P.windows.w30 },
      { key: 'e_aug60', name: 'M4 · 60 日窗口', short: 'M4·60日', desc: '主窗口（M4 主口径）', color: C.amber, arr: P.windows.w60 },
      { key: 'e_aug120', name: 'M4 · 120 日窗口', short: 'M4·120日', desc: '长窗口，偏稳态', color: C.slate, arr: P.windows.w120 }
    ];
    var eStats = EXP.map(function (e, j) {
      var m20 = metrics(e.arr, P.y, N - 20, N - 1), m60 = metrics(e.arr, P.y, N - 60, N - 1);
      return { name: e.name, desc: e.desc, color: e.color, w: wNow[j], prev: wPrev[j], d: wNow[j] - wPrev[j], mae20: m20.mae, mae60: m60.mae };
    });
    var m5_20 = metrics(P.models.m5, P.y, N - 20, N - 1), m5_60 = metrics(P.models.m5, P.y, N - 60, N - 1);
    var learn = LIVE.learning || [];
    var l0 = learn.length ? learn[learn.length - 1] : null;

    var kpis = [
      ['最近一次误差回写', l0 ? epp(l0.err, 3) : '—', l0 ? l0.date.slice(5) + ' · 实际 ' + pct(l0.y) + ' · M5 ' + pct(l0.m5) + ' · EWMA |e| ' + fn(l0.ewma, 3) : ''],
      ['权重生效日', M.live_date.slice(5), 'M2 ' + fn(wNow[0], 1) + ' · W30 ' + fn(wNow[1], 1) + ' · W60 ' + fn(wNow[2], 1) + ' · W120 ' + fn(wNow[3], 1)],
      ['M5 滚动 MAE', fn(m5_20.mae, 3) + '<small>pp</small>', '20 日 · 60 日 ' + fn(m5_60.mae, 3) + 'pp · ' + (m5_20.mae <= m5_60.mae ? '近期更准' : '近期走弱')],
      ['人工干预', '0 <small>次</small>', '权重、β、信号全部由脚本自动写回']
    ].map(function (k) {
      return '<div class="kpi"><div class="l">' + k[0] + '</div><div class="v">' + k[1] + '</div><div class="s">' + k[2] + '</div></div>';
    }).join('');

    var expRows = eStats.map(function (e) {
      return '<tr><td class="l t"><span class="tag" style="' + tagStyle(e.color) + '">' + (e.name.indexOf('M2') === 0 ? 'M2' : 'M4') + '</span>' + e.name + '<span class="sm">' + e.desc + '</span></td>'
        + '<td>' + fn(e.w, 1) + '%</td><td>' + fn(e.prev, 1) + '%</td><td class="' + cls(e.d) + '">' + sg(e.d, 1) + 'pp</td>'
        + '<td>' + fn(e.mae20, 3) + '</td><td>' + fn(e.mae60, 3) + '</td></tr>';
    }).join('');
    expRows += '<tr class="hl"><td class="l t"><span class="tag" style="' + tagStyle(C.navy) + '">M5</span>M5 在线集成（合成）<span class="sm">4 专家加权结果</span></td><td>100%</td><td>—</td><td>—</td><td>' + fn(m5_20.mae, 3) + '</td><td>' + fn(m5_60.mae, 3) + '</td></tr>';

    var w10 = [];
    for (var i = N - 10; i < N; i++) {
      var e10 = LEARN[P.dates[i]] ? LEARN[P.dates[i]].err : (P.models.m5[i] - P.y[i]);
      w10.push('<tr><td class="l">' + P.dates[i] + '</td><td>' + fn(W.e_m2[i], 1) + '</td><td>' + fn(W.e_aug30[i], 1) + '</td><td>' + fn(W.e_aug60[i], 1) + '</td><td>' + fn(W.e_aug120[i], 1) + '</td><td class="' + cls(P.models.m5[i]) + '">' + pct(P.models.m5[i]) + '</td><td class="' + cls(P.y[i]) + '">' + pct(P.y[i]) + '</td><td>' + epp(e10, 3) + '</td></tr>');
    }
    // W6：预测台账（D1）—— 三态 replay / shadow / live_freeze；真实前瞻置顶，回放默认折叠
    var LG = LIVE.ledger || [];
    var LSUM = LIVE.ledger_summary || { n: LG.length, backfilled: 0, pending: 0, pending_dates: [] };
    function statusPill(st) {
      return st === 'pending'
        ? '<span class="pflag pending">待回填</span>'
        : '<span class="pflag done">已回填</span>';
    }
    function ledgerRow(r) {
      var ev = ledgerEvidenceOf(r);
      var isLive = ev === 'live_freeze';
      var sc = isLive ? '<span class="pflag live">真实前瞻</span>' : (ev === 'shadow' ? '<span class="pflag shadow">影子</span>' : '<span class="pflag replay">回放</span>');
      var when = isLive ? (String(r.created || '').slice(5, 16).replace('T', ' ') + (r.snap ? '<span class="sm"> ' + r.snap + '</span>' : '')) : '<span class="sm">固定回放</span>';
      var act = has(r.actual) ? '<span class="' + cls(r.actual) + '">' + pct(r.actual) + '</span>' : '<span class="sm">—</span>';
      return '<tr class="' + (r.status === 'pending' ? 'pendrow' : '') + '"><td class="l">' + r.d + '</td><td>' + sc + '</td><td class="l t sm">' + when + '</td>'
        + '<td>' + fn(r.anchor, 4) + (r.anchor_d ? '<span class="sm"> ' + String(r.anchor_d).slice(5) + '</span>' : '') + '</td>'
        + '<td>' + (has(r.g4) ? '<b class="' + cls(r.g4) + '">' + pct(r.g4) + '</b><span class="sm"> M5 ' + pct(r.m5) + '</span>' : pct(r.m5)) + '</td>'
        + '<td class="sm">' + (has(r.lo80) ? pct(r.lo80) + '~' + pct(r.hi80) : '—') + '</td>'
        + '<td>' + (r.conf || '—') + '</td><td>' + statusPill(r.status) + '</td>'
        + '<td>' + act + '</td><td>' + (has(r.errg4) ? epp(r.errg4, 3) : (has(r.err5) ? epp(r.err5, 3) : '—')) + '</td>'
        + '<td class="l t sm">' + (r.ver || '') + (r.asof ? ' · ' + String(r.asof).slice(5) : '') + '</td></tr>';
    }
    var liveLedger = LG.filter(function (r) { return ledgerEvidenceOf(r) === 'live_freeze'; });
    var histLedger = LG.filter(function (r) { return ledgerEvidenceOf(r) !== 'live_freeze'; });
    var liveRows = liveLedger.map(ledgerRow).join('');
    var histRows = histLedger.slice(0, 45).map(ledgerRow).join('');
    var ledgerHead = '台账 ' + LSUM.n + ' 条 · 已回填 ' + LSUM.backfilled + ' · 待回填 ' + LSUM.pending
      + (LSUM.pending && LSUM.pending_dates && LSUM.pending_dates.length ? '（' + LSUM.pending_dates.join('、') + ' 出官方净值后回填）' : '')
      + ' · ' + ledgerEvidenceNote(LSUM);
    var ledgerTblHead = '<thead><tr><th>估值日</th><th>来源</th><th class="l">预测冻结 / 快照</th><th>锚定净值</th><th>G4 主推（M5）</th><th>80% 区间</th><th>置信</th><th>状态</th><th>实际</th><th>偏差</th><th class="l">版本/快照</th></tr></thead>';
    var kpiHtml = statStrip([
      { k: '最近一次误差回写', v: l0 ? epp(l0.err, 3) : '—', s: l0 ? l0.date.slice(5) + ' · 实际 ' + pct(l0.y) + ' · M5 ' + pct(l0.m5) + ' · EWMA |e| ' + fn(l0.ewma, 3) : '' },
      { k: '权重生效日', v: M.live_date.slice(5), s: 'M2 ' + fn(wNow[0], 1) + ' · W30 ' + fn(wNow[1], 1) + ' · W60 ' + fn(wNow[2], 1) + ' · W120 ' + fn(wNow[3], 1) },
      { k: 'M5 滚动 MAE', v: fn(m5_20.mae, 3) + ' pp', s: '20 日 · 60 日 ' + fn(m5_60.mae, 3) + ' pp · ' + (m5_20.mae <= m5_60.mae ? '近期更准' : '近期走弱') },
      { k: '人工干预', v: '0 次', s: '权重、β、信号全部由脚本自动写回' }
    ], 'stats-4');

    var html = healthModuleHtml()
      + kpiHtml

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>专家权重与因子暴露演化</h3><span class="meta">M5 四专家权重 · 9 变量 β · 默认近一月</span></div>'
      + '  <div class="g g-2">'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">M5 四专家权重</span><span class="note">逆 EWMA 误差加权 · 半衰期 10 日 · 下限 3%</span></div>'
      + '      <div id="c-w" class="chart h260"></div></figure>'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">M4 因子暴露 β</span><span class="note">滚动 60 日 · 非负岭回归 λ=0.003</span></div>'
      + '      <div id="c-beta" class="chart h260"></div></figure>'
      + '  </div>'
      + '</section>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>专家成绩单</h3><span class="meta">权重与近 20 / 60 日 MAE</span></div>'
      + '  <div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
      + '    <thead><tr><th class="l">专家</th><th>最新权重</th><th>' + P.dates[PREV_I].slice(5) + '</th><th>变化</th><th>近 20 日 MAE</th><th>近 60 日 MAE</th></tr></thead>'
      + '    <tbody>' + expRows + '</tbody></table></div>'
      + '    <div class="tbl-foot">权重 = 1 / max(EWMA 均方误差, 1e-8)，截断下限 3% 后归一化；M5 的 MAE 为集成结果。</div></div>'
      + foldSec('学习方法：误差如何变成权重', 'EWMA · Hedge · 非负岭回归 · 权重漂移', '<div class="methods">'
        + '<div class="method"><div class="h">误差记忆 EWMA</div><div class="b">每个专家维护均方误差记忆 MSE ← λ·MSE + (1−λ)·e²，λ = 2^(−1/10)，半衰期 10 个交易日。</div></div>'
        + '<div class="method"><div class="h">逆误差加权（Hedge）</div><div class="b">权重 ∝ 1 / max(MSE, 1e-8)，截断到 3% 下限后归一化；前 20 个交易日等权预热。</div></div>'
        + '<div class="method"><div class="h">滚动回归（M3 / M4）</div><div class="b">预测 t 日只用 [t−W, t−1] 样本，去均值后解带岭惩罚 λ=0.003 的非负最小二乘；M4 同时跑 30 / 60 / 120 日窗口。</div></div>'
        + '<div class="method"><div class="h">权重漂移（M2）</div><div class="b">季报前十大以披露权重为起点，按相对净值与基金净值比漂移；残差按股票基准代理，季报公告后生效。</div></div>'
        + '</div>', false)
      + '</section>'

      + foldSec('最近 10 个交易日的权重与结果', '单位 %', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
        + '<thead><tr><th>日期</th><th>M2</th><th>W30</th><th>W60</th><th>W120</th><th>M5 预测</th><th>当日实际</th><th>偏差</th></tr></thead>'
        + '<tbody>' + w10.join('') + '</tbody></table></div>'
        + '<div class="tbl-foot">每行权重为用于该交易日预测的权重；官方净值披露后进入下一行之前的记忆。</div></div>', false)

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>预测台账</h3><span class="meta">' + ledgerHead + '</span></div>'
      + ledgerForwardBanner(LG, LSUM)
      + '  <div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
      + ledgerTblHead
      + '  <tbody>' + (liveRows || '<tr><td colspan="11" class="l t">暂无真实前瞻冻结记录</td></tr>') + '</tbody></table></div>'
      + '  <div class="tbl-foot">真实前瞻 = 按预注册协议在估值日冻结的 live_freeze 记录（pending 待官方净值回填），不与其他样本混算命中率。</div></div>'
      + foldSec('历史回放与影子记录（replay / shadow，默认折叠）', ledgerEvidenceNote(LSUM) + ' · 最近 45 条', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
        + ledgerTblHead
        + '  <tbody>' + (histRows || '<tr><td colspan="11" class="l t">暂无</td></tr>') + '</tbody></table></div>'
        + '  <div class="tbl-foot">回放 = 历史 model_panel 补齐（walk-forward 回放）；影子 = 非预注册实时记录；仅展示台账结构与误差分布，不纳入真实前瞻评估。learn 按估值日精确匹配官方 NAV 回填，重复执行幂等。</div></div>', false)
      + '</section>'
      + gnGovBlock();
    return {
      html: html,
      mount: function () {
        mountHealthModule(document.getElementById('view'));
        // 权重堆叠
        var xs = P.dates.slice(W.start);
        var series = EXP.map(function (e, j) {
          var arr = W[e.key].slice(W.start);
          return { name: e.short || e.name, type: 'line', stack: 'w', showSymbol: false, data: arr, lineStyle: { width: 0 }, areaStyle: { opacity: 0.88, color: e.color }, itemStyle: { color: e.color }, emphasis: { focus: 'series' } };
        });
        chart('c-w', {
          animation: false,
          textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'axis', confine: true, valueFormatter: function (v) { return has(v) ? Number(v).toFixed(1) + '%' : '—'; } }, TIPBASE),
          legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
          grid: { left: 6, right: 14, top: 34, bottom: 44, containLabel: true },
          xAxis: axCat(xs),
          yAxis: { type: 'value', min: 0, max: 100, axisLabel: { color: C.ink3, fontSize: 11, formatter: '{value}%' }, splitLine: { lineStyle: { color: C.grid, type: 'dashed' } }, axisLine: { show: false } },
          dataZoom: zoomCfg(xs),
          series: series
        });

        // β 演化
        var BN = ['SOX', '纳指 100', '恒生科技', '中证 800', '创业板指', '美元', '港元', '中债', '持仓信号'];
        var BCOL = [aChartColor(1, '#226B5A'), C.navy, aChartColor(3, '#3F8797'), C.amber, C.slate, C.indigo, aChartColor(1, '#1C7A5E'), C.red, C.indigo];
        var bseries = B.cols.map(function (c, j) {
          return {
            name: BN[j], type: 'line', showSymbol: false,
            data: B.rows.map(function (r) { return r[j]; }),
            lineStyle: { width: j === 8 ? 2.2 : 1.2, color: BCOL[j] }, itemStyle: { color: BCOL[j] }
          };
        });
        chart('c-beta', {
          animation: false,
          textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'axis', confine: true, valueFormatter: function (v) { return has(v) ? Number(v).toFixed(3) : '—'; } }, TIPBASE),
          legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE, { type: 'plain' }),
          grid: { left: 6, right: 14, top: (window.innerWidth <= 720 ? 66 : 36), bottom: 44, containLabel: true },
          xAxis: axCat(P.dates),
          yAxis: axVal({ name: (window.innerWidth <= 720 ? '' : 'β'), scale: true }),
          dataZoom: zoomCfg(P.dates),
          series: bseries
        });
      }
    };
  }

  /* ============================================================
     7.5 主推模型健康度（V3.3.5 详细模块）
     - 只读治理视图：不自动切换主推、不改冻结参数 / lockbox
     - 支持候选模型切换查看、月度趋势、检查清单、评估口径与跳转回测
     ============================================================ */
  function hEsc(s) {
    return String(s === null || s === undefined ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  function healthQuery() {
    var h = String(location.hash || ''), i = h.indexOf('?');
    var out = {};
    if (i < 0) return out;
    h.slice(i + 1).split('&').forEach(function (kv) {
      var p = kv.split('=');
      if (!p[0]) return;
      try { out[decodeURIComponent(p[0])] = decodeURIComponent((p.slice(1).join('=') || '').replace(/\+/g, ' ')); } catch (e) { /* ignore */ }
    });
    return out;
  }
  function healthPolicyText(h) {
    var p = (h && h.policy) || {};
    return '规则 v' + (p.version || '—') + ' · 自动切换' + (h && h.auto_switch ? '开启' : '关闭');
  }
  function healthStatusClass(st) {
    return st === 'review_required' ? 'review' : (st === 'watch' ? 'watch' : (st === 'healthy' ? 'healthy' : 'unknown'));
  }
  function healthStatusShort(st) {
    return st === 'review_required' ? '需复核' : (st === 'watch' ? '观察' : (st === 'healthy' ? '正常' : '数据不足'));
  }
  function healthRoles(c) {
    var out = '';
    if (c.is_champion) out += '<span class="health-role hr-champ">主推</span>';
    if (c.is_best) out += '<span class="health-role hr-best">最佳</span>';
    if (!c.is_champion && !c.is_best) out += '<span class="health-role">候选</span>';
    return out;
  }
  function healthBacktestKey(key) {
    var mp = { M1: 'm1', M2: 'm2', M3: 'm3', M4: 'm4', M5: 'm5', G3: 'g3', G4: 'g4', G5: 'g5' };
    var k = mp[String(key || '').toUpperCase()] || '';
    return (k && ORDER.indexOf(k) >= 0) ? k : '';
  }
  function healthBacktestHref(key, win) {
    var bk = healthBacktestKey(key);
    if (!bk) return '';
    var q = '?focus=' + encodeURIComponent(bk) + '&from=' + encodeURIComponent(win.start || '') + '&to=' + encodeURIComponent(win.end || '') + '&models=all';
    return hrefFor('backtest') + q;
  }
  function healthSelectedKey(h) {
    if (!state.health) state.health = { model: '' };
    var q = healthQuery();
    var keys = (h.candidates || []).map(function (c) { return c.key; });
    if (q.model && keys.indexOf(q.model) >= 0) state.health.model = q.model;
    if (!state.health.model || keys.indexOf(state.health.model) < 0) state.health.model = h.champion || keys[0] || '';
    return state.health.model;
  }
  function healthSwitchModel(key) {
    var h = (M && M.model_health) || {};
    var ok = false;
    (h.candidates || []).forEach(function (c) { if (c.key === key) ok = true; });
    if (!ok) return;
    if (!state.health) state.health = { model: '' };
    state.health.model = key;
    var target = hrefFor('adjust') + '?section=health&model=' + encodeURIComponent(key);
    try { history.replaceState(null, '', target); } catch (e) { location.hash = target; return; }
    if (window.__ConsoleCore && window.__ConsoleCore.render) window.__ConsoleCore.render();
  }
  function healthGradeRow(row) {
    var c = row || {};
    var st = c.state || 'info';
    var txt = st === 'triggered' ? (c.group === '观察' ? '触发观察' : '命中') : (st === 'clear' ? '未触发' : (st === 'guard' ? '保护中' : (st === 'unknown' ? '未知' : '说明')));
    return '<span class="health-pill hp-' + hEsc(st) + (c.group === '观察' ? ' hp-watch' : '') + '">' + txt + '</span>';
  }
  function healthModuleHtml() {
    var H = (M && M.model_health) || null;
    if (!H || !H.status || H.status === 'unavailable') {
      return '<section class="sec health-module" id="health"><div class="sec-h"><h3>主推模型健康度</h3><span class="meta">只读治理</span></div>'
        + '<div class="note">当前基金暂未生成健康度检查结果，请先运行模型健康检查后再查看。</div></section>';
    }
    if (!state.health) state.health = { model: '' };
    var sel = healthSelectedKey(H);
    var cur = H.current || {};
    var win = cur.window || {};
    var cands = (H.candidates || []).slice().sort(function (a, b) { return (a.rank || 99) - (b.rank || 99); });
    var selCand = null;
    cands.forEach(function (c) { if (c.key === sel) selCand = c; });
    if (!selCand) selCand = cands[0] || null;
    var stCls = healthStatusClass(H.status);
    var curRank = cur.champion_rank ? (cur.champion_rank + '/' + (cur.n_candidates || '—')) : '—';
    var delta = cur.delta_mae_pp;
    var sig = (M && M.ranking && M.ranking.significance) || {};
    var sigOk = sig.status === 'ok';
    var sigTxt = sigOk ? (sig.significant_5pct ? '显著' : '不显著') : '—';
    var btHref = healthBacktestHref(H.champion, win);
    var proto = (M && M.evaluation_protocol) || {};
    var rk = (M && M.ranking) || {};
    var rkWin = rk.window || {};
    var selHref = selCand ? healthBacktestHref(selCand.key, win) : '';

    var h = '<section class="sec health-module" id="health">';
    h += '<div class="sec-h health-sec-h"><div><h3>主推模型健康度</h3><span class="meta">截至 ' + hEsc(H.as_of || '—') + ' · ' + hEsc(healthPolicyText(H)) + ' · 只读治理，不改冻结主推</span></div>'
      + '<span class="health-status hs-' + stCls + '">' + hEsc(H.status_label || healthStatusShort(H.status)) + '</span></div>';

    // Hero：结论 + 关键指标 + 动作
    h += '<div class="health-hero">'
      + '<div class="health-verdict">'
      + '<div class="health-eyebrow">当前主推 · 冻结快照</div>'
      + '<div class="health-champ">' + hEsc(H.champion_label || H.champion) + '<span class="health-key">' + hEsc(H.champion || '') + '</span></div>'
      + '<div class="health-verdict-row"><span class="health-status hs-' + stCls + '">' + hEsc(H.status_label || healthStatusShort(H.status)) + '</span>'
      + '<span class="health-rank">汇报窗口排名 <b>' + hEsc(curRank) + '</b></span></div>'
      + '<p class="health-summary">' + hEsc(H.summary || '') + '</p>'
      + '<div class="health-path" aria-label="健康度判定路径">'
      + '<div class="hpath' + (H.status === 'healthy' ? ' on' : '') + '"><b>正常</b><span>阈值未触发</span></div>'
      + '<div class="hpath' + (H.status === 'watch' ? ' on' : '') + '"><b>观察</b><span>单项触发 / 覆盖率</span></div>'
      + '<div class="hpath' + (H.status === 'review_required' ? ' on' : '') + '"><b>需复核</b><span>连续两月 + 合并显著</span></div>'
      + '</div>'
      + '<div class="health-actions">'
      + (btHref ? '<a class="btn health-btn primary" href="' + btHref + '">查看主推回测 →</a>' : '')
      + '<a class="btn health-btn" href="' + hrefFor('overview') + '">返回基金概览</a>'
      + '<a class="btn health-btn" href="' + hrefFor('rules') + '">规则方法</a>'
      + '</div></div>'
      + '<div class="health-side">'
      + '<div class="health-kpis">'
      + '<div class="health-kpi"><div class="k">主推 MAE</div><div class="v">' + fn(cur.champion_mae, 3) + '<small>pp</small></div><div class="s">' + hEsc(H.champion || '—') + ' · n=' + (win.n_days || '—') + '</div></div>'
      + '<div class="health-kpi"><div class="k">最佳候选</div><div class="v">' + fn(cur.best_mae, 3) + '<small>pp</small></div><div class="s">' + hEsc(cur.best_label || cur.best || '—') + '</div></div>'
      + '<div class="health-kpi"><div class="k">主推 − 最佳</div><div class="v ' + (delta > 0 ? 'hv-warn' : '') + '">' + epp(delta, 3) + '</div><div class="s">' + (delta > 0 ? '主推误差更大' : (delta < 0 ? '主推更优' : '持平')) + '</div></div>'
      + '<div class="health-kpi"><div class="k">DM 显著性</div><div class="v">' + (sigOk ? ('p=' + fn(cur.dm_p_value, 4)) : '—') + '</div><div class="s">' + (sigOk ? (sigTxt + (cur.bootstrap_ci95 && cur.bootstrap_ci95.length ? ' · CI [' + fn(cur.bootstrap_ci95[0], 3) + ', ' + fn(cur.bootstrap_ci95[1], 3) + ']' : '')) : '主推为窗口最佳') + '</div></div>'
      + '</div>'
      + '<div class="health-callout"><b>建议动作</b><span>' + hEsc(H.recommended_action || '—') + '</span></div>'
      + '</div></div>';

    // 检查清单
    h += '<div class="health-block">'
      + '<div class="health-block-h"><h4>判定检查清单</h4><span class="meta">按策略逐项核对，避免只看单个排名</span></div>'
      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl health-checks"><thead><tr><th class="l">规则检查</th><th>组别</th><th>阈值</th><th>实际</th><th>状态</th></tr></thead><tbody>'
      + (H.checks || []).map(function (c) {
        return '<tr class="' + (c.state === 'triggered' ? 'health-check-hit' : '') + '"><td class="l t">' + hEsc(c.label) + '</td><td>' + hEsc(c.group || '—') + '</td><td class="l sm">' + hEsc(c.threshold || '—') + '</td><td class="l sm">' + hEsc(c.actual || '—') + '</td><td>' + healthGradeRow(c) + '</td></tr>';
      }).join('')
      + '</tbody></table></div></div></div>';

    // 趋势 + 活跃触发项
    var trend = (H.monthly && H.monthly.trend) || [];
    var triggers = H.triggers || [];
    h += '<div class="health-grid2">'
      + '<div class="health-block"><div class="health-block-h"><h4>近 ' + trend.length + ' 个完整月主推排名</h4><span class="meta">排名 = 当月候选 MAE 升序；括号为有效交易日</span></div>'
      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl health-trend-tbl"><thead><tr><th class="l">月份</th><th>主推排名</th><th>样本</th><th>主推 MAE</th><th>当月最佳</th><th>差值</th><th>状态</th></tr></thead><tbody>'
      + (trend.length ? trend.map(function (m) {
        var rk_ = m.champion_rank, nc = m.n_candidates || 0;
        var bottom = rk_ && nc ? (rk_ * 3 > 2 * nc) : false;
        var gap = (m.champion_mae != null && m.best_mae != null) ? (m.champion_mae - m.best_mae) : null;
        return '<tr' + (bottom ? ' class="health-check-hit"' : '') + '><td class="l t">' + hEsc(m.month) + '</td><td>' + (rk_ ? (rk_ + '/' + nc) : '—') + '</td><td>' + (m.n || 0) + '日</td><td>' + fn(m.champion_mae, 3) + '</td><td class="l sm">' + hEsc(m.best_label || m.best || '—') + ' · ' + fn(m.best_mae, 3) + '</td><td>' + epp(gap, 3) + '</td><td>' + (m.insufficient ? '<span class="health-pill hp-unknown">样本不足</span>' : (bottom ? '<span class="health-pill hp-triggered hp-watch">后 1/3</span>' : '<span class="health-pill hp-clear">正常</span>')) + '</td></tr>';
      }).join('') : '<tr><td colspan="7" class="l t">暂无完整月数据</td></tr>')
      + '</tbody></table></div></div></div>'
      + '<div class="health-block"><div class="health-block-h"><h4>触发项（为什么是这个结论）</h4><span class="meta">' + hEsc(H.status_label || '') + ' · 自动切换关闭</span></div>'
      + (triggers.length ? '<ul class="health-triggers">' + triggers.map(function (t) { return '<li class="ht-' + hEsc(t.severity || 'watch') + '"><span>' + hEsc(t.text || '') + '</span></li>'; }).join('') + '</ul>' : '<div class="health-okbox"><b>未触发复核 / 观察项</b><span>最近两个完整月与当前汇报窗口均未超过策略阈值；继续按月跟踪。</span></div>')
      + '<div class="health-logbox"><b>人工决策记录</b><span>' + hEsc((H.decision_summary && H.decision_summary.count) ? ('已记录 ' + H.decision_summary.count + ' 条人工复核/切换决策') : '暂无人工复核或切换记录；本模块不提供自动切换主推') + '</span></div>'
      + '</div></div>';

    // 候选排名 + 切换
    h += '<div class="health-block health-candidates" id="health-candidates">'
      + '<div class="health-block-h health-cand-h"><div><h4>候选排名与模型切换</h4><span class="meta">当前汇报窗口 ' + hEsc(win.start || '—') + ' → ' + hEsc(win.end || '—') + ' · MAE(pp) 越低越好 · 点击「查看」或下拉框切换</span></div>'
      + '<div class="health-switchbar"><label class="health-switch"><span>切换查看模型</span><select id="health-model-select" aria-label="切换查看的候选模型">'
      + cands.map(function (c) { return '<option value="' + hEsc(c.key) + '"' + (c.key === sel ? ' selected' : '') + '>#' + (c.rank || '—') + ' · ' + hEsc(c.label) + (c.is_champion ? '（主推）' : (c.is_best ? '（最佳）' : '')) + '</option>'; }).join('')
      + '</select></label>'
      + '<button type="button" class="btn health-step" data-health-step="-1" aria-label="上一候选模型" title="上一模型">←</button>'
      + '<button type="button" class="btn health-step" data-health-step="1" aria-label="下一候选模型" title="下一模型">→</button>'
      + '</div></div>'
      + '<div class="health-grid2 health-rank-grid">'
      + '<figure class="fig health-chart-card"><div class="fig-h"><span class="cap">候选模型 MAE 排名</span><span class="note">当前窗口 · 高亮为已查看模型</span></div><div id="c-health-rank" class="chart health-chart"></div></figure>'
      + '<div class="tbl-wrap health-cand-wrap"><div class="tbl-scroll"><table class="tbl health-cand-tbl"><thead><tr><th>#</th><th class="l">模型</th><th>MAE</th><th>相对主推</th><th>DM p</th><th>命中</th><th>操作</th></tr></thead><tbody>'
      + cands.map(function (c) {
        var dm = c.dm_vs_champion || null;
        var dmTxt = dm && dm.dm_p_value != null ? ('p=' + fn(dm.dm_p_value, 4)) : '—';
        var dmCls = dm && dm.candidate_significantly_better ? ' health-sig-better' : '';
        var deltaCls = c.is_champion ? '' : (c.mae_vs_champion_pp < 0 ? ' health-sig-better' : (c.mae_vs_champion_pp > 0 ? ' health-sig-worse' : ''));
        var bt = healthBacktestHref(c.key, win);
        return '<tr class="' + (c.key === sel ? 'health-row-on' : '') + (c.is_champion ? ' health-row-champ' : '') + '">'
          + '<td>' + (c.rank || '—') + '</td>'
          + '<td class="l t"><b>' + hEsc(c.label) + '</b> ' + healthRoles(c) + '</td>'
          + '<td>' + fn(c.mae, 3) + '</td>'
          + '<td class="' + deltaCls + '">' + (c.is_champion ? '基准' : epp(c.mae_vs_champion_pp, 3)) + '</td>'
          + '<td class="' + dmCls + '">' + dmTxt + '</td>'
          + '<td>' + (c.hit != null ? fn(c.hit * 100, 1) + '%' : '—') + '</td>'
          + '<td class="health-ops"><button type="button" class="btn health-pick' + (c.key === sel ? ' on' : '') + '" data-health-model="' + hEsc(c.key) + '" aria-pressed="' + (c.key === sel ? 'true' : 'false') + '">' + (c.key === sel ? '已选' : '查看') + '</button>'
          + (bt ? '<a class="btn health-mini-bt" href="' + bt + '">回测</a>' : '') + '</td></tr>';
      }).join('')
      + '</tbody></table></div>'
      + '<div class="tbl-foot">排名仅用于评估与健康度判断，不改变冻结主推；窗口变体（M4_W30/W60/W120 等）仅在评估中参与排名，回测逐日曲线以主推与 8 个基础对照模型为准。</div></div>'
      + '</div></div>';

    // 已选模型详情（随下拉/表格/图点击切换）
    if (selCand) {
      var btSel = healthBacktestHref(selCand.key, win);
      var dmSel = selCand.dm_vs_champion || null;
      var cmpLine = '';
      if (selCand.is_champion) {
        cmpLine = '当前主推基准：MAE ' + fn(selCand.mae, 3) + 'pp，排名 ' + (selCand.rank || '—') + '/' + (cur.n_candidates || '—')
          + (cur.delta_mae_pp > 0 ? '；落后最佳 ' + hEsc(cur.best_label || cur.best || '—') + ' ' + fn(cur.delta_mae_pp, 3) + 'pp' : '；当前窗口表现最佳')
          + '。';
      } else {
        cmpLine = '相对主推（' + hEsc(H.champion) + '）ΔMAE ' + epp(selCand.mae_vs_champion_pp, 3) + '（负值表示更优）；'
          + (dmSel && dmSel.dm_p_value != null ? ('DM p=' + fn(dmSel.dm_p_value, 4) + '，' + hEsc(dmSel.interpretation || '') + '。') : '')
          + (selCand.is_best ? '这是当前窗口最佳候选；是否切换必须经过人工复核与审批，本页不会自动切换主推。' : '');
      }
      var cm = selCand.combined || {};
      h += '<div class="health-detail" id="health-detail">'
        + '<div class="health-detail-h"><div><div class="health-detail-name">' + hEsc(selCand.label) + ' <code>' + hEsc(selCand.key) + '</code> ' + healthRoles(selCand) + '</div>'
        + '<div class="health-detail-sub">' + cmpLine + '</div></div>'
        + '<div class="health-detail-actions">'
        + (btSel ? '<a class="btn health-btn" href="' + btSel + '">查看该模型回测 →</a>' : '')
        + (!selCand.is_champion ? '<button type="button" class="btn health-btn" data-health-model="' + hEsc(H.champion) + '">切回主推 ' + hEsc(H.champion_label || H.champion) + '</button>' : '')
        + '<button type="button" class="btn health-btn" data-health-scroll="health-protocol">评估口径与显著性</button>'
        + '</div></div>'
        + '<div class="health-kpis health-kpis-6">'
        + '<div class="health-kpi"><div class="k">排名</div><div class="v">' + (selCand.rank || '—') + '<small>/' + (cur.n_candidates || '—') + '</small></div><div class="s">当前汇报窗口</div></div>'
        + '<div class="health-kpi"><div class="k">MAE</div><div class="v">' + fn(selCand.mae, 3) + '<small>pp</small></div><div class="s">越低越好</div></div>'
        + '<div class="health-kpi"><div class="k">RMSE</div><div class="v">' + fn(selCand.rmse, 3) + '</div><div class="s">误差平方根</div></div>'
        + '<div class="health-kpi"><div class="k">平均偏差</div><div class="v">' + epp(selCand.bias, 3) + '</div><div class="s">预测 − 实际</div></div>'
        + '<div class="health-kpi"><div class="k">方向命中</div><div class="v">' + (selCand.hit != null ? fn(selCand.hit * 100, 1) + '%' : '—') + '</div><div class="s">±0.5pp 内 ' + (selCand['within_0.5pp'] != null ? fn(selCand['within_0.5pp'] * 100, 1) + '%' : '—') + '</div></div>'
        + '<div class="health-kpi"><div class="k">有效样本</div><div class="v">' + (selCand.n || '—') + '<small>日</small></div><div class="s">' + hEsc(selCand.source || '') + '</div></div>'
        + '</div>'
        + '<div class="health-trendbox"><div class="health-trend-h"><b>近 6 个完整月排名走势</b><span class="meta">' + hEsc(selCand.label) + ' · 括号为排名 / 候选数</span></div>'
        + '<div class="health-trend-grid">'
        + (selCand.monthly || []).map(function (m) {
          var r = m.rank, nc = cur.n_candidates || 0;
          var bottom = (r && nc) ? (r * 3 > 2 * nc) : false;
          return '<div class="htcell' + (bottom ? ' ht-bottom' : '') + (m.insufficient ? ' ht-ins' : '') + '"><span class="htm">' + hEsc(m.month.slice(5)) + '月</span>'
            + '<b>' + (m.insufficient ? '样本不足' : ((r || '—') + '/' + (nc || '—'))) + '</b>'
            + '<small>' + (m.insufficient ? (m.n || 0) + ' 日' : ('MAE ' + fn(m.mae, 3) + ' · ' + (m.n || 0) + '日')) + '</small></div>';
        }).join('')
        + '<div class="htcell ht-comb"><span class="htm">两月合并</span><b>' + (cm.rank ? (cm.rank + '/' + (cur.n_candidates || '—')) : '—') + '</b><small>' + (cm.n ? ('MAE ' + fn(cm.mae, 3) + ' · ' + cm.n + '日') : '样本不足') + '</small></div>'
        + '</div></div>'
        + '</div>';
    }

    // 评估口径（从规则方法迁入）
    h += '<details class="fold health-protocol" id="health-protocol" open><summary><span class="fold-title">评估口径与显著性检验</span><span class="fold-meta">从「规则方法」迁入 · 独立汇报窗口 · 排名仅披露</span></summary><div class="fold-body">'
      + '<div class="kv-grid health-kv">'
      + '<div class="kv"><span>选型窗口</span><b>' + hEsc(((proto.selection_window || [])[0] || '—') + ' → ' + ((proto.selection_window || [])[1] || '—')) + '</b></div>'
      + '<div class="kv"><span>独立汇报窗口</span><b>' + hEsc(((proto.reporting_window || [])[0] || win.start || '—') + ' → ' + ((proto.reporting_window || [])[1] || win.end || '—') + (cur.window && cur.window.n_days ? ' · n=' + cur.window.n_days : '')) + '</b></div>'
      + '<div class="kv"><span>主指标</span><b>MAE(pp) · 越低越好；排名期内重算</b></div>'
      + '<div class="kv"><span>主推排名</span><b>' + hEsc((H.champion || '—') + ' · ' + curRank) + (cur.best ? ' · 最佳 ' + hEsc(cur.best) : '') + '</b></div>'
      + '</div>'
      + '<ul class="bullets health-proto-list">'
      + '<li><b>评估口径</b>：' + hEsc(proto.reporting_label || '选型期之后的独立汇报窗口（walk-forward）') + '；选型窗口与汇报窗口无交集，排名在汇报窗口内由 model_panel 重算，不改写已锁定主推。</li>'
      + (sigOk ? '<li><b>显著性（主推 vs 最佳 ' + hEsc(rk.best || cur.best || '—') + '）</b>：DM 统计量 ' + fn(sig.dm_stat, 2) + '，DM p=' + fn(sig.dm_p_value, 4) + '，bootstrap p=' + fn(sig.bootstrap_p_value, 4) + '，95% CI [' + fn((sig.bootstrap_ci95 || [])[0], 3) + ', ' + fn((sig.bootstrap_ci95 || [])[1], 3) + ']；n=' + (sig.n || '—') + '，' + (sig.significant_5pct ? '差距在 5% 水平显著' : '差距在 5% 水平不显著') + '。</li>' : '<li><b>显著性</b>：主推即独立汇报窗口内 MAE 最佳候选，无需与自身做差异检验。</li>')
      + '<li><b>边界</b>：评估口径与候选排名原置于「规则方法」页首，已整体迁入本模块；「规则方法」仅保留规范、公式、监管依据与边界。模型切换仅切换查看对象，不修改冻结参数、主推或 lockbox；自动切换关闭，人工切换需审批并写入 decision_log。</li>'
      + '</ul>'
      + '<div class="tbl-foot">如需复核或切换主推：先核对本页检查清单与候选月度趋势，再走人工审批流程；本页面不会自动修改模型。</div>'
      + '</div></details>';

    h += '</section>';
    return h;
  }

  function mountHealthModule(root) {
    if (!root) return;
    var wrap = root.querySelector('#health');
    if (!wrap) return;
    var H = (M && M.model_health) || {};
    var cands = (H.candidates || []).slice().sort(function (a, b) { return (a.rank || 99) - (b.rank || 99); });
    var sel = healthSelectedKey(H);
    Array.prototype.forEach.call(root.querySelectorAll('[data-health-model]'), function (btn) {
      btn.addEventListener('click', function () { healthSwitchModel(btn.getAttribute('data-health-model')); });
    });
    var selEl = root.querySelector('#health-model-select');
    if (selEl) selEl.addEventListener('change', function () { healthSwitchModel(selEl.value); });
    Array.prototype.forEach.call(root.querySelectorAll('[data-health-step]'), function (btn) {
      btn.addEventListener('click', function () {
        var i = 0;
        cands.forEach(function (c, j) { if (c.key === sel) i = j; });
        var d = btn.getAttribute('data-health-step') === '1' ? 1 : -1;
        var nxt = cands[(i + d + cands.length) % cands.length];
        if (nxt) healthSwitchModel(nxt.key);
      });
    });
    Array.prototype.forEach.call(root.querySelectorAll('[data-health-scroll]'), function (btn) {
      btn.addEventListener('click', function () {
        var target = document.getElementById(btn.getAttribute('data-health-scroll'));
        if (!target) return;
        if (target.tagName === 'DETAILS') target.open = true;
        try { target.scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch (e) { target.scrollIntoView(); }
      });
    });
    var chartEl = root.querySelector('#c-health-rank');
    if (chartEl && typeof chart === 'function') {
      var rk = cands.slice().sort(function (a, b) { return (a.rank || 99) - (b.rank || 99); });
      var data = rk.slice().reverse().map(function (c) {
        var col = c.key === sel ? C.amber : (c.is_champion ? C.teal : 'rgba(30,93,74,.32)');
        return { value: c.mae, key: c.key, name: c.short || c.key, itemStyle: { color: col, borderRadius: [0, 3, 3, 0] } };
      });
      var inst = chart('c-health-rank', {
        animation: false,
        textStyle: { fontFamily: FONT },
        tooltip: Object.assign({ trigger: 'axis', axisPointer: { type: 'shadow' }, confine: true, formatter: function (ps) {
          var p = ps && ps[0]; if (!p) return '';
          var c = null; rk.forEach(function (x) { if (x.key === p.data.key) c = x; });
          return c ? ('<b>#' + c.rank + ' ' + c.label + '</b><br>MAE ' + fn(c.mae, 4) + 'pp<br>相对主推 ' + epp(c.mae_vs_champion_pp, 3) + '<br>n=' + c.n) : ('<b>' + p.name + '</b><br>' + fn(p.value, 4) + 'pp');
        } }, TIPBASE),
        grid: { left: 6, right: 44, top: 8, bottom: 8, containLabel: true },
        xAxis: { type: 'value', min: 0, axisLabel: { color: C.ink3, fontSize: 11, formatter: function (v) { return Number(v).toFixed(1); } }, splitLine: { lineStyle: { color: C.grid, type: 'dashed' } }, axisLine: { show: false } },
        yAxis: { type: 'category', data: data.map(function (d) { return d.name; }), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 11 } },
        series: [{ type: 'bar', data: data, barMaxWidth: 16, label: { show: true, position: 'right', formatter: function (p) { return fn(p.value, 3); }, color: C.ink3, fontSize: 11 } }]
      });
      if (inst && inst.on) inst.on('click', function (p) { if (p && p.data && p.data.key) healthSwitchModel(p.data.key); });
    }
    var q = healthQuery();
    if (q.section === 'health' || q.model) {
      try {
        if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) wrap.scrollIntoView();
        else setTimeout(function () { wrap.scrollIntoView({ behavior: 'smooth', block: 'start' }); }, 60);
      } catch (e) { /* ignore */ }
    }
  }
  /* ============================================================
     8. 视图：基金档案
     ============================================================ */
  function yearlyReturns() {
    var out = [];
    var years = [];
    S.dates.forEach(function (d) { var y = d.slice(0, 4); if (years.indexOf(y) < 0) years.push(y); });
    years.forEach(function (yr) {
      var lastIdx = -1, prevEnd = -1;
      for (var i = 0; i < S.dates.length; i++) {
        var y = S.dates[i].slice(0, 4);
        if (y === yr) lastIdx = i;
        if (y < yr) prevEnd = i;
      }
      var s = prevEnd < 0 ? 0 : prevEnd;
      out.push({
        y: yr + (prevEnd < 0 ? '*' : ''),
        fund: (S.nav[lastIdx] / S.nav[s] - 1) * 100,
        bench: (S.bench[lastIdx] / S.bench[s] - 1) * 100
      });
    });
    return out;
  }

  function viewFundGeneric() {
    var P0 = FUND.profile || {};
    var mgr = P0.manager || {};
    var fees = P0.fees || {};
    var bm = P0.benchmark || {};
    var qs = FUND.quarters || [];
    var lastQ = qs.length ? qs[qs.length - 1] : null;
    var snaps = FUND.holdings_snapshots || [];
    var anomalies = FUND.anomalies || [];
    function fact(x) {
      return '<div class="fact ' + (x[3] || '') + '"><div class="k">' + x[0] + '</div><div class="v">' + x[1] + (x[2] ? '<small>' + x[2] + '</small>' : '') + '</div></div>';
    }
    var factsMain = [
      ['基金全称', P0.fund_name || '—', (P0.short_name || '') + ' · ' + (P0.fund_type || ''), 'w2'],
      ['成立 / 规模', (P0.inception_date || '—') + ' · 最新规模 ' + (P0.net_assets || '—'), '基金经理 ' + (mgr.name || '—') + '（' + (mgr.since || '—') + ' 至今）', ''],
      ['管理人 / 托管人', (P0.manager_company || '—') + ' / ' + (P0.custodian || '—'), '基金类型：' + (P0.fund_type || '—'), 'w2'],
      ['费率', '管理 ' + (fees.management_fee_A || '—') + ' · 托管 ' + (fees.custodian_fee || '—'), '合计约 ' + fn((fees.fee_annual || 0) * 100, 2) + '%/年（A 类口径）', ''],
      ['业绩比较基准', bm.formula || '—', bm.source || '', 'w2']
    ].map(fact).join('');
    var scRows = (P0.share_classes || []).map(function (s) {
      return '<tr><td class="l">' + (s.class || '') + '</td><td>' + (s.code || '') + '</td><td>' + (s.currency || '') + '</td><td>' + (s.is_primary ? '主份额' : '') + '</td></tr>';
    }).join('');
    var factsMore = [
      ['份额类别', scRows || '—', '', 'w2'],
      ['最新规模与份额', (P0.net_assets || '—') + ' · ' + (P0.shares_scale || '—'), '截至 ' + (P0.as_of || '—'), 'w2'],
      ['最新季报', lastQ ? lastQ.q + '（报告期末 ' + lastQ.report_date + '，公告 ' + lastQ.pub_date + '）' : '—', lastQ ? '股票仓位 ' + fn(lastQ.equity, 2) + '% · 前十大占比 ' + fn(lastQ.top10, 2) + '%' : '', ''],
      ['数据截止', String(M.snapshot || '').slice(0, 10), '官方净值 ' + M.nav_last_date + ' · 季报 ' + (lastQ ? lastQ.q : '—'), ''],
      ['基金经理', (mgr.name || '—') + ' · ' + (mgr.company || mgr.manager_company || '—'), '任职起始 ' + (mgr.since || '—'), 'w2']
    ].map(fact).join('');

    var qrows = qs.slice().reverse().map(function (q) {
      return '<tr class="' + (lastQ && q.q === lastQ.q ? 'hl' : '') + '"><td class="l">' + q.q + '</td><td>' + q.report_date + '</td><td>' + q.pub_date + '</td><td>' + fn(q.nav, 4) + '</td><td>' + fn(q.assets, 2) + '</td><td>' + fn(q.equity, 1) + '</td><td>' + fn(q.top10, 1) + '</td></tr>';
    }).join('');
    var tl = (FUND.events || []).map(function (e) {
      var k = '';
      if (e.event_type === '政策' || e.event_type === '合同') k = ' k-政策';
      if (e.event_type === '披露' || e.event_type === '季报') k = ' k-披露';
      return '<li class="' + k + '"><span class="d">' + e.date + '</span><div class="h">' + e.title + '<span>' + (e.event_type || '事件') + '</span></div><div class="b">' + (e.detail || '') + '</div></li>';
    }).join('');
    var srcRaw = P0.sources || [];
    var src = srcRaw.map(function (s, i) {
      if (typeof s === 'string') return '<div><span class="ty">来源 ' + (i + 1) + '</span><a href="' + s + '" target="_blank" rel="noopener">' + s + '</a></div>';
      return '<div><span class="ty">' + (s.type || '来源') + '</span><a href="' + (s.url || '#') + '" target="_blank" rel="noopener">' + (s.url || '') + '</a></div>';
    }).join('');

    var allocAssets = ((FUND.alloc || {}).assets) || [];
    var acolors = [C.navy, aChartColor(1, '#226B5A'), aChartColor(3, '#3F8797'), C.slate, aCssVar('--line', '#DCE2DC')];
    var abar = allocAssets.map(function (a, i) {
      return '<span style="width:' + a.v + '%;background:' + acolors[i % acolors.length] + (i >= 3 ? ';color:var(--on-chart-light,#17231D)' : '') + '">' + (a.v >= 12 ? a.v + '%' : '') + '</span>';
    }).join('');
    var alist = allocAssets.map(function (a, i) {
      return '<div><i style="background:' + acolors[i % acolors.length] + '"></i>' + a.name + '<b>' + fn(a.v, 2) + '%</b></div>';
    }).join('');

    var hrows = snaps.slice().reverse().map(function (s) {
      return '<tr class="' + (s.flag ? (s.flag.indexOf('疑似') >= 0 ? 'warnrow' : '') : '') + '"><td class="l">' + s.date + '</td><td>' + s.n + '</td><td>' + fn(s.weight, 2) + '%</td><td>' + (s.pub_date || '—') + '</td><td class="l t sm">' + (s.flag || '正常') + '</td></tr>';
    }).join('');
    var anomaliesHtml = anomalies.length ? '<div class="tbl-wrap mt"><table class="tbl"><thead><tr><th class="l">日期</th><th>类型</th><th class="l">说明</th></tr></thead><tbody>'
      + anomalies.map(function (a) { return '<tr><td class="l">' + a.date + '</td><td>' + (a.type === 'proxy' ? '代理行情' : (a.type === 'holdings_parse' ? '解析异常' : '覆盖核验')) + '</td><td class="l t sm">' + a.note + '</td></tr>'; }).join('')
      + '</tbody></table></div>' : '';

    var html = ''
      + '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>基金概况与合同要点</h3><span class="meta">' + (P0.as_of || '') + ' · 基金合同 / 定期报告 / 公开资料</span></div>'
      + '  <div class="facts">' + factsMain + '</div>'
      + foldSec('份额类别与其余要点', '份额代码 · 最新规模 · 最新季报 · 数据截止', '<div class="facts">' + factsMore + '</div>', false)
      + '</section>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>业绩、规模与仓位</h3><span class="meta">季度数据来自定期报告；年度收益由日度净值 / 合同基准代理复刻计算</span></div>'
      + '  <div class="g g-2">'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">股票仓位（%）与期末净资产（亿元）</span><span class="note">' + (qs.length ? qs[0].q + ' → ' + qs[qs.length - 1].q : '—') + ' · 规模历史仅最新期披露</span></div><div id="c-assets" class="chart h240"></div></figure>'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">分年度收益：基金 vs 合同基准代理复刻</span><span class="note">单位 % · 首个年度按实际有净值日起算</span></div><div id="c-yearly" class="chart h240"></div></figure>'
      + '  </div>'
      + '  <div class="fig mt"><div class="fig-h"><span class="cap">最新季报资产结构（占基金净值估算）</span><span class="note">' + (lastQ ? lastQ.q + ' · 股票仓位 ' + fn(lastQ.equity, 2) + '%' : '—') + '</span></div>'
      + '    <div class="astack" style="margin-top:8px">' + (abar || '<div class="v3-empty">暂无资产结构数据</div>') + '</div><div class="alist">' + alist + '</div></div>'
      + '</section>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>' + (lastQ ? lastQ.q : '最新') + ' 组合结构</h3><span class="meta">占基金净值比例 % · 季报前十大 + 国别分布</span></div>'
      + '  <div class="g g-3">'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">地区分布</span></div><div id="c-region" class="chart h240"></div></figure>'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">行业分布</span></div><div id="c-ind" class="chart h240"></div></figure>'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">前十大持仓</span></div><div id="c-top10" class="chart h240"></div></figure>'
      + '  </div>'
      + '</section>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>季度报告与大事记</h3><span class="meta">' + qs.length + ' 个季度 · ' + (FUND.events || []).length + ' 条事件</span></div>'
      + foldSec('季度报告关键数据', '期末净值 · 净资产 · 股票仓位 · 前十大占比', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
        + '<thead><tr><th>季度</th><th>报告期末</th><th>公告日</th><th>期末净值</th><th>净资产（亿元）</th><th>股票仓位 %</th><th>前十大占比 %</th></tr></thead>'
        + '<tbody>' + qrows + '</tbody></table></div>'
        + '<div class="tbl-foot">净资产仅最新季报披露，其余期留空，不补造历史规模。</div></div>', false)
      + foldSec('大事记', '来自定期报告与公告', '<ul class="tl">' + tl + '</ul>', false)
      + '</section>'

      + '<section class="sec">'
      + foldSec('全持仓 ' + snaps.length + ' 期快照与数据质量', '中报 / 年报全持仓 · 2023-12-31 起', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl"><thead><tr><th>报告期</th><th>持仓只数</th><th>权重合计</th><th>公告日</th><th class="l">数据质量</th></tr></thead><tbody>'
        + (hrows || '<tr><td colspan="5" class="l t">暂无全持仓快照</td></tr>') + '</tbody></table></div>'
        + '<div class="tbl-foot">权重合计按季报/中报/年报披露的股票持仓占净值计算；「解析异常」为 PDF 文本抽取疑似漏行，已在下方单列，不参与伪造补全。</div></div>'
        + anomaliesHtml, false)
      + '</section>'

      + foldSec('份额类别与费率', '基金合同 / 产品资料概要', '<div class="g g-2">'
        + '<div class="fig"><div class="fig-h"><span class="cap">份额类别</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">类别</th><th>代码</th><th>币种</th><th class="l">说明</th></tr></thead><tbody>' + (scRows || '<tr><td colspan="4" class="l t">暂无</td></tr>') + '</tbody></table></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">费率与基准</span></div><div class="tbl-scroll"><table class="tbl"><tbody>'
        + '<tr><td class="l">管理费</td><td class="l t">' + (fees.management_fee_A || '—') + '</td></tr>'
        + '<tr><td class="l">托管费</td><td class="l t">' + (fees.custodian_fee || '—') + '</td></tr>'
        + '<tr><td class="l">合计（回测口径）</td><td class="l t">' + fn((fees.fee_annual || 0) * 100, 2) + '%/年</td></tr>'
        + '<tr><td class="l">业绩比较基准</td><td class="l t">' + (bm.formula || '—') + '</td></tr>'
        + '</tbody></table></div></div>'
        + '</div><div class="note" style="margin-top:8px">' + (fees.fee_note || '回测按管理费 + 托管费合计年费率、自然日 / 365 逐日扣减，未计申赎费。') + '</div>', false)
      + foldSec('资料来源', '行情、净值、公告与指数来源', '<div class="src-list">' + (src || '<div class="note">暂无来源记录</div>') + '</div>'
        + '<div class="note" style="margin-top:10px">净值与公告：东方财富 / 基金管理人披露；行情：新浪、腾讯等公开行情源；汇率：国家外汇管理局人民币汇率中间价。</div>', false);

    return {
      html: html,
      mount: function () {
        if (qs.length) {
          chart('c-assets', {
            animation: false, textStyle: { fontFamily: FONT },
            tooltip: Object.assign({ trigger: 'axis', confine: true }, TIPBASE),
            legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
            grid: { left: 4, right: 10, top: 32, bottom: 4, containLabel: true },
            xAxis: { type: 'category', data: qs.map(function (q) { return q.q; }), axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 10.5, hideOverlap: true } },
            yAxis: [{ type: 'value', axisLabel: { color: C.ink3, fontSize: 11, formatter: '{value}%' }, splitLine: { lineStyle: { color: C.grid, type: 'dashed' } } },
                    { type: 'value', axisLabel: { color: C.ink3, fontSize: 12 }, splitLine: { show: false } }],
            series: [
              { name: '股票仓位 %', type: 'line', data: qs.map(function (q) { return q.equity; }), showSymbol: false, lineStyle: { color: C.teal, width: 1.8 }, itemStyle: { color: C.teal } },
              { name: '净资产（亿元）', type: 'bar', yAxisIndex: 1, data: qs.map(function (q) { return q.assets; }), itemStyle: { color: C.navy }, barMaxWidth: 16 }
            ]
          });
        }
        var yr = yearlyReturns();
        chart('c-yearly', {
          animation: false, textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'axis', confine: true, valueFormatter: function (v) { return has(v) ? Number(v).toFixed(1) + '%' : '—'; } }, TIPBASE),
          legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
          grid: { left: 4, right: 10, top: 32, bottom: 4, containLabel: true },
          xAxis: { type: 'category', data: yr.map(function (x) { return x.y; }), axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 12 } },
          yAxis: axVal({ axisLabel: { color: C.ink3, fontSize: 11, formatter: '{value}%' } }),
          series: [
            { name: '基金净值', type: 'bar', data: yr.map(function (x) { return x.fund; }), itemStyle: { color: C.navy }, barMaxWidth: 20 },
            { name: '合同基准代理复刻', type: 'bar', data: yr.map(function (x) { return x.bench; }), itemStyle: { color: C.slate }, barMaxWidth: 20 }
          ]
        });
        var rg = (((FUND.alloc || {}).region) || []).slice().sort(function (a, b) { return a.v - b.v; });
        if (rg.length) {
          chart('c-region', {
            animation: false, textStyle: { fontFamily: FONT },
            tooltip: Object.assign({ trigger: 'item', confine: true, formatter: function (p) { return p.name + '：占净值 ' + Number(p.value).toFixed(2) + '%'; } }, TIPBASE),
            grid: { left: 4, right: 44, top: 8, bottom: 6, containLabel: true },
            xAxis: axVal({ splitLine: { show: false }, axisLabel: { show: false } }),
            yAxis: { type: 'category', data: rg.map(function (x) { return x.name; }), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 11.5 } },
            series: [{ type: 'bar', data: rg.map(function (x) { return x.v; }), itemStyle: { color: C.teal }, barMaxWidth: 16, label: { show: true, position: 'right', fontSize: 11, color: C.ink2, formatter: function (p) { return Number(p.value).toFixed(2) + '%'; } } }]
          });
        } else { var er = document.getElementById('c-region'); if (er) { er.className = 'v3-empty'; er.textContent = '暂无地区分布数据'; } }
        var ind = (((FUND.alloc || {}).industry) || []).slice().sort(function (a, b) { return a.v - b.v; });
        if (ind.length) {
          chart('c-ind', {
            animation: false, textStyle: { fontFamily: FONT },
            tooltip: Object.assign({ trigger: 'item', confine: true, formatter: function (p) { return p.name + '：占净值 ' + Number(p.value).toFixed(2) + '%'; } }, TIPBASE),
            grid: { left: 4, right: 44, top: 8, bottom: 6, containLabel: true },
            xAxis: axVal({ splitLine: { show: false }, axisLabel: { show: false } }),
            yAxis: { type: 'category', data: ind.map(function (x) { return x.name; }), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 11 } },
            series: [{ type: 'bar', data: ind.map(function (x) { return x.v; }), itemStyle: { color: C.indigo }, barMaxWidth: 13, label: { show: true, position: 'right', fontSize: 10.5, color: C.ink2, formatter: function (p) { return Number(p.value).toFixed(2) + '%'; } } }]
          });
        } else { var ei = document.getElementById('c-ind'); if (ei) { ei.className = 'v3-empty'; ei.textContent = '暂无行业分布：定期报告未披露行业明细，仅展示国别分布与季报前十大'; } }
        var t10 = (FUND.top10_q3 || []).slice().sort(function (a, b) { return a.w - b.w; });
        if (t10.length) {
          chart('c-top10', {
            animation: false, textStyle: { fontFamily: FONT },
            tooltip: Object.assign({ trigger: 'item', confine: true, formatter: function (p) { var d = t10[p.dataIndex]; return d.name + '（' + d.code + ' · ' + d.market + '）占净值 ' + Number(p.value).toFixed(2) + '%'; } }, TIPBASE),
            grid: { left: 4, right: 46, top: 8, bottom: 6, containLabel: true },
            xAxis: axVal({ splitLine: { show: false }, axisLabel: { show: false } }),
            yAxis: { type: 'category', data: t10.map(function (x) { return x.name; }), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 11, formatter: function (v, i) { var d = t10[i]; return d.name + ' ' + d.code; } } },
            series: [{ type: 'bar', data: t10.map(function (x) { return x.w; }), itemStyle: { color: C.navy }, barMaxWidth: 12, label: { show: true, position: 'right', fontSize: 10.5, color: C.ink2, formatter: function (p) { return Number(p.value).toFixed(2) + '%'; } } }]
          });
        } else { var et = document.getElementById('c-top10'); if (et) { et.className = 'v3-empty'; et.textContent = '暂无前十大持仓'; } }
      }
    };
  }

  function viewFund() {
    if (!IS_LEGACY) return viewFundGeneric();
    var P0 = FUND.profile;
    function fact(x) {
      return '<div class="fact ' + (x[3] || '') + '"><div class="k">' + x[0] + '</div><div class="v">' + x[1] + (x[2] ? '<small>' + x[2] + '</small>' : '') + '</div></div>';
    }
    var factsMain = [
      ['基金全称', P0.fund_name, P0.short_name + ' · 混合型 QDII', 'w2'],
      ['成立 / 规模', P0.inception_date + ' · 成立 ' + P0.inception_shares_yi + ' 亿份', '基金经理 ' + P0.manager.name + '（' + P0.manager.since + ' 至今）', ''],
      ['管理人 / 托管人', P0.manager_company + ' / ' + P0.custodian, '境外托管人 The Northern Trust Company', 'w2'],
      ['费率', '管理 1.20% + 托管 0.20% / 年', 'A 类合计 1.40%/年；C 类另计销售服务费 0.40%/年', ''],
      ['业绩基准（2026-06-01 起）', 'MSCI ACWI 30% + 中证港股通综合(人民币) 25% + 中证 800 30% + 中债-总全价 15%', '', 'w2']
    ].map(fact).join('');
    var factsMore = [
      ['份额类别', 'A 类：012920（人民币）· 012921（美元现汇）<small>C 类：012922（人民币）· 012923（美元现汇）</small>', '', 'w2'],
      ['境外托管人', 'The Northern Trust Company（美国北美信托银行）', '境外投资顾问：无', ''],
      ['旧业绩基准（2026-06-01 前）', '中证 800 65% + 标普全球 1200 20% + 中债总指数 15%', '', 'w2'],
      ['投资约束（合同 §12）', '权益资产 60–95% · 现金 ≥5%', '境外 / 境内资产各 ≥20% · 总资产 ≤ 净资产 140% · 单一境内证券 ≤ 净值 10%', ''],
      ['估值规则（合同 §14）', '上市股票 / 存托凭证按估值日收盘价；汇率用人民银行中间价', 'T 日净值于下一工作日复核公布，保留 4 位小数；差错 0.25% 报备、0.5% 公告', 'w2'],
      ['2026Q3 规模', '96.44 亿元（A 40.19 + C 56.25）', '总份额 26.06 亿份 · 期末 A 类净值 3.7460 · 前十大占比 45.02%', 'w2'],
      ['数据截止', M.snapshot.slice(0, 10), '官方净值 ' + M.nav_last_date + ' · 季报 2026Q3（公告 2026-10-27）', '']
    ].map(fact).join('');

    var qrows = FUND.quarters.slice().reverse().map(function (q) {
      return '<tr class="' + (q.q === '2026Q3' ? 'hl' : '') + '"><td class="l">' + q.q + '</td><td>' + q.report_date + '</td><td>' + q.pub_date + '</td><td>' + fn(q.nav, 4) + '</td><td>' + fn(q.assets, 2) + '</td><td>' + fn(q.equity, 1) + '</td><td>' + fn(q.top10, 1) + '</td></tr>';
    }).join('');

    var tl = FUND.events.map(function (e) {
      var k = '';
      if (e.event_type === '政策' || e.event_type === '合同') k = ' k-政策';
      if (e.event_type === '披露' || e.event_type === '季报') k = ' k-披露';
      return '<li class="' + k + '"><span class="d">' + e.date + '</span><div class="h">' + e.title + '<span>' + (e.event_type || '事件') + '</span></div><div class="b">' + (e.detail || '') + '</div></li>';
    }).join('');

    var src = (P0.sources || []).map(function (s) {
      return '<div><span class="ty">' + s.type + '</span><a href="' + s.url + '" target="_blank" rel="noopener">' + s.url + '</a></div>';
    }).join('');

    var allocAssets = FUND.alloc.assets;
    var acolors = [C.navy, aChartColor(1, '#226B5A'), aChartColor(3, '#3F8797'), C.slate, aCssVar('--line', '#DCE2DC')];
    var abar = allocAssets.map(function (a, i) {
      return '<span style="width:' + a.v + '%;background:' + acolors[i] + (i >= 3 ? ';color:var(--on-chart-light,#17231D)' : '') + '">' + (a.v >= 12 ? a.v + '%' : '') + '</span>';
    }).join('');
    var alist = allocAssets.map(function (a, i) {
      return '<div><i style="background:' + acolors[i] + '"></i>' + a.name + '<b>' + fn(a.v, 2) + '%</b></div>';
    }).join('');

    var html = ''
      + '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>基金概况与合同要点</h3><span class="meta">基金合同 2026-12-29 公告版 · 2026Q3 报告 · 2025 年报</span></div>'
      + '  <div class="facts">' + factsMain + '</div>'
      + foldSec('份额类别与其余合同要点', '份额代码 · 旧基准 · 投资约束 · 估值规则 · 数据截止', '<div class="facts">' + factsMore + '</div>', false)
      + '</section>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>业绩、规模与仓位</h3><span class="meta">季度数据来自定期报告；年度收益由日度净值 / 合同基准代理复刻计算</span></div>'
      + '  <div class="g g-2">'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">期末净资产（亿元）与股票仓位（%）</span><span class="note">2022Q1 → 2026Q3</span></div><div id="c-assets" class="chart h240"></div></figure>'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">分年度收益：基金 vs 合同基准代理复刻</span><span class="note">单位 % · 2022* 自 04-01 起算</span></div><div id="c-yearly" class="chart h240"></div></figure>'
      + '  </div>'
      + '  <div class="fig mt"><div class="fig-h"><span class="cap">2026Q3 资产结构（占基金总资产）</span><span class="note">来自 2026Q3 报告</span></div>'
      + '    <div class="astack" style="margin-top:8px">' + abar + '</div><div class="alist">' + alist + '</div></div>'
      + '</section>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>2026Q3 组合结构</h3><span class="meta">占基金净值比例 % · 持仓快照 2026-09-30</span></div>'
      + '  <div class="g g-3">'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">地区分布</span></div><div id="c-region" class="chart h240"></div></figure>'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">行业分布</span></div><div id="c-ind" class="chart h240"></div></figure>'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">前十大持仓</span></div><div id="c-top10" class="chart h240"></div></figure>'
      + '  </div>'
      + '</section>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>季度报告与大事记</h3><span class="meta">' + FUND.quarters.length + ' 个季度 · ' + FUND.events.length + ' 条事件</span></div>'
      + foldSec('季度报告关键数据', '期末净值 · 净资产 · 股票仓位 · 前十大占比', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
        + '<thead><tr><th>季度</th><th>报告期末</th><th>公告日</th><th>期末净值</th><th>净资产（亿元）</th><th>股票仓位 %</th><th>前十大占比 %</th></tr></thead>'
        + '<tbody>' + qrows + '</tbody></table></div>'
        + '<div class="tbl-foot">2026Q3 以报告正文为准：股票 + 存托凭证合计 88.32% 净值，前十大 45.02%（含港股 03308 0.22%）。</div></div>', false)
      + foldSec('大事记', '来自定期报告与公告', '<ul class="tl">' + tl + '</ul>', false)
      + '</section>'

      + holdingsBlock()
      + feeBlock()
      + foldSec('资料来源', '行情、净值、公告与指数来源', '<div class="src-list">' + src + '</div>'
        + '<div class="note" style="margin-top:10px">行情数据：东方财富（基金净值、阶段持仓、公告）、新浪（指数与个股日线）、中债（中债-新综合财富指数，作为合同基准「中债-总全价(总值)」的代理）、国家外汇管理局（人民币汇率中间价）。</div>', false);
    return {
      html: html,
      mount: function () {
        var qs = FUND.quarters;
        chart('c-assets', {
          animation: false, textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'axis', confine: true }, TIPBASE),
          legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
          grid: { left: 4, right: 10, top: 32, bottom: 4, containLabel: true },
          xAxis: { type: 'category', data: qs.map(function (q) { return q.q; }), axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 10.5, interval: 3, hideOverlap: true } },
          yAxis: [
            axVal({}),
            { type: 'value', min: 0, max: 100, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 12 }, splitLine: { show: false } }
          ],
          series: [
            { name: '净资产（亿元）', type: 'bar', data: qs.map(function (q) { return q.assets; }), itemStyle: { color: C.navy }, barMaxWidth: 16 },
            { name: '股票仓位 %', type: 'line', yAxisIndex: 1, data: qs.map(function (q) { return q.equity; }), showSymbol: false, lineStyle: { color: C.teal, width: 1.8 }, itemStyle: { color: C.teal } }
          ]
        });

        var yr = yearlyReturns();
        chart('c-yearly', {
          animation: false, textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'axis', confine: true, valueFormatter: function (v) { return has(v) ? Number(v).toFixed(1) + '%' : '—'; } }, TIPBASE),
          legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
          grid: { left: 4, right: 10, top: 32, bottom: 4, containLabel: true },
          xAxis: { type: 'category', data: yr.map(function (x) { return x.y; }), axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 12 } },
          yAxis: axVal({ axisLabel: { color: C.ink3, fontSize: 11, formatter: '{value}%' } }),
          series: [
            { name: '基金净值', type: 'bar', data: yr.map(function (x) { return x.fund; }), itemStyle: { color: C.navy }, barMaxWidth: 20 },
            { name: '合同基准代理复刻', type: 'bar', data: yr.map(function (x) { return x.bench; }), itemStyle: { color: C.slate }, barMaxWidth: 20 }
          ]
        });

        // 地区
        var rg = FUND.alloc.region.slice().sort(function (a, b) { return a.v - b.v; });
        chart('c-region', {
          animation: false, textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'item', confine: true, formatter: function (p) { return p.name + '：占净值 ' + Number(p.value).toFixed(2) + '%'; } }, TIPBASE),
          grid: { left: 4, right: 44, top: 8, bottom: 6, containLabel: true },
          xAxis: axVal({ splitLine: { show: false }, axisLabel: { show: false } }),
          yAxis: { type: 'category', data: rg.map(function (x) { return x.name; }), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 11.5 } },
          series: [{ type: 'bar', data: rg.map(function (x) { return x.v; }), itemStyle: { color: C.teal }, barMaxWidth: 16, label: { show: true, position: 'right', fontSize: 11, color: C.ink2, formatter: function (p) { return Number(p.value).toFixed(2) + '%'; } } }]
        });

        // 行业
        var ind = FUND.alloc.industry.slice().sort(function (a, b) { return a.v - b.v; });
        chart('c-ind', {
          animation: false, textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'item', confine: true, formatter: function (p) { return p.name + '：占净值 ' + Number(p.value).toFixed(2) + '%'; } }, TIPBASE),
          grid: { left: 4, right: 44, top: 8, bottom: 6, containLabel: true },
          xAxis: axVal({ splitLine: { show: false }, axisLabel: { show: false } }),
          yAxis: { type: 'category', data: ind.map(function (x) { return x.name; }), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 11 } },
          series: [{ type: 'bar', data: ind.map(function (x) { return x.v; }), itemStyle: { color: C.indigo }, barMaxWidth: 13, label: { show: true, position: 'right', fontSize: 10.5, color: C.ink2, formatter: function (p) { return Number(p.value).toFixed(2) + '%'; } } }]
        });

        // 前十大
        var t10 = FUND.top10_q3.slice().sort(function (a, b) { return a.w - b.w; });
        chart('c-top10', {
          animation: false, textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'item', confine: true, formatter: function (p) { var d = t10[p.dataIndex]; return d.name + '（' + d.code + ' · ' + d.market + '）占净值 ' + Number(p.value).toFixed(2) + '%'; } }, TIPBASE),
          grid: { left: 4, right: 46, top: 8, bottom: 6, containLabel: true },
          xAxis: axVal({ splitLine: { show: false }, axisLabel: { show: false } }),
          yAxis: { type: 'category', data: t10.map(function (x) { return x.name; }), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 11, formatter: function (v, i) { var d = t10[i]; return d.name + ' ' + d.code; } } },
          series: [{ type: 'bar', data: t10.map(function (x) { return x.w; }), itemStyle: { color: C.navy }, barMaxWidth: 12, label: { show: true, position: 'right', fontSize: 10.5, color: C.ink2, formatter: function (p) { return Number(p.value).toFixed(2) + '%'; } } }]
        });
      }
    };
  }

  /* ============================================================
     9. 视图：规则说明
     ============================================================ */
  function viewRulesGeneric() {
    var R = D.rules || {};
    var mp = R.model_profile || {};
    var chM = ((GN.metrics || {})[KEY2CN_MAP[CHAMP] || 'G4_两段校准'] || (GN.metrics || {})['G5_标准化岭'] || {});
    var msR = metricSample(chM) || GN.sample || {};
    var factors = R.factors || [];
    var FD = { SMH: ['VanEck 半导体 ETF', '美股行业 ETF 行情', '半导体 / 算力链暴露（基金重仓方向）'], QQQ: ['纳斯达克 100 ETF', '美股指数行情', '美股科技成长风格'], EEM: ['iShares 新兴市场 ETF', '美股 ETF 行情', '新兴市场股票总体暴露'], SPY: ['标普 500 ETF', '美股指数行情', '美股大盘风格'], CN: ['中证/沪深 300 等 A 股宽基', 'A 股指数行情', '境内股票仓位'], HSI: ['恒生指数', '港股指数行情', '港股大盘暴露'], HSTECH: ['恒生科技指数', '港股指数行情', '港股科技成长'], NDX: ['纳斯达克 100', '美股指数行情', '美股科技成长'], SOX: ['费城半导体指数', '美股指数行情', '半导体链暴露'] };
    var factorRows = factors.map(function (k) {
      var d = FD[k] || [k, '公开市场行情', '模型因子（详见模型档案）'];
      return '<tr><td class="l t">' + d[0] + '</td><td class="l"><code class="inline">' + k + '</code></td><td class="l t">' + d[1] + '</td><td class="l t">' + d[2] + '</td></tr>';
    }).join('');
    var rtq = (D.rt && D.rt.today_live) || {};
    var byM = rtq.by_market || {};
    var mrows = Object.keys(byM).map(function (k) {
      var m = byM[k] || {};
      return '<tr><td class="l">' + k + '</td><td>' + fn(m.weight_pct, 2) + '%</td><td>' + (m.is_active ? '交易中' : '休市（贡献记 0）') + '</td><td>' + fn(m.day_pct, 3) + '%</td><td>' + fn(m.core_contrib_pct, 3) + '%</td></tr>';
    }).join('') || '<tr><td colspan="5" class="l t">暂无实时快照</td></tr>';

    var fr = M.freshness || {};
    var domRows = (fr.domains || []).map(function (d) {
      return '<tr><td class="l">' + d.market + '</td><td>' + (d.status || '—') + '</td><td>' + fn(d.proxy_only_weight_pct, 2) + '%</td><td>' + fn(d.missing_weight_pct, 2) + '%</td><td class="l t sm">' + (d.note || '') + '</td></tr>';
    }).join('');
    var srcRows = (fr.sources || []).map(function (s) {
      return '<tr><td class="l">' + s.key + '</td><td>' + (s.date || '—') + '</td><td>' + (s.status || '—') + (has(s.lag_trading_days) ? ' · 滞后 ' + s.lag_trading_days + ' 交易日' : '') + '</td><td class="l t sm">' + (s.note || '') + '</td></tr>';
    }).join('');
    var discRows = (D.disclosure || []).slice().reverse().slice(0, 10).map(function (e) {
      return '<tr><td class="l t sm">' + (e.event_id || '') + '</td><td>' + (e.event_type || '') + '</td><td>' + (e.report_date || '') + '</td><td>' + (e.pub_date || '') + '</td><td><b>' + (e.effective_date || '') + '</b></td><td class="l t sm">' + (e.note || '') + '</td></tr>';
    }).join('');

    var flow = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>每日流水线</h3><span class="meta">所有步骤可由脚本重复执行</span></div>'
      + '  <div class="flow">'
      + '    <div class="flow-row"><span class="flow-tag">输入</span><span class="node">' + factors.length + ' 个因子（' + factors.join(' · ') + '）</span><span class="node">官方净值（T 日）</span><span class="node">定期报告持仓</span><span class="node">汇率中间价</span></div>'
      + '    <div class="flow-arrow">↓</div>'
      + '    <div class="flow-row"><div class="node"><b>M1</b>合同基准代理复刻</div><div class="node"><b>M2</b>前十大穿透 + 残差</div><div class="node"><b>M3</b>纯因子</div><div class="node"><b>M4</b>因子+信号</div><div class="node"><b>M5</b>在线集成</div></div>'
      + '    <div class="flow-arrow">↓</div>'
      + '    <div class="flow-row"><div class="node"><b>G3</b>全持仓核心（快照 + 漂移 + 扣费）</div><div class="node" style="border-color:var(--green)"><b>' + championShort() + '</b>当前主推（W=' + (mp.W || mp.window || 20) + '、LAG=' + (mp.LAG || mp.lag || 2) + '）</div>'
      + (CHAMP === 'G4' ? '<div class="node"><b>G4</b>两段式滚动校准</div>' : (R.g4_role === 'reference' ? '<div class="node"><b>G4</b>两段式滚动校准 · reference（增益未确立）</div>' : '<div class="node"><b>G4</b>两段式滚动校准 · 对照</div>'))
      + '<div class="node"><b>G5</b>标准化岭</div><div class="node"><b>G6</b>在线专家集成 · challenger</div><div class="node"><b>G7</b>conformal 80% / 95% 区间</div></div>'
      + '    <div class="flow-loop">官方净值披露 → 偏差 e = 预测 − 实际 → 回写台账 / 复核记忆；冻结参数在 lockbox 期内不改 ↺</div>'
      + '  </div>'
      + '</section>'
      + foldSec('主推模型与关键公式', '依据当前基金已建模模块展示', '<div class="g g-2">'
        + '<div class="fig"><div class="fig-h"><span class="cap">M1 合同基准代理复刻</span><span class="note">按合同基准权重 + 扣费</span></div><div class="formula">ŷ<sup>M1</sup> = Σ w<sub>k</sub> · r<sub>k,CNY</sub> − 费率 × 间隔自然日 / 365<small>基准与权重：' + ((R.benchmark || {}).formula || (FUND.profile && FUND.profile.benchmark && FUND.profile.benchmark.formula) || '—') + '。代理指数按公开行情复刻，非官方净值。</small></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">M2 持仓穿透</span><span class="note">定期报告快照 T，公告后生效</span></div><div class="formula">w<sub>i,t</sub> = w<sub>i,T</sub> × rel<sub>i,t−1</sub> ⁄ (NAV<sub>t−1</sub> / NAV<sub>T</sub>)<br>残差 = 股票仓位 − Σ w<sub>i,t</sub><small>rel 为前复权股价 × 汇率相对报告日的累计涨幅；前十大或全持仓权重按披露值使用，缺失本地行情的持仓使用代理并单列代理权重。</small></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">G4 两段式滚动校准</span><span class="note">W=' + (mp.W || mp.window || 20) + ' · LAG=' + (mp.LAG || mp.lag || 2) + '</span></div><div class="formula">S<sub>t</sub> = 核心预测（G3 / 因子）<br>ŷ<sub>t</sub><sup>G4</sup> = α<sub>t</sub> + β<sub>t</sub> · S<sub>t</sub> + γ<sub>t</sub> · r<sub>base,t</sub><br>[α<sub>t</sub>, β<sub>t</sub>, γ<sub>t</sub>] 用 [t−W−LAG, t−LAG] 拟合<small>只使用预测时可得的滞后样本，滚动窗口 W=' + (mp.W || mp.window || 20) + '、标签滞后 LAG=' + (mp.LAG || mp.lag || 2) + '；系数每日冻结随快照留存。</small></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">G5 标准化岭 / 区间</span><span class="note">正约束 · α=' + (mp.g5_alpha || 5) + '</span></div><div class="formula">ŷ<sub>t</sub><sup>G5</sup> = Σ β<sub>k</sub> z<sub>k,t</sub>，min ‖y − Zβ‖² + α‖β‖²，s.t. β ≥ 0<br>区间：[ŷ + q<sub>80%</sub>, ŷ + q<sub>95%</sub>] 由验证期残差分布给出<small>用于提供对照与不确定区间；M3 / M4 / M5 / G6 已纳入同评价期对照，G6 为 challenger，不改变主推。</small></div></div>'
        + '</div>', false)
      + foldSec('无前视纪律', '回测可信的前提', '<ul class="bullets">'
        + '<li><b>预测与训练分离</b>：t 日参数只用到 t−1 及之前的样本；G4 用 [t−W−LAG, t−LAG]，LAG=' + (mp.LAG || mp.lag || 2) + '。</li>'
        + '<li><b>报告滞后生效</b>：持仓快照只在公告日 pub_date 之后生效，公告前沿用旧快照。</li>'
        + '<li><b>全量验证期固定</b>：评价期自 ' + (msR.start || '2024-01-01') + ' 起固定，不因新增数据回改。</li>'
        + '<li><b>lockbox 冻结</b>：2027 lockbox 起始 ' + (R.lockbox_start || (mp.lockbox_start || '—')) + '，期内不改参数、不改主推。</li>'
        + '</ul>', false);

    var tabData = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>因子口径与数据来源</h3><span class="meta">全部为公开行情，按 D 日收盘 / 中间价</span></div>'
      + '  <div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep tbl-wide"><thead><tr><th class="l">因子</th><th class="l">字段</th><th class="l">数据来源</th><th class="l">用途</th></tr></thead><tbody>' + (factorRows || '<tr><td colspan="4" class="l t">暂无</td></tr>') + '</tbody></table></div>'
      + '  <div class="tbl-foot">非因子输入：基金官方净值（对账与训练标签 y）、定期报告持仓（M2 / G3）、人民币汇率中间价（资产折算）。</div></div>'
      + '<div class="tbl-wrap mt"><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">市场</th><th>持仓权重（实时快照）</th><th>当前状态</th><th>市场当日涨跌</th><th>核心贡献</th></tr></thead><tbody>' + mrows + '</tbody></table></div>'
      + '<div class="tbl-foot">' + (R.proxy_rule || '') + '</div></div>'
      + foldSec('实时质量与数据新鲜度', 'gate ' + (fr.gate || '—') + ' · 快照 ' + String(D.meta && (D.meta.generated_at || D.meta.snapshot) || '').slice(0, 16).replace('T', ' '), '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">数据源</th><th>日期</th><th>状态</th><th class="l">说明</th></tr></thead><tbody>' + (srcRows || '<tr><td colspan="4" class="l t">暂无</td></tr>') + '</tbody></table></div></div>'
        + (domRows ? '<div class="tbl-wrap mt"><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">维度</th><th>状态</th><th>代理占净值</th><th>缺失占净值</th><th class="l">说明</th></tr></thead><tbody>' + domRows + '</tbody></table></div></div>' : ''), false)
      + foldSec('披露事件与生效日', '最近 10 条 · 来源：公告与定期报告', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th>事件</th><th>类型</th><th>报告期末</th><th>公告日</th><th>模型生效日</th><th class="l">说明</th></tr></thead><tbody>' + (discRows || '<tr><td colspan="6" class="l t">暂无</td></tr>') + '</tbody></table></div>'
        + '<div class="tbl-foot">生效日 = 公告日后首个净值日；季报只给前十大，中报 / 年报含完整持仓明细。</div></div>', false);

    var cons = [
      ['估值取估值日收盘价', '因子、个股收益率一律用 D 日收盘 ÷ 前一交易日收盘，无交易取最近交易日'],
      ['汇率取估值日中间价', '用 SAFE 人民币兑美元、港元等中间价逐日折算'],
      ['管理费 + 托管费每日计提', fn((R.fee_annual || 0) * 100, 2) + '%/年 × 自然日间隔 / 365 逐日扣减（A 类口径，未计申赎费）'],
      ['报告披露时滞 ≤ 15 个工作日', '持仓只能使用 pub_date 之后生效的定期报告快照，公告日之前继续用旧快照'],
      ['净值 4 位小数；差错阈值 0.25% / 0.5%', championLabel() + ' 全量验证期 MAE ' + fn(chM.mae, 3) + 'pp（n=' + (msR.n || '—') + '）：仅作估算与异常提示，不能用于正式估值核算'],
      ['侧袋 / 摆动定价机制', '一旦触发，作为事件写入知识库并暂停模型比较，转人工复核']
    ].map(function (r) { return '<tr><td class="l t">' + r[0] + '</td><td class="l t">' + r[1] + '</td></tr>'; }).join('');
    var rulesRows = [
      ['证监会公告〔2017〕13 号 《关于证券投资基金估值业务的指导意见》', '2017-09-05', '公允价值估值、估值委员会、托管人复核；估值技术与假设在半年报 / 年报披露'],
      ['中基协《证券投资基金投资流通受限股票估值指引（试行）》', '2017-09-04', '流通受限股票采用 AAP 模型；本基金按实际持仓判断是否触发'],
      ['中基协《基金中基金估值业务指引（试行）》', '2017-05-04', 'FOF 所投基金估值原则；是否适用按实际持仓判断'],
      ['证监会令第 158 号《公开募集证券投资基金信息披露管理办法》', '2019', '基金净值、定期报告披露的基本规则（季报 / 中报 / 年报的编制与时限）'],
      ['证监会公告〔2026〕5 号 定期报告格式准则第 2 号', '2026-05-01 施行', '季度报告 15 个工作日内；中期报告 2 个月内；年度报告 3 个月内'],
      ['中基协《公开募集证券投资基金侧袋机制指引（试行）》', '2020-08-01 施行', '特定资产估值重大不确定或流动性问题时启用侧袋，主袋 / 侧袋分别估值核算']
    ].map(function (r) { return '<tr><td class="l t">' + r[0] + '</td><td>' + r[1] + '</td><td class="l t sm">' + r[2] + '</td></tr>'; }).join('');
    var tabGov = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>规则导出的模型约束</h3><span class="meta">规则分册</span></div>'
      + '  <div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">规则</th><th class="l">落到模型上的约束</th></tr></thead><tbody>' + cons + '</tbody></table></div></div>'
      + '</section>'
      + foldSec('监管规则清单', '证监会公告 · 中基协指引', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">规则</th><th>发布 / 施行</th><th class="l">与本项目相关的要点</th></tr></thead><tbody>' + rulesRows + '</tbody></table></div>'
        + '<div class="tbl-foot">本基金为 QDII 基金，持仓按定期报告披露的市场及活跃市场报价估值；具体持仓结构见「基金档案」。</div></div>', false)
      + foldSec('局限与风险', '必须同时读的一页', '<ul class="bullets">'
        + '<li><b>极端行情幅度偏差</b>：' + championLabel() + ' 全量验证期 MAE ' + fn(chM.mae, 2) + 'pp、最大单日绝对偏差 ' + fn(chM.max_abs, 2) + 'pp，线性因子结构对极端单日行情外推不足。</li>'
        + '<li><b>结构漂移</b>：季报公布前 M2 / G3 只能沿用旧持仓快照 + 净值漂移；定期报告披露频率与解析质量影响模型。</li>'
        + '<li><b>披露时滞</b>：持仓信息最多滞后一个季度，季报仅前十大。</li>'
        + '<li><b>代理行情</b>：本地行情缺失的市场使用代理 ETF / 指数，代理误差单列在实时质量指标中。</li>'
        + '<li><b>G7 条件覆盖试验</b>：' + (function () {
          var c = GN.gov && GN.gov.g7 && GN.gov.g7.conditional;
          if (!c) return '暂无试验记录；当前沿用生产 G7 边际区间。';
          var e = c.experiment || {};
          return (c.label || '不采用条件覆盖') + '（' + (e.status === 'completed' ? '已完成' : (e.status || '—')) + ' · 第 ' + (e.rounds || 1) + ' 轮有限网格 ' + (e.grid_size || '—') + ' 组 · overall=' + (c.overall ? 'true' : 'false') + '）。';
        })() + '</li>'
        + (M && M.model_health && M.model_health.status ? '<li><b>主推健康度</b>：' + (function () {
          var h = M.model_health, cur = h.current || {};
          return '当前 <a class="inline-link" href="' + hrefFor('adjust') + '?section=health">' + h.status_label + '（' + (h.champion || '—') + (cur.champion_rank ? ' 排名 ' + cur.champion_rank + '/' + (cur.n_candidates || '—') : '') + '）→ 查看详细健康度与候选切换</a>' + '；自动切换关闭，不改变冻结主推与 lockbox。';
        })() + '</li>' : '')
        + '<li><b>用途边界</b>：输出为净值涨跌幅的统计估算，不是官方净值，不能用于估值核算、申赎定价或投资建议。</li>'
        + '</ul>', false);

    var srcList = ((FUND.profile || {}).sources || []).map(function (x) { return typeof x === 'string' ? x : (x.url || ''); }).filter(Boolean).slice(0, 8);
    var chgRows = [
      ['「实时估值」今日口径', '按目标净值日结算口径，使用当日可得行情；A/H 股休市贡献严格记 0，美股延长时段按实时行情计入', '与 012920 共享同一实时引擎与展示口径'],
      ['代理 / 缺失指标', '质量字段统一按占净值口径：positions_weight_pct、proxy_weight_nav_pct、missing_weight_nav_pct、closed_zero_weight_nav_pct', '避免「占持仓」与「占净值」混用导致质量失真'],
      ['模型覆盖', 'M3 纯因子、M4 因子+信号、M5 在线集成、G6 在线专家集成均已建模并纳入统一评价期', 'G6 为 challenger、G7 提供区间；不改变各基金独立冻结主推'],
      ['主推模型', '各基金独立冻结主推：012920=G4，539002=M2，002891=G4；首页、总览、实时、调整、规则全部动态读取', '不再写死 G4'],
      ['lockbox', '新基金 lockbox 起始 ' + (R.lockbox_start || '—') + '，冻结参数（' + (mp.champion || CHAMP) + ' / W=' + (mp.W || 20) + ' / LAG=' + (mp.LAG || 2) + '）；012920 lockbox 不动', '保证验证期与参数稳定性']
    ].map(function (r) { return '<tr><td class="l t">' + r[0] + '</td><td class="l t">' + r[1] + '</td><td class="l t sm">' + r[2] + '</td></tr>'; }).join('');
    var tabRun = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>更新与复现</h3><span class="meta">Python 3.12 · pandas / numpy / scipy</span></div>'
      + '  <div class="fig"><div class="note">每个交易日收盘后执行 <code class="inline">run_multifund_daily.py</code>；实时快照由 <code class="inline">refresh_all_realtime.py --once</code> 统一刷新（012920 + 全部 active 基金）；本页数据由 <code class="inline">console_adapter</code> 从同一批文件导出，不手工填数。</div>'
      + '  <pre class="cmd"><span class="c"># 每个交易日收盘后重建全链路（全部基金）</span>\npython3 src/run_multifund_daily.py\n<span class="c"># 只跑当前基金站点（改页面后）</span>\npython3 src/build_site.py\n<span class="c"># 重跑全部基金实时快照</span>\npython3 src/refresh_all_realtime.py --once</pre></div>'
      + '</section>'
      + foldSec('方法与数据来源', '基金合同 · 定期报告 · 公开行情', '<ul class="bullets">' + (srcList.map(function (s) { return '<li>' + s + '</li>'; }).join('') || '<li>基金合同、定期报告、公开行情与基金公司官网。</li>') + '</ul>', false)
      + foldSec('统一口径说明', '新基金与 012920 统一口径', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">项目</th><th class="l">当前口径</th><th class="l">说明</th></tr></thead><tbody>' + chgRows + '</tbody></table></div></div>', false);

    var html = tabSet('rules-tabs', [
      { label: '流程与公式', html: flow },
      { label: '因子与数据', html: tabData },
      { label: '监管约束', html: tabGov },
      { label: '更新复现', html: tabRun }
    ]);
    return { html: html, mount: function () { /* 无图表 */ } };
  }

  function viewRules() {
    if (!IS_LEGACY) return viewRulesGeneric();
    var g4mR = (GN.metrics || {})['G4_两段校准'] || {};
    var g4W = null;
    (GN.dates || []).forEach(function (d, i) {
      var pp = GN.pred.g4[i], aa = GN.y[i];
      if (has(pp) && has(aa)) { var ee = pp - aa; if (!g4W || Math.abs(ee) > Math.abs(g4W.e)) g4W = { d: d, a: aa, p: pp, e: ee }; }
    });
    var discRows = (D.disclosure || []).slice().reverse().slice(0, 10).map(function (e) {
      return '<tr><td class="l">' + e.event_id + '</td><td>' + e.event_type + '</td><td>' + e.report_date + '</td><td>' + e.pub_date + '</td><td><b>' + e.effective_date + '</b></td><td class="l t sm">' + (e.note || '') + '</td></tr>';
    }).join('');
    var factorRows = [
      ['SOX 费城半导体指数', 'r_SOX', '美股指数行情', '半导体 / 算力链暴露（与 2026Q3 信息技术 73.95% 直接相关）'],
      ['纳斯达克 100', 'r_NDX', '美股指数行情', '美股科技成长风格'],
      ['恒生科技', 'r_HSTECH', '港股指数行情', '港股科技（港股通 3.85% 净值 + 港股仓位）'],
      ['中证 800', 'r_CSI800', 'A 股指数行情', '境内股票仓位（内地 22.29%）'],
      ['创业板指', 'r_CYB', 'A 股指数行情', '境内成长风格'],
      ['美元兑人民币中间价', 'fx_usd', '国家外汇管理局', '美元资产折算损益'],
      ['港元兑人民币中间价', 'fx_hkd', '国家外汇管理局', '港元资产折算损益'],
      ['中债（债券）', 'r_CBOND', '中债-新综合财富（总值）指数（代理）', '基准中的 15% 债券；M2 残差代理时也用到']
    ].map(function (r) {
      return '<tr><td class="l t">' + r[0] + '</td><td class="l"><code class="inline">' + r[1] + '</code></td><td class="l t">' + r[2] + '</td><td class="l t">' + r[3] + '</td></tr>';
    }).join('');

    var ruleRows = [
      ['证监会公告〔2017〕13 号 《关于证券投资基金估值业务的指导意见》', '2017-09-05', '基金管理人应建立估值委员会；按公允价值估值，划分公允价值层次；估值技术、假设与输入在半年报 / 年报披露；托管人复核'],
      ['中基协《证券投资基金投资流通受限股票估值指引（试行）》', '2017-09-04', '流通受限股票采用 AAP 模型 FV = S × (1 − LoMD)；本基金 2026Q3 未持有流通受限股，不直接触发'],
      ['中基协《基金中基金估值业务指引（试行）》', '2017-05-04', 'FOF 所投基金估值原则；本基金 2026Q3 持有基金投资 1.68% 净值'],
      ['证监会令第 158 号《公开募集证券投资基金信息披露管理办法》', '2019', '基金净值、定期报告披露的基本规则（季报 / 中报 / 年报的编制与时限）'],
      ['证监会公告〔2026〕5 号 定期报告格式准则第 2 号', '2026-05-01 施行', '季度报告：季度结束之日起 15 个工作日内；中期报告 2 个月内；年度报告 3 个月内'],
      ['中基协《公开募集证券投资基金侧袋机制指引（试行）》', '2020-08-01 施行', '特定资产估值重大不确定或流动性问题时启用侧袋，主袋 / 侧袋分别估值核算'],
      ['中基协 基金估值业务规则目录', '持续更新', '信用衍生品（2019-01-18）、转融通（2019-06-21）、衍生品估值报告内容与格式（2026-06-16）等指引']
    ].map(function (r) {
      return '<tr><td class="l t">' + r[0] + '</td><td>' + r[1] + '</td><td class="l t sm">' + r[2] + '</td></tr>';
    }).join('');

    var constraintRows = [
      ['估值取估值日收盘价', '因子、个股收益率一律用 D 日收盘 ÷ 前一交易日收盘，无交易取最近交易日'],
      ['汇率取估值日中间价', '用 SAFE 人民币兑美元、港元中间价（USDCNY、HKDCNY）逐日折算'],
      ['管理费 + 托管费每日计提', '1.40%/年 × 自然日间隔 / 365 逐日扣减（A 类口径，未计申赎费）'],
      ['季报按季披露、时滞 ≤ 15 个工作日', '持仓只能使用 pub_date 之后生效的季报快照，公告日之前继续用旧快照'],
      ['净值 4 位小数；差错阈值 0.25% / 0.5%', 'G4 公共样本 MAE ' + fn(g4mR.mae, 3) + 'pp（n=' + (GN.sample ? GN.sample.n : '—') + '）：仅作估算与异常提示，不能用于正式估值核算'],
      ['侧袋 / 摆动定价机制', '一旦触发，作为事件写入知识库并暂停模型比较，转人工复核']
    ].map(function (r) {
      return '<tr><td class="l t">' + r[0] + '</td><td class="l t">' + r[1] + '</td></tr>';
    }).join('');

    var r6 = GN.r6 || {}, fr = M.freshness || {};
    var proxyTot = (fr.domains || []).reduce(function (s, d) { return s + (d.proxy_only_weight_pct || 0); }, 0);
    var dom = (fr.domains || []).map(function (d) {
      return '<tr><td class="l">' + d.market + '</td><td>' + (d.has_local_price ? '有' : '无（代理）') + '</td><td>' + (d.n_series || 0) + '</td><td>' + (d.last_successful_market_date || '—') + '</td><td>' + fn(d.latest_holding_weight_pct, 2) + '%</td><td>' + fn(d.proxy_only_weight_pct, 2) + '%</td><td>' + d.status + '</td></tr>';
    }).join('');
    var pm = ((r6.price || {}).proxy_map || []).map(function (x) {
      return '<tr><td class="l">' + x.proxy_key + '</td><td class="l">' + x.proxy_target + '</td><td>' + fn(x.weight_pct_nav, 2) + '%</td><td>' + (x.weight_date || '') + '</td></tr>';
    }).join('');
    var pr = r6.price || {};
    var r6Block = foldSec('数据分级、代理占比与行情治理', '快照 ' + (fr.snapshot_id || '—') + ' · gate ' + (fr.gate || '—'), gateBanner()
      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">市场</th><th>本地行情</th><th>序列数</th><th>最新行情日</th><th>最新权重</th><th>代理权重</th><th>状态</th></tr></thead><tbody>' + dom + '</tbody></table></div>'
      + '  <div class="tbl-foot">本地行情缺失的市场按代理权重单列；JP / TW / DE 全部走代理（合计 ' + fn(proxyTot, 2) + '% 权重），不伪装成实时本地行情。</div></div>'
      + '<div class="g g-2 mt">'
      + '  <div class="fig"><div class="fig-h"><span class="cap">无本地行情代理映射（8 只）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">标的</th><th class="l">代理</th><th>占净值</th><th>日期</th></tr></thead><tbody>' + pm + '</tbody></table></div></div>'
      + '  <div class="fig"><div class="fig-h"><span class="cap">主数据与行情治理摘要</span></div><ul class="bullets">'
      + '    <li><b>证券主数据</b>：' + ((r6.security_master || {}).n || '—') + ' 条，市场分布 ' + Object.keys((r6.security_master || {}).by_market || {}).map(function (k) { return k + ' ' + r6.security_master.by_market[k]; }).join(' / ') + '；无 UNKNOWN，285A 校正为 JP/TSE/JPY。</li>'
      + '    <li><b>拆股还原</b>：' + (pr.splits_n || 0) + ' 次（仅美股整数倍拆股还原）；拆股后仍 |收益|&gt;40% 的未解释异常 ' + (pr.anomalies_n || 0) + ' 条，单列 csv。</li>'
      + '    <li><b>行情新鲜度</b>：' + (pr.freshness_n || 0) + ' 条序列，ok ' + (pr.freshness_ok || 0) + ' 条；覆盖 ' + (pr.calendar_start || '—') + ' → ' + (pr.calendar_end || '—') + '。</li>'
      + '    <li><b>待确认 / 客观阻塞</b>：' + ((r6.pending || []).map(function (x) { return x.item; }).join('；') || '无') + '。</li>'
      + '  </ul></div>'
      + '</div>', false);

    var tabFlow = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>每日流水线</h3><span class="meta">所有步骤可由脚本重复执行</span></div>'
      + '  <div class="flow">'
      + '    <div class="flow-row"><span class="flow-tag">输入</span><span class="node">8 个因子（SOX · NDX · 恒生科技 · 中证 800 · 创业板指 · USD · HKD · 中债）</span><span class="node">官方净值（T 日）</span><span class="node">季报前十大</span><span class="node">汇率中间价</span></div>'
      + '    <div class="flow-arrow">↓</div>'
      + '    <div class="flow-row"><div class="node"><b>M1</b>合同基准代理复刻</div><div class="node"><b>M2</b>持仓穿透</div><div class="node"><b>M3</b>纯因子 · 8 因子 NNLS</div><div class="node"><b>M4</b>因子 + 持仓信号 · 30/60/120 日</div></div>'
      + '    <div class="flow-arrow">↓</div>'
      + '    <div class="flow-row"><div class="node m5"><b>M5</b>在线集成：M2 与 M4 三窗口 4 专家，逆 EWMA 误差加权（基线对照）</div></div>'
      + '    <div class="flow-arrow">↓</div>'
      + '    <div class="flow-row"><div class="node"><b>G3</b>全持仓核心（季报 / 中报重建 + 漂移）</div><div class="node" style="border-color:var(--green)"><b>G4</b>两段校准 · 主推（W=20、LAG=2）</div><div class="node"><b>G5</b>标准化岭（对照）</div><div class="node"><b>G7</b>conformal 80% / 95% 区间 + 置信</div></div>'
      + '    <div class="flow-loop">每日 20:00 官方净值披露 → 偏差 e = 预测 − 实际 → 回写台账 / 进入记忆 / 刷新滚动 β（次日预测前生效）↺</div>'
      + '  </div>'
      + '</section>'
      + foldSec('关键公式', 'M1 / M2 / M3 / M4 / M5 定义', '<div class="g g-2">'
        + '<div class="fig"><div class="fig-h"><span class="cap">M1 合同基准代理复刻</span><span class="note">扣费后</span></div><div class="formula">旧（&lt; 2026-06-01）：0.65·r<sub>CSI800</sub> + 0.20·r<sub>ACWI,CNY</sub> + 0.15·r<sub>CBOND</sub><br>新（≥ 2026-06-01）：0.30·r<sub>ACWI,CNY</sub> + 0.25·r<sub>HSI,CNY</sub> + 0.30·r<sub>CSI800</sub> + 0.15·r<sub>CBOND</sub><br>− 1.40% × 间隔自然日 / 365<small>旧基准「标普全球 1200」以 MSCI ACWI（人民币折算）代理；「中证港股通综合(人民币)」以恒生指数（人民币折算）代理；「中债-总全价」以中债-新综合财富（总值）代理。</small></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">M2 持仓穿透</span><span class="note">季报快照 T，公告后生效</span></div><div class="formula">w<sub>i,t</sub> = w<sub>i,T</sub> × rel<sub>i,t−1</sub> ⁄ (NAV<sub>t−1</sub> / NAV<sub>T</sub>)<br>残差 = 88.32%（股票仓位）− Σ w<sub>i,t</sub><br>残差收益 = (r<sub>基准</sub> − 0.15·r<sub>CBOND</sub>) ⁄ 0.85<small>rel 为前复权股价 × 汇率相对季报日的累计涨幅；前十大权重合计超过股票仓位时按比例缩放；权重按 t−1 的漂移值用于 t 日预测。</small></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">M3 / M4 滚动回归</span><span class="note">[t−W, t−1] 窗口</span></div><div class="formula">ŷ<sub>t</sub> = α + Σ<sub>k</sub> β<sub>k</sub> x<sub>k,t</sub>（+ β<sub>s</sub>·signal<sub>t</sub>）<br>min ‖y − Xβ‖² + λ‖β‖²，s.t. β ≥ 0，λ = 0.003<small>M3：8 因子，W=60；M4：加 M2 持仓信号共 9 变量，W=30 / 60 / 120，主口径 60。非负约束 + 岭惩罚由 scipy.nnls 求解。</small></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">M5 在线集成</span><span class="note">逆误差加权 Hedge</span></div><div class="formula">MSE<sub>j,t</sub> = λ·MSE<sub>j,t−1</sub> + (1−λ)·e<sub>j,t−1</sub>²，λ = 2<sup>−1/10</sup><br>w<sub>j,t</sub> ∝ 1 ⁄ max(MSE<sub>j,t</sub>, 10<sup>−8</sup>)，下限 3% 后归一化<br>ŷ<sub>t</sub><sup>M5</sup> = Σ<sub>j∈{M2, W30, W60, W120}</sub> w<sub>j,t</sub> · ŷ<sub>j,t</sub><small>前 20 个交易日为预热期（等权）；权重每日随预测一并留存。</small></div></div>'
        + '</div>', false)
      + foldSec('无前视纪律', '回测可信的前提', '<ul class="bullets">'
        + '<li><b>预测与训练分离</b>：t 日的任何模型参数只用到 t−1 及之前的样本；M4 的 β<sub>i</sub> 用 [i−W, i−1] 拟合，M5 第 i 行权重由 1…i−1 日的误差计算。</li>'
        + '<li><b>季报滞后生效</b>：持仓快照只在公告日 pub_date 之后生效；2026Q3 报告 2026-10-27 公布，10-27 起才用 9-30 持仓。</li>'
        + '<li><b>基准切换按日生效</b>：2026-06-01 起改用新基准公式，之前用旧公式，不做任何回填修正。</li>'
        + '<li><b>开发期 / 选型期 / 汇报期分离</b>：2022-04 → 2023-12 只用于初始开发；选型窗口 2024-04-01 → 2025-12-31 已冻结；独立汇报窗口 2026-01-01 → 2026-12-30 与之无交集。模型逐日滚动拟合，汇报窗口含一次因子集选择，统一称 walk-forward，不称独立样本。</li>'
        + '</ul>', false);

    var tabData = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>因子口径与数据来源</h3><span class="meta">全部为公开行情，按 D 日收盘 / 中间价</span></div>'
      + '  <div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep tbl-wide">'
      + '    <thead><tr><th class="l">因子</th><th class="l">字段</th><th class="l">数据来源</th><th class="l">用途</th></tr></thead><tbody>' + factorRows + '</tbody></table></div>'
      + '    <div class="tbl-foot">另有两个「非因子」输入：基金官方净值（东方财富，用于对账与训练标签 y）与季报前十大持仓（定期报告，用于 M2）。</div></div>'
      + '</section>'
      + r6Block
      + foldSec('披露事件与生效日', '最近 10 条 · 来源：公告与定期报告', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep">'
        + '<thead><tr><th>事件</th><th>类型</th><th>报告期末</th><th>公告日</th><th>模型生效日</th><th class="l">说明</th></tr></thead><tbody>' + discRows + '</tbody></table></div>'
        + '<div class="tbl-foot">生效日 = 公告日后首个净值日；季报只给前十大，中报 / 年报含完整持仓明细，同一报告期末会先后出现两条事件。</div></div>', false);

    var tabGov = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>规则导出的模型约束</h3><span class="meta">规则分册</span></div>'
      + '  <div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">规则</th><th class="l">落到模型上的约束</th></tr></thead><tbody>' + constraintRows + '</tbody></table></div></div>'
      + '</section>'
      + foldSec('监管规则清单', '证监会公告 · 中基协指引', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">规则</th><th>发布 / 施行</th><th class="l">与本项目相关的要点</th></tr></thead><tbody>' + ruleRows + '</tbody></table></div>'
        + '<div class="tbl-foot">012920 为 QDII 混合型基金，2026Q3 末 88.32% 净值投资于美、港、日、台、内地上市股票与存托凭证，均为活跃市场报价品种，适用「第一层次：活跃市场报价」；不持有债券、ABS、金融衍生品。</div></div>', false)
      + foldSec('局限与风险', '必须同时读的一页', '<ul class="bullets">'
        + '<li><b>极端行情幅度偏差</b>：G4 公共样本最大单日绝对偏差 +' + fn(g4mR.max_abs, 2) + 'pp' + (g4W ? '（' + g4W.d + '，实际 ' + pct(g4W.a) + ' vs 预测 ' + pct(g4W.p) + '）' : '') + '。线性因子结构对 ±7% 的单日行情外推不足。</li>'
        + '<li><b>结构漂移</b>：2026-06-01 基准公式切换；2026Q3 组合明显调仓（信息技术 73.95%）。季报公布前 M2 只能沿用旧快照 + 净值漂移。</li>'
        + '<li><b>披露时滞</b>：季报按季披露（15 个工作日内），持仓信息最多滞后一个季度。</li>'
        + '<li><b>代理误差</b>：旧基准「标普全球 1200」以 MSCI ACWI 代理，新基准「中证港股通综合」以恒指代理，「中债-总全价」以中债-新综合财富代理。</li>'
        + '<li><b>用途边界</b>：输出为 T 日净值涨跌幅的统计估算，不是官方净值，不能用于估值核算、申赎定价或投资建议。</li>'
        + '</ul>', false);

    var tabRun = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>更新与复现</h3><span class="meta">Python 3.12 · pandas / numpy / scipy / akshare</span></div>'
      + '  <div class="fig"><div class="note">每个交易日收盘后执行 <code class="inline">run_daily.py</code>；本页数据由 <code class="inline">build_site_data.py</code> 从同一批文件导出，不手工填数。</div>'
      + '  <pre class="cmd"><span class="c"># 每个交易日收盘后重建全链路</span>\npython3 src/run_daily.py --force\n<span class="c"># 只重跑站点（改页面后）</span>\npython3 src/run_daily.py --only site\n<span class="c"># 单独检查官方净值状态</span>\npython3 src/nav_status.py</pre></div>'
      + '</section>'
      + foldSec('方法与数据来源', '基金合同 · 定期报告 · 公开行情', '<ul class="bullets">'
        + '<li>基金合同（2026-12-29 公告版）、2026 年第 3 季度报告、2025 年年度报告、易方达基金官网 012920 页面。</li>'
        + '<li>净值 / 阶段持仓 / 公告：东方财富（经 akshare）；指数：东方财富、新浪；中债：中债-新综合财富（总值）指数；汇率：国家外汇管理局人民币汇率中间价。</li>'
        + '<li>监管规则原文：证监会官网、基金业协会官网（详见规则分册逐条链接）。</li>'
        + '</ul>', false)
      + foldSec('口径纠偏记录', 'D1–D4 / E3 / W1 / W6 / W8', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep">'
        + '<thead><tr><th class="l">原口径</th><th class="l">更正为</th><th class="l">缘由</th></tr></thead><tbody>'
        + '<tr><td class="l t">「全样本回顾（含选型期）」</td><td class="l t">「历史滚动验证期」</td><td class="l t sm">开发期（2022-04 → 2023-12）参与过窗口 / 参数选择，不是独立样本。</td></tr>'
        + '<tr><td class="l t">te_ann ·「年化偏差率」</td><td class="l t">ann_err_vol ·「年化预测误差波动」= 误差标准差 × √243</td><td class="l t sm">该指标是预测误差的年度化波动，不是跟踪误差。</td></tr>'
        + '<tr><td class="l t">M1 业绩基准复刻</td><td class="l t">M1 合同基准代理复刻</td><td class="l t sm">以 ACWI / 恒指 / 中债新综合财富等代理指数复刻合同基准，并非官方净值或官方基准。</td></tr>'
        + '<tr><td class="l t">285A 按美股（US）处理</td><td class="l t">JP / TSE / JPY，无本地行情、不参与持仓穿透</td><td class="l t sm">KIOXIA 在东京证券交易所上市；此前规则误判为美股。</td></tr>'
        + '<tr><td class="l t">学习日志读取 model_panel 最后一行</td><td class="l t">预测台账按估值日精确回填，更正写入台账修订记录</td><td class="l t sm">避免把面板最新行误当成当日预测；重复 learn 幂等。</td></tr>'
        + '</tbody></table></div></div>', false);

    var html = tabSet('rules-tabs', [
      { label: '流程与公式', html: tabFlow },
      { label: '因子与数据', html: tabData },
      { label: '监管约束', html: tabGov },
      { label: '更新复现', html: tabRun }
    ]);

    return { html: html, mount: function () { /* 无图表 */ } };
  }
  /* ============================================================
     9B. 今日实时（V0.7.0 嵌入标签：静态快照兜底 + 本地服务可刷新）
     ============================================================ */
  var RT_MODE = location.protocol === 'file:' ? 'file' : (/(doubao\.link|feishu\.link)$/i.test(location.hostname || '') ? 'static' : 'http');
  var RT_STATIC = RT_MODE !== 'http';
  var RS = {
    data: null, autoOn: !RT_STATIC, busy: false, metric: 'g4',
    timer: null, apiOk: false, lastSync: null, msgTimer: null, allOpen: false
  };

  function rtPad(n) { return n < 10 ? '0' + n : String(n); }
  function rtEsc(s) { return String(s === null || s === undefined ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }
  function rtClock(iso, withDate) {
    if (!iso) return '—';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso).slice(0, 16).replace('T', ' ');
    var hm = rtPad(d.getHours()) + ':' + rtPad(d.getMinutes());
    return withDate ? rtPad(d.getMonth() + 1) + '-' + rtPad(d.getDate()) + ' ' + hm : hm;
  }
  function rtFull(iso) {
    if (!iso) return '—';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    return rtPad(d.getMonth() + 1) + '-' + rtPad(d.getDate()) + ' ' + rtPad(d.getHours()) + ':' + rtPad(d.getMinutes()) + ':' + rtPad(d.getSeconds());
  }
  function rtAnchorKind(k) {
    return ({
      official_prev: '官方', official_T: '官方当日',
      provisional_eod_chain: 'EOD 暂估', provisional_eod_bridge: 'EOD 暂估',
      official_lagged: '官方(滞后)', official_legacy: '旧版锚定',
      provisional: '盘中官方', stale_anchor: '陈旧锚定'
    }[k] || k || '—');
  }
  function rtNormalize(d) {
    if (!d) return { t: {}, p: {}, q: {}, sessions: {}, curve: { points: [] } };
    if (d.t && d.gen) return d;
    var qs = d.quote_summary || {};
    function tp(x) {
      if (!x) return {};
      return {
        key: x.key, code: x.code, name: x.name, market: x.market, effective_market: x.effective_market,
        w0_pct: x.w0_pct, w_pct: x.w_pct, ret_cny_pct: x.ret_cny_pct, today_ret_pct: x.today_ret_pct,
        local_ret_pct: x.local_ret_pct, fx_ret_pct: x.fx_ret_pct, contrib_pct: x.contrib_pct,
        quality: x.quality, proxy: x.proxy, market_status: x.market_status, fx_only: x.fx_only,
        closed_zero: x.closed_zero, price_basis: x.price_basis, quote_time: x.quote_time,
        quote_trade_date: x.quote_trade_date, cur: x.cur, country: x.country
      };
    }
    function blk(b, full) {
      if (!b) return {};
      var r = {
        vd: b.valuation_date, td: b.target_date, rd: b.ref_date, wd: b.window_days,
        calc: b.calc_basis, carry: b.carry_from, as_of: b.as_of, mode: b.mode,
        phase: b.phase, phl: b.phase_label, live: b.is_live, detail: b.phase_detail, active: b.active_markets,
        anchor: b.anchor, snap: b.snapshot, wc: b.weights_covered_pct, we: b.weights_effective_pct,
        g3: b.g3_pct, g4: b.g4_pct, g5: b.g5_pct, nav3: b.est_nav_g3, nav4: b.est_nav_g4, nav5: b.est_nav_g5,
        m2: b.m2_pct, main: has(b.main_pct) ? b.main_pct : (has(b.pred_main_pct) ? b.pred_main_pct : b.g4_pct),
        navMain: b.est_nav_main, champ: b.champion, champLabel: b.champion_label || b.champion_key,
        i80: b.interval_80, i95: b.interval_95, fxOnly: !!b.fx_only,
        fee: b.fee_pct, fe: b.fee_days, fr: b.factor_returns_pct, fd: b.factor_detail,
        coef: b.g4_coef, contrib: b.g4_contrib_pct, closure: b.g4_closure_pct,
        tw: b.train_window, fxm: b.fx_meta, comps: b.comps_pct, quality: b.quality, note: b.note, official: b.official,
        day: b.day_delta, bym: b.by_market, bridge: b.by_market_bridge, tm: b.target_meta
      };
      if (full) {
        r.top = (b.top_contrib || []).map(tp);
        r.pos = (b.positions || []).map(tp);
      }
      return r;
    }
    var c = d.curve_24h || {};
    var pts = (c.points || []).map(function (p) { return Array.isArray(p) ? p : [p.t, p.g3, p.g4, p.g5]; });
    return {
      gen: d.generated_at, champ: d.champion, champLabel: d.champion_label, champKey: d.champion_key,
      today: d.today, vd: d.valuation_date, td: d.target_date, rd: d.ref_date,
      phase: d.phase, phl: d.phase_label, live: d.is_live, detail: d.phase_detail, cal_stale: d.calendar_stale,
      is_off: d.is_official_nav_day, open_day: d.open_day, since: d.sessions_since_ref, active: d.active_markets,
      ext: !!d.us_ext_post,
      cal: d.calendar,
      sessions: { a: qs.a_session, hk: qs.hk_session, us: qs.us_session },
      q: { counts: qs.counts, fetched: qs.quotes_fetched_at, missing: qs.missing_keys || [], errors: qs.fetch_errors || [], fx: qs.fx },
      hkcal: d.hk_calendar,
      t: blk(d.today_live, true), p: blk(d.prev_close, false),
      curve: { from: c.from, to: c.to, points: pts, max_points: c.max_points, note: c.note }
    };
  }
  RS.data = rtNormalize(window.__RT__ || {});

  function rtKey(R) {
    if (!R) return '';
    var t = R.t || {}, o = t.official || {}, q = R.q || {}, qc = q.counts || {}, c = R.curve || {}, pts = c.points || [];
    var last = pts.length ? pts[pts.length - 1] : null;
    var dayG = t.day && t.day.g4_pct;
    return [R.phase, R.phl, R.live, R.td, t.calc, t.td, t.g3, t.g4, t.g5, t.nav4, t.we, o.status, o.nav,
      o.latest_official_nav, t.anchor && t.anchor.effective_nav, t.anchor && t.anchor.effective_nav_date,
      t.anchor && t.anchor.kind, dayG, pts.length, last ? last[0] + '|' + last[2] : '',
      qc.total, qc.ok, qc.missing, qc.stale, qc.proxy, qc.prev_close, (R.q && R.q.missing || []).join(',')].join('|');
  }
  function rtMsg(s) {
    var el = document.getElementById('rt-msg');
    if (!el) return;
    el.textContent = s || '';
    clearTimeout(RS.msgTimer);
    if (s) RS.msgTimer = setTimeout(function () { var e = document.getElementById('rt-msg'); if (e) e.textContent = ''; }, 3200);
  }
  function rtSyncText() {
    var el = document.getElementById('rt-sync');
    if (!el) return;
    var R = RS.data || {};
    if (RS.apiOk) {
      el.textContent = '已同步 ' + rtFull(RS.lastSync || R.gen) + ' · ' + (RS.autoOn ? '自动刷新 20s' : '自动刷新已暂停');
    } else if (RT_STATIC) {
      el.textContent = (RT_MODE === 'file' ? '离线快照 · ' : '静态快照 · ') + rtFull(R.gen || '');
    } else {
      el.textContent = '内嵌快照 · ' + rtFull(R.gen || '') + ' · 正在尝试连接实时接口';
    }
  }
  function rtSetAutoBtn() {
    var b = document.getElementById('rt-auto');
    if (!b) return;
    b.textContent = RS.autoOn ? '自动刷新 20s · 开' : '自动刷新 · 关';
    b.setAttribute('aria-pressed', RS.autoOn ? 'true' : 'false');
  }
  function rtSchedule() {
    clearTimeout(RS.timer);
    RS.timer = null;
    if (!RS.autoOn || RT_STATIC || route() !== 'today') return;
    RS.timer = setTimeout(function () {
      RS.timer = null;
      if (route() === 'today' && RS.autoOn) rtFetch(false);
    }, 20000);
  }
  function rtFetch(manual) {
    if (RT_STATIC) {
      if (manual) rtMsg(RT_MODE === 'file' ? '本地离线文件无法连接实时服务；请用本地 HTTP 服务打开' : '在线预览为静态快照，实时刷新需运行本地实时服务');
      return;
    }
    if (RS.busy) { if (manual) rtMsg('正在刷新，请稍候…'); return; }
    if (manual) { clearTimeout(RS.timer); RS.timer = null; rtMsg('正在刷新…'); }
    RS.busy = true;
    var btn = document.getElementById('rt-refresh');
    if (btn) { btn.disabled = true; btn.textContent = manual ? '刷新中…' : '刷新中'; }
    var req;
    if (manual) {
      req = fetch('api/refresh', { method: 'POST', cache: 'no-store' }).then(function (r) {
        if (r.ok) return r.json();
        if (r.status === 404 || r.status === 405) {
          return fetch('api/live_now', { cache: 'no-store' }).then(function (r2) {
            if (!r2.ok) throw new Error('HTTP ' + r2.status);
            return r2.json();
          });
        }
        throw new Error('HTTP ' + r.status);
      });
    } else {
      req = fetch('api/live_now', { cache: 'no-store' }).then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      });
    }
    req.then(function (d) {
      if (!(d && (d.today_live || (d.t && d.gen)))) throw new Error('invalid payload');
      var nd = rtNormalize(d);
      var changed = rtKey(nd) !== rtKey(RS.data);
      RS.apiOk = true;
      RS.lastSync = nd.gen || new Date().toISOString();
      if (changed) {
        RS.data = nd;
        if (route() === 'today') render(); else rtSyncText();
      } else {
        rtSyncText();
      }
      if (manual) rtMsg('已刷新 ' + rtClock(RS.lastSync, false));
    }).catch(function () {
      RS.apiOk = false;
      rtSyncText();
      if (manual) rtMsg('未连接实时服务，保留内嵌/上次快照');
    }).then(function () {
      RS.busy = false;
      var b = document.getElementById('rt-refresh');
      if (b) { b.disabled = false; b.textContent = '立即刷新'; }
      rtSchedule();
    });
  }

  function rtLadder(t) {
    var rows = [
      { k: 'g3', tag: 'G3', nm: '因子锚定', v: t.g3, bg: 'var(--violet)' },
      { k: 'g4', tag: 'G4', nm: '双锚 + 因子回归', v: t.g4, bg: 'var(--acc)' },
      { k: 'g5', tag: 'G5', nm: '正则化分层收缩', v: t.g5, bg: 'var(--cyan)' }
    ];
    var mx = 0;
    rows.forEach(function (r) { if (has(r.v)) mx = Math.max(mx, Math.abs(r.v)); });
    if (!mx) mx = 1;
    return rows.map(function (r) {
      var w = has(r.v) ? Math.min(50, Math.abs(r.v) / mx * 50) : 0;
      var left = has(r.v) && r.v >= 0 ? 50 : 50 - w;
      var col = has(r.v) && r.v >= 0 ? 'var(--up)' : 'var(--down)';
      return '<div class="lad' + (r.k === 'g4' ? ' focus' : '') + '">'
        + '<span class="tag" style="' + tagStyle(r.bg) + '">' + r.tag + '</span>'
        + '<span class="nm">' + r.nm + '</span>'
        + '<span class="tr"><span class="bar" style="left:' + left + '%;width:' + w + '%;background:' + col + '"></span></span>'
        + '<span class="v ' + cls(r.v) + '">' + pct(r.v) + '</span></div>';
    }).join('');
  }
  function rtKpi(l, v, s) {
    return '<div class="kpi"><div class="l">' + l + '</div><div class="v">' + v + '</div><div class="s">' + s + '</div></div>';
  }
  function rtEffMarket(x) {
    if (!x) return 'OTHER';
    if (x.effective_market) return x.effective_market;
    var k = String(x.key || ''), m = String(x.market || '').toUpperCase();
    if (k === 'IDX:399006' || k.indexOf('CN:') === 0 || m === 'CN' || m === 'CH' || m === 'A') return 'CN';
    if (k === 'IDX:HSI' || k === 'IDX:HSTECH' || k.indexOf('HK:') === 0 || m === 'HK') return 'HK';
    if (k.indexOf('US:') === 0 || m === 'US') return 'US';
    return 'OTHER';
  }
  function rtBym(t) {
    if (t.bym && (t.bym.US || t.bym.CN || t.bym.HK || t.bym.OTHER)) return t.bym;
    var acc = {};
    function slot(k) {
      if (!acc[k]) acc[k] = { status: 'traded', weight_pct: 0, cum_pct: 0, day_pct: 0, contrib_pct: 0, core_contrib_pct: 0, factor_contrib_pct: 0, _rw: 0 };
      return acc[k];
    }
    var list = (t.pos && t.pos.length) ? t.pos : (t.top || []);
    list.forEach(function (x) {
      var k = rtEffMarket(x), b = slot(k), w = Number(x.w0_pct) || 0, r = Number(x.ret_cny_pct);
      b.weight_pct += w;
      b.contrib_pct += Number(x.contrib_pct) || 0;
      if (has(r)) b._rw += w * r;
    });
    Object.keys(acc).forEach(function (k) {
      var b = acc[k];
      b.cum_pct = b.weight_pct > 0 ? b._rw / b.weight_pct : 0;
      b.day_pct = b.cum_pct;
      delete b._rw;
    });
    return acc;
  }
  function rtBymRows(t) {
    var by = rtBym(t), defs = [['US', '美国'], ['CN', 'A股'], ['HK', '港股'], ['OTHER', '其他']], out = [];
    defs.forEach(function (d) {
      var b = by[d[0]];
      if (!b) {
        if (d[0] !== 'OTHER') return;
        b = { status: 'closed_zero', weight_pct: 0, cum_pct: 0, day_pct: 0, contrib_pct: 0, core_contrib_pct: 0, factor_contrib_pct: 0 };
      }
      if (d[0] !== 'OTHER' && !(Number(b.weight_pct) > 0) && !has(b.contrib_pct)) return;
      out.push({ key: d[0], name: d[1], b: b });
    });
    return out;
  }
  function rtIsExtPostBasis(b) { return b === 'post' || b === 'pause' || b === 'extended_close'; }
  function rtBasisLabel(b) {
    if (b === 'pre') return '盘前';
    if (b === 'overnight') return '夜盘';
    // 盘后交易 / 20:00-21:00 清算间隔 / 盘后结束后的延长时段空窗，统一显示“盘后”
    if (b === 'post' || b === 'pause' || b === 'extended_close') return '盘后';
    return '';
  }
  function rtMktStatusLabel(st, key, b) {
    if (key === 'US' && b) {
      if (b.status === 'closed_zero' || b.closed_zero) return '休市';
      var bl = rtBasisLabel(b.price_basis);
      if (bl) return bl;
      if (b.ext_post) return '盘后';
    }
    return ({ live: '交易中', traded: '已收盘', closed_zero: '休市', missing: '缺失' }[st] || '—');
  }
  function rtMktStatusCls(st) {
    return st === 'live' ? 'live' : (st === 'closed_zero' ? 'zero' : (st === 'missing' ? 'warn' : 'mut'));
  }
  function rtPct3(v, closed) {
    if (!has(v)) return '—';
    if (closed && Math.abs(Number(v)) < 0.0005) return '0.000%';
    return pct(v, 3);
  }
  function rtMarketTable(t, R) {
    var rows = rtBymRows(t);
    if (!rows.length) return '<div class="note">暂无分市场贡献数据</div>';
    var cards = rows.filter(function (r) { return !(r.key === 'OTHER' && !(Number(r.b.weight_pct) > 0)); }).map(function (r) {
      var b = r.b, zero = b.status === 'closed_zero' || b.closed_zero;
      var st = rtEsc(rtMktStatusLabel(b.status, r.key, b));
      var stCls = st === '休市' ? '' : (st === '交易中' || st === '盘前' || st === '夜盘' || st === '盘后' ? 'live' : '');
      var closed = st === '休市';
      return '<div class="rt-mc' + (closed ? ' closed' : '') + '"><div class="rt-mc-h"><b>' + r.name + '</b>'
        + '<span class="rt-mc-w">权重 ' + fn(b.weight_pct, 2) + '%</span><span class="st ' + stCls + '">' + st + '</span></div>'
        + '<div class="rt-mc-rows">'
        + '<div><span>持仓权重</span><b>' + fn(b.weight_pct, 2) + '%</b></div>'
        + '<div><span>核心 β 贡献</span><b class="' + (zero ? 'flat' : cls(b.core_contrib_pct)) + '">' + (zero ? '—' : epp(b.core_contrib_pct, 3)) + '</b></div>'
        + '<div><span>因子修正</span><b class="' + (zero ? 'flat' : cls(b.factor_contrib_pct)) + '">' + (zero ? '—' : epp(b.factor_contrib_pct, 3)) + '</b></div>'
        + '<div><span>对主推贡献</span><b class="' + (zero ? 'flat' : cls(b.contrib_pct)) + '">' + (zero ? '—' : epp(b.contrib_pct, 3)) + '</b></div>'
        + '</div></div>';
    }).join('');
    return '<div class="rt-mkt-grid">' + cards + '</div>'
      + '<div class="note" style="margin:-4px 0 10px">贡献单位为百分点（pp）；休市市场不计入。' + (t.calc === 'closed_carry_prev_close' ? '当前全休沿用上日收盘。' : (R.ext ? '美股按最新延长时段价格相对参考日收盘计算。' : '')) + '</div>';
  }
  function rtStatusBar(R) {
    var s = R.sessions || {}, active = R.active || [], t = R.t || {}, a = t.anchor || {}, tm = t.tm || {};
    function item(name, txt, on) {
      return '<span class="rt-st"><i class="dot" style="background:' + (on ? 'var(--green-2)' : 'var(--ink-4)') + '"></i><b>' + name + '</b> ' + rtEsc(txt) + '</span>';
    }
    function mtext(name, obj, mk, on) {
      if (!obj) return on ? '交易中' : '休市';
      if (mk === 'CN') return obj.label ? String(obj.label).replace(/^A股/, '') : (on ? '交易中' : '休市');
      if (mk === 'HK') return obj.label ? String(obj.label).replace(/^港股/, '') : (on ? '交易中' : '休市');
      var txt = obj.short_label || obj.label || obj.session || (on ? '交易中' : '休市');
      txt = String(txt).replace(/（(\d{4})-(\d{2}-\d{2})交易日）/g, ' · 参考日$2');
      if (obj.is_early_close && obj.session_close) txt += ' · ' + String(obj.session_close).slice(0, 5) + ' 收';
      return txt;
    }
    var out = '';
    out += item('A股', mtext('A股', s.a, 'CN', active.indexOf('CN') >= 0), active.indexOf('CN') >= 0);
    out += item('港股', mtext('港股', s.hk, 'HK', active.indexOf('HK') >= 0), active.indexOf('HK') >= 0);
    out += item('美股', mtext('美股', s.us, 'US', active.indexOf('US') >= 0), active.indexOf('US') >= 0);
    var td = t.td || R.td || t.vd || R.vd || '';
    var diff = '';
    if (td && R.today && td > R.today) {
      var dx = new Date(td + 'T00:00:00'), dy = new Date(R.today + 'T00:00:00');
      var days = Math.round((dx.getTime() - dy.getTime()) / 86400000);
      if (days > 0) diff = '（距 ' + days + ' 天）';
    }
    out += '<span class="rt-st"><b>目标净值日</b> ' + rtEsc(String(td).slice(5)) + diff + '</span>';
    if (a.effective_nav_date) out += '<span class="rt-st"><b>锚定</b> ' + rtEsc(String(a.effective_nav_date).slice(5)) + ' ' + rtEsc(rtAnchorKind(a.kind)) + ' ' + fn(a.effective_nav, 4) + '</span>';
    if (t.calc === 'closed_carry_prev_close' && tm.anchor_kind && String(tm.anchor_kind).indexOf('provisional') === 0) {
      var ch = tm.anchor_chain || [], last = ch.length ? ch[ch.length - 1] : null;
      if (last && last.date) out += '<span class="rt-st"><b>目标锚定</b> ' + rtEsc(String(last.date).slice(5)) + ' EOD 暂估</span>';
    }
    return out;
  }
  function rtNarrative(R, t) {
    var td = t.td || R.td || t.vd || '', rd = t.rd || R.rd || '', today = R.today || '';
    if (t.calc === 'closed_carry_prev_close') {
      return '三地均休市，自 ' + String(rd).slice(5) + ' 起尚无新交易时段；沿用 ' + String(t.vd || '').slice(5) + ' 收盘估算，目标日开盘后切换。';
    }
    var by = rtBym(t), closedNames = [], parts = [];
    [['US', '美股'], ['CN', 'A股'], ['HK', '港股']].forEach(function (m) {
      var b = by[m[0]];
      if (b && (b.status === 'closed_zero' || b.closed_zero)) closedNames.push(m[1]);
    });
    if (closedNames.length) parts.push(closedNames.join('、') + '休市不计入');
    else if (t.live) parts.push('三地交易中');
    if (td && td !== today) parts.push('目标日 ' + String(td).slice(5) + ' · 自 ' + String(rd).slice(5) + ' 累计' + (t.wd ? '（' + t.wd + ' 个自然日）' : '') + '，非官方净值');
    else parts.push('目标日 ' + String(td).slice(5) + ' 估算，非官方净值');
    if (R.ext && t.calc === 'target_settlement') parts.push('美股盘后延长时段已计入');
    if (Number(t.wd) >= 5) parts.push('跨度较长，误差通常放大');
    return parts.join('；') + '。';
  }
  function rtHero(R) {
    var t = R.t || {}, a = t.anchor || {}, o = t.official || {};
    var td = t.td || R.td || t.vd || R.vd || '', rd = t.rd || R.rd || '';
    var carry = t.calc === 'closed_carry_prev_close';
    var extWait = !carry && R.ext && !t.live && td && td !== R.today;
    var dayWord = extWait ? '最新盘面' : '今日盘面';
    var mainVal = has(t.main) ? t.main : t.g4;
    var mainNav = has(t.navMain) ? t.navMain : t.nav4;
    var ck = (t.champ || CHAMP || 'G4').toUpperCase();
    var cShort = championShort();
    var cLabel = championLabel();
    var tag = '';
    if (carry) tag = '沿用 ' + String(t.vd || '').slice(5) + ' 收盘';
    else if (td && td !== R.today) tag = String(td).slice(5) + ' 目标日 · 自 ' + String(rd).slice(5) + ' 累计';
    else tag = String(td || R.today || '').slice(5) + ' 目标日';
    var dayLine;
    var dayVal = (t.day && has(t.day.main_pct)) ? t.day.main_pct : (t.day && has(t.day.g4_pct) ? t.day.g4_pct : null);
    if (carry) dayLine = '今日盘面 <b class="flat">—</b> <span class="rt-dim">三地休市，沿用上日收盘</span>';
    else if (has(dayVal)) dayLine = dayWord + ' <b class="' + cls(dayVal) + '">' + pct(dayVal) + '</b> <span class="rt-dim">' + (extWait ? '盘后，仅含已开市/延长时段市场' : '仅含当日开市市场') + '</span>';
    else dayLine = dayWord + ' <b class="' + cls(mainVal) + '">' + pct(mainVal) + '</b>';
    var offLine = '';
    if (o.status === 'backfilled' && has(o.nav)) offLine = '官方 ' + String(o.nav_date || '').slice(5) + ' 已披露 <b>' + fn(o.nav, 4) + '</b>';
    else if (o.status === 'pending') offLine = '官方 ' + String(o.nav_date || '').slice(5) + ' 待披露 · 最新 ' + fn(o.latest_official_nav, 4) + '（' + String(o.latest_official_date || '').slice(5) + '）';
    else if (a.official_nav_date) offLine = '官方最新 ' + String(a.official_nav_date).slice(5) + ' <b>' + fn(a.official_nav, 4) + '</b> · 目标日 ' + String(td).slice(5) + ' 待披露';
    else offLine = '官方 ' + String(o.nav_date || '').slice(5) + ' <b>' + fn(o.nav, 4) + '</b>';
    var rows = [];
    rows.push([cShort, '主推', mainVal, mainNav, true]);
    if (ck !== 'G3' && has(t.g3)) rows.push(['G3', '核心对照', t.g3, null, false]);
    if (ck !== 'G4' && has(t.g4)) rows.push(['G4', '两段校准对照', t.g4, null, false]);
    if (ck !== 'G5' && has(t.g5)) rows.push(['G5', '岭回归对照', t.g5, null, false]);
    if (ck !== 'M2' && has(t.m2)) rows.push(['M2', '持仓穿透对照', t.m2, null, false]);
    var rowsHtml = rows.map(function (r) {
      return '<div class="rt-model-row' + (r[4] ? ' on' : '') + '"><span class="name"><b>' + r[0] + '</b>' + r[1] + '</span><span class="val ' + cls(r[2]) + '">' + pct(r[2]) + (has(r[3]) ? ' · ' + fn(r[3], 4) : '') + '</span></div>';
    }).join('');
    var ivLine = '';
    if (t.i80 && t.i80.length === 2) ivLine = '<div class="rt-dayline"><span>80% 区间 <b>' + pct(t.i80[0]) + ' ~ ' + pct(t.i80[1]) + '</b></span>' + (t.i95 && t.i95.length === 2 ? '<span>95% 区间 ' + pct(t.i95[0]) + ' ~ ' + pct(t.i95[1]) + '</span>' : '') + '<span>主推模型：' + rtEsc(cLabel) + '</span></div>';
    return '<div class="rt-hero">'
      + '<div class="rt-hero-main">'
      + '  <div class="eyebrow">' + rtEsc(tag) + '</div>'
      + '  <div class="headline-row"><div class="headline ' + cls(mainVal) + '">' + pct(mainVal) + '</div>'
      + '    <div class="headline-sub"><b>' + fn(mainNav, 4) + '</b><span>' + cShort + ' 估算净值</span></div></div>'
      + '  <div class="rt-dayline">' + dayLine + '<span>' + offLine + '</span></div>'
      + ivLine
      + '  <div class="note" style="margin-top:9px">' + rtEsc(rtNarrative(R, t)) + '</div>'
      + '</div>'
      + '<div class="rt-hero-side"><div class="rt-model-rows">' + rowsHtml + '</div>'
      + '  <div class="note">更新 ' + rtFull(R.gen) + '</div>'
      + '</div>'
      + '</div>';
  }
  function rtRow(x) {
    var nm = (x.name && x.name !== 'nan') ? x.name : (x.code || x.key || '—');
    return {
      nm: nm, code: x.code || '', w: (has(x.w_pct) ? x.w_pct : x.w0_pct), r: (has(x.ret_cny_pct) ? x.ret_cny_pct : x.today_ret_pct), tr: (has(x.today_ret_pct) ? x.today_ret_pct : x.ret_cny_pct), lr: x.local_ret_pct, fx: x.fx_ret_pct, fxOnly: !!x.fx_only,
      c: (has(x.contrib_pct) ? x.contrib_pct : null), q: x.quality, proxy: x.proxy, raw: x
    };
  }
  function rtQ(q) { return ({ ok: '正常', proxy: '代理', prev_close: '昨收', stale: '陈旧', missing: '缺失', closed_zero: '休市' }[q] || q || '—'); }
  function rtPosState(x, t) {
    if (x && (x.closed_zero || x.market_status === 'closed_zero')) return 'closed_zero';
    if (x && (x.proxy || x.quality === 'proxy')) return 'proxy';
    if (x && x.quality === 'missing') return 'missing';
    if (x && x.quality === 'stale') return 'stale';
    var bl = rtBasisLabel(x && x.price_basis);
    if (bl === '盘前') return 'pre';
    if (bl === '夜盘') return 'overnight';
    if (bl === '盘后') return 'post';
    if (x && x.market_status === 'live') return 'live';
    if (x && x.market_status === 'traded') return 'traded';
    if (t && t.calc === 'closed_carry_prev_close') return 'close';
    var mk = rtEffMarket(x);
    if (t && t.live && (t.active || []).indexOf(mk) >= 0) return 'live';
    return 'close';
  }
  function rtPosStateLabel(s) { return ({ live: '盘中', pre: '盘前', overnight: '夜盘', post: '盘后', traded: '已收盘', close: '收盘', closed_zero: '休市', proxy: '代理', missing: '缺失', stale: '陈旧' }[s] || '—'); }
  function rtPosStateCls(s) { return ({ live: 'live', pre: 'live', overnight: 'live', post: 'live', closed_zero: 'zero', proxy: 'mut', missing: 'warn', stale: 'warn' }[s] || 'mut'); }
  function rtStateTag(s) { return '<span class="rt-tag ' + rtPosStateCls(s) + '">' + rtPosStateLabel(s) + '</span>'; }
  function rtTopTable(list, t) {
    if (!list.length) return '<div class="note">暂无持仓数据</div>';
    var sts = list.map(function (x) { return rtPosState(x, t); });
    var uniform = sts.every(function (v) { return v === sts[0]; });
    var uniformLbl = rtPosStateLabel(sts[0]);
    var anyFx = list.some(function (x) { return has(x.local_ret_pct) || has(x.fx_ret_pct); });
    return '<div class="tbl-scroll"><table class="tbl tbl-keep rt-pos-tbl"><thead><tr><th class="l">证券</th><th>权重</th>' + (anyFx ? '<th>本币</th><th>汇率</th>' : '') + '<th>含汇率</th><th>贡献</th>' + (uniform ? '' : '<th>状态</th>') + '</tr></thead><tbody>'
      + list.map(function (x, i) {
        var d = rtRow(x), st = sts[i], zero = st === 'closed_zero';
        var nm = (d.nm && d.nm !== '-' && d.nm !== 'nan') ? d.nm : (d.code || '—');
        var code = (nm === d.code) ? '' : (d.code || '');
        var fxOnly = (has(d.fx) && Math.abs(Number(d.fx)) > 1e-9 && (d.lr === null || d.lr === undefined || Math.abs(Number(d.lr)) < 1e-9)) || d.fxOnly;
        return '<tr' + (zero ? ' class="rt-zero"' : '') + '><td class="l t"><span class="m2h"><b class="code">' + rtEsc(nm) + '</b>' + (code ? '<span class="nm">' + rtEsc(code) + '</span>' : '') + (fxOnly ? ' <span class="rt-tag mut">仅汇率</span>' : '') + '</span></td>'
          + '<td>' + fn(d.w, 2) + '%</td>'
          + (anyFx ? '<td class="' + cls(d.lr) + '">' + pct(d.lr, 2) + '</td><td class="' + cls(d.fx) + '">' + pct(d.fx, 2) + '</td>' : '')
          + '<td class="' + cls(d.r) + '">' + pct(d.r, 2) + '</td><td class="' + cls(d.c) + '">' + epp(d.c, 2) + '</td>'
          + (uniform ? '' : '<td>' + rtStateTag(st) + '</td>') + '</tr>';
      }).join('') + '</tbody></table></div>'
      + (uniform ? '<div class="note" style="margin-top:7px">价格状态：全部' + uniformLbl + '</div>' : '');
  }
  function rtAllTable(list, t) {
    if (!list.length) return '<div class="note">暂无持仓明细</div>';
    var anyFx = list.some(function (x) { return has(x.local_ret_pct) || has(x.fx_ret_pct); });
    return '<div class="tbl-scroll"><table class="tbl rt-pos-tbl"><thead><tr><th class="l">证券</th><th>权重</th>' + (anyFx ? '<th>本币</th><th>汇率</th>' : '') + '<th>含汇率</th><th>贡献</th><th>状态</th></tr></thead><tbody>'
      + list.map(function (x) {
        var d = rtRow(x), st = rtPosState(x, t), zero = st === 'closed_zero';
        var fxOnly = (has(d.fx) && Math.abs(Number(d.fx)) > 1e-9 && (d.lr === null || d.lr === undefined || Math.abs(Number(d.lr)) < 1e-9)) || d.fxOnly;
        return '<tr' + (zero ? ' class="rt-zero"' : '') + '><td class="l t"><span class="m2h"><b class="code">' + rtEsc(d.nm) + '</b>' + (fxOnly ? ' <span class="rt-tag mut">仅汇率</span>' : '') + '<span class="nm">' + rtEsc(d.code || '') + (x.market ? ' · ' + rtEsc(x.market) : '') + '</span></span></td>'
          + '<td>' + fn(d.w, 2) + '%</td>'
          + (anyFx ? '<td class="' + cls(d.lr) + '">' + pct(d.lr, 2) + '</td><td class="' + cls(d.fx) + '">' + pct(d.fx, 2) + '</td>' : '')
          + '<td class="' + cls(d.r) + '">' + pct(d.r, 2) + '</td><td class="' + cls(d.c) + '">' + epp(d.c, 2) + '</td><td>' + rtStateTag(st) + '</td></tr>';
      }).join('') + '</tbody></table></div>';
  }
  function rtFactorTable(t) {
    var fr = t.fr || {}, fd = t.fd || {};
    var FN = { SMH: '半导体 ETF（SMH）', QQQ: '纳指 100（QQQ）', CN: '创业板（CN）', HSI: '恒生指数（HSI）', HSTECH: '恒生科技（HSTECH）', EEM: '新兴市场 ETF（EEM）', SOX: '费城半导体（SOX）', NDX: '纳指 100（NDX）', CSI800: '中证 800', CYB: '创业板指', SPY: '标普 500（SPY）' };
    var rows = IS_LEGACY ? [['SMH', '半导体 ETF（SMH）'], ['QQQ', '纳指 100（QQQ）'], ['CN', '创业板（CN）'], ['HSI', '恒生指数（HSI）']]
      : Object.keys(fr).map(function (k) { return [k, FN[k] || k]; });
    return '<table class="tbl rt-fac-tbl"><thead><tr><th class="l">因子</th><th>本期收益</th><th>状态</th></tr></thead><tbody>'
      + rows.map(function (r) {
        var v = fr[r[0]], f = fd[r[0]] || {};
        var closed = f.quality === 'closed_zero' || f.market_status === 'closed_zero';
        var st, stc, txt = pct(v, 3);
        var fbl = rtBasisLabel(f.price_basis);
        if (closed) {
          if (Math.abs(Number(v) || 0) < 0.0005) { txt = '0.000%'; st = '休市'; }
          else { txt = pct(v, 3); st = '休市'; }
          stc = 'zero';
        } else if (f.quality === 'missing') { st = '缺失'; stc = 'warn'; }
        else if (f.quality === 'proxy') { st = '代理'; stc = 'mut'; }
        else if (f.quality === 'stale') { st = '陈旧'; stc = 'warn'; }
        else if (fbl) { st = fbl; stc = 'live'; }
        else if (f.market_status === 'live') { st = '盘中'; stc = 'live'; }
        else if (f.market_status === 'traded') { st = '已收盘'; stc = 'mut'; }
        else if (t.calc === 'closed_carry_prev_close') { st = '收盘'; stc = 'mut'; }
        else { st = rtQ(f.quality); stc = 'mut'; }
        var warn = (f.quality === 'missing' || f.quality === 'stale');
        return '<tr class="' + (closed ? 'rt-zero' : '') + '"><td class="l t">' + r[1] + '</td>'
          + '<td class="' + (closed ? 'flat' : cls(v)) + '">' + txt + '</td>'
          + '<td><span class="rt-st ' + stc + '">' + rtEsc(st) + '</span>' + (warn ? ' <span class="rt-warn">!</span>' : '') + '</td></tr>';
      }).join('') + '</tbody></table>';
  }
  function rtContribTable(t) {
    var coef = t.coef || {}, gc = t.contrib || {};
    if (!IS_LEGACY) {
      var cr = [];
      cr.push(['α 截距', null, gc.alpha]);
      if (has(gc.core)) cr.push(['β · 核心组合', coef.beta, gc.core]);
      if (has(gc.factors)) cr.push(['因子调整', null, gc.factors]);
      cr.push(['费率拖累', null, gc.fee]);
      Object.keys(coef).forEach(function (k) {
        if (k === 'alpha' || k === 'beta' || has(gc[k])) return;
        cr.push([k, coef[k], null]);
      });
      return '<table class="tbl"><thead><tr><th class="l">项</th><th>系数</th><th>贡献</th></tr></thead><tbody>'
        + cr.map(function (r) { return '<tr><td class="l t">' + rtEsc(r[0]) + '</td><td>' + (has(r[1]) ? fn(r[1], 4) : '—') + '</td><td class="' + cls(r[2]) + '">' + epp(r[2], 4) + '</td></tr>'; }).join('')
        + '<tr><td class="l t"><b>合计</b></td><td>—</td><td class="' + cls(t.closure) + '"><b>' + epp(t.closure, 4) + '</b></td></tr></tbody></table>';
    }
    var rows = [
      ['α 截距', null, gc.alpha],
      ['β · 核心组合', coef.beta_core, gc.beta_core],
      ['γ · SMH', coef.gamma_smh, gc.gamma_smh],
      ['δ · A股', coef.delta_cn, gc.delta_cn],
      ['费率拖累', null, gc.fee]
    ];
    return '<table class="tbl"><thead><tr><th class="l">项</th><th>系数</th><th>贡献</th></tr></thead><tbody>'
      + rows.map(function (r) {
        return '<tr><td class="l t">' + r[0] + '</td><td>' + fn(r[1], 3) + '</td><td class="' + cls(r[2]) + '">' + epp(r[2], 3) + '</td></tr>';
      }).join('')
      + '<tr><td class="l t"><b>合计</b></td><td>—</td><td class="' + cls(t.closure) + '"><b>' + epp(t.closure, 3) + '</b></td></tr>'
      + '</tbody></table>';
  }
  function rtMetaLine(R, t) {
    var q = R.q || {}, qf = q.fx || {}, fxm = t.fxm || {}, qy = t.quality || {};
    var srcRaw = fxm.source || qf.source || '—';
    var src = ({ pboc_mid: '人民银行中间价', pboc_mid_carried: '人民银行中间价', safemid: '人民银行中间价', ecb: 'ECB 参考汇率' }[srcRaw] || srcRaw);
    if (fxm.carried || qf.carried) src += '（沿用 · FX 贡献 0）';
    else if (has(fxm.usdcny_move_pct)) src += ' · USD/CNY ' + pct(fxm.usdcny_move_pct, 3);
    else if (has(qf.usdcny_move_pct)) src += ' · USD/CNY ' + pct(qf.usdcny_move_pct, 3);
    var w = qy.quote_quality_weight_pct || {};
    var qtxt = '可用 ' + fn(qy.usable_weight_pct, 1) + '%';
    if (Number(w.proxy) > 0) qtxt += ' · 代理 ' + fn(w.proxy, 1) + '%';
    if (Number(w.stale) > 0) qtxt += ' · 陈旧 ' + fn(w.stale, 1) + '%';
    if (Number(w.missing) > 0) qtxt += ' · 缺失 ' + fn(w.missing, 1) + '%';
    if (has(qy.closed_zero_weight_pct) && Number(qy.closed_zero_weight_pct) > 0) qtxt += ' · 休市权重 ' + fn(qy.closed_zero_weight_pct, 1) + '%';
    var out = '<div class="rt-meta">';
    out += '<span><b>汇率</b> ' + rtEsc(src) + '</span>';
    out += '<span><b>行情</b> ' + qtxt + '</span>';
    if (t.snap && t.snap.asof) out += '<span><b>持仓</b> ' + rtEsc(String(t.snap.asof).slice(0, 10)) + ' · 覆盖 ' + fn(has(t.wc) ? t.wc : qy.positions_weight_pct, 1) + '%</span>';
    out += '</div>';
    return out;
  }
  function rtChainText(tm) {
    var ch = (tm && tm.anchor_chain) || [];
    if (!ch.length) return '—';
    return ch.map(function (x) {
      var k = ({ official: '官方', eod_provisional: 'EOD 暂估', eod_freeze: 'EOD 冻结' }[x.kind] || x.kind || '');
      var val = has(x.nav) ? fn(x.nav, 4) : (has(x.est_nav_g4) ? fn(x.est_nav_g4, 4) : '');
      return String(x.date || '').slice(5) + ' ' + k + (val ? ' ' + val : '');
    }).join(' → ');
  }
  function rtOfficialText(o) {
    if (!o) return '—';
    if (o.status === 'backfilled' && has(o.nav)) return String((o.nav_date || '').slice(5)) + ' 已披露 ' + fn(o.nav, 4) + '（已回填）';
    if (o.status === 'pending') return String((o.nav_date || '').slice(5)) + ' 待披露 · 最新 ' + fn(o.latest_official_nav, 4) + '（' + String(o.latest_official_date || '').slice(5) + '）';
    if (has(o.nav)) return String((o.nav_date || '').slice(5)) + ' 官方 ' + fn(o.nav, 4);
    return '—';
  }
  function rtFacts(R, t, p) {
    var tm = t.tm || {}, tw = t.tw || {}, qy = t.quality || {}, w = qy.quote_quality_weight_pct || {};
    var cz = has(qy.closed_zero_weight_pct) ? qy.closed_zero_weight_pct : (has(w.closed_zero) ? w.closed_zero : null);
    var twTxt = tw.train_end ? (String(tw.train_start || '').slice(5) + ' → ' + String(tw.train_end).slice(5) + ' · n=' + (tw.n_rows || '—') + ' · W=' + (tw.W || '—') + ' / LAG=' + (tw.LAG || '—')) : '—';
    var qTxt = '可用 ' + fn(qy.usable_weight_pct, 1) + '%' + (has(cz) ? ' · 休市权重 ' + fn(cz, 1) + '%' : '')
      + ' · 缺失 ' + fn(w.missing, 1) + '% · 代理 ' + fn(w.proxy, 1) + '% · 陈旧 ' + fn(w.stale, 1) + '%';
    var pOff = p.official || {};
    var rows = [
      ['锚定来源', rtChainText(tm)],
      ['训练窗口', twTxt],
      ['数据质量', qTxt],
      ['官方回填', '上日 ' + rtOfficialText(pOff)]
    ];
    return '<div class="rt-facts">' + rows.map(function (r) {
      return '<div class="rt-fact"><span>' + r[0] + '</span><b>' + rtEsc(r[1]) + '</b></div>';
    }).join('') + '</div>';
  }

  function rtDrawCurve() {
    var el = document.getElementById('c-rt-curve');
    if (!el) return;
    var R = RS.data || {};
    var curve = R.curve || {};
    var pts = curve.points || [];
    var metric = RS.metric || 'g4';
    var idx = metric === 'g3' ? 1 : (metric === 'g5' ? 3 : 2);
    var data = [];
    pts.forEach(function (p) {
      var t = new Date(p[0]).getTime();
      var v = p[idx];
      if (!isNaN(t) && has(v)) data.push([t, v]);
    });
    var meta = document.getElementById('rt-curve-meta');
    var note = document.getElementById('rt-curve-note');
    var last = data.length ? data[data.length - 1] : null;
    if (meta) meta.textContent = last ? ('采样 ' + data.length + ' 点 · 最新 ' + rtClock(new Date(last[0]).toISOString(), false) + ' · ' + pct(last[1])) : '暂无曲线数据';
    if (note) note.textContent = data.length
      ? ('窗口 ' + rtClock(curve.from, true) + ' → ' + rtClock(curve.to, true) + ' · ' + data.length + ' 个采样点 · ' + (R.live ? '盘中随行情更新' : '休市/收盘估算，随快照更新'))
      : '尚无采样点。';
    if (!data.length) { el.className = 'chart h260 xs'; el.textContent = '暂无近 24 小时曲线数据'; return; }
    el.className = 'chart h260';
    el.innerHTML = '';
    var from = new Date(curve.from || data[0][0]).getTime();
    var to = new Date(curve.to || data[data.length - 1][0]).getTime();
    var col = metric === 'g3' ? C.indigo : (metric === 'g5' ? aChartColor(3, '#3F8797') : aChartColor(1, '#226B5A'));
    chart('c-rt-curve', {
      animation: false,
      textStyle: { fontFamily: FONT, color: C.ink },
      tooltip: Object.assign({
        trigger: 'axis', confine: true,
        formatter: function (ps) {
          var p = ps[0];
          return rtClock(new Date(p.value[0]).toISOString(), true) + '<br><b>' + (metric === 'g4' ? (CHAMP === 'G4' ? 'G4 主推' : 'G4 对比') : metric.toUpperCase()) + ' ' + pct(p.value[1]) + '</b>';
        }
      }, TIPBASE),
      grid: { left: 8, right: 14, top: 18, bottom: 26, containLabel: true },
      xAxis: {
        type: 'time', min: from, max: to,
        axisLine: { lineStyle: { color: C.axis } },
        axisTick: { show: false },
        axisLabel: { color: C.ink3, fontSize: 10.5, hideOverlap: true, formatter: function (v) { var d = new Date(v); return rtPad(d.getHours()) + ':' + rtPad(d.getMinutes()); } },
        splitLine: { show: false }
      },
      yAxis: {
        type: 'value', scale: true,
        axisLabel: { color: C.ink3, fontSize: 11, formatter: function (v) { return fn(v, 2) + '%'; } },
        splitLine: { lineStyle: { color: C.grid, type: 'dashed' } }
      },
      series: [{
        type: 'line', data: data, showSymbol: data.length <= 48, symbolSize: 4,
        lineStyle: { width: 2, color: col },
        itemStyle: { color: col },
        areaStyle: { color: 'rgba(30,93,74,.08)' }
      }]
    });
  }

  function viewRealtime() {
    var R = RS.data || {};
    var t = R.t || {}, p = R.p || {}, q = R.q || {};
    var a = t.anchor || {}, o = t.official || {}, pOff = p.official || {};
    var td = t.td || R.td || t.vd || '', rd = t.rd || R.rd || '';
    var html = '';

    html += '<div class="rt-statusbar"><div class="rt-bar">' + rtStatusBar(R) + '</div>';
    if (!RT_STATIC) {
      html += '<div class="rt-toolbar"><span class="note" id="rt-sync"></span><span class="rt-msg" id="rt-msg" role="status"></span>'
        + '<button class="btn btn-sm" id="rt-refresh" type="button">立即刷新</button>'
        + '<button class="btn btn-sm" id="rt-auto" type="button" aria-pressed="' + (RS.autoOn ? 'true' : 'false') + '">自动刷新</button></div>';
    }
    html += '</div>';
    html += rtHero(R);

    html += '<section class="sec">'
      + '<div class="sec-h"><h3>三地状态与市场贡献</h3><span class="meta">目标 ' + rtEsc(td) + ' · 参考 ' + rtEsc(rd) + '</span></div>'
      + rtMarketTable(t, R)
      + rtMetaLine(R, t)
      + (q && q.missing && q.missing.length ? '<div class="note">缺失行情：' + rtEsc(q.missing.join('、')) + '</div>' : '')
      + '</section>';

    html += '<section class="sec"><div class="sec-h"><h3>近 24 小时估算走势</h3><span class="meta" id="rt-curve-meta"></span></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">目标净值日累计估算</span>'
      + '<div class="seg" id="rt-curve-seg"><button type="button" data-m="g3"' + (RS.metric === 'g3' ? ' class="on"' : '') + '>G3</button>'
      + '<button type="button" data-m="g4"' + (RS.metric === 'g4' ? ' class="on"' : '') + '>' + (CHAMP === 'G4' ? 'G4 主推' : 'G4 对比') + '</button>'
      + '<button type="button" data-m="g5"' + (RS.metric === 'g5' ? ' class="on"' : '') + '>G5</button></div></div>'
      + '<div id="c-rt-curve" class="chart h260"></div>'
      + '<div class="note" id="rt-curve-note"></div></div></section>';

    var g4Only = championShort() !== 'G4';
    html += '<section class="sec"><div class="sec-h"><h3>贡献持仓与归因</h3><span class="meta">' + (g4Only ? ('主推 ' + championShort() + ' · G4 对照闭合合计 ') : 'G4 闭合合计 ') + sg(t.closure, 4) + 'pp</span></div>'
      + '<figure class="fig"><div class="fig-h"><span class="cap">主要贡献持仓</span><span class="note">全部 ' + ((t.pos && t.pos.length) || 0) + ' 只 · 本期=' + (t.calc === 'closed_carry_prev_close' ? '上日收盘' : ('自 ' + String(rd).slice(5) + ' 累计')) + '</span></div>'
      + rtTopTable(t.top || [], t)
      + '<details class="fold fold-inset" id="rt-all-det"' + (RS.allOpen ? ' open' : '') + '><summary><span class="fold-title">全部持仓明细（' + ((t.pos && t.pos.length) || 0) + ' 只）</span></summary><div class="fold-body">'
      + rtAllTable(t.pos || [], t)
      + '</div></details></figure>'
      + foldSec(g4Only ? '因子收益与 G4 对比归因' : '因子收益与闭合归因', '系数 / 贡献 pp', '<div class="g g-2">'
        + '<div class="fig"><div class="fig-h"><span class="cap">因子收益</span><span class="note">CNY 口径 · 本期</span></div>' + rtFactorTable(t) + '</div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">' + (g4Only ? 'G4 对照归因（主推 ' + championShort() + '）' : 'G4 闭合归因') + '</span><span class="note">α / β / 因子 / 费率</span></div>' + rtContribTable(t) + '</div>'
        + '</div>', false)
      + '</section>';

    var offLabel = pOff.status === 'pending' ? '待披露' : (has(pOff.nav) ? fn(pOff.nav, 4) : '—');
    var todayOff = o.status === 'pending' ? '待披露' : (has(o.nav) ? fn(o.nav, 4) : '—');
    function cmpRow(label, b, offTxt) {
      var bm = (CHAMP === 'G4') ? b.g4 : (b.main !== undefined ? b.main : b.g4);
      var bn = (CHAMP === 'G4') ? b.nav4 : (b.navMain !== undefined ? b.navMain : b.nav4);
      return '<tr><td class="l t">' + rtEsc(label) + '</td><td class="' + cls(b.g3) + '">' + pct(b.g3) + '</td><td class="' + cls(bm) + '"><b>' + pct(bm) + '</b></td><td class="' + cls(b.g5) + '">' + pct(b.g5) + '</td><td>' + fn(bn, 4) + '</td><td>' + offTxt + '</td></tr>';
    }
    var tLabel = t.calc === 'closed_carry_prev_close' ? ('今日实时 · 沿用 ' + String(t.vd || '').slice(5) + ' 收盘')
      : ('今日实时 · ' + (td && td !== R.today ? ('目标 ' + td + ' / 自 ' + String(rd).slice(5) + ' 累计') : ('目标 ' + (td || t.vd || '—'))));
    var cmpBody = '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
      + '<thead><tr><th class="l">口径</th><th>G3</th><th>G4' + (CHAMP === 'G4' ? ' 主推' : '') + '</th><th>G5</th><th>估算净值</th><th>官方净值</th></tr></thead><tbody>'
      + cmpRow('上日收盘 · ' + (p.vd || '—'), p, offLabel)
      + cmpRow(tLabel, t, todayOff)
      + '</tbody></table></div>'
      + '<div class="tbl-foot">今日实时为目标净值日累计结算估算，上日收盘为参考日 EOD 估算；两者均非官方净值。</div></div>'
      + rtFacts(R, t, p);
    html += foldSec('上日收盘对照与锚定链', '上日 ' + (p.vd || '—') + ' · 目标 ' + (td || '—'), cmpBody, false);

    return {
      html: html,
      mount: function () {
        var autoBtn = document.getElementById('rt-auto');
        var refBtn = document.getElementById('rt-refresh');
        if (autoBtn) autoBtn.addEventListener('click', function () {
          if (RT_STATIC) { rtMsg(RT_MODE === 'file' ? '本地离线文件无法自动刷新' : '静态快照无法自动刷新'); return; }
          RS.autoOn = !RS.autoOn;
          rtSetAutoBtn();
          if (RS.autoOn) rtSchedule(); else { clearTimeout(RS.timer); RS.timer = null; }
          rtSyncText();
          rtMsg(RS.autoOn ? '自动刷新已开启（20 秒）' : '自动刷新已暂停');
        });
        if (refBtn) refBtn.addEventListener('click', function () { rtFetch(true); });
        var seg = document.getElementById('rt-curve-seg');
        if (seg) seg.addEventListener('click', function (e) {
          var b = e.target;
          while (b && b !== seg && b.tagName !== 'BUTTON') b = b.parentNode;
          if (!b || b.tagName !== 'BUTTON') return;
          RS.metric = b.getAttribute('data-m') || 'g4';
          var bs = seg.querySelectorAll('button');
          for (var i = 0; i < bs.length; i++) bs[i].className = bs[i] === b ? 'on' : '';
          var old = document.getElementById('c-rt-curve');
          if (old) old.innerHTML = '';
          disposeCharts();
          rtDrawCurve();
        });
        var det = document.getElementById('rt-all-det');
        if (det) det.addEventListener('toggle', function () { RS.allOpen = !!det.open; });
        rtSetAutoBtn();
        rtSyncText();
        rtDrawCurve();
        if (!RT_STATIC && !RS.apiOk) rtFetch(false);
        rtSchedule();
      }
    };
  }

  /* ============================================================
     10. 路由与启动
     ============================================================ */
  var ROUTES = [
    { id: 'overview', no: '01', label: '基金概览', sub: '主推估算、近期核对与模型表现' },
    { id: 'today', no: '02', label: '今日实时', sub: '目标净值日累计估算与 24 小时走势' },
    { id: 'live', no: '03', label: '上日收盘', sub: '上一交易日收盘估算与归因' },
    { id: 'backtest', no: '04', label: '回测验证', sub: '逐日对账与模型对比' },
    { id: 'adjust', no: '05', label: '模型调整', sub: '专家权重、滚动 β 与预测台账' },
    { id: 'fund', no: '06', label: '基金档案', sub: '合同要点、季报持仓与大事记' },
    { id: 'rules', no: '07', label: '规则方法', sub: '口径、公式、监管依据与边界' },
    { id: 'manager', no: '08', label: '经理研究', sub: '郑希 · 同门基金与香港产品' }
  ];

  var state = {
    liveDate: '',
    bt: { from: '2024-01-01', to: '', models: ['m1', 'm2', 'm3', 'm4', 'm5'], focus: 'm5', page: 0, flag: false, sort: 'date' },
    health: { model: '' }
  };

  var VIEWS = { overview: viewOverview, today: viewRealtime, live: viewLive, backtest: viewBacktest, adjust: viewAdjust, fund: viewFund, rules: viewRules, manager: viewManager };

  var lastRoute = null;

  var ICON = {
    overview: '<path d="M4.5 17.5a8 8 0 1 1 15 0"/><line x1="12" y1="17.5" x2="16.4" y2="10.5"/><circle cx="12" cy="17.5" r="1.25" fill="currentColor" stroke="none"/>',
    today: '<circle cx="12" cy="12" r="8.5"/><polyline points="12 7 12 12 15.5 14"/>',
    live: '<polyline points="3 12 8 12 11 5.5 14 18.5 17 12 21 12"/>',
    backtest: '<line x1="6" y1="20" x2="6" y2="12"/><line x1="12" y1="20" x2="12" y2="5"/><line x1="18" y1="20" x2="18" y2="14"/><line x1="3" y1="20" x2="21" y2="20"/>',
    adjust: '<line x1="4" y1="6" x2="20" y2="6"/><circle cx="9" cy="6" r="2.2"/><line x1="4" y1="12" x2="20" y2="12"/><circle cx="15" cy="12" r="2.2"/><line x1="4" y1="18" x2="20" y2="18"/><circle cx="7.5" cy="18" r="2.2"/>',
    fund: '<path d="M4 19.5V5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><line x1="8" y1="7.5" x2="15" y2="7.5"/>',
    rules: '<rect x="4.5" y="3" width="15" height="18" rx="3"/><line x1="8.5" y1="8.5" x2="15.5" y2="8.5"/><line x1="8.5" y1="12.5" x2="15.5" y2="12.5"/><line x1="8.5" y1="16.5" x2="12.5" y2="16.5"/>',
    manager: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c0-3.5 3-5.5 7-5.5s7 2 7 5.5"/>'
  };
  function iconSvg(id) {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (ICON[id] || '') + '</svg>';
  }

  function renderNav(active) {
    var el = document.getElementById('nav');
    if (!el) return;
    var groups = [
      { label: '看盘', ids: ['overview', 'today', 'live'] },
      { label: '研究', ids: ['manager', 'backtest', 'adjust'] },
      { label: '资料', ids: ['fund', 'rules'] }
    ];
    el.innerHTML = groups.map(function (g) {
      var links = g.ids.map(function (id) {
        var r = null;
        ROUTES.forEach(function (x) { if (x.id === id) r = x; });
        if (!r) return '';
        return '<a href="' + hrefFor(r.id) + '" title="' + r.label + '" aria-label="' + r.label + '"' + (r.id === active ? ' aria-current="page"' : '') + ' class="' + (r.id === active ? 'on' : '') + '">' + iconSvg(r.id) + '<span class="lb">' + r.label + '</span></a>';
      }).join('');
      return '<div class="nav-group"><span class="nav-label">' + g.label + '</span>' + links + '</div>';
    }).join('');
  }

  function frSrc(key) {
    var arr = (M.freshness && M.freshness.sources) || [];
    for (var i = 0; i < arr.length; i++) { if (arr[i].key === key) return arr[i]; }
    return null;
  }
  function frNote(x) {
    if (!x) return '';
    if (x.status === 'ok') return '已更新至 ' + (x.date || '');
    if (x.status === 'info') return (x.lag_trading_days === 1 ? '正常时滞（落后 1 个交易日）' : (x.desc || x.note || ''));
    return x.note || '待更新';
  }
  function renderMeta() {
    var f = M.freshness || {};
    var nav = frSrc('nav'), idx = frSrc('idx_SOX'), fx = frSrc('fx'), hold = frSrc('holdings'), stocks = frSrc('stocks');
    var issues = f.issues || [];
    var chips = document.getElementById('chips');
    if (chips) {
      chips.innerHTML = '<span class="tb-status">'
        + '<span class="dot"' + (M.freshness_overall === 'warn' ? ' style="background:var(--amber)"' : '') + '></span>'
        + '净值 <b>' + fn(M.nav_last, 4) + '</b> · ' + M.nav_last_date.slice(5) + ' <b class="' + cls(M.nav_last_ret) + '">' + pct(M.nav_last_ret) + '</b>'
        + '<span class="sep"></span>快照 ' + String(M.snapshot || '').slice(5, 16)
        + (issues.length ? ' · 待更新 <b>' + issues.length + '</b>' : '')
        + '</span>';
    }
    var rf = document.getElementById('rail-foot');
    if (rf) {
      var dotColor = function (x) { return x && x.status === 'warn' ? 'var(--up)' : (x && x.status === 'info' ? 'var(--amber)' : 'var(--green-2)'); };
      rf.innerHTML = ''
        + '<div><span class="dot" style="background:' + dotColor(nav) + '"></span>净值 ' + (nav && nav.date ? nav.date.slice(5) : M.nav_last_date.slice(5)) + ' · 行情 ' + (stocks && stocks.date ? stocks.date.slice(5) : '—') + ' · 汇率 ' + (fx && fx.date ? fx.date.slice(5) : '—') + '</div>'
        + '<div>季报持仓 ' + (hold && hold.date ? hold.date.slice(0, 7) : '—') + ' · 验证期 ' + ((MM[CHAMP] && MM[CHAMP].n) || (MM.m5 && MM.m5.n) || (MM.m2 && MM.m2.n) || 0) + ' 日</div>'
        + '<div>快照 ' + String(M.snapshot || '').slice(5, 16) + '</div>';
    }
    var ft = document.getElementById('foot');
    if (ft) {
      ft.innerHTML = '<b>基金估值观测台 · ' + CUR_CODE + '</b> · 研究估算，<b>不是官方净值</b>，不构成投资建议；官方净值以基金管理人披露为准。<br>'
        + '数据：基金合同与定期报告、东方财富 / 新浪行情、中债、国家外汇管理局。快照 ' + String(M.snapshot || '').slice(5, 16)
        + ' · 数据状态：' + ({ ok: '全部最新', info: '正常时滞', warn: '有待更新项' }[M.freshness_overall] || '—')
        + ' · 版本 ' + (window.__APP_VERSION__ || 'V3.3.5')
        + (issues.length ? '（' + issues.join('；') + '）' : '');
    }
  }

  function renderChips() {
    renderMeta();
  }

  var CURRENT_VIEW = 'overview';
  function hrefFor(id) {
    return CUR_CODE === '012920' ? '#/' + id : '#/fund/' + encodeURIComponent(CUR_CODE) + '/' + id;
  }
  function route() { return CURRENT_VIEW; }

  // 窄屏收窄图例与间距，避免图例被分页（◀ 1/2 ▶）
  function syncLegend() {
    var mob = window.innerWidth <= 720;
    LEGBASE.itemGap = mob ? 9 : 14;
    LEGBASE.itemWidth = mob ? 10 : 12;
    LEGBASE.itemHeight = mob ? 7 : 8;
    LEGBASE.textStyle.fontSize = mob ? 11 : 11.5;
    LEGBASE.pageIconSize = mob ? 9 : 10;
  }

  function playViewEnter(el) {
    if (!el) return;
    try { if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return; } catch (e) { /* ignore */ }
    el.classList.remove('view-enter');
    void el.offsetWidth;
    el.classList.add('view-enter');
    el.addEventListener('animationend', function cleanup() {
      el.classList.remove('view-enter');
      el.removeEventListener('animationend', cleanup);
    });
  }

  function render(viewId) {
    if (viewId && VIEWS[viewId]) CURRENT_VIEW = viewId;
    refreshChartTheme();
    disposeCharts();
    syncLegend();
    var id = CURRENT_VIEW;
    renderNav(id);
    var r = null;
    ROUTES.forEach(function (x) { if (x.id === id) r = x; });
    document.getElementById('page-title').textContent = r.label;
    document.getElementById('page-sub').textContent = (id === 'manager' && !IS_LEGACY) ? ((FUND.profile && FUND.profile.manager && FUND.profile.manager.name) ? FUND.profile.manager.name + ' · 基金经理档案' : '基金经理档案') : r.sub;
    updateFundSwitcher();
    var v = VIEWS[id]();
    var viewEl = document.getElementById('view');
    viewEl.innerHTML = v.html;
    if (v.mount) v.mount();
    var routeChanged = lastRoute !== (CUR_CODE + '/' + id);
    if (routeChanged) window.scrollTo(0, 0);
    lastRoute = CUR_CODE + '/' + id;
    enhanceTables();
    if (routeChanged) playViewEnter(viewEl);
  }
  function updateFundSwitcher() {
    var sw = document.getElementById('fund-switch');
    if (!sw) return;
    var codeEl = sw.querySelector('.fs-code');
    if (codeEl) codeEl.textContent = CUR_CODE;
    // 切换器简称由 v3 壳按基金清单填充（避免覆盖为全称）
    var menu = document.getElementById('fund-menu');
    if (menu) {
      var as = menu.querySelectorAll('a[data-code]');
      for (var i = 0; i < as.length; i++) as[i].classList.toggle('on', as[i].getAttribute('data-code') === CUR_CODE);
    }
  }

  function enhanceTables() {
    // 1) 小结果表（列≥5 且行≤20）在手机端转为卡片；超宽长表保留横滑并标记 tbl-wide
    var tables = document.querySelectorAll('#view table.tbl');
    for (var ti = 0; ti < tables.length; ti++) {
      var tbl = tables[ti];
      var hcells = tbl.tHead && tbl.tHead.rows.length ? tbl.tHead.rows[0].cells : [];
      var cols = hcells.length;
      var labels = [];
      for (var c = 0; c < cols; c++) labels.push((hcells[c].textContent || '').replace(/\s+/g, ' ').trim());
      var bodyRows = tbl.tBodies && tbl.tBodies.length ? tbl.tBodies[0].rows : [];
      for (var ri = 0; ri < bodyRows.length; ri++) {
        var cells = bodyRows[ri].cells;
        for (var ci = 0; ci < cells.length; ci++) cells[ci].setAttribute('data-label', labels[ci] || '');
      }
      var rows = bodyRows.length;
      var inFold = !!(tbl.closest && tbl.closest('.fold-body'));
      var wantCards = cols >= 2 && cols <= 4 && rows > 0 && rows <= 8 && !inFold && !tbl.classList.contains('tbl-fit') && !tbl.classList.contains('tbl-keep');
      if (wantCards) tbl.classList.add('cards'); else tbl.classList.remove('cards');
      if (!wantCards && cols >= 6) tbl.classList.add('tbl-wide');
    }
    // 2) 仍需横滑的容器补提示
    var scs = document.querySelectorAll('#view .tbl-scroll');
    for (var i = 0; i < scs.length; i++) {
      var sc = scs[i], wrap = sc.parentElement;
      if (!wrap) continue;
      var hasCards = !!sc.querySelector('table.tbl.cards');
      var need = !hasCards && sc.scrollWidth > sc.clientWidth + 4;
      if (need) {
        sc.setAttribute('tabindex', '0');
        sc.setAttribute('role', 'region');
        if (!sc.getAttribute('aria-label')) sc.setAttribute('aria-label', '数据表格，可左右滑动查看');
      } else {
        sc.removeAttribute('tabindex');
        sc.removeAttribute('role');
        sc.removeAttribute('aria-label');
      }
      var old = null;
      for (var k = 0; k < wrap.children.length; k++) { if (wrap.children[k].className === 'scroll-note') { old = wrap.children[k]; break; } }
      if (need && !old) {
        var n = document.createElement('div');
        n.className = 'scroll-note';
        n.textContent = '左右滑动查看 →';
        wrap.insertBefore(n, sc);
      } else if (!need && old) {
        wrap.removeChild(old);
      }
    }
  }
  var _rsT = null;
  window.addEventListener('resize', function () { clearTimeout(_rsT); _rsT = setTimeout(enhanceTables, 160); });
  window.enhanceTables = enhanceTables;
  var _viewEl = document.getElementById('view');
  if (_viewEl) _viewEl.addEventListener('toggle', function () { setTimeout(enhanceTables, 30); }, true);

  window.__go = function (rt, date) {
    if (date) state.liveDate = date;
    var target = hrefFor(rt);
    if (location.hash === target) { if (window.__ConsoleCore) window.__ConsoleCore.show(CUR_CODE, rt); }
    else location.hash = target;
  };

  window.__ConsoleCore = {
    ready: false,
    bind: function (code, data, rt) {
      if (rt) data = Object.assign({}, data, { rt: rt });
      bindConsoleData(data, code);
    },
    show: function (code, view) {
      if (code !== CUR_CODE) {
        if (code === '012920') bindConsoleData(window.__DATA__, '012920');
        else if (window.__FUND_DATA__ && window.__FUND_DATA__[code]) bindConsoleData(window.__FUND_DATA__[code], code);
      }
      CURRENT_VIEW = VIEWS[view] ? view : 'overview';
      renderChips();
      render(CURRENT_VIEW);
    },
    render: function () { renderChips(); render(); },
    route: route,
    hrefFor: hrefFor,
    meta: function () { return M; },
    state: function () { return state; }
  };

  // 初始化：由 v3 路由调用 show() 渲染首个视图；若直接打开旧 hash，v3 会兜底。
  if (window.__DATA__) {
    bindConsoleData(window.__DATA__, '012920');
    renderChips();
  }
  window.__ConsoleCore.ready = true;
  try { window.dispatchEvent(new CustomEvent('console-ready')); } catch (e) { /* ignore */ }
})();
