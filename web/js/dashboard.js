function renderPeople(s) {
  $('people-list').innerHTML = s.agents.map(a => {
    const bag = Object.entries(a.inventory || {}).filter(([, qty]) => qty > 0)
      .map(([item, qty]) => `${esc(a.inventory_label?.[item] || item)}x${qty}`).join('、') || '空';
    return `
    <div class="person-card" data-focus-x="${a.x}" data-focus-y="${a.y}" data-focus-name="${esc(a.name)}" data-focus-desc="${esc(a.bio)}" data-focus-tag="${esc(a.role_label)} · ${esc(a.task)}">
      <span class="name font-person" style="color:${a.color}">${esc(a.name)}</span>
      <span class="meta">${esc(a.role_label)} · ${a.gender} · ${a.age}岁 · ${esc(a.behavior_mode || a.mind?.soul || 'rule')}</span>
      <div class="line">性格 ${esc(a.personality)} · 爱好 ${esc(a.hobby_label)} · 偏好 ${esc(a.preference_label)}</div>
      <div class="line">技能 ${a.skill} · 教育 ${a.education} · 配偶 ${esc(a.spouse_name)} · 子女 ${a.children.length}</div>
      <div class="line">私财 ${Number(a.gold).toFixed(0)} 金 · 住所 ${esc(a.house_label)} · 背包 ${bag}</div>
      <div class="line tagline">${a.alive ? esc(a.task) : '已死亡'}</div>
    </div>`;
  }).join('');
}

function renderModelPanel(s, health) {
  const box = $('model-panel');
  if (!box) return;
  const model = s.ollama_model || '';
  const souls = s.souls || [];
  const assigned = s.agent_souls || {};
  const signature = JSON.stringify([model, souls, assigned, health?.models, health?.ok]);
  if (box.dataset.signature === signature) return;
  box.dataset.signature = signature;

  const status = !health ? '检测中…' : health.ok ? '正常' : '不可用';
  const statusClass = health?.ok ? 'alive' : 'dead';
  const options = (health?.models || []).map(m => `<option value="${esc(m)}"></option>`).join('');
  const rows = (s.agents || []).map(a => {
    const current = assigned[String(a.id)] || 'rule';
    const selects = souls.map(name =>
      `<option value="${esc(name)}"${name === current ? ' selected' : ''}>${esc(name)}</option>`
    ).join('');
    const meta = (a.mind?.decision?.metadata) || {};
    const effective = meta.ollama ? 'Ollama' : meta.fallback ? '回退 Rule' : 'Rule';
    return `<tr>
      <td>${esc(a.name)}</td><td>${esc(a.role_label)}</td>
      <td><select data-soul-agent="${a.id}">${selects}</select></td>
      <td class="tag" data-effective-agent="${a.id}">${effective}</td>
      <td class="tag">${a.alive ? '在世' : '已故'}</td>
    </tr>`;
  }).join('');

  const missing = health?.ok && model && !(health.models || []).includes(model)
    ? `<span class="dead">警告：模型 ${esc(model)} 未安装</span>` : '';
  box.innerHTML = `
    <div class="model-row">
      <span>服务 <b class="${statusClass}">${status}</b></span>
      <label>模型 <input id="model-input" list="model-options" value="${esc(model)}" placeholder="输入或选择模型"></label>
      <datalist id="model-options">${options}</datalist>
      <button id="model-apply" type="button">应用模型</button>
      <button id="souls-ollama" type="button">全员 Ollama</button>
      <button id="souls-rule" type="button">全员 Rule</button>
      <span class="tag">${health?.error ? esc(health.error) : `当前：${esc(model || '未设置')}`}</span>
      ${missing}
    </div>
    <div class="model-row" id="model-effective">
      默认灵魂：<b>${esc(s.default_soul || 'rule')}</b>
      · 实际 Ollama 决策：<b>${Number(s.ollama_active) || 0}</b>
      · 规则回退：<b>${Number(s.ollama_fallback) || 0}</b>
    </div>
    <table class="soul-table"><thead><tr><th>居民</th><th>职业</th><th>灵魂</th><th>最近决策</th><th>状态</th></tr></thead><tbody>${rows}</tbody></table>`;
  updateEffectiveStats(s);
}

function updateEffectiveStats(s) {
  const box = $('model-effective');
  if (!box) return;
  box.innerHTML = `默认灵魂：<b>${esc(s.default_soul || 'rule')}</b>
    · 实际 Ollama 决策：<b>${Number(s.ollama_active) || 0}</b>
    · 规则回退：<b>${Number(s.ollama_fallback) || 0}</b>`;
  (s.agents || []).forEach(a => {
    const cell = document.querySelector(`[data-effective-agent="${a.id}"]`);
    if (!cell) return;
    const meta = (a.mind?.decision?.metadata) || {};
    cell.textContent = meta.ollama ? 'Ollama' : meta.fallback ? '回退 Rule' : 'Rule';
  });
}

function renderRelations(s) {
  $('relations-list').innerHTML = s.relationships.map(r => `
    <div class="relation-item">
      <span class="relation-badge ${r.type === '婚姻' ? 'marriage' : 'parent'}">${r.type}</span>
      <span class="font-person">${r.a} → ${r.b}</span>
      <span class="tag">${r.detail}</span>
    </div>`).join('') || '<li class="tag">暂无关系</li>';
}

function renderThoughts(s) {
  const rows = [];
  s.agents.forEach(a => {
    (a.mind?.thoughts || []).forEach(t => rows.push({ ...t, name: a.name, color: a.color }));
  });
  rows.sort((a, b) => b.id - a.id);
  const box = $('thoughts-list');
  box.replaceChildren();
  if (!rows.length) {
    box.innerHTML = '<div class="tag">暂无思考记录</div>';
    return;
  }
  rows.slice(0, 30).forEach(t => {
    const card = document.createElement('div');
    card.className = 'thought-card';
    const head = document.createElement('div');
    head.className = 'thought-head';
    const name = document.createElement('span');
    name.className = 'font-person';
    name.style.color = t.color;
    name.textContent = t.name;
    const meta = document.createElement('span');
    meta.className = 'tag';
    meta.textContent = ` #${t.tick} · ${t.action}${t.target ? ' → ' + t.target : ''}`;
    head.append(name, meta);
    const reason = document.createElement('div');
    reason.className = 'thought-reason';
    reason.textContent = t.reason || '无说明';
    const thinking = document.createElement('div');
    thinking.className = 'thought-thinking';
    thinking.textContent = t.thinking || '';
    const model = document.createElement('div');
    model.className = 'tag';
    model.textContent = `${t.model ? '模型 ' + t.model + ' · ' : ''}置信 ${Number(t.confidence).toFixed(2)}`;
    card.append(head, reason, thinking, model);
    box.appendChild(card);
  });
}

function renderDashboard(s) {
  $('warehouse').innerHTML = s.warehouse.map(r =>
    `<div class="chip"><span class="font-item">${r.label}</span> <b>${r.qty}</b></div>`).join('');

  $('prices').innerHTML = s.prices.map(r => {
    const delta = r.current - r.base;
    const cls = Math.abs(delta) < 0.05 ? '' : delta > 0 ? 'delta-up' : 'delta-down';
    return `<div class="chip"><span class="font-item">${r.label}</span> <b class="${cls}">${r.current.toFixed(1)}</b> <span class="tag">/${r.base}</span></div>`;
  }).join('');

  renderTable($('requests'), ['#', '发起者', '发起职业', '对象', '类型', '需求', '状态', '原因'],
    (s.requests || []).map(r => [
      r.tick, esc(r.requester_name || ''), esc(r.profession), esc(r.target_profession),
      r.kind === 'labor' ? '人手' : '资源',
      `${esc(r.item_label)} x${r.qty}`,
      r.status === 'open' ? '<span class="alive">待响应</span>' : '<span class="tag">已满足</span>',
      esc(r.reason || ''),
    ]));

  $('science').innerHTML = `<div class="chip"><span>科研点</span> <b>${Number(s.science) || 0}</b></div>`;
  renderTable($('facilities'), ['场所', '类型', '等级', '分店', '坐标', '产量系数'],
    (s.facilities || []).map(f => [
      esc(f.label), esc(f.kind), f.level, f.branch ? '是' : '本店',
      `${f.x},${f.y}`, Number(f.multiplier).toFixed(2),
    ]));
  renderTable($('projects'), ['#', '工地', '类型', '负责人', '进度', '状态', '开工'],
    (s.projects || []).map(p => [
      p.id, esc(p.label), p.kind === 'bridge' ? '修桥' : '开荒',
      esc(p.worker_name), `${p.progress}/${p.required}`,
      p.status === 'active' ? '<span class="alive">施工中</span>' : '<span class="tag">完成</span>',
      p.created_tick,
    ]));

  renderTable($('plans'), ['居民', '阶段', '步骤', '进度', '来源', '生成于'],
    (s.plans || []).map(p => [
      esc(p.agent_name), esc(p.steps?.[Math.min(p.step_index, p.steps.length - 1)]?.horizon || '-'),
      p.steps?.length || 0, `${p.step_index}/${p.steps?.length || 0}`,
      esc(p.source), '#' + p.created_tick,
    ]));

  renderTable($('agents'), ['姓名', '职业', '模式', '性别', '年龄', '技能', '教育', '金币', '住所', '饥饿', '行动'],
    s.agents.map(a => [
      esc(a.name), esc(a.role_label), esc(a.behavior_mode || 'rule'),
      a.gender, a.age, a.skill, a.education,
      Number(a.gold).toFixed(0), esc(a.house_label), hungerCell(a.hunger),
      a.alive ? esc(a.task) : { html: `<span class="dead">${esc(a.task)}</span>` }
    ]));
  const agentRows = $('agents').querySelectorAll('tbody tr');
  s.agents.forEach((a, index) => {
    const tr = agentRows[index];
    if (!tr) return;
    tr.dataset.focusX = a.x;
    tr.dataset.focusY = a.y;
    tr.dataset.focusName = a.name;
    tr.dataset.focusDesc = a.bio;
    tr.dataset.focusTag = `${a.role_label} · ${a.task}`;
  });

  renderTable($('animals'), ['种类', '年龄', '饥饿', '状态'],
    s.animals.map(a => [
      a.kind, a.age, hungerCell(a.hunger),
      a.alive ? '<span class="alive">存活</span>' : '<span class="dead">死亡</span>'
    ]));

  renderTable($('plots'), ['#', '作物', '生长', '水分'],
    s.plots.map(p => [p.id, p.crop || '<span class="tag">空地</span>', `${p.growth}/${p.grow_need}`, p.water]));

  renderTable($('nodes'), ['类型', '产出', '存量', '坐标'],
    s.resource_nodes.map(n => [
      n.kind, n.label, `${n.amount}/${n.max_amount}`, `${Math.round(n.x)},${Math.round(n.y)}`,
    ]));

  $('events').innerHTML = eventItems(s.events) || '<li class="tag">暂无事件</li>';
  $('trades').innerHTML = s.trades.map(t =>
    `<li><span class="t">#${t.tick}</span>${t.side} ${t.item} x${t.qty} @${t.price} = ${t.gold.toFixed(1)}金</li>`
  ).join('') || '<li class="tag">暂无交易</li>';
}
