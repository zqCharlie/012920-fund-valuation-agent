/* FV core: 经理研究五标签统一视图（MR1–MR7，三基金同构） */
(function () {
  var FV = window.FV || (window.FV = {});
  var esc = FV.esc, has = FV.has, num = FV.num, pct = FV.pct, statusTag = FV.statusTag;
  function tbl(head, rows, cls) {
    return '<div class="tbl-scroll"><table class="tbl tbl-keep ' + (cls || '') + '"><thead><tr>' + head + '</tr></thead><tbody>' + rows + '</tbody></table></div>';
  }
  function hostOf(u) {
    try { return new URL(u).hostname.replace(/^www\./, ''); } catch (e) { return '来源'; }
  }
  function srcLinks(sources) {
    var arr = (sources || []).filter(Boolean);
    if (!arr.length) return '—';
    var seen = {};
    return arr.slice(0, 5).map(function (s) {
      var u = String(s);
      if (!/^https?:/.test(u)) return esc(u);
      var h = hostOf(u); if (seen[h]) return ''; seen[h] = 1;
      return '<a href="' + esc(u) + '" target="_blank" rel="noopener">' + esc(h) + '</a>';
    }).filter(Boolean).join(' · ');
  }
  function profilePanels(R) {
    var M = R.master || {}, S = R.style || {};
    var mgrs = M.managers || [], prods = M.products || [];
    var names = mgrs.map(function (m) { return m.name; }).filter(Boolean).join('、') || '—';
    var prodSet = {};
    prods.forEach(function (p) { prodSet[p.product_code || p.product_name] = 1; });
    var cards = mgrs.map(function (m) {
      var bio = String(m.bio || '');
      var shortBio = bio.length > 220 ? bio.slice(0, 220) + '…' : bio;
      var incomplete = (m.current_funds_listed != null && m.current_fund_count != null && m.current_funds_listed < m.current_fund_count);
      return '<div class="mg-card"><div class="mg-top"><b>' + esc(m.name || '—') + '</b><span class="mg-code">基金经理</span></div>'
        + '<div class="mg-sub">' + esc(m.company || '—') + '</div>'
        + '<div class="mg-classes">本基金任职 ' + esc(m.tenure_start || '—') + ' 起' + (m.tenure_end ? ' 至 ' + esc(m.tenure_end) : '（在任）') + '</div>'
        + '<div class="mg-meta"><span>公开职业起始 ' + esc(m.tenure_start_all || '—') + '</span>'
        + (incomplete ? '<span>经理页列示 ' + esc(m.current_funds_listed) + '/' + esc(m.current_fund_count) + '（差额未编造）</span>' : '') + '</div>'
        + (shortBio ? '<div class="mg-src" style="line-height:1.7">' + esc(shortBio) + '</div>' : '')
        + (m.source_urls && m.source_urls[0] ? '<div class="mg-src"><a href="' + esc(m.source_urls[0]) + '" target="_blank" rel="noopener">公开档案</a></div>' : '')
        + '</div>';
    }).join('');
    var pRows = prods.map(function (p) {
      var shares = (p.share_classes || []).join(' / ') || '—';
      var hl = p.in_target_fund ? ' class="hl"' : '';
      return '<tr' + hl + '><td class="l t"><b>' + esc(p.product_name || '—') + '</b><br><span class="note">' + esc(shares) + '</span></td>'
        + '<td class="l">' + esc(p.manager || '—') + '</td><td class="l sm">' + esc(p.role || '—') + '</td>'
        + '<td>' + esc(p.tenure_start || '—') + '<br><span class="note">' + (p.tenure_end ? '至 ' + esc(p.tenure_end) : '至今') + '</span></td>'
        + '<td class="l sm">' + esc(p.disclosure_level || '—') + '</td></tr>';
    }).join('');
    var tags = (S.tags || []).map(function (t) { return '<span class="tag" style="background:var(--chip-blue-bg);color:var(--chip-blue-fg);margin:0 6px 6px 0">' + esc(t) + '</span>'; }).join('');
    var conc = (S.concentration || []).slice().reverse().slice(0, 8).map(function (x) {
      return '<tr><td class="l">' + esc(x.d) + '</td><td>' + num(x.top10, 2) + '%</td><td>' + num(x.eq, 2) + '%</td><td>' + esc(x.n) + '</td></tr>';
    }).join('');
    var ctyList = (S.countries || []).slice(-1)[0] || { d: '—', v: {} };
    var cty = Object.keys(ctyList.v || {}).map(function (k) { return '<tr><td class="l">' + esc(k) + '</td><td>' + num(ctyList.v[k], 2) + '%</td></tr>'; }).join('');
    var indList = (S.industry || []).slice(-1)[0] || { d: '—', v: {} };
    var ind = Object.keys(indList.v || {}).filter(function (k) { return Number(indList.v[k]) > 0; }).sort(function (a, b) { return indList.v[b] - indList.v[a]; }).map(function (k) { return '<tr><td class="l">' + esc(k) + '</td><td>' + num(indList.v[k], 2) + '%</td></tr>'; }).join('');
    var turn = (S.turnover || []).slice().reverse().slice(0, 6).map(function (x) {
      return '<tr><td class="l">' + esc(x.d) + '</td><td>' + esc(x.overlap) + ' / 10</td><td>' + num((x.kept || 0) * 100, 0) + '%</td></tr>';
    }).join('');
    var fc = S.factor && S.factor.coef;
    var factorNote = fc ? ('因子暴露（' + esc(S.factor.as_of || '—') + '，M4 60 日窗口）：α ' + num(fc.alpha_pct, 3) + '%/日 · β(core) ' + num(fc.beta_core, 2) + ' · γ(SMH) ' + num(fc.gamma_smh, 2) + ' · δ(创业板) ' + num(fc.delta_cn, 2) + '。风格为基金整体口径（多经理共同管理），不强行归因给单个经理。') : '因子暴露历史暂不可用。';
    var html = '<section class="sec" style="margin-top:0">'
      + '<div class="sec-h"><h3>基金经理与在管产品</h3><span class="meta">截至 ' + esc(M.as_of || '—') + '</span></div>'
      + '<div class="facts">'
      + '<div class="fact"><div class="k">基金经理</div><div class="v">' + esc(names) + '<small>' + esc((mgrs[0] || {}).company || '') + ' · 本基金任职 ' + esc((mgrs[0] || {}).tenure_start || '—') + '</small></div></div>'
      + '<div class="fact"><div class="k">在任经理</div><div class="v">' + mgrs.length + ' 位<small>公开披露</small></div></div>'
      + '<div class="fact"><div class="k">在管/历史产品</div><div class="v">' + Object.keys(prodSet).length + ' 个<small>' + prods.length + ' 条任期记录</small></div></div>'
      + '<div class="fact"><div class="k">进入主推模型？</div><div class="v">否<small>研究层未过 MR6 门槛</small></div></div>'
      + '</div>'
      + '<div class="mg-grid mt">' + (cards || '<div class="note">暂无经理档案</div>') + '</div>'
      + '<div class="note" style="margin-top:8px">经理任职按本基金份额任职起始日记录；产品按同一名称合并 A/C/T 与人民币/美元份额，不重复计权。来源：' + srcLinks((mgrs[0] || {}).source_urls) + '</div>'
      + '</section>'
      + '<section class="sec"><div class="sec-h"><h3>在管与历史产品任期（PIT 基础）</h3><span class="meta">' + prods.length + ' 条 · 按经理 × 产品</span></div>'
      + tbl('<th class="l">产品 / 份额</th><th class="l">经理</th><th class="l">角色</th><th>任期</th><th class="l">披露</th>', pRows, 'tbl-wide')
      + (M.checks && M.checks.listed_current_funds_complete === false ? '<div class="note" style="margin-top:8px">注：部分经理的公开经理页在管产品数多于档案接口列示明细（差额已在卡片标注），未用推测补齐。</div>' : '')
      + '</section>'
      + '<section class="sec"><div class="sec-h"><h3>风格画像</h3><span class="meta">由持仓、定期报告行业表与 M4 因子窗口计算</span></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">风格标签</span></div><div style="margin-top:8px">' + tags + '</div><div class="note" style="margin-top:8px">' + factorNote + '</div></div>'
      + '<div class="g g-2 mt"><div class="fig"><div class="fig-h"><span class="cap">集中度</span><span class="note">前十大占净值</span></div>' + tbl('<th class="l">报告期</th><th>前十占净值</th><th>权益占净值</th><th>只数</th>', conc) + '</div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">国别分布</span><span class="note">' + esc(ctyList.d) + '</span></div>' + tbl('<th class="l">国家/地区</th><th>占净值</th>', cty) + '</div></div>'
      + '<div class="g g-2 mt"><div class="fig"><div class="fig-h"><span class="cap">行业分布（GICS）</span><span class="note">' + esc(indList.d) + ' · 中报/年报</span></div>' + tbl('<th class="l">行业</th><th>占净值</th>', ind) + '</div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">前十换手代理</span><span class="note">近 6 期</span></div>' + tbl('<th class="l">报告期</th><th>留存只数</th><th>留存率</th>', turn) + '</div></div>'
      + '<div class="note" style="margin-top:8px">来源：' + esc(S.source || '定期报告 / 持仓 / 因子窗口') + '。缺失季度不插值。</div>'
      + '</section>';
    return html;
  }

  function cohortPanel(R) {
    var C = R.cohort || {};
    var M = (R.manifest || {}).modules || {};
    var st = (M.mr2_cohort || {}).status || (C.has_peers ? 'partial' : 'not_applicable');
    if (!C.has_peers) {
      var srcs = (M.mr2_cohort || {}).checked_sources || [];
      return '<section class="sec" style="margin-top:0"><div class="sec-h"><h3>同门对比</h3><span class="meta">' + statusTag(st) + '</span></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">模块状态：经核查暂无同门产品</span><span class="note">不展示空壳图表或假评分</span></div>'
        + '<div class="note" style="line-height:1.8">' + esc((M.mr2_cohort || {}).reason || '无同门数据') + '</div>'
        + (srcs.length ? '<div class="note" style="margin-top:6px">核查来源：' + srcLinks(srcs) + '</div>' : '') + '</div></section>';
    }
    var peers = C.peers || [];
    var pRows = peers.map(function (p) {
      var ps = p.periods || [];
      return '<tr><td class="l t"><b>' + esc(p.name || p.code) + '</b><br><span class="note">' + esc(p.code) + '</span></td><td class="l">' + esc(p.manager || '—') + '</td><td>' + ps.length + ' 期</td><td class="l sm">' + esc(ps[0] || '—') + ' → ' + esc(ps[ps.length - 1] || '—') + '</td></tr>';
    }).join('');
    var allOv = (C.overlap || []).slice();
    var nz = allOv.filter(function (x) { return Number(x.shared_n) > 0; });
    var ovRows = nz.concat(allOv.filter(function (x) { return !(Number(x.shared_n) > 0); })).slice(0, 14);
    var ov = ovRows.map(function (x) {
      return '<tr' + (Number(x.shared_n) > 0 ? ' class="hl"' : '') + '><td class="l">' + esc(x.report_date) + '</td><td class="l t">' + esc(x.peer_name || x.peer_code) + '</td><td>' + esc(x.shared_n) + ' / ' + esc(x.top10_n || 10) + '</td><td>' + num(x.shared_w_target, 2) + '%</td><td class="l sm">' + esc(x.shared_names || '—') + '</td></tr>';
    }).join('');
    var sig = (C.signal || []).slice(-12).reverse().map(function (x) {
      return '<tr><td class="l">' + esc(x.d) + '</td><td class="' + FV.cls(x.r) + '">' + pct(Number(x.r) * 100, 2) + '</td><td>' + esc(x.n) + '</td></tr>';
    }).join('');
    var mr6 = C.mr6 || {}; var mm = mr6.metrics || {};
    var met = mm.n ? ('<div class="facts mt">'
      + '<div class="fact"><div class="k">有效样本</div><div class="v">' + mm.n + '<small>' + esc((mm.sample || []).join(' → ')) + '</small></div></div>'
      + '<div class="fact"><div class="k">MAE 主推 / C1</div><div class="v">' + num(mm.mae_champion, 3) + ' / ' + num(mm.mae_c1, 3) + '<small>ΔMAE ' + (mm.mae_delta > 0 ? '+' : '') + num(mm.mae_delta, 3) + '</small></div></div>'
      + '<div class="fact"><div class="k">DM 检验</div><div class="v">' + num(mm.dm_stat, 2) + '<small>p=' + num(mm.dm_p, 3) + '</small></div></div>'
      + '<div class="fact"><div class="k">Bootstrap 95% CI</div><div class="v">' + num((mm.bootstrap_mean_diff_mse_ci95 || [])[0], 4) + ' ~ ' + num((mm.bootstrap_mean_diff_mse_ci95 || [])[1], 4) + '<small>上界 &lt; 0 才过门槛</small></div></div>'
      + '</div>') : '';
    return '<section class="sec" style="margin-top:0"><div class="sec-h"><h3>同门对比与 MR6 消融</h3><span class="meta">' + statusTag(st) + ' · 只展示，不进主推</span></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">同门产品（PIT 任期）</span><span class="note">' + peers.length + ' 只 · 按经理任期与报告期过滤</span></div>'
      + tbl('<th class="l">同门产品</th><th class="l">经理</th><th>覆盖</th><th class="l">报告期范围</th>', pRows, 'tbl-wide') + '</div>'
      + '<div class="fig mt"><div class="fig-h"><span class="cap">前十大重叠（非零优先，含同门池合并视角）</span><span class="note">共 ' + (C.overlap || []).length + ' 行 · 非零 ' + nz.length + ' 行 · COHORT=同门并集</span></div>'
      + tbl('<th class="l">报告期</th><th class="l">同门</th><th>共同只数</th><th>目标权重合计</th><th class="l">共同重仓</th>', ov, 'tbl-wide') + '</div>'
      + '<div class="g g-2 mt"><div class="fig"><div class="fig-h"><span class="cap">同门等权日收益信号（近 12 日）</span><span class="note">r_cohort</span></div>'
      + tbl('<th class="l">日期</th><th>同门等权收益</th><th>只数</th>', sig) + '</div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">MR6 门槛检验（C1 同门信号）</span><span class="note">n≥250 + DM p&lt;0.05 + CI 上界&lt;0</span></div>'
      + '<div class="note" style="line-height:1.8">' + esc(mr6.reason || '待检验') + '</div>' + met
      + '<div style="margin-top:8px"><span class="tag" style="background:' + (mr6.verdict && mr6.verdict.promote_to_challenger ? 'var(--q-good-bg);color:var(--q-good-fg)' : 'var(--q-warn-bg);color:var(--q-warn-fg)') + '">' + esc((mr6.verdict && mr6.verdict.note) || '只展示') + '</span></div>'
      + '</div></div>'
      + '<div class="note" style="margin-top:8px">同门全持仓（cohort_full_holdings.csv）本轮仅保留 schema，未抓取；同门前十大重叠与收益信号已按 PIT 落盘。MR2/MR3/MR6 数据只展示与研究，不进入主推。</div>'
      + '</section>';
  }

  function hkPanel(R) {
    var H = R.hk || {};
    var st = H.status || 'not_applicable';
    if (st === 'not_applicable') {
      return '<section class="sec" style="margin-top:0"><div class="sec-h"><h3>香港产品核查</h3><span class="meta">' + statusTag('not_applicable') + ' · 核查日 ' + esc(H.checked_at || '—') + '</span></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">经核查暂无香港同系/同经理产品</span><span class="note">已核查确认</span></div>'
        + '<div class="note" style="line-height:1.8">' + esc(H.reason || '公开档案未列示香港同系产品') + '</div>'
        + '<div class="note" style="margin-top:6px">核查来源：' + srcLinks(H.checked_sources) + '</div>'
        + '<div class="note" style="margin-top:6px">' + esc(H.source || '') + '</div></div></section>';
    }
    return '<section class="sec" style="margin-top:0"><div class="sec-h"><h3>香港同策略影子</h3><span class="meta">' + statusTag(st) + '</span></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">阶段状态</span></div><div class="note">' + esc(H.reason || '香港产品数据接入中') + '</div></div></section>';
  }

  function themePanel(R) {
    var O = R.outlook || {}, S = R.style || {};
    var reps = (O.reports || []).slice().reverse();
    var cons = (S.consistency || []).map(function (c) {
      var cls = c.verdict === '一致' ? 'var(--q-good-bg);color:var(--q-good-fg)' : (c.verdict === '部分一致' ? 'var(--q-warn-bg);color:var(--q-warn-fg)' : 'var(--q-poor-bg);color:var(--q-poor-fg)');
      return '<tr><td class="l">' + esc(c.theme) + '</td><td>' + num(c.w, 2) + '%</td><td><span class="tag" style="background:' + cls + '">' + esc(c.verdict) + '</span></td><td class="l sm">' + esc(c.note) + '</td></tr>';
    }).join('');
    var rows = reps.map(function (r) {
      var th = (r.themes || []).slice(0, 8).map(function (t) { return '<span class="tag" style="background:var(--chip-blue-bg);color:var(--chip-blue-fg);margin:0 4px 4px 0">' + esc(t.t) + ' ×' + esc(t.n) + '</span>'; }).join('');
      var ex = (r.excerpts || []).map(function (x) {
        var ref = (x.page != null ? 'p.' + esc(x.page) : '正文') + (x.theme ? ' · ' + esc(x.theme) : '');
        return '<div class="note fv-ex" style="line-height:1.75;margin-top:4px">「' + esc(x.text) + '」<span class="note"> — ' + ref + '</span></div>';
      }).join('');
      return '<tr><td class="l t"><b>' + esc(r.label || r.id) + '</b><br><span class="note">' + esc(r.published || '—') + ' · ' + esc((r.sections || []).join(' / ') || '—') + '<br>' + esc(r.id) + '</span></td>'
        + '<td class="l">' + (th || '<span class="note">未抽取到主题词</span>') + ex + '</td></tr>';
    }).join('');
    return '<section class="sec" style="margin-top:0"><div class="sec-h"><h3>投资展望与持仓一致性</h3><span class="meta">' + reps.length + ' 份定期报告 · ' + esc(O.caveat || '规则计数，不产生权重') + '</span></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">文本主题 → 最新前十大持仓一致性</span><span class="note">文本提到 ≠ 已配置</span></div>'
      + tbl('<th class="l">主题</th><th>前十权重</th><th>判定</th><th class="l">说明</th>', cons) + '</div>'
      + '<div class="fig mt"><div class="fig-h"><span class="cap">历次报告主题词频与原文摘录</span><span class="note">词表 ' + esc(O.themes_source || 'themes.py') + ' · 摘录带页码</span></div>'
      + tbl('<th class="l">报告</th><th class="l">主题词频与摘录</th>', rows, 'fv-wrap-table') + '</div>'
      + '<div class="note" style="margin-top:8px">摘录来自报告 PDF 抽取文本（页内标记定位），不编造引文；源文件位于 data/funds/&lt;code&gt;/knowledge/report_text/。</div>'
      + '</section>';
  }

  function researchPanel(R) {
    var M = R.manifest || {}, mods = M.modules || {}, K = R.events || {};
    var order = ['mr1_profile', 'mr2_cohort', 'mr3_outlook', 'mr4_hk', 'mr5_style', 'mr6_ablation', 'mr7_events'];
    var label = { mr1_profile: 'MR1 经理与产品主数据', mr2_cohort: 'MR2 同门持仓重叠（PIT）', mr3_outlook: 'MR3 定期报告观点追踪', mr4_hk: 'MR4 香港同系产品核查', mr5_style: 'MR5 经理/基金风格画像', mr6_ablation: 'MR6 同门信号消融门槛', mr7_events: 'MR7 关键人/产品事件' };
    var rows = order.map(function (k) {
      var x = mods[k] || {};
      var detail = x.reason || x.coverage || x.note || (x.reports != null ? x.reports + ' 份报告' : '') || (x.events != null ? x.events + ' 条事件' : '—');
      var ev = x.sources || x.checked_sources || [];
      return '<tr><td class="l t"><b>' + label[k] + '</b><br><span class="note">' + esc(x.file || '') + '</span></td><td>' + statusTag(x.status) + '</td><td class="l sm">' + esc(detail) + (ev.length ? '<br><span class="note">' + srcLinks(ev) + '</span>' : '') + '</td></tr>';
    }).join('');
    var evRows = (K.events || []).slice(0, 24).map(function (e) {
      var cls = e.type === '经理变更' || e.type === '业绩基准' ? 'hl' : '';
      return '<tr class="' + cls + '"><td class="l">' + esc(e.date) + '</td><td class="l">' + esc(e.type) + '</td><td class="l sm">' + esc(e.title) + '</td></tr>';
    }).join('');
    return '<section class="sec" style="margin-top:0"><div class="sec-h"><h3>研究底稿与 MR1–MR7 状态</h3><span class="meta">manifest ' + esc(M.as_of || '—') + ' · 不伪造结论</span></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">模块状态总表</span><span class="note">' + esc((M.pending_items || []).join('；') || '无待办') + '</span></div>'
      + tbl('<th class="l">模块</th><th>状态</th><th class="l">覆盖 / 依据 / 阻塞</th>', rows, 'tbl-wide') + '</div>'
      + '<div class="fig mt" style="border-left:3px solid var(--amber)"><div class="fig-h"><span class="cap">关键人 / 产品事件（MR7）</span><span class="note">' + esc(K.source || '公告') + '</span></div>'
      + '<div class="note" style="line-height:1.75"><b>提示：</b>' + esc(K.alert_banner || '—') + '<br>计数：' + Object.keys(K.counts || {}).map(function (k) { return esc(k) + ' ' + esc(K.counts[k]); }).join(' · ') + '<br>' + esc(K.note || '') + '</div>'
      + srcLinks([]) + '</div>'
      + '<div class="fig mt"><div class="fig-h"><span class="cap">关键事件表（最近 24 条）</span><span class="note">按公告披露日；不改模型预测</span></div>'
      + tbl('<th>日期</th><th class="l">类型</th><th class="l">公告标题</th>', evRows, 'tbl-wide') + '</div>'
      + '</section>';
  }

  FV.managerPanels = function (R) {
    if (!R) return null;
    return [profilePanels(R), cohortPanel(R), hkPanel(R), themePanel(R), researchPanel(R)];
  };
})();
