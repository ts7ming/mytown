const mapView = new MapView($('world'));
let running = true;
let adminMode = false;

function render(s) {
  $('world-name').textContent = s.world_name || 'mytown';
  $('tick').textContent = s.tick;
  $('season').textContent = s.season;
  $('weather').textContent = s.weather;
  $('population').textContent = s.agents.filter(a => a.alive).length;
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
}

function renderFocusOptions(s) {
  const select = $('focus-target');
  const html = ['<option value="">选择场所</option>']
    .concat(s.map.locations.map(loc => `<option value="${loc.key}">${loc.label}</option>`))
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
  mapView.focusOn(mapView.state.map.width / 2, mapView.state.map.height / 2);
};
$('focus-target').onchange = event => {
  const loc = mapView.state?.map.locations.find(l => l.key === event.target.value);
  if (!loc) return;
  mapView.focusOn(loc.x + 0.5, loc.y + 0.5);
  mapView.showFocus({
    title: loc.label, titleClass: 'font-place',
    desc: loc.desc || '暂无介绍。', tag: '场所',
  });
};
document.addEventListener('click', event => {
  const card = event.target.closest('.person-card[data-focus-x]');
  if (!card) return;
  mapView.focusOn(Number(card.dataset.focusX), Number(card.dataset.focusY));
  mapView.showFocus({
    title: card.dataset.focusName, titleClass: 'font-person',
    desc: card.dataset.focusDesc || '', tag: card.dataset.focusTag || '居民',
  });
});

renderLegend();
refresh();
setInterval(refresh, 1000);
