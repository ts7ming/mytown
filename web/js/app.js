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
  renderDashboard(s);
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

renderLegend();
refresh();
setInterval(refresh, 1000);
