/* ==========================================================================
   多基金观测台（增量层）：不重写 012920 原应用，使用覆盖层承载 #/funds 与 #/fund/<code>；
   在 012920 旧页面注入右下角「多基金」入口。数据：window.__MULTIFUND__
   ========================================================================== */
(function () {
  'use strict';
  var MF = window.__MULTIFUND__;
  if (!MF || !MF.funds || !MF.funds.length) return;
  var FUNDS = MF.funds, MAP = {}, curTab = 'overview', curCode = null;
  FUNDS.forEach(function (f) { MAP[f.code] = f; });

  function esc(s) {
    return String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c];
    });
  }
  function has(v) { return v !== null && v !== undefined && !(typeof v === 'number' && isNaN(v)); }
  function round(v, d) { var x = Number(v); if (!isFinite(x)) return x; var m = Math.pow(10, d); return Math.round((x + (x >= 0 ? 1 : -1) * 1e-12) * m) / m; }
  function num(v, d) { d = d === undefined ? 2 : d; return has(v) ? round(v, d).toFixed(d) : '—'; }
  function sg(v, d) { d = d === undefined ? 2 : d; if (!has(v)) return '—'; var s = Math.abs(round(v, d)).toFixed(d); if (Number(s) === 0) return s; return (v > 0 ? '+' : '−') + s; }
  function pct(v, d) { return has(v) ? sg(v, d) + '%' : '—'; }
  function cls(v) { return !has(v) ? 'mf-flat' : (v > 0.0001 ? 'mf-up' : (v < -0.0001 ? 'mf-down' : 'mf-flat')); }
  function dt(s) { if (!s) return '—'; return String(s).replace('T', ' ').slice(0, 16); }
  function dateOnly(s) { return s ? String(s).slice(0, 10) : '—'; }

  /* ---------- 覆盖层与入口 ---------- */
  var root = document.getElementById('mf-root');
  if (!root) {
    root = document.createElement('div'); root.id = 'mf-root'; root.hidden = true; root.setAttribute('aria-hidden', 'true');
    document.body.appendChild(root);
  }
  var entry = document.getElementById('mf-entry');
  if (!entry) {
    entry = document.createElement('button'); entry.id = 'mf-entry'; entry.className = 'mf-entry'; entry.type = 'button';
    entry.innerHTML = '<span aria-hidden="true">▦</span> 多基金';
    entry.onclick = function () { location.hash = '#/funds'; };
    document.body.appendChild(entry);
  }

  function parseRoute() {
    var h = location.hash || '';
    if (/^#\/funds\/?$/.test(h)) return { view: 'home' };
    var m = h.match(/^#\/fund\/([^/?#]+)/);
    if (m && MAP[m[1]] && !MAP[m[1]].legacy) return { view: 'fund', code: m[1] };
    return { view: 'legacy' };
  }

  function topbar(active) {
    var pills = '<a class="mf-pill' + (active === 'home' ? ' on' : '') + '" href="#/funds">多基金总览</a>';
    FUNDS.forEach(function (f) {
      var on = active === f.code ? ' on' : '';
      var href = f.legacy ? '#/overview' : '#/fund/' + f.code;
      pills += '<a class="mf-pill' + on + '" href="' + href + '"><b>' + esc(f.code) + '</b><span class="mf-pill-nm">' + esc(f.short_name || f.code) + '</span></a>';
    });
    return '<div class="mf-top"><div class="mf-top-in">' +
      '<a class="mf-brand" href="#/funds"><span class="mf-logo">MF</span><span><b>估值观测台</b><small>MULTI-FUND CONSOLE</small></span></a>' +
      '<div class="mf-pills">' + pills + '</div><span class="mf-spacer"></span>' +
      (active === 'home' ? '<a class="mf-back" href="#/overview">进入 012920 原观测台 →</a>' : '<a class="mf-back" href="#/funds">← 返回多基金总览</a>') +
      '</div></div>';
  }

  /* ---------- 公共小部件 ---------- */
  function stat(k, v, s, c) {
    return '<div class="mf-stat"><div class="k">' + esc(k) + '</div><div class="v ' + (c || '') + '">' + v + '</div>' + (s ? '<div class="s">' + esc(s) + '</div>' : '') + '</div>';
  }
  function kv(k, v) { return '<dt>' + esc(k) + '</dt><dd>' + v + '</dd>'; }
  function stateTag(f) {
    return '<span class="mf-tag ' + (f.state === 'active' ? 'live' : 'shadow') + '">' + esc(f.state_label || f.state) + '</span>';
  }
  function holdingsBlock(f, limit) {
    var h = f.holdings || (f.shadow && f.shadow.holdings) || (f.shadow && f.shadow.latest && f.shadow.latest.holdings);
    if (!h && f.shadow) h = f.shadow.holdings;
    var rows = h && h.rows ? h.rows : [];
    if (!rows.length) return '<div class="mf-note">暂无持仓数据。</div>';
    if (limit) rows = rows.slice(0, limit);
    var maxW = Math.max.apply(null, rows.map(function (r) { return Number(r.weight) || 0; })) || 1;
    var html = '<div class="mf-hold">';
    rows.forEach(function (r) {
      html += '<div class="mf-hold-row">' +
        '<div class="mf-hold-name"><b>' + esc(r.name || r.code) + '</b><small>' + esc(r.code) + ' · ' + esc(r.market || '—') + '</small>' +
        '<div class="mf-hold-bar"><i style="width:' + Math.max(4, Math.round((Number(r.weight) || 0) / maxW * 100)) + '%"></i></div></div>' +
        '<div class="mf-hold-mid mf-hold-meta">代理 <span class="mf-mono">' + esc(r.proxy_key || '—') + '</span></div>' +
        '<div class="mf-hold-w">' + num(r.weight, 2) + '%</div></div>';
    });
    html += '</div>';
    return html + '<div class="mf-small" style="margin-top:7px">报告期 ' + esc(h.report_date || '—') + ' · 前十大合计 ' + num(h.sum_weight, 2) + '%（权重按季报披露）</div>';
  }
  function metricsTable(m) {
    if (!m) return '<div class="mf-note">暂无影子指标。</div>';
    var names = [['all', '全部样本'], ['last60', '近 60 日'], ['last20', '近 20 日']];
    var html = '<div class="mf-metrics-grid">';
    names.forEach(function (n) {
      var x = m[n[0]] || {};
      html += '<div class="mf-metric-card"><div class="mf-metric-title">' + n[1] + ' <span>n=' + esc(x.n || 0) + '</span></div>' +
        '<div class="mf-metric-rows">' +
        '<div><span>G4 MAE</span><b>' + num(x.mae, 3) + '</b></div>' +
        '<div><span>G4 RMSE</span><b>' + num(x.rmse, 3) + '</b></div>' +
        '<div><span>方向准确率</span><b>' + (has(x.dir_acc) ? num(x.dir_acc * 100, 1) + '%' : '—') + '</b></div>' +
        '<div><span>预测/实际相关性</span><b>' + num(x.corr, 3) + '</b></div>' +
        '<div><span>组合基线 MAE</span><b>' + num(x.base_mae, 3) + '</b></div>' +
        '<div><span>组合基线方向率</span><b>' + (has(x.base_dir_acc) ? num(x.base_dir_acc * 100, 1) + '%' : '—') + '</b></div>' +
        '</div></div>';
    });
    html += '</div>';
    return html;
  }

  /* ---------- 首页 ---------- */
  function renderHome() {
    var active = FUNDS.filter(function (f) { return f.state === 'active'; }).length;
    var shadow = FUNDS.length - active;
    var h = topbar('home');
    h += '<div class="mf-wrap"><p class="mf-kicker">MULTI-FUND ARCHITECTURE · 1 → N</p>' +
      '<div class="mf-home-head"><div><h1 class="mf-h1">多基金估值观测台</h1><p class="mf-sub">共享内核 + 基金插件：公共行情与因子一次抓取，产品级净值、持仓、模型与影子台账独立存放。012920 保持原实时与模型链路不变，新基金先以 shadow 影子期接入。</p></div>' +
      '<div class="mf-tags"><span class="mf-tag live">运行中 ' + active + '</span><span class="mf-tag shadow">影子期 ' + shadow + '</span><span class="mf-tag">数据更新 ' + esc(dt(MF.built_at)) + '</span></div></div>';
    h += '<div class="mf-cards">';
    FUNDS.forEach(function (f) {
      var nav = f.nav || {};
      var live = f.live;
      var sh = f.shadow;
      var metrics = sh && sh.metrics && (sh.metrics.last20 || sh.metrics.all);
      h += '<article class="mf-fund" style="--acc:' + esc(f.accent || '#1e5d4a') + '">' +
        '<div class="mf-fund-top"><span class="mf-fund-code">' + esc(f.code) + '</span>' + stateTag(f) + '</div>' +
        '<h3>' + esc(f.short_name || f.name) + '</h3><div class="mf-type">' + esc(f.fund_type || '混合型 QDII') + '</div>' +
        '<div class="mf-fund-nav"><b>' + num(nav.nav, 4) + '</b><span class="' + cls(nav.pct_chg) + '">' + pct(nav.pct_chg, 2) + '</span></div>' +
        '<div class="mf-small">最新官方净值 ' + esc(nav.date || '—') + '</div>';
      if (f.legacy && live) {
        h += '<div class="mf-fund-block">' +
          '<div><b>今日实时</b> · ' + esc(live.valuation_date || '—') + ' · ' + esc(live.phase_label || live.phase || '—') + '</div>' +
          '<div>G4 估算 <b class="' + cls(live.g4_pct) + '">' + pct(live.g4_pct, 2) + '</b> · 估算净值 <b class="mf-mono">' + num(live.est_nav_g4, 4) + '</b></div>' +
          '<div>快照 ' + esc(dt(live.generated_at)) + ' · 质量 ' + esc(live.quality_level || '—') + '</div></div>' +
          '<a class="mf-btn" href="#/overview">进入 012920 观测台 →</a>';
      } else if (sh) {
        var L = sh.latest || {};
        h += '<div class="mf-fund-block">' +
          '<div><b>影子 G4</b>（' + esc(L.date || '—') + '）<b class="' + cls(L.pred_g4_pct) + '">' + pct(L.pred_g4_pct, 2) + '</b> · 组合基线 ' + pct(L.pred_port_pct, 2) + '</div>' +
          '<div>前十大权重 <b>' + num(L.top10_weight_sum * 100, 1) + '%</b> · 因子 ' + esc((L.factors || []).map(function (x) { return String(x).replace('r_', '').toUpperCase(); }).join(' / ')) + '</div>' +
          '<div class="mf-metric-row"><span>近20日 MAE <b>' + (metrics ? num(metrics.mae, 3) : '—') + '</b></span><span>方向准确率 <b>' + (metrics && has(metrics.dir_acc) ? num(metrics.dir_acc * 100, 1) + '%' : '—') + '</b></span></div>' +
          '</div>' +
          '<a class="mf-btn" href="#/fund/' + esc(f.code) + '">查看影子基金 →</a>';
      }
      h += '</article>';
    });
    h += '</div>';
    h += '<div class="mf-note" style="margin-top:16px"><b>口径提示：</b>012920 为已接入实时与完整模型的基金；539002、002891 处于 shadow 影子期，仅展示公开净值、季报持仓与代理因子估算，不发布实时估值，不构成投资建议。</div>';
    h += '</div>';
    return h;
  }

  /* ---------- 新基金页 ---------- */
  function seriesChart(s) {
    if (!s || !s.dates || !s.dates.length) return '<div class="mf-note">暂无回测序列。</div>';
    var dates = s.dates, nav = s.nav, pred = s.pred_g4;
    var cumA = [], cumP = [], a = 100, p = 100, started = false;
    for (var i = 0; i < dates.length; i++) {
      if (i > 0 && has(nav[i]) && has(nav[i - 1]) && nav[i - 1]) a = a * nav[i] / nav[i - 1];
      cumA.push(a);
      if (has(pred[i])) { p = p * (1 + pred[i] / 100); started = true; cumP.push(started ? p : null); }
      else cumP.push(null);
    }
    // 找到首个预测点，之后才有两条线
    var i0 = 0; while (i0 < cumP.length && !has(cumP[i0])) i0++;
    if (i0 >= cumP.length - 2) return '<div class="mf-note">有效预测点不足，暂不绘图。</div>';
    var lo = Infinity, hi = -Infinity;
    for (var j = i0; j < dates.length; j++) { lo = Math.min(lo, cumA[j], cumP[j] || cumA[j]); hi = Math.max(hi, cumA[j], cumP[j] || cumA[j]); }
    var pad = Math.max(1, (hi - lo) * .1); lo -= pad; hi += pad;
    var W = 720, H = 250, L = 44, R = 12, T = 12, B = 26;
    function X(i) { return L + (i - i0) / Math.max(1, dates.length - 1 - i0) * (W - L - R); }
    function Y(v) { return T + (hi - v) / (hi - lo) * (H - T - B); }
    function line(arr) {
      var pts = [];
      for (var k = i0; k < dates.length; k++) if (has(arr[k])) pts.push(X(k).toFixed(1) + ',' + Y(arr[k]).toFixed(1));
      return pts.join(' ');
    }
    var svg = '<svg class="mf-chart" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="影子回测累计净值对比">';
    for (var g = 0; g <= 3; g++) {
      var gv = lo + (hi - lo) * g / 3, gy = Y(gv);
      svg += '<line x1="' + L + '" y1="' + gy.toFixed(1) + '" x2="' + (W - R) + '" y2="' + gy.toFixed(1) + '" stroke="#e6ebe2" stroke-width="1"/>' +
        '<text x="' + (L - 6) + '" y="' + (gy + 3).toFixed(1) + '" text-anchor="end">' + gv.toFixed(1) + '</text>';
    }
    var ticks = 4;
    for (var t = 0; t <= ticks; t++) {
      var idx = i0 + Math.round((dates.length - 1 - i0) * t / ticks);
      svg += '<text x="' + X(idx).toFixed(1) + '" y="' + (H - 7) + '" text-anchor="' + (t === 0 ? 'start' : (t === ticks ? 'end' : 'middle')) + '">' + esc(String(dates[idx]).slice(2, 10)) + '</text>';
    }
    svg += '<polyline fill="none" stroke="#2b6b55" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round" points="' + line(cumA) + '"/>' +
      '<polyline fill="none" stroke="#c38f3d" stroke-width="2" stroke-dasharray="5 4" stroke-linejoin="round" stroke-linecap="round" points="' + line(cumP) + '"/></svg>';
    return '<div class="mf-chart-wrap">' + svg + '</div><div class="mf-legend"><span><i style="background:#2b6b55"></i>官方净值累计（起点=100）</span><span><i style="background:#c38f3d"></i>影子 G4 预测累计</span><span>区间 ' + esc(String(dates[i0]).slice(0, 10)) + ' → ' + esc(String(dates[dates.length - 1]).slice(0, 10)) + '</span></div>';
  }

  function renderFund(f) {
    var nav = f.nav || {}, sh = f.shadow || {}, L = sh.latest || {}, m = sh.metrics || {};
    var prof = f.profile || {}, prod = f.product || {}, mp = prod.model_profile || {};
    var h = topbar(f.code);
    h += '<div class="mf-wrap">';
    // hero
    h += '<div class="mf-hero"><div class="mf-hero-main" style="--acc:' + esc(f.accent) + '">' +
      '<div class="mf-tags"><span class="mf-tag shadow">' + esc(f.state_label) + '</span><span class="mf-tag">QDII · 影子期</span><span class="mf-tag">代码 ' + esc(f.code) + '</span></div>' +
      '<h1 class="mf-h1">' + esc(f.short_name || f.code) + '</h1>' +
      '<p class="mf-sub">' + esc(f.name || '') + '</p>' +
      '<div class="mf-tags" style="margin-top:12px">' +
      (prof.managers || []).map(function (x) { return '<span class="mf-tag">经理 ' + esc(x.name || x) + '</span>'; }).join('') +
      '<span class="mf-tag">' + esc(prof.manager_company || '—') + '</span><span class="mf-tag">成立 ' + esc(prof.inception_date || '—') + '</span></div>' +
      '</div><div class="mf-hero-side"><div class="mf-quote">' +
      '<div><div class="k">最新官方净值 · ' + esc(nav.date || '—') + '</div><div class="v">' + num(nav.nav, 4) + '</div>' +
      '<div class="s">日涨跌 <span class="d ' + cls(nav.pct_chg) + '">' + pct(nav.pct_chg, 2) + '</span> · 人民币</div></div>' +
      '<div class="s" style="margin-top:12px">影子期未接入实时行情；官方净值按公开披露更新。</div></div></div></div>';
    // tabs
    var tabs = [['overview', '总览'], ['live', '影子基线'], ['backtest', '影子回测'], ['fund', '持仓档案'], ['rules', '方法与限制']];
    h += '<div class="mf-tabs" role="tablist">';
    tabs.forEach(function (t) { h += '<button type="button" class="mf-tab' + (curTab === t[0] ? ' on' : '') + '" role="tab" aria-selected="' + (curTab === t[0]) + '" onclick="__mfTab(\'' + t[0] + '\')">' + t[1] + '</button>'; });
    h += '</div>';

    if (curTab === 'overview') {
      h += '<div class="mf-grid mf-g3" style="margin-bottom:12px">' +
        stat('最新官方净值', num(nav.nav, 4), '日期 ' + (nav.date || '—')) +
        stat('最新日涨跌', pct(nav.pct_chg, 2), '官方披露', cls(nav.pct_chg)) +
        stat('影子 G4（最近日）', pct(L.pred_g4_pct, 2), (L.date || '—') + ' · 代理估算', cls(L.pred_g4_pct)) +
        stat('影子组合基线', pct(L.pred_port_pct, 2), '持仓代理加权', cls(L.pred_port_pct)) +
        stat('合同基准代理', pct(L.bench_ret_pct, 2), '代理指数，非官方基准', cls(L.bench_ret_pct)) +
        stat('前十大权重合计', num((L.top10_weight_sum || 0) * 100, 1) + '%', '最新季报 ' + ((sh.holdings || {}).report_date || '—')) +
        '</div>';
      h += '<div class="mf-cols"><div><div class="mf-card"><div class="mf-h2" style="margin-bottom:10px">最近交易日 · 影子对照</div>' + recentTable(f) + '</div>' +
        '<div class="mf-card"><div class="mf-h2" style="margin-bottom:8px">口径说明</div><div class="mf-small">影子 G4 使用公共因子与季报持仓代理估算，不含真实实时行情，不应当作官方净值或交易依据。最新官方净值日期为 ' + esc(nav.date || '—') + '；下一净值日披露后请重新抓取。</div></div></div>' +
        '<div class="mf-card"><div class="mf-h2" style="margin-bottom:10px">最新持仓前五</div>' + holdingsBlock(f, 5) + '</div></div>';
    } else if (curTab === 'live') {
      h += '<div class="mf-card"><div class="mf-tags"><span class="mf-tag shadow">影子期</span><span class="mf-tag warn">未接入实时</span><span class="mf-tag">L2-shadow</span></div>' +
        '<div class="mf-h2" style="margin:10px 0 6px">影子基线信号（非实时）</div>' +
        '<p class="mf-sub">该基金尚未接入实时行情与上日收盘实时估值链。当前展示为最近交易日（' + esc(L.date || '—') + '）的影子模型结果：官方净值 <b class="mf-mono">' + num(nav.nav, 4) + '</b>，实际日涨跌 <b class="' + cls(L.ret_pct) + '">' + pct(L.ret_pct, 2) + '</b>，影子 G4 <b class="' + cls(L.pred_g4_pct) + '">' + pct(L.pred_g4_pct, 2) + '</b>，影子组合 <b class="mf-mono">' + pct(L.pred_port_pct, 2) + '</b>。</p>' +
        '<div class="mf-note" style="margin-top:10px"><b>公式：</b>α + β·(持仓代理组合收益) + γ·r_SMH + δ·r_' + esc((mp.factors || ['r_eem']).slice(-1)[0].replace('r_', '').toUpperCase()) + ' − 日费；W=' + esc(mp.W || 20) + '、LAG=' + esc(mp.LAG || 2) + '。系数由最近 ' + esc(mp.W || 20) + ' 个有效标签窗口滚动最小二乘估计，延迟 ' + esc(mp.LAG || 2) + ' 日避免未来函数。</div>' +
        '<div class="mf-grid mf-g4" style="margin-top:12px">' +
        stat('截距 α', num((L.coef || {}).coef_alpha, 5)) + stat('β · 组合', num((L.coef || {}).coef_beta, 3)) +
        ((L.factors || []).slice(0, 2).map(function (nm, i) { return stat((i === 0 ? 'γ · ' : 'δ · ') + nm.replace('r_', '').toUpperCase(), num((L.coef || {})['coef_' + nm], 3)); }).join('')) + '</div>' +
        '</div>';
      h += '<div class="mf-card"><div class="mf-h2" style="margin-bottom:10px">影子误差指标</div>' + metricsTable(m) + '<div class="mf-small" style="margin-top:8px">MAE / RMSE 单位为百分点（模型预测日收益与实际日收益之差）。组合基线 = 持仓代理组合收益 − 日费，未滚动校准。</div></div>';
      h += '<div class="mf-card"><div class="mf-h2" style="margin-bottom:10px">持仓与代理映射</div>' + holdingsBlock(f) + '</div>';
    } else if (curTab === 'backtest') {
      h += '<div class="mf-card"><div class="mf-h2" style="margin-bottom:8px">影子回测 · 累计净值对比</div>' + seriesChart(f.series) + '<div class="mf-small" style="margin-top:6px">回测区间仅覆盖公共行情缓存可用日期与已披露季报；历史表现不代表未来。</div></div>';
      h += '<div class="mf-card"><div class="mf-h2" style="margin-bottom:10px">误差指标</div>' + metricsTable(m) + '</div>';
      h += '<div class="mf-card"><div class="mf-h2" style="margin-bottom:10px">最近 12 个交易日明细</div>' + recentTable(f, 12) + '</div>';
    } else if (curTab === 'fund') {
      var fees = prof.fees || {};
      h += '<div class="mf-cols"><div class="mf-card"><div class="mf-h2" style="margin-bottom:10px">基金档案</div><dl class="mf-kv">' +
        kv('基金全称', esc(prof.fund_name || f.name || '—')) +
        kv('基金类型', esc(prof.fund_type || f.fund_type || '—')) +
        kv('成立日期', esc(prof.inception_date || '—')) +
        kv('基金管理人', esc(prof.manager_company || '—')) +
        kv('基金托管人', esc(prof.custodian || '—')) +
        kv('基金经理', (prof.managers || []).map(function (x) { return esc(x.name || x); }).join('、') || '—') +
        kv('净资产规模', esc(prof.net_assets || '—')) +
        kv('管理费 / 托管费', (has(fees.management_fee) ? num(fees.management_fee * 100, 2) + '% / 年' : '—') + ' · ' + (has(fees.custody_fee) ? num(fees.custody_fee * 100, 2) + '% / 年' : '—')) +
        kv('业绩比较基准', esc((prof.benchmark && prof.benchmark.formula) || '—')) +
        kv('档案日期', esc(prof.as_of || '—')) +
        '</dl></div><div class="mf-card"><div class="mf-h2" style="margin-bottom:10px">数据来源</div><ul class="mf-bullets">' +
        '<li>净值：东方财富 <span class="mf-mono">pingzhongdata</span> 公开接口（含历史单位净值/日涨跌）</li>' +
        '<li>档案与费率：天天基金 <span class="mf-mono">jbgk</span> 基金基本概况</li>' +
        '<li>持仓：天天基金 <span class="mf-mono">FundArchivesDatas</span> 季报前十大</li>' +
        '<li>公共因子与汇率：<span class="mf-mono">data/common/prices_v2.json</span>、<span class="mf-mono">idx_*.csv</span>、<span class="mf-mono">fx_mid.csv</span></li>' +
        '<li>来源链接：' + (prof.sources || []).map(function (u) { return '<a href="' + esc(u) + '" target="_blank" rel="noopener" style="color:#1d573f;word-break:break-all">' + esc(u) + '</a>'; }).join('；') + '</li>' +
        '</ul><div class="mf-note" style="margin-top:10px"><b>注意：</b>季报仅披露前十大，非前十大以残余权重代理估算；代理并非真实持仓，仅用于影子期。</div></div></div>';
      h += '<div class="mf-card"><div class="mf-h2" style="margin-bottom:10px">最新季报前十大持仓</div>' + holdingsBlock(f) + '</div>';
    } else {
      var labels = (L.factors || []).map(function (x) { return x.replace('r_', '').toUpperCase(); });
      h += '<div class="mf-card"><div class="mf-h2" style="margin-bottom:8px">影子模型与方法</div><ul class="mf-bullets">' +
        '<li><b>定位：</b>影子期 L2，不接入实时估值，不改动 012920 的模型参数与 2027 lockbox；仅用公开净值、季报持仓与公共因子生成日级影子基线。</li>' +
        '<li><b>核心组合：</b>季报前十大按披露权重，权重缺失部分用残余代理（' + esc((mp.factors || []).length ? '产品配置 RESIDUAL_PROXY' : 'US:QQQ') + '）；每只持仓映射到公共缓存代理（直接持仓或行业/地区 ETF）。</li>' +
        '<li><b>G4 校准：</b>r_nav + 日费 ≈ α + β·r_port + γ·' + esc(labels[0] || 'r_smh') + ' + δ·' + esc(labels[1] || 'r_eem') + '，窗口 W=' + esc(mp.W || 20) + '、LAG=' + esc(mp.LAG || 2) + ' 滚动拟合；预测时扣除日费。</li>' +
        '<li><b>基准：</b>仅使用合同基准的代理指数计算 <span class="mf-mono">bench_ret</span>，不是官方业绩基准，不用于对外披露。</li>' +
        '<li><b>限制：</b>仅覆盖 2024-03 以来的公共行情区间；季报持仓有披露滞后；美元/人民币折算依赖中间价；ETF 代理无法完全解释个股 alpha；节假日按同日对齐。</li>' +
        '<li><b>升级条件：</b>影子 L2 连续运行并核验代理误差、持仓覆盖度与数据披露时效后，再评估是否接入实时行情；需用户确认，不自动升级。</li></ul>' +
        '<div class="mf-note" style="margin-top:12px"><b>数据纪律：</b>不伪造官方净值，不用 0 回填净值，不把影子估算写成官方估值；所有输出标注 shadow。</div></div>';
      h += '<div class="mf-card"><div class="mf-h2" style="margin-bottom:8px">多基金架构说明</div><ul class="mf-bullets">' + (MF.notes || []).map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul></div>';
    }
    h += '</div>';
    return h;
  }

  function recentTable(f, n) {
    var s = f.series;
    if (!s || !s.dates || !s.dates.length) return '<div class="mf-note">暂无回测序列。</div>';
    var rows = [], len = s.dates.length;
    for (var i = len - 1; i >= Math.max(0, len - (n || 6)); i--) {
      if (!has(s.pred_g4[i])) continue;
      var err = has(s.pred_g4[i]) && has(s.ret[i]) ? s.pred_g4[i] - s.ret[i] : null;
      rows.push('<tr><td class="mf-date">' + esc(s.dates[i]) + '</td><td class="num">' + num(s.nav[i], 4) + '</td><td class="num ' + cls(s.ret[i]) + '">' + pct(s.ret[i], 2) + '</td><td class="num ' + cls(s.pred_g4[i]) + '">' + pct(s.pred_g4[i], 2) + '</td><td class="num mf-col-opt">' + pct(s.pred_port[i], 2) + '</td><td class="num ' + cls(err) + '">' + (has(err) ? sg(err, 2) + 'pp' : '—') + '</td><td class="num mf-col-opt ' + cls(s.bench_ret[i]) + '">' + pct(s.bench_ret[i], 2) + '</td></tr>');
    }
    if (!rows.length) return '<div class="mf-note">暂无预测明细。</div>';
    return '<div class="mf-table-wrap"><table class="mf-table mf-recent"><thead><tr><th class="mf-date">日期</th><th class="num">官方净值</th><th class="num">实际涨跌</th><th class="num">影子 G4</th><th class="num mf-col-opt">组合基线</th><th class="num">误差</th><th class="num mf-col-opt">基准代理</th></tr></thead><tbody>' + rows.join('') + '</tbody></table></div>';
  }

  window.__mfTab = function (t) {
    curTab = t; render();
    try { root.scrollTo({ top: 0, behavior: 'instant' }); } catch (e) { root.scrollTop = 0; }
  };

  /* ---------- 渲染与路由 ---------- */
  function render() {
    var r = parseRoute();
    if (r.view === 'legacy') {
      root.hidden = true; root.setAttribute('aria-hidden', 'true');
      document.body.classList.remove('mf-open');
      entry.hidden = false;
      return;
    }
    if (r.view === 'fund' && curCode !== r.code) { curTab = 'overview'; curCode = r.code; }
    if (r.view === 'home') curCode = null;
    root.hidden = false; root.setAttribute('aria-hidden', 'false');
    document.body.classList.add('mf-open');
    entry.hidden = true;
    root.innerHTML = r.view === 'home' ? renderHome() : renderFund(MAP[r.code]);
  }

  window.addEventListener('hashchange', render);
  render();
})();
