  /* ============================================================
     8.5 视图：基金经理研究（W10 / MR1–MR7）
     ============================================================ */
  var MGR_TABS = ['产品与风格', '同门对比', '香港产品', '投资主题', '研究底稿'];
  function mgrEmpty(title, meta, reason) {
    return '<section class="sec" style="margin-top:0"><div class="sec-h"><h3>' + title + '</h3><span class="meta">' + meta + '</span></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">模块状态</span><span class="note">不伪造结论</span></div>'
      + '<div class="note" style="line-height:1.8">' + reason + '</div></div></section>';
  }
  function renderManagerConsole(panels) {
    var tabs = MGR_TABS.map(function (label, i) {
      var p = panels && panels[i];
      var body = p && typeof p === 'object' ? p.html : p;
      return { label: label, html: body || mgrEmpty(label, '暂无数据', '本基金暂无该模块数据；接入后将自动展示。') };
    });
    return { html: tabSet('mgr-tabs', tabs), mount: function () {} };
  }

  function managerPanelsGeneric() {
    if (D && D.research && window.FV && window.FV.managerPanels) {
      var ps = window.FV.managerPanels(D.research);
      if (ps && ps.length) return ps;
    }
    return [mgrEmpty('经理研究', '暂无数据', '本基金暂无经理研究数据。'), '', '', '', ''];
  }

  function managerPanels012920() {
    var mg = GN.manager || {};
    var master = mg.master || {}, outlook = mg.outlook || {}, style = mg.style || {};
    if (!master.funds || !master.funds.length) {
      return ['<div class="fig">经理研究数据尚未生成，请先运行 <code class="inline">src/build_manager.py</code>。</div>', '', '', '', ''];
    }
    var r4 = GN.r4 || null;
    var m = master.manager || {};
    var nClass = 0;
    master.funds.forEach(function (f) { nClass += (f.classes || []).length; });
    var tags = (style.tags || []).map(function (t) { return '<span class="tag" style="background:var(--chip-blue-bg);color:var(--chip-blue-fg);margin:0 6px 6px 0">' + t + '</span>'; }).join('');
    function v2(x, suf) { return (x === null || x === undefined) ? '—' : fn(x, 2) + (suf || ''); }

    var fsx = (GN.r5 || {}).freshness || {};
    function latestD(f) {
      if (f.id === '012920') return fsx.nav_012_latest || '—';
      if (f.id === 'LU3410895810') return fsx.hk_master_nav_latest || '—';
      if (f.id === 'HK0001370094') return fsx.hk_feeder_nav_latest || '—';
      return (fsx.sibling_nav_latest || {})[f.id] || '—';
    }
    var frows = master.funds.map(function (f) {
      var cls = (f.classes || []).map(function (c) { return c.code + '<small>（' + c.cls + '）</small>'; }).join('<br>');
      var hk = f.market.indexOf('香港') === 0;
      var stTxt = f.status || '', stShort = stTxt, stRest = '';
      if (hk) {
        var cut = stTxt.indexOf('：');
        if (cut < 0) cut = stTxt.indexOf('（');
        if (cut < 0) cut = stTxt.length;
        stShort = stTxt.slice(0, cut);
        stRest = stTxt.slice(cut).replace(/^[：:（(]/, '').replace(/）$/, '');
      }
      var stTag = hk ? '<span class="tag" style="background:' + (stShort.indexOf('部分') === 0 ? 'var(--q-warn-bg);color:var(--q-warn-fg)' : 'var(--q-good-bg);color:var(--q-good-fg)') + '">' + stShort + '</span>' : '';
      return '<tr class="' + (f.id === '012920' ? 'hl' : '') + '"><td class="l t"><b>' + f.name + '</b><br><span class="note">' + f.id + ' · ' + f.type + '</span></td>'
        + '<td class="l sm">' + f.market + '<br>' + f.role + '</td>'
        + '<td class="l sm">' + cls + '</td>'
        + '<td>' + (f.inception || '—') + '</td><td>' + latestD(f) + '</td>'
        + '<td class="l sm">' + f.disclosure + '</td>'
        + '<td class="l sm">' + stTag + (hk ? '<span class="note">' + (stRest || '—') + '</span>' : f.status) + '<br><span class="note">' + (f.source || '') + (f.fee ? ' · ' + f.fee : '') + (f.size_usd_yi ? ' · 规模 ' + f.size_usd_yi + ' 亿美元' : '') + '</span></td></tr>';
    }).join('');

    var rp = (outlook.reports || []).slice().reverse();
    var orows = rp.map(function (r) {
      var th = (r.themes || []).slice(0, 6).map(function (t) { return '<span class="tag" style="background:var(--chip-blue-bg);color:var(--chip-blue-fg);margin:0 4px 4px 0">' + t.t + ' ×' + t.n + '</span>'; }).join('');
      var q = (r.quotes || []).map(function (x) { return '「' + x + '」'; }).join('<br>');
      return '<tr><td class="l t"><b>' + r.label + '</b><br><span class="note">' + r.published + ' · ' + r.file + '</span></td>'
        + '<td class="l">' + th + '<div class="note" style="margin-top:6px">' + q + '</div></td></tr>';
    }).join('');

    var cons = (style.consistency || []).map(function (c) {
      return '<tr><td class="l">' + c.theme + '</td><td>' + fn(c.w, 2) + '%</td><td><span class="tag" style="background:' + (c.verdict === '一致' ? 'var(--q-good-bg);color:var(--q-good-fg)' : (c.verdict === '部分一致' ? 'var(--q-warn-bg);color:var(--q-warn-fg)' : 'var(--q-poor-bg);color:var(--q-poor-fg)')) + '">' + c.verdict + '</span></td><td class="l sm">' + c.note + '</td></tr>';
    }).join('');

    var conc = (style.concentration || []).slice().reverse().slice(0, 6).map(function (x) {
      return '<tr><td class="l">' + x.d + '</td><td>' + fn(x.top10, 2) + '%</td><td>' + fn(x.eq, 2) + '%</td></tr>';
    }).join('');
    var cty = (style.countries || []).slice(-1)[0] || { v: {} };
    var ctyRows = Object.keys(cty.v).map(function (k) { return '<tr><td class="l">' + k + '</td><td>' + fn(cty.v[k], 2) + '%</td></tr>'; }).join('');
    var turn = (style.turnover || []).slice().reverse().slice(0, 6).map(function (x) { return '<tr><td class="l">' + x.d + '</td><td>' + x.overlap + ' / 10</td><td>' + fn(x.kept * 100, 0) + '%</td></tr>'; }).join('');
    var fc = style.factor && style.factor.coef ? style.factor.coef : null;

    var kev = (GN.gov && GN.gov.key_events) || null;
    var banner = kev ? '<div class="fig" style="margin-bottom:12px;border-left:3px solid var(--amber)"><div class="note" style="line-height:1.75"><b>关键人 / 产品事件（MR7）：</b>' + kev.alert_banner + '<br><span class="note">监控项：' + (kev.watch || []).join('；') + '</span></div></div>' : '';
    var enterTxt = (r4 && r4.mr6 && r4.mr6.verdict.promote_to_challenger)
      ? '影子挑战者<small>同门篮子 COHORT_T 过 MR6 门槛，challenger 影子运行；主推仍 G4</small>'
      : '否<small>经理 / 同门 / 文本信号未过 MR6 门槛，只展示</small>';

    // ---- V0.4.0 同门画像（MR2）
    var sibBlock = '';
    if (r4) {
      var pf = r4.mr2.per_fund || [];
      var sibRows = pf.map(function (f) {
        var ob = (r4.mr2.overlap_by_fund || {})[f.code] || {};
        var top = (f.top_theme || []).slice(0, 5).map(function (t) { return t.name + ' ' + fn(t.pct_nav, 1) + '%'; }).join('、');
        return '<tr><td class="l t"><b>' + f.name + '</b><br><span class="note">' + f.code + ' · ' + f.periods + ' 期季报</span></td>'
          + '<td>' + fn(f.cr10_mean, 1) + '% / <b>' + fn(f.cr10_last, 1) + '%</b></td>'
          + '<td>' + fn(f.turnover_proxy_mean * 100, 0) + '%</td>'
          + '<td>' + fn(ob.mean_shared, 2) + ' 只<small>（占 012920 前十 ' + fn(ob.mean_target_weight, 1) + '%）</small></td>'
          + '<td class="l sm">' + top + '</td></tr>';
      }).join('');
      var pw = r4.mr2.pairwise || {};
      var pwTxt = Object.keys(pw).map(function (k) {
        var x = pw[k]; return k.replace('_vs_', ' ↔ ') + ' 平均重合 <b>' + fn(x.mean_shared, 2) + '/10</b>（最高 ' + x.max + '，最新 ' + x.last + '）';
      }).join('；');
      var pp = (r4.perf && r4.perf.periods) || [['ytd', '年初至今'], ['1y', '近 1 年'], ['hk', '香港产品成立起']];
      var perfRows = (r4.perf && r4.perf.rows || []).map(function (x) {
        return '<tr' + (x.code === '012920' ? ' class="hl"' : '') + '><td class="l t"><b>' + x.name + '</b><br><span class="note">' + x.code + '</span></td>'
          + '<td class="' + (x.ytd > 0 ? 'up' : (x.ytd < 0 ? 'dn' : '')) + '">' + v2(x.ytd, '%') + '</td>'
          + '<td class="' + (x['1y'] > 0 ? 'up' : (x['1y'] < 0 ? 'dn' : '')) + '">' + v2(x['1y'], '%') + '</td>'
          + '<td class="' + (x.hk > 0 ? 'up' : (x.hk < 0 ? 'dn' : '')) + '">' + v2(x.hk, '%') + '</td></tr>';
      }).join('');
      sibBlock = ''
        + '<div class="fig mt"><div class="fig-h"><span class="cap">同门三只基金画像（2023Q1–2026Q3 · 15 期季报前十，东财公开披露）</span><span class="note">均经官网接口核验现由郑希管理</span></div>'
        + '<div class="tbl-scroll"><table class="tbl tbl-keep tbl-wide"><thead><tr><th class="l">同门基金</th><th>前十占净值<br>均值 / 最新</th><th>前十留存<br>（换手代理）</th><th>与 012920 平均重叠</th><th class="l">最新重仓（2026-09-30）</th></tr></thead><tbody>' + sibRows + '</tbody></table></div>'
        + '<div class="tbl-foot">两两重合：' + pwTxt + '。001513 与 010013 近乎同一组合（同一经理、A 股信息产业/AI 硬件主线），506002 偏科创板、与前者差异大；012920 与同门只在 A 股算力硬件（中际旭创、新易盛、沪电股份）上有交集，主体仓位在海外半导体/AI 硬件。</div></div>'
        + '<div class="fig mt"><div class="fig-h"><span class="cap">同门与香港产品业绩对比（本币、未换算汇率）</span><span class="note">起点不同收益不可直接横比；香港主基金/联接成立晚，跨期为空</span></div>'
        + '<div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">基金 / 份额</th><th>' + pp[0][1] + '</th><th>' + pp[1][1] + '</th><th>' + pp[2][1] + '</th></tr></thead><tbody>' + perfRows + '</tbody></table></div>'
        + '<div class="tbl-foot">本币口径的跨基金收益仅作背景，起点不同、市场不同，不能当作 012920 的标签；模型只从中提取持仓重叠与经理 A 股观点信号。</div></div>';
    }

    // ---- V0.4.0 香港影子（MR4）
    var hkBlock = '';
    if (r4 && r4.mr4) {
      var h = r4.mr4;
      var hkTop = (h.top10 || []).map(function (x) {
        return '<tr><td>' + x.rank + '</td><td class="l"><b>' + x.name + '</b><br><span class="note">' + x.code + '</span></td><td>' + fn(x.weight, 2) + '%</td></tr>';
      }).join('');
      var regTxt = Object.keys(h.region || {}).map(function (k) { return k + ' <b>' + fn(h.region[k], 2) + '%</b>'; }).join(' · ');
      var secTxt = Object.keys(h.sector || {}).filter(function (k) { return k !== '注'; }).map(function (k) { return k + ' ' + fn(h.sector[k], 2) + '%'; }).join(' · ');
      var cm = h.commentary || {};
      var cmHtml = [['市场回顾', cm.market], ['组合定位', cm.positioning], ['11 月调整', cm.adjustment], ['市场展望', cm.outlook]].map(function (x) {
        return '<div style="margin-top:6px"><b>' + x[0] + '：</b>' + (x[1] || '') + '</div>';
      }).join('');
      var ovl = h.overlap || {};
      var ovlFull = (ovl.with_012920_full_2026_06_30 || []).map(function (x) { return x.name_cn + ' ' + fn(x.pct_nav, 2) + '%'; }).join('、') || '无';
      var hp = h.performance || {};
      var fp = h.feeder_perf || {};
      hkBlock = ''
        + '<div class="fig"><div class="fig-h"><span class="cap">主基金月报（2026-11-30，成立以来第 4 个月）</span><span class="note">易方达（香港）官网 PDF · 图表文字层缺失，人工放大逐项校对</span></div>'
        + '<div class="g g-2" style="margin-top:8px">'
        + '  <div><div class="note" style="margin-bottom:6px"><b>前十大（% 净值）</b></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th>#</th><th class="l">持仓</th><th>权重</th></tr></thead><tbody>' + hkTop + '</tbody></table></div></div>'
        + '  <div><div class="note" style="margin-bottom:6px"><b>地区分布：</b>' + regTxt + '</div>'
        + '    <div class="note" style="margin-bottom:6px"><b>行业：</b>' + secTxt + '</div>'
        + '    <div class="note" style="line-height:1.7"><b>结构解读：</b>前十大中仅 7 只为股票（合计约 27.0%），另含 2 只美国国库券 18.48% 与汇丰美元流动基金 4.26%，现金/短债缓冲约 22.7%；股票篮子以美股大盘 AI/消费/医药为主（MSFT、AMZN、NET、KO、V、TMO、COHR），与 012920 的高集中半导体算力结构差异明显。成立 4 个月、规模 0.96 亿美元，建仓期与低仓位会稀释与 012920 的联动。</div>'
        + '    <div class="note" style="margin-top:8px;line-height:1.7"><b>01/21–02/11 美债：</b>2026-11-30 报表口径为短债现金管理，不参与股票风格暴露。</div></div>'
        + '</div></div>'
        + '<div class="fig mt"><div class="fig-h"><span class="cap">月度市场评论（原文摘录，来自月报第 2 页）</span></div><div class="note" style="line-height:1.75">' + cmHtml + '</div></div>'
        + '<div class="g g-2 mt">'
        + '  <div class="fig"><div class="fig-h"><span class="cap">影子对照：与 012920 的重叠和相关性</span></div><ul class="bullets">'
        + '    <li><b>持股重叠：</b>与 012920 2026-09-30 前十大 <b>0 只</b>重合；与 2026-06-30 全持仓仅 ' + ovlFull + '（长尾仓位）。</li>'
        + '    <li><b>主题交集：</b>同在 AI 科技，但 master 偏美股大盘 AI 应用/软件（MSFT、NET）与消费医药，012920 偏半导体/AI 硬件（TSM、NVDA、INTC、ASML）。</li>'
        + '    <li><b>净值相关（方向参考）：</b>' + fn((hp.corr_daily_usd_local || 0) * 100, 0) + '%（' + hp.common_start + ' → ' + hp.common_end + '，' + hp.n + ' 个共同交易日）；区间收益 012920 ' + fn(hp.cum_012920, 2) + '% vs master(USD) ' + fn(hp.cum_hk_master_usd, 2) + '%。</li>'
        + '    <li><b>不作标签：</b>币种不同（人民币 vs 美元）、样本仅 ' + (hp.n || '—') + ' 日、master 仍在建仓，未过 MR6 不进入模型。</li></ul></div>'
        + '  <div class="fig"><div class="fig-h"><span class="cap">联接基金（feeder，HK0001370094）</span></div><ul class="bullets">'
        + '    <li>成立 2026-11-26，官网仅有招募说明书/产品资料概要，<b>月报尚未上线</b>；净值自 2026-11-27 起 20 个交易日（HKD/RMB/USD 三类）。</li>'
        + '    <li>与 master(HKD) 日收益相关 ' + fn((fp.corr || 0) * 100, 0) + '%；区间收益 feeder ' + fn(fp.cum_feeder, 2) + '% vs master ' + fn(fp.cum_master, 2) + '%（成立初期建仓/现金拖累，样本 20 日，不作结论）。</li>'
        + '    <li>按规则 feeder 与 master <b>不相加</b>，均只作为影子观察。</li></ul></div>'
        + '</div>';
    } else {
      var hk = master.funds.filter(function (f) { return f.market.indexOf('香港') === 0; });
      hkBlock = hk.map(function (f) {
        return '<div class="fig" style="margin-top:10px"><div class="fig-h"><span class="cap">' + f.name + '</span><span class="note">' + f.id + ' · 成立 ' + (f.inception || '—') + '</span></div>'
          + '<div class="note" style="line-height:1.75">' + (f.disclosure || '') + '<br>' + (f.fee || '') + (f.size_usd_yi ? ' · 产品规模 ' + f.size_usd_yi + ' 亿美元' : '') + '</div></div>';
      }).join('');
    }

    // ---- V0.4.0 同门协同与 MR6 消融
    var mr6Block = '';
    if (r4) {
      var co = (r4.mr3.coheld || []);
      var coMap = {}; co.forEach(function (x) { coMap[x[0]] = x; });
      var convRows = (r4.mr3.conviction || []).slice(0, 8).map(function (x) {
        var fw = x.funds || {};
        var mark = coMap[x.code] ? '<span class="tag" style="background:var(--q-good-bg);color:var(--q-good-fg)">012920 前十 ' + fn(coMap[x.code][2], 2) + '%</span>' : '<span class="note">—</span>';
        return '<tr><td class="l t"><b>' + x.name + '</b><br><span class="note">' + x.code + '</span></td><td>' + x.n + ' / 3</td><td>' + fn(x.avg_w, 2) + '%</td>'
          + '<td>' + v2(fw['001513'], '%') + '</td><td>' + v2(fw['010013'], '%') + '</td><td>' + v2(fw['506002'], '%') + '</td><td>' + mark + '</td></tr>';
      }).join('');
      var ovRows = (r4.mr3.overlap_series || []).slice().reverse().map(function (r) {
        function cell(c) { var x = r[c]; return x ? (x.n + ' 只 · ' + fn(x.w, 1) + '%') : '—'; }
        return '<tr' + (r.d === '2026-09-30' ? ' class="hl"' : '') + '><td class="l">' + r.d + '</td><td>' + cell('001513') + '</td><td>' + cell('010013') + '</td><td>' + cell('506002') + '</td></tr>';
      }).join('');
      var mm = r4.mr6.metrics || {};
      var mrows6 = [['G4_base', 'G4 主推（基准）'], ['G4+COHORT_T', 'G4 + 同门篮子（同日）'], ['G4+COHORT_T-1', 'G4 + 同门篮子（滞后 1 日）'],
                    ['G5_base', 'G5 岭回归（基准）'], ['G5+COHORT_T', 'G5 + 同门篮子（同日）'], ['G5+COHORT_T-1', 'G5 + 同门篮子（滞后 1 日）']].map(function (x) {
        var v = mm[x[0]]; if (!v) return '';
        return '<tr class="' + (x[0].indexOf('COHORT_T') > 0 && x[0].indexOf('T-1') < 0 ? 'hl' : '') + '"><td class="l t">' + x[1] + '</td><td>' + fn(v.mae, 3) + '</td><td>' + fn(v.rmse, 3) + '</td><td>' + fn(v.hit * 100, 1) + '%</td><td>' + fn(v.corr, 3) + '</td><td>' + fn(v.within_0_5 === undefined ? v['within_0.5pp'] * 100 : v.within_0_5, 1) + '%</td></tr>';
      }).join('');
      var sg = r4.mr6.significance || {};
      var sgRows = [['G4+COHORT_T_vs_G4', 'G4 + 同门（同日） vs G4'], ['G5+COHORT_T_vs_G5', 'G5 + 同门（同日） vs G5'],
                    ['G4+COHORT_T-1_vs_G4', 'G4 + 同门（滞后 1 日） vs G4'], ['G5+COHORT_T-1_vs_G5', 'G5 + 同门（滞后 1 日） vs G5']].map(function (x) {
        var v = sg[x[0]]; if (!v) return '';
        var ok = v.significant_better;
        var judged = ok ? '显著改善' : (v.improvement_pp > 0 ? '正向但未过门槛' : '变差');
        return '<tr><td class="l t">' + x[1] + '</td><td>' + (v.improvement_pp >= 0 ? '+' : '') + fn(v.improvement_pp, 4) + 'pp</td><td>' + fn(v.dm.p_value, 4) + '</td>'
          + '<td>[' + fn(v.boot.ci_lo, 4) + ', ' + fn(v.boot.ci_hi, 4) + ']</td><td><span class="tag" style="background:' + (ok ? 'var(--q-good-bg);color:var(--q-good-fg)' : (v.improvement_pp > 0 ? 'var(--q-warn-bg);color:var(--q-warn-fg)' : 'var(--q-poor-bg);color:var(--q-poor-fg)')) + '">' + judged + '</span></td></tr>';
      }).join('');
      var byRows = Object.keys(r4.mr6.by_year || {}).map(function (y) {
        var v = r4.mr6.by_year[y];
        return '<tr><td class="l">' + y + '<span class="note"> n=' + v.n + '</span></td><td>' + fn(v.g4, 3) + '</td><td>' + fn(v.g4_cohort_sameday_info, 3) + '</td><td>' + fn(v.g5, 3) + '</td><td>' + fn(v.g5_cohort_sameday_info, 3) + '</td></tr>';
      }).join('');
      var wRows = Object.keys(r4.mr6.sensitivity_W || {}).map(function (w) {
        var v = r4.mr6.sensitivity_W[w];
        return '<tr><td class="l">W=' + w + '<span class="note"> n=' + v.n + '</span></td><td>' + fn(v.base, 3) + '</td><td>' + fn(v.cohort, 3) + '</td><td class="' + (v.cohort < v.base ? 'up' : 'dn') + '">' + (v.cohort < v.base ? '−' : '+') + fn(Math.abs(v.base - v.cohort), 3) + '</td></tr>';
      }).join('');
      var verdict = r4.mr6.verdict || {};
      mr6Block = foldSec('同门协同（MR3）与 MR6 因子消融', '2026-09-30 季报 · ' + (r4.mr6.sample ? r4.mr6.sample.start + '→' + r4.mr6.sample.end : '—') + ' · n=' + (r4.mr6.sample ? r4.mr6.sample.n : '—'), ''
        + '<div class="g g-2">'
        + '    <div class="fig"><div class="fig-h"><span class="cap">同门信念分（3 只基金季报前十大共持，2026-09-30）</span></div>'
        + '      <div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">股票</th><th>持有同门</th><th>平均权重</th><th>001513</th><th>010013</th><th>506002</th><th>012920</th></tr></thead><tbody>' + convRows + '</tbody></table></div>'
        + '      <div class="tbl-foot">同门共持最强的源杰科技、长鑫科技各被 3 只同门持有；012920 2026-09-30 前十中有 <b>' + r4.mr3.coheld_n + ' 只</b>与同门共持（中际旭创、新易盛、沪电股份），合计占 012920 前十权重 <b>' + fn(r4.mr3.coheld_w, 1) + '%</b>。按 MR3 规则：信念分只用于 G3 50/50 先验复核，<b>不反推个股权重</b>。</div></div>'
        + '    <div class="fig"><div class="fig-h"><span class="cap">012920 与同门前十大重叠（季报，15 期）</span><span class="note">只数 · 占 012920 前十权重</span></div>'
        + '      <div class="tbl-scroll" style="max-height:300px;overflow:auto"><table class="tbl"><thead><tr><th class="l">报告期</th><th>001513</th><th>010013</th><th>506002</th></tr></thead><tbody>' + ovRows + '</tbody></table></div></div>'
        + '  </div>'
        + '  <div class="fig mt"><div class="fig-h"><span class="cap">MR6 消融：同门篮子日收益 r_cohort 作为候选因子（同窗口 W=20、LAG=2、同一公共样本）</span></div>'
        + '    <div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">模型</th><th>MAE</th><th>RMSE</th><th>方向命中<small style="font-weight:400"> · walk-forward 回放</small></th><th>相关</th><th>≤0.5pp</th></tr></thead><tbody>' + mrows6 + '</tbody></table></div>'
        + '    <div class="tbl-scroll mt"><table class="tbl"><thead><tr><th class="l">显著性（相对各自基准）</th><th>MAE 改善</th><th>DM p</th><th>Bootstrap 95% CI</th><th>判定</th></tr></thead><tbody>' + sgRows + '</tbody></table></div>'
        + '    <div class="note" style="margin-top:8px;line-height:1.7"><b>时点口径：</b>' + (r4.mr6.timing_note || '') + '</div>'
        + '  </div>'
        + '  <div class="g g-2 mt">'
        + '    <div class="fig"><div class="fig-h"><span class="cap">分年度 MAE（G4 / G5 通道）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">年份</th><th>G4</th><th>G4+COHORT_T</th><th>G5</th><th>G5+COHORT_T</th></tr></thead><tbody>' + byRows + '</tbody></table></div></div>'
        + '    <div class="fig"><div class="fig-h"><span class="cap">窗口 W 敏感性（G4 通道）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">窗口</th><th>G4</th><th>+COHORT_T</th><th>差</th></tr></thead><tbody>' + wRows + '</tbody></table></div></div>'
        + '  </div>'
        + '  <div class="fig mt" style="border-left:3px solid ' + (verdict.promote_to_challenger ? 'var(--green)' : 'var(--up)') + '"><div class="note" style="line-height:1.8"><b>MR6 结论：</b>'
        + (function () {
          var s4 = (r4.mr6.significance || {})['G4+COHORT_T_vs_G4'] || {};
          var s5 = (r4.mr6.significance || {})['G5+COHORT_T_vs_G5'] || {};
          var txt = 'COHORT_T 在 G4 通道（MAE ' + fn(r4.mr6.metrics.G4_base.mae, 3) + '→' + fn(r4.mr6.metrics['G4+COHORT_T'].mae, 3) + '，DM p=' + fn((s4.dm || {}).p_value, 4) + '，' + (s4.significant_better ? '显著改善' : '未过显著性门槛') + '）与 G5 通道（' + fn(r4.mr6.metrics.G5_base.mae, 3) + '→' + fn(r4.mr6.metrics['G5+COHORT_T'].mae, 3) + '，DM p=' + fn((s5.dm || {}).p_value, 4) + '，' + (s5.significant_better ? '显著改善' : '未过显著性门槛') + '）表现分化。';
          if (verdict.promote_to_challenger) {
            txt += (s4.significant_better && s5.significant_better)
              ? '按规则两条通道均过门槛 → <b>晋升 challenger（影子运行）</b>，不替换 champion G4。'
              : ((s5.significant_better ? '仅 G5 通道过门槛' : (s4.significant_better ? '仅 G4 通道过门槛' : '未达双门槛')) + '；按规则（任一通道显著即可）<b>晋升 challenger（影子运行）</b>，不替换 champion G4。');
          } else {
            txt += '未通过显著性门槛，仅作解释性信号。';
          }
          return txt;
        })()
        + ' 需保留的疑点：增益主要集中在 2025 年（G4 0.486→0.430），2024 与 2026 的 G4 通道基本持平或略差；W=10 时无增益（W≥15 才为正）；滞后 1 日的保守版本不显著。故只进入影子专家/监控，待 2027 lockbox 继续检验。</div></div>'
        + '', false);
    }

    // ---- V0.5.0 补齐：公告日 / 全持仓 / 汇率 / 披露频率 / 剩余消融
    var r5 = GN.r5 || null;
    var r5Block = '';
    if (r5) {
      var f26 = (r5.cohort_full_overlap || {})['2026-06-30'] || {};
      var fnames = { '001513': '001513 信息产业', '010013': '010013 信息行业精选', '506002': '506002 科创板定开' };
      var fullRows = Object.keys(fnames).map(function (fc) {
        var v = f26[fc] || {};
        return '<tr><td class="l t"><b>' + fnames[fc] + '</b></td><td>' + (v.full_n || '—') + '</td><td><b>' + (v.shared_n || '—') + '</b></td>'
          + '<td>' + fn(v.shared_weight_in_012920_pct, 2) + '%</td><td>' + (v.top10_shared_n || 0) + ' 只<small>（' + fn((v.top10_recall_of_full_overlap || 0) * 100, 1) + '%）</small></td></tr>';
      }).join('');
      var trans = r5.transitions || {};
      var trRows = Object.keys(fnames).map(function (fc) {
        var t = (trans[fc] || {}).latest || {};
        return '<tr><td class="l t"><b>' + fnames[fc] + '</b><span class="note"> ' + (t.from || '') + '→' + (t.to || '') + '</span></td>'
          + '<td class="l sm">' + ((t.new || []).join('、') || '—') + '</td><td class="l sm">' + ((t.exit || []).join('、') || '—') + '</td><td>' + fn((t.turnover || 0) * 100, 0) + '%</td></tr>';
      }).join('');
      var cb = r5.country_bias || {};
      var cbRows = Object.keys(fnames).map(function (fc) {
        var l = (cb[fc] || {}).latest || {};
        return '<tr><td class="l">' + fnames[fc] + '</td><td>' + fn(l.A, 2) + '%</td><td>' + fn(l.HK, 2) + '%</td><td>' + fn(l.US, 2) + '%</td><td>' + fn(l.JP, 2) + '%</td></tr>';
      }).join('');
      var fxo = r5.mr4_fx || {};
      var fxRows = [['master_usd_cny', '香港主基金 USD→CNY'], ['master_hkd_cny', '香港主基金 HKD→CNY']].map(function (x) {
        var v = fxo[x[0]]; if (!v) return '';
        return '<tr><td class="l">' + x[1] + '</td><td>' + v.n + ' 日</td><td>' + fn(v.corr_local, 3) + '</td><td><b>' + fn(v.corr_cny, 3) + '</b></td><td>' + fn(v.cum_012, 2) + '% / ' + fn(v.cum_hk_cny, 2) + '%</td></tr>';
      }).join('');
      var fr = fxo.feeder_rmb_vs_012920;
      if (fr) fxRows += '<tr><td class="l">联接 RMB 份额 vs 012920</td><td>' + fr.n + ' 日</td><td>—</td><td><b>' + fn(fr.corr, 3) + '</b></td><td>' + fn(fr.cum_012, 2) + '% / ' + fn(fr.cum_feeder, 2) + '%</td></tr>';
      var freq = r5.disclosure_frequency || [];
      var freqRows = freq.map(function (x) {
        return '<tr><td class="l t"><b>' + x.product + '</b></td><td class="l sm">' + x.nav + '</td><td class="l sm">' + x.report + '</td><td><span class="tag" style="background:' + (x.status === '正常' ? 'var(--q-good-bg);color:var(--q-good-fg)' : 'var(--q-warn-bg);color:var(--q-warn-fg)') + '">' + x.status + '</span>' + (x.gap ? '<div class="note" style="margin-top:4px">' + x.gap + '</div>' : '') + '</td></tr>';
      }).join('');
      var mr = r5.mr6_r5 || {};
      var ab = [];
      function abRow(label, v) {
        if (!v) return '';
        var ok = v.significant_better;
        return '<tr><td class="l t">' + label + '</td><td>' + fn(v.old_mae, 3) + '</td><td>' + fn(v.new_mae, 3) + '</td><td class="' + (v.delta_pp < 0 ? 'up' : 'dn') + '">' + (v.delta_pp >= 0 ? '+' : '') + fn(v.delta_pp, 3) + 'pp</td><td>' + fn(v.dm_p, 4) + '</td><td>[' + fn(v.boot_ci[0], 4) + ', ' + fn(v.boot_ci[1], 4) + ']</td><td><span class="tag" style="background:' + (ok ? 'var(--q-good-bg);color:var(--q-good-fg)' : 'var(--q-poor-bg);color:var(--q-poor-fg)') + '">' + (ok ? '显著改善' : '不显著/变差') + '</span></td></tr>';
      }
      if (mr.theme_etf) {
        ab.push(abRow('G4 + 文本主题 ETF 组合', mr.theme_etf.G4_plus_theme));
        ab.push(abRow('G5 + 文本主题 ETF 组合', mr.theme_etf.G5_plus_theme));
      }
      if (mr.g3_dynamic_lambda) {
        ab.push(abRow('G4 + G3 动态 λ_t 收缩', mr.g3_dynamic_lambda.G4_dyn));
        ab.push(abRow('G5 + G3 动态 λ_t 收缩', mr.g3_dynamic_lambda.G5_dyn));
      }
      var pend = (r5.pending || []).map(function (x) {
        return '<li><b>' + x.item + '</b>：' + x.status + '<span class="note">（' + x.owner + '）</span></li>';
      }).join('');
      var fs = r5.freshness || {};
      var pit = r5.pit || {};
      var metaHk = (r5.mr7 && r5.mr7.share_class_ids) || {};
      r5Block = foldSec('V0.5.0 补齐：公告日、全持仓、汇率折算与剩余消融', '同门 PIT 公告覆盖 ' + (pit.coverage || '—') + ' · 最新 2026Q3 公告 ' + ((pit.latest_publish || {})['001513'] || '—'), ''
        + '<div class="fig"><div class="fig-h"><span class="cap">同门 2026-06-30 全持仓 vs 012920 同报告期全持仓（中报）</span><span class="note">前十仅覆盖全持仓重叠的 2%–5%，只看前十会严重低估共持度</span></div>'
        + '    <div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">同门基金</th><th>全持仓只数</th><th>与 012920 共持只数</th><th>占 012920 权重</th><th>前十捕获重叠</th></tr></thead><tbody>' + fullRows + '</tbody></table></div>'
        + '    <div class="tbl-foot">PIT：季报公告日平均滞后 ' + fn(((pit.mean_lag_days || {})['001513'] || 0), 1) + ' 天，15 期覆盖率 ' + (pit.coverage || '—') + '；全持仓来自半年报（公告日 2026-08-31），季报前十与中报全持仓分别按各自公告日生效。</div></div>'
        + '  <div class="g g-2 mt">'
        + '    <div class="fig"><div class="fig-h"><span class="cap">最新一季新进 / 退出（2026Q3，前十环比）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">基金</th><th class="l">新进</th><th class="l">退出</th><th>换手代理</th></tr></thead><tbody>' + trRows + '</tbody></table></div></div>'
        + '    <div class="fig"><div class="fig-h"><span class="cap">同门前十区域偏向（2026-09-30，按代码市场）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">基金</th><th>中国内地</th><th>中国香港</th><th>美国</th><th>日本</th></tr></thead><tbody>' + cbRows + '</tbody></table></div></div>'
        + '  </div>'
        + '  <div class="g g-2 mt">'
        + '    <div class="fig"><div class="fig-h"><span class="cap">MR4 补齐：本币 vs 汇率折算（CNY）后相关性</span></div>'
        + '      <div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">口径</th><th>样本</th><th>本币相关</th><th>CNY 折算相关</th><th>区间收益（012920 / 对应）</th></tr></thead><tbody>' + fxRows + '</tbody></table></div>'
        + '      <div class="tbl-foot">换算用 fx_mid（USD/CNY、HKD/CNY）；折算后相关性由 0.940 升至 0.941，结论不变（方向参考，不进模型）。月报 PDF ' + ((r5.mr7 || {}).share_class_ids ? '已补 sha256 与页码引用' : '') + '。</div></div>'
        + '    <div class="fig"><div class="fig-h"><span class="cap">披露频率「应有 vs 实际」</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">产品</th><th class="l">净值</th><th class="l">定期报告</th><th>状态 / 缺口</th></tr></thead><tbody>' + freqRows + '</tbody></table></div></div>'
        + '  </div>'
        + '  <div class="fig mt"><div class="fig-h"><span class="cap">MR6 剩余消融：文本主题 ETF 组合、G3 动态 λ_t（同一公共样本 n=' + (GN.sample ? GN.sample.n : (r4.mr6.sample ? r4.mr6.sample.n : '—')) + '，W=20 LAG=2）</span><span class="note">DM p 与 bootstrap 双门槛；未显著 → 不改主推 G4</span></div>'
        + '    <div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">候选</th><th>原 MAE</th><th>新 MAE</th><th>ΔMAE</th><th>DM p</th><th>Bootstrap 95% CI</th><th>判定</th></tr></thead><tbody>' + ab.join('') + '</tbody></table></div>'
        + '    <div class="tbl-foot">文本主题 ETF 组合（SOXX/XLK/XLC/XLV/XLI/XLY/XLP）与 SMH 相关 0.84，加入后 G4 MAE 0.504→0.520、G5 0.531→0.561（均变差）；动态 λ_t 对 G4 0.504→0.507 不显著、G5 变差。结论：' + ((mr.verdict || {}).action || '不改主推') + '。</div></div>'
        + '  <div class="fig mt"><div class="fig-h"><span class="cap">V0.5.0 待办与客观阻塞项</span></div><ul class="bullets">' + pend + '</ul>'
        + '    <div class="note" style="margin-top:6px">数据新鲜度：012920 净值至 ' + (fs.nav_012_latest || '—') + '，同门净值至 ' + ((fs.sibling_nav_latest || {})['001513'] || '—') + '，香港主基金至 ' + (fs.hk_master_nav_latest || '—') + '，联接至 ' + (fs.hk_feeder_nav_latest || '—') + '。份额核验：' + (metaHk.note || '') + '。</div></div>'
        + '', false);
    }

    var mgCards = master.funds.map(function (f) {
      var cls = (f.classes || []).map(function (c) { return c.code + '<small>' + c.cls + '</small>'; }).join(' · ');
      return '<div class="mg-card' + (f.id === '012920' ? ' hl' : '') + '">'
        + '<div class="mg-top"><b>' + f.name + '</b><span class="mg-code">' + f.id + '</span></div>'
        + '<div class="mg-sub">' + f.type + ' · ' + f.market + ' · ' + f.role + '</div>'
        + '<div class="mg-classes">' + cls + '</div>'
        + '<div class="mg-meta"><span>成立 ' + (f.inception || '—') + '</span><span>净值 ' + latestD(f) + '</span><span>' + (f.disclosure || '') + '</span></div>'
        + (function () {
          var st = f.status || '';
          if (st.indexOf('用户清单') === 0) return '';
          if (st.indexOf('已核验') === 0) st = '本站主数据 · 已核验';
          else if (st.indexOf('官方核验') === 0) st = '官方资料核验';
          else if (st.indexOf('部分核验') === 0) st = '份额代码待核验';
          return st ? '<div class="mg-status">' + st + '</div>' : '';
        })()
        + ((f.fee || f.size_usd_yi) ? '<div class="mg-src">' + [f.fee, (f.size_usd_yi ? '规模 ' + f.size_usd_yi + ' 亿美元' : '')].filter(Boolean).join(' · ') + '</div>' : '')
        + '</div>';
    }).join('');

    var fh = (style.factor_history || []).slice(-12).reverse();
    var fhr = fh.map(function (x) { return '<tr><td class="l">' + x.d + '</td><td>' + fn(x.alpha, 2) + '%</td><td>' + fn(x.beta, 2) + '</td><td>' + fn(x.gamma, 2) + '</td><td>' + fn(x.delta, 2) + '</td></tr>'; }).join('');
    var ind = (style.industry || []).slice(-1)[0] || { v: {} };
    var indr = Object.keys(ind.v || {}).sort(function (a, b) { return ind.v[b] - ind.v[a]; }).slice(0, 6).map(function (k) { return '<tr><td class="l">' + k + '</td><td>' + fn(ind.v[k], 2) + '%</td></tr>'; }).join('');

    var styleTables = '<div class="g g-3">'
      + '<div class="fig"><div class="fig-h"><span class="cap">前十集中度与股票仓位</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">季度</th><th>前十占净值</th><th>股票仓位</th></tr></thead><tbody>' + conc + '</tbody></table></div></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">最新国别分布（' + ((style.countries || []).slice(-1)[0] || {}).d + '）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">国家 / 地区</th><th>占净值</th></tr></thead><tbody>' + ctyRows + '</tbody></table></div></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">前十留存（换手代理）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">季度</th><th>留存只数</th><th>留存率</th></tr></thead><tbody>' + turn + '</tbody></table></div></div>'
      + '</div>'
      + '<div class="g g-2 mt">'
      + '<div class="fig"><div class="fig-h"><span class="cap">风格暴露历史：G4 滚动系数（抽样 ' + (style.factor_history_n || 0) + ' 日中近 12 点）</span></div><div class="tbl-scroll"><table class="tbl tbl-keep tbl-wide"><thead><tr><th class="l">日期</th><th>α/日</th><th>β core</th><th>γ SMH</th><th>δ 创业板</th></tr></thead><tbody>' + fhr + '</tbody></table></div></div>'
      + '<div class="fig"><div class="fig-h"><span class="cap">最新行业分布（' + ind.d + '，报告行业表口径）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">行业</th><th>占净值</th></tr></thead><tbody>' + indr + '</tbody></table></div><div class="note" style="margin-top:6px">行业表为报告组合层面；个股行业字段因原文仅提供组合表而留空。</div></div>'
      + '</div>';

    var bannerCompact = kev ? '<div class="notice"><b>关键人 / 产品事件</b> ' + kev.alert_banner + '</div>' : '';

    var notesBody = '<ul class="bullets">'
      + '<li><b>MR6 门槛</b>：同门、香港、文本信号必须先在同一公共样本上显著降低误差（DM p&lt;0.05 且 bootstrap 95% CI 不跨 0），未过门槛只展示、不进模型。</li>'
      + (r4 && r4.mr6.verdict.promote_to_challenger
        ? (function () {
            var mm6 = r4.mr6.metrics, sg6 = r4.mr6.significance || {};
            var s4 = sg6['G4+COHORT_T_vs_G4'] || {}, s5 = sg6['G5+COHORT_T_vs_G5'] || {};
            var win = s4.significant_better && s5.significant_better ? 'G4 / G5 双通道' : (s5.significant_better ? 'G5 通道' : (s4.significant_better ? 'G4 通道' : '边缘通道'));
            return '<li><b>V0.4.0 结果</b>：同门篮子 COHORT_T 在 <b>' + win + '</b> 显著改善（G4 ' + fn(mm6.G4_base.mae, 3) + '→' + fn(mm6['G4+COHORT_T'].mae, 3) + '，p=' + fn((s4.dm || {}).p_value, 3) + '；G5 ' + fn(mm6.G5_base.mae, 3) + '→' + fn(mm6['G5+COHORT_T'].mae, 3) + '，p=' + fn((s5.dm || {}).p_value, 3) + '），按任一通道显著规则晋升 <b>challenger 影子</b>；champion 仍为 G4 + G7。2027 lockbox 继续验证。</li>';
          })()
        : '<li><b>V0.4.0 结果</b>：同门篮子未过门槛，仅解释性展示。</li>')
      + '<li><b>香港影子</b>：master 月报前十大与 012920 2026Q3 前十零重叠；净值相关 ' + fn(((r4 && r4.mr4 && r4.mr4.performance && r4.mr4.performance.corr_daily_usd_local) || 0) * 100, 0) + '%（' + ((r4 && r4.mr4 && r4.mr4.performance && r4.mr4.performance.n) || '—') + ' 日，本币），仅作方向参考，币种不同、建仓期短，不进模型。</li>'
      + '<li><b>份额代码核验</b>：联接基金 A 类累积港元为 HK0001370094；官网列表另显示 A 类累积美元 HK0001370086。份额代码与币种标注「部分核验」，待官网文件再确认。</li>'
      + '</ul>';

    var panels = [
      { label: '产品与风格', html: '<section class="sec" style="margin-top:0">'
        + '<div class="sec-h"><h3>基金经理与在管产品</h3><span class="meta">截至 ' + m.as_of + '</span></div>'
        + '<div class="facts">'
        + '  <div class="fact w2"><div class="k">基金经理</div><div class="v">' + m.name + '<small>' + m.company + ' · ' + m.titles + '</small></div></div>'
        + '  <div class="fact"><div class="k">在任产品</div><div class="v">' + master.funds.length + ' 只<small>内地公募 4 只 + 香港 2 只</small></div></div>'
        + '  <div class="fact"><div class="k">份额代码</div><div class="v">' + nClass + ' 个<small>含 A/C/T、美元/港元/人民币份额</small></div></div>'
        + '  <div class="fact"><div class="k">进入模型？</div><div class="v">' + enterTxt + '</div></div>'
        + '</div>'
        + '<div class="mg-grid mt">' + mgCards + '</div>'
        + '<div class="note" style="margin-top:8px">来源：基金合同、定期报告、基金公司官网；披露与净值日期截至 ' + String(master.retrieved_at || '').replace('T', ' ').slice(0, 16) + '。</div>'
        + '</section>'
        + '<section class="sec">'
        + '<div class="sec-h"><h3>风格画像</h3><span class="meta">由持仓与因子暴露计算</span></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">风格标签</span></div><div style="margin-top:8px">' + tags + '</div>'
        + (fc ? '<div class="note" style="margin-top:8px">G4 因子暴露（' + style.factor.as_of + '）：α ' + fn(fc.alpha_pct, 2) + '%/日 · β(core) ' + fn(fc.beta_core, 2) + ' · γ(SMH) ' + fn(fc.gamma_smh, 2) + ' · δ(创业板) ' + fn(fc.delta_cn, 2) + '。β&lt;1 表示持仓篮子波动小于官方净值；γ 为负表示 SMH 上涨日净值相对核心略弱。</div>' : '')
        + '</div>'
        + foldSec('风格数据明细', '集中度 · 国别 · 换手代理 · 暴露历史 · 行业分布', styleTables, false)
        + '</section>'
      },
      { label: '同门对比', html: (sibBlock || '<div class="note">暂无同门数据</div>') + mr6Block },
      { label: '香港产品', html: '<section class="sec" style="margin-top:0">'
        + '<div class="sec-h"><h3>香港同策略影子</h3><span class="meta">月报 2026-11-30 · 未进模型 · 仅影子观察</span></div>' + hkBlock + '</section>' },
      { label: '投资主题', html: '<section class="sec" style="margin-top:0">'
        + '<div class="sec-h"><h3>投资展望与持仓一致性</h3><span class="meta">' + (outlook.reports || []).length + ' 份定期报告 · ' + (outlook.caveat || '') + '</span></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">文本主题 → 持仓一致性（2026Q3 前十）</span><span class="note">文本提到 ≠ 已配置</span></div>'
        + '<div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">主题</th><th>前十权重</th><th>判定</th><th class="l">说明</th></tr></thead><tbody>' + cons + '</tbody></table></div></div>'
        + foldSec('历次报告主题词频与原文摘录', (outlook.reports || []).length + ' 份报告 · 规则计数，不产生权重', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">报告</th><th class="l">主题词频与原文摘录</th></tr></thead><tbody>' + orows + '</tbody></table></div></div>', false)
        + '</section>' },
      { label: '研究底稿', html: bannerCompact
        + r5Block
        + foldSec('门槛与待办', 'MR6 / MR2 / MR3 / MR4', notesBody, false) }
    ];

    return panels;
  }

  function viewManager() {
    var mr = (D && D.research) || null;
    if (mr && window.FV && window.FV.managerPanels) {
      var ps = window.FV.managerPanels(mr);
      if (ps && ps.length) return renderManagerConsole(ps);
    }
    return renderManagerConsole(IS_LEGACY ? managerPanels012920() : managerPanelsGeneric());
  }

  function mainRoll20() {
    var errs = [];
    for (var i = validA.length - 1; i >= 0 && errs.length < 20; i--) {
      var pv = predOf(validA[i]), y = validA[i].y;
      if (has(pv) && has(y)) errs.push(Math.abs(pv - y));
    }
    return errs.length ? errs.reduce(function (a, b) { return a + b; }, 0) / errs.length : null;
  }
  function metricSample(m) {
    if (!m || !has(m.n)) return null;
    var n = Number(m.n);
    if (!isFinite(n) || n <= 0 || n > N) return null;
    return { start: P.dates[N - n] || '', end: P.dates[N - 1] || '', n: n };
  }
  function overviewLive() {
    var rt = RS.data || {}, tb = rt.t || {}, gl = GN.live || {};
    var date = tb.vd || gl.valuation_date || M.live_date || '';
    var useT = !!tb.vd && (tb.vd !== (gl.valuation_date || '') || has(tb.main) || has(tb[CHAMP]));
    var pctV = null, est = null, i80 = null, i95 = null;
    if (useT) {
      pctV = has(tb.main) ? tb.main : tb[CHAMP];
      est = has(tb.navMain) ? tb.navMain : (CHAMP === 'g4' ? tb.nav4 : null);
      i80 = tb.i80; i95 = tb.i95;
    }
    var sameDate = date === (gl.valuation_date || '');
    if (!has(pctV)) pctV = has(gl.main_pct) ? gl.main_pct : (CHAMP === 'g4' ? gl.g4_calib_pct : null);
    if (!has(est)) est = has(gl.est_nav_main) ? gl.est_nav_main : (CHAMP === 'g4' ? gl.est_nav_g4 : null);
    if (!has(pctV) && !useT) pctV = predOf(latestA);
    if (!has(i80) && sameDate) i80 = gl.interval_80;
    if (!has(i95) && sameDate) i95 = gl.interval_95;
    return { date: date, pct: pctV, est: est, i80: i80, i95: i95, sameDate: sameDate };
  }
  function rankingBadgeHtml() {
    var rk = (M && M.ranking) || {};
    if (!rk.champion_rank || !rk.n_candidates) return '';
    var sig = rk.significance || {};
    var win = rk.window || {};
    var wShort = win.short_label || win.label || '汇报窗口';
    var wn = has(win.n) ? win.n : rk.n_days;
    var sigTxt = sig.status === 'ok' ? '；DM p=' + fn(sig.dm_p_value, 3) + ' / bootstrap p=' + fn(sig.bootstrap_p_value, 3) : '';
    var txt = '主推 ' + rk.champion + ' 排名 ' + rk.champion_rank + '/' + rk.n_candidates
      + '（' + wShort + (has(wn) ? ' · n=' + wn : '') + '）'
      + (rk.champion_is_best ? ' · 汇报窗口最佳' : (' · 落后最佳 ' + (rk.best || '—') + ' ' + fn(rk.delta_mae_pp, 3) + 'pp'));
    return '<span class="v3-badge v3-eval-badge" title="' + (win.label || '独立汇报窗口（walk-forward，选型期之后）') + sigTxt + '">' + txt + '</span>';
  }
  function modelHealthBadgeHtml() {
    var h = (M && M.model_health) || {};
    if (!h.status) return '';
    var st = h.status === 'review_required' ? 'review' : (h.status === 'watch' ? 'watch' : (h.status === 'healthy' ? 'healthy' : 'unknown'));
    var lbl = h.status === 'review_required' ? '需复核' : (h.status === 'watch' ? '观察' : (h.status === 'healthy' ? '正常' : '数据不足'));
    var cur = h.current || {};
    var rank = cur.champion_rank ? (' · ' + (h.champion || '') + ' ' + cur.champion_rank + '/' + (cur.n_candidates || '—')) : '';
    var tips = (h.triggers || []).map(function (t) { return t.text || ''; }).filter(Boolean).join('；');
    if (!tips) tips = '最近两个完整月与当前汇报窗口未触发复核阈值；自动切换关闭。';
    return '<span class="v3-badge v3-health-badge v3-health-' + st + '" title="' + String(tips + ' ' + (h.recommended_action || '')).replace(/"/g, '&quot;') + '">主推健康：' + lbl + rank + '</span>';
  }
  function modelHealthDetailText() {
    var h = (M && M.model_health) || {};
    if (!h.status) return '';
    var cur = h.current || {};
    var head = '<b>' + (h.status_label || h.status) + '</b>：主推 ' + (h.champion || '—')
      + (cur.champion_rank ? ' 排名 ' + cur.champion_rank + '/' + (cur.n_candidates || '—') : '')
      + (cur.window && cur.window.start ? '（' + cur.window.start + ' → ' + cur.window.end + '，n=' + (cur.window.n_days || '—') + '）' : '') + '；自动切换关闭';
    var tips = (h.triggers || []).map(function (t) { return t.text || ''; }).filter(Boolean);
    return head + (tips.length ? '。触发项：' + tips.join('；') + '。' : '。') + (h.recommended_action ? ' ' + h.recommended_action : '');
  }
  function evalProtocolHtml() {
    var ep = (M && M.evaluation_protocol) || {};
    var rk = (M && M.ranking) || {};
    if (!rk.champion_rank) return '';
    var sig = rk.significance || {};
    var sigHtml = sig.status === 'ok'
      ? ('<li><b>显著性（主推 vs 最佳 ' + (rk.best || '—') + '）</b>：DM 统计量 ' + fn(sig.dm_stat, 2) + '，DM p=' + fn(sig.dm_p_value, 4)
        + '，bootstrap p=' + fn(sig.bootstrap_p_value, 4) + '，95% CI [' + fn((sig.bootstrap_ci95 || [])[0], 3) + ', ' + fn((sig.bootstrap_ci95 || [])[1], 3)
        + ']；n=' + (sig.n || '—') + '，' + (sig.significant_5pct ? '差距在 5% 水平显著' : '差距在 5% 水平不显著') + '。</li>')
      : ('<li><b>显著性</b>：主推即独立汇报窗口内 MAE 最佳候选，无需与自身做差异检验。</li>');
    var rows = (rk.candidates || []).map(function (c) {
      return '<tr' + (c.key === rk.champion ? ' class="hl"' : '') + '><td>' + c.rank + '</td><td class="l">' + c.key + '</td><td>' + fn(c.mae, 3) + '</td><td>' + (c.n || '—') + '</td></tr>';
    }).join('');
    return '<section class="sec eval-protocol" style="margin-top:0">'
      + '<div class="sec-h"><h3>评估口径与候选排名</h3><span class="meta">' + (ep.reporting_label || '独立汇报窗口（walk-forward）') + '</span></div>'
      + '<ul class="bullets">'
      + '<li><b>选型窗口</b>：' + ((ep.selection_window || [])[0] || '—') + ' → ' + ((ep.selection_window || [])[1] || '—') + '；'
      + '<b>汇报窗口</b>：' + ((ep.reporting_window || [])[0] || '—') + ' → ' + ((ep.reporting_window || [])[1] || '—') + '（n=' + ((rk.window || {}).n || '—') + '；选型期之后，两窗口无交集）。</li>'
      + '<li><b>主推排名</b>：' + rk.champion + ' 的汇报窗口 MAE=' + fn(rk.champion_mae, 3) + 'pp，排名 ' + rk.champion_rank + '/' + rk.n_candidates
      + '；窗口内最佳 ' + (rk.best || '—') + '（MAE=' + fn(rk.best_mae, 3) + 'pp，差 ' + fn(rk.delta_mae_pp, 3) + 'pp）。排名仅作披露，不改变已锁定主推。</li>'
      + sigHtml
      + (M && M.model_health && M.model_health.status ? '<li><b>主推健康度</b>：' + modelHealthDetailText() + '</li>' : '')
      + '</ul>'
      + (rows ? '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl"><thead><tr><th>排名</th><th class="l">候选模型</th><th>MAE（pp）</th><th>n</th></tr></thead><tbody>' + rows + '</tbody></table></div></div>' : '')
      + '</section>';
  }

  function viewOverview() {
    var la = latestA;
    var lv = liveVal();
    var gl = GN.live || {};
    var ov = overviewLive();
    var mainPct = ov.pct;
    var mainEst = ov.est;
    var mainDate = ov.date;
    var champMetric = (GN.metrics || {})[KEY2CN_MAP[CHAMP] || 'G4_两段校准'] || MM[CHAMP] || MM.m5;
    var fullM = champMetric;
    var fullMs = M.metrics_window || metricSample(fullM) || GN.sample || {};
    var repM = (M.reporting_metrics && has(M.reporting_metrics.mae)) ? M.reporting_metrics : fullM;
    var g4m = repM;
    var ms = (g4m.window && g4m.window.start) ? g4m.window : (metricSample(g4m) || fullMs);
    var msShort = ms.short_label || ms.label || '汇报窗口';
    var nmain = mainPct;
    var mainKey = championShort();
    var ns = D.nav_status || {};
    var expDate = ns.expected_disclosure_date ? String(ns.expected_disclosure_date).slice(5) : '';
    var statusLine;
    if (ov.sameDate && lv.backfilled) {
      statusLine = '官方净值已回填：实际 ' + pct(lv.actual) + '，' + mainKey + ' 偏差 ' + epp(lv.err) + '。';
    } else if (expDate) {
      statusLine = '官方净值预计 ' + expDate + ' 晚间披露，披露后自动回填。';
    } else {
      statusLine = '官方净值尚未披露，披露后自动回填。';
    }
    var loArr = Array.isArray(ov.i80) ? ov.i80 : null;
    var rangeTxt = loArr ? pct(loArr[0]) + ' ~ ' + pct(loArr[1]) : '—';
    var lo95 = ov.i95;
    var range95 = Array.isArray(lo95) ? pct(lo95[0]) + ' ~ ' + pct(lo95[1]) : '—';

    var recent = validA.slice(-6).reverse().map(function (x) {
      var pv = predOf(x), e = has(pv) && has(x.y) ? pv - x.y : null;
      return '<tr class="clickable js-row" onclick="__go(\'live\',\'' + x.d + '\')"><td class="l">' + x.d.slice(5) + '</td><td class="' + cls(x.y) + '">' + pct(x.y) + '</td><td class="' + cls(pv) + '">' + pct(pv) + '</td><td>' + epp(e) + '</td></tr>';
    }).join('');

    function mrow(label, x, clsName, missing) {
      if (missing) {
        return '<tr class="mut-row"><td class="l">' + label + ' <span class="v3-badge">暂无指标</span></td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td></tr>';
      }
      x = x || {};
      var within = has(x.in1) ? x.in1 : x['within_1pp'];
      return '<tr class="' + (clsName || '') + '"><td class="l">' + label + '</td>'
        + '<td>' + fn(x.mae, 3) + '</td><td>' + fn(x.rmse, 3) + '</td>'
        + '<td>' + (has(x.hit) ? fn(x.hit * 100, 1) + '%' : '—') + '</td>'
        + '<td>' + (has(x.corr) ? fn(x.corr, 3) : '—') + '</td>'
        + '<td>' + (has(within) ? fn(within * 100, 1) + '%' : '—') + '</td>'
        + '<td>' + (has(x.n) ? x.n : '—') + '</td></tr>';
    }
    var mrows = '';
    if (IS_LEGACY) {
      mrows += mrow('M0 零基线', MM.m0z) + mrow('M0 前值', MM.m0p)
        + mrow('M1 合同基准代理', MM.m1) + mrow('M2 持仓穿透', MM.m2)
        + mrow('M3 纯因子', MM.m3) + mrow('M4 因子+信号', MM.m4) + mrow('M5 在线集成', MM.m5);
      [['G3_全持仓核心', 'G3 全持仓核心'], ['G4_两段校准', 'G4 两段校准（主推）'], ['G5_标准化岭', 'G5 标准化岭']].forEach(function (r) {
        var x = (GN.metrics || {})[r[0]];
        if (x) mrows += mrow(r[1], x, r[0] === 'G4_两段校准' ? 'hl' : '');
      });
    } else {
      mrows += mrow('M0 零基线', MM.m0z) + mrow('M0 前值', MM.m0p);
      [['G1_M1合同基准代理', 'M1 合同基准代理'], ['G2_M2前十大穿透', 'M2 持仓穿透'],
       ['M3_纯因子', 'M3 纯因子'], ['M4_因子+信号', 'M4 因子+信号'], ['M5_在线集成', 'M5 在线集成'],
       ['G3_全持仓核心', 'G3 全持仓核心'], ['G4_两段校准', 'G4 两段校准'], ['G5_标准化岭', 'G5 标准化岭'],
       ['G6_在线专家集成', 'G6 在线专家集成']].forEach(function (r) {
        var x = (GN.metrics || {})[r[0]] || {};
        var isMain = r[0] === (KEY2CN_MAP[CHAMP] || '');
        mrows += mrow(r[1] + (isMain ? '（主推）' : ''), x, isMain ? 'hl' : '', !!x.unavailable);
      });
    }

    var alertHtml = (ns.status && ['blocked', 'fetch_error', 'stale_anchor'].indexOf(ns.status) >= 0) ? gateBanner() : '';
    var fundShort = M.fund_short || (FUND.profile && FUND.profile.short_name) || CUR_CODE;
    var mainForChart = has(nmain) ? nmain : 0;
    var g4r = mainRoll20();

    var html = ''
      + alertHtml
      + '<section class="summary">'
      + '  <div class="summary-main">'
      + '    <div class="eyebrow"><span>' + fundShort + '</span><span>·</span><span>' + CUR_CODE + '</span></div>'
      + '    <div class="headline-row">'
      + '      <div class="headline ' + cls(mainPct) + '">' + sg(mainPct, 2) + '%</div>'
      + '      <div class="headline-sub"><b>' + (mainEst != null ? fn(mainEst, 4) : '—') + '</b><span>' + mainKey + ' 估算净值 · ' + mainDate + '</span></div>'
      + '    </div>'
      + '    <p class="summary-desc">' + statusLine + ' 当前主推：' + championLabel() + (IS_LEGACY ? '；G3 / G4 / G5 为对照模型，区间为历史残差 80% / 95% 分位。' : '；其余候选模型（含 M3 / M4 / M5 / G6）仅作对照，区间为历史残差 80% / 95% 分位。') + '</p>'
      + '    <div class="summary-rank" style="margin:6px 0 2px">' + rankingBadgeHtml() + modelHealthBadgeHtml() + '</div>'
      + '    <div class="summary-actions">'
      + '      <a class="btn primary" href="' + hrefFor('live') + '">查看归因</a>'
      + '      <a class="btn" href="' + hrefFor('today') + '">今日实时</a>'
      + '    </div>'
      + '  </div>'
      + '  <div class="summary-side">'
      + '    <div class="kv"><span>官方净值 · ' + String(M.nav_last_date || '').slice(5) + '</span><b class="' + cls(M.nav_last_ret) + '">' + fn(M.nav_last, 4) + ' · ' + pct(M.nav_last_ret) + '</b></div>'
      + '    <div class="kv"><span>' + mainKey + ' 80% 区间</span><b>' + rangeTxt + '</b></div>'
      + '    <div class="kv"><span>' + mainKey + ' 95% 区间</span><b>' + range95 + '</b></div>'
      + '    <div class="kv"><span>' + msShort + ' MAE · n=' + (g4m.n || '—') + '</span><b>' + fn(g4m.mae, 3) + 'pp</b></div>'
      + '    <div class="kv"><span>' + mainKey + ' 20 日滚动 MAE</span><b>' + fn(g4r, 3) + 'pp</b></div>'
      + '  </div>'
      + '</section>'

      + '<div class="g g-main">'
      + '  <figure class="fig">'
      + '    <div class="fig-h"><span class="cap">单位净值与合同基准代理复刻</span><span class="note">默认近一月 · 可拖滑块看全历史</span></div>'
      + '    <div id="c-nav" class="chart h340"></div>'
      + '  </figure>'
      + '  <div class="fig">'
      + '    <div class="fig-h"><span class="cap">近 6 个交易日核对</span><span class="note">' + mainKey + ' 预测 vs 实际 · 点击看归因</span></div>'
      + '    <table class="tbl tbl-fit"><thead><tr><th class="l">日期</th><th>实际</th><th>' + mainKey + ' 预测</th><th>偏差</th></tr></thead><tbody>' + recent + '</tbody></table>'
      + '    <div class="note" style="margin-top:8px">' + msShort + ' ' + (ms.start || '—') + ' → ' + (ms.end || '—') + '（n=' + (ms.n || '—') + '），' + mainKey + ' MAE ' + fn(g4m.mae, 3) + 'pp。</div>'
      + '  </div>'
      + '</div>'

      + '<div class="mt">' + statStrip([
        { k: mainKey + ' · 方向命中', v: has(g4m.hit) ? fn(g4m.hit * 100, 1) + '%' : '—', s: msShort + ' · n=' + (g4m.n || '—') + ' · ' + (has(g4m.hit) ? Math.round(g4m.hit * g4m.n) + ' / ' + g4m.n + ' 日' : '—') },
        { k: mainKey + ' · 预测与实际相关', v: fn(g4m.corr, 3), s: 'RMSE ' + fn(g4m.rmse, 3) + 'pp' },
        { k: mainKey + ' · RMSE', v: fn(g4m.rmse, 3) + '<span style="font-size:12px;font-weight:400;color:var(--ink-3)"> pp</span>', s: 'MAE ' + fn(g4m.mae, 3) + 'pp' },
        { k: '最新已核对偏差', v: epp(prevErr, 2), s: prevA.d + ' · ' + mainKey + ' ' + pct(predOf(prevA)) + ' vs 实际 ' + pct(prevA.y) }
      ]) + '</div>'

      + foldSec(IS_LEGACY ? '模型一览：M0–M5 与 G3–G5' : '模型一览：M0 与全部模型',
        IS_LEGACY ? ('M0–M5 n=' + (MM.m5 && MM.m5.n || MM.m2 && MM.m2.n || '—') + ' · G3–G5 n=' + (GN.sample ? GN.sample.n : '—') + ' · 单位 pp') : ('M0–M5 与 G3–G6 全量验证期 n=' + (fullMs.n || '—') + ' · 单位 pp'),
        '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
        + '<thead><tr><th class="l">模型</th><th>MAE</th><th>RMSE</th><th>方向命中<small style="font-weight:400"> · walk-forward 回放</small></th><th>相关</th><th>≤1pp</th><th>n</th></tr></thead>'
        + '<tbody>' + mrows + '</tbody></table></div>'
        + '<div class="tbl-foot">' + (IS_LEGACY ? 'M0–M5 为 2024-01-02 起全量验证；G3–G5 为同一公共样本（' + (GN.sample ? GN.sample.start + ' → ' + GN.sample.end : '—') + '），两组样本区间不同，不直接横比。高亮为主推 G4。' : '各模型共用全量验证期 ' + (fullMs.start || '—') + ' → ' + (fullMs.end || '—') + '（n=' + (fullMs.n || '—') + '）。M3 / M4 / M5 / G6 均已按统一口径建模；G6 为 challenger，G7 提供区间，不改变主推 ' + mainKey + '。主指标与排名见上方汇报窗口卡。') + '</div></div>', false);

    return { html: html, mount: function () { chartNav(); } };
  }

  function ladderHtml(m) {
    var vals = ORDER.map(function (k) { return m[k]; }).filter(has);
    var mx = Math.max.apply(null, [0.05].concat(vals.map(function (v) { return Math.abs(v); })));
    return ORDER.map(function (k) {
      var v = m[k];
      var w = has(v) ? Math.max(Math.abs(v) / mx * 50, 1.2) : 0;
      var left = (v >= 0) ? 50 : 50 - w;
      var bg = v >= 0 ? 'var(--red)' : 'var(--green)';
      return '<div class="lad ' + (k === 'm5' ? 'focus' : '') + '">'
        + '<span class="tag" style="' + tagStyle(MC[k]) + '">' + MS[k] + '</span>'
        + '<span class="nm">' + MSUB[k] + '</span>'
        + '<span class="tr"><span class="bar" style="left:' + left + '%;width:' + w + '%;background:' + bg + '"></span></span>'
        + '<span class="v ' + cls(v) + '">' + pct(v) + '</span>'
        + '</div>';
    }).join('');
  }

  function chartNav() {
    var dates = S.dates, nav = S.nav, bench = S.bench, ret = S.ret, bret = S.benchRet;
    var benchIdx = dates.indexOf(M.benchmark_change);
    if (benchIdx < 0) { for (var j = 0; j < dates.length; j++) { if (dates[j] >= M.benchmark_change) { benchIdx = j; break; } } }
    chart('c-nav', {
      animationDuration: 600,
      textStyle: { fontFamily: FONT },
      tooltip: Object.assign({
        trigger: 'axis', confine: true,
        formatter: function (p) {
          var i = p[0].dataIndex;
          return '<b>' + dates[i] + '</b><br>单位净值 ' + fn(nav[i], 4) + ' 元　当日 ' + pct(ret[i]) + '<br>合同基准代理复刻 ' + fn(bench[i], 4) + '　当日 ' + pct(bret[i]);
        }
      }, TIPBASE),
      legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
      grid: { left: 8, right: 10, top: 34, bottom: 46, containLabel: true },
      xAxis: axCat(dates),
      yAxis: [
        axVal({ scale: true, axisLabel: { color: C.ink3, fontSize: 11, formatter: function (v) { return v.toFixed(2); } } }),
        { type: 'value', scale: true, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 11, formatter: function (v) { return v.toFixed(2); } }, splitLine: { show: false } }
      ],
      dataZoom: zoomCfg(dates),
      series: [
        {
          name: '单位净值', type: 'line', data: nav, showSymbol: false,
          lineStyle: { width: 2, color: C.navy }, itemStyle: { color: C.navy },
          areaStyle: { color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: 'rgba(30,93,74,.10)' }, { offset: 1, color: 'rgba(30,93,74,0)' }] } },
          markLine: {
            silent: true, symbol: 'none', lineStyle: { color: C.amber, type: 'dashed', width: 1 },
            label: { formatter: '基准变更 ' + M.benchmark_change.slice(5), position: 'insideEndTop', color: C.amber, fontSize: 11 },
            data: [{ xAxis: benchIdx }]
          }
        },
        { name: '合同基准代理复刻', type: 'line', data: bench, yAxisIndex: 1, showSymbol: false, lineStyle: { width: 1.6, color: C.amber, type: 'dashed' }, itemStyle: { color: C.amber } }
      ]
    });
  }

