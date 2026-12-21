const mapView = new MapView($('world'));
let running = true;
let adminMode = false;
let modelHealth = null;
let buildTool = null;
let toastTimer = null;
let lastRevision = -1;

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
  if ($('game-time')) $('game-time').textContent = s.game_time?.label || '-';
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
  $('status').title = s.server
    ? `间隔 ${s.server.tick_seconds}s，上次 tick ${s.server.last_tick_seconds}s`
    : '';
  $('pause').textContent = s.running ? '暂停' : '恢复';
  $('pause').className = s.running ? '' : 'paused';
  running = s.running;

  $('side-events').innerHTML = eventItems(s.events.slice(0, 16)) || '<li class="tag">暂无事件</li>';
  renderPeople(s);
  renderRelations(s);
  renderThoughts(s);
  mapView.setState(s);
  renderFocusOptions(s);
  refreshAvatarMenu();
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

let dialogAgent = null;
let dialogWasRunning = false;

async function setDialogPaused(paused) {
  await fetch(paused ? '/api/pause' : '/api/resume', { method: 'POST' });
}

function setOptions(select, html, keep = true) {
  if (select.dataset.signature === html) return;
  const current = select.value;
  select.innerHTML = html;
  select.dataset.signature = html;
  if (keep && current && [...select.options].some(o => o.value === current)) select.value = current;
}

function refreshAvatarMenu() {
  if (!dialogAgent || $('avatar-menu').hidden) return;
  const s = mapView.state;
  if (!s) return;
  const user = (s.agents || []).find(a => a.is_user);
  const inventory = user?.inventory || {};
  setOptions($('avatar-menu-item'), Object.entries(inventory)
    .filter(([, qty]) => qty > 0)
    .map(([item, qty]) => `<option value="${esc(item)}">${esc(user.inventory_label?.[item] || item)} x${qty}</option>`)
    .join('') || '<option value="">背包空</option>');
  setOptions($('avatar-menu-place'), (s.map.locations || []).map(loc =>
    `<option value="${loc.key}">${esc(loc.label)}</option>`).join(''));

  const rows = (s.chat || [])
    .filter(c => c.speaker_id === dialogAgent.id || c.listener_id === dialogAgent.id)
    .slice(-8);
  $('avatar-menu-log').innerHTML = rows.map(chat => `
    <div class="chat-line">
      <span class="when">#${chat.tick}</span>
      <span class="who">${esc(chat.speaker_name)}</span>
      ${esc(chat.text)}
    </div>`).join('') || '<div class="tag">还没有对话</div>';

  const invite = (s.appointments || []).find(a =>
    a.status === 'pending' && a.invitee_id === s.user_agent_id
    && a.proposer_id === dialogAgent.id);
  const box = $('avatar-menu-invite');
  box.hidden = !invite;
  if (invite) {
    box.innerHTML = `<span>${esc(invite.label || invite.place_key)} · #${invite.tick_due}</span>
      <button type="button" data-appoint="${invite.id}" data-accept="1">接受</button>
      <button type="button" class="ghost" data-appoint="${invite.id}" data-accept="0">婉拒</button>`;
  }
}

async function openAvatarMenu(agent) {
  dialogAgent = agent;
  dialogWasRunning = running;
  if (running) await setDialogPaused(true);
  $('avatar-menu').hidden = false;
  $('avatar-menu-title').textContent = `与 ${agent.name} 交谈`;
  $('avatar-menu-meta').textContent = `${agent.role_label} · ${agent.task}`;
  $('avatar-menu-text').value = '';
  refreshAvatarMenu();
  $('avatar-menu-text').focus();
}

async function closeAvatarMenu() {
  if ($('avatar-menu').hidden) return;
  $('avatar-menu').hidden = true;
  dialogAgent = null;
  if (dialogWasRunning) await setDialogPaused(false);
  refresh();
}

async function postUser(payload, path = '/api/user/action', keepOpen = false) {
  try {
    const response = await fetch(path, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    showToast(data.message || (data.ok ? '已执行' : '操作失败'), data.ok ? 'success' : 'error');
  } catch (e) {
    showToast('网络错误，操作未送达', 'error');
  }
  if (!keepOpen) await closeAvatarMenu();
  else refresh();
}

async function handleMapClick(x, y) {
  if (!$('avatar-menu').hidden) await closeAvatarMenu();
  await postUser({ action: 'move', x, y });
}

function handleAgentClick(agent) {
  openAvatarMenu(agent);
}

mapView.onMapClick = handleMapClick;
mapView.onAgentClick = handleAgentClick;
mapView.onOtherClick = closeAvatarMenu;

async function refresh(force = false) {
  if (document.hidden && !force) return;
  try {
    const r = await fetch('/api/state', { cache: 'no-store' });
    const s = await r.json();
    if (!force && s.revision === lastRevision) return;
    lastRevision = s.revision;
    render(s);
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

$('avatar-menu-close').onclick = () => closeAvatarMenu();
$('avatar-menu-talk').onclick = () => {
  if (!dialogAgent) return;
  const text = $('avatar-menu-text').value.trim();
  if (!text) { showToast('请输入对话内容', 'error'); return; }
  postUser({ action: 'talk', to_agent_id: dialogAgent.id, text });
};
$('avatar-menu-gift').onclick = () => {
  if (!dialogAgent) return;
  postUser({
    action: 'gift', to_agent_id: dialogAgent.id,
    item: $('avatar-menu-item').value, qty: 1,
  });
};
$('avatar-menu-appoint').onclick = () => {
  if (!dialogAgent) return;
  postUser({
    action: 'appoint', to_agent_id: dialogAgent.id,
    target: $('avatar-menu-place').value,
  });
};
$('avatar-menu-follow').onclick = () => {
  if (!dialogAgent) return;
  postUser({ action: 'move', x: dialogAgent.x, y: dialogAgent.y });
};
$('avatar-menu-invite').onclick = (event) => {
  const button = event.target.closest('button[data-appoint]');
  if (!button) return;
  postUser({
    appointment_id: Number(button.dataset.appoint),
    accept: button.dataset.accept === '1',
  }, '/api/user/appoint');
};
$('avatar-menu-text').addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    $('avatar-menu-talk').click();
  }
});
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
setInterval(refreshHealth, 15000);
refresh(true);
setInterval(refresh, 1000);
