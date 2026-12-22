/* 仅含视觉常量与通用工具，不含任何世界规则。 */
const TILE_SIZE = 24;
const FALLBACK_PALETTE = {
  g: { label: '草地', color: '#a7d18b' },
  f: { label: '森林', color: '#5c9458' },
  w: { label: '水域', color: '#6fa8dc' },
  s: { label: '沙地', color: '#e3d3a3' },
  r: { label: '岩地', color: '#9ba3ab' },
  m: { label: '山地', color: '#7b7f85' },
  p: { label: '沼泽', color: '#8fa876' },
  i: { label: '雪地', color: '#e8eef2' },
};

function $(id) { return document.getElementById(id); }
function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
}
function renderTable(rows, columns) {
  if (!rows.length) return '<tr><td class="tag" colspan="' + columns.length + '">暂无</td></tr>';
  return rows.map(row => '<tr>' + columns.map(([key, label, render]) =>
    `<td>${render ? render(row[key], row) : esc(row[key] ?? '-')}</td>`
  ).join('') + '</tr>').join('');
}
