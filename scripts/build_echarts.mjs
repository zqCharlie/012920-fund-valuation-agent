#!/usr/bin/env node
/**
 * 生成单文件观测台内联的 ECharts 精简构建（仅包含页面实际使用的图表与组件）。
 * 用法：npm run build:echarts
 * 产物：site/vendor/echarts.custom.min.js（已入库；CI 校验重建结果一致）
 */
import { build } from 'esbuild';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const outfile = path.join(root, 'site', 'vendor', 'echarts.custom.min.js');
const entry = `
import * as echarts from 'echarts/core';
import { LineChart, BarChart, ScatterChart } from 'echarts/charts';
import { GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, MarkLineComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
echarts.use([LineChart, BarChart, ScatterChart, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, MarkLineComponent, CanvasRenderer]);
window.echarts = echarts;
window.__ECHARTS_BUILD__ = { version: '5.6.0', mode: 'local-inline', charts: ['line', 'bar', 'scatter'] };
`;
await build({
  stdin: { contents: entry, resolveDir: root, sourcefile: 'echarts-entry.js', loader: 'js' },
  bundle: true,
  minify: true,
  format: 'iife',
  target: ['es2018'],
  legalComments: 'none',
  banner: { js: '/*! ECharts 5.6.0 | Apache-2.0 | tree-shaken custom bundle; see NOTICE.md */' },
  outfile,
  logLevel: 'info',
});
