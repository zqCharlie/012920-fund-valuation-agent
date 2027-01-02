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

