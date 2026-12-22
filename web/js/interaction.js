/* 交互层：把指针/滚轮手势翻译为语义事件，不关心业务与后端。 */
class MapInteraction {
  constructor(canvas, renderer, handlers = {}) {
    this.canvas = canvas;
    this.renderer = renderer;
    this.handlers = handlers;
    this.down = null;
    this.dragging = false;
    this._bind();
  }

  _bind() {
    this.canvas.addEventListener('pointerdown', e => {
      this.down = { x: e.clientX, y: e.clientY, camX: this.renderer.camera.x, camY: this.renderer.camera.y };
      this.dragging = false;
      this.canvas.setPointerCapture(e.pointerId);
    });
    this.canvas.addEventListener('pointermove', e => {
      if (this.down) {
        const dx = e.clientX - this.down.x;
        const dy = e.clientY - this.down.y;
        if (Math.hypot(dx, dy) > 4) this.dragging = true;
        if (this.dragging) {
          const ts = TILE_SIZE * this.renderer.camera.zoom;
          const scale = this.canvas.width / this.canvas.getBoundingClientRect().width;
          this.renderer.camera.x = this.down.camX - dx * scale / ts;
          this.renderer.camera.y = this.down.camY - dy * scale / ts;
          this.canvas.classList.add('dragging');
          this.handlers.onHover?.(null);
          return;
        }
      }
      const hit = this.renderer.pick(e.clientX, e.clientY);
      this.handlers.onHover?.(hit, e.clientX, e.clientY);
    });
    this.canvas.addEventListener('pointerup', e => {
      const wasDragging = this.dragging;
      this.down = null;
      this.dragging = false;
      this.canvas.classList.remove('dragging');
      if (wasDragging) return;
      const hit = this.renderer.pick(e.clientX, e.clientY);
      if (!hit) { this.handlers.onOtherClick?.(); return; }
      if (hit.type === 'actor') this.handlers.onActorClick?.(hit.actor);
      else if (hit.type === 'tile') this.handlers.onTileClick?.(hit.x, hit.y);
      else this.handlers.onInspect?.(hit);
    });
    this.canvas.addEventListener('pointerleave', () => {
      this.down = null;
      this.dragging = false;
      this.canvas.classList.remove('dragging');
      this.handlers.onHover?.(null);
    });
    this.canvas.addEventListener('wheel', e => {
      e.preventDefault();
      this.renderer.zoomBy(e.deltaY < 0 ? 1.15 : 1 / 1.15);
    }, { passive: false });
  }
}
