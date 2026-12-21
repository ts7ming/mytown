class MapView {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.ctx.imageSmoothingEnabled = false;
    this.state = null;
    this.display = {};
    this.placed = [];
    this.labels = [];
    this.frame = 0;
    this.camera = { x: 24, y: 9, zoom: 1 };
    this.centerSet = false;
    this.tool = null;
    this.onToolClick = null;
    this.terrain = null;
    this.reservedSet = new Set();
    this.riverSet = new Set();
    this.bridgeSuggestions = [];
    this.routes = new Map();
    this.dragging = null;
    this.suppressClick = false;
    this.focusCard = $('focus-card') || this.createFocusCard();
    this.tooltip = $('tooltip') || this.createTooltip();
    canvas.addEventListener('mousemove', e => this.onMove(e));
    canvas.addEventListener('mouseleave', () => { this.tooltip.hidden = true; });
    canvas.addEventListener('pointerdown', e => this.onPointerDown(e));
    window.addEventListener('pointermove', e => this.onPointerMove(e));
    window.addEventListener('pointerup', e => this.onPointerUp(e));
    canvas.addEventListener('click', e => this.onClick(e));
    canvas.addEventListener('wheel', e => this.onWheel(e), { passive: false });
    requestAnimationFrame(() => this.draw());
  }

  createFocusCard() {
    const el = document.createElement('div');
    el.id = 'focus-card';
    el.className = 'focus-card';
    el.hidden = true;
    const close = document.createElement('button');
    close.className = 'focus-close';
    close.type = 'button';
    close.textContent = '×';
    close.onclick = () => { el.hidden = true; };
    el.appendChild(close);
    document.querySelector('.canvas-wrap')?.appendChild(el);
    return el;
  }

  createTooltip() {
    const el = document.createElement('div');
    el.id = 'tooltip';
    el.className = 'tooltip';
    el.hidden = true;
    document.body.appendChild(el);
    return el;
  }

  setState(state) {
    this.state = state;
    this.terrain = state.map.terrain || null;
    this.reservedSet = new Set((this.terrain?.reserved || []).map(p => p[0] + ',' + p[1]));
    this.riverSet = new Set((state.map.river_tiles || []).map(p => p.x + ',' + p.y));
    this.bridgeSuggestions = state.map.bridge_suggestions || [];
    if (!this.centerSet && state.map.center) {
      this.camera.x = Number(state.map.center.x);
      this.camera.y = Number(state.map.center.y) + 1;
      this.centerSet = true;
    }
    this.clampCamera();
    this.syncRoutes();
  }

  tilePx() {
    return Math.max(8, Math.round(32 * this.camera.zoom));
  }

  geometry() {
    const cs = this.tilePx();
    const ox = Math.round(this.canvas.width / 2 - this.camera.x * cs);
    const oy = Math.round(this.canvas.height / 2 - this.camera.y * cs);
    return { cs, ox, oy, X: x => ox + x * cs + cs / 2, Y: y => oy + y * cs + cs / 2 };
  }

  clampCamera() {
    const limit = 1024;
    this.camera.x = Math.max(-limit, Math.min(limit, this.camera.x));
    this.camera.y = Math.max(-limit, Math.min(limit, this.camera.y));
  }

  focusOn(x, y) {
    this.camera.x = Number(x);
    this.camera.y = Number(y);
    this.clampCamera();
  }

  screenToWorld(mx, my, geom) {
    return {
      x: (mx - geom.ox - geom.cs / 2) / geom.cs,
      y: (my - geom.oy - geom.cs / 2) / geom.cs,
    };
  }

  zoomBy(factor, mx = this.canvas.width / 2, my = this.canvas.height / 2) {
    if (!this.state) return;
    const before = this.screenToWorld(mx, my, this.geometry());
    this.camera.zoom = Math.max(0.5, Math.min(2.2, this.camera.zoom * factor));
    const after = this.screenToWorld(mx, my, this.geometry());
    this.camera.x += before.x - after.x;
    this.camera.y += before.y - after.y;
    this.clampCamera();
  }

  pick(event) {
    if (!this.state) return null;
    const rect = this.canvas.getBoundingClientRect();
    const mx = (event.clientX - rect.left) * this.canvas.width / rect.width;
    const my = (event.clientY - rect.top) * this.canvas.height / rect.height;
    const { cs, X, Y } = this.geometry();
    const hit = (x, y, rx, ry) => Math.abs(mx - x) <= rx && Math.abs(my - y) <= ry;

    for (const a of [...this.state.agents].reverse()) {
      if (!a.alive) continue;
      const d = this.display['a' + a.id] || a;
      if (hit(X(d.x), Y(d.y), cs * 0.4, cs * 0.5)) {
        return {
          x: d.x, y: d.y, agent: a,
          content: {
            title: a.name, titleClass: 'font-person',
            desc: a.bio, tag: `${a.role_label} · ${a.task}`,
          },
        };
      }
    }
    for (const a of [...this.state.animals].reverse()) {
      if (!a.alive) continue;
      const d = this.display['n' + a.id] || a;
      if (hit(X(d.x), Y(d.y), cs * 0.28, cs * 0.34)) {
        return {
          x: d.x, y: d.y,
          content: {
            title: a.kind, titleClass: 'font-person',
            desc: `${a.age} 岁，饥饿 ${Math.round(a.hunger)}。`, tag: '牧场动物',
          },
        };
      }
    }
    for (const node of this.state.resource_nodes || []) {
      if (hit(X(node.x + 0.75), Y(node.y + 0.75), cs * 0.3, cs * 0.3)) {
        return {
          x: node.x + 0.5, y: node.y + 0.5,
          content: {
            title: node.label || node.kind, titleClass: 'font-item',
            desc: `${node.desc || '野外资源点'}（${node.x}, ${node.y}）`,
            tag: `资源点 · 存量 ${node.amount}/${node.max_amount}`,
          },
        };
      }
    }
    for (const house of this.state.map.houses || []) {
      const dx = Math.abs(mx - X(house.x + 0.5)) / cs;
      const dy = Math.abs(my - Y(house.y + 0.5)) / cs;
      if (Math.max(dx, dy) <= 0.7) {
        return {
          x: house.x + 0.5, y: house.y + 0.5,
          content: {
            title: house.label, titleClass: 'font-place',
            desc: `住户 ${(house.members || []).map(m => m.name).join('、') || '暂无'}。家庭物品存放在这里。`,
            tag: '私人住宅', people: house.members || [],
          },
        };
      }
    }
    let nearest = null;
    let nearestDist = Infinity;
    for (const loc of this.state.map.locations) {
      const dx = Math.abs(mx - X(loc.x + 0.5)) / cs;
      const dy = Math.abs(my - Y(loc.y + 0.5)) / cs;
      const dist = Math.max(dx, dy);
      if (dist <= 1 && dist < nearestDist) {
        nearest = loc;
        nearestDist = dist;
      }
    }
    if (nearest) {
      const here = (this.state.agents || []).filter(a => {
        if (!a.alive) return false;
        const d = this.display['a' + a.id] || a;
        return Math.round(d.x) === nearest.x && Math.round(d.y) === nearest.y;
      }).map(a => ({ id: a.id, name: a.name }));
      return {
        x: nearest.x + 0.5, y: nearest.y + 0.5,
        content: {
          title: nearest.label, titleClass: 'font-place',
          desc: nearest.desc || '暂无介绍。', tag: '场所', people: here,
        },
      };
    }
    return null;
  }

  onMove(event) {
    const picked = this.pick(event);
    if (!picked) {
      this.tooltip.hidden = true;
      return;
    }
    const { content } = picked;
    const title = document.createElement('div');
    title.className = 'title ' + (content.titleClass || '');
    title.textContent = content.title;
    const desc = document.createElement('div');
    desc.className = 'desc';
    desc.textContent = content.desc || '';
    const tag = document.createElement('div');
    tag.className = 'tag';
    tag.textContent = content.tag || '';
    this.tooltip.replaceChildren(title, desc, tag);
    this.tooltip.hidden = false;
    const left = Math.max(8, Math.min(event.clientX + 14, window.innerWidth - 300));
    const top = Math.max(8, Math.min(event.clientY + 14, window.innerHeight - 150));
    this.tooltip.style.left = left + 'px';
    this.tooltip.style.top = top + 'px';
  }

  onPointerDown(event) {
    if (event.button !== 0) return;
    this.dragging = {
      x: event.clientX, y: event.clientY,
      cameraX: this.camera.x, cameraY: this.camera.y, moved: false,
    };
    this.canvas.style.cursor = 'grabbing';
  }

  onPointerMove(event) {
    if (!this.dragging) return;
    const dxScreen = event.clientX - this.dragging.x;
    const dyScreen = event.clientY - this.dragging.y;
    if (Math.abs(dxScreen) + Math.abs(dyScreen) > 4) this.dragging.moved = true;
    const rect = this.canvas.getBoundingClientRect();
    const dx = dxScreen * this.canvas.width / rect.width / this.tilePx();
    const dy = dyScreen * this.canvas.height / rect.height / this.tilePx();
    this.camera.x = this.dragging.cameraX - dx;
    this.camera.y = this.dragging.cameraY - dy;
    this.clampCamera();
    this.tooltip.hidden = true;
  }

  onPointerUp() {
    if (!this.dragging) return;
    this.suppressClick = this.dragging.moved;
    this.dragging = null;
    this.canvas.style.cursor = 'grab';
    if (this.suppressClick) setTimeout(() => { this.suppressClick = false; }, 0);
  }

  eventWorld(event) {
    const rect = this.canvas.getBoundingClientRect();
    const mx = (event.clientX - rect.left) * this.canvas.width / rect.width;
    const my = (event.clientY - rect.top) * this.canvas.height / rect.height;
    return this.screenToWorld(mx, my, this.geometry());
  }

  onClick(event) {
    if (this.suppressClick) return;
    if (this.tool && this.onToolClick) {
      if (this.onOtherClick) this.onOtherClick();
      const world = this.eventWorld(event);
      this.onToolClick(this.tool, Math.round(world.x), Math.round(world.y));
      return;
    }
    const picked = this.pick(event);
    if (!picked) {
      this.focusCard.hidden = true;
      if (this.onMapClick) {
        const world = this.eventWorld(event);
        this.onMapClick(Math.round(world.x), Math.round(world.y));
      }
      return;
    }
    if (picked.agent && !picked.agent.is_user && this.onAgentClick) {
      this.onAgentClick(picked.agent);
      return;
    }
    if (this.onOtherClick) this.onOtherClick();
    this.focusOn(picked.x, picked.y);
    this.showFocus(picked.content);
  }

  onWheel(event) {
    if (!this.state) return;
    event.preventDefault();
    const rect = this.canvas.getBoundingClientRect();
    const mx = (event.clientX - rect.left) * this.canvas.width / rect.width;
    const my = (event.clientY - rect.top) * this.canvas.height / rect.height;
    this.zoomBy(event.deltaY < 0 ? 1.12 : 0.89, mx, my);
  }

  showFocus(content) {
    const close = this.focusCard.querySelector('.focus-close');
    this.focusCard.replaceChildren();
    const title = document.createElement('div');
    title.className = 'title ' + (content.titleClass || '');
    title.textContent = content.title;
    const desc = document.createElement('div');
    desc.className = 'desc';
    desc.textContent = content.desc || '';
    const tag = document.createElement('div');
    tag.className = 'tag';
    tag.textContent = content.tag || '';
    this.focusCard.append(title, desc, tag);
    if (content.people?.length) {
      const block = document.createElement('div');
      block.className = 'focus-people';
      const label = document.createElement('div');
      label.className = 'people-title';
      label.textContent = '此处的人物';
      block.appendChild(label);
      content.people.forEach(person => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'focus-person';
        button.dataset.focusAgent = person.id;
        button.textContent = person.name;
        block.appendChild(button);
      });
      this.focusCard.appendChild(block);
    }
    this.focusCard.append(close);
    this.focusCard.hidden = false;
  }

  syncRoutes() {
    const active = new Set();
    const entities = [...(this.state.agents || []), ...(this.state.animals || [])];
    for (const entity of entities) {
      if (!entity.alive || !entity.travel_ticks || !entity.travel_path?.length) continue;
      const key = (entity.kind ? 'n' : 'a') + entity.id;
      active.add(key);
      const path = entity.travel_path.map(p => [Number(p[0]), Number(p[1])]);
      const target = `${entity.target_x},${entity.target_y}`;
      const index = Math.max(0, Math.min(path.length - 1, Number(entity.travel_index) || 0));
      const existing = this.routes.get(key);
      if (existing?.target === target && existing.path[0]?.[0] === path[0][0]
        && existing.path[0]?.[1] === path[0][1]) {
        existing.index = index;
        continue;
      }
      const route = { path, cursor: index, index, target };
      this.routes.set(key, route);
      const d = this.display[key];
      if (!d) {
        this.display[key] = { x: path[index][0], y: path[index][1] };
        continue;
      }
      let nearest = -1;
      let best = Infinity;
      path.forEach((p, i) => {
        const dist = Math.abs(d.x - p[0]) + Math.abs(d.y - p[1]);
        if (dist < best) { best = dist; nearest = i; }
      });
      if (best <= 1.5) {
        route.cursor = nearest;
        d.x = path[nearest][0];
        d.y = path[nearest][1];
      } else {
        route.cursor = index;
        this.display[key] = { x: path[index][0], y: path[index][1] };
      }
    }
    for (const key of [...this.routes.keys()]) {
      if (!active.has(key)) this.routes.delete(key);
    }
  }

  followRoute(key, entity) {
    const route = this.routes.get(key);
    if (!route) {
      return this.lerp(key, entity.x, entity.y);
    }
    if (route.cursor + 1 >= route.path.length) {
      const last = route.path[route.path.length - 1];
      return this.lerp(key, last[0], last[1]);
    }
    const d = this.display[key] || { x: route.path[0][0], y: route.path[0][1] };
    const next = route.path[route.cursor + 1];
    const dx = next[0] - d.x;
    const dy = next[1] - d.y;
    const step = 0.35;
    if (Math.max(Math.abs(dx), Math.abs(dy)) <= step) {
      d.x = next[0];
      d.y = next[1];
      route.cursor += 1;
    } else {
      d.x += Math.sign(dx) * step;
      d.y += Math.sign(dy) * step;
    }
    this.display[key] = d;
    return d;
  }

  lerp(key, x, y) {
    const d = this.display[key] || { x, y };
    d.x += (x - d.x) * 0.18;
    d.y += (y - d.y) * 0.18;
    this.display[key] = d;
    return d;
  }

  hash(x, y, salt = 0) {
    let n = Math.imul(x + 17, 374761393) + Math.imul(y + 31, 668265263) + Math.imul(salt + 1, 2246822519);
    n = (n ^ (n >>> 13)) >>> 0;
    n = Math.imul(n, 1274126177) >>> 0;
    return ((n ^ (n >>> 16)) >>> 0) / 4294967296;
  }

  hash2(x, y, seed) {
    let n = (Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(seed, 2246822519)) >>> 0;
    n = Math.imul(n ^ (n >>> 13), 1274126177) >>> 0;
    return ((n ^ (n >>> 16)) >>> 0) / 4294967296;
  }

  valueNoise(x, y, scale, seed) {
    const fx = x / scale, fy = y / scale;
    const x0 = Math.floor(fx), y0 = Math.floor(fy);
    const tx = fx - x0, ty = fy - y0;
    const sx = tx * tx * (3 - 2 * tx), sy = ty * ty * (3 - 2 * ty);
    const a = this.hash2(x0, y0, seed), b = this.hash2(x0 + 1, y0, seed);
    const c = this.hash2(x0, y0 + 1, seed), d = this.hash2(x0 + 1, y0 + 1, seed);
    const top = a + (b - a) * sx, bottom = c + (d - c) * sx;
    return top + (bottom - top) * sy;
  }

  fbm(x, y, seed) {
    return this.valueNoise(x, y, 26, seed) * 0.55
      + this.valueNoise(x, y, 11, seed + 17) * 0.30
      + this.valueNoise(x, y, 4, seed + 31) * 0.15;
  }

  terrainKind(x, y) {
    if (!this.terrain) return 'plain';
    if (this.reservedSet.has(x + ',' + y)) return 'plain';
    if (this.riverSet.has(x + ',' + y)) return 'water';
    const h = this.fbm(x, y, this.terrain.seed);
    if (h < this.terrain.water_line) return 'water';
    if (h > this.terrain.rock_line) return 'rock';
    if (h > this.terrain.forest_line) return 'forest';
    return 'plain';
  }

  palette(season) {
    const palettes = {
      '春': { grass: ['#7ec850', '#72bd45', '#8ad45c'], light: '#a5e07a', path: '#d8c39a', edge: '#b9a47c', soil: '#8b5a2b', crop: '#4faa3a', tree: '#2f7d32', leaf: '#48a34b', water: '#4d9de0', rock: '#929aa3', forest: '#4f9c3f', forestLeaf: '#2f6b2f' },
      '夏': { grass: ['#6fbf45', '#64b23c', '#7dcc52'], light: '#9bdc6c', path: '#d2bd90', edge: '#b29f75', soil: '#805027', crop: '#3f9c34', tree: '#276d2c', leaf: '#3d963e', water: '#3f96d8', rock: '#89929c', forest: '#4a9136', forestLeaf: '#27652b' },
      '秋': { grass: ['#b6a44e', '#a89542', '#c4b45c'], light: '#d8c878', path: '#cbb58c', edge: '#a99068', soil: '#734523', crop: '#a8862c', tree: '#8a6a2b', leaf: '#c28a35', water: '#4b8fbe', rock: '#8a8377', forest: '#9a7b32', forestLeaf: '#6e5a26' },
      '冬': { grass: ['#dfe8e4', '#e8efec', '#d3ded9'], light: '#ffffff', path: '#c8d2d0', edge: '#aebbb8', soil: '#6b5b4d', crop: '#7d9a72', tree: '#5c6b60', leaf: '#82958a', water: '#79b4d6', rock: '#aeb8b6', forest: '#5c6b60', forestLeaf: '#46564c' },
    };
    return palettes[season] || palettes['春'];
  }

  visibleBounds(geom) {
    const { cs, ox, oy } = geom;
    return {
      x0: Math.floor(-ox / cs) - 1,
      y0: Math.floor(-oy / cs) - 1,
      x1: Math.ceil((this.canvas.width - ox) / cs) + 1,
      y1: Math.ceil((this.canvas.height - oy) / cs) + 1,
    };
  }

  drawGround(ctx, geom, pal, season) {
    const { cs, ox, oy } = geom;
    const bounds = this.visibleBounds(geom);
    for (let y = bounds.y0; y <= bounds.y1; y++) {
      for (let x = bounds.x0; x <= bounds.x1; x++) {
        const px = ox + x * cs;
        const py = oy + y * cs;
        const kind = this.terrainKind(x, y);
        const r = this.hash(x, y, 3);
        if (kind === 'water') {
          ctx.fillStyle = pal.water;
          ctx.fillRect(px, py, cs, cs);
          ctx.fillStyle = 'rgba(255,255,255,0.55)';
          ctx.fillRect(px + 5, py + 8, 10, 2);
          ctx.fillRect(px + 16, py + 20, 8, 2);
          continue;
        }
        if (kind === 'rock') {
          ctx.fillStyle = pal.rock;
          ctx.fillRect(px, py, cs, cs);
          ctx.fillStyle = 'rgba(31,35,40,0.28)';
          ctx.fillRect(px + 6, py + 9, 12, 7);
          ctx.fillRect(px + 17, py + 17, 9, 8);
          ctx.fillStyle = 'rgba(255,255,255,0.25)';
          ctx.fillRect(px + 7, py + 9, 7, 3);
          continue;
        }
        ctx.fillStyle = pal.grass[Math.floor(r * pal.grass.length)];
        ctx.fillRect(px, py, cs, cs);
        if (kind === 'forest') {
          ctx.fillStyle = pal.forest;
          ctx.fillRect(px + 2, py + 2, cs - 4, cs - 4);
          this.drawTree(ctx, px, py, { ...pal, tree: pal.forest, leaf: pal.forestLeaf }, 0.85);
          continue;
        }
        if (r > 0.62) {
          ctx.fillStyle = season === '冬' ? pal.light : pal.leaf;
          ctx.fillRect(px + 4, py + 6, 3, 3);
          ctx.fillRect(px + 20, py + 18, 2, 2);
        }
        if (r < 0.18) {
          ctx.fillStyle = pal.edge;
          ctx.fillRect(px + 12, py + 24, 3, 2);
        }
      }
    }
  }

  drawRoads(ctx, geom, pal) {
    const { cs, ox, oy } = geom;
    const bounds = this.visibleBounds(geom);
    const roads = new Set((this.state.map.roads || []).map(r => r.x + ',' + r.y));

    for (const key of roads) {
      const [x, y] = key.split(',').map(Number);
      if (x < bounds.x0 || x > bounds.x1 || y < bounds.y0 || y > bounds.y1) continue;
      const px = ox + x * cs;
      const py = oy + y * cs;
      ctx.fillStyle = pal.edge;
      ctx.fillRect(px + 1, py + 1, cs - 2, cs - 2);
      ctx.fillStyle = pal.path;
      ctx.fillRect(px + 3, py + 3, cs - 6, cs - 6);
      const r = this.hash(x, y, 7);
      ctx.fillStyle = pal.edge;
      ctx.fillRect(px + 6 + Math.floor(r * 10), py + 8, 3, 2);
      ctx.fillRect(px + 18, py + 20 + Math.floor(r * 5), 2, 2);
    }
  }

  drawHouse(ctx, px, py, roof, wall) {
    ctx.fillStyle = '#2b2b2b';
    ctx.fillRect(px + 5, py + 7, 22, 19);
    ctx.fillStyle = wall;
    ctx.fillRect(px + 7, py + 11, 18, 15);
    ctx.fillStyle = roof;
    ctx.fillRect(px + 4, py + 7, 24, 6);
    ctx.fillRect(px + 7, py + 4, 18, 3);
    ctx.fillStyle = '#f2c99a';
    ctx.fillRect(px + 10, py + 14, 4, 4);
    ctx.fillRect(px + 18, py + 14, 4, 4);
    ctx.fillStyle = '#4a3324';
    ctx.fillRect(px + 14, py + 18, 5, 8);
    ctx.fillStyle = '#b8b8b8';
    ctx.fillRect(px + 21, py + 3, 4, 5);
    ctx.fillStyle = '#e8e8e8';
    ctx.fillRect(px + 22, py + 1, 3, 3);
  }

  drawTree(ctx, px, py, pal, scale = 1) {
    const s = scale;
    ctx.fillStyle = '#5a3b22';
    ctx.fillRect(px + 14 * s, py + 19 * s, 4 * s, 9 * s);
    ctx.fillStyle = pal.tree;
    ctx.fillRect(px + 8 * s, py + 10 * s, 16 * s, 10 * s);
    ctx.fillRect(px + 11 * s, py + 6 * s, 10 * s, 5 * s);
    ctx.fillStyle = pal.leaf;
    ctx.fillRect(px + 10 * s, py + 8 * s, 6 * s, 4 * s);
    ctx.fillRect(px + 17 * s, py + 12 * s, 5 * s, 4 * s);
  }

  drawVenueGround(ctx, loc, geom) {
    const { cs, ox, oy } = geom;
    ctx.fillStyle = VENUE_GROUND[loc.key] || '#e8e6dc';
    ctx.fillRect(ox + loc.x * cs, oy + loc.y * cs, cs * 2, cs * 2);
  }

  drawRiver(ctx, geom) {
    const { cs, ox, oy } = geom;
    const bounds = this.visibleBounds(geom);
    const paint = (x, y) => {
      if (x < bounds.x0 || x > bounds.x1 || y < bounds.y0 || y > bounds.y1) return;
      const px = ox + x * cs;
      const py = oy + y * cs;
      ctx.fillStyle = '#2f6f9e';
      ctx.fillRect(px, py, cs, cs);
      ctx.fillStyle = '#4d9de0';
      ctx.fillRect(px + 2, py + 2, cs - 4, cs - 4);
      ctx.fillStyle = '#bfe3f5';
      ctx.fillRect(px + 5, py + 9, 10, 2);
      ctx.fillRect(px + 17, py + 20, 8, 2);
    };
    if (this.state.map.river_tiles?.length) {
      for (const tile of this.state.map.river_tiles) paint(tile.x, tile.y);
      return;
    }
    for (const seg of this.state.map.river || []) {
      const x1 = Math.min(seg.x1, seg.x2), x2 = Math.max(seg.x1, seg.x2);
      const y1 = Math.min(seg.y1, seg.y2), y2 = Math.max(seg.y1, seg.y2);
      for (let x = x1; x <= x2; x++) {
        for (let y = y1; y <= y2; y++) paint(x, y);
      }
    }
  }

  drawBridgeSuggestions(ctx, geom) {
    const { cs, X, Y } = geom;
    const bounds = this.visibleBounds(geom);
    const pulse = 0.55 + 0.35 * Math.sin(this.frame * 0.08);
    for (const site of this.bridgeSuggestions) {
      if (site.built || site.x < bounds.x0 || site.x > bounds.x1
        || site.y < bounds.y0 || site.y > bounds.y1) continue;
      const cx = X(site.x), cy = Y(site.y);
      ctx.save();
      ctx.globalAlpha = pulse;
      ctx.fillStyle = '#e3b341';
      ctx.fillRect(cx - 4, cy - 4, 8, 8);
      ctx.fillStyle = '#1f2328';
      ctx.font = `bold ${Math.max(9, Math.round(cs * 0.3))}px "Microsoft YaHei", sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText('桥', cx, cy);
      ctx.restore();
    }
  }

  drawBridges(ctx, geom) {
    const bridges = this.state.map.bridges || [];
    const { cs, ox, oy } = geom;
    for (const bridge of bridges) {
      const px = ox + bridge.x * cs;
      const py = oy + bridge.y * cs;
      ctx.fillStyle = '#3b2b22';
      ctx.fillRect(px, py + 3, cs, cs - 6);
      ctx.fillStyle = '#b8834a';
      ctx.fillRect(px, py + 6, cs, cs - 12);
      ctx.fillStyle = '#8a5a2b';
      for (let i = 0; i < 4; i++) {
        ctx.fillRect(px + i * 8, py + 6, 2, cs - 12);
      }
      ctx.fillRect(px, py + 4, cs, 2);
      ctx.fillRect(px, py + cs - 6, cs, 2);
    }
  }

  drawHouseTile(ctx, house, geom) {
    const { cs, ox, oy } = geom;
    const bounds = this.visibleBounds(geom);
    if (house.x < bounds.x0 || house.x > bounds.x1 || house.y < bounds.y0 || house.y > bounds.y1) return;
    const occupied = (house.members || []).length > 0;
    ctx.save();
    ctx.translate(ox + house.x * cs, oy + house.y * cs);
    const scale = cs / 32 * 0.78;
    ctx.scale(scale, scale);
    ctx.translate(4, 5);
    this.drawHouse(ctx, 0, 0, occupied ? house.color || '#b0885a' : '#9aa0a6',
      occupied ? '#f0e0c2' : '#e6e6e6');
    ctx.restore();
  }

  drawFacility(ctx, facility, geom) {
    if (!facility.branch) return;
    const { cs, ox, oy } = geom;
    const bounds = this.visibleBounds(geom);
    if (facility.x < bounds.x0 || facility.x > bounds.x1
        || facility.y < bounds.y0 || facility.y > bounds.y1) return;
    ctx.save();
    ctx.translate(ox + facility.x * cs, oy + facility.y * cs);
    const scale = cs / 32 * 0.7;
    ctx.scale(scale, scale);
    this.drawHouse(ctx, 0, 0, facility.color || '#8250df', '#f0e2c0');
    ctx.fillStyle = '#fff';
    ctx.font = 'bold 9px sans-serif';
    ctx.fillText('L' + facility.level, 3, 12);
    ctx.restore();
  }

  drawLocation(ctx, loc, geom, pal) {
    const { cs, ox, oy } = geom;
    const roof = loc.color || '#c94c4c';
    this.drawVenueGround(ctx, loc, geom);
    const spriteOffset = Math.max(0, (cs * 2 - 32) / 2);
    const px = ox + loc.x * cs + spriteOffset;
    const py = oy + loc.y * cs + spriteOffset;
    ctx.save();
    ctx.translate(px, py);
    ctx.scale(1, 1);
    switch (loc.key) {
      case 'home':
        ctx.fillStyle = pal.edge;
        ctx.fillRect(3, 3, 26, 26);
        ctx.fillStyle = pal.path;
        ctx.fillRect(5, 5, 22, 22);
        ctx.fillStyle = pal.water;
        ctx.fillRect(13, 13, 6, 6);
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(11, 11, 10, 2);
        ctx.fillRect(11, 19, 10, 2);
        break;
      case 'school':
        this.drawHouse(ctx, 0, 0, '#3f7fd1', '#f0e2c0');
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(11, 9, 10, 2);
        break;
      case 'lab':
        this.drawHouse(ctx, 0, 0, '#8250df', '#f0e2c0');
        ctx.fillStyle = '#ffffff';
        ctx.beginPath();
        ctx.arc(16, 13, 5, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#8250df';
        ctx.fillRect(15, 6, 2, 7);
        break;
      case 'market':
        ctx.fillStyle = '#5a3b22';
        ctx.fillRect(6, 13, 20, 13);
        ctx.fillStyle = '#f5e6c8';
        ctx.fillRect(8, 15, 16, 11);
        ctx.fillStyle = roof;
        ctx.fillRect(4, 8, 24, 5);
        for (let i = 0; i < 4; i++) {
          ctx.fillStyle = i % 2 ? '#ffffff' : roof;
          ctx.fillRect(4 + i * 6, 8, 6, 5);
        }
        break;
      case 'workshop':
        this.drawHouse(ctx, 0, 0, '#8250df', '#d7c9a8');
        ctx.fillStyle = '#57606a';
        ctx.fillRect(8, 20, 6, 4);
        break;
      case 'kitchen':
        this.drawHouse(ctx, 0, 0, '#c8792e', '#f0dfb8');
        ctx.fillStyle = '#e8e8e8';
        ctx.fillRect(23, 1, 3, 3);
        ctx.fillRect(25, -1, 2, 2);
        break;
      case 'field':
        ctx.fillStyle = pal.soil;
        ctx.fillRect(2, 4, 28, 24);
        for (let i = 0; i < 4; i++) {
          ctx.fillStyle = '#5d3a1d';
          ctx.fillRect(3, 7 + i * 6, 26, 2);
        }
        ctx.fillStyle = pal.crop;
        for (let i = 0; i < 3; i++) {
          ctx.fillRect(6 + i * 9, 12, 3, 7);
          ctx.fillRect(7 + i * 9, 21, 3, 5);
        }
        break;
      case 'pasture':
        ctx.fillStyle = pal.leaf;
        ctx.fillRect(3, 5, 26, 22);
        ctx.fillStyle = '#8a5a2b';
        for (let i = 0; i < 5; i++) {
          ctx.fillRect(4 + i * 6, 7, 2, 18);
        }
        ctx.fillRect(4, 7, 24, 2);
        ctx.fillRect(4, 22, 24, 2);
        break;
      case 'tree':
      case 'forest':
        this.drawTree(ctx, 0, 0, pal, 1);
        ctx.fillStyle = pal.tree;
        ctx.fillRect(3, 18, 7, 8);
        ctx.fillStyle = pal.leaf;
        ctx.fillRect(4, 16, 5, 4);
        break;
      case 'ore_vein':
        ctx.fillStyle = '#3f454c';
        ctx.fillRect(5, 12, 22, 14);
        ctx.fillStyle = '#6e7681';
        ctx.fillRect(7, 9, 12, 10);
        ctx.fillRect(16, 13, 9, 9);
        ctx.fillStyle = '#9da7b1';
        ctx.fillRect(9, 11, 4, 3);
        break;
      case 'water_well':
        ctx.fillStyle = '#6e7681';
        ctx.fillRect(7, 10, 18, 16);
        ctx.fillStyle = '#8c959f';
        ctx.fillRect(9, 12, 14, 12);
        ctx.fillStyle = pal.water;
        ctx.fillRect(12, 15, 8, 6);
        ctx.fillStyle = '#5a3b22';
        ctx.fillRect(6, 6, 20, 3);
        ctx.fillRect(8, 3, 3, 8);
        ctx.fillRect(21, 3, 3, 8);
        break;
      case 'wild_field':
        ctx.fillStyle = pal.leaf;
        for (let i = 0; i < 7; i++) {
          const x = 4 + i * 4;
          const y = 10 + (i % 3) * 5;
          ctx.fillRect(x, y, 2, 9);
          ctx.fillStyle = '#e3b341';
          ctx.fillRect(x - 1, y - 3, 4, 3);
          ctx.fillStyle = pal.leaf;
        }
        break;
      case 'tavern':
        this.drawHouse(ctx, 0, 0, '#bc4c00', '#e8d2a0');
        ctx.fillStyle = '#f0c674';
        ctx.fillRect(10, 8, 12, 3);
        break;
      case 'teahouse':
        ctx.fillStyle = '#5a3b22';
        ctx.fillRect(7, 12, 18, 14);
        ctx.fillStyle = '#d9e8d2';
        ctx.fillRect(9, 14, 14, 12);
        ctx.fillStyle = roof;
        ctx.fillRect(4, 8, 24, 5);
        ctx.fillRect(8, 5, 16, 3);
        ctx.fillStyle = pal.water;
        ctx.fillRect(14, 19, 4, 5);
        break;
      case 'theater':
        ctx.fillStyle = '#4a3324';
        ctx.fillRect(4, 10, 24, 16);
        ctx.fillStyle = '#e8d2a0';
        ctx.fillRect(6, 13, 20, 10);
        ctx.fillStyle = roof;
        ctx.fillRect(4, 6, 24, 5);
        ctx.fillRect(4, 6, 5, 12);
        ctx.fillRect(23, 6, 5, 12);
        break;
      case 'chess_garden':
        ctx.fillStyle = '#5a3b22';
        ctx.fillRect(10, 10, 3, 16);
        ctx.fillRect(19, 10, 3, 16);
        ctx.fillStyle = roof;
        ctx.fillRect(5, 6, 22, 5);
        ctx.fillRect(8, 3, 16, 3);
        ctx.fillStyle = '#f5f0dc';
        ctx.fillRect(11, 18, 10, 6);
        ctx.fillStyle = '#2b2b2b';
        for (let i = 0; i < 3; i++) {
          ctx.fillRect(12 + i * 3, 19, 1, 4);
        }
        break;
      case 'residence':
        this.drawHouse(ctx, 0, 0, '#b0885a', '#f0e0c2');
        ctx.fillStyle = '#8a5a2b';
        ctx.fillRect(3, 22, 6, 5);
        ctx.fillRect(23, 22, 6, 5);
        break;
      default:
        ctx.fillStyle = roof;
        ctx.fillRect(6, 8, 20, 18);
    }
    ctx.restore();
  }

  drawPlot(ctx, plot, geom, pal) {
    const { cs, ox, oy } = geom;
    const px = ox + plot.x * cs;
    const py = oy + plot.y * cs;
    ctx.save();
    ctx.translate(px, py);
    ctx.scale(cs / 32, cs / 32);
    ctx.fillStyle = '#5d3a1d';
    ctx.fillRect(3, 5, 26, 22);
    ctx.fillStyle = pal.soil;
    for (let i = 0; i < 3; i++) {
      ctx.fillRect(4, 8 + i * 6, 24, 3);
    }
    if (plot.crop) {
      const ratio = plot.grow_need ? Math.min(1, plot.growth / plot.grow_need) : 0;
      const h = Math.round(4 + ratio * 10);
      ctx.fillStyle = pal.crop;
      ctx.fillRect(14, 22 - h, 4, h);
      ctx.fillRect(10, 20 - h, 3, Math.max(2, h - 2));
      ctx.fillStyle = '#e3b341';
      if (ratio >= 1) ctx.fillRect(12, 18 - h, 8, 3);
    }
    ctx.fillStyle = plot.water > 0 ? pal.water : '#8c959f';
    ctx.fillRect(4, 24, Math.min(24, Math.round(plot.water / 10 * 24)), 2);
    ctx.restore();
  }

  drawResourceNode(ctx, node, geom) {
    const { cs, ox, oy } = geom;
    const px = ox + node.x * cs;
    const py = oy + node.y * cs;
    const color = NODE_COLORS[node.kind] || '#57606a';
    ctx.save();
    ctx.translate(px, py);
    ctx.scale(cs / 32, cs / 32);
    ctx.fillStyle = '#1f2328';
    ctx.fillRect(21, 21, 10, 10);
    ctx.fillStyle = color;
    ctx.fillRect(22, 22, 8, 8);
    ctx.fillStyle = '#ffffff';
    if (node.kind === 'water_well') ctx.fillRect(25, 23, 2, 5);
    else if (node.kind === 'ore_vein') ctx.fillRect(23, 23, 4, 3);
    else ctx.fillRect(24, 24, 3, 3);
    ctx.restore();
  }

  drawTravel(ctx, geom) {
    ctx.setLineDash([2, 4]);
    ctx.lineWidth = 1;
    ctx.strokeStyle = 'rgba(31,35,40,0.45)';
    const { X, Y } = geom;
    const line = (e, key) => {
      if (!e.travel_ticks) return;
      const d = this.display[key] || e;
      const route = this.routes.get(key);
      ctx.beginPath();
      ctx.moveTo(Math.round(X(d.x)), Math.round(Y(d.y)));
      if (route) {
        for (let i = route.cursor + 1; i < route.path.length; i++) {
          ctx.lineTo(Math.round(X(route.path[i][0])), Math.round(Y(route.path[i][1])));
        }
      } else {
        ctx.lineTo(Math.round(X(e.target_x)), Math.round(Y(e.target_y)));
      }
      ctx.stroke();
    };
    this.state.agents.forEach(a => { if (a.alive) line(a, 'a' + a.id); });
    this.state.animals.forEach(a => { if (a.alive) line(a, 'n' + a.id); });
    ctx.setLineDash([]);
  }

  drawSprite(ctx, sprite, cx, footY, scale, palette) {
    const w = sprite[0].length;
    const h = sprite.length;
    const x = Math.round(cx - w * scale / 2);
    const y = Math.round(footY - h * scale);
    for (let row = 0; row < h; row++) {
      for (let col = 0; col < sprite[row].length; col++) {
        const ch = sprite[row][col];
        const color = palette[ch];
        if (!color) continue;
        ctx.fillStyle = color;
        ctx.fillRect(x + col * scale, y + row * scale, scale, scale);
      }
    }
  }

  drawPerson(ctx, agent, d, geom) {
    const { cs, X, Y } = geom;
    const cx = X(d.x);
    const footY = Y(d.y) + cs * 0.28;
    const spriteScale = Math.max(2, Math.round(cs / 16));
    ctx.fillStyle = 'rgba(31,35,40,0.18)';
    ctx.fillRect(Math.round(cx - 3 * spriteScale), Math.round(footY - 1), 6 * spriteScale, 3);
    const sprite = agent.gender === '女' ? PERSON_FEMALE_SPRITE : PERSON_SPRITE;
    const hairs = ['#2b1d16', '#5a3a22', '#8a5a2b', '#1f1f1f'];
    this.drawSprite(ctx, sprite, cx, footY, spriteScale, {
      H: hairs[agent.id % hairs.length], S: '#f2c99a', E: '#1f2328',
      C: agent.color || '#656d76', B: '#4a3324',
    });
  }

  drawAnimal(ctx, animal, d, geom) {
    const { cs, X, Y } = geom;
    const cx = X(d.x);
    const footY = Y(d.y) + cs * 0.22;
    const spriteScale = Math.max(2, Math.round(cs / 16));
    ctx.fillStyle = 'rgba(31,35,40,0.16)';
    ctx.fillRect(Math.round(cx - 4 * spriteScale), Math.round(footY - 1), 8 * spriteScale, 3);
    const sprite = ANIMAL_SPRITES[animal.kind] || ANIMAL_SPRITES['牛'];
    this.drawSprite(ctx, sprite, cx, footY, spriteScale, {
      W: animal.color || '#e8e8e8', B: '#4a3324', E: '#1f2328',
    });
  }

  drawWeather(ctx) {
    const weather = this.state.weather;
    if (weather !== '雨' && weather !== '霜') return;
    const rain = weather === '雨';
    ctx.fillStyle = rain ? 'rgba(77,157,224,0.65)' : 'rgba(255,255,255,0.8)';
    for (let i = 0; i < 36; i++) {
      const x = Math.floor(this.hash(i, 11, 1) * this.canvas.width);
      const speed = rain ? 5 : 1;
      const y = (Math.floor(this.hash(i, 23, 2) * this.canvas.height) + this.frame * speed) % this.canvas.height;
      if (rain) ctx.fillRect(x, y, 2, 6);
      else ctx.fillRect(x, y, 3, 3);
    }
  }

  queueLabel(text, x, y, color, font, order, options = {}) {
    this.labels.push({ text, x, y, color, font, order, options });
  }

  flushLabels() {
    const ctx = this.ctx;
    const basePad = Math.max(4, Math.round((this.tileSize || 32) * 0.18));
    this.labels.sort((a, b) => a.order - b.order);
    this.labels.forEach(label => {
      ctx.font = label.font;
      const padX = label.options.padX || basePad;
      const w = Math.ceil(ctx.measureText(label.text).width) + padX * 2;
      const h = label.options.height || Math.max(16, Math.round((this.tileSize || 32) * 0.48));
      let top = label.y;
      for (let attempt = 0; attempt < 12; attempt++) {
        const box = { x: label.x - w / 2 - 2, y: top - h / 2, w: w + 4, h };
        const overlap = this.placed.some(p =>
          box.x < p.x + p.w && box.x + box.w > p.x && box.y < p.y + p.h && box.y + box.h > p.y
        );
        if (!overlap) {
          this.placed.push(box);
          break;
        }
        top += h + 2;
      }
      const bx = Math.round(label.x - w / 2);
      const by = Math.round(top - h / 2);
      ctx.fillStyle = label.options.border || '#1f2328';
      ctx.fillRect(bx - 1, by - 1, w + 2, h + 2);
      ctx.fillStyle = label.options.background || 'rgba(255,255,255,0.94)';
      ctx.fillRect(bx, by, w, h);
      ctx.fillStyle = label.color;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(label.text, label.x, top);
      ctx.textBaseline = 'alphabetic';
    });
  }

  draw() {
    requestAnimationFrame(() => this.draw());
    const state = this.state;
    if (!state || !state.map) return;
    this.frame++;
    const ctx = this.ctx;
    ctx.imageSmoothingEnabled = false;
    const geom = this.geometry();
    const { cs, X, Y } = geom;
    const pal = this.palette(state.season);
    this.tileSize = cs;
    this.placed = [];
    this.labels = [];

    ctx.fillStyle = pal.grass[0];
    ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);
    this.drawGround(ctx, geom, pal, state.season);
    this.drawRoads(ctx, geom, pal);
    this.drawRiver(ctx, geom);
    this.drawBridges(ctx, geom);
    this.drawBridgeSuggestions(ctx, geom);
    (state.map.houses || []).forEach(house => this.drawHouseTile(ctx, house, geom));
    (state.map.facilities || []).forEach(f => this.drawFacility(ctx, f, geom));
    state.map.locations.forEach(loc => this.drawLocation(ctx, loc, geom, pal));
    const bounds = this.visibleBounds(geom);
    state.plots.forEach(plot => {
      if (plot.x >= bounds.x0 && plot.x <= bounds.x1 && plot.y >= bounds.y0 && plot.y <= bounds.y1) {
        this.drawPlot(ctx, plot, geom, pal);
      }
    });
    state.resource_nodes.forEach(node => {
      if (node.x >= bounds.x0 && node.x <= bounds.x1 && node.y >= bounds.y0 && node.y <= bounds.y1) {
        this.drawResourceNode(ctx, node, geom);
      }
    });
    this.drawTravel(ctx, geom);

    state.animals.forEach(animal => {
      if (!animal.alive) return;
      const d = this.followRoute('n' + animal.id, animal);
      this.drawAnimal(ctx, animal, d, geom);
    });
    state.agents.forEach(agent => {
      if (!agent.alive) return;
      const d = this.followRoute('a' + agent.id, agent);
      if (agent.is_user) {
        ctx.save();
        ctx.strokeStyle = '#cf222e';
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(X(d.x), Y(d.y) + cs * 0.1, cs * 0.45, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();
      }
      this.drawPerson(ctx, agent, d, geom);
    });
    this.drawWeather(ctx);

    const personFont = `bold ${Math.max(11, Math.round(cs * 0.34))}px "Microsoft YaHei", sans-serif`;
    const animalFont = `${Math.max(10, Math.round(cs * 0.28))}px "Microsoft YaHei", sans-serif`;
    const placeFont = `bold ${Math.max(15, Math.round(cs * 0.46))}px "SimSun", "Songti SC", serif`;
    state.agents.forEach(agent => {
      if (!agent.alive) return;
      const d = this.display['a' + agent.id] || agent;
      this.queueLabel(agent.name, X(d.x), Y(d.y) + cs * 0.62, agent.color || '#1f2328',
        personFont, 0);
    });
    state.animals.forEach(animal => {
      if (!animal.alive) return;
      const d = this.display['n' + animal.id] || animal;
      this.queueLabel(animal.kind, X(d.x), Y(d.y) + cs * 0.5, '#3f454c',
        animalFont, 1);
    });
    state.map.locations.forEach(loc => {
      const sign = SIGN_STYLES[loc.key] || loc.color || '#57606a';
      this.queueLabel(loc.label, X(loc.x + 0.5), Y(loc.y) - cs * 0.6, '#fff8dc', placeFont, 2, {
        background: sign,
        border: '#2b2b2b',
        height: Math.round(cs * 0.58),
        padX: Math.round(cs * 0.22),
      });
    });
    this.flushLabels();
  }
}

const SIGN_STYLES = {
  home: '#8a5a2b', school: '#1f5faa', lab: '#6b3fc2', market: '#a84300', workshop: '#6b3fc2',
  kitchen: '#9a6700', field: '#1a7f37', pasture: '#2f8f3e', tree: '#276d2c',
  ore_vein: '#57606a', water_well: '#0969da', forest: '#116329', wild_field: '#5a8a1f',
  tavern: '#bc4c00', teahouse: '#3f8f57', theater: '#8250df', chess_garden: '#0969da',
  residence: '#b0885a',
};

const VENUE_GROUND = {
  home: '#e8ddc8', school: '#dce9f7', lab: '#e9def7', market: '#f6e0cd', workshop: '#e9def7',
  kitchen: '#f5e6cd', field: '#dce9c9', pasture: '#dff0d2', tree: '#d9ecd2',
  ore_vein: '#e2e5e9', water_well: '#d9edf7', forest: '#d6e8d4', wild_field: '#e8edc8',
  tavern: '#f5dfcc', teahouse: '#dfeedd', theater: '#eadcf5', chess_garden: '#dceaf7',
  residence: '#f0e2d0',
};

const PERSON_SPRITE = [
  '  HHHH  ',
  ' HHHHHH ',
  ' HSSSSH ',
  ' HSEESH ',
  ' HSSSSH ',
  '  SSSS  ',
  ' CCCCCCC',
  'CCCCCCCC',
  ' C  C  C',
  ' B  B   ',
];

const PERSON_FEMALE_SPRITE = [
  '  HHHH  ',
  ' HHHHHH ',
  ' HSSSSH ',
  ' HSEESH ',
  ' HSSSSH ',
  'HHSSSSHH',
  ' CCCCCCC',
  'CCCCCCCC',
  ' C  C  C',
  ' B  B   ',
];

const ANIMAL_SPRITES = {
  '鸡': [' WWW ', 'WEWEW', ' WWW ', '  W  '],
  '牛': ['WBBBW', 'BBEBB', 'BBBBB', 'B   B'],
  '羊': [' WWW ', 'WEWEW', 'WWWWW', ' W W '],
};

function renderLegend() {
  const entries = Object.entries(PROF_LABELS).map(([key, label]) =>
    `<span><i style="background:${PROF_COLORS[key] || '#656d76'}"></i>${label}</span>`);
  entries.push('<span><i style="background:#57606a"></i>动物</span>');
  $('legend').innerHTML = entries.join('');
}
