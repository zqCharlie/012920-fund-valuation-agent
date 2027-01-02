  /* ============================================================
     2. 指标与缓存
     ============================================================ */
  function metrics(pred, y, i0, i1) {
    var n = 0, sae = 0, sse = 0, hit = 0, in05 = 0, in1 = 0, me = 0, m2 = 0, maxae = 0;
    var sx = 0, sy = 0, sxx = 0, syy = 0, sxy = 0;
    for (var i = i0; i <= i1; i++) {
      var p = pred[i], a = y[i];
      if (!has(p) || !has(a)) continue;
      var e = p - a;
      n++; sae += Math.abs(e); sse += e * e; me += e; m2 += e * e;
      if (Math.abs(e) <= 1) in1++;
      if (Math.abs(e) <= 0.5) in05++;
      if (Math.abs(e) > maxae) maxae = Math.abs(e);
      if (Math.sign(p) === Math.sign(a)) hit++;
      sx += p; sy += a; sxx += p * p; syy += a * a; sxy += p * a;
    }
    if (!n) return null;
    var mae = sae / n, rmse = Math.sqrt(sse / n);
    var vx = sxx / n - (sx / n) * (sx / n), vy = syy / n - (sy / n) * (sy / n);
    var cov = sxy / n - (sx / n) * (sy / n);
    var corr = (vx > 1e-12 && vy > 1e-12) ? cov / Math.sqrt(vx * vy) : NaN;
    var meanE = me / n;
    var varE = n > 1 ? Math.max((m2 - n * meanE * meanE) / (n - 1), 0) : 0;
    return { n: n, mae: mae, rmse: rmse, hit: hit / n, corr: corr, in05: in05 / n, in1: in1 / n, bias: meanE, maxae: maxae, te: Math.sqrt(varE * 243) };
  }

  function rollMAE(pred, y, win) {
    var out = new Array(pred.length).fill(null);
    var buf = [], sum = 0, nulls = 0;
    for (var i = 0; i < pred.length; i++) {
      var ok = has(pred[i]) && has(y[i]);
      var e = ok ? Math.abs(pred[i] - y[i]) : null;
      buf.push(e);
      if (ok) sum += e; else nulls++;
      if (buf.length > win) { var old = buf.shift(); if (old === null) nulls--; else sum -= old; }
      if (buf.length === win && nulls === 0) out[i] = sum / win;
    }
    return out;
  }

  function g4Of(d) {
    if (GN.live && d === GN.live.valuation_date) return GN.live.g4_calib_pct;
    var gi = (GN.dates || []).indexOf(d);
    if (gi >= 0 && GN.pred && GN.pred.g4) return GN.pred.g4[gi];
    var pi = (P.dates || []).indexOf(d);
    if (pi >= 0 && P.models && P.models.g4) return P.models.g4[pi];
    return null;
  }
  function g4Roll20() {
    // G4 主推近 20 日滚动 MAE（%）
    var p = ((GN.pred || {}).g4) || ((P.models || {}).g4) || [], arrY = (GN.y && GN.y.length ? GN.y : (P.y || [])), errs = [];
    for (var i = p.length - 1; i >= 0 && errs.length < 20; i--) {
      if (has(p[i]) && has(arrY[i])) errs.push(Math.abs(p[i] - arrY[i]));
    }
    if (!errs.length) return null;
    return errs.reduce(function (a, b) { return a + b; }, 0) / errs.length;
  }
  function errOf(a) {
    if (!a || !has(a.y)) return null;
    var g = mainOf(a.d);
    if (has(g)) return g - a.y;
    if (LEARN[a.d] && has(LEARN[a.d].err)) return LEARN[a.d].err;
    if (a.m) {
      if (has(a.m[CHAMP])) return a.m[CHAMP] - a.y;
      if (has(a.m.m5)) return a.m.m5 - a.y;
      if (has(a.m.g4)) return a.m.g4 - a.y;
    }
    return null;
  }
  function predOf(a) {
    var g = mainOf(a.d);
    if (has(g)) return g;
    if (a.m) {
      if (has(a.m[CHAMP])) return a.m[CHAMP];
      if (has(a.m.m5)) return a.m.m5;
      if (has(a.m.g4)) return a.m.g4;
    }
    return null;
  }
  function liveVal() {
    var g = GN.live || {};
    var st = g.status || (LIVE && LIVE.status) || 'pending';
    var bf = st === 'backfilled' && has(g.actual_ret_pct);
    var actual = bf ? g.actual_ret_pct : null;
    var err = bf ? (has(g.err_g4_pct) ? g.err_g4_pct : (has(g.g4_calib_pct) ? g.g4_calib_pct - actual : null)) : null;
    return { status: st, backfilled: bf, actual: actual, actualNav: g.actual_nav, err: err, labelAt: g.label_available_at || '' };
  }

