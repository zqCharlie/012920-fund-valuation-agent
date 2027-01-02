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

