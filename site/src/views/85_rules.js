  /* ============================================================
     9. 视图：规则说明
     ============================================================ */
  function viewRulesGeneric() {
    var R = D.rules || {};
    var mp = R.model_profile || {};
    var chM = ((GN.metrics || {})[KEY2CN_MAP[CHAMP] || 'G4_两段校准'] || (GN.metrics || {})['G5_标准化岭'] || {});
    var msR = metricSample(chM) || GN.sample || {};
    var factors = R.factors || [];
    var FD = { SMH: ['VanEck 半导体 ETF', '美股行业 ETF 行情', '半导体 / 算力链暴露（基金重仓方向）'], QQQ: ['纳斯达克 100 ETF', '美股指数行情', '美股科技成长风格'], EEM: ['iShares 新兴市场 ETF', '美股 ETF 行情', '新兴市场股票总体暴露'], SPY: ['标普 500 ETF', '美股指数行情', '美股大盘风格'], CN: ['中证/沪深 300 等 A 股宽基', 'A 股指数行情', '境内股票仓位'], HSI: ['恒生指数', '港股指数行情', '港股大盘暴露'], HSTECH: ['恒生科技指数', '港股指数行情', '港股科技成长'], NDX: ['纳斯达克 100', '美股指数行情', '美股科技成长'], SOX: ['费城半导体指数', '美股指数行情', '半导体链暴露'] };
    var factorRows = factors.map(function (k) {
      var d = FD[k] || [k, '公开市场行情', '模型因子（详见模型档案）'];
      return '<tr><td class="l t">' + d[0] + '</td><td class="l"><code class="inline">' + k + '</code></td><td class="l t">' + d[1] + '</td><td class="l t">' + d[2] + '</td></tr>';
    }).join('');
    var rtq = (D.rt && D.rt.today_live) || {};
    var byM = rtq.by_market || {};
    var mrows = Object.keys(byM).map(function (k) {
      var m = byM[k] || {};
      return '<tr><td class="l">' + k + '</td><td>' + fn(m.weight_pct, 2) + '%</td><td>' + (m.is_active ? '交易中' : '休市（贡献记 0）') + '</td><td>' + fn(m.day_pct, 3) + '%</td><td>' + fn(m.core_contrib_pct, 3) + '%</td></tr>';
    }).join('') || '<tr><td colspan="5" class="l t">暂无实时快照</td></tr>';

    var fr = M.freshness || {};
    var domRows = (fr.domains || []).map(function (d) {
      return '<tr><td class="l">' + d.market + '</td><td>' + (d.status || '—') + '</td><td>' + fn(d.proxy_only_weight_pct, 2) + '%</td><td>' + fn(d.missing_weight_pct, 2) + '%</td><td class="l t sm">' + (d.note || '') + '</td></tr>';
    }).join('');
    var srcRows = (fr.sources || []).map(function (s) {
      return '<tr><td class="l">' + s.key + '</td><td>' + (s.date || '—') + '</td><td>' + (s.status || '—') + (has(s.lag_trading_days) ? ' · 滞后 ' + s.lag_trading_days + ' 交易日' : '') + '</td><td class="l t sm">' + (s.note || '') + '</td></tr>';
    }).join('');
    var discRows = (D.disclosure || []).slice().reverse().slice(0, 10).map(function (e) {
      return '<tr><td class="l t sm">' + (e.event_id || '') + '</td><td>' + (e.event_type || '') + '</td><td>' + (e.report_date || '') + '</td><td>' + (e.pub_date || '') + '</td><td><b>' + (e.effective_date || '') + '</b></td><td class="l t sm">' + (e.note || '') + '</td></tr>';
    }).join('');

    var flow = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>每日流水线</h3><span class="meta">所有步骤可由脚本重复执行</span></div>'
      + '  <div class="flow">'
      + '    <div class="flow-row"><span class="flow-tag">输入</span><span class="node">' + factors.length + ' 个因子（' + factors.join(' · ') + '）</span><span class="node">官方净值（T 日）</span><span class="node">定期报告持仓</span><span class="node">汇率中间价</span></div>'
      + '    <div class="flow-arrow">↓</div>'
      + '    <div class="flow-row"><div class="node"><b>M1</b>合同基准代理复刻</div><div class="node"><b>M2</b>前十大穿透 + 残差</div><div class="node"><b>M3</b>纯因子</div><div class="node"><b>M4</b>因子+信号</div><div class="node"><b>M5</b>在线集成</div></div>'
      + '    <div class="flow-arrow">↓</div>'
      + '    <div class="flow-row"><div class="node"><b>G3</b>全持仓核心（快照 + 漂移 + 扣费）</div><div class="node" style="border-color:var(--green)"><b>' + championShort() + '</b>当前主推（W=' + (mp.W || mp.window || 20) + '、LAG=' + (mp.LAG || mp.lag || 2) + '）</div>'
      + (CHAMP === 'G4' ? '<div class="node"><b>G4</b>两段式滚动校准</div>' : (R.g4_role === 'reference' ? '<div class="node"><b>G4</b>两段式滚动校准 · reference（增益未确立）</div>' : '<div class="node"><b>G4</b>两段式滚动校准 · 对照</div>'))
      + '<div class="node"><b>G5</b>标准化岭</div><div class="node"><b>G6</b>在线专家集成 · challenger</div><div class="node"><b>G7</b>conformal 80% / 95% 区间</div></div>'
      + '    <div class="flow-loop">官方净值披露 → 偏差 e = 预测 − 实际 → 回写台账 / 复核记忆；冻结参数在 lockbox 期内不改 ↺</div>'
      + '  </div>'
      + '</section>'
      + foldSec('主推模型与关键公式', '依据当前基金已建模模块展示', '<div class="g g-2">'
        + '<div class="fig"><div class="fig-h"><span class="cap">M1 合同基准代理复刻</span><span class="note">按合同基准权重 + 扣费</span></div><div class="formula">ŷ<sup>M1</sup> = Σ w<sub>k</sub> · r<sub>k,CNY</sub> − 费率 × 间隔自然日 / 365<small>基准与权重：' + ((R.benchmark || {}).formula || (FUND.profile && FUND.profile.benchmark && FUND.profile.benchmark.formula) || '—') + '。代理指数按公开行情复刻，非官方净值。</small></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">M2 持仓穿透</span><span class="note">定期报告快照 T，公告后生效</span></div><div class="formula">w<sub>i,t</sub> = w<sub>i,T</sub> × rel<sub>i,t−1</sub> ⁄ (NAV<sub>t−1</sub> / NAV<sub>T</sub>)<br>残差 = 股票仓位 − Σ w<sub>i,t</sub><small>rel 为前复权股价 × 汇率相对报告日的累计涨幅；前十大或全持仓权重按披露值使用，缺失本地行情的持仓使用代理并单列代理权重。</small></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">G4 两段式滚动校准</span><span class="note">W=' + (mp.W || mp.window || 20) + ' · LAG=' + (mp.LAG || mp.lag || 2) + '</span></div><div class="formula">S<sub>t</sub> = 核心预测（G3 / 因子）<br>ŷ<sub>t</sub><sup>G4</sup> = α<sub>t</sub> + β<sub>t</sub> · S<sub>t</sub> + γ<sub>t</sub> · r<sub>base,t</sub><br>[α<sub>t</sub>, β<sub>t</sub>, γ<sub>t</sub>] 用 [t−W−LAG, t−LAG] 拟合<small>只使用预测时可得的滞后样本，滚动窗口 W=' + (mp.W || mp.window || 20) + '、标签滞后 LAG=' + (mp.LAG || mp.lag || 2) + '；系数每日冻结随快照留存。</small></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">G5 标准化岭 / 区间</span><span class="note">正约束 · α=' + (mp.g5_alpha || 5) + '</span></div><div class="formula">ŷ<sub>t</sub><sup>G5</sup> = Σ β<sub>k</sub> z<sub>k,t</sub>，min ‖y − Zβ‖² + α‖β‖²，s.t. β ≥ 0<br>区间：[ŷ + q<sub>80%</sub>, ŷ + q<sub>95%</sub>] 由验证期残差分布给出<small>用于提供对照与不确定区间；M3 / M4 / M5 / G6 已纳入同评价期对照，G6 为 challenger，不改变主推。</small></div></div>'
        + '</div>', false)
      + foldSec('无前视纪律', '回测可信的前提', '<ul class="bullets">'
        + '<li><b>预测与训练分离</b>：t 日参数只用到 t−1 及之前的样本；G4 用 [t−W−LAG, t−LAG]，LAG=' + (mp.LAG || mp.lag || 2) + '。</li>'
        + '<li><b>报告滞后生效</b>：持仓快照只在公告日 pub_date 之后生效，公告前沿用旧快照。</li>'
        + '<li><b>全量验证期固定</b>：评价期自 ' + (msR.start || '2024-01-01') + ' 起固定，不因新增数据回改。</li>'
        + '<li><b>lockbox 冻结</b>：2027 lockbox 起始 ' + (R.lockbox_start || (mp.lockbox_start || '—')) + '，期内不改参数、不改主推。</li>'
        + '</ul>', false);

    var tabData = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>因子口径与数据来源</h3><span class="meta">全部为公开行情，按 D 日收盘 / 中间价</span></div>'
      + '  <div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep tbl-wide"><thead><tr><th class="l">因子</th><th class="l">字段</th><th class="l">数据来源</th><th class="l">用途</th></tr></thead><tbody>' + (factorRows || '<tr><td colspan="4" class="l t">暂无</td></tr>') + '</tbody></table></div>'
      + '  <div class="tbl-foot">非因子输入：基金官方净值（对账与训练标签 y）、定期报告持仓（M2 / G3）、人民币汇率中间价（资产折算）。</div></div>'
      + '<div class="tbl-wrap mt"><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">市场</th><th>持仓权重（实时快照）</th><th>当前状态</th><th>市场当日涨跌</th><th>核心贡献</th></tr></thead><tbody>' + mrows + '</tbody></table></div>'
      + '<div class="tbl-foot">' + (R.proxy_rule || '') + '</div></div>'
      + foldSec('实时质量与数据新鲜度', 'gate ' + (fr.gate || '—') + ' · 快照 ' + String(D.meta && (D.meta.generated_at || D.meta.snapshot) || '').slice(0, 16).replace('T', ' '), '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">数据源</th><th>日期</th><th>状态</th><th class="l">说明</th></tr></thead><tbody>' + (srcRows || '<tr><td colspan="4" class="l t">暂无</td></tr>') + '</tbody></table></div></div>'
        + (domRows ? '<div class="tbl-wrap mt"><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">维度</th><th>状态</th><th>代理占净值</th><th>缺失占净值</th><th class="l">说明</th></tr></thead><tbody>' + domRows + '</tbody></table></div></div>' : ''), false)
      + foldSec('披露事件与生效日', '最近 10 条 · 来源：公告与定期报告', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th>事件</th><th>类型</th><th>报告期末</th><th>公告日</th><th>模型生效日</th><th class="l">说明</th></tr></thead><tbody>' + (discRows || '<tr><td colspan="6" class="l t">暂无</td></tr>') + '</tbody></table></div>'
        + '<div class="tbl-foot">生效日 = 公告日后首个净值日；季报只给前十大，中报 / 年报含完整持仓明细。</div></div>', false);

    var cons = [
      ['估值取估值日收盘价', '因子、个股收益率一律用 D 日收盘 ÷ 前一交易日收盘，无交易取最近交易日'],
      ['汇率取估值日中间价', '用 SAFE 人民币兑美元、港元等中间价逐日折算'],
      ['管理费 + 托管费每日计提', fn((R.fee_annual || 0) * 100, 2) + '%/年 × 自然日间隔 / 365 逐日扣减（A 类口径，未计申赎费）'],
      ['报告披露时滞 ≤ 15 个工作日', '持仓只能使用 pub_date 之后生效的定期报告快照，公告日之前继续用旧快照'],
      ['净值 4 位小数；差错阈值 0.25% / 0.5%', championLabel() + ' 全量验证期 MAE ' + fn(chM.mae, 3) + 'pp（n=' + (msR.n || '—') + '）：仅作估算与异常提示，不能用于正式估值核算'],
      ['侧袋 / 摆动定价机制', '一旦触发，作为事件写入知识库并暂停模型比较，转人工复核']
    ].map(function (r) { return '<tr><td class="l t">' + r[0] + '</td><td class="l t">' + r[1] + '</td></tr>'; }).join('');
    var rulesRows = [
      ['证监会公告〔2017〕13 号 《关于证券投资基金估值业务的指导意见》', '2017-09-05', '公允价值估值、估值委员会、托管人复核；估值技术与假设在半年报 / 年报披露'],
      ['中基协《证券投资基金投资流通受限股票估值指引（试行）》', '2017-09-04', '流通受限股票采用 AAP 模型；本基金按实际持仓判断是否触发'],
      ['中基协《基金中基金估值业务指引（试行）》', '2017-05-04', 'FOF 所投基金估值原则；是否适用按实际持仓判断'],
      ['证监会令第 158 号《公开募集证券投资基金信息披露管理办法》', '2019', '基金净值、定期报告披露的基本规则（季报 / 中报 / 年报的编制与时限）'],
      ['证监会公告〔2026〕5 号 定期报告格式准则第 2 号', '2026-05-01 施行', '季度报告 15 个工作日内；中期报告 2 个月内；年度报告 3 个月内'],
      ['中基协《公开募集证券投资基金侧袋机制指引（试行）》', '2020-08-01 施行', '特定资产估值重大不确定或流动性问题时启用侧袋，主袋 / 侧袋分别估值核算']
    ].map(function (r) { return '<tr><td class="l t">' + r[0] + '</td><td>' + r[1] + '</td><td class="l t sm">' + r[2] + '</td></tr>'; }).join('');
    var tabGov = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>规则导出的模型约束</h3><span class="meta">规则分册</span></div>'
      + '  <div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">规则</th><th class="l">落到模型上的约束</th></tr></thead><tbody>' + cons + '</tbody></table></div></div>'
      + '</section>'
      + foldSec('监管规则清单', '证监会公告 · 中基协指引', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">规则</th><th>发布 / 施行</th><th class="l">与本项目相关的要点</th></tr></thead><tbody>' + rulesRows + '</tbody></table></div>'
        + '<div class="tbl-foot">本基金为 QDII 基金，持仓按定期报告披露的市场及活跃市场报价估值；具体持仓结构见「基金档案」。</div></div>', false)
      + foldSec('局限与风险', '必须同时读的一页', '<ul class="bullets">'
        + '<li><b>极端行情幅度偏差</b>：' + championLabel() + ' 全量验证期 MAE ' + fn(chM.mae, 2) + 'pp、最大单日绝对偏差 ' + fn(chM.max_abs, 2) + 'pp，线性因子结构对极端单日行情外推不足。</li>'
        + '<li><b>结构漂移</b>：季报公布前 M2 / G3 只能沿用旧持仓快照 + 净值漂移；定期报告披露频率与解析质量影响模型。</li>'
        + '<li><b>披露时滞</b>：持仓信息最多滞后一个季度，季报仅前十大。</li>'
        + '<li><b>代理行情</b>：本地行情缺失的市场使用代理 ETF / 指数，代理误差单列在实时质量指标中。</li>'
        + '<li><b>G7 条件覆盖试验</b>：' + (function () {
          var c = GN.gov && GN.gov.g7 && GN.gov.g7.conditional;
          if (!c) return '暂无试验记录；当前沿用生产 G7 边际区间。';
          var e = c.experiment || {};
          return (c.label || '不采用条件覆盖') + '（' + (e.status === 'completed' ? '已完成' : (e.status || '—')) + ' · 第 ' + (e.rounds || 1) + ' 轮有限网格 ' + (e.grid_size || '—') + ' 组 · overall=' + (c.overall ? 'true' : 'false') + '）。';
        })() + '</li>'
        + (M && M.model_health && M.model_health.status ? '<li><b>主推健康度</b>：' + (function () {
          var h = M.model_health, cur = h.current || {};
          var lbl = h.status === 'review_required' ? '需复核' : (h.status === 'watch' ? '观察' : (h.status === 'healthy' ? '正常' : '数据不足'));
          var tips = (h.triggers || []).map(function (t) { return t.text || ''; }).filter(Boolean);
          return h.status_label + '（' + (h.champion || '—') + (cur.champion_rank ? ' 排名 ' + cur.champion_rank + '/' + (cur.n_candidates || '—') : '') + '）'
            + (tips.length ? '：' + tips.join('；') : '：未触发复核阈值') + '；自动切换关闭，不改变冻结主推与 lockbox。';
        })() + '</li>' : '')
        + '<li><b>用途边界</b>：输出为净值涨跌幅的统计估算，不是官方净值，不能用于估值核算、申赎定价或投资建议。</li>'
        + '</ul>', false);

    var srcList = ((FUND.profile || {}).sources || []).map(function (x) { return typeof x === 'string' ? x : (x.url || ''); }).filter(Boolean).slice(0, 8);
    var chgRows = [
      ['「实时估值」今日口径', '按目标净值日结算口径，使用当日可得行情；A/H 股休市贡献严格记 0，美股延长时段按实时行情计入', '与 012920 共享同一实时引擎与展示口径'],
      ['代理 / 缺失指标', '质量字段统一按占净值口径：positions_weight_pct、proxy_weight_nav_pct、missing_weight_nav_pct、closed_zero_weight_nav_pct', '避免「占持仓」与「占净值」混用导致质量失真'],
      ['模型覆盖', 'M3 纯因子、M4 因子+信号、M5 在线集成、G6 在线专家集成均已建模并纳入统一评价期', 'G6 为 challenger、G7 提供区间；不改变各基金独立冻结主推'],
      ['主推模型', '各基金独立冻结主推：012920=G4，539002=M2，002891=G4；首页、总览、实时、调整、规则全部动态读取', '不再写死 G4'],
      ['lockbox', '新基金 lockbox 起始 ' + (R.lockbox_start || '—') + '，冻结参数（' + (mp.champion || CHAMP) + ' / W=' + (mp.W || 20) + ' / LAG=' + (mp.LAG || 2) + '）；012920 lockbox 不动', '保证验证期与参数稳定性']
    ].map(function (r) { return '<tr><td class="l t">' + r[0] + '</td><td class="l t">' + r[1] + '</td><td class="l t sm">' + r[2] + '</td></tr>'; }).join('');
    var tabRun = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>更新与复现</h3><span class="meta">Python 3.12 · pandas / numpy / scipy</span></div>'
      + '  <div class="fig"><div class="note">每个交易日收盘后执行 <code class="inline">run_multifund_daily.py</code>；实时快照由 <code class="inline">refresh_all_realtime.py --once</code> 统一刷新（012920 + 全部 active 基金）；本页数据由 <code class="inline">console_adapter</code> 从同一批文件导出，不手工填数。</div>'
      + '  <pre class="cmd"><span class="c"># 每个交易日收盘后重建全链路（全部基金）</span>\npython3 src/run_multifund_daily.py\n<span class="c"># 只跑当前基金站点（改页面后）</span>\npython3 src/build_site.py\n<span class="c"># 重跑全部基金实时快照</span>\npython3 src/refresh_all_realtime.py --once</pre></div>'
      + '</section>'
      + foldSec('方法与数据来源', '基金合同 · 定期报告 · 公开行情', '<ul class="bullets">' + (srcList.map(function (s) { return '<li>' + s + '</li>'; }).join('') || '<li>基金合同、定期报告、公开行情与基金公司官网。</li>') + '</ul>', false)
      + foldSec('统一口径说明', '新基金与 012920 统一口径', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">项目</th><th class="l">当前口径</th><th class="l">说明</th></tr></thead><tbody>' + chgRows + '</tbody></table></div></div>', false);

    var html = evalProtocolHtml() + tabSet('rules-tabs', [
      { label: '流程与公式', html: flow },
      { label: '因子与数据', html: tabData },
      { label: '监管约束', html: tabGov },
      { label: '更新复现', html: tabRun }
    ]);
    return { html: html, mount: function () { /* 无图表 */ } };
  }

  function viewRules() {
    if (!IS_LEGACY) return viewRulesGeneric();
    var g4mR = (GN.metrics || {})['G4_两段校准'] || {};
    var g4W = null;
    (GN.dates || []).forEach(function (d, i) {
      var pp = GN.pred.g4[i], aa = GN.y[i];
      if (has(pp) && has(aa)) { var ee = pp - aa; if (!g4W || Math.abs(ee) > Math.abs(g4W.e)) g4W = { d: d, a: aa, p: pp, e: ee }; }
    });
    var discRows = (D.disclosure || []).slice().reverse().slice(0, 10).map(function (e) {
      return '<tr><td class="l">' + e.event_id + '</td><td>' + e.event_type + '</td><td>' + e.report_date + '</td><td>' + e.pub_date + '</td><td><b>' + e.effective_date + '</b></td><td class="l t sm">' + (e.note || '') + '</td></tr>';
    }).join('');
    var factorRows = [
      ['SOX 费城半导体指数', 'r_SOX', '美股指数行情', '半导体 / 算力链暴露（与 2026Q3 信息技术 73.95% 直接相关）'],
      ['纳斯达克 100', 'r_NDX', '美股指数行情', '美股科技成长风格'],
      ['恒生科技', 'r_HSTECH', '港股指数行情', '港股科技（港股通 3.85% 净值 + 港股仓位）'],
      ['中证 800', 'r_CSI800', 'A 股指数行情', '境内股票仓位（内地 22.29%）'],
      ['创业板指', 'r_CYB', 'A 股指数行情', '境内成长风格'],
      ['美元兑人民币中间价', 'fx_usd', '国家外汇管理局', '美元资产折算损益'],
      ['港元兑人民币中间价', 'fx_hkd', '国家外汇管理局', '港元资产折算损益'],
      ['中债（债券）', 'r_CBOND', '中债-新综合财富（总值）指数（代理）', '基准中的 15% 债券；M2 残差代理时也用到']
    ].map(function (r) {
      return '<tr><td class="l t">' + r[0] + '</td><td class="l"><code class="inline">' + r[1] + '</code></td><td class="l t">' + r[2] + '</td><td class="l t">' + r[3] + '</td></tr>';
    }).join('');

    var ruleRows = [
      ['证监会公告〔2017〕13 号 《关于证券投资基金估值业务的指导意见》', '2017-09-05', '基金管理人应建立估值委员会；按公允价值估值，划分公允价值层次；估值技术、假设与输入在半年报 / 年报披露；托管人复核'],
      ['中基协《证券投资基金投资流通受限股票估值指引（试行）》', '2017-09-04', '流通受限股票采用 AAP 模型 FV = S × (1 − LoMD)；本基金 2026Q3 未持有流通受限股，不直接触发'],
      ['中基协《基金中基金估值业务指引（试行）》', '2017-05-04', 'FOF 所投基金估值原则；本基金 2026Q3 持有基金投资 1.68% 净值'],
      ['证监会令第 158 号《公开募集证券投资基金信息披露管理办法》', '2019', '基金净值、定期报告披露的基本规则（季报 / 中报 / 年报的编制与时限）'],
      ['证监会公告〔2026〕5 号 定期报告格式准则第 2 号', '2026-05-01 施行', '季度报告：季度结束之日起 15 个工作日内；中期报告 2 个月内；年度报告 3 个月内'],
      ['中基协《公开募集证券投资基金侧袋机制指引（试行）》', '2020-08-01 施行', '特定资产估值重大不确定或流动性问题时启用侧袋，主袋 / 侧袋分别估值核算'],
      ['中基协 基金估值业务规则目录', '持续更新', '信用衍生品（2019-01-18）、转融通（2019-06-21）、衍生品估值报告内容与格式（2026-06-16）等指引']
    ].map(function (r) {
      return '<tr><td class="l t">' + r[0] + '</td><td>' + r[1] + '</td><td class="l t sm">' + r[2] + '</td></tr>';
    }).join('');

    var constraintRows = [
      ['估值取估值日收盘价', '因子、个股收益率一律用 D 日收盘 ÷ 前一交易日收盘，无交易取最近交易日'],
      ['汇率取估值日中间价', '用 SAFE 人民币兑美元、港元中间价（USDCNY、HKDCNY）逐日折算'],
      ['管理费 + 托管费每日计提', '1.40%/年 × 自然日间隔 / 365 逐日扣减（A 类口径，未计申赎费）'],
      ['季报按季披露、时滞 ≤ 15 个工作日', '持仓只能使用 pub_date 之后生效的季报快照，公告日之前继续用旧快照'],
      ['净值 4 位小数；差错阈值 0.25% / 0.5%', 'G4 公共样本 MAE ' + fn(g4mR.mae, 3) + 'pp（n=' + (GN.sample ? GN.sample.n : '—') + '）：仅作估算与异常提示，不能用于正式估值核算'],
      ['侧袋 / 摆动定价机制', '一旦触发，作为事件写入知识库并暂停模型比较，转人工复核']
    ].map(function (r) {
      return '<tr><td class="l t">' + r[0] + '</td><td class="l t">' + r[1] + '</td></tr>';
    }).join('');

    var r6 = GN.r6 || {}, fr = M.freshness || {};
    var proxyTot = (fr.domains || []).reduce(function (s, d) { return s + (d.proxy_only_weight_pct || 0); }, 0);
    var dom = (fr.domains || []).map(function (d) {
      return '<tr><td class="l">' + d.market + '</td><td>' + (d.has_local_price ? '有' : '无（代理）') + '</td><td>' + (d.n_series || 0) + '</td><td>' + (d.last_successful_market_date || '—') + '</td><td>' + fn(d.latest_holding_weight_pct, 2) + '%</td><td>' + fn(d.proxy_only_weight_pct, 2) + '%</td><td>' + d.status + '</td></tr>';
    }).join('');
    var pm = ((r6.price || {}).proxy_map || []).map(function (x) {
      return '<tr><td class="l">' + x.proxy_key + '</td><td class="l">' + x.proxy_target + '</td><td>' + fn(x.weight_pct_nav, 2) + '%</td><td>' + (x.weight_date || '') + '</td></tr>';
    }).join('');
    var pr = r6.price || {};
    var r6Block = foldSec('数据分级、代理占比与行情治理', '快照 ' + (fr.snapshot_id || '—') + ' · gate ' + (fr.gate || '—'), gateBanner()
      + '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">市场</th><th>本地行情</th><th>序列数</th><th>最新行情日</th><th>最新权重</th><th>代理权重</th><th>状态</th></tr></thead><tbody>' + dom + '</tbody></table></div>'
      + '  <div class="tbl-foot">本地行情缺失的市场按代理权重单列；JP / TW / DE 全部走代理（合计 ' + fn(proxyTot, 2) + '% 权重），不伪装成实时本地行情。</div></div>'
      + '<div class="g g-2 mt">'
      + '  <div class="fig"><div class="fig-h"><span class="cap">无本地行情代理映射（8 只）</span></div><div class="tbl-scroll"><table class="tbl"><thead><tr><th class="l">标的</th><th class="l">代理</th><th>占净值</th><th>日期</th></tr></thead><tbody>' + pm + '</tbody></table></div></div>'
      + '  <div class="fig"><div class="fig-h"><span class="cap">主数据与行情治理摘要</span></div><ul class="bullets">'
      + '    <li><b>证券主数据</b>：' + ((r6.security_master || {}).n || '—') + ' 条，市场分布 ' + Object.keys((r6.security_master || {}).by_market || {}).map(function (k) { return k + ' ' + r6.security_master.by_market[k]; }).join(' / ') + '；无 UNKNOWN，285A 校正为 JP/TSE/JPY。</li>'
      + '    <li><b>拆股还原</b>：' + (pr.splits_n || 0) + ' 次（仅美股整数倍拆股还原）；拆股后仍 |收益|&gt;40% 的未解释异常 ' + (pr.anomalies_n || 0) + ' 条，单列 csv。</li>'
      + '    <li><b>行情新鲜度</b>：' + (pr.freshness_n || 0) + ' 条序列，ok ' + (pr.freshness_ok || 0) + ' 条；覆盖 ' + (pr.calendar_start || '—') + ' → ' + (pr.calendar_end || '—') + '。</li>'
      + '    <li><b>待确认 / 客观阻塞</b>：' + ((r6.pending || []).map(function (x) { return x.item; }).join('；') || '无') + '。</li>'
      + '  </ul></div>'
      + '</div>', false);

    var tabFlow = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>每日流水线</h3><span class="meta">所有步骤可由脚本重复执行</span></div>'
      + '  <div class="flow">'
      + '    <div class="flow-row"><span class="flow-tag">输入</span><span class="node">8 个因子（SOX · NDX · 恒生科技 · 中证 800 · 创业板指 · USD · HKD · 中债）</span><span class="node">官方净值（T 日）</span><span class="node">季报前十大</span><span class="node">汇率中间价</span></div>'
      + '    <div class="flow-arrow">↓</div>'
      + '    <div class="flow-row"><div class="node"><b>M1</b>合同基准代理复刻</div><div class="node"><b>M2</b>持仓穿透</div><div class="node"><b>M3</b>纯因子 · 8 因子 NNLS</div><div class="node"><b>M4</b>因子 + 持仓信号 · 30/60/120 日</div></div>'
      + '    <div class="flow-arrow">↓</div>'
      + '    <div class="flow-row"><div class="node m5"><b>M5</b>在线集成：M2 与 M4 三窗口 4 专家，逆 EWMA 误差加权（基线对照）</div></div>'
      + '    <div class="flow-arrow">↓</div>'
      + '    <div class="flow-row"><div class="node"><b>G3</b>全持仓核心（季报 / 中报重建 + 漂移）</div><div class="node" style="border-color:var(--green)"><b>G4</b>两段校准 · 主推（W=20、LAG=2）</div><div class="node"><b>G5</b>标准化岭（对照）</div><div class="node"><b>G7</b>conformal 80% / 95% 区间 + 置信</div></div>'
      + '    <div class="flow-loop">每日 20:00 官方净值披露 → 偏差 e = 预测 − 实际 → 回写台账 / 进入记忆 / 刷新滚动 β（次日预测前生效）↺</div>'
      + '  </div>'
      + '</section>'
      + foldSec('关键公式', 'M1 / M2 / M3 / M4 / M5 定义', '<div class="g g-2">'
        + '<div class="fig"><div class="fig-h"><span class="cap">M1 合同基准代理复刻</span><span class="note">扣费后</span></div><div class="formula">旧（&lt; 2026-06-01）：0.65·r<sub>CSI800</sub> + 0.20·r<sub>ACWI,CNY</sub> + 0.15·r<sub>CBOND</sub><br>新（≥ 2026-06-01）：0.30·r<sub>ACWI,CNY</sub> + 0.25·r<sub>HSI,CNY</sub> + 0.30·r<sub>CSI800</sub> + 0.15·r<sub>CBOND</sub><br>− 1.40% × 间隔自然日 / 365<small>旧基准「标普全球 1200」以 MSCI ACWI（人民币折算）代理；「中证港股通综合(人民币)」以恒生指数（人民币折算）代理；「中债-总全价」以中债-新综合财富（总值）代理。</small></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">M2 持仓穿透</span><span class="note">季报快照 T，公告后生效</span></div><div class="formula">w<sub>i,t</sub> = w<sub>i,T</sub> × rel<sub>i,t−1</sub> ⁄ (NAV<sub>t−1</sub> / NAV<sub>T</sub>)<br>残差 = 88.32%（股票仓位）− Σ w<sub>i,t</sub><br>残差收益 = (r<sub>基准</sub> − 0.15·r<sub>CBOND</sub>) ⁄ 0.85<small>rel 为前复权股价 × 汇率相对季报日的累计涨幅；前十大权重合计超过股票仓位时按比例缩放；权重按 t−1 的漂移值用于 t 日预测。</small></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">M3 / M4 滚动回归</span><span class="note">[t−W, t−1] 窗口</span></div><div class="formula">ŷ<sub>t</sub> = α + Σ<sub>k</sub> β<sub>k</sub> x<sub>k,t</sub>（+ β<sub>s</sub>·signal<sub>t</sub>）<br>min ‖y − Xβ‖² + λ‖β‖²，s.t. β ≥ 0，λ = 0.003<small>M3：8 因子，W=60；M4：加 M2 持仓信号共 9 变量，W=30 / 60 / 120，主口径 60。非负约束 + 岭惩罚由 scipy.nnls 求解。</small></div></div>'
        + '<div class="fig"><div class="fig-h"><span class="cap">M5 在线集成</span><span class="note">逆误差加权 Hedge</span></div><div class="formula">MSE<sub>j,t</sub> = λ·MSE<sub>j,t−1</sub> + (1−λ)·e<sub>j,t−1</sub>²，λ = 2<sup>−1/10</sup><br>w<sub>j,t</sub> ∝ 1 ⁄ max(MSE<sub>j,t</sub>, 10<sup>−8</sup>)，下限 3% 后归一化<br>ŷ<sub>t</sub><sup>M5</sup> = Σ<sub>j∈{M2, W30, W60, W120}</sub> w<sub>j,t</sub> · ŷ<sub>j,t</sub><small>前 20 个交易日为预热期（等权）；权重每日随预测一并留存。</small></div></div>'
        + '</div>', false)
      + foldSec('无前视纪律', '回测可信的前提', '<ul class="bullets">'
        + '<li><b>预测与训练分离</b>：t 日的任何模型参数只用到 t−1 及之前的样本；M4 的 β<sub>i</sub> 用 [i−W, i−1] 拟合，M5 第 i 行权重由 1…i−1 日的误差计算。</li>'
        + '<li><b>季报滞后生效</b>：持仓快照只在公告日 pub_date 之后生效；2026Q3 报告 2026-10-27 公布，10-27 起才用 9-30 持仓。</li>'
        + '<li><b>基准切换按日生效</b>：2026-06-01 起改用新基准公式，之前用旧公式，不做任何回填修正。</li>'
        + '<li><b>开发期 / 选型期 / 汇报期分离</b>：2022-04 → 2023-12 只用于初始开发；选型窗口 2024-04-01 → 2025-12-31 已冻结；独立汇报窗口 2026-01-01 → 2026-12-30 与之无交集。模型逐日滚动拟合，汇报窗口含一次因子集选择，统一称 walk-forward，不称独立样本。</li>'
        + '</ul>', false);

    var tabData = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>因子口径与数据来源</h3><span class="meta">全部为公开行情，按 D 日收盘 / 中间价</span></div>'
      + '  <div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep tbl-wide">'
      + '    <thead><tr><th class="l">因子</th><th class="l">字段</th><th class="l">数据来源</th><th class="l">用途</th></tr></thead><tbody>' + factorRows + '</tbody></table></div>'
      + '    <div class="tbl-foot">另有两个「非因子」输入：基金官方净值（东方财富，用于对账与训练标签 y）与季报前十大持仓（定期报告，用于 M2）。</div></div>'
      + '</section>'
      + r6Block
      + foldSec('披露事件与生效日', '最近 10 条 · 来源：公告与定期报告', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep">'
        + '<thead><tr><th>事件</th><th>类型</th><th>报告期末</th><th>公告日</th><th>模型生效日</th><th class="l">说明</th></tr></thead><tbody>' + discRows + '</tbody></table></div>'
        + '<div class="tbl-foot">生效日 = 公告日后首个净值日；季报只给前十大，中报 / 年报含完整持仓明细，同一报告期末会先后出现两条事件。</div></div>', false);

    var tabGov = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>规则导出的模型约束</h3><span class="meta">规则分册</span></div>'
      + '  <div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">规则</th><th class="l">落到模型上的约束</th></tr></thead><tbody>' + constraintRows + '</tbody></table></div></div>'
      + '</section>'
      + foldSec('监管规则清单', '证监会公告 · 中基协指引', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep"><thead><tr><th class="l">规则</th><th>发布 / 施行</th><th class="l">与本项目相关的要点</th></tr></thead><tbody>' + ruleRows + '</tbody></table></div>'
        + '<div class="tbl-foot">012920 为 QDII 混合型基金，2026Q3 末 88.32% 净值投资于美、港、日、台、内地上市股票与存托凭证，均为活跃市场报价品种，适用「第一层次：活跃市场报价」；不持有债券、ABS、金融衍生品。</div></div>', false)
      + foldSec('局限与风险', '必须同时读的一页', '<ul class="bullets">'
        + '<li><b>极端行情幅度偏差</b>：G4 公共样本最大单日绝对偏差 +' + fn(g4mR.max_abs, 2) + 'pp' + (g4W ? '（' + g4W.d + '，实际 ' + pct(g4W.a) + ' vs 预测 ' + pct(g4W.p) + '）' : '') + '。线性因子结构对 ±7% 的单日行情外推不足。</li>'
        + '<li><b>结构漂移</b>：2026-06-01 基准公式切换；2026Q3 组合明显调仓（信息技术 73.95%）。季报公布前 M2 只能沿用旧快照 + 净值漂移。</li>'
        + '<li><b>披露时滞</b>：季报按季披露（15 个工作日内），持仓信息最多滞后一个季度。</li>'
        + '<li><b>代理误差</b>：旧基准「标普全球 1200」以 MSCI ACWI 代理，新基准「中证港股通综合」以恒指代理，「中债-总全价」以中债-新综合财富代理。</li>'
        + '<li><b>用途边界</b>：输出为 T 日净值涨跌幅的统计估算，不是官方净值，不能用于估值核算、申赎定价或投资建议。</li>'
        + '</ul>', false);

    var tabRun = '<section class="sec" style="margin-top:0">'
      + '  <div class="sec-h"><h3>更新与复现</h3><span class="meta">Python 3.12 · pandas / numpy / scipy / akshare</span></div>'
      + '  <div class="fig"><div class="note">每个交易日收盘后执行 <code class="inline">run_daily.py</code>；本页数据由 <code class="inline">build_site_data.py</code> 从同一批文件导出，不手工填数。</div>'
      + '  <pre class="cmd"><span class="c"># 每个交易日收盘后重建全链路</span>\npython3 src/run_daily.py --force\n<span class="c"># 只重跑站点（改页面后）</span>\npython3 src/run_daily.py --only site\n<span class="c"># 单独检查官方净值状态</span>\npython3 src/nav_status.py</pre></div>'
      + '</section>'
      + foldSec('方法与数据来源', '基金合同 · 定期报告 · 公开行情', '<ul class="bullets">'
        + '<li>基金合同（2026-12-29 公告版）、2026 年第 3 季度报告、2025 年年度报告、易方达基金官网 012920 页面。</li>'
        + '<li>净值 / 阶段持仓 / 公告：东方财富（经 akshare）；指数：东方财富、新浪；中债：中债-新综合财富（总值）指数；汇率：国家外汇管理局人民币汇率中间价。</li>'
        + '<li>监管规则原文：证监会官网、基金业协会官网（详见规则分册逐条链接）。</li>'
        + '</ul>', false)
      + foldSec('口径纠偏记录', 'D1–D4 / E3 / W1 / W6 / W8', '<div class="tbl-wrap"><div class="tbl-scroll"><table class="tbl tbl-keep">'
        + '<thead><tr><th class="l">原口径</th><th class="l">更正为</th><th class="l">缘由</th></tr></thead><tbody>'
        + '<tr><td class="l t">「全样本回顾（含选型期）」</td><td class="l t">「历史滚动验证期」</td><td class="l t sm">开发期（2022-04 → 2023-12）参与过窗口 / 参数选择，不是独立样本。</td></tr>'
        + '<tr><td class="l t">te_ann ·「年化偏差率」</td><td class="l t">ann_err_vol ·「年化预测误差波动」= 误差标准差 × √243</td><td class="l t sm">该指标是预测误差的年度化波动，不是跟踪误差。</td></tr>'
        + '<tr><td class="l t">M1 业绩基准复刻</td><td class="l t">M1 合同基准代理复刻</td><td class="l t sm">以 ACWI / 恒指 / 中债新综合财富等代理指数复刻合同基准，并非官方净值或官方基准。</td></tr>'
        + '<tr><td class="l t">285A 按美股（US）处理</td><td class="l t">JP / TSE / JPY，无本地行情、不参与持仓穿透</td><td class="l t sm">KIOXIA 在东京证券交易所上市；此前规则误判为美股。</td></tr>'
        + '<tr><td class="l t">学习日志读取 model_panel 最后一行</td><td class="l t">预测台账按估值日精确回填，更正写入台账修订记录</td><td class="l t sm">避免把面板最新行误当成当日预测；重复 learn 幂等。</td></tr>'
        + '</tbody></table></div></div>', false);

    var html = evalProtocolHtml() + tabSet('rules-tabs', [
      { label: '流程与公式', html: tabFlow },
      { label: '因子与数据', html: tabData },
      { label: '监管约束', html: tabGov },
      { label: '更新复现', html: tabRun }
    ]);

    return { html: html, mount: function () { /* 无图表 */ } };
  }
