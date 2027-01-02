  /* ============================================================
     8. 视图：基金档案
     ============================================================ */
  function yearlyReturns() {
    var out = [];
    var years = [];
    S.dates.forEach(function (d) { var y = d.slice(0, 4); if (years.indexOf(y) < 0) years.push(y); });
    years.forEach(function (yr) {
      var lastIdx = -1, prevEnd = -1;
      for (var i = 0; i < S.dates.length; i++) {
        var y = S.dates[i].slice(0, 4);
        if (y === yr) lastIdx = i;
        if (y < yr) prevEnd = i;
      }
      var s = prevEnd < 0 ? 0 : prevEnd;
      out.push({
        y: yr + (prevEnd < 0 ? '*' : ''),
        fund: (S.nav[lastIdx] / S.nav[s] - 1) * 100,
        bench: (S.bench[lastIdx] / S.bench[s] - 1) * 100
      });
    });
    return out;
  }

  function viewFundGeneric() {
    var P0 = FUND.profile || {};
    var mgr = P0.manager || {};
    var fees = P0.fees || {};
    var bm = P0.benchmark || {};
    var qs = FUND.quarters || [];
    var lastQ = qs.length ? qs[qs.length - 1] : null;
    var snaps = FUND.holdings_snapshots || [];
    var anomalies = FUND.anomalies || [];
    function fact(x) {
      return '<div class="fact ' + (x[3] || '') + '"><div class="k">' + x[0] + '</div><div class="v">' + x[1] + (x[2] ? '<small>' + x[2] + '</small>' : '') + '</div></div>';
    }
    var factsMain = [
      ['基金全称', P0.fund_name || '—', (P0.short_name || '') + ' · ' + (P0.fund_type || ''), 'w2'],
      ['成立 / 规模', (P0.inception_date || '—') + ' · 最新规模 ' + (P0.net_assets || '—'), '基金经理 ' + (mgr.name || '—') + '（' + (mgr.since || '—') + ' 至今）', ''],
      ['管理人 / 托管人', (P0.manager_company || '—') + ' / ' + (P0.custodian || '—'), '基金类型：' + (P0.fund_type || '—'), 'w2'],
      ['费率', '管理 ' + (fees.management_fee_A || '—') + ' · 托管 ' + (fees.custodian_fee || '—'), '合计约 ' + fn((fees.fee_annual || 0) * 100, 2) + '%/年（A 类口径）', ''],
      ['业绩比较基准', bm.formula || '—', bm.source || '', 'w2']
    ].map(fact).join('');
    var scRows = (P0.share_classes || []).map(function (s) {
      return '<tr><td class="l">' + (s.class || '') + '</td><td>' + (s.code || '') + '</td><td>' + (s.currency || '') + '</td><td>' + (s.is_primary ? '主份额' : '') + '</td></tr>';
    }).join('');
    var factsMore = [
      ['份额类别', scRows || '—', '', 'w2'],
      ['最新规模与份额', (P0.net_assets || '—') + ' · ' + (P0.shares_scale || '—'), '截至 ' + (P0.as_of || '—'), 'w2'],
      ['最新季报', lastQ ? lastQ.q + '（报告期末 ' + lastQ.report_date + '，公告 ' + lastQ.pub_date + '）' : '—', lastQ ? '股票仓位 ' + fn(lastQ.equity, 2) + '% · 前十大占比 ' + fn(lastQ.top10, 2) + '%' : '', ''],
      ['数据截止', String(M.snapshot || '').slice(0, 10), '官方净值 ' + M.nav_last_date + ' · 季报 ' + (lastQ ? lastQ.q : '—'), ''],
      ['基金经理', (mgr.name || '—') + ' · ' + (mgr.company || mgr.manager_company || '—'), '任职起始 ' + (mgr.since || '—'), 'w2']
    ].map(fact).join('');

    var qrows = qs.slice().reverse().map(function (q) {
      return '<tr class="' + (lastQ && q.q === lastQ.q ? 'hl' : '') + '"><td class="l">' + q.q + '</td><td>' + q.report_date + '</td><td>' + q.pub_date + '</td><td>' + fn(q.nav, 4) + '</td><td>' + fn(q.assets, 2) + '</td><td>' + fn(q.equity, 1) + '</td><td>' + fn(q.top10, 1) + '</td></tr>';
    }).join('');
    var tl = (FUND.events || []).map(function (e) {
      var k = '';
      if (e.event_type === '政策' || e.event_type === '合同') k = ' k-政策';
      if (e.event_type === '披露' || e.event_type === '季报') k = ' k-披露';
      return '<li class="' + k + '"><span class="d">' + e.date + '</span><div class="h">' + e.title + '<span>' + (e.event_type || '事件') + '</span></div><div class="b">' + (e.detail || '') + '</div></li>';
    }).join('');
    var srcRaw = P0.sources || [];
    var src = srcRaw.map(function (s, i) {
      if (typeof s === 'string') return '<div><span class="ty">来源 ' + (i + 1) + '</span><a href="' + s + '" target="_blank" rel="noopener">' + s + '</a></div>';
      return '<div><span class="ty">' + (s.type || '来源') + '</span><a href="' + (s.url || '#') + '" target="_blank" rel="noopener">' + (s.url || '') + '</a></div>';
    }).join('');

    var allocAssets = ((FUND.alloc || {}).assets) || [];
    var acolors = [C.navy, aChartColor(1, '#226B5A'), aChartColor(3, '#3F8797'), C.slate, aCssVar('--line', '#DCE2DC')];
    var abar = allocAssets.map(function (a, i) {
      return '<span style="width:' + a.v + '%;background:' + acolors[i % acolors.length] + (i >= 3 ? ';color:var(--on-chart-light,#17231D)' : '') + '">' + (a.v >= 12 ? a.v + '%' : '') + '</span>';
    }).join('');
    var alist = allocAssets.map(function (a, i) {
      return '<div><i style="background:' + acolors[i % acolors.length] + '"></i>' + a.name + '<b>' + fn(a.v, 2) + '%</b></div>';
    }).join('');

    var hrows = snaps.slice().reverse().map(function (s) {
      return '<tr class="' + (s.flag ? (s.flag.indexOf('疑似') >= 0 ? 'warnrow' : '') : '') + '"><td class="l">' + s.date + '</td><td>' + s.n + '</td><td>' + fn(s.weight, 2) + '%</td><td>' + (s.pub_date || '—') + '</td><td class="l t sm">' + (s.flag || '正常') + '</td></tr>';
    }).join('');
    var anomaliesHtml = anomalies.length ? '<div class="tbl-wrap mt"><table class="tbl"><thead><tr><th class="l">日期</th><th>类型</th><th class="l">说明</th></tr></thead><tbody>'
      + anomalies.map(function (a) { return '<tr><td class="l">' + a.date + '</td><td>' + (a.type === 'proxy' ? '代理行情' : (a.type === 'holdings_parse' ? '解析异常' : '覆盖核验')) + '</td><td class="l t sm">' + a.note + '</td></tr>'; }).join('')
      + '</tbody></table></div>' : '';

    var html = ''
      + '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>基金概况与合同要点</h3><span class="meta">' + (P0.as_of || '') + ' · 基金合同 / 定期报告 / 公开资料</span></div>'
      + '  <div class="facts">' + factsMain + '</div>'
      + foldSec('份额类别与其余要点', '份额代码 · 最新规模 · 最新季报 · 数据截止', '<div class="facts">' + factsMore + '</div>', false)
      + '</section>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>业绩、规模与仓位</h3><span class="meta">季度数据来自定期报告；年度收益由日度净值 / 合同基准代理复刻计算</span></div>'
      + '  <div class="g g-2">'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">股票仓位（%）与期末净资产（亿元）</span><span class="note">' + (qs.length ? qs[0].q + ' → ' + qs[qs.length - 1].q : '—') + ' · 规模历史仅最新期披露</span></div><div id="c-assets" class="chart h240"></div></figure>'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">分年度收益：基金 vs 合同基准代理复刻</span><span class="note">单位 % · 首个年度按实际有净值日起算</span></div><div id="c-yearly" class="chart h240"></div></figure>'
      + '  </div>'
      + '  <div class="fig mt"><div class="fig-h"><span class="cap">最新季报资产结构（占基金净值估算）</span><span class="note">' + (lastQ ? lastQ.q + ' · 股票仓位 ' + fn(lastQ.equity, 2) + '%' : '—') + '</span></div>'
      + '    <div class="astack" style="margin-top:8px">' + (abar || '<div class="v3-empty">暂无资产结构数据</div>') + '</div><div class="alist">' + alist + '</div></div>'
      + '</section>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>' + (lastQ ? lastQ.q : '最新') + ' 组合结构</h3><span class="meta">占基金净值比例 % · 季报前十大 + 国别分布</span></div>'
      + '  <div class="g g-3">'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">地区分布</span></div><div id="c-region" class="chart h240"></div></figure>'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">行业分布</span></div><div id="c-ind" class="chart h240"></div></figure>'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">前十大持仓</span></div><div id="c-top10" class="chart h240"></div></figure>'
      + '  </div>'
      + '</section>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>季度报告与大事记</h3><span class="meta">' + qs.length + ' 个季度 · ' + (FUND.events || []).length + ' 条事件</span></div>'
      + foldSec('季度报告关键数据', '期末净值 · 净资产 · 股票仓位 · 前十大占比', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
        + '<thead><tr><th>季度</th><th>报告期末</th><th>公告日</th><th>期末净值</th><th>净资产（亿元）</th><th>股票仓位 %</th><th>前十大占比 %</th></tr></thead>'
        + '<tbody>' + qrows + '</tbody></table></div>'
        + '<div class="tbl-foot">净资产仅最新季报披露，其余期留空，不补造历史规模。</div></div>', false)
      + foldSec('大事记', '来自定期报告与公告', '<ul class="tl">' + tl + '</ul>', false)
      + '</section>'

      + '<section class="sec">'
      + foldSec('全持仓 ' + snaps.length + ' 期快照与数据质量', '中报 / 年报全持仓 · 2023-12-31 起', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl"><thead><tr><th>报告期</th><th>持仓只数</th><th>权重合计</th><th>公告日</th><th class="l">数据质量</th></tr></thead><tbody>'
        + (hrows || '<tr><td colspan="5" class="l t">暂无全持仓快照</td></tr>') + '</tbody></table></div>'
        + '<div class="tbl-foot">权重合计按季报/中报/年报披露的股票持仓占净值计算；「解析异常」为 PDF 文本抽取疑似漏行，已在下方单列，不参与伪造补全。</div></div>'
        + anomaliesHtml, false)
      + '</section>'

      + foldSec('份额类别与费率', '基金合同 / 产品资料概要', '<div class="g g-2">'
        + '<div class="fig"><div class="fig-h"><span class="cap">份额类别</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">类别</th><th>代码</th><th>币种</th><th class="l">说明</th></tr></thead><tbody>' + (scRows || '<tr><td colspan="4" class="l t">暂无</td></tr>') + '</tbody></table></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">费率与基准</span></div><div class="tbl-scroll"><table class="tbl"><tbody>'
        + '<tr><td class="l">管理费</td><td class="l t">' + (fees.management_fee_A || '—') + '</td></tr>'
        + '<tr><td class="l">托管费</td><td class="l t">' + (fees.custodian_fee || '—') + '</td></tr>'
        + '<tr><td class="l">合计（回测口径）</td><td class="l t">' + fn((fees.fee_annual || 0) * 100, 2) + '%/年</td></tr>'
        + '<tr><td class="l">业绩比较基准</td><td class="l t">' + (bm.formula || '—') + '</td></tr>'
        + '</tbody></table></div></div>'
        + '</div><div class="note" style="margin-top:8px">' + (fees.fee_note || '回测按管理费 + 托管费合计年费率、自然日 / 365 逐日扣减，未计申赎费。') + '</div>', false)
      + foldSec('资料来源', '行情、净值、公告与指数来源', '<div class="src-list">' + (src || '<div class="note">暂无来源记录</div>') + '</div>'
        + '<div class="note" style="margin-top:10px">净值与公告：东方财富 / 基金管理人披露；行情：新浪、腾讯等公开行情源；汇率：国家外汇管理局人民币汇率中间价。</div>', false);

    return {
      html: html,
      mount: function () {
        if (qs.length) {
          chart('c-assets', {
            animation: false, textStyle: { fontFamily: FONT },
            tooltip: Object.assign({ trigger: 'axis', confine: true }, TIPBASE),
            legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
            grid: { left: 4, right: 10, top: 32, bottom: 4, containLabel: true },
            xAxis: { type: 'category', data: qs.map(function (q) { return q.q; }), axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 10.5, hideOverlap: true } },
            yAxis: [{ type: 'value', axisLabel: { color: C.ink3, fontSize: 11, formatter: '{value}%' }, splitLine: { lineStyle: { color: C.grid, type: 'dashed' } } },
                    { type: 'value', axisLabel: { color: C.ink3, fontSize: 12 }, splitLine: { show: false } }],
            series: [
              { name: '股票仓位 %', type: 'line', data: qs.map(function (q) { return q.equity; }), showSymbol: false, lineStyle: { color: C.teal, width: 1.8 }, itemStyle: { color: C.teal } },
              { name: '净资产（亿元）', type: 'bar', yAxisIndex: 1, data: qs.map(function (q) { return q.assets; }), itemStyle: { color: C.navy }, barMaxWidth: 16 }
            ]
          });
        }
        var yr = yearlyReturns();
        chart('c-yearly', {
          animation: false, textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'axis', confine: true, valueFormatter: function (v) { return has(v) ? Number(v).toFixed(1) + '%' : '—'; } }, TIPBASE),
          legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
          grid: { left: 4, right: 10, top: 32, bottom: 4, containLabel: true },
          xAxis: { type: 'category', data: yr.map(function (x) { return x.y; }), axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 12 } },
          yAxis: axVal({ axisLabel: { color: C.ink3, fontSize: 11, formatter: '{value}%' } }),
          series: [
            { name: '基金净值', type: 'bar', data: yr.map(function (x) { return x.fund; }), itemStyle: { color: C.navy }, barMaxWidth: 20 },
            { name: '合同基准代理复刻', type: 'bar', data: yr.map(function (x) { return x.bench; }), itemStyle: { color: C.slate }, barMaxWidth: 20 }
          ]
        });
        var rg = (((FUND.alloc || {}).region) || []).slice().sort(function (a, b) { return a.v - b.v; });
        if (rg.length) {
          chart('c-region', {
            animation: false, textStyle: { fontFamily: FONT },
            tooltip: Object.assign({ trigger: 'item', confine: true, formatter: function (p) { return p.name + '：占净值 ' + Number(p.value).toFixed(2) + '%'; } }, TIPBASE),
            grid: { left: 4, right: 44, top: 8, bottom: 6, containLabel: true },
            xAxis: axVal({ splitLine: { show: false }, axisLabel: { show: false } }),
            yAxis: { type: 'category', data: rg.map(function (x) { return x.name; }), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 11.5 } },
            series: [{ type: 'bar', data: rg.map(function (x) { return x.v; }), itemStyle: { color: C.teal }, barMaxWidth: 16, label: { show: true, position: 'right', fontSize: 11, color: C.ink2, formatter: function (p) { return Number(p.value).toFixed(2) + '%'; } } }]
          });
        } else { var er = document.getElementById('c-region'); if (er) { er.className = 'v3-empty'; er.textContent = '暂无地区分布数据'; } }
        var ind = (((FUND.alloc || {}).industry) || []).slice().sort(function (a, b) { return a.v - b.v; });
        if (ind.length) {
          chart('c-ind', {
            animation: false, textStyle: { fontFamily: FONT },
            tooltip: Object.assign({ trigger: 'item', confine: true, formatter: function (p) { return p.name + '：占净值 ' + Number(p.value).toFixed(2) + '%'; } }, TIPBASE),
            grid: { left: 4, right: 44, top: 8, bottom: 6, containLabel: true },
            xAxis: axVal({ splitLine: { show: false }, axisLabel: { show: false } }),
            yAxis: { type: 'category', data: ind.map(function (x) { return x.name; }), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 11 } },
            series: [{ type: 'bar', data: ind.map(function (x) { return x.v; }), itemStyle: { color: C.indigo }, barMaxWidth: 13, label: { show: true, position: 'right', fontSize: 10.5, color: C.ink2, formatter: function (p) { return Number(p.value).toFixed(2) + '%'; } } }]
          });
        } else { var ei = document.getElementById('c-ind'); if (ei) { ei.className = 'v3-empty'; ei.textContent = '暂无行业分布：定期报告未披露行业明细，仅展示国别分布与季报前十大'; } }
        var t10 = (FUND.top10_q3 || []).slice().sort(function (a, b) { return a.w - b.w; });
        if (t10.length) {
          chart('c-top10', {
            animation: false, textStyle: { fontFamily: FONT },
            tooltip: Object.assign({ trigger: 'item', confine: true, formatter: function (p) { var d = t10[p.dataIndex]; return d.name + '（' + d.code + ' · ' + d.market + '）占净值 ' + Number(p.value).toFixed(2) + '%'; } }, TIPBASE),
            grid: { left: 4, right: 46, top: 8, bottom: 6, containLabel: true },
            xAxis: axVal({ splitLine: { show: false }, axisLabel: { show: false } }),
            yAxis: { type: 'category', data: t10.map(function (x) { return x.name; }), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 11, formatter: function (v, i) { var d = t10[i]; return d.name + ' ' + d.code; } } },
            series: [{ type: 'bar', data: t10.map(function (x) { return x.w; }), itemStyle: { color: C.navy }, barMaxWidth: 12, label: { show: true, position: 'right', fontSize: 10.5, color: C.ink2, formatter: function (p) { return Number(p.value).toFixed(2) + '%'; } } }]
          });
        } else { var et = document.getElementById('c-top10'); if (et) { et.className = 'v3-empty'; et.textContent = '暂无前十大持仓'; } }
      }
    };
  }

  function viewFund() {
    if (!IS_LEGACY) return viewFundGeneric();
    var P0 = FUND.profile;
    function fact(x) {
      return '<div class="fact ' + (x[3] || '') + '"><div class="k">' + x[0] + '</div><div class="v">' + x[1] + (x[2] ? '<small>' + x[2] + '</small>' : '') + '</div></div>';
    }
    var factsMain = [
      ['基金全称', P0.fund_name, P0.short_name + ' · 混合型 QDII', 'w2'],
      ['成立 / 规模', P0.inception_date + ' · 成立 ' + P0.inception_shares_yi + ' 亿份', '基金经理 ' + P0.manager.name + '（' + P0.manager.since + ' 至今）', ''],
      ['管理人 / 托管人', P0.manager_company + ' / ' + P0.custodian, '境外托管人 The Northern Trust Company', 'w2'],
      ['费率', '管理 1.20% + 托管 0.20% / 年', 'A 类合计 1.40%/年；C 类另计销售服务费 0.40%/年', ''],
      ['业绩基准（2026-06-01 起）', 'MSCI ACWI 30% + 中证港股通综合(人民币) 25% + 中证 800 30% + 中债-总全价 15%', '', 'w2']
    ].map(fact).join('');
    var factsMore = [
      ['份额类别', 'A 类：012920（人民币）· 012921（美元现汇）<small>C 类：012922（人民币）· 012923（美元现汇）</small>', '', 'w2'],
      ['境外托管人', 'The Northern Trust Company（美国北美信托银行）', '境外投资顾问：无', ''],
      ['旧业绩基准（2026-06-01 前）', '中证 800 65% + 标普全球 1200 20% + 中债总指数 15%', '', 'w2'],
      ['投资约束（合同 §12）', '权益资产 60–95% · 现金 ≥5%', '境外 / 境内资产各 ≥20% · 总资产 ≤ 净资产 140% · 单一境内证券 ≤ 净值 10%', ''],
      ['估值规则（合同 §14）', '上市股票 / 存托凭证按估值日收盘价；汇率用人民银行中间价', 'T 日净值于下一工作日复核公布，保留 4 位小数；差错 0.25% 报备、0.5% 公告', 'w2'],
      ['2026Q3 规模', '96.44 亿元（A 40.19 + C 56.25）', '总份额 26.06 亿份 · 期末 A 类净值 3.7460 · 前十大占比 45.02%', 'w2'],
      ['数据截止', M.snapshot.slice(0, 10), '官方净值 ' + M.nav_last_date + ' · 季报 2026Q3（公告 2026-10-27）', '']
    ].map(fact).join('');

    var qrows = FUND.quarters.slice().reverse().map(function (q) {
      return '<tr class="' + (q.q === '2026Q3' ? 'hl' : '') + '"><td class="l">' + q.q + '</td><td>' + q.report_date + '</td><td>' + q.pub_date + '</td><td>' + fn(q.nav, 4) + '</td><td>' + fn(q.assets, 2) + '</td><td>' + fn(q.equity, 1) + '</td><td>' + fn(q.top10, 1) + '</td></tr>';
    }).join('');

    var tl = FUND.events.map(function (e) {
      var k = '';
      if (e.event_type === '政策' || e.event_type === '合同') k = ' k-政策';
      if (e.event_type === '披露' || e.event_type === '季报') k = ' k-披露';
      return '<li class="' + k + '"><span class="d">' + e.date + '</span><div class="h">' + e.title + '<span>' + (e.event_type || '事件') + '</span></div><div class="b">' + (e.detail || '') + '</div></li>';
    }).join('');

    var src = (P0.sources || []).map(function (s) {
      return '<div><span class="ty">' + s.type + '</span><a href="' + s.url + '" target="_blank" rel="noopener">' + s.url + '</a></div>';
    }).join('');

    var allocAssets = FUND.alloc.assets;
    var acolors = [C.navy, aChartColor(1, '#226B5A'), aChartColor(3, '#3F8797'), C.slate, aCssVar('--line', '#DCE2DC')];
    var abar = allocAssets.map(function (a, i) {
      return '<span style="width:' + a.v + '%;background:' + acolors[i] + (i >= 3 ? ';color:var(--on-chart-light,#17231D)' : '') + '">' + (a.v >= 12 ? a.v + '%' : '') + '</span>';
    }).join('');
    var alist = allocAssets.map(function (a, i) {
      return '<div><i style="background:' + acolors[i] + '"></i>' + a.name + '<b>' + fn(a.v, 2) + '%</b></div>';
    }).join('');

    var html = ''
      + '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>基金概况与合同要点</h3><span class="meta">基金合同 2026-12-29 公告版 · 2026Q3 报告 · 2025 年报</span></div>'
      + '  <div class="facts">' + factsMain + '</div>'
      + foldSec('份额类别与其余合同要点', '份额代码 · 旧基准 · 投资约束 · 估值规则 · 数据截止', '<div class="facts">' + factsMore + '</div>', false)
      + '</section>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>业绩、规模与仓位</h3><span class="meta">季度数据来自定期报告；年度收益由日度净值 / 合同基准代理复刻计算</span></div>'
      + '  <div class="g g-2">'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">期末净资产（亿元）与股票仓位（%）</span><span class="note">2022Q1 → 2026Q3</span></div><div id="c-assets" class="chart h240"></div></figure>'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">分年度收益：基金 vs 合同基准代理复刻</span><span class="note">单位 % · 2022* 自 04-01 起算</span></div><div id="c-yearly" class="chart h240"></div></figure>'
      + '  </div>'
      + '  <div class="fig mt"><div class="fig-h"><span class="cap">2026Q3 资产结构（占基金总资产）</span><span class="note">来自 2026Q3 报告</span></div>'
      + '    <div class="astack" style="margin-top:8px">' + abar + '</div><div class="alist">' + alist + '</div></div>'
      + '</section>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>2026Q3 组合结构</h3><span class="meta">占基金净值比例 % · 持仓快照 2026-09-30</span></div>'
      + '  <div class="g g-3">'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">地区分布</span></div><div id="c-region" class="chart h240"></div></figure>'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">行业分布</span></div><div id="c-ind" class="chart h240"></div></figure>'
      + '    <figure class="fig"><div class="fig-h"><span class="cap">前十大持仓</span></div><div id="c-top10" class="chart h240"></div></figure>'
      + '  </div>'
      + '</section>'

      + '<section class="sec">'
      + '  <div class="sec-h"><h3>季度报告与大事记</h3><span class="meta">' + FUND.quarters.length + ' 个季度 · ' + FUND.events.length + ' 条事件</span></div>'
      + foldSec('季度报告关键数据', '期末净值 · 净资产 · 股票仓位 · 前十大占比', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl">'
        + '<thead><tr><th>季度</th><th>报告期末</th><th>公告日</th><th>期末净值</th><th>净资产（亿元）</th><th>股票仓位 %</th><th>前十大占比 %</th></tr></thead>'
        + '<tbody>' + qrows + '</tbody></table></div>'
        + '<div class="tbl-foot">2026Q3 以报告正文为准：股票 + 存托凭证合计 88.32% 净值，前十大 45.02%（含港股 03308 0.22%）。</div></div>', false)
      + foldSec('大事记', '来自定期报告与公告', '<ul class="tl">' + tl + '</ul>', false)
      + '</section>'

      + holdingsBlock()
      + feeBlock()
      + foldSec('资料来源', '行情、净值、公告与指数来源', '<div class="src-list">' + src + '</div>'
        + '<div class="note" style="margin-top:10px">行情数据：东方财富（基金净值、阶段持仓、公告）、新浪（指数与个股日线）、中债（中债-新综合财富指数，作为合同基准「中债-总全价(总值)」的代理）、国家外汇管理局（人民币汇率中间价）。</div>', false);
    return {
      html: html,
      mount: function () {
        var qs = FUND.quarters;
        chart('c-assets', {
          animation: false, textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'axis', confine: true }, TIPBASE),
          legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
          grid: { left: 4, right: 10, top: 32, bottom: 4, containLabel: true },
          xAxis: { type: 'category', data: qs.map(function (q) { return q.q; }), axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 10.5, interval: 3, hideOverlap: true } },
          yAxis: [
            axVal({}),
            { type: 'value', min: 0, max: 100, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 12 }, splitLine: { show: false } }
          ],
          series: [
            { name: '净资产（亿元）', type: 'bar', data: qs.map(function (q) { return q.assets; }), itemStyle: { color: C.navy }, barMaxWidth: 16 },
            { name: '股票仓位 %', type: 'line', yAxisIndex: 1, data: qs.map(function (q) { return q.equity; }), showSymbol: false, lineStyle: { color: C.teal, width: 1.8 }, itemStyle: { color: C.teal } }
          ]
        });

        var yr = yearlyReturns();
        chart('c-yearly', {
          animation: false, textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'axis', confine: true, valueFormatter: function (v) { return has(v) ? Number(v).toFixed(1) + '%' : '—'; } }, TIPBASE),
          legend: Object.assign({ top: 0, left: 0, right: 0 }, LEGBASE),
          grid: { left: 4, right: 10, top: 32, bottom: 4, containLabel: true },
          xAxis: { type: 'category', data: yr.map(function (x) { return x.y; }), axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false }, axisLabel: { color: C.ink3, fontSize: 12 } },
          yAxis: axVal({ axisLabel: { color: C.ink3, fontSize: 11, formatter: '{value}%' } }),
          series: [
            { name: '基金净值', type: 'bar', data: yr.map(function (x) { return x.fund; }), itemStyle: { color: C.navy }, barMaxWidth: 20 },
            { name: '合同基准代理复刻', type: 'bar', data: yr.map(function (x) { return x.bench; }), itemStyle: { color: C.slate }, barMaxWidth: 20 }
          ]
        });

        // 地区
        var rg = FUND.alloc.region.slice().sort(function (a, b) { return a.v - b.v; });
        chart('c-region', {
          animation: false, textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'item', confine: true, formatter: function (p) { return p.name + '：占净值 ' + Number(p.value).toFixed(2) + '%'; } }, TIPBASE),
          grid: { left: 4, right: 44, top: 8, bottom: 6, containLabel: true },
          xAxis: axVal({ splitLine: { show: false }, axisLabel: { show: false } }),
          yAxis: { type: 'category', data: rg.map(function (x) { return x.name; }), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 11.5 } },
          series: [{ type: 'bar', data: rg.map(function (x) { return x.v; }), itemStyle: { color: C.teal }, barMaxWidth: 16, label: { show: true, position: 'right', fontSize: 11, color: C.ink2, formatter: function (p) { return Number(p.value).toFixed(2) + '%'; } } }]
        });

        // 行业
        var ind = FUND.alloc.industry.slice().sort(function (a, b) { return a.v - b.v; });
        chart('c-ind', {
          animation: false, textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'item', confine: true, formatter: function (p) { return p.name + '：占净值 ' + Number(p.value).toFixed(2) + '%'; } }, TIPBASE),
          grid: { left: 4, right: 44, top: 8, bottom: 6, containLabel: true },
          xAxis: axVal({ splitLine: { show: false }, axisLabel: { show: false } }),
          yAxis: { type: 'category', data: ind.map(function (x) { return x.name; }), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 11 } },
          series: [{ type: 'bar', data: ind.map(function (x) { return x.v; }), itemStyle: { color: C.indigo }, barMaxWidth: 13, label: { show: true, position: 'right', fontSize: 10.5, color: C.ink2, formatter: function (p) { return Number(p.value).toFixed(2) + '%'; } } }]
        });

        // 前十大
        var t10 = FUND.top10_q3.slice().sort(function (a, b) { return a.w - b.w; });
        chart('c-top10', {
          animation: false, textStyle: { fontFamily: FONT },
          tooltip: Object.assign({ trigger: 'item', confine: true, formatter: function (p) { var d = t10[p.dataIndex]; return d.name + '（' + d.code + ' · ' + d.market + '）占净值 ' + Number(p.value).toFixed(2) + '%'; } }, TIPBASE),
          grid: { left: 4, right: 46, top: 8, bottom: 6, containLabel: true },
          xAxis: axVal({ splitLine: { show: false }, axisLabel: { show: false } }),
          yAxis: { type: 'category', data: t10.map(function (x) { return x.name; }), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: C.ink2, fontSize: 11, formatter: function (v, i) { var d = t10[i]; return d.name + ' ' + d.code; } } },
          series: [{ type: 'bar', data: t10.map(function (x) { return x.w; }), itemStyle: { color: C.navy }, barMaxWidth: 12, label: { show: true, position: 'right', fontSize: 10.5, color: C.ink2, formatter: function (p) { return Number(p.value).toFixed(2) + '%'; } } }]
        });
      }
    };
  }

