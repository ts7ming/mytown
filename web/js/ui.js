/* 界面层：只消费视图契约并触发回调，不含网络请求与地图绘制。 */
class UI {
  constructor(handlers = {}) {
    this.handlers = handlers;
    this.view = null;
    this.dialogAgent = null;
    this.adminMode = false;
    this.toastTimer = null;
    this._bind();
  }

  _bind() {
    $('genesis-form').addEventListener('submit', e => {
      e.preventDefault();
      const keyword = $('keyword-input').value.trim();
      if (keyword) this.handlers.onGenerate?.(keyword);
    });
    $('keyword-suggestions').addEventListener('click', e => {
      const btn = e.target.closest('button[data-keyword]');
      if (!btn) return;
      $('keyword-input').value = btn.dataset.keyword;
      this.handlers.onGenerate?.(btn.dataset.keyword);
    });
    $('pause').addEventListener('click', () => this.handlers.onPause?.());
    $('admin-toggle').addEventListener('click', () => {
      this.adminMode = !this.adminMode;
      $('sim-view').hidden = this.adminMode;
      $('admin-view').hidden = !this.adminMode;
      $('admin-toggle').textContent = this.adminMode ? '返回' : '后台';
    });
    $('zoom-in').addEventListener('click', () => this.handlers.onZoom?.(1.2));
    $('zoom-out').addEventListener('click', () => this.handlers.onZoom?.(1 / 1.2));
    $('view-reset').addEventListener('click', () => this.handlers.onReset?.());
    $('focus-target').addEventListener('change', e => this.handlers.onFocusTarget?.(e.target.value));
    $('command-send').addEventListener('click', () => {
      const input = $('command-input');
      const text = input.value.trim();
      if (!text) return;
      input.value = '';
      this.handlers.onCommand?.(text);
    });
    $('command-input').addEventListener('keydown', e => {
      if (e.key === 'Enter') $('command-send').click();
    });
    $('avatar-menu-close').addEventListener('click', () => this.closeAvatarMenu());
    $('avatar-menu-talk').addEventListener('click', () => {
      if (!this.dialogAgent) return;
      const text = $('avatar-menu-text').value.trim();
      if (!text) { this.toast('请输入对话内容', 'error'); return; }
      this.handlers.onTalk?.(this.dialogAgent.id, text);
    });
    $('avatar-menu-follow').addEventListener('click', () => {
      if (this.dialogAgent) this.handlers.onFollow?.(this.dialogAgent);
    });
    $('avatar-menu-text').addEventListener('keydown', e => {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) $('avatar-menu-talk').click();
    });
    document.querySelectorAll('.tab').forEach(button => {
      button.addEventListener('click', () => {
        document.querySelectorAll('.tab').forEach(b => b.classList.remove('active'));
        button.classList.add('active');
        document.querySelectorAll('.tab-content').forEach(c => { c.hidden = true; });
        $('tab-' + button.dataset.tab).hidden = false;
      });
    });
    document.addEventListener('click', e => {
      const modelBtn = e.target.closest('#model-apply');
      if (modelBtn) {
        const input = $('model-input');
        if (input?.value.trim()) this.handlers.onModel?.(input.value.trim());
        return;
      }
      const person = e.target.closest('[data-focus-agent]');
      if (person) this.handlers.onFocusAgent?.(Number(person.dataset.focusAgent));
    });
  }

  toast(message, type = '') {
    const box = $('map-toast');
    box.textContent = message;
    box.className = 'map-toast' + (type ? ' ' + type : '');
    box.hidden = false;
    clearTimeout(this.toastTimer);
    this.toastTimer = setTimeout(() => { box.hidden = true; }, 3800);
  }

  showFocus({ title, desc, tag }) {
    const card = $('focus-card');
    card.innerHTML = `<button class="focus-close" type="button">×</button>
      <div class="title">${esc(title)}</div>
      <div class="desc">${esc(desc)}</div>
      <span class="tag">${esc(tag || '')}</span>`;
    card.hidden = false;
    card.querySelector('.focus-close').onclick = () => { card.hidden = true; };
  }

  openAvatarMenu(agent) {
    this.dialogAgent = agent;
    $('avatar-menu').hidden = false;
    $('avatar-menu-title').textContent = `与 ${agent.name} 交谈`;
    $('avatar-menu-meta').textContent = `${agent.role_label} · ${agent.task || '暂无任务'}`;
    $('avatar-menu-text').value = '';
    this._refreshAvatarMenu();
    $('avatar-menu-text').focus();
  }

  closeAvatarMenu() {
    $('avatar-menu').hidden = true;
    this.dialogAgent = null;
  }

  _refreshAvatarMenu() {
    if (!this.dialogAgent || $('avatar-menu').hidden || !this.view) return;
    const name = this.dialogAgent.name;
    const rows = (this.view.feed.dialogues || [])
      .filter(d => d.speaker === name || d.listener === name).slice(-10);
    $('avatar-menu-log').innerHTML = rows.map(d =>
      `<div class="chat-line"><span class="when">#${d.tick}</span>
       <span class="who">${esc(d.speaker)}</span>${esc(d.text)}</div>`
    ).join('') || '<div class="tag">还没有对话</div>';
  }

  showGenesisStatus(message, type = '') {
    const box = $('genesis-status');
    box.className = 'genesis-status' + (type ? ' ' + type : '');
    box.textContent = message;
    $('genesis-submit').disabled = (type === 'busy');
  }

  renderGenesis(view, health) {
    const busy = view.status.phase === 'generating';
    this.showGenesisStatus(
      busy ? '世界之魂正在推演地形、资源、气候与镇长…这可能需要几十秒到几分钟，请耐心等待。'
           : (view.status.error || ''),
      busy ? 'busy' : (view.status.error ? 'error' : '')
    );
    $('genesis-health').textContent = health?.ok
      ? `Ollama 已连接 · 当前模型 ${health.current}`
      : `Ollama 未连接（${health?.error || '未知'}）· 请先启动本地 Ollama 并拉取模型`;
    const keywords = view.status.suggested_keywords || [];
    const html = keywords.map(k => `<button class="chip-btn" type="button" data-keyword="${esc(k)}" ${busy ? 'disabled' : ''}>${esc(k)}</button>`).join('');
    if ($('keyword-suggestions').dataset.sig !== html) {
      $('keyword-suggestions').innerHTML = html;
      $('keyword-suggestions').dataset.sig = html;
    }
  }

  render(view, health) {
    this.view = view;
    const born = view.born && view.map;
    $('genesis').hidden = born;
    $('sim-view').hidden = !born || this.adminMode;
    $('admin-view').hidden = !born || !this.adminMode;

    if (!born) {
      this.renderGenesis(view, health);
      return;
    }
    const hud = view.hud;
    const status = view.status;
    $('world-name').textContent = hud.world_name;
    $('tick').textContent = hud.tick;
    $('game-time').textContent = hud.game_time;
    $('season').textContent = hud.season;
    $('weather').textContent = hud.weather;
    $('population').textContent = hud.population;
    $('mayor').textContent = hud.mayor_name;
    $('status').textContent = status.phase === 'thinking' ? '推演中…'
      : status.phase === 'error' ? '模型异常' : (status.running ? '运行中' : '已暂停');
    $('status').className = status.phase === 'error' ? 'dead' : 'alive';
    $('status').title = `模型 ${status.model}｜上次 tick ${status.last_tick_seconds}s`
      + (status.error ? `｜${status.error}` : '');
    $('pause').textContent = status.running ? '暂停' : '恢复';
    $('pause').className = status.running ? '' : 'paused';
    $('directive-text').textContent = hud.directive || '镇长尚未发布纲领。';

    $('legend').innerHTML = Object.entries(view.map.legend || FALLBACK_PALETTE)
      .map(([code, info]) => `<span><i style="background:${info.color}"></i>${esc(info.label)}</span>`).join('');

    const places = view.map.places || [];
    const focusHtml = ['<option value="">选择场所</option>']
      .concat(places.map(p => `<option value="place:${p.id}">${esc(p.label)}</option>`)).join('');
    const select = $('focus-target');
    if (select.dataset.sig !== focusHtml) {
      select.value = select.value && places.some(p => 'place:' + p.id === select.value) ? select.value : '';
      select.innerHTML = focusHtml;
      select.dataset.sig = focusHtml;
    }

    $('side-events').innerHTML = (view.feed.events || []).slice(0, 20).map(e =>
      `<li><span class="t">#${e.tick}</span><span class="who">${esc(e.who)}</span>`
      + `${esc(e.action)}：${esc(e.detail)}</li>`
    ).join('') || '<li class="tag">暂无事件</li>';

    $('people-list').innerHTML = (view.actors || []).filter(a => !a.is_user).map(a =>
      `<div class="person-card" data-focus-agent="${a.id}">
        <span class="name">${esc(a.name)}</span><span class="meta">${esc(a.role_label)}</span>
        <div class="line">${esc(a.task || '正在观察环境')}</div>
        <div class="line tagline">${esc(a.thought || '')}</div>
      </div>`
    ).join('') || '<div class="tag">暂无居民</div>';

    $('relations-list').innerHTML = (view.relations || []).map(r =>
      `<div class="relation-item"><span class="relation-badge">${esc(r.type)}</span>
       <span>${esc(r.a)} · ${esc(r.b)}</span><span class="muted">${esc(r.detail || '')}</span></div>`
    ).join('') || '<div class="tag">暂无关系记录</div>';

    $('thoughts-list').innerHTML = (status.thoughts || []).slice(0, 20).map(t =>
      `<div class="thought-card"><div class="thought-head">#${t.tick} ${esc(t.soul)} · ${esc(t.agent)}</div>
       <div class="thought-reason">${esc(t.thought)}</div>
       <div class="thought-thinking">${t.model} · ${t.seconds}s</div></div>`
    ).join('') || '<div class="tag">暂无思考记录</div>';

    if (document.activeElement?.id !== 'model-input') this._renderAdmin(view, health);
    this._refreshAvatarMenu();
  }

  _renderAdmin(view, health) {
    const status = view.status;
    $('model-panel').innerHTML = `
      <div class="model-row">
        <label>Ollama 模型 <input id="model-input" value="${esc(status.model)}"></label>
        <button id="model-apply" type="button">应用</button>
      </div>
      <div class="small ${health?.ok ? 'alive' : 'dead'}">
        ${health?.ok ? '已连接 ' + esc(health.base_url) : '未连接 ' + esc(health?.error || '')}
      </div>
      <div class="small">可用模型：${esc((health?.models || []).join('、') || '无')}</div>
      <div class="small">阶段：${esc(status.phase)} ${status.error ? '｜' + esc(status.error) : ''}</div>`;

    $('world-brief').innerHTML = `
      <p>${esc(view.hud.summary)}</p>
      <p class="small muted">关键词：${esc(view.hud.keyword)}｜气候规律：${esc(view.hud.climate_rules)}</p>`;

    $('agents').innerHTML = '<tr><th>ID</th><th>姓名</th><th>职业</th><th>任务</th><th>坐标</th><th>心情</th></tr>'
      + renderTable(view.actors, [
        ['id'], ['name'], ['role_label'], ['task'],
        [null, '坐标', (_, a) => `(${a.x},${a.y})`], ['mood'],
      ]);

    $('places').innerHTML = '<tr><th>场所</th><th>类型</th><th>坐标</th><th>说明</th></tr>'
      + renderTable(view.map.places, [
        ['label'], ['kind'], [null, '坐标', (_, p) => `(${p.x},${p.y})`], ['desc'],
      ]);
    $('projects').innerHTML = '<tr><th>工程</th><th>状态</th><th>进度</th></tr>'
      + renderTable(view.map.projects, [['label'], ['status'], ['progress']]);

    $('resources').innerHTML = '<tr><th>资源</th><th>产出</th><th>余量</th><th>坐标</th></tr>'
      + renderTable(view.map.resources, [
        ['kind'], ['item'], ['amount'], [null, '坐标', (_, r) => `(${r.x},${r.y})`],
      ]);

    $('dialogues').innerHTML = (view.feed.dialogues || []).slice(-30).reverse().map(d =>
      `<li><span class="t">#${d.tick}</span><span class="who">${esc(d.speaker)}→${esc(d.listener)}</span>${esc(d.text)}</li>`
    ).join('') || '<li class="tag">暂无对话</li>';

    $('events').innerHTML = (view.feed.events || []).slice(0, 40).map(e =>
      `<li><span class="t">#${e.tick}</span><span class="who">${esc(e.who)}</span>${esc(e.action)}：${esc(e.detail)}</li>`
    ).join('') || '<li class="tag">暂无事件</li>';

    $('thoughts').innerHTML = (status.thoughts || []).map(t =>
      `<li><span class="t">#${t.tick} ${esc(t.soul)}/${esc(t.agent)}</span>${esc(t.thought)}</li>`
    ).join('') || '<li class="tag">暂无思考</li>';
  }
}
