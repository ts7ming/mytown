import { createLLMClient } from './client.ts';
import { MayorSoul, ResidentSoul, WorldSoul } from './souls.ts';
import {
  asList, coord, findPassableNear, makeAgent, nextIdOf, normalizeState, num, pathBetween, short,
} from './state.ts';
import type {
  Agent, EngineStatus, IntentPayload, IntentResult, JsonObject, LLMClient, LLMResult,
  ModelProvider, SimSettings, ThoughtRecord, UserIntent, WorldState,
} from './types.ts';

export class SimulationEngine {
  readonly settings: SimSettings;
  client: LLMClient;
  state: WorldState | null = null;
  phase: EngineStatus['phase'] = 'unborn';
  error = '';
  lastTickSeconds = 0;
  thoughts: ThoughtRecord[] = [];
  private residentCursor = 0;
  private readonly worldSoul = new WorldSoul();
  private readonly mayorSoul = new MayorSoul();
  private readonly residentSoul = new ResidentSoul();
  private onChange?: (state: WorldState | null) => void;

  constructor(settings: SimSettings, client?: LLMClient, onChange?: (state: WorldState | null) => void) {
    this.settings = settings;
    this.client = client ?? createLLMClient(settings);
    this.onChange = onChange;
  }

  get model(): string {
    return this.client.model;
  }

  get provider(): ModelProvider {
    return this.client.provider;
  }

  setModel(model: string): boolean {
    const value = short(model, 100).trim();
    if (!value) return false;
    if (this.client.provider === 'openai') this.settings.openai.model = value;
    else this.settings.ollama.model = value;
    return true;
  }

  /** 切换后端并重建客户端；apiKey 仅在 OpenAI 模式下生效。 */
  setProvider(provider: ModelProvider, apiKey?: string): void {
    this.settings.provider = provider;
    if (apiKey !== undefined) this.settings.openai.api_key = short(apiKey, 300).trim();
    this.client = createLLMClient(this.settings);
  }

  status(): EngineStatus {
    return {
      phase: this.phase,
      error: this.error,
      model: this.model,
      last_tick_seconds: this.lastTickSeconds,
      thoughts: this.thoughts.slice(0, 30),
    };
  }

  private logThought(tick: number, soul: string, agent: string, result: LLMResult): void {
    this.thoughts.unshift({
      tick, soul, agent, model: result.model, seconds: result.seconds,
      thought: short(result.data.thought ?? result.data.narrative, 600),
    });
    this.thoughts = this.thoughts.slice(0, 100);
  }

  private appendEvent(state: WorldState, who: unknown, action: unknown, detail: unknown): void {
    state.events.push({
      id: state.events.length + 1, tick: state.tick,
      who: short(who, 40), action: short(action, 40), detail: short(detail, 600),
    });
    state.events = state.events.slice(-200);
  }

  private appendDialogue(state: WorldState, speaker: unknown, listener: unknown, text: unknown): void {
    const value = short(text, 600).trim();
    if (!value) return;
    state.dialogues.push({
      id: state.dialogues.length + 1, tick: state.tick,
      speaker: short(speaker, 40), listener: short(listener, 40), text: value,
    });
    state.dialogues = state.dialogues.slice(-120);
  }

  restore(raw: JsonObject): void {
    this.state = normalizeState(raw, this.settings);
    this.phase = 'ready';
    this.onChange?.(this.state);
  }

  async generateWorld(keyword: string): Promise<WorldState> {
    const key = short(keyword, 40).trim();
    if (!key) throw new Error('请输入世界关键词');
    this.phase = 'generating';
    this.error = '';
    try {
      const result = await this.worldSoul.generate(key, this.client, this.settings);
      const raw: JsonObject = structuredClone(result.data);
      raw.keyword = key;
      raw.places = [];
      raw.projects = [];
      raw.events = [];
      raw.dialogues = [];
      raw.intents = [];
      const mayor = (raw.mayor as JsonObject) ?? {};
      delete raw.mayor;
      const state = normalizeState(raw, this.settings);
      state.agents = [makeAgent(mayor, state, 1, { role: '镇长', is_mayor: true, color: '#0969da' })];
      const mayorAgent = state.agents[0];
      const [ux, uy] = findPassableNear(state, mayorAgent.x + 1, mayorAgent.y);
      state.agents.push(makeAgent({
        name: '你', role: '化身', x: ux, y: uy, mood: 80, color: '#cf222e',
        bio: '用户化身，可自由移动并与居民交谈。', task: '探索世界',
      }, state, 2, { role: '化身', is_user: true, color: '#cf222e' }));
      for (const agent of state.agents) {
        const [x, y] = findPassableNear(state, agent.x, agent.y);
        agent.x = agent.target_x = x;
        agent.y = agent.target_y = y;
      }
      this.appendEvent(state, '世界之魂', '创世', `关键词「${key}」化作 ${state.name}：${short(state.summary, 180)}`);
      this.logThought(0, 'world', '世界之魂', result);
      this.state = state;
      this.phase = 'ready';
      this.residentCursor = 0;
      this.onChange?.(state);
      return state;
    } catch (err) {
      this.phase = 'error';
      this.error = String(err).slice(0, 300);
      throw err;
    }
  }

  private applyMayor(state: WorldState, data: JsonObject): void {
    if (data.season) state.climate.season = short(data.season, 20);
    if (data.weather) state.climate.weather = short(data.weather, 20);
    if (data.climate_rules) state.climate.rules = short(data.climate_rules, 1500);
    if (data.summary) state.summary = short(data.summary, 4000);
    if (data.directive) state.directive = short(data.directive, 1000);

    const sim = this.settings.simulation;
    const { width, height } = state.map;
    const mayor = state.agents.find(a => a.is_mayor) ?? state.agents[0];
    const sx = mayor?.x ?? Math.floor(width / 2);
    const sy = mayor?.y ?? Math.floor(height / 2);

    for (const item of asList(data.recruits).slice(0, sim.max_recruits_per_tick)) {
      if (!item.name) continue;
      const agent = makeAgent(item, state, nextIdOf(state.agents), { color: '#8250df' });
      state.agents.push(agent);
      this.appendEvent(state, agent.name, '加入', `受镇长招募，成为${agent.role}`);
    }

    for (const item of asList(data.assignments)) {
      const agent = state.agents.find(a => a.id === coord(item.agent_id, -1));
      if (agent && !agent.is_user) {
        if (item.role) agent.role = short(item.role, 40);
        if (item.task) agent.task = short(item.task, 160);
      }
    }

    for (const item of asList(data.places).slice(0, sim.max_new_places_per_tick)) {
      const label = short(item.label ?? item.kind, 40).trim();
      if (!label || state.places.some(p => p.label === label)) continue;
      const [x, y] = findPassableNear(state, num(item.x, sx), num(item.y, sy));
      state.places.push({
        id: nextIdOf(state.places),
        kind: short(item.kind, 40) || '场所', label,
        desc: short(item.desc, 300), color: String(item.color ?? '#8250df'), x, y,
      });
      this.appendEvent(state, mayor?.name ?? '镇长', '建成', `${label} @(${x},${y})`);
    }

    for (const item of asList(data.projects)) {
      const label = short(item.label, 60).trim();
      if (!label) continue;
      const existing = state.projects.find(p => p.label === label);
      if (existing) {
        existing.status = short(item.status, 20) || existing.status;
        existing.progress = Math.max(0, Math.min(100, num(item.progress, existing.progress)));
      } else {
        const [x, y] = findPassableNear(state, num(item.x, sx), num(item.y, sy));
        state.projects.push({
          id: nextIdOf(state.projects), label, x, y,
          status: short(item.status, 20) || 'active',
          progress: Math.max(0, Math.min(100, num(item.progress, 0))),
        });
      }
    }

    for (const item of asList(data.resources)) {
      const op = short(item.op, 10).toLowerCase() || 'update';
      if (op === 'add') {
        const [x, y] = findPassableNear(state, num(item.x, sx), num(item.y, sy));
        state.resources.push({
          id: nextIdOf(state.resources),
          kind: short(item.kind, 40) || '资源', item: short(item.item, 40) || '物产',
          amount: Math.max(0, num(item.amount, 5)), x, y,
          color: String(item.color ?? '#2da44e'), desc: short(item.desc, 200),
        });
      } else if (op === 'remove') {
        const rid = coord(item.id, -1);
        state.resources = state.resources.filter(r => r.id !== rid);
      } else {
        const node = state.resources.find(r => r.id === coord(item.id, -1));
        if (node) {
          if (item.amount !== undefined) node.amount = Math.max(0, num(item.amount, node.amount));
          for (const key of ['kind', 'item', 'desc', 'color'] as const) {
            if (item[key]) (node as unknown as JsonObject)[key] = short(item[key], 200);
          }
        }
      }
    }

    for (const item of asList(data.animals)) {
      const kind = short(item.kind, 40).trim();
      if (!kind) continue;
      const [x, y] = findPassableNear(state, num(item.x, sx), num(item.y, sy));
      if (!state.animals.some(a => a.kind === kind && a.x === x && a.y === y)) {
        state.animals.push({
          id: nextIdOf(state.animals), kind, x, y, color: String(item.color ?? '#8a6d3b'),
        });
      }
    }

    for (const item of asList(data.relations)) {
      if (!item.a || !item.b) continue;
      const a = short(item.a, 40), b = short(item.b, 40), type = short(item.type, 30);
      if (!state.relations.some(r => r.a === a && r.b === b && r.type === type)) {
        state.relations.push({ a, b, type, detail: short(item.detail, 120) });
      }
    }
    state.relations = state.relations.slice(-60);

    if (data.narrative) this.appendEvent(state, mayor?.name ?? '镇长', '镇务', data.narrative);
    for (const item of asList(data.events).slice(0, 8)) {
      this.appendEvent(state, item.who ?? '世界', item.action ?? '发生', item.detail ?? '');
    }
    for (const item of asList(data.dialogues).slice(0, 6)) {
      this.appendDialogue(state, item.speaker, item.listener, item.text);
    }
    for (const intent of state.intents) {
      if (intent.status === 'pending') intent.status = 'done';
    }
    state.intents = state.intents.slice(-40);
  }

  private applyResident(state: WorldState, agent: Agent, data: JsonObject): void {
    for (const key of ['thought', 'action', 'task'] as const) {
      if (data[key]) agent[key] = short(data[key], key === 'thought' ? 600 : 160);
    }
    if (data.mood !== undefined) agent.mood = Math.max(0, Math.min(100, num(data.mood, agent.mood)));
    const [tx, ty] = findPassableNear(state, num(data.target_x, agent.x), num(data.target_y, agent.y));
    agent.target_x = tx;
    agent.target_y = ty;
    const memory = short(data.memory, 200).trim();
    if (memory && !agent.memory.includes(memory)) agent.memory = [...agent.memory, memory].slice(-12);
    if (data.dialogue) this.appendDialogue(state, agent.name, data.listener ?? '众人', data.dialogue);
  }

  private advanceGeometry(state: WorldState): void {
    for (const agent of state.agents) {
      const current: [number, number] = [agent.x, agent.y];
      const target: [number, number] = [agent.target_x, agent.target_y];
      if (current[0] !== target[0] || current[1] !== target[1]) {
        const path = pathBetween(state, current, target);
        if (path.length > 1) [agent.x, agent.y] = path[1];
      }
    }
    const minutes = Math.max(1, Math.floor(this.settings.simulation.minutes_per_tick));
    const total = state.tick * minutes;
    const hour = (this.settings.simulation.start_hour + Math.floor(total / 60)) % 24;
    const minute = total % 60;
    const day = Math.floor(total / (60 * 24)) + 1;
    state.game_time = {
      hour, minute,
      label: `第 ${day} 日 ${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}`,
    };
  }

  async step(): Promise<void> {
    if (!this.state) return;
    const started = performance.now();
    this.phase = 'thinking';
    this.error = '';
    const draft: WorldState = structuredClone(this.state);
    try {
      const mayorResult = await this.mayorSoul.decide(draft, this.client, this.settings);
      this.logThought(draft.tick, 'mayor', '镇长', mayorResult);
      this.applyMayor(draft, mayorResult.data);

      const candidates = draft.agents.filter(a => !a.is_user);
      const cap = Math.max(0, Math.floor(this.settings.simulation.resident_decisions_per_tick));
      if (candidates.length && cap > 0) {
        const selected: Agent[] = [];
        for (let i = 0; i < Math.min(cap, candidates.length); i++) {
          selected.push(candidates[(this.residentCursor + i) % candidates.length]);
        }
        this.residentCursor = (this.residentCursor + selected.length) % candidates.length;
        for (const agent of selected) {
          const result = await this.residentSoul.decide(draft, agent, this.client, this.settings);
          this.logThought(draft.tick, 'resident', agent.name, result);
          this.applyResident(draft, agent, result.data);
        }
      }

      draft.tick += 1;
      this.advanceGeometry(draft);
      this.state = normalizeState(draft as unknown as JsonObject, this.settings);
      this.lastTickSeconds = Math.round((performance.now() - started) / 100) / 10;
      this.phase = 'ready';
      this.onChange?.(this.state);
    } catch (err) {
      this.phase = 'error';
      this.error = String(err).slice(0, 300);
      throw err;
    }
  }

  async userIntent(payload: IntentPayload): Promise<IntentResult> {
    const kind = short(payload.type ?? payload.action, 20).trim();
    if (kind === 'generate') {
      const state = await this.generateWorld(String(payload.keyword ?? ''));
      return { ok: true, message: `世界「${state.name}」已诞生` };
    }
    if (!this.state) return { ok: false, message: '请先输入关键词生成世界' };
    const state = this.state;

    if (kind === 'move') {
      const user = state.agents.find(a => a.is_user);
      if (!user) return { ok: false, message: '未找到用户化身' };
      const [tx, ty] = findPassableNear(state, num(payload.x, user.x), num(payload.y, user.y));
      user.target_x = tx;
      user.target_y = ty;
      this.onChange?.(state);
      return { ok: true, message: '化身开始移动' };
    }

    if (kind === 'talk') {
      const agent = state.agents.find(a => a.id === coord(payload.to_agent_id, -1));
      const text = short(payload.text, 600).trim();
      if (!agent || !text) return { ok: false, message: '请选择居民并输入对话内容' };
      this.appendDialogue(state, '你', agent.name, text);
      const result = await this.residentSoul.reply(state, agent, text, this.client, this.settings);
      this.logThought(state.tick, 'resident', agent.name, result);
      const reply = short(result.data.text, 600).trim();
      if (reply) this.appendDialogue(state, agent.name, '你', reply);
      const memory = short(result.data.memory, 200).trim();
      if (memory && !agent.memory.includes(memory)) agent.memory = [...agent.memory, memory].slice(-12);
      this.onChange?.(state);
      return { ok: true, message: reply || '对方沉默片刻', reply };
    }

    if (kind === 'command' || kind === 'order' || kind === 'directive') {
      const text = short(payload.text, 600).trim();
      if (!text) return { ok: false, message: '请输入指令内容' };
      const intent: UserIntent = {
        id: state.intents.length + 1, tick: state.tick,
        type: 'command', text, status: 'pending',
      };
      state.intents.push(intent);
      this.appendDialogue(state, '你', '镇长', text);
      this.onChange?.(state);
      return { ok: true, message: '指令已送达镇长，将在下一次推演中被分析' };
    }

    return { ok: false, message: `未知操作：${kind}` };
  }
}
