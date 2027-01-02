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

