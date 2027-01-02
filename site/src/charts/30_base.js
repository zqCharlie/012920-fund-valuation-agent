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

