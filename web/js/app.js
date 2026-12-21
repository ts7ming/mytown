const mapView = new MapView($('world'));
let running = true;
let adminMode = false;
let modelHealth = null;
let buildTool = null;
let toastTimer = null;

function showToast(message, type = '') {
  const box = $('map-toast');
  if (!box) return;
  box.textContent = message;
  box.className = 'map-toast' + (type ? ' ' + type : '');
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, 3600);
}

function setBuildTool(tool) {
  buildTool = tool;
  mapView.tool = tool;
  $('tool-reclaim').classList.toggle('active', tool === 'reclaim');
  $('tool-bridge').classList.toggle('active', tool === 'bridge');
  if (tool === 'reclaim') showToast('开荒指令：点击地图空地建设所选场所。');
  else if (tool === 'bridge') showToast('修桥指令：点击河道附近，由镇长选择最近合适位置。');
}

async function handleToolClick(tool, x, y) {
  const payload = tool === 'reclaim'
    ? { kind: 'reclaim', x, y, place_kind: $('build-kind').value }
    : { kind: 'bridge', x, y };
  try {
    const response = await fetch('/api/order', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    showToast(data.message || (data.ok ? '指令已下达' : '指令失败'), data.ok ? 'success' : 'error');
  } catch (e) {
    showToast('网络错误，指令未送达', 'error');
  }
  refresh();
}
mapView.onToolClick = handleToolClick;

function render(s) {
  $('world-name').textContent = s.world_name || 'mytown';
  $('tick').textContent = s.tick;
  $('season').textContent = s.season;
  $('weather').textContent = s.weather;
  $('population').textContent = s.agents.filter(a => a.alive).length;
  $('mayor').textContent = s.mayor_name || '-';
  $('mayor').title = `镇长ID：${s.mayor_id ?? '-'}`;
  $('order').textContent = s.governance_order?.label || '-';
  $('order').title = s.governance_order?.reason || '';
  $('gold').textContent = s.gold.toFixed(1) + ' 金';
  $('status').textContent = s.running ? '运行中' : '已暂停';
  $('status').className = s.running ? 'alive' : 'dead';
  $('pause').textContent = s.running ? '暂停' : '恢复';
  $('pause').className = s.running ? '' : 'paused';
  running = s.running;

  $('side-events').innerHTML = eventItems(s.events.slice(0, 16)) || '<li class="tag">暂无事件</li>';
  renderPeople(s);
  renderRelations(s);
  renderThoughts(s);
  mapView.setState(s);
  renderFocusOptions(s);
  renderDashboard(s);
  renderModelPanel(s, modelHealth);
}

async function refreshHealth() {
  try {
    const r = await fetch('/api/model/health', { cache: 'no-store' });
    modelHealth = await r.json();
  } catch (e) {
    modelHealth = { ok: false, models: [], error: '健康检测失败' };
  }
}

function renderFocusOptions(s) {
  const select = $('focus-target');
  const places = s.map.locations.map(loc =>
    `<option value="${loc.key}">${esc(loc.label)}</option>`);
  const homes = (s.map.houses || []).map(house =>
    `<option value="house:${house.id}">${esc(house.label)}</option>`);
  const html = ['<option value="">选择场所</option>']
    .concat(places, homes)
    .join('');
  if (select.dataset.signature !== html) {
    const current = select.value;
    select.innerHTML = html;
    select.dataset.signature = html;
    if (current && [...select.options].some(o => o.value === current)) select.value = current;
  }
}

async function refresh() {
  try {
    const r = await fetch('/api/state', { cache: 'no-store' });
    render(await r.json());
  } catch (e) {
    $('status').textContent = '连接中断';
    $('status').className = 'dead';
  }
}

$('pause').onclick = async () => {
  await fetch(running ? '/api/pause' : '/api/resume', { method: 'POST' });
  refresh();
};
document.querySelectorAll('.tab').forEach(button => {
  button.onclick = () => {
    document.querySelectorAll('.tab').forEach(b => b.classList.remove('active'));
    button.classList.add('active');
    document.querySelectorAll('.tab-content').forEach(content => { content.hidden = true; });
    $('tab-' + button.dataset.tab).hidden = false;
  };
});

$('admin-toggle').onclick = () => {
  adminMode = !adminMode;
  $('sim-view').hidden = adminMode;
  $('admin-view').hidden = !adminMode;
  $('admin-toggle').textContent = adminMode ? '返回' : '后台';
};

$('zoom-in').onclick = () => mapView.zoomBy(1.2);
$('zoom-out').onclick = () => mapView.zoomBy(1 / 1.2);
$('view-reset').onclick = () => {
  mapView.camera.zoom = 1;
  const center = mapView.state?.map.center || {
    x: mapView.state.map.width / 2, y: mapView.state.map.height / 2,
  };
  mapView.focusOn(center.x, center.y + 1);
};
$('tool-reclaim').onclick = () => setBuildTool(buildTool === 'reclaim' ? null : 'reclaim');
$('tool-bridge').onclick = () => setBuildTool(buildTool === 'bridge' ? null : 'bridge');
function focusAgent(agentId) {
  const agent = mapView.state?.agents.find(a => a.id === Number(agentId));
  if (!agent) return;
  mapView.focusOn(agent.x, agent.y);
  mapView.showFocus({
    title: agent.name, titleClass: 'font-person',
    desc: agent.bio || '', tag: `${agent.role_label} · ${agent.task}`,
  });
}

function focusPlace(loc) {
  mapView.focusOn(loc.x + 0.5, loc.y + 0.5);
  const here = (mapView.state?.agents || []).filter(a => a.alive
    && Math.round(a.x) === loc.x && Math.round(a.y) === loc.y);
  mapView.showFocus({
    title: loc.label, titleClass: 'font-place',
    desc: loc.desc || '暂无介绍。', tag: '场所',
    people: here.map(a => ({ id: a.id, name: a.name })),
  });
}

$('focus-target').onchange = event => {
  const value = event.target.value;
  if (value.startsWith('house:')) {
    const house = mapView.state?.map.houses?.find(h => h.id === Number(value.slice(6)));
    if (!house) return;
    focusPlace({ ...house, desc: `住户 ${(house.members || []).map(m => m.name).join('、') || '暂无'}。` });
    mapView.focusCard.querySelector('.tag').textContent = '私人住宅';
    return;
  }
  const loc = mapView.state?.map.locations.find(l => l.key === value);
  if (loc) focusPlace(loc);
};

document.addEventListener('click', async event => {
  const batch = event.target.closest('#souls-ollama, #souls-rule');
  if (batch) {
    const soul = batch.id === 'souls-ollama' ? 'ollama' : 'rule';
    await fetch('/api/souls', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ soul }),
    });
    refresh();
    return;
  }
  if (event.target.closest('#model-apply')) {
    const input = $('model-input');
    if (!input || !input.value.trim()) return;
    await fetch('/api/model', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: input.value.trim() }),
    });
    await refreshHealth();
    refresh();
    return;
  }
  const personLink = event.target.closest('.focus-person[data-focus-agent]');
  if (personLink) {
    focusAgent(personLink.dataset.focusAgent);
    return;
  }
  const card = event.target.closest('[data-focus-x]');
  if (!card) return;
  mapView.focusOn(Number(card.dataset.focusX), Number(card.dataset.focusY));
  mapView.showFocus({
    title: card.dataset.focusName, titleClass: 'font-person',
    desc: card.dataset.focusDesc || '', tag: card.dataset.focusTag || '居民',
  });
});

document.addEventListener('change', async event => {
  const select = event.target.closest('select[data-soul-agent]');
  if (!select) return;
  const agentId = Number(select.dataset.soulAgent);
  const response = await fetch('/api/soul', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ agent_id: agentId, soul: select.value }),
  });
  if (!response.ok) {
    const current = mapView.state?.agent_souls?.[String(agentId)];
    if (current) select.value = current;
  }
  refresh();
});

renderLegend();
refreshHealth();
setInterval(refreshHealth, 5000);
refresh();
setInterval(refresh, 1000);
