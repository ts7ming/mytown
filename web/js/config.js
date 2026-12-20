const $ = id => document.getElementById(id);

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[c]);
}

const PROF_LABELS = {
  farmer: '农民', chef: '厨师', craftsman: '工匠',
  gatherer: '采集者', merchant: '商人', scholar: '学者',
  scientist: '科学家', mayor: '镇长'
};
const PROF_COLORS = {
  farmer: '#1a7f37', chef: '#9a6700', craftsman: '#8250df',
  gatherer: '#1b7c83', merchant: '#bc4c00', scholar: '#0969da',
  scientist: '#8250df', mayor: '#d29922'
};
const NODE_COLORS = {
  tree: '#1a7f37', forest: '#116329', ore_vein: '#57606a',
  water_well: '#0969da', wild_field: '#2da44e'
};

function renderTable(el, headers, rows) {
  el.innerHTML = '';
  const hr = document.createElement('tr');
  headers.forEach(h => {
    const th = document.createElement('th');
    th.textContent = h;
    hr.appendChild(th);
  });
  const thead = document.createElement('thead');
  thead.appendChild(hr);
  el.appendChild(thead);
  const tbody = document.createElement('tbody');
  rows.forEach(row => {
    const tr = document.createElement('tr');
    row.forEach(v => {
      const td = document.createElement('td');
      if (v && typeof v === 'object' && v.html) td.innerHTML = v.html;
      else td.textContent = v;
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
  el.appendChild(tbody);
}

function hungerCell(v) {
  const pct = Math.max(0, Math.min(100, v));
  const color = pct >= 60 ? 'var(--bad)' : pct >= 30 ? 'var(--warn)' : 'var(--good)';
  return { html: `<span>${Math.round(v)}</span><div class="bar"><i style="width:${pct}%;background:${color}"></i></div>` };
}

function eventItems(events, withWho = true) {
  return events.map(e => {
    const who = withWho ? `<span class="who">${e.who}</span>` : '';
    return `<li><span class="t">#${e.tick}</span>${who}${e.action} ${e.detail}</li>`;
  }).join('');
}
