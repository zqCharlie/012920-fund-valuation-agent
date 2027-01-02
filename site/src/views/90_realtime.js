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
        + '<span class="tag" style="background:' + r.bg + '">' + r.tag + '</span>'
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

