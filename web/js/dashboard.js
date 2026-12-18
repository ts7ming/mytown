function renderPeople(s) {
  $('people-list').innerHTML = s.agents.map(a => `
    <div class="person-card">
      <span class="name font-person" style="color:${a.color}">${a.name}</span>
      <span class="meta">${a.profession_label} · ${a.gender} · ${a.age}岁</span>
      <div class="line">性格 ${a.personality} · 爱好 ${a.hobby_label} · 偏好 ${a.preference_label}</div>
      <div class="line">技能 ${a.skill} · 教育 ${a.education} · 配偶 ${a.spouse_name} · 子女 ${a.children.length}</div>
      <div class="line tagline">${a.alive ? a.task : '已死亡'}</div>
    </div>`).join('');
}

function renderRelations(s) {
  $('relations-list').innerHTML = s.relationships.map(r => `
    <div class="relation-item">
      <span class="relation-badge ${r.type === '婚姻' ? 'marriage' : 'parent'}">${r.type}</span>
      <span class="font-person">${r.a} → ${r.b}</span>
      <span class="tag">${r.detail}</span>
    </div>`).join('') || '<li class="tag">暂无关系</li>';
}

function renderDashboard(s) {
  $('warehouse').innerHTML = s.warehouse.map(r =>
    `<div class="chip"><span class="font-item">${r.label}</span> <b>${r.qty}</b></div>`).join('');

  $('prices').innerHTML = s.prices.map(r => {
    const delta = r.current - r.base;
    const cls = Math.abs(delta) < 0.05 ? '' : delta > 0 ? 'delta-up' : 'delta-down';
    return `<div class="chip"><span class="font-item">${r.label}</span> <b class="${cls}">${r.current.toFixed(1)}</b> <span class="tag">/${r.base}</span></div>`;
  }).join('');

  renderTable($('agents'), ['姓名', '职业', '性别', '年龄', '技能', '教育', '配偶', '饥饿', '行动'],
    s.agents.map(a => [
      a.name, a.profession_label, a.gender, a.age, a.skill, a.education,
      a.spouse_id ? '已婚' : '未婚', hungerCell(a.hunger),
      a.alive ? a.task : { html: `<span class="dead">${a.task}</span>` }
    ]));

  renderTable($('animals'), ['种类', '年龄', '饥饿', '状态'],
    s.animals.map(a => [
      a.kind, a.age, hungerCell(a.hunger),
      a.alive ? '<span class="alive">存活</span>' : '<span class="dead">死亡</span>'
    ]));

  renderTable($('plots'), ['#', '作物', '生长', '水分'],
    s.plots.map(p => [p.id, p.crop || '<span class="tag">空地</span>', `${p.growth}/${p.grow_need}`, p.water]));

  renderTable($('nodes'), ['类型', '产出', '存量'],
    s.resource_nodes.map(n => [n.kind, n.label, `${n.amount}/${n.max_amount}`]));

  $('events').innerHTML = eventItems(s.events) || '<li class="tag">暂无事件</li>';
  $('trades').innerHTML = s.trades.map(t =>
    `<li><span class="t">#${t.tick}</span>${t.side} ${t.item} x${t.qty} @${t.price} = ${t.gold.toFixed(1)}金</li>`
  ).join('') || '<li class="tag">暂无交易</li>';
}
