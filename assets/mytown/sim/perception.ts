import { short, TERRAIN_CODES, tileAt } from './state.ts';
import { MAYOR_SYSTEM, REPLY_SYSTEM, RESIDENT_SYSTEM } from './prompts.ts';
import type { Agent, SimSettings, WorldState } from './types.ts';

const CODE_LABELS = Object.entries(TERRAIN_CODES)
  .map(([code, info]) => `${code}=${info.label}`).join(' ');

function agentLine(agent: Agent): string {
  const tags = [agent.is_mayor ? '镇长' : '', agent.is_user ? '用户化身' : ''].filter(Boolean).join('，');
  return `#${agent.id} ${agent.name}（${agent.role}${tags ? '，' + tags : ''}）` +
    `@(${agent.x},${agent.y}) 心情${Math.round(agent.mood)} 任务:${short(agent.task, 40)}`;
}

export function worldOverview(state: WorldState, settings: SimSettings): string {
  const history = settings.simulation.history_limit;
  const climate = state.climate;
  const lines: string[] = [
    `世界：${state.name}（关键词：${state.keyword}）`,
    `Tick ${state.tick}｜${state.game_time.label}｜${climate.season}季 / ${climate.weather}`,
    `气候规律：${short(climate.rules, 220)}`,
    `世界简报：${short(state.summary, 500)}`,
    `镇长纲领：${short(state.directive, 200)}`,
    `地图 ${state.map.width}x${state.map.height}（${CODE_LABELS}）:`,
    ...state.map.tiles,
    '',
    '自然资源：' + (state.resources.slice(0, 40).map(r =>
      `#${r.id} ${r.kind}→${r.item} x${r.amount} @(${r.x},${r.y})`).join('；') || '无'),
    '人工场所：' + (state.places.slice(0, 40).map(p =>
      `${p.label}[${p.kind}] @(${p.x},${p.y})`).join('；') || '无（尚无人工建筑）'),
    '在建工程：' + (state.projects.slice(0, 12).map(p =>
      `${p.label} @(${p.x},${p.y}) ${p.status} ${p.progress}%`).join('；') || '无'),
    '动物：' + (state.animals.slice(0, 20).map(a =>
      `${a.kind} @(${a.x},${a.y})`).join('；') || '无'),
    '居民：',
    ...state.agents.filter(a => !a.is_user).slice(0, 30).map(agentLine),
    '关系：' + (state.relations.slice(0, 20).map(r =>
      `${short(r.a, 20)}-${short(r.b, 20)} ${short(r.type, 20)} ${short(r.detail, 30)}`).join('；') || '无'),
    '最近事件：',
    ...state.events.slice(-Math.max(4, Math.floor(history / 2))).map(e =>
      `#${e.tick} ${short(e.who, 20)} ${short(e.action, 20)}: ${short(e.detail, 100)}`),
    '最近对话：',
    ...state.dialogues.slice(-10).map(d =>
      `#${d.tick} ${short(d.speaker, 16)}→${short(d.listener, 16)}: ${short(d.text, 100)}`),
  ];
  const pending = state.intents.filter(i => i.status === 'pending');
  if (pending.length) {
    lines.push('待处理的用户指令：');
    lines.push(...pending.slice(-8).map(i => `- ${short(i.text, 160)}`));
  }
  return lines.join('\n');
}

export function mayorPrompt(state: WorldState, settings: SimSettings): [string, string] {
  const sim = settings.simulation;
  const caps = `本 tick 上限：最多新增 ${sim.max_recruits_per_tick} 名居民、${sim.max_new_places_per_tick} 处场所。请循序渐进。`;
  return [MAYOR_SYSTEM, worldOverview(state, settings) + '\n\n' + caps];
}

export function residentPrompt(state: WorldState, agent: Agent, settings: SimSettings): [string, string] {
  const { x, y } = agent;
  const radius = 4;
  const { width, height } = state.map;
  const nearby: string[] = [];
  for (let ty = Math.max(0, y - radius); ty <= Math.min(height - 1, y + radius); ty++) {
    let line = '';
    for (let tx = Math.max(0, x - radius); tx <= Math.min(width - 1, x + radius); tx++) {
      line += tileAt(state, tx, ty);
    }
    nearby.push(line);
  }
  const dist = (item: { x: number; y: number }) => Math.abs(item.x - x) + Math.abs(item.y - y);
  const resources = [...state.resources].sort((a, b) => dist(a) - dist(b)).slice(0, 6);
  const places = [...state.places].sort((a, b) => dist(a) - dist(b)).slice(0, 6);
  const people = state.agents.filter(a => a.id !== agent.id).sort((a, b) => dist(a) - dist(b)).slice(0, 6);
  const myDialogues = state.dialogues.filter(
    d => d.speaker === agent.name || d.listener === agent.name,
  ).slice(-6);

  const text = [
    `你是：${agentLine(agent)}`,
    `简介：${short(agent.bio, 180)}`,
    `近期记忆：${agent.memory.slice(-6).map(m => short(m, 70)).join('；') || '无'}`,
    `镇长纲领：${short(state.directive, 160)}`,
    `周边地形（中心为你，半径${radius}，${CODE_LABELS}）:`,
    ...nearby,
    '附近资源：' + (resources.map(r => `${r.kind}→${r.item} @(${r.x},${r.y}) 余${r.amount}`).join('；') || '无'),
    '附近场所：' + (places.map(p => `${p.label}[${p.kind}] @(${p.x},${p.y})`).join('；') || '无'),
    '附近人物：' + (people.map(a => short(agentLine(a), 70)).join('；') || '无'),
    '与我有关的对话：' + (myDialogues.map(d => `${d.speaker}→${d.listener}: ${short(d.text, 80)}`).join('；') || '无'),
    '最近事件：' + (state.events.slice(-6).map(e => short(e.detail, 60)).join('；') || '无'),
    `地图尺寸：${width}x${height}，请选择地图内的目标坐标。`,
  ].join('\n');
  return [RESIDENT_SYSTEM, text];
}

export function replyPrompt(state: WorldState, agent: Agent, text: string): [string, string] {
  const user = [
    `你是：${agentLine(agent)}`,
    `简介：${short(agent.bio, 180)}`,
    `近期记忆：${agent.memory.slice(-6).map(m => short(m, 70)).join('；') || '无'}`,
    `镇长纲领：${short(state.directive, 160)}`,
    `当前任务：${short(agent.task, 80)}`,
    `世界：${state.name}，${state.climate.season}季 ${state.climate.weather}，Tick ${state.tick}`,
    `用户化身对你说：${text}`,
  ].join('\n');
  return [REPLY_SYSTEM, user];
}
