/* V3.3 基金估值观测台：单一外壳 + 共享观测台引擎；012920 / 539002 / 002891 同壳同 8 视图。 */
(function () {
  var THEME_KEY = 'fund_console_theme';
  var BP_MOBILE = 640, BP_TABLET = 1023;
  function isMobile() { return window.matchMedia('(max-width:' + BP_MOBILE + 'px)').matches; }
  function isTablet() { return window.matchMedia('(max-width:' + BP_TABLET + 'px)').matches; }
  var VIEWS = [
    { id: 'overview', label: '基金概览', sub: '主推估算、近期核对与模型表现' },
    { id: 'today', label: '今日实时', sub: '目标净值日累计估算与 24 小时走势' },
    { id: 'live', label: '上日收盘', sub: '上一交易日收盘估算与归因' },
    { id: 'manager', label: '经理研究', sub: '基金经理公开档案与在管产品' },
    { id: 'backtest', label: '回测验证', sub: '逐日对账与模型对比' },
    { id: 'adjust', label: '模型调整', sub: '模型对比、滚动系数与预测台账' },
    { id: 'fund', label: '基金档案', sub: '合同要点、季报持仓与大事记' },
    { id: 'rules', label: '规则方法', sub: '口径、公式、监管依据与边界' }
  ];
  var VIDS = VIEWS.map(function (x) { return x.id; });
  var VLABEL = {};
  VIEWS.forEach(function (x) { VLABEL[x.id] = x.label; });
  var NAV_GROUPS = [
    { label: '看盘', ids: ['overview', 'today', 'live'] },
    { label: '研究', ids: ['manager', 'backtest', 'adjust'] },
    { label: '资料', ids: ['fund', 'rules'] }
  ];
  var ICON = {
    all: '<rect x="3.5" y="3.5" width="7" height="7" rx="2"/><rect x="13.5" y="3.5" width="7" height="7" rx="2"/><rect x="3.5" y="13.5" width="7" height="7" rx="2"/><rect x="13.5" y="13.5" width="7" height="7" rx="2"/>',
    overview: '<path d="M4.5 17.5a8 8 0 1 1 15 0"/><line x1="12" y1="17.5" x2="16.4" y2="10.5"/><circle cx="12" cy="17.5" r="1.25" fill="currentColor" stroke="none"/>',
    today: '<circle cx="12" cy="12" r="8.5"/><polyline points="12 7 12 12 15.5 14"/>',
    live: '<polyline points="3 12 8 12 11 5.5 14 18.5 17 12 21 12"/>',
    backtest: '<line x1="6" y1="20" x2="6" y2="12"/><line x1="12" y1="20" x2="12" y2="5"/><line x1="18" y1="20" x2="18" y2="14"/><line x1="3" y1="20" x2="21" y2="20"/>',
    adjust: '<line x1="4" y1="6" x2="20" y2="6"/><circle cx="9" cy="6" r="2.2"/><line x1="4" y1="12" x2="20" y2="12"/><circle cx="15" cy="12" r="2.2"/><line x1="4" y1="18" x2="20" y2="18"/><circle cx="7.5" cy="18" r="2.2"/>',
    fund: '<path d="M4 19.5V5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><line x1="8" y1="7.5" x2="15" y2="7.5"/>',
    rules: '<rect x="4.5" y="3" width="15" height="18" rx="3"/><line x1="8.5" y1="8.5" x2="15.5" y2="8.5"/><line x1="8.5" y1="12.5" x2="15.5" y2="12.5"/><line x1="8.5" y1="16.5" x2="12.5" y2="16.5"/>',
    manager: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c0-3.5 3-5.5 7-5.5s7 2 7 5.5"/>',
    settings: '<circle cx="12" cy="12" r="3.1"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.88l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.88-.34 1.7 1.7 0 0 0-1 1.55V21a2 2 0 1 1-4 0v-.09a1.7 1.7 0 0 0-1.1-1.55 1.7 1.7 0 0 0-1.88.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.88 1.7 1.7 0 0 0-1.55-1H3a2 2 0 1 1 0-4h.09a1.7 1.7 0 0 0 1.55-1.1 1.7 1.7 0 0 0-.34-1.88l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.88.34h.08a1.7 1.7 0 0 0 1-1.55V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1 1.55 1.7 1.7 0 0 0 1.88-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.88v.08a1.7 1.7 0 0 0 1.55 1H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.55 1z"/>',
    theme: '<circle cx="12" cy="12" r="9"/><circle cx="8.4" cy="10" r="1.15" fill="currentColor" stroke="none"/><circle cx="12" cy="7.7" r="1.15" fill="currentColor" stroke="none"/><circle cx="15.6" cy="10" r="1.15" fill="currentColor" stroke="none"/><path d="M12 21a2.3 2.3 0 0 0 0-4.6c-1.1 0-1.6-.7-1.6-1.5 0-1 .8-1.7 2-1.7H15a6 6 0 0 0 6-6"/>'
  };

  var THEMES = [
    { id: 'forest', name: '松林台账', en: 'Forest Ledger', desc: '暖纸底色、深松绿与黄铜刻度，平面编辑排版与细线表格，像一本长期使用的研究台账。', tags: ['编辑排版', '纸张质感', '经典'],
      themeColor: '#F2F3EF',
      preview: { bg: '#F2F3EF', surface: '#FFFFFF', rail: '#17281F', accent: '#1E5D4A', accent2: '#D1A55A', ink: '#17201B', up: '#B84638', down: '#1C765A', line: '#DCE1DA' },
      accents: { '012920': '#1E5D4A', '539002': '#7A5A2E', '002891': '#2F5D8A' } },
    { id: 'midnight', name: '极夜霓虹', en: 'Midnight Neon', desc: '深空蓝黑网格上悬浮半透明霓虹玻璃面板，荧光青与洋红交织，呈现夜间盯盘的科技终端。', tags: ['玻璃拟态', '霓虹光效', '暗色科技'],
      themeColor: '#070C14',
      preview: { bg: '#070C14', surface: '#0F1A28', rail: '#0A1320', accent: '#37E0CC', accent2: '#FF6B81', ink: '#E8F2FF', up: '#FF6B81', down: '#34D8A0', line: '#1E3248' },
      accents: { '012920': '#37E0CC', '539002': '#F4C15A', '002891': '#6D9BFF' } },
    { id: 'glacier', name: '冰川蓝', en: 'Glacier Blue', desc: '冷白与钴蓝构成的冰感界面，毛玻璃面板、透光描边与 3D 悬浮阴影，清爽而有层次。', tags: ['毛玻璃', '3D 悬浮', '清透冷色'],
      themeColor: '#EDF4FC',
      preview: { bg: '#EDF4FC', surface: '#FFFFFF', rail: '#EAF2FB', accent: '#155EEF', accent2: '#7CC4FF', ink: '#0A1D36', up: '#D64545', down: '#0F8F70', line: '#D2E1F1' },
      accents: { '012920': '#155EEF', '539002': '#C26A1B', '002891': '#0E8F8F' } },
    { id: 'ember', name: '暖砂赤陶', en: 'Ember Sand', desc: '暖砂底色配赤陶与深棕侧栏，立体黏土卡片、柔和内凹与按压按钮，像可触摸的桌面工具。', tags: ['黏土 3D', '暖色立体', '柔和触感'],
      themeColor: '#F6EFE5',
      preview: { bg: '#F6EFE5', surface: '#FFFBF4', rail: '#2B1E17', accent: '#B9512B', accent2: '#3E748E', ink: '#2B1C13', up: '#C33E33', down: '#2E7D5B', line: '#E7D7C5' },
      accents: { '012920': '#B04A26', '539002': '#8A6A2F', '002891': '#3E6E8E' } },
    { id: 'aurora', name: '极光紫晶', en: 'Aurora Violet', desc: '浅紫极光渐变之上叠加虹彩毛玻璃与流光描边，深邃紫栏配青蓝高光，呈现未来感数据工作台。', tags: ['极光渐变', '玻璃拟态', '未来感'],
      themeColor: '#F3F0FB',
      preview: { bg: '#F3F0FB', surface: '#FFFFFF', rail: '#1E1640', accent: '#6A48F5', accent2: '#59D8FF', ink: '#1B1534', up: '#E04B6B', down: '#138E79', line: '#DDD4F2' },
      accents: { '012920': '#6A48F5', '539002': '#B66B1F', '002891': '#0E8FA8' } },
    { id: 'obsidian', name: '曜石液态', en: 'Obsidian Flow', desc: '黑曜石底色叠加液态金属玻璃、斜向拉丝与冷银高光，酸性青柠点亮关键数据，暗色科技感更克制锋利。', tags: ['液态玻璃', '金属拉丝', '暗色科技'],
      themeColor: '#08090C',
      preview: { bg: '#08090C', surface: '#12151C', rail: '#0B0D11', accent: '#D6FF4B', accent2: '#6FE7FF', ink: '#F2F4F8', up: '#FF6B72', down: '#3ED9AD', line: '#222833' },
      accents: { '012920': '#D6FF4B', '539002': '#6FE7FF', '002891': '#F1C35A' } },
    { id: 'swiss', name: '瑞士网格', en: 'Swiss Grid', desc: '米白纸面与坐标网格之上，用黑墨描边、直角模块和硬边投影建立秩序，克莱因蓝与橙红作高对比强调。', tags: ['网格纸面', '新粗野主义', '硬边 3D'],
      themeColor: '#F3EFE4',
      preview: { bg: '#F3EFE4', surface: '#FFFDF7', rail: '#F8F4E9', accent: '#1D4ED8', accent2: '#FF5A1F', ink: '#121212', up: '#D92D20', down: '#0B7A63', line: '#CFC8B7' },
      accents: { '012920': '#1D4ED8', '539002': '#D9480F', '002891': '#0B7A63' } }
  ];
  var DEFAULT_THEME = 'glacier';
  function themeMeta(id) { for (var i = 0; i < THEMES.length; i++) if (THEMES[i].id === id) return THEMES[i]; for (var j = 0; j < THEMES.length; j++) if (THEMES[j].id === DEFAULT_THEME) return THEMES[j]; return THEMES[0]; }
  function currentThemeId() {
    var id = '';
    try { id = localStorage.getItem(THEME_KEY) || ''; } catch (e) { id = ''; }
    if (!id) id = document.documentElement.getAttribute('data-theme') || '';
    for (var i = 0; i < THEMES.length; i++) if (THEMES[i].id === id) return id;
    return DEFAULT_THEME;
  }
  function currentThemeMeta() { return themeMeta(currentThemeId()); }
  function themeFundAccent(code) {
    var th = currentThemeMeta();
    return (th.accents && th.accents[String(code)]) || '#155EEF';
  }
  function cssVar(name, fallback) {
    try { var v = getComputedStyle(document.documentElement).getPropertyValue(name).trim(); return v || fallback; } catch (e) { return fallback; }
  }
  function themeChartColors() {
    var defs = ['#1E5D4A', '#B84638', '#2F5D8A', '#99661D', '#7A5A2E', '#6C7A72'], out = [];
    for (var i = 1; i <= 6; i++) out.push(cssVar('--chart-' + i, defs[i - 1]));
    return out;
  }
  function applyTheme(id, persist) {
    var th = themeMeta(id);
    document.documentElement.setAttribute('data-theme', th.id);
    setMetaTag('name', 'theme-color', th.themeColor);
    if (persist) { try { localStorage.setItem(THEME_KEY, th.id); } catch (e) { /* ignore */ } }
    try { document.documentElement.style.setProperty('--acc', themeFundAccent('012920')); } catch (e) { /* ignore */ }
    var chip = document.getElementById('v3-theme-chip-name');
    if (chip) chip.textContent = th.name;
  }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function isNum(v) { return v != null && v !== '' && !isNaN(Number(v)); }
  function n(v, d) {
    if (!isNum(v)) return '—';
    return Number(v).toFixed(d == null ? 2 : d);
  }
  function cls(v) {
    if (!isNum(v)) return '';
    var x = Number(v);
    return x > 0 ? 'up' : (x < 0 ? 'down' : '');
  }
  function pct(v, d) {
    if (!isNum(v)) return '<span class="v3-mut">—</span>';
    var x = Number(v), s = (x > 0 ? '+' : '') + x.toFixed(d == null ? 2 : d) + '%';
    return '<span class="' + (x > 0 ? 'up' : (x < 0 ? 'down' : 'v3-mut')) + '">' + s + '</span>';
  }
  function plainPct(v, d) {
    if (!isNum(v)) return '—';
    var x = Number(v); return (x > 0 ? '+' : '') + x.toFixed(d == null ? 2 : d) + '%';
  }
  function bigPct(v, d) {
    if (!isNum(v)) return '—';
    var x = Number(v); return (x > 0 ? '+' : '') + x.toFixed(d == null ? 2 : d) + '%';
  }
  function errTxt(v, d) {
    if (!isNum(v)) return '—';
    var x = Number(v); return (x > 0 ? '+' : '') + x.toFixed(d == null ? 2 : d) + 'pp';
  }
  function numOrNull(v) { if (v == null || v === '') return null; var x = Number(v); return isNaN(x) ? null : x; }
  function compNames(champ) {
    var keep = [['m2', 'M2'], ['g3', 'G3'], ['g4', 'G4'], ['g5', 'G5']];
    var ch = String(champ || '').toLowerCase();
    return keep.filter(function (x) { return x[0] !== ch; }).map(function (x) { return x[1]; }).join(' / ');
  }
  function shortTs(s) { return String(s || '').replace('T', ' ').slice(5, 16); }
  function md(s) { return String(s || '').slice(5, 10); }
  function fmtTs(s) {
    if (!s) return '—';
    var t = String(s).replace('T', ' ');
    return t.slice(0, 16);
  }
  function qBadge(q) {
    var lv = q || 'warning';
    var txt = lv === 'good' ? '质量良好' : (lv === 'poor' ? '质量较差' : '质量需关注');
    return '<span class="v3-badge v3-q-' + esc(lv) + '">' + txt + '</span>';
  }
  function qualityTag(q) {
    var map = { ok: ['good', '正常'], prev_close: ['warning', '昨收'], proxy: ['warning', '代理'], stale: ['warning', '陈旧'], closed_zero: ['closed', '休市计 0'], missing: ['poor', '缺失'] };
    var x = map[q] || ['warning', q || '—'];
    return '<span class="v3-badge v3-q-' + x[0] + '">' + esc(x[1]) + '</span>';
  }
  function phaseShort(phase, label) {
    if (label) { var first = String(label).split('·')[0].trim(); if (first) return first; }
    var m = { closed: '休市', live: '交易中', pre: '盘前', post: '盘后', overnight_wait: '待披露' };
    return m[phase] || phase || '—';
  }
  function setMetaTag(attr, key, val) {
    var m = document.querySelector('meta[' + attr + '="' + key + '"]');
    if (m) m.setAttribute('content', val || '');
  }
  function setSiteMeta(title, desc, appTitle) {
    document.title = title;
    setMetaTag('name', 'description', desc);
    setMetaTag('property', 'og:title', title);
    setMetaTag('property', 'og:description', desc);
    setMetaTag('name', 'apple-mobile-web-app-title', appTitle || '基金估值观测台');
  }
  function setHomeMeta() {
    setSiteMeta('基金估值观测台',
      '基金估值观测台（012920 / 539002 / 002891）：横向对比主推模型、实时估值、收盘估值与收益误差，统一入口查看三只基金。研究估算，非官方净值。',
      '基金估值观测台');
  }
  function setFundMeta(code, view) {
    var f = findFund(code) || {};
    var nm = f.short || f.name || code;
    var label = VLABEL[view] || view || '基金概览';
    setSiteMeta(code + ' ' + nm + ' · ' + label + ' · 基金估值观测台',
      code + ' ' + nm + ' 基金估值观测台 · ' + label + '：今日实时、上日收盘、回测验证、模型调整、基金档案与规则方法。研究估算，非官方净值，不构成投资建议。',
      '基金估值观测台');
  }
  function phBadge(p) {
    return '<span class="v3-badge ' + (p && p.is_live ? 'v3-b-live' : 'v3-b-closed') + '">' + esc(phaseShort((p && p.phase) || 'closed', (p && p.phase_label) || '')) + '</span>';
  }
  function fundCardHtml(f) {
    var live = f.live || {};
    var href = fundHref(f.code, 'overview');
    var champ = f.champion || '—';
    var mainP = isNum(f.live_main_pct) ? f.live_main_pct : (isNum(f.live_g4) ? f.live_g4 : live.g4_pct);
    var estN = isNum(f.live_est_nav_main) ? f.live_est_nav_main : live.est_nav_g4;
    var lvDate = f.live_valuation_date || '';
    var lvTime = f.live_snapshot_at || '';
    var eodP = isNum(f.eod_main_pct) ? f.eod_main_pct : null;
    var eodN = isNum(f.eod_est_nav_main) ? f.eod_est_nav_main : null;
    var eodDate = f.eod_valuation_date || '';
    var eodTime = f.eod_frozen_at || '';
    var phase = phaseShort(f.live_phase || live.phase || 'closed', f.live_phase_label || '');
    var q = f.quality || 'good';
    var maeTxt = isNum(f.mae) ? Number(f.mae).toFixed(3) + '<em>pp</em>' : '—';
    var maeSmall = (isNum(f.mae_n) ? ('n=' + f.mae_n) : '样本数 —') + (isNum(f.hit) ? (' · 命中 ' + (Number(f.hit) * 100).toFixed(1) + '%') : '');
    var usable = isNum(f.usable_pct) ? (Number(f.usable_pct).toFixed(1).replace(/\.0$/, '') + '<em>%</em>') : '—';
    var proxy = isNum(f.proxy_pct) ? (Number(f.proxy_pct).toFixed(1).replace(/\.0$/, '') + '%') : '—';
    var miss = isNum(f.missing_pct) ? (Number(f.missing_pct).toFixed(1).replace(/\.0$/, '') + '%') : '—';
    var navRet = isNum(f.nav_ret_pct) ? pct(f.nav_ret_pct, 2) : '';
    var qTip = '可用行情覆盖 ' + (isNum(f.usable_pct) ? f.usable_pct + '%' : '—') + '；代理权重 ' + proxy + '；缺失权重 ' + miss;
    return '<a class="v3-fund-card" href="' + href + '" style="--acc:' + esc(themeFundAccent(f.code)) + '" aria-label="进入 ' + esc(f.code + ' ' + (f.short || f.name || '')) + ' 基金概览">' +
      '<div class="v3-fund-top"><span class="v3-fund-code">' + esc(f.code) + '</span><span class="v3-badge">主推 ' + esc(champ) + '</span></div>' +
      '<h3>' + esc(f.short || f.name || f.code) + '</h3>' +
      '<div class="v3-fund-kv">' +
        '<div><span>实时估值</span><b class="v3-fund-pct ' + cls(mainP) + '">' + plainPct(mainP, 2) + '</b><small>估算净值 ' + n(estN, 4) + '</small><small class="v3-fund-time">估值日 ' + esc(lvDate || '—') + '</small><small class="v3-fund-time">快照 ' + esc(fmtTs(lvTime)) + '</small></div>' +
        '<div><span>收盘估值</span><b class="v3-fund-pct ' + cls(eodP) + '">' + plainPct(eodP, 2) + '</b><small>估算净值 ' + n(eodN, 4) + '</small><small class="v3-fund-time">估值日 ' + esc(eodDate || '—') + '</small><small class="v3-fund-time">冻结 ' + esc(fmtTs(eodTime)) + '</small></div>' +
      '</div>' +
      '<div class="v3-fund-official"><span class="v3-fo-label">官方净值</span><b>' + n(f.nav, 4) + '</b><span class="v3-fo-meta">' + esc(f.nav_date || '—') + (navRet ? (' · ' + navRet) : '') + '</span></div>' +
      '<div class="v3-fund-stats">' +
        '<div><span>全样本 MAE</span><b>' + maeTxt + '</b><small>' + esc(maeSmall) + '</small></div>' +
        '<div><span>实时覆盖</span><b>' + usable + '</b><small>代理 ' + esc(proxy) + ' · 缺失 ' + esc(miss) + '</small></div>' +
      '</div>' +
      '<div class="v3-fund-foot"><span class="v3-fund-state" title="' + esc(qTip) + '">' + qBadge(q) + '<span class="v3-fund-phase">' + esc(phase) + '</span></span><span>进入基金概览 →</span></div></a>';
  }

  function viewFundsHome() {
    var latestNav = '', latestDate = '';
    var labels = [], st = { ok: 0, info: 0, warn: 0 }, codes = [];
    MANIFEST.forEach(function (f) {
      codes.push(String(f.code));
      if (String(f.nav_date || '') >= latestDate) { latestDate = String(f.nav_date || ''); latestNav = String(f.code); }
      if (f.live_phase_label && labels.indexOf(f.live_phase_label) < 0) labels.push(f.live_phase_label);
      var ds = f.data_status || 'ok';
      if (ds === 'ok') st.ok += 1; else if (ds === 'info') st.info += 1; else st.warn += 1;
    });
    var phaseTxt = labels.length === 1 ? labels[0] : (labels.length > 1 ? '各基金时段不同，见卡片' : '—');
    var freshTxt = st.ok === MANIFEST.length ? (MANIFEST.length + ' 只全部最新') : (st.ok + ' 只最新' + (st.info ? (' · ' + st.info + ' 只正常时滞') : '') + (st.warn ? (' · ' + st.warn + ' 只待更新') : ''));
    var html = '<section class="summary v3-home-hero"><div class="summary-main">' +
      '<div class="eyebrow"><span>基金估值观测台</span><span>·</span><span>研究估算，非官方净值</span></div>' +
      '<div class="headline-row"><div class="headline">' + MANIFEST.length + '</div><div class="headline-sub"><b>只基金 · 一处看清</b><span>' + esc(codes.join(' · ')) + '</span></div></div></div>' +
      '<div class="summary-side">' +
      '<div class="kv"><span>官方净值最新</span><b>' + esc(latestDate || '—') + '</b></div>' +
      '<div class="kv"><span>实时状态</span><b>' + esc(phaseTxt) + '</b></div>' +
      '<div class="kv"><span>数据状态</span><b>' + esc(freshTxt) + '</b></div>' +
      '<div class="kv"><span>估算口径</span><b>各自主推模型 · 结果仅供参考</b></div></div></section>';
    html += '<div class="v3-fund-grid">' + MANIFEST.map(fundCardHtml).join('') + '</div>';
    var guide = [
      ['01', '选择基金', '在总览页直接点击基金卡片进入；进入基金后，用右上角“切换基金”可保留当前视图切换，侧栏的“总览”入口可回到本页。'],
      ['02', '看盘与研究', '每只基金都有 8 个页面：基金概览看主推模型与近期核对；今日实时 / 上日收盘看盘中与收盘估算；经理研究、回测验证、模型调整、基金档案、规则方法按需查阅。'],
      ['03', '指标与边界', '卡片同时展示实时估值与收盘估值，并标注估值日、快照/冻结时间，两者都按该基金的主推模型展示。“全样本 MAE”越小表示历史估算越接近官方净值；“实时覆盖 / 代理”为可用行情与代理行情占持仓权重的比例。官方净值以基金管理人披露为准。']
    ];
    html += '<div class="v3-sec-head"><h2>使用说明</h2><span>选择基金 → 查看页面 → 核对口径</span></div>' +
      '<div class="v3-grid3 v3-guide-grid">' + guide.map(function (x) {
        return '<section class="fig v3-card v3-guide-card"><div class="v3-guide-top"><span class="v3-guide-num">' + esc(x[0]) + '</span><h3>' + esc(x[1]) + '</h3></div><p class="v3-p">' + esc(x[2]) + '</p></section>';
      }).join('') + '</div>';
    return html;
  }

  function themeSwatchesHtml() {
    return '<span class="v3-mini-swatches" aria-hidden="true">' + THEMES.map(function (th) {
      return '<i style="background:linear-gradient(135deg,' + th.preview.accent + ' 0 52%,' + th.preview.rail + ' 52% 100%)"></i>';
    }).join('') + '</span>';
  }

  function themePreviewHtml(th) {
    var p = th.preview;
    var style = '--tp-bg:' + p.bg + ';--tp-surface:' + p.surface + ';--tp-rail:' + p.rail + ';--tp-accent:' + p.accent + ';--tp-accent-2:' + p.accent2 + ';--tp-ink:' + p.ink + ';--tp-up:' + p.up + ';--tp-down:' + p.down + ';--tp-line:' + p.line + ';';
    return '<span class="v3-tp v3-tp-' + esc(th.id) + '" style="' + style + '" aria-hidden="true">' +
      '<span class="v3-tp-rail"><span class="v3-tp-logo"></span><span class="v3-tp-nav on"></span><span class="v3-tp-nav"></span><span class="v3-tp-nav"></span><span class="v3-tp-nav dim"></span></span>' +
      '<span class="v3-tp-main">' +
        '<span class="v3-tp-top"><span class="v3-tp-title"></span><span class="v3-tp-pill"></span></span>' +
        '<span class="v3-tp-hero"><span class="v3-tp-kicker"></span><span class="v3-tp-big"></span><span class="v3-tp-sub"></span></span>' +
        '<span class="v3-tp-cards"><span><i></i><b class="v3-tp-down"></b></span><span><i></i><b class="v3-tp-up"></b></span><span><i></i><b class="v3-tp-acc"></b></span></span>' +
        '<span class="v3-tp-chart"><svg viewBox="0 0 180 40" preserveAspectRatio="none"><polyline class="v3-tp-line" points="0,31 18,25 36,28 54,16 72,21 90,11 108,17 126,8 144,13 162,6 180,10"/><polyline class="v3-tp-line2" points="0,35 18,30 36,25 54,23 72,18 90,17 108,14 126,14 144,11 162,12 180,12"/></svg></span>' +
      '</span></span>';
  }

  function viewSettings() {
    var th = currentThemeMeta();
    return '<div class="v3-settings-wrap">' +
      '<div class="v3-settings-head"><h2>外观与偏好</h2></div>' +
      '<div class="v3-settings-list">' +
        '<a class="v3-setting-row" href="#/settings/theme">' +
          '<span class="v3-setting-ico">' + iconSvg('theme') + '</span>' +
          '<span class="v3-setting-main"><b>主题样式</b></span>' +
          '<span class="v3-setting-value">' + themeSwatchesHtml() + '<b>' + esc(th.name) + '</b></span>' +
          '<span class="v3-setting-arrow">进入 →</span>' +
        '</a>' +
      '</div>' +
    '</div>';
  }

  function viewThemeSettings() {
    var curId = currentThemeId(), cur = currentThemeMeta();
    var cards = THEMES.map(function (th) {
      var on = th.id === curId;
      return '<button type="button" class="v3-theme-card' + (on ? ' on' : '') + '" data-theme-id="' + esc(th.id) + '" aria-pressed="' + (on ? 'true' : 'false') + '" aria-label="' + esc((on ? '当前主题：' : '切换到 ') + th.name + '（' + th.en + '）') + '">' +
        themePreviewHtml(th) +
        '<span class="v3-theme-body">' +
          '<span class="v3-theme-head"><b>' + esc(th.name) + '</b><em>' + esc(th.en) + '</em></span>' +
          '<span class="v3-theme-desc">' + esc(th.desc) + '</span>' +
          '<span class="v3-theme-tags">' + th.tags.map(function (t) { return '<i>' + esc(t) + '</i>'; }).join('') + '</span>' +
          '<span class="v3-theme-pick"><span class="v3-theme-radio"></span>' + (on ? '当前使用' : '切换到此主题') + '</span>' +
        '</span>' +
      '</button>';
    }).join('');
    return '<div class="v3-theme-wrap">' +
      '<div class="v3-theme-bar"><a class="btn btn-sm v3-back-btn" href="#/settings">← 返回设置</a><span class="v3-theme-current">当前主题：<b id="v3-theme-current-name">' + esc(cur.name) + '</b></span></div>' +
      '<div class="v3-theme-grid">' + cards + '</div>' +
    '</div>';
  }

  function bindThemeSettings(scope) {
    var cards = scope.querySelectorAll('.v3-theme-card');
    cards.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var id = btn.getAttribute('data-theme-id');
        var th = themeMeta(id);
        applyTheme(id, true);
        cards.forEach(function (b) {
          var on = b === btn;
          b.classList.toggle('on', on);
          b.setAttribute('aria-pressed', on ? 'true' : 'false');
          var pick = b.querySelector('.v3-theme-pick');
          if (pick) pick.innerHTML = '<span class="v3-theme-radio"></span>' + (on ? '当前使用' : '切换到此主题');
        });
        var nameEl = document.getElementById('v3-theme-current-name');
        if (nameEl) nameEl.textContent = th.name;
        var chip = document.getElementById('v3-theme-chip-name');
        if (chip) chip.textContent = th.name;
        var foot = document.getElementById('rail-foot');
        if (foot) { var lines = foot.querySelectorAll('div'); if (lines.length) lines[lines.length - 1].textContent = '主题 ' + th.name; }
      });
    });
  }


  var MANIFEST = window.__V3_MANIFEST__ || [];
  var GZ = window.__V3_GZ__ || {};
  var PAY = window.__FUND_DATA__ = window.__FUND_DATA__ || {};
  var decoder = window.__DECODE__ = window.__DECODE__ || { cache: {}, errors: {}, pending: {} };
  function decodeErrorOf(code) { return decoder.errors[String(code)] || ''; }
  var lastFundCode = '012920', lastKey = '', railExpanded = true;
  try { railExpanded = localStorage.getItem('railExpanded') !== '0'; } catch (e) { railExpanded = true; }

  function iconSvg(id) {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (ICON[id] || ICON.overview) + '</svg>';
  }
  function findFund(code) {
    for (var i = 0; i < MANIFEST.length; i++) if (String(MANIFEST[i].code) === String(code)) return MANIFEST[i];
    return null;
  }
  function fundHref(code, view) {
    var v = (view && VIDS.indexOf(view) >= 0) ? view : 'overview';
    return String(code) === '012920' ? ('#/' + v) : ('#/fund/' + code + '/' + v);
  }
  function applyTheme(id, persist) {
    var th = themeMeta(id);
    document.documentElement.setAttribute('data-theme', th.id);
    setMetaTag('name', 'theme-color', th.themeColor);
    if (persist) { try { localStorage.setItem(THEME_KEY, th.id); } catch (e) { /* ignore */ } }
    try { document.documentElement.style.setProperty('--acc', themeFundAccent('012920')); } catch (e) { /* ignore */ }
    var chip = document.getElementById('v3-theme-chip-name');
    if (chip) chip.textContent = th.name;
  }
  function globalMenuHtml(homeOn, settingsOn) {
    var h = '<div class="nav-group"><span class="nav-label">总览</span><a class="v3-nav-multi' + (homeOn ? ' on' : '') + '" href="#/funds" title="总览" aria-label="总览"' + (homeOn ? ' aria-current="page"' : '') + '>' + iconSvg('all') + '<span class="lb">总览</span></a></div>';
    return h;
  }
  function settingsGroupHtml(active) {
    return '<div class="nav-group"><span class="nav-label">系统</span><a href="#/settings" title="设置" aria-label="设置" class="' + (active ? 'on' : '') + '"' + (active ? ' aria-current="page"' : '') + '>' + iconSvg('settings') + '<span class="lb">设置</span></a></div>';
  }
  function navHtml(code, active, settingsActive, homeActive) {
    var h = globalMenuHtml(!!homeActive);
    h += NAV_GROUPS.map(function (g) {
      return '<div class="nav-group"><span class="nav-label">' + esc(g.label) + '</span>' + g.ids.map(function (id) {
        var v = null; VIEWS.forEach(function (x) { if (x.id === id) v = x; });
        if (!v) return '';
        return '<a href="' + fundHref(code, id) + '" title="' + esc(v.label) + '" aria-label="' + esc(v.label) + '"' + (!homeActive && id === active ? ' aria-current="page" class="on"' : '') + '>' + iconSvg(id) + '<span class="lb">' + esc(v.label) + '</span></a>';
      }).join('') + '</div>';
    }).join('');
    h += settingsGroupHtml(!!settingsActive);
    return h;
  }
  function fillSwitch(code, view) {
    var wrap = document.getElementById('fund-switch');
    if (!wrap) return;
    var f = findFund(code);
    var nameEl = wrap.querySelector('.fs-name'), codeEl = wrap.querySelector('.fs-code');
    if (nameEl) nameEl.textContent = f ? (f.alias || f.short || f.name || code) : '切换基金';
    if (codeEl) codeEl.textContent = code || '';
    var menu = document.getElementById('fund-menu');
    if (!menu) return;
    menu.innerHTML = MANIFEST.map(function (x) {
      var on = String(x.code) === String(code);
      var small = '主推 ' + (x.champion || '—') + ' · 净值 ' + n(x.nav, 4) + (x.nav_date ? (' · ' + x.nav_date) : '');
      return '<a class="v3-sw-item' + (on ? ' on' : '') + '" href="' + fundHref(x.code, view) + '" data-code="' + esc(x.code) + '" role="menuitem"><span class="v3-sw-item-code">' + esc(x.code) + '</span><span class="v3-sw-item-main"><b>' + esc(x.short || x.name || x.code) + '</b><small>' + esc(small) + '</small></span></a>';
    }).join('') + '<a class="v3-sw-item v3-sw-home" href="#/funds" role="menuitem"><span class="v3-sw-item-main"><b>总览</b><small>三只基金横向对比与使用说明</small></span></a>';
  }
  var __railLastFocus = null;
  function trapTab(container, e) {
    if (e.key !== 'Tab' || !container) return;
    var f = container.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])');
    if (!f.length) return;
    var first = f[0], last = f[f.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    else if (!container.contains(document.activeElement)) { e.preventDefault(); first.focus(); }
  }
  function setRailOpen(open) {
    var on = !!open, body = document.body;
    var ro = document.getElementById('rail-open');
    var rail = document.getElementById('rail');
    var main = document.querySelector('.main');
    if (on) {
      if (body.classList.contains('rail-open')) return;
      __railLastFocus = document.activeElement;
      body.classList.add('rail-open');
      if (rail) { rail.setAttribute('role', 'dialog'); rail.setAttribute('aria-modal', 'true'); rail.setAttribute('aria-label', '主导航'); }
      if (main) main.setAttribute('aria-hidden', 'true');
      if (ro) ro.setAttribute('aria-expanded', 'true');
      setTimeout(function () { if (!rail) return; var first = rail.querySelector('a[href],button:not([disabled])'); if (first) first.focus(); }, 30);
    } else {
      body.classList.remove('rail-open');
      if (rail) { rail.removeAttribute('role'); rail.removeAttribute('aria-modal'); }
      if (main) main.removeAttribute('aria-hidden');
      if (ro) ro.setAttribute('aria-expanded', 'false');
      var back = __railLastFocus || ro;
      __railLastFocus = null;
      if (back && back.focus) { try { back.focus(); } catch (e) {} }
    }
  }
  function applyRailCollapse() {
    var mob = isTablet();
    var home = document.body.classList.contains('v3-home-mode');
    document.body.classList.toggle('rail-collapsed', !mob && !home && !railExpanded);
    var b = document.getElementById('rail-toggle');
    if (b) {
      b.setAttribute('aria-expanded', railExpanded ? 'true' : 'false');
      b.setAttribute('aria-label', railExpanded ? '折叠导航' : '展开导航');
    }
  }
  function playViewEnter(el) {
    if (!el) return;
    try { if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return; } catch (e) { /* ignore */ }
    el.classList.remove('view-enter');
    void el.offsetWidth;
    el.classList.add('view-enter');
    el.addEventListener('animationend', function cleanup() { el.classList.remove('view-enter'); el.removeEventListener('animationend', cleanup); });
  }
  function rememberFund(code) {
    if (!code || !findFund(code)) return;
    lastFundCode = String(code);
    try { localStorage.setItem('lastFundCode', lastFundCode); } catch (e) { /* ignore */ }
  }
  function route() {
    var h = location.hash || '#/funds';
    if (h === '#' || h === '#/' || h === '#/funds' || h === '#/funds/') return { page: 'funds' };
    var ms = h.match(/^#\/settings(?:\/([a-z-]+))?\/?$/);
    if (ms) return { page: ms[1] === 'theme' ? 'settings-theme' : 'settings' };
    var m = h.match(/^#\/fund\/(\d+)(?:\/([a-z]+))?/);
    if (m) {
      var code = m[1], v = m[2] || 'overview';
      if (VIDS.indexOf(v) < 0) v = 'overview';
      return { page: 'fund', code: code, view: v };
    }
    var m2 = h.match(/^#\/?([a-z]+)/);
    var v2 = (m2 && VIDS.indexOf(m2[1]) >= 0) ? m2[1] : 'overview';
    return { page: 'fund', code: '012920', view: v2 };
  }
  function renderHome() {
    setHomeMeta();
    document.body.classList.add('v3-home-mode'); document.body.classList.remove('rail-open');
    var fsw = document.getElementById('fund-switch'); if (fsw) fsw.style.display = 'none';
    var ctx = lastFundCode; if (!findFund(ctx)) ctx = '012920';
    document.getElementById('nav').innerHTML = navHtml(ctx, '', false, true);
    document.getElementById('page-title').textContent = '总览';
    document.getElementById('page-sub').textContent = '三只基金横向对比与使用说明';
    var latestBuilt = '';
    MANIFEST.forEach(function (f) { if (String(f.nav_date || '') > latestBuilt) latestBuilt = String(f.nav_date || ''); });
    var phaseSet = [];
    MANIFEST.forEach(function (f) { var ph = phaseShort(f.live_phase, f.live_phase_label); if (phaseSet.indexOf(ph) < 0) phaseSet.push(ph); });
    document.getElementById('chips').innerHTML = '<span class="tb-status"><span class="dot"></span>' + MANIFEST.length + ' 只基金<span class="sep"></span>净值 ' + esc(latestBuilt || '—') + '<span class="sep"></span>' + esc(phaseSet.length === 1 ? phaseSet[0] : '时段不同') + '</span>';
    document.getElementById('rail-foot').innerHTML = '<div><span class="dot" style="background:var(--green-2)"></span>' + MANIFEST.length + ' 只基金 · 8 个视图</div><div>点击卡片进入基金</div><div>净值最新 ' + esc(latestBuilt || '—') + '</div><div>主题 ' + esc(currentThemeMeta().name) + '</div>';
    document.getElementById('view').innerHTML = viewFundsHome();
    document.getElementById('foot').innerHTML = '<b>基金估值观测台</b> · 研究估算，<b>不是官方净值</b>，不构成投资建议；官方净值以基金管理人披露为准。<br>数据：基金合同与定期报告、东方财富 / 新浪行情、国家外汇管理局。版本 ' + (window.__APP_VERSION__ || 'V3.3.4') + '';
    applyRailCollapse();
    if (lastKey !== 'funds') { lastKey = 'funds'; window.scrollTo(0, 0); playViewEnter(document.getElementById('view')); }
  }
  function renderSettings(r) {
    var isTheme = r.page === 'settings-theme';
    document.body.classList.remove('v3-home-mode', 'rail-open');
    var fsw = document.getElementById('fund-switch'); if (fsw) fsw.style.display = '';
    var ctx = 012920; // keep clean default context in settings
    document.getElementById('nav').innerHTML = navHtml('012920', '', true, false);
    fillSwitch('012920', 'overview');
    document.getElementById('page-title').textContent = isTheme ? '主题样式' : '设置';
    document.getElementById('page-sub').textContent = '';
    var curTheme = currentThemeMeta();
    document.getElementById('chips').innerHTML = '<span class="tb-status"><span class="dot"></span>当前主题 <b id="v3-theme-chip-name">' + esc(curTheme.name) + '</b></span>';
    var view = document.getElementById('view');
    view.innerHTML = isTheme ? viewThemeSettings() : viewSettings();
    if (isTheme) bindThemeSettings(view);
    document.getElementById('rail-foot').innerHTML = '<div><span class="dot" style="background:var(--green-2)"></span>本地设置 · 自动保存</div><div>主题 ' + esc(currentThemeMeta().name) + '</div>';
    document.getElementById('foot').innerHTML = '<b>基金估值观测台</b> · 研究估算，<b>不是官方净值</b>，不构成投资建议；官方净值以基金管理人披露为准。<br>数据：基金合同与定期报告、东方财富 / 新浪行情、国家外汇管理局。版本 ' + (window.__APP_VERSION__ || 'V3.3.4') + '';
    setSiteMeta((isTheme ? '主题样式 · 设置' : '设置') + ' · 基金估值观测台', '基金估值观测台设置：调整界面主题样式与视觉风格，共 ' + THEMES.length + ' 套主题。', '基金估值观测台');
    applyRailCollapse();
    var sk = 'settings:' + r.page;
    if (lastKey !== sk) { lastKey = sk; window.scrollTo(0, 0); playViewEnter(view); }
  }
  function renderFund(r) {
    document.body.classList.remove('v3-home-mode', 'rail-open');
    var fsw = document.getElementById('fund-switch'); if (fsw) fsw.style.display = '';
    if (findFund(r.code)) rememberFund(r.code);
    if (!window.__ConsoleCore || !window.__ConsoleCore.ready) { requestAnimationFrame(function () { renderFund(r); }); return; }
    document.documentElement.style.setProperty('--acc', themeFundAccent(r.code));
    fillSwitch(r.code, r.view);
    window.__ConsoleCore.show(r.code, r.view);
    // app.js 已生成 8 视图导航；这里补 总览 + 设置 分组并同步激活态
    document.getElementById('nav').innerHTML = navHtml(r.code, r.view, false, false);
    // 侧栏底部补主题信息
    var rf = document.getElementById('rail-foot');
    if (rf && rf.innerHTML.indexOf('主题 ') < 0) rf.insertAdjacentHTML('beforeend', '<div>主题 ' + esc(currentThemeMeta().name) + '</div>');
    applyRailCollapse();
    var curKey = 'fund:' + r.code + ':' + r.view;
    if (lastKey !== curKey) { lastKey = curKey; window.scrollTo(0, 0); playViewEnter(document.getElementById('view')); }
  }
  function render() {
    var r = route();
    if (r.page === 'funds') return renderHome();
    if (r.page === 'settings' || r.page === 'settings-theme') return renderSettings(r);
    if (!window.__ConsoleCore || !window.__ConsoleCore.ready) { requestAnimationFrame(render); return; }
    if (r.code !== '012920' && !PAY[r.code]) {
      var err = decodeErrorOf(r.code);
      document.getElementById('page-title').textContent = err ? '数据加载失败' : '加载中…';
      document.getElementById('page-sub').textContent = '';
      if (err) {
        document.getElementById('view').innerHTML = '<div class="v3-notice" role="alert">数据解压失败：' + esc(err) + ' <button class="btn" type="button" onclick="location.reload()">重新加载</button></div>';
      } else {
        document.getElementById('view').innerHTML = '<div class="v3-notice" role="status" aria-live="polite">正在加载基金数据…</div>';
        decodeOne(r.code).then(function () { render(); });
      }
      return;
    }
    renderFund(r);
  }
  function expandPayload(d) {
    if (!d || !d._slim) return d;
    var s = d.series || {};
    function r4(v) { return Math.round(v * 10000) / 10000; }
    if (!s.ret && s.nav) {
      s.ret = s.nav.map(function (v, i) {
        if (i === 0 || v === null || v === undefined || !s.nav[i - 1]) return null;
        return r4((v / s.nav[i - 1] - 1) * 100);
      });
    }
    if (!s.benchRet && s.bench) {
      s.benchRet = s.bench.map(function (v, i) {
        if (i === 0 || v === null || v === undefined || !s.bench[i - 1] || v === s.bench[i - 1]) return null;
        return r4((v / s.bench[i - 1] - 1) * 100);
      });
    }
    var pn = d.panel || {};
    if (pn.models && pn.dates) {
      ['m3', 'm4', 'm5'].forEach(function (k) { if (!pn.models[k]) pn.models[k] = new Array(pn.dates.length).fill(null); });
    }
    return d;
  }
  function decodeOne(code) {
    code = String(code);
    if (code === '012920' || !GZ[code]) return Promise.resolve();
    if (PAY[code]) return Promise.resolve();
    if (decoder.pending[code]) return decoder.pending[code];
    decoder.pending[code] = new Promise(function (resolve) {
      function done(txt) {
        try { PAY[code] = expandPayload(JSON.parse(txt)); decoder.errors[code] = ''; resolve(true); }
        catch (e) { decoder.errors[code] = e && e.message ? e.message : String(e); resolve(false); }
      }
      try {
        var bin = atob(GZ[code] || '');
        var bytes = new Uint8Array(bin.length);
        for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        if (window.DecompressionStream && window.Response) {
          var stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
          new Response(stream).text().then(done, function (e) { decoder.errors[code] = e && e.message ? e.message : String(e); resolve(false); });
        } else if (window.pako && window.pako.ungzip) {
          done(window.pako.ungzip(bytes, { to: 'string' }));
        } else {
          decoder.errors[code] = '浏览器不支持数据解压（缺少 DecompressionStream / pako）';
          resolve(false);
        }
      } catch (e) { decoder.errors[code] = e && e.message ? e.message : String(e); resolve(false); }
    });
    return decoder.pending[code];
  }
  function decodeAll() {
    return Promise.all(Object.keys(GZ).map(decodeOne));
  }
  function prefetchRest() {
    setTimeout(function () {
      var run = function () { Object.keys(GZ).forEach(function (c) { if (!PAY[c]) decodeOne(c); }); };
      if (window.requestIdleCallback) window.requestIdleCallback(run, { timeout: 2500 }); else run();
    }, 1200);
  }
  function init() {
    try { lastFundCode = localStorage.getItem('lastFundCode') || '012920'; } catch (e) { lastFundCode = '012920'; }
    if (!findFund(lastFundCode)) lastFundCode = '012920';
    var ro = document.getElementById('rail-open');
    if (ro) ro.addEventListener('click', function (e) { e.preventDefault(); setRailOpen(!document.body.classList.contains('rail-open')); });
    var veil = document.getElementById('rail-veil');
    if (veil) veil.addEventListener('click', function () { setRailOpen(false); });
    var rt = document.getElementById('rail-toggle');
    if (rt) rt.addEventListener('click', function () {
      railExpanded = !railExpanded;
      try { localStorage.setItem('railExpanded', railExpanded ? '1' : '0'); } catch (e) {}
      applyRailCollapse();
      if (location.hash && location.hash.indexOf('#/fund') === 0 || (location.hash && VIDS.indexOf(location.hash.replace(/^#\//, '').split('/')[0]) >= 0)) {
        setTimeout(function () { if (window.__ConsoleCore) window.__ConsoleCore.render(); }, 260);
      }
    });
    var sw = document.getElementById('fund-switch');
    if (sw) {
      var btn = sw.querySelector('.v3-sw-btn');
      if (btn) btn.addEventListener('click', function (e) {
        e.stopPropagation();
        var open = sw.classList.toggle('open');
        btn.setAttribute('aria-expanded', open ? 'true' : 'false');
      });
    }
    document.addEventListener('click', function () {
      var sw2 = document.getElementById('fund-switch');
      if (sw2 && sw2.classList.contains('open')) { sw2.classList.remove('open'); var b = sw2.querySelector('.v3-sw-btn'); if (b) b.setAttribute('aria-expanded', 'false'); }
    });
    var nv = document.getElementById('nav');
    if (nv) nv.addEventListener('click', function (e) {
      var t = e.target; while (t && t !== nv && t.tagName !== 'A') t = t.parentNode;
      if (t && t.tagName === 'A' && ((isTablet() || document.body.classList.contains('v3-home-mode')))) setRailOpen(false);
    });
    document.addEventListener('keydown', function (e) {
      var modal = document.getElementById('gn-full');
      if (e.key === 'Escape' || e.key === 'Esc') {
        if (modal && !modal.hidden) { if (window.__gnClose) window.__gnClose(); else modal.hidden = true; return; }
        var sw2 = document.getElementById('fund-switch');
        if (sw2 && sw2.classList.contains('open')) { sw2.classList.remove('open'); var sb = sw2.querySelector('.v3-sw-btn'); if (sb) { sb.setAttribute('aria-expanded', 'false'); sb.focus(); } return; }
        if (document.body.classList.contains('rail-open')) { setRailOpen(false); return; }
      }
      if (e.key === 'Tab') {
        if (modal && !modal.hidden) { trapTab(modal, e); return; }
        if (document.body.classList.contains('rail-open')) { trapTab(document.getElementById('rail'), e); return; }
      }
    });
    window.addEventListener('resize', function () { applyRailCollapse(); });
    applyTheme(currentThemeId(), false);
    window.addEventListener('hashchange', render);
    // S2-13 懒解压：总览/设置与 012920 首屏不等待新基金数据；仅目标基金按需解压，空闲时预取其余
    var r0 = route();
    if (r0.page === 'funds' || r0.page.indexOf('settings') === 0) { render(); prefetchRest(); }
    else if (r0.code && r0.code !== '012920') { render(); decodeOne(r0.code).then(function () { render(); prefetchRest(); }); }
    else { render(); prefetchRest(); }
    // S2-07 未手动选主题时跟随系统深浅色
    try {
      var mq = window.matchMedia('(prefers-color-scheme: dark)');
      mq.addEventListener && mq.addEventListener('change', function () { if (window.__applySystemScheme) { window.__applySystemScheme(); applyTheme(currentThemeId(), false); if (window.__ConsoleCore) window.__ConsoleCore.render(); } });
    } catch (e) {}
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
