  /* ============================================================
     7.5 主推模型健康度（V3.3.5 详细模块）
     - 只读治理视图：不自动切换主推、不改冻结参数 / lockbox
     - 支持候选模型切换查看、月度趋势、检查清单、评估口径与跳转回测
     ============================================================ */
  function hEsc(s) {
    return String(s === null || s === undefined ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  function healthQuery() {
    var h = String(location.hash || ''), i = h.indexOf('?');
    var out = {};
    if (i < 0) return out;
    h.slice(i + 1).split('&').forEach(function (kv) {
      var p = kv.split('=');
      if (!p[0]) return;
      try { out[decodeURIComponent(p[0])] = decodeURIComponent((p.slice(1).join('=') || '').replace(/\+/g, ' ')); } catch (e) { /* ignore */ }
    });
    return out;
  }
  function healthPolicyText(h) {
    var p = (h && h.policy) || {};
    return '规则 v' + (p.version || '—') + ' · 自动切换' + (h && h.auto_switch ? '开启' : '关闭');
  }
  function healthStatusClass(st) {
    return st === 'review_required' ? 'review' : (st === 'watch' ? 'watch' : (st === 'healthy' ? 'healthy' : 'unknown'));
  }
  function healthStatusShort(st) {
    return st === 'review_required' ? '需复核' : (st === 'watch' ? '观察' : (st === 'healthy' ? '正常' : '数据不足'));
  }
  function healthRoles(c) {
    var out = '';
    if (c.is_champion) out += '<span class="health-role hr-champ">主推</span>';
    if (c.is_best) out += '<span class="health-role hr-best">最佳</span>';
    if (!c.is_champion && !c.is_best) out += '<span class="health-role">候选</span>';
    return out;
  }
  function healthBacktestKey(key) {
    var mp = { M1: 'm1', M2: 'm2', M3: 'm3', M4: 'm4', M5: 'm5', G3: 'g3', G4: 'g4', G5: 'g5' };
    var k = mp[String(key || '').toUpperCase()] || '';
    return (k && ORDER.indexOf(k) >= 0) ? k : '';
  }
  function healthBacktestHref(key, win) {
    var bk = healthBacktestKey(key);
    if (!bk) return '';
    var q = '?focus=' + encodeURIComponent(bk) + '&from=' + encodeURIComponent(win.start || '') + '&to=' + encodeURIComponent(win.end || '') + '&models=all';
    return hrefFor('backtest') + q;
  }
  function healthSelectedKey(h) {
    if (!state.health) state.health = { model: '' };
    var q = healthQuery();
    var keys = (h.candidates || []).map(function (c) { return c.key; });
    if (q.model && keys.indexOf(q.model) >= 0) state.health.model = q.model;
    if (!state.health.model || keys.indexOf(state.health.model) < 0) state.health.model = h.champion || keys[0] || '';
    return state.health.model;
  }
  function healthSwitchModel(key) {
    var h = (M && M.model_health) || {};
    var ok = false;
    (h.candidates || []).forEach(function (c) { if (c.key === key) ok = true; });
    if (!ok) return;
    if (!state.health) state.health = { model: '' };
    state.health.model = key;
    var target = hrefFor('adjust') + '?section=health&model=' + encodeURIComponent(key);
    try { history.replaceState(null, '', target); } catch (e) { location.hash = target; return; }
    if (window.__ConsoleCore && window.__ConsoleCore.render) window.__ConsoleCore.render();
  }
  function healthGradeRow(row) {
    var c = row || {};
    var st = c.state || 'info';
    var txt = st === 'triggered' ? (c.group === '观察' ? '触发观察' : '命中') : (st === 'clear' ? '未触发' : (st === 'guard' ? '保护中' : (st === 'unknown' ? '未知' : '说明')));
    return '<span class="health-pill hp-' + hEsc(st) + (c.group === '观察' ? ' hp-watch' : '') + '">' + txt + '</span>';
  }
  function healthModuleHtml() {
    var H = (M && M.model_health) || null;
    if (!H || !H.status || H.status === 'unavailable') {
      return '<section class="sec health-module" id="health"><div class="sec-h"><h3>主推模型健康度</h3><span class="meta">只读治理</span></div>'
        + '<div class="note">当前基金暂未生成健康度检查结果，请先运行模型健康检查后再查看。</div></section>';
    }
    if (!state.health) state.health = { model: '' };
    var sel = healthSelectedKey(H);
    var cur = H.current || {};
    var win = cur.window || {};
    var cands = (H.candidates || []).slice().sort(function (a, b) { return (a.rank || 99) - (b.rank || 99); });
    var selCand = null;
    cands.forEach(function (c) { if (c.key === sel) selCand = c; });
    if (!selCand) selCand = cands[0] || null;
    var stCls = healthStatusClass(H.status);
    var curRank = cur.champion_rank ? (cur.champion_rank + '/' + (cur.n_candidates || '—')) : '—';
    var delta = cur.delta_mae_pp;
    var sig = (M && M.ranking && M.ranking.significance) || {};
    var sigOk = sig.status === 'ok';
    var sigTxt = sigOk ? (sig.significant_5pct ? '显著' : '不显著') : '—';
    var btHref = healthBacktestHref(H.champion, win);
    var proto = (M && M.evaluation_protocol) || {};
    var rk = (M && M.ranking) || {};
    var rkWin = rk.window || {};
    var selHref = selCand ? healthBacktestHref(selCand.key, win) : '';

    var h = '<section class="sec health-module" id="health">';
    h += '<div class="sec-h health-sec-h"><div><h3>主推模型健康度</h3><span class="meta">截至 ' + hEsc(H.as_of || '—') + ' · ' + hEsc(healthPolicyText(H)) + ' · 只读治理，不改冻结主推</span></div>'
      + '<span class="health-status hs-' + stCls + '">' + hEsc(H.status_label || healthStatusShort(H.status)) + '</span></div>';

    // Hero：结论 + 关键指标 + 动作
    h += '<div class="health-hero">'
      + '<div class="health-verdict">'
      + '<div class="health-eyebrow">当前主推 · 冻结快照</div>'
      + '<div class="health-champ">' + hEsc(H.champion_label || H.champion) + '<span class="health-key">' + hEsc(H.champion || '') + '</span></div>'
      + '<div class="health-verdict-row"><span class="health-status hs-' + stCls + '">' + hEsc(H.status_label || healthStatusShort(H.status)) + '</span>'
      + '<span class="health-rank">汇报窗口排名 <b>' + hEsc(curRank) + '</b></span></div>'
      + '<p class="health-summary">' + hEsc(H.summary || '') + '</p>'
      + '<div class="health-path" aria-label="健康度判定路径">'
      + '<div class="hpath' + (H.status === 'healthy' ? ' on' : '') + '"><b>正常</b><span>阈值未触发</span></div>'
      + '<div class="hpath' + (H.status === 'watch' ? ' on' : '') + '"><b>观察</b><span>单项触发 / 覆盖率</span></div>'
      + '<div class="hpath' + (H.status === 'review_required' ? ' on' : '') + '"><b>需复核</b><span>连续两月 + 合并显著</span></div>'
      + '</div>'
      + '<div class="health-actions">'
      + (btHref ? '<a class="btn health-btn primary" href="' + btHref + '">查看主推回测 →</a>' : '')
      + '<a class="btn health-btn" href="' + hrefFor('overview') + '">返回基金概览</a>'
      + '<a class="btn health-btn" href="' + hrefFor('rules') + '">规则方法</a>'
      + '</div></div>'
      + '<div class="health-side">'
      + '<div class="health-kpis">'
      + '<div class="health-kpi"><div class="k">主推 MAE</div><div class="v">' + fn(cur.champion_mae, 3) + '<small>pp</small></div><div class="s">' + hEsc(H.champion || '—') + ' · n=' + (win.n_days || '—') + '</div></div>'
      + '<div class="health-kpi"><div class="k">最佳候选</div><div class="v">' + fn(cur.best_mae, 3) + '<small>pp</small></div><div class="s">' + hEsc(cur.best_label || cur.best || '—') + '</div></div>'
      + '<div class="health-kpi"><div class="k">主推 − 最佳</div><div class="v ' + (delta > 0 ? 'hv-warn' : '') + '">' + epp(delta, 3) + '</div><div class="s">' + (delta > 0 ? '主推误差更大' : (delta < 0 ? '主推更优' : '持平')) + '</div></div>'
      + '<div class="health-kpi"><div class="k">DM 显著性</div><div class="v">' + (sigOk ? ('p=' + fn(cur.dm_p_value, 4)) : '—') + '</div><div class="s">' + (sigOk ? (sigTxt + (cur.bootstrap_ci95 && cur.bootstrap_ci95.length ? ' · CI [' + fn(cur.bootstrap_ci95[0], 3) + ', ' + fn(cur.bootstrap_ci95[1], 3) + ']' : '')) : '主推为窗口最佳') + '</div></div>'
      + '</div>'
      + '<div class="health-callout"><b>建议动作</b><span>' + hEsc(H.recommended_action || '—') + '</span></div>'
      + '</div></div>';

    // 检查清单
    h += '<div class="health-block">'
      + '<div class="health-block-h"><h4>判定检查清单</h4><span class="meta">按策略逐项核对，避免只看单个排名</span></div>'
      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl health-checks"><thead><tr><th class="l">规则检查</th><th>组别</th><th>阈值</th><th>实际</th><th>状态</th></tr></thead><tbody>'
      + (H.checks || []).map(function (c) {
        return '<tr class="' + (c.state === 'triggered' ? 'health-check-hit' : '') + '"><td class="l t">' + hEsc(c.label) + '</td><td>' + hEsc(c.group || '—') + '</td><td class="l sm">' + hEsc(c.threshold || '—') + '</td><td class="l sm">' + hEsc(c.actual || '—') + '</td><td>' + healthGradeRow(c) + '</td></tr>';
      }).join('')
      + '</tbody></table></div></div></div>';

    // 趋势 + 活跃触发项
    var trend = (H.monthly && H.monthly.trend) || [];
    var triggers = H.triggers || [];
    h += '<div class="health-grid2">'
      + '<div class="health-block"><div class="health-block-h"><h4>近 ' + trend.length + ' 个完整月主推排名</h4><span class="meta">排名 = 当月候选 MAE 升序；括号为有效交易日</span></div>'
      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl health-trend-tbl"><thead><tr><th class="l">月份</th><th>主推排名</th><th>样本</th><th>主推 MAE</th><th>当月最佳</th><th>差值</th><th>状态</th></tr></thead><tbody>'
      + (trend.length ? trend.map(function (m) {
        var rk_ = m.champion_rank, nc = m.n_candidates || 0;
        var bottom = rk_ && nc ? (rk_ * 3 > 2 * nc) : false;
        var gap = (m.champion_mae != null && m.best_mae != null) ? (m.champion_mae - m.best_mae) : null;
        return '<tr' + (bottom ? ' class="health-check-hit"' : '') + '><td class="l t">' + hEsc(m.month) + '</td><td>' + (rk_ ? (rk_ + '/' + nc) : '—') + '</td><td>' + (m.n || 0) + '日</td><td>' + fn(m.champion_mae, 3) + '</td><td class="l sm">' + hEsc(m.best_label || m.best || '—') + ' · ' + fn(m.best_mae, 3) + '</td><td>' + epp(gap, 3) + '</td><td>' + (m.insufficient ? '<span class="health-pill hp-unknown">样本不足</span>' : (bottom ? '<span class="health-pill hp-triggered hp-watch">后 1/3</span>' : '<span class="health-pill hp-clear">正常</span>')) + '</td></tr>';
      }).join('') : '<tr><td colspan="7" class="l t">暂无完整月数据</td></tr>')
      + '</tbody></table></div></div></div>'
      + '<div class="health-block"><div class="health-block-h"><h4>触发项（为什么是这个结论）</h4><span class="meta">' + hEsc(H.status_label || '') + ' · 自动切换关闭</span></div>'
      + (triggers.length ? '<ul class="health-triggers">' + triggers.map(function (t) { return '<li class="ht-' + hEsc(t.severity || 'watch') + '"><span>' + hEsc(t.text || '') + '</span></li>'; }).join('') + '</ul>' : '<div class="health-okbox"><b>未触发复核 / 观察项</b><span>最近两个完整月与当前汇报窗口均未超过策略阈值；继续按月跟踪。</span></div>')
      + '<div class="health-logbox"><b>人工决策记录</b><span>' + hEsc((H.decision_summary && H.decision_summary.count) ? ('已记录 ' + H.decision_summary.count + ' 条人工复核/切换决策') : '暂无人工复核或切换记录；本模块不提供自动切换主推') + '</span></div>'
      + '</div></div>';

    // 候选排名 + 切换
    h += '<div class="health-block health-candidates" id="health-candidates">'
      + '<div class="health-block-h health-cand-h"><div><h4>候选排名与模型切换</h4><span class="meta">当前汇报窗口 ' + hEsc(win.start || '—') + ' → ' + hEsc(win.end || '—') + ' · MAE(pp) 越低越好 · 点击「查看」或下拉框切换</span></div>'
      + '<div class="health-switchbar"><label class="health-switch"><span>切换查看模型</span><select id="health-model-select" aria-label="切换查看的候选模型">'
      + cands.map(function (c) { return '<option value="' + hEsc(c.key) + '"' + (c.key === sel ? ' selected' : '') + '>#' + (c.rank || '—') + ' · ' + hEsc(c.label) + (c.is_champion ? '（主推）' : (c.is_best ? '（最佳）' : '')) + '</option>'; }).join('')
      + '</select></label>'
      + '<button type="button" class="btn health-step" data-health-step="-1" aria-label="上一候选模型" title="上一模型">←</button>'
      + '<button type="button" class="btn health-step" data-health-step="1" aria-label="下一候选模型" title="下一模型">→</button>'
      + '</div></div>'
      + '<div class="health-grid2 health-rank-grid">'
      + '<figure class="fig health-chart-card"><div class="fig-h"><span class="cap">候选模型 MAE 排名</span><span class="note">当前窗口 · 高亮为已查看模型</span></div><div id="c-health-rank" class="chart health-chart"></div></figure>'
      + '<div class="tbl-wrap health-cand-wrap"><div class="tbl-scroll"><table class="tbl health-cand-tbl"><thead><tr><th>#</th><th class="l">模型</th><th>MAE</th><th>相对主推</th><th>DM p</th><th>命中</th><th>操作</th></tr></thead><tbody>'
      + cands.map(function (c) {
        var dm = c.dm_vs_champion || null;
        var dmTxt = dm && dm.dm_p_value != null ? ('p=' + fn(dm.dm_p_value, 4)) : '—';
        var dmCls = dm && dm.candidate_significantly_better ? ' health-sig-better' : '';
        var deltaCls = c.is_champion ? '' : (c.mae_vs_champion_pp < 0 ? ' health-sig-better' : (c.mae_vs_champion_pp > 0 ? ' health-sig-worse' : ''));
        var bt = healthBacktestHref(c.key, win);
        return '<tr class="' + (c.key === sel ? 'health-row-on' : '') + (c.is_champion ? ' health-row-champ' : '') + '">'
          + '<td>' + (c.rank || '—') + '</td>'
          + '<td class="l t"><b>' + hEsc(c.label) + '</b> ' + healthRoles(c) + '</td>'
          + '<td>' + fn(c.mae, 3) + '</td>'
          + '<td class="' + deltaCls + '">' + (c.is_champion ? '基准' : epp(c.mae_vs_champion_pp, 3)) + '</td>'
          + '<td class="' + dmCls + '">' + dmTxt + '</td>'
          + '<td>' + (c.hit != null ? fn(c.hit * 100, 1) + '%' : '—') + '</td>'
          + '<td class="health-ops"><button type="button" class="btn health-pick' + (c.key === sel ? ' on' : '') + '" data-health-model="' + hEsc(c.key) + '" aria-pressed="' + (c.key === sel ? 'true' : 'false') + '">' + (c.key === sel ? '已选' : '查看') + '</button>'
          + (bt ? '<a class="btn health-mini-bt" href="' + bt + '">回测</a>' : '') + '</td></tr>';
      }).join('')
      + '</tbody></table></div>'
      + '<div class="tbl-foot">排名仅用于评估与健康度判断，不改变冻结主推；窗口变体（M4_W30/W60/W120 等）仅在评估中参与排名，回测逐日曲线以主推与 8 个基础对照模型为准。</div></div>'
      + '</div></div>';

    // 已选模型详情（随下拉/表格/图点击切换）
    if (selCand) {
      var btSel = healthBacktestHref(selCand.key, win);
      var dmSel = selCand.dm_vs_champion || null;
      var cmpLine = '';
      if (selCand.is_champion) {
        cmpLine = '当前主推基准：MAE ' + fn(selCand.mae, 3) + 'pp，排名 ' + (selCand.rank || '—') + '/' + (cur.n_candidates || '—')
          + (cur.delta_mae_pp > 0 ? '；落后最佳 ' + hEsc(cur.best_label || cur.best || '—') + ' ' + fn(cur.delta_mae_pp, 3) + 'pp' : '；当前窗口表现最佳')
          + '。';
      } else {
        cmpLine = '相对主推（' + hEsc(H.champion) + '）ΔMAE ' + epp(selCand.mae_vs_champion_pp, 3) + '（负值表示更优）；'
          + (dmSel && dmSel.dm_p_value != null ? ('DM p=' + fn(dmSel.dm_p_value, 4) + '，' + hEsc(dmSel.interpretation || '') + '。') : '')
          + (selCand.is_best ? '这是当前窗口最佳候选；是否切换必须经过人工复核与审批，本页不会自动切换主推。' : '');
      }
      var cm = selCand.combined || {};
      h += '<div class="health-detail" id="health-detail">'
        + '<div class="health-detail-h"><div><div class="health-detail-name">' + hEsc(selCand.label) + ' <code>' + hEsc(selCand.key) + '</code> ' + healthRoles(selCand) + '</div>'
        + '<div class="health-detail-sub">' + cmpLine + '</div></div>'
        + '<div class="health-detail-actions">'
        + (btSel ? '<a class="btn health-btn" href="' + btSel + '">查看该模型回测 →</a>' : '')
        + (!selCand.is_champion ? '<button type="button" class="btn health-btn" data-health-model="' + hEsc(H.champion) + '">切回主推 ' + hEsc(H.champion_label || H.champion) + '</button>' : '')
        + '<button type="button" class="btn health-btn" data-health-scroll="health-protocol">评估口径与显著性</button>'
        + '</div></div>'
        + '<div class="health-kpis health-kpis-6">'
        + '<div class="health-kpi"><div class="k">排名</div><div class="v">' + (selCand.rank || '—') + '<small>/' + (cur.n_candidates || '—') + '</small></div><div class="s">当前汇报窗口</div></div>'
        + '<div class="health-kpi"><div class="k">MAE</div><div class="v">' + fn(selCand.mae, 3) + '<small>pp</small></div><div class="s">越低越好</div></div>'
        + '<div class="health-kpi"><div class="k">RMSE</div><div class="v">' + fn(selCand.rmse, 3) + '</div><div class="s">误差平方根</div></div>'
        + '<div class="health-kpi"><div class="k">平均偏差</div><div class="v">' + epp(selCand.bias, 3) + '</div><div class="s">预测 − 实际</div></div>'
        + '<div class="health-kpi"><div class="k">方向命中</div><div class="v">' + (selCand.hit != null ? fn(selCand.hit * 100, 1) + '%' : '—') + '</div><div class="s">±0.5pp 内 ' + (selCand['within_0.5pp'] != null ? fn(selCand['within_0.5pp'] * 100, 1) + '%' : '—') + '</div></div>'
        + '<div class="health-kpi"><div class="k">有效样本</div><div class="v">' + (selCand.n || '—') + '<small>日</small></div><div class="s">' + hEsc(selCand.source || '') + '</div></div>'
        + '</div>'
        + '<div class="health-trendbox"><div class="health-trend-h"><b>近 6 个完整月排名走势</b><span class="meta">' + hEsc(selCand.label) + ' · 括号为排名 / 候选数</span></div>'
        + '<div class="health-trend-grid">'
        + (selCand.monthly || []).map(function (m) {
          var r = m.rank, nc = cur.n_candidates || 0;
          var bottom = (r && nc) ? (r * 3 > 2 * nc) : false;
          return '<div class="htcell' + (bottom ? ' ht-bottom' : '') + (m.insufficient ? ' ht-ins' : '') + '"><span class="htm">' + hEsc(m.month.slice(5)) + '月</span>'
            + '<b>' + (m.insufficient ? '样本不足' : ((r || '—') + '/' + (nc || '—'))) + '</b>'
            + '<small>' + (m.insufficient ? (m.n || 0) + ' 日' : ('MAE ' + fn(m.mae, 3) + ' · ' + (m.n || 0) + '日')) + '</small></div>';
        }).join('')
        + '<div class="htcell ht-comb"><span class="htm">两月合并</span><b>' + (cm.rank ? (cm.rank + '/' + (cur.n_candidates || '—')) : '—') + '</b><small>' + (cm.n ? ('MAE ' + fn(cm.mae, 3) + ' · ' + cm.n + '日') : '样本不足') + '</small></div>'
        + '</div></div>'
        + '</div>';
    }

    // 评估口径（从规则方法迁入）
    h += '<details class="fold health-protocol" id="health-protocol" open><summary><span class="fold-title">评估口径与显著性检验</span><span class="fold-meta">从「规则方法」迁入 · 独立汇报窗口 · 排名仅披露</span></summary><div class="fold-body">'
      + '<div class="kv-grid health-kv">'
      + '<div class="kv"><span>选型窗口</span><b>' + hEsc(((proto.selection_window || [])[0] || '—') + ' → ' + ((proto.selection_window || [])[1] || '—')) + '</b></div>'
      + '<div class="kv"><span>独立汇报窗口</span><b>' + hEsc(((proto.reporting_window || [])[0] || win.start || '—') + ' → ' + ((proto.reporting_window || [])[1] || win.end || '—') + (cur.window && cur.window.n_days ? ' · n=' + cur.window.n_days : '')) + '</b></div>'
      + '<div class="kv"><span>主指标</span><b>MAE(pp) · 越低越好；排名期内重算</b></div>'
      + '<div class="kv"><span>主推排名</span><b>' + hEsc((H.champion || '—') + ' · ' + curRank) + (cur.best ? ' · 最佳 ' + hEsc(cur.best) : '') + '</b></div>'
      + '</div>'
      + '<ul class="bullets health-proto-list">'
      + '<li><b>评估口径</b>：' + hEsc(proto.reporting_label || '选型期之后的独立汇报窗口（walk-forward）') + '；选型窗口与汇报窗口无交集，排名在汇报窗口内由 model_panel 重算，不改写已锁定主推。</li>'
      + (sigOk ? '<li><b>显著性（主推 vs 最佳 ' + hEsc(rk.best || cur.best || '—') + '）</b>：DM 统计量 ' + fn(sig.dm_stat, 2) + '，DM p=' + fn(sig.dm_p_value, 4) + '，bootstrap p=' + fn(sig.bootstrap_p_value, 4) + '，95% CI [' + fn((sig.bootstrap_ci95 || [])[0], 3) + ', ' + fn((sig.bootstrap_ci95 || [])[1], 3) + ']；n=' + (sig.n || '—') + '，' + (sig.significant_5pct ? '差距在 5% 水平显著' : '差距在 5% 水平不显著') + '。</li>' : '<li><b>显著性</b>：主推即独立汇报窗口内 MAE 最佳候选，无需与自身做差异检验。</li>')
      + '<li><b>边界</b>：评估口径与候选排名原置于「规则方法」页首，已整体迁入本模块；「规则方法」仅保留规范、公式、监管依据与边界。模型切换仅切换查看对象，不修改冻结参数、主推或 lockbox；自动切换关闭，人工切换需审批并写入 decision_log。</li>'
      + '</ul>'
      + '<div class="tbl-foot">如需复核或切换主推：先核对本页检查清单与候选月度趋势，再走人工审批流程；本页面不会自动修改模型。</div>'
      + '</div></details>';

    h += '</section>';
    return h;
  }

  function mountHealthModule(root) {
    if (!root) return;
    var wrap = root.querySelector('#health');
    if (!wrap) return;
    var H = (M && M.model_health) || {};
    var cands = (H.candidates || []).slice().sort(function (a, b) { return (a.rank || 99) - (b.rank || 99); });
    var sel = healthSelectedKey(H);
    Array.prototype.forEach.call(root.querySelectorAll('[data-health-model]'), function (btn) {
      btn.addEventListener('click', function () { healthSwitchModel(btn.getAttribute('data-health-model')); });
    });
    var selEl = root.querySelector('#health-model-select');
    if (selEl) selEl.addEventListener('change', function () { healthSwitchModel(selEl.value); });
    Array.prototype.forEach.call(root.querySelectorAll('[data-health-step]'), function (btn) {
      btn.addEventListener('click', function () {
        var i = 0;
        cands.forEach(function (c, j) { if (c.key === sel) i = j; });
        var d = btn.getAttribute('data-health-step') === '1' ? 1 : -1;
        var nxt = cands[(i + d + cands.length) % cands.length];
        if (nxt) healthSwitchModel(nxt.key);
      });
    });
    Array.prototype.forEach.call(root.querySelectorAll('[data-health-scroll]'), function (btn) {
      btn.addEventListener('click', function () {
        var target = document.getElementById(btn.getAttribute('data-health-scroll'));
        if (!target) return;
        if (target.tagName === 'DETAILS') target.open = true;
        try { target.scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch (e) { target.scrollIntoView(); }
      });
    });
    var chartEl = root.querySelector('#c-health-rank');
    if (chartEl && typeof chart === 'function') {
      var rk = cands.slice().sort(function (a, b) { return (a.rank || 99) - (b.rank || 99); });
      var data = rk.slice().reverse().map(function (c) {
        var col = c.key === sel ? C.amber : (c.is_champion ? C.teal : 'rgba(30,93,74,.32)');
        return { value: c.mae, key: c.key, name: c.short || c.key, itemStyle: { color: col, borderRadius: [0, 3, 3, 0] } };
      });
      var inst = chart('c-health-rank', {
        animation: false,
        textStyle: { fontFamily: FONT },
        tooltip: Object.assign({ trigger: 'axis', axisPointer: { type: 'shadow' }, confine: true, formatter: function (ps) {
          var p = ps && ps[0]; if (!p) return '';
          var c = null; rk.forEach(function (x) { if (x.key === p.data.key) c = x; });
          return c ? ('<b>#' + c.rank + ' ' + c.label + '</b><br>MAE ' + fn(c.mae, 4) + 'pp<br>相对主推 ' + epp(c.mae_vs_champion_pp, 3) + '<br>n=' + c.n) : ('<b>' + p.name + '</b><br>' + fn(p.value, 4) + 'pp');
        } }, TIPBASE),
        grid: { left: 6, right: 44, top: 8, bottom: 8, containLabel: true },
        xAxis: { type: 'value', min: 0, axisLabel: { color: C.ink3, fontSize: 11, formatter: function (v) { return Number(v).toFixed(1); } }, splitLine: { lineStyle: { color: C.grid, type: 'dashed' } }, axisLine: { show: false } },
        yAxis: { type: 'category', data: data.map(function (d) { return d.name; }), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 11 } },
        series: [{ type: 'bar', data: data, barMaxWidth: 16, label: { show: true, position: 'right', formatter: function (p) { return fn(p.value, 3); }, color: C.ink3, fontSize: 11 } }]
      });
      if (inst && inst.on) inst.on('click', function (p) { if (p && p.data && p.data.key) healthSwitchModel(p.data.key); });
    }
    var q = healthQuery();
    if (q.section === 'health' || q.model) {
      try {
        if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) wrap.scrollIntoView();
        else setTimeout(function () { wrap.scrollIntoView({ behavior: 'smooth', block: 'start' }); }, 60);
      } catch (e) { /* ignore */ }
    }
  }
