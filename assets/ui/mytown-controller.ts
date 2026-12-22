import type { GameHost } from '@forgeax/engine/app';
import { mountUi, type UiAsset, type UiInstance } from '@forgeax/engine/ui';
import { MytownHud } from '../shared/mytown-protocol.ts';
import type { MytownCommand, MytownHudState } from '../shared/mytown-protocol.ts';

const STORAGE_KEY = 'mytown.world.v2';
const SUGGESTIONS = ['平原', '海岛', '江南', '山林', '沙漠绿洲', '高原湖泊'];

function esc(value: unknown): string {
  return String(value ?? '').replace(/[&<>"']/g, (c: string) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c] ?? c
  ));
}

/** 把引擎 UI realm 接入 MytownHud 通道；绘图与交互全部由 ForgeAX 承载。 */
export function createMytownUi(
  asset: UiAsset,
  host: Pick<GameHost, 'uiRoot' | 'port' | 'presentationPort'>,
): UiInstance {
  const root = host.uiRoot;
  if (!root) throw new Error('mytown UI requires GameHost.uiRoot');
  const mounted = mountUi(asset, { root, layer: 60 });
  if (!mounted.ok) throw mounted.error;
  const ui = mounted.value;
  const shadow = ui.host.shadowRoot;
  const port = host.presentationPort ?? host.port;
  if (!shadow || !port) return ui;

  const part = (name: string) => shadow.querySelector<HTMLElement>(`[data-ui-part="${name}"]`);
  const channel = MytownHud.subscribe(port);
  const disposers: Array<() => void> = [
    () => channel.dispose(),
    () => ui.dispose(),
  ];
  let toastTimer: ReturnType<typeof setTimeout> | undefined;
  const toast = (message: string, error = false) => {
    const el = part('toast');
    if (!el) return;
    el.textContent = message;
    el.className = 'mt-toast' + (error ? ' error' : '');
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 3800);
  };
  disposers.push(() => clearTimeout(toastTimer));

  const suggestions = part('suggestions');
  if (suggestions) {
    suggestions.innerHTML = SUGGESTIONS.map(k =>
      `<button type="button" data-keyword="${esc(k)}">${esc(k)}</button>`).join('');
    suggestions.addEventListener('click', e => {
      const button = (e.target as HTMLElement).closest<HTMLButtonElement>('button[data-keyword]');
      if (!button) return;
      const keyword = button.dataset.keyword ?? '';
      const input = part('keyword') as HTMLInputElement | null;
      if (input) input.value = keyword;
      channel.send({ kind: 'generate', keyword });
    });
    disposers.push(() => { suggestions.innerHTML = ''; });
  }

  const genesisForm = part('genesis-form') as HTMLFormElement | null;
  genesisForm?.addEventListener('submit', e => {
    e.preventDefault();
    const keyword = (part('keyword') as HTMLInputElement | null)?.value.trim() ?? '';
    if (keyword) {
      const status = part('genesis-status');
      if (status) { status.className = 'mt-status busy'; status.textContent = '世界之魂正在推演…请耐心等待。'; }
      channel.send({ kind: 'generate', keyword });
    }
  });

  const commandForm = part('command-form') as HTMLFormElement | null;
  commandForm?.addEventListener('submit', e => {
    e.preventDefault();
    const input = part('command-text') as HTMLInputElement | null;
    const text = input?.value.trim() ?? '';
    if (!text) return;
    if (input) input.value = '';
    channel.send({ kind: 'command', text });
  });

  part('pause')?.addEventListener('click', () => {
    const current = channel.read();
    channel.send({ kind: 'pause', paused: !(current?.paused ?? false) });
  });
  part('model-apply')?.addEventListener('click', () => {
    const model = (part('model-text') as HTMLInputElement | null)?.value.trim() ?? '';
    if (model) channel.send({ kind: 'model', model });
  });
  part('provider-apply')?.addEventListener('click', () => {
    const provider = (part('provider') as HTMLSelectElement | null)?.value === 'openai'
      ? 'openai' : 'ollama';
    const apiKey = (part('api-key') as HTMLInputElement | null)?.value.trim() ?? '';
    channel.send({ kind: 'provider', provider, apiKey });
  });

  const tabs = ['events', 'dialogues', 'thoughts'] as const;
  for (const tab of tabs) {
    const button = part(`tab-${tab}`);
    button?.addEventListener('click', () => {
      for (const other of tabs) {
        part(`tab-${other}`)?.classList.toggle('mt-on', other === tab);
        const list = part(other);
        if (list) list.hidden = other !== tab;
      }
    });
  }

  const render = (state: MytownHudState) => {
    const genesis = part('genesis');
    const hud = part('hud');
    if (genesis) genesis.hidden = Boolean(state.keyword);
    if (hud) hud.hidden = !state.keyword;
    if (!state.keyword) {
      const status = part('genesis-status');
      if (status && state.phase !== 'generating') {
        status.className = 'mt-status' + (state.error ? '' : ' busy');
        status.textContent = state.error || (state.phase === 'generating' ? '世界之魂正在推演…' : '');
      }
      return;
    }
    const set = (name: string, value: string) => {
      const el = part(name);
      if (el) el.textContent = value;
    };
    set('world-name', state.worldName);
    set('tick', `Tick ${state.tick}`);
    set('time', state.gameTime);
    set('season', `${state.season}季`);
    set('weather', state.weather);
    set('population', `人口 ${state.population}`);
    set('mayor', `镇长 ${state.mayor}`);
    set('directive', state.directive || '镇长尚未发布纲领。');
    const phase = part('phase');
    if (phase) {
      phase.textContent = state.error ? '模型异常' : state.paused ? '已暂停'
        : state.phase === 'thinking' ? '推演中…' : '运行中';
      phase.className = 'mt-phase' + (state.error ? ' error' : '');
    }
    const pause = part('pause') as HTMLButtonElement | null;
    if (pause) {
      pause.textContent = state.paused ? '恢复' : '暂停';
      pause.disabled = state.phase === 'generating';
    }
    const generate = part('generate') as HTMLButtonElement | null;
    if (generate) generate.disabled = state.phase === 'generating';
    const modelInput = part('model-text') as HTMLInputElement | null;
    if (modelInput && document.activeElement !== modelInput) modelInput.value = state.model;
    const providerSelect = part('provider') as HTMLSelectElement | null;
    if (providerSelect && document.activeElement !== providerSelect) providerSelect.value = state.provider;
    const list = (name: string, rows: readonly string[]) => {
      const el = part(name);
      if (el) el.innerHTML = rows.map(row => `<li>${esc(row)}</li>`).join('');
    };
    list('events', state.events);
    list('dialogues', state.dialogues);
    list('thoughts', state.thoughts);
    if (state.error) toast(state.error, true);
    try {
      if (state.snapshot) localStorage.setItem(STORAGE_KEY, JSON.stringify(state.snapshot));
    } catch {
      // 隐私模式或容量不足时忽略持久化
    }
  };

  disposers.push(channel.onState(render));
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved) channel.send({ kind: 'restore', state: JSON.parse(saved) });
  } catch {
    // 忽略损坏的本地存档
  }
  const first = channel.read();
  if (first) render(first);

  return {
    host: ui.host,
    signal: ui.signal,
    resourceUrl: reference => ui.resourceUrl(reference),
    dispose: () => {
      for (const release of disposers.reverse()) release();
    },
  };
}

export type { MytownCommand };
