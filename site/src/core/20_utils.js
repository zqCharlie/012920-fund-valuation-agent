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

