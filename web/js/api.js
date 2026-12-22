/* 传输层：只负责与后端视图契约通信。 */
const API = {
  async state() {
    const r = await fetch('/api/state', { cache: 'no-store' });
    return r.json();
  },
  async intent(payload) {
    const r = await fetch('/api/intents', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return r.json();
  },
  async pause() { return (await fetch('/api/pause', { method: 'POST' })).json(); },
  async resume() { return (await fetch('/api/resume', { method: 'POST' })).json(); },
  async setModel(model) {
    const r = await fetch('/api/model', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model }),
    });
    return r.json();
  },
  async health() {
    const r = await fetch('/api/model/health', { cache: 'no-store' });
    return r.json();
  },
};
