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

