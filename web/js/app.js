/* 装配层：把视图契约、绘图层、交互层与界面层连接起来。 */
let modelHealth = null;
let lastRevision = -1;

const renderer = new MapRenderer($('world'));
const ui = new UI({
  onGenerate: async keyword => {
    ui.showGenesisStatus('世界之魂正在推演地形、资源、气候与镇长…请耐心等待。', 'busy');
    try {
      const res = await API.intent({ type: 'generate', keyword });
      ui.toast(res.message || (res.ok ? '世界已生成' : '生成失败'), res.ok ? 'success' : 'error');
    } catch (e) {
      ui.toast('网络错误，生成请求未送达', 'error');
    }
    await refresh(true);
  },
  onPause: async () => {
    await (ui.view?.status.running ? API.pause() : API.resume());
    await refresh(true);
  },
  onZoom: factor => renderer.zoomBy(factor),
  onReset: () => renderer.reset(),
  onFocusTarget: value => {
    if (!value.startsWith('place:')) return;
    const place = ui.view?.map.places.find(p => p.id === Number(value.slice(6)));
    if (!place) return;
    renderer.focusOn(place.x + 0.5, place.y + 0.5);
    const here = (ui.view.actors || []).filter(a => a.x === place.x && a.y === place.y);
    ui.showFocus({
      title: place.label, desc: place.desc || '', tag: place.kind,
    });
    if (here.length) ui.toast(`此处有：${here.map(a => a.name).join('、')}`);
  },
  onCommand: async text => {
    const res = await API.intent({ type: 'command', text });
    ui.toast(res.message || '指令未送达', res.ok ? 'success' : 'error');
    await refresh(true);
  },
  onTalk: async (agentId, text) => {
    const res = await API.intent({ type: 'talk', to_agent_id: agentId, text });
    ui.toast(res.message || '对方没有回应', res.ok ? 'success' : 'error');
    await refresh(true);
  },
  onFollow: async agent => {
    await API.intent({ type: 'move', x: agent.x, y: agent.y });
    ui.closeAvatarMenu();
    await refresh(true);
  },
  onModel: async model => {
    const res = await API.setModel(model);
    ui.toast(res.ok ? `已切换模型：${res.model}` : '模型切换失败', res.ok ? 'success' : 'error');
    modelHealth = await API.health();
    await refresh(true);
  },
  onFocusAgent: agentId => {
    const agent = ui.view?.actors.find(a => a.id === Number(agentId));
    if (!agent) return;
    renderer.focusOn(agent.x, agent.y);
    ui.showFocus({ title: agent.name, desc: agent.bio || agent.task || '', tag: agent.role_label });
  },
});

const tooltip = $('tooltip');
new MapInteraction($('world'), renderer, {
  onHover: (hit, x, y) => {
    if (!hit) { tooltip.hidden = true; return; }
    const info = renderer.hoverInfo(hit);
    if (!info) { tooltip.hidden = true; return; }
    tooltip.innerHTML = `<div class="title">${esc(info.title)}</div>
      <div class="desc">${esc(info.desc)}</div><span class="tag">${esc(info.tag)}</span>`;
    tooltip.hidden = false;
    tooltip.style.left = Math.min(window.innerWidth - 300, x + 16) + 'px';
    tooltip.style.top = Math.min(window.innerHeight - 120, y + 16) + 'px';
  },
  onTileClick: (x, y) => API.intent({ type: 'move', x, y }).then(() => refresh(true)),
  onActorClick: agent => ui.openAvatarMenu(agent),
  onInspect: hit => {
    const info = renderer.hoverInfo(hit);
    if (info) ui.showFocus(info);
  },
  onOtherClick: () => ui.closeAvatarMenu(),
});

async function refreshHealth() {
  try { modelHealth = await API.health(); }
  catch (e) { modelHealth = { ok: false, models: [], error: '健康检测失败' }; }
}

async function refresh(force = false) {
  try {
    const view = await API.state();
    if (!force && view.revision === lastRevision) return;
    lastRevision = view.revision;
    renderer.setView(view);
    ui.render(view, modelHealth);
    if (view.born && ui.view?.status?.phase === 'error' && !ui.view?.status?.running) {
      ui.toast(view.status.error || '模型调用失败', 'error');
    }
  } catch (e) {
    $('status').textContent = '连接中断';
    $('status').className = 'dead';
  }
}

refreshHealth();
setInterval(refreshHealth, 15000);
refresh(true);
setInterval(refresh, 1000);
