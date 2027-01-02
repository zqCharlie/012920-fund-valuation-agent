  /* ============================================================
     7. 视图：模型调整
     ============================================================ */
  function gnGovBlock() {
    var gov = GN.gov;
    if (!gov) return '';
    var g6 = gov.g6 || {}, mon = gov.monitor || {}, reg = gov.registry || [], lb = gov.lockbox || {};
    var wl = g6.weights_last || {};
    var wrows = Object.keys(wl).map(function (k) { return '<tr><td class="l">' + k + '</td><td>' + fn(wl[k], 1) + '%</td></tr>'; }).join('');
    var g6m = g6.metrics || {};
    var sigMap = g6.significance || {};
    var sigKey = Object.keys(sigMap)[0] || 'G6_vs_G4';
    var sig = sigMap[sigKey] || {};
    var sigDm = sig.dm || sig;
    var regRows = reg.map(function (r) {
      var st = r.status || '';
      var col = st.indexOf('champion') === 0 ? 'var(--q-good-bg);color:var(--q-good-fg)' : (st.indexOf('challenger') === 0 ? 'var(--q-warn-bg);color:var(--q-warn-fg)' : 'var(--paper-2);color:var(--ink-2)');
      return '<tr><td class="l t"><b>' + r.model + '</b> ' + r.name + ' <span class="sm">' + r.params + '</span></td><td class="l sm">' + r.effective_from + ' · ' + (r.version || '') + '</td><td><span class="tag" style="' + tagStyle(col) + '">' + st + '</span></td><td class="l sm">' + (r.approval_status || r.note || '') + (r.evidence ? ' · 依据：' + r.evidence : '') + '</td></tr>';
    }).join('');
    var ms = mon.status || {};
    var dot = function (x) { return x === 'red' ? 'var(--up)' : (x === 'yellow' ? 'var(--amber)' : 'var(--green)'); };
    var thr = mon.thresholds || {};
    var monStats = '<div class="stats stats-4">'
      + '<div class="stat"><div class="k"><i class="dot" style="background:' + dot(ms.mae) + '"></i> 20 日滚动 MAE</div><div class="v">' + fn(mon.rolling20_mae_pp, 3) + ' pp</div><div class="s">黄 ' + fn(thr.mae_yellow, 2) + ' / 红 ' + fn(thr.mae_red, 2) + '</div></div>'
      + '<div class="stat"><div class="k"><i class="dot" style="background:' + dot(ms.bias) + '"></i> 20 日平均偏差</div><div class="v">' + epp(mon.rolling20_bias_pp, 3) + '</div><div class="s">黄 &gt;' + fn(thr.bias_yellow, 2) + ' / 红 &gt;' + fn(thr.bias_red, 2) + '</div></div>'
      + '<div class="stat"><div class="k"><i class="dot" style="background:' + dot(ms.streak) + '"></i> 连续同向误差</div><div class="v">' + (mon.same_sign_streak || 0) + ' 天</div><div class="s">黄 &gt;' + (thr.streak_yellow || 6) + ' / 红 &gt;' + (thr.streak_red || 8) + '</div></div>'
      + '<div class="stat"><div class="k">综合状态</div><div class="v">' + ({ ok: '正常', yellow: '关注', red: '告警' }[ms.overall] || '—') + '</div><div class="s">回滚点：G4 v1</div></div>'
      + '</div>';

    var al = gov.alert_log || [], ac = gov.alert_config || {}, ap = gov.approval_log || [];
    var alr = al.slice(-3).map(function (x) { return '<tr><td class="l">' + x.checked_at + '</td><td class="l">' + x.overall + '</td><td>' + fn(x.mae, 3) + '</td><td>' + (x.delivery || '') + (String(x.external_delivery).toLowerCase() === 'false' ? '（未外发）' : '') + '</td></tr>'; }).join('');

    var html = '';
    html += foldSec('G6 在线专家集成（影子）', '未显著优于 G4 · 不替换主推', '<div class="g g-main">'
      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">指标</th><th>值</th></tr></thead><tbody>'
      + '<tr><td class="l">有效样本 / MAE</td><td>' + (g6m.n || '—') + ' 日 / <b>' + fn(g6m.mae, 3) + 'pp</b></td></tr>'
      + '<tr><td class="l">RMSE / 偏差</td><td>' + fn(g6m.rmse, 3) + ' / ' + fn(g6m.bias, 3) + 'pp</td></tr>'
      + '<tr><td class="l">方向命中 / ±0.5pp<span class="sm">（walk-forward 回放）</span></td><td>' + fn(g6m.hit * 100, 1) + '% / ' + fn(g6m['within_0.5pp'] * 100, 1) + '%</td></tr>'
      + '<tr><td class="l">G6 vs 主推（DM p）</td><td>' + fn(sigDm.dm_stat, 2) + ' · p=' + fn(sigDm.p_value, 3) + '</td></tr>'
      + '</tbody></table></div><div class="tbl-foot">G6 在公共样本上未显著优于 G4，保留为主推挑战者（影子）。需 ≥60 个有效估值日 + DM/bootstrap 显著 + 人工确认。</div></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">G6 最新专家权重</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">专家</th><th>权重</th></tr></thead><tbody>' + wrows + '</tbody></table></div></div>'
      + '</div>', false);

    html += foldSec('监控告警与模型登记', '监测日 ' + (mon.as_of || '—') + ' · 主推 ' + (mon.model || ''), monStats
      + (thr.note ? '<div class="note" style="margin:8px 0 4px">' + thr.note + ' · 触发排查顺序：' + (mon.triage_order || []).join(' → ') + '</div>' : '')
      + '<div class="tbl-wrap mt"><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">模型</th><th>生效日 / 版本</th><th>状态</th><th class="l">审批 / 说明</th></tr></thead><tbody>' + regRows + '</tbody></table></div></div>'
      + (lb.rule ? '<div class="note" style="margin-top:8px"><b>2027 lockbox：</b>' + lb.rule + '</div>' : '')
      + '<div class="tbl-wrap mt"><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">告警检查</th><th>状态</th><th>20 日 MAE</th><th class="l">通道/投递</th></tr></thead><tbody>' + (alr || '<tr><td colspan="4" class="l t">暂无</td></tr>') + '</tbody></table></div>'
      + '<div class="tbl-foot">告警通道：本地文件日志已启用；邮件/webhook 未配置（不伪造外发）。' + (ac.note ? ' ' + ac.note : '') + ' 审批流水 ' + ap.length + ' 条，模型登记历史 ' + ((gov.registry_history || []).length) + ' 条；G4/G7 状态为「研究口径系统复核通过；待人工签署」。</div></div>', false);

    html += foldSec('周度复盘与误差归因树', gov.weekly_review ? '自动生成' : '尚未生成', '<div class="note" style="white-space:pre-wrap;line-height:1.8">' + (gov.weekly_review || '尚未生成') + '</div>', false);
    return html;
  }

  function viewAdjustGeneric() {
    var champArr = (P.models && P.models[CHAMP]) || [];
    var m20 = metrics(champArr, P.y, N - 20, N - 1) || {};
    var m60 = metrics(champArr, P.y, N - 60, N - 1) || {};
    var learn = (LIVE.learning || []).slice();
    var l0 = learn.length ? learn[learn.length - 1] : null;
    var gl = GN.live || {};
    var lock = (GN.gov && GN.gov.lockbox) || {};
    var rules = D.rules || {};
    var h = healthModuleHtml();
    h += statStrip([
      { k: '最近一次误差回写', v: l0 ? epp(l0.err, 3) : '—', s: l0 ? l0.date.slice(5) + ' · 实际 ' + pct(l0.y) + ' · ' + championShort() + ' ' + pct(l0.main) : '—' },
      { k: '权重生效日（目标净值日）', v: String(M.live_date || '').slice(5), s: '冻结参数 W=' + ((rules.model_profile || {}).W || 20) + ' · LAG=' + ((rules.model_profile || {}).LAG || 2) + ' · ' + championLabel() },
      { k: championShort() + ' 滚动 MAE', v: fn(m20.mae, 3) + ' pp', s: '近 20 日 · 近 60 日 ' + fn(m60.mae, 3) + 'pp' + (has(m20.mae) && has(m60.mae) ? ' · ' + (m20.mae <= m60.mae ? '近期更准' : '近期走弱') : '') },
      { k: '人工干预', v: '0 次', s: '主推预测全部由脚本按冻结参数自动生成' }
    ], 'stats-4');

    // 系数演化 + 主推 vs 实际
    h += '<section class="sec"><div class="sec-h"><h3>主推模型与滚动系数演化</h3><span class="meta">G4 校准系数 · ' + championShort() + ' 预测 vs 实际 · 默认近一月</span></div>'
      + '<div class="g g-2">'
      + '<figure class="fig"><div class="fig-h"><span class="cap">G4 滚动校准系数</span><span class="note">alpha / beta / gamma · 来自 model_panel</span></div><div id="c-adj-coef" class="chart h260"></div></figure>'
      + '<figure class="fig"><div class="fig-h"><span class="cap">主推预测 vs 当日实际（近 30 日）</span><span class="note">' + championLabel() + ' · 单位 %</span></div><div id="c-adj-main" class="chart h260"></div></figure>'
      + '</div></section>';

    // 模型成绩单
    var order = ['G1_M1合同基准代理', 'G2_M2前十大穿透', 'M3_纯因子', 'M4_因子+信号', 'M5_在线集成', 'G3_全持仓核心', 'G4_两段校准', 'G5_标准化岭', 'G6_在线专家集成'];
    var mainCn = KEY2CN_MAP[CHAMP] || '';
    var msAdj = metricSample((GN.metrics || {})[mainCn] || (GN.metrics || {})['G4_两段校准'] || (GN.metrics || {})['G5_标准化岭']) || GN.sample || {};
    var mrows = order.map(function (k) {
      var x = (GN.metrics || {})[k] || {};
      if (x.unavailable || !has(x.mae)) {
        return '<tr class="mut-row"><td class="l t">' + k.replace('_', ' · ') + ' <span class="v3-badge">暂无指标</span></td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td class="l t sm">当前数据未提供该模型指标</td></tr>';
      }
      return '<tr class="' + (k === mainCn ? 'hl' : '') + '"><td class="l t">' + k.replace('_', ' · ') + (k === mainCn ? ' <span class="v3-badge v3-b-main">主推</span>' : '') + '</td>'
        + '<td>' + fn(x.mae, 3) + '</td><td>' + fn(x.rmse, 3) + '</td><td>' + (has(x.hit) ? fn(x.hit * 100, 1) + '%' : '—') + '</td><td>' + fn(x.corr, 3) + '</td><td>' + (has(x.n) ? x.n : '—') + '</td>'
        + '<td class="l t sm">' + (k === mainCn ? '当前主推：目标净值日以冻结参数生成正式预测' : (k.indexOf('G') === 0 ? (k.indexOf('G6') === 0 ? 'challenger，参与同口径对比' : '对照模型，参与回测对比') : '基础模型')) + '</td></tr>';
    }).join('');
    h += '<section class="sec"><div class="sec-h"><h3>模型成绩单</h3><span class="meta">评价期 ' + (msAdj.start || '—') + ' → ' + (msAdj.end || '—') + ' · n=' + (msAdj.n || '—') + '</span></div>'
      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">模型</th><th>MAE</th><th>RMSE</th><th>方向命中<small style="font-weight:400"> · walk-forward 回放</small></th><th>相关</th><th>n</th><th class="l">说明</th></tr></thead><tbody>' + mrows + '</tbody></table></div>'
      + '<div class="tbl-foot">' + championLabel() + ' 为当前冻结主推（lockbox 起始 ' + (lock.start || rules.lockbox_start || '—') + '）。M3 / M4 / M5 / G6 均已建模并纳入同口径对比；G6 为 challenger，G7 提供区间，不改变主推。</div></div>'
      + foldSec('调整规则：误差如何进入下一次预测', '冻结参数 · 不自动改参 · 不碰 2027 lockbox', '<ul class="bullets">'
        + '<li><b>冻结参数</b>：W=' + ((rules.model_profile || {}).W || 20) + '，LAG=' + ((rules.model_profile || {}).LAG || 2) + '，因子集 ' + (((rules.model_profile || {}).factors || []).join(' / ') || '—') + '，主推 ' + championLabel() + '；参数在 lockbox 期内保持不变。</li>'
        + '<li><b>误差回写</b>：官方净值披露后按估值日回填预测台账，记录误差用于事后复核；冻结期内不自动重训、不自动修改冻结参数。</li>'
        + '<li><b>权重漂移</b>：持仓权重按季报/中报/年报快照与净值漂移；季报公告前沿用旧快照，公告后生效。</li>'
        + '<li><b>复盘入口</b>：回测验证页可按区间、模型切换查看逐日对账；模型调整不改变历史预测。</li>'
        + '</ul>', false)
      + '</section>';

    // 最近 10 日
    var rows10 = [];
    for (var i = Math.max(0, N - 10); i < N; i++) {
      var pv = champArr[i], yy = P.y[i], er = (has(pv) && has(yy)) ? pv - yy : null;
      rows10.push('<tr><td class="l">' + P.dates[i] + '</td>'
        + ORDER.map(function (k) { return '<td class="' + cls(P.models[k][i]) + '">' + pct(P.models[k][i]) + '</td>'; }).join('')
        + '<td class="' + cls(pv) + '"><b>' + pct(pv) + '</b></td><td class="' + cls(yy) + '">' + pct(yy) + '</td><td>' + epp(er, 3) + '</td></tr>');
    }
    h += foldSec('最近 10 个交易日：各模型预测与实际', '单位 % · ' + P.dates[Math.max(0, N - 10)] + ' → ' + P.dates[N - 1],
      '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl"><thead><tr><th>日期</th>' + ORDER.map(function (k) { return '<th>' + MS[k] + '</th>'; }).join('') + '<th>' + championShort() + '（主推）</th><th>当日实际</th><th>偏差</th></tr></thead><tbody>' + rows10.join('') + '</tbody></table></div></div>', false);

    // 台账（S1-05 三态：replay / shadow / live_freeze；真实前瞻固定置顶，回放默认折叠）
    var LG = LIVE.ledger || [];
    var LSUM = LIVE.ledger_summary || { n: LG.length, backfilled: 0, pending: 0, pending_dates: [] };
    function ledgerRow(r) {
      var ev = ledgerEvidenceOf(r);
      var isLive = ev === 'live_freeze';
      var sc = isLive ? '<span class="pflag live">真实前瞻</span>' : (ev === 'shadow' ? '<span class="pflag shadow">影子</span>' : '<span class="pflag replay">回放</span>');
      var st = r.status === 'pending' ? '<span class="pflag pending">待回填</span>' : '<span class="pflag done">已回填</span>';
      var mainVal = has(r.main) ? r.main : (r.champ === 'M2' ? null : r.g4);
      return '<tr class="' + (r.status === 'pending' ? 'pendrow' : '') + '"><td class="l">' + r.d + '</td><td>' + sc + '</td>'
        + '<td class="l t sm">' + (isLive ? (String(r.created || '').slice(5, 16).replace('T', ' ') + (r.snap ? ' ' + r.snap : '')) : '固定回放') + '</td>'
        + '<td>' + fn(r.anchor, 4) + (r.anchor_d ? '<span class="sm"> ' + String(r.anchor_d).slice(5) + '</span>' : '') + '</td>'
        + '<td><b class="' + cls(mainVal) + '">' + pct(mainVal) + '</b><span class="sm"> ' + r.champ + '</span></td>'
        + '<td>' + st + '</td><td class="' + cls(r.y) + '">' + pct(r.y) + '</td><td>' + epp(r.err, 3) + '</td>'
        + '<td class="l t sm">V3-' + r.champ + (r.snap ? ' · ' + r.snap : '') + '</td></tr>';
    }
    var liveLedger = LG.filter(function (r) { return ledgerEvidenceOf(r) === 'live_freeze'; });
    var histLedger = LG.filter(function (r) { return ledgerEvidenceOf(r) !== 'live_freeze'; });
    var liveRows = liveLedger.map(ledgerRow).join('');
    var histRows = histLedger.slice(0, 45).map(ledgerRow).join('');
    var lh = '台账 ' + LSUM.n + ' 条 · 已回填 ' + LSUM.backfilled + ' · 待回填 ' + LSUM.pending
      + (LSUM.pending_dates && LSUM.pending_dates.length ? '（' + LSUM.pending_dates.join('、') + ' 出官方净值后回填）' : '')
      + ' · ' + ledgerEvidenceNote(LSUM);
    var ledgerHeadTbl = '<thead><tr><th>估值日</th><th>来源</th><th class="l">预测冻结 / 快照</th><th>锚定净值</th><th>主推估算</th><th>状态</th><th>实际</th><th>偏差</th><th class="l">版本 / 快照</th></tr></thead>';
    h += '<section class="sec"><div class="sec-h"><h3>预测台账</h3><span class="meta">' + lh + '</span></div>'
      + ledgerForwardBanner(LG, LSUM)
      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">' + ledgerHeadTbl
      + '<tbody>' + (liveRows || '<tr><td colspan="9" class="l t">暂无真实前瞻冻结记录</td></tr>') + '</tbody></table></div>'
      + '<div class="tbl-foot">真实前瞻 = 按预注册协议在估值日冻结的 live_freeze 记录，官方净值披露后按目标日精确回填；重复执行幂等。</div></div>'
      + foldSec('历史回放与影子记录（replay / shadow，默认折叠）', ledgerEvidenceNote(LSUM) + ' · 最近 45 条', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
        + ledgerHeadTbl
        + '<tbody>' + (histRows || '<tr><td colspan="9" class="l t">暂无</td></tr>') + '</tbody></table></div>'
        + '<div class="tbl-foot">回放 = 历史 model_panel 补齐（walk-forward 回放）；影子 = 非预注册实时记录；均仅展示台账结构与误差分布，不纳入真实前瞻评估。</div></div>', false)
      + '</section>';

    // 模型登记与 lockbox
    var lockRule = '<div class="kv-grid">'
      + '<div class="kv"><span>主推模型</span><b>' + championLabel() + '（' + ((lock.version || rules.lockbox_version) || 'V3') + '）</b></div>'
      + '<div class="kv"><span>Lockbox 起始</span><b>' + (lock.start || rules.lockbox_start || '—') + '</b></div>'
      + '<div class="kv"><span>冻结参数</span><b>W=' + ((rules.model_profile || {}).W || 20) + ' · LAG=' + ((rules.model_profile || {}).LAG || 2) + '</b></div>'
      + '<div class="kv"><span>费率口径</span><b>年化 ' + fn((rules.fee_annual || 0.014) * 100, 2) + '% · 自然日/365</b></div>'
      + '</div><div class="note" style="margin-top:9px">2027 lockbox 期内不修改冻结参数、不更改主推；M3 / M4 / M5 / G6 已建模并纳入验证，G6 为 challenger、G7 提供区间；经理研究作为独立研究层展示。</div>';
    h += foldSec('模型登记与 2027 lockbox', '冻结版本 ' + ((lock.version || rules.lockbox_version) || 'V3') + ' · ' + (lock.start || rules.lockbox_start || '—') + ' 起', lockRule, false);

    return {
      html: h,
      mount: function () {
        mountHealthModule(document.getElementById('view'));
        var cd = P.coef || {};
        var ckeys = Object.keys(cd);
        var cnames = { g4_alpha: 'alpha', g4_beta: 'beta' };
        var cols = [aChartColor(1, '#226B5A'), C.navy, C.amber, C.indigo, C.red];
        if (ckeys.length) {
          chart('c-adj-coef', {
            animation: false, textStyle: { fontFamily: FONT },
            tooltip: Object.assign({ trigger: 'axis', confine: true, valueFormatter: function (v) { return has(v) ? Number(v).toFixed(4) : '—'; } }, TIPBASE),
            legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
            grid: { left: 6, right: 14, top: 32, bottom: 44, containLabel: true },
            xAxis: axCat(P.dates), yAxis: axVal({ scale: true }), dataZoom: zoomCfg(P.dates),
            series: ckeys.map(function (k, j) {
              return { name: cnames[k] || k.replace(/^g4_/, ''), type: 'line', showSymbol: false, connectNulls: true, data: cd[k], lineStyle: { width: 1.5, color: cols[j % cols.length] }, itemStyle: { color: cols[j % cols.length] } };
            })
          });
        } else { var el = document.getElementById('c-adj-coef'); if (el) { el.className = 'v3-empty'; el.textContent = '暂无滚动系数序列'; } }
        var i0 = Math.max(0, N - 30);
        chainPush('c-adj-main', P.dates.slice(i0), [
          { name: '当日实际', data: P.y.slice(i0), color: C.navy },
          { name: championShort() + ' 预测', data: champArr.slice(i0), color: aChartColor(1, '#226B5A') }
        ]);
      }
    };
  }
  function chainPush(id, xs, defs) {
    var el = document.getElementById(id);
    if (!el) return;
    if (!window.echarts) { el.textContent = '图表库未加载（ECharts 离线）'; return; }
    var c = echarts.init(el);
    c.setOption({
      animation: false, textStyle: { fontFamily: FONT },
      tooltip: Object.assign({ trigger: 'axis', confine: true, valueFormatter: function (v) { return has(v) ? Number(v).toFixed(2) + '%' : '—'; } }, TIPBASE),
      legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
      grid: { left: 6, right: 14, top: 32, bottom: 12, containLabel: true },
      xAxis: axCat(xs), yAxis: axVal({ scale: true, axisLabel: { color: C.ink3, fontSize: 11, formatter: function (v) { return Number(v).toFixed(1) + '%'; } } }),
      series: defs.map(function (d) { return { name: d.name, type: 'line', showSymbol: false, data: d.data, lineStyle: { width: 1.8, color: d.color }, itemStyle: { color: d.color } }; })
    });
    CHARTS.push(c);
  }

  function viewAdjust() {
    if (!IS_LEGACY) return viewAdjustGeneric();
    var wNow = [LIVE.weights.e_m2 * 100, LIVE.weights.e_aug30 * 100, LIVE.weights.e_aug60 * 100, LIVE.weights.e_aug120 * 100];
    var PREV_I = Math.max(0, N - 6);
    var wPrev = [W.e_m2[PREV_I], W.e_aug30[PREV_I], W.e_aug60[PREV_I], W.e_aug120[PREV_I]];
    var EXP = [
      { key: 'e_m2', name: 'M2 持仓穿透', short: 'M2 穿透', desc: '季报前十大权重漂移 + 残差代理', color: C.teal, arr: P.models.m2 },
      { key: 'e_aug30', name: 'M4 · 30 日窗口', short: 'M4·30日', desc: '9 变量 NNLS，近 30 日拟合', color: C.indigo, arr: P.windows.w30 },
      { key: 'e_aug60', name: 'M4 · 60 日窗口', short: 'M4·60日', desc: '主窗口（M4 主口径）', color: C.amber, arr: P.windows.w60 },
      { key: 'e_aug120', name: 'M4 · 120 日窗口', short: 'M4·120日', desc: '长窗口，偏稳态', color: C.slate, arr: P.windows.w120 }
    ];
    var eStats = EXP.map(function (e, j) {
      var m20 = metrics(e.arr, P.y, N - 20, N - 1), m60 = metrics(e.arr, P.y, N - 60, N - 1);
      return { name: e.name, desc: e.desc, color: e.color, w: wNow[j], prev: wPrev[j], d: wNow[j] - wPrev[j], mae20: m20.mae, mae60: m60.mae };
    });
    var m5_20 = metrics(P.models.m5, P.y, N - 20, N - 1), m5_60 = metrics(P.models.m5, P.y, N - 60, N - 1);
    var learn = LIVE.learning || [];
    var l0 = learn.length ? learn[learn.length - 1] : null;

    var kpis = [
      ['最近一次误差回写', l0 ? epp(l0.err, 3) : '—', l0 ? l0.date.slice(5) + ' · 实际 ' + pct(l0.y) + ' · M5 ' + pct(l0.m5) + ' · EWMA |e| ' + fn(l0.ewma, 3) : ''],
      ['权重生效日', M.live_date.slice(5), 'M2 ' + fn(wNow[0], 1) + ' · W30 ' + fn(wNow[1], 1) + ' · W60 ' + fn(wNow[2], 1) + ' · W120 ' + fn(wNow[3], 1)],
      ['M5 滚动 MAE', fn(m5_20.mae, 3) + '<small>pp</small>', '20 日 · 60 日 ' + fn(m5_60.mae, 3) + 'pp · ' + (m5_20.mae <= m5_60.mae ? '近期更准' : '近期走弱')],
      ['人工干预', '0 <small>次</small>', '权重、β、信号全部由脚本自动写回']
    ].map(function (k) {
      return '<div class="kpi"><div class="l">' + k[0] + '</div><div class="v">' + k[1] + '</div><div class="s">' + k[2] + '</div></div>';
    }).join('');

    var expRows = eStats.map(function (e) {
      return '<tr><td class="l t"><span class="tag" style="' + tagStyle(e.color) + '">' + (e.name.indexOf('M2') === 0 ? 'M2' : 'M4') + '</span>' + e.name + '<span class="sm">' + e.desc + '</span></td>'
        + '<td>' + fn(e.w, 1) + '%</td><td>' + fn(e.prev, 1) + '%</td><td class="' + cls(e.d) + '">' + sg(e.d, 1) + 'pp</td>'
        + '<td>' + fn(e.mae20, 3) + '</td><td>' + fn(e.mae60, 3) + '</td></tr>';
    }).join('');
    expRows += '<tr class="hl"><td class="l t"><span class="tag" style="' + tagStyle(C.navy) + '">M5</span>M5 在线集成（合成）<span class="sm">4 专家加权结果</span></td><td>100%</td><td>—</td><td>—</td><td>' + fn(m5_20.mae, 3) + '</td><td>' + fn(m5_60.mae, 3) + '</td></tr>';

    var w10 = [];
    for (var i = N - 10; i < N; i++) {
      var e10 = LEARN[P.dates[i]] ? LEARN[P.dates[i]].err : (P.models.m5[i] - P.y[i]);
      w10.push('<tr><td class="l">' + P.dates[i] + '</td><td>' + fn(W.e_m2[i], 1) + '</td><td>' + fn(W.e_aug30[i], 1) + '</td><td>' + fn(W.e_aug60[i], 1) + '</td><td>' + fn(W.e_aug120[i], 1) + '</td><td class="' + cls(P.models.m5[i]) + '">' + pct(P.models.m5[i]) + '</td><td class="' + cls(P.y[i]) + '">' + pct(P.y[i]) + '</td><td>' + epp(e10, 3) + '</td></tr>');
    }
    // W6：预测台账（D1）—— 三态 replay / shadow / live_freeze；真实前瞻置顶，回放默认折叠
    var LG = LIVE.ledger || [];
    var LSUM = LIVE.ledger_summary || { n: LG.length, backfilled: 0, pending: 0, pending_dates: [] };
    function statusPill(st) {
      return st === 'pending'
        ? '<span class="pflag pending">待回填</span>'
        : '<span class="pflag done">已回填</span>';
    }
    function ledgerRow(r) {
      var ev = ledgerEvidenceOf(r);
      var isLive = ev === 'live_freeze';
      var sc = isLive ? '<span class="pflag live">真实前瞻</span>' : (ev === 'shadow' ? '<span class="pflag shadow">影子</span>' : '<span class="pflag replay">回放</span>');
      var when = isLive ? (String(r.created || '').slice(5, 16).replace('T', ' ') + (r.snap ? '<span class="sm"> ' + r.snap + '</span>' : '')) : '<span class="sm">固定回放</span>';
      var act = has(r.actual) ? '<span class="' + cls(r.actual) + '">' + pct(r.actual) + '</span>' : '<span class="sm">—</span>';
      return '<tr class="' + (r.status === 'pending' ? 'pendrow' : '') + '"><td class="l">' + r.d + '</td><td>' + sc + '</td><td class="l t sm">' + when + '</td>'
        + '<td>' + fn(r.anchor, 4) + (r.anchor_d ? '<span class="sm"> ' + String(r.anchor_d).slice(5) + '</span>' : '') + '</td>'
        + '<td>' + (has(r.g4) ? '<b class="' + cls(r.g4) + '">' + pct(r.g4) + '</b><span class="sm"> M5 ' + pct(r.m5) + '</span>' : pct(r.m5)) + '</td>'
        + '<td class="sm">' + (has(r.lo80) ? pct(r.lo80) + '~' + pct(r.hi80) : '—') + '</td>'
        + '<td>' + (r.conf || '—') + '</td><td>' + statusPill(r.status) + '</td>'
        + '<td>' + act + '</td><td>' + (has(r.errg4) ? epp(r.errg4, 3) : (has(r.err5) ? epp(r.err5, 3) : '—')) + '</td>'
        + '<td class="l t sm">' + (r.ver || '') + (r.asof ? ' · ' + String(r.asof).slice(5) : '') + '</td></tr>';
    }
    var liveLedger = LG.filter(function (r) { return ledgerEvidenceOf(r) === 'live_freeze'; });
    var histLedger = LG.filter(function (r) { return ledgerEvidenceOf(r) !== 'live_freeze'; });
    var liveRows = liveLedger.map(ledgerRow).join('');
    var histRows = histLedger.slice(0, 45).map(ledgerRow).join('');
    var ledgerHead = '台账 ' + LSUM.n + ' 条 · 已回填 ' + LSUM.backfilled + ' · 待回填 ' + LSUM.pending
      + (LSUM.pending && LSUM.pending_dates && LSUM.pending_dates.length ? '（' + LSUM.pending_dates.join('、') + ' 出官方净值后回填）' : '')
      + ' · ' + ledgerEvidenceNote(LSUM);
    var ledgerTblHead = '<thead><tr><th>估值日</th><th>来源</th><th class="l">预测冻结 / 快照</th><th>锚定净值</th><th>G4 主推（M5）</th><th>80% 区间</th><th>置信</th><th>状态</th><th>实际</th><th>偏差</th><th class="l">版本/快照</th></tr></thead>';
    var kpiHtml = statStrip([
      { k: '最近一次误差回写', v: l0 ? epp(l0.err, 3) : '—', s: l0 ? l0.date.slice(5) + ' · 实际 ' + pct(l0.y) + ' · M5 ' + pct(l0.m5) + ' · EWMA |e| ' + fn(l0.ewma, 3) : '' },
      { k: '权重生效日', v: M.live_date.slice(5), s: 'M2 ' + fn(wNow[0], 1) + ' · W30 ' + fn(wNow[1], 1) + ' · W60 ' + fn(wNow[2], 1) + ' · W120 ' + fn(wNow[3], 1) },
      { k: 'M5 滚动 MAE', v: fn(m5_20.mae, 3) + ' pp', s: '20 日 · 60 日 ' + fn(m5_60.mae, 3) + ' pp · ' + (m5_20.mae <= m5_60.mae ? '近期更准' : '近期走弱') },
      { k: '人工干预', v: '0 次', s: '权重、β、信号全部由脚本自动写回' }
    ], 'stats-4');

    var html = healthModuleHtml()
      + kpiHtml

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>专家权重与因子暴露演化</h3><span class="meta">M5 四专家权重 · 9 变量 β · 默认近一月</span></div>'
      + '  <div class="g g-2">'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">M5 四专家权重</span><span class="note">逆 EWMA 误差加权 · 半衰期 10 日 · 下限 3%</span></div>'
      + '      <div id="c-w" class="chart h260"></div></figure>'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">M4 因子暴露 β</span><span class="note">滚动 60 日 · 非负岭回归 λ=0.003</span></div>'
      + '      <div id="c-beta" class="chart h260"></div></figure>'
      + '  </div>'
      + '</section>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>专家成绩单</h3><span class="meta">权重与近 20 / 60 日 MAE</span></div>'
      + '  <div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
      + '    <thead><tr><th class="l">专家</th><th>最新权重</th><th>' + P.dates[PREV_I].slice(5) + '</th><th>变化</th><th>近 20 日 MAE</th><th>近 60 日 MAE</th></tr></thead>'
      + '    <tbody>' + expRows + '</tbody></table></div>'
      + '    <div class="tbl-foot">权重 = 1 / max(EWMA 均方误差, 1e-8)，截断下限 3% 后归一化；M5 的 MAE 为集成结果。</div></div>'
      + foldSec('学习方法：误差如何变成权重', 'EWMA · Hedge · 非负岭回归 · 权重漂移', '<div class="methods">'
        + '<div class="method"><div class="h">误差记忆 EWMA</div><div class="b">每个专家维护均方误差记忆 MSE ← λ·MSE + (1−λ)·e²，λ = 2^(−1/10)，半衰期 10 个交易日。</div></div>'
        + '<div class="method"><div class="h">逆误差加权（Hedge）</div><div class="b">权重 ∝ 1 / max(MSE, 1e-8)，截断到 3% 下限后归一化；前 20 个交易日等权预热。</div></div>'
        + '<div class="method"><div class="h">滚动回归（M3 / M4）</div><div class="b">预测 t 日只用 [t−W, t−1] 样本，去均值后解带岭惩罚 λ=0.003 的非负最小二乘；M4 同时跑 30 / 60 / 120 日窗口。</div></div>'
        + '<div class="method"><div class="h">权重漂移（M2）</div><div class="b">季报前十大以披露权重为起点，按相对净值与基金净值比漂移；残差按股票基准代理，季报公告后生效。</div></div>'
        + '</div>', false)
      + '</section>'

      + foldSec('最近 10 个交易日的权重与结果', '单位 %', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
        + '<thead><tr><th>日期</th><th>M2</th><th>W30</th><th>W60</th><th>W120</th><th>M5 预测</th><th>当日实际</th><th>偏差</th></tr></thead>'
        + '<tbody>' + w10.join('') + '</tbody></table></div>'
        + '<div class="tbl-foot">每行权重为用于该交易日预测的权重；官方净值披露后进入下一行之前的记忆。</div></div>', false)

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>预测台账</h3><span class="meta">' + ledgerHead + '</span></div>'
      + ledgerForwardBanner(LG, LSUM)
      + '  <div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
      + ledgerTblHead
      + '  <tbody>' + (liveRows || '<tr><td colspan="11" class="l t">暂无真实前瞻冻结记录</td></tr>') + '</tbody></table></div>'
      + '  <div class="tbl-foot">真实前瞻 = 按预注册协议在估值日冻结的 live_freeze 记录（pending 待官方净值回填），不与其他样本混算命中率。</div></div>'
      + foldSec('历史回放与影子记录（replay / shadow，默认折叠）', ledgerEvidenceNote(LSUM) + ' · 最近 45 条', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
        + ledgerTblHead
        + '  <tbody>' + (histRows || '<tr><td colspan="11" class="l t">暂无</td></tr>') + '</tbody></table></div>'
        + '  <div class="tbl-foot">回放 = 历史 model_panel 补齐（walk-forward 回放）；影子 = 非预注册实时记录；仅展示台账结构与误差分布，不纳入真实前瞻评估。learn 按估值日精确匹配官方 NAV 回填，重复执行幂等。</div></div>', false)
      + '</section>'
      + gnGovBlock();
    return {
      html: html,
      mount: function () {
        mountHealthModule(document.getElementById('view'));
        // 权重堆叠
        var xs = P.dates.slice(W.start);
        var series = EXP.map(function (e, j) {
          var arr = W[e.key].slice(W.start);
          return { name: e.short || e.name, type: 'line', stack: 'w', showSymbol: false, data: arr, lineStyle: { width: 0 }, areaStyle: { opacity: 0.88, color: e.color }, itemStyle: { color: e.color }, emphasis: { focus: 'series' } };
        });
        chart('c-w', {
          animation: false,
          textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'axis', confine: true, valueFormatter: function (v) { return has(v) ? Number(v).toFixed(1) + '%' : '—'; } }, TIPBASE),
          legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
          grid: { left: 6, right: 14, top: 34, bottom: 44, containLabel: true },
          xAxis: axCat(xs),
          yAxis: { type: 'value', min: 0, max: 100, axisLabel: { color: C.ink3, fontSize: 11, formatter: '{value}%' }, splitLine: { lineStyle: { color: C.grid, type: 'dashed' } }, axisLine: { show: false } },
          dataZoom: zoomCfg(xs),
          series: series
        });

        // β 演化
        var BN = ['SOX', '纳指 100', '恒生科技', '中证 800', '创业板指', '美元', '港元', '中债', '持仓信号'];
        var BCOL = [aChartColor(1, '#226B5A'), C.navy, aChartColor(3, '#3F8797'), C.amber, C.slate, C.indigo, aChartColor(1, '#1C7A5E'), C.red, C.indigo];
        var bseries = B.cols.map(function (c, j) {
          return {
            name: BN[j], type: 'line', showSymbol: false,
            data: B.rows.map(function (r) { return r[j]; }),
            lineStyle: { width: j === 8 ? 2.2 : 1.2, color: BCOL[j] }, itemStyle: { color: BCOL[j] }
          };
        });
        chart('c-beta', {
          animation: false,
          textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'axis', confine: true, valueFormatter: function (v) { return has(v) ? Number(v).toFixed(3) : '—'; } }, TIPBASE),
          legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE, { type: 'plain' }),
          grid: { left: 6, right: 14, top: (window.innerWidth <= 720 ? 66 : 36), bottom: 44, containLabel: true },
          xAxis: axCat(P.dates),
          yAxis: axVal({ name: (window.innerWidth <= 720 ? '' : 'β'), scale: true }),
          dataZoom: zoomCfg(P.dates),
          series: bseries
        });
      }
    };
  }

