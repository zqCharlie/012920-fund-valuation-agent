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
