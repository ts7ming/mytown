/* 纯绘图层：只消费视图契约，不处理交互，也不调用后端。 */
class MapRenderer {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.view = null;
    this.camera = { x: 20, y: 13, zoom: 1 };
    this.display = new Map();
    this._started = false;
  }

  setView(view) {
    this.view = view;
    if (view?.map) {
      this.camera.x = Math.max(0, Math.min(view.map.width, this.camera.x));
      this.camera.y = Math.max(0, Math.min(view.map.height, this.camera.y));
    }
    if (!this._started) {
      this._started = true;
      requestAnimationFrame(() => this._loop());
    }
  }

  _loop() {
    this.draw();
    requestAnimationFrame(() => this._loop());
  }

  geometry() {
    const ts = TILE_SIZE * this.camera.zoom;
    return {
      ts,
      ox: this.canvas.width / 2 - this.camera.x * ts,
      oy: this.canvas.height / 2 - this.camera.y * ts,
    };
  }

  focusOn(x, y) {
    this.camera.x = x;
    this.camera.y = y;
    this.draw();
  }

  zoomBy(factor) {
    this.camera.zoom = Math.max(0.45, Math.min(2.6, this.camera.zoom * factor));
    this.draw();
  }

  reset() {
    const m = this.view?.map;
    this.camera.zoom = 1;
    this.focusOn(m ? m.width / 2 : 20, m ? m.height / 2 : 13);
  }

  _displayPos(actor) {
    let pos = this.display.get(actor.id);
    if (!pos) {
      pos = { x: actor.x, y: actor.y };
      this.display.set(actor.id, pos);
    }
    pos.x += (actor.x - pos.x) * 0.18;
    pos.y += (actor.y - pos.y) * 0.18;
    return pos;
  }

  pick(clientX, clientY) {
    const rect = this.canvas.getBoundingClientRect();
    const cx = (clientX - rect.left) * this.canvas.width / rect.width;
    const cy = (clientY - rect.top) * this.canvas.height / rect.height;
    const { ts, ox, oy } = this.geometry();
    const map = this.view?.map;
    if (!map) return null;

    const actors = this.view.actors || [];
    for (let i = actors.length - 1; i >= 0; i--) {
      const a = actors[i];
      const pos = this.display.get(a.id) || a;
      const px = ox + (pos.x + 0.5) * ts;
      const py = oy + (pos.y + 0.5) * ts;
      if (Math.abs(cx - px) <= ts * 0.42 && Math.abs(cy - py) <= ts * 0.72) {
        return { type: 'actor', actor: a };
      }
    }
    for (let i = map.places.length - 1; i >= 0; i--) {
      const p = map.places[i];
      if (cx >= ox + p.x * ts && cx <= ox + (p.x + 1) * ts &&
          cy >= oy + p.y * ts && cy <= oy + (p.y + 1) * ts) {
        return { type: 'place', item: p };
      }
    }
    for (let i = map.resources.length - 1; i >= 0; i--) {
      const r = map.resources[i];
      const px = ox + (r.x + 0.5) * ts;
      const py = oy + (r.y + 0.5) * ts;
      if (Math.hypot(cx - px, cy - py) <= ts * 0.36) {
        return { type: 'resource', item: r };
      }
    }
    const x = Math.floor((cx - ox) / ts);
    const y = Math.floor((cy - oy) / ts);
    if (x >= 0 && y >= 0 && x < map.width && y < map.height) {
      return { type: 'tile', x, y };
    }
    return null;
  }

  hoverInfo(hit) {
    if (!hit || !this.view?.map) return null;
    const legend = this.view.map.legend || FALLBACK_PALETTE;
    if (hit.type === 'actor') {
      const a = hit.actor;
      return { title: a.name, desc: a.bio || a.task || '', tag: a.role_label };
    }
    if (hit.type === 'place' || hit.type === 'resource') {
      const item = hit.item;
      return {
        title: item.label || item.kind,
        desc: item.desc || (item.item ? `产出：${item.item}（余 ${Math.round(item.amount)}）` : ''),
        tag: hit.type === 'place' ? '场所' : '资源',
      };
    }
    const row = this.view.map.tiles[hit.y] || '';
    const code = row[hit.x] || 'g';
    const info = legend[code] || FALLBACK_PALETTE[code] || FALLBACK_PALETTE.g;
    return { title: info.label, desc: `坐标 (${hit.x}, ${hit.y})`, tag: '地形' };
  }

  draw() {
    const ctx = this.ctx;
    const w = this.canvas.width;
    const h = this.canvas.height;
    ctx.fillStyle = '#eef2f6';
    ctx.fillRect(0, 0, w, h);
    const map = this.view?.map;
    if (!map) return;
    const { ts, ox, oy } = this.geometry();
    const palette = map.legend || FALLBACK_PALETTE;

    const x0 = Math.max(0, Math.floor(-ox / ts));
    const y0 = Math.max(0, Math.floor(-oy / ts));
    const x1 = Math.min(map.width, Math.ceil((w - ox) / ts));
    const y1 = Math.min(map.height, Math.ceil((h - oy) / ts));
    for (let y = y0; y < y1; y++) {
      const row = map.tiles[y] || '';
      for (let x = x0; x < x1; x++) {
        const code = row[x] || 'g';
        ctx.fillStyle = (palette[code] || FALLBACK_PALETTE.g).color;
        ctx.fillRect(ox + x * ts, oy + y * ts, ts + 0.5, ts + 0.5);
        if (code === 'w' && ((x + y) % 3 === 0)) {
          ctx.fillStyle = 'rgba(255,255,255,.22)';
          ctx.fillRect(ox + (x + 0.25) * ts, oy + (y + 0.55) * ts, ts * 0.45, 2);
        }
      }
    }

    for (const p of map.projects || []) {
      ctx.save();
      ctx.strokeStyle = '#d29922';
      ctx.setLineDash([4, 3]);
      ctx.lineWidth = 2;
      ctx.strokeRect(ox + p.x * ts + 2, oy + p.y * ts + 2, ts - 4, ts - 4);
      ctx.restore();
    }

    for (const r of map.resources || []) {
      const px = ox + (r.x + 0.5) * ts;
      const py = oy + (r.y + 0.5) * ts;
      ctx.fillStyle = r.color || '#2da44e';
      ctx.beginPath();
      ctx.arc(px, py + ts * 0.08, ts * 0.26, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = 'rgba(31,35,40,.35)';
      ctx.lineWidth = 1;
      ctx.stroke();
    }

    for (const p of map.places || []) {
      const px = ox + p.x * ts;
      const py = oy + p.y * ts;
      ctx.fillStyle = p.color || '#8250df';
      ctx.fillRect(px + 2, py + 2, ts - 4, ts - 4);
      ctx.fillStyle = '#fff';
      ctx.fillRect(px + 5, py + 5, ts - 10, ts - 10);
      ctx.fillStyle = p.color || '#8250df';
      ctx.fillRect(px + 7, py + 7, ts - 14, ts - 14);
      if (ts >= 20) {
        ctx.fillStyle = '#1f2328';
        ctx.font = `${Math.max(9, Math.round(ts * 0.42))}px "Microsoft YaHei", sans-serif`;
        ctx.textAlign = 'center';
        ctx.fillText(String(p.label || '').slice(0, 4), px + ts / 2, py - 3);
      }
    }

    for (const a of map.animals || []) {
      const px = ox + (a.x + 0.5) * ts;
      const py = oy + (a.y + 0.5) * ts;
      ctx.fillStyle = a.color || '#8a6d3b';
      ctx.fillRect(px - ts * 0.14, py - ts * 0.1, ts * 0.28, ts * 0.2);
    }

    const labels = [];
    for (const actor of (this.view.actors || [])) {
      const pos = this._displayPos(actor);
      const px = ox + (pos.x + 0.5) * ts;
      const py = oy + (pos.y + 0.5) * ts;
      if (actor.is_user) {
        ctx.strokeStyle = '#cf222e';
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(px, py + ts * 0.28, ts * 0.42, 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.fillStyle = actor.color || '#57606a';
      ctx.fillRect(px - ts * 0.2, py - ts * 0.45, ts * 0.4, ts * 0.52);
      ctx.fillStyle = '#f3d3b3';
      ctx.fillRect(px - ts * 0.14, py - ts * 0.36, ts * 0.28, ts * 0.24);
      if (actor.is_mayor) {
        ctx.fillStyle = '#e3b341';
        ctx.fillRect(px - ts * 0.18, py - ts * 0.62, ts * 0.36, ts * 0.14);
      }
      labels.push({ px, py: py - ts * 0.68, text: actor.name });
    }

    ctx.textAlign = 'center';
    ctx.font = `${Math.max(10, Math.round(ts * 0.45))}px "Microsoft YaHei", sans-serif`;
    for (const label of labels) {
      const width = ctx.measureText(label.text).width + 8;
      ctx.fillStyle = 'rgba(255,255,255,.85)';
      ctx.fillRect(label.px - width / 2, label.py - 11, width, 14);
      ctx.fillStyle = '#1f2328';
      ctx.fillText(label.text, label.px, label.py);
    }
  }
}
