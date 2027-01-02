/* FV core: 共享基础工具、契约归一化与状态标签（挂载 window.FV） */
(function () {
  var FV = window.FV = window.FV || {};
  FV.version = 'console_payload.v1';
  FV.esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };
  FV.has = function (v) { return v !== null && v !== undefined && !(typeof v === 'number' && isNaN(v)); };
  FV.num = function (v, d) { return FV.has(v) ? Number(v).toFixed(d == null ? 2 : d) : '—'; };
  FV.pct = function (v, d) {
    if (!FV.has(v)) return '—';
    var x = Number(v); return (x > 0 ? '+' : '') + x.toFixed(d == null ? 2 : d) + '%';
  };
  FV.cls = function (v) { return !FV.has(v) ? '' : (Number(v) > 0 ? 'up' : (Number(v) < 0 ? 'dn' : '')); };
  FV.statusLabel = {
    available: ['可用', 'good'], partial: ['部分', 'warn'], pending: ['待验证', 'warn'],
    not_applicable: ['经核查不适用', 'mut'], not_yet_disclosed: ['尚未披露', 'mut']
  };
  FV.statusTag = function (st) {
    var x = FV.statusLabel[st] || [st || '—', 'warn'];
    return '<span class="tag fv-st-' + x[1] + '">' + FV.esc(x[0]) + '</span>';
  };
  /* 统一契约归一化：console_payload.v1 的兼容块可直接由原渲染器读取；旧 payload 原样返回。 */
  FV.contract = {
    normalize: function (p) {
      if (!p || typeof p !== 'object') return p;
      if (p.schema_version === 'console_payload.v1' && p.compat && typeof p.compat === 'object') {
        if (!p.research && p.compat.research) p.research = p.compat.research;
        if (!p.caps && p.compat.caps) p.caps = p.compat.caps;
      }
      return p;
    },
    block: function (obj, key) {
      var b = obj && obj[key];
      if (!b) return { available: false, status: 'not_configured', reason: '未提供该数据块' };
      if (typeof b !== 'object') return { available: false, status: 'not_configured', reason: '数据块格式异常' };
      return b;
    }
  };
})();
