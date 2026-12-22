import type { Agent, Animal, Dialogue, JsonObject, Place, Project, ResourceNode, SimSettings, TerrainCode, TownEvent, UserIntent, WorldState } from './types.ts';

export const TERRAIN_CODES: Record<TerrainCode, { label: string; color: string; height: number }> = {
  g: { label: '草地', color: '#a7d18b', height: 0 },
  f: { label: '森林', color: '#5c9458', height: 0.12 },
  w: { label: '水域', color: '#6fa8dc', height: -0.45 },
  s: { label: '沙地', color: '#e3d3a3', height: -0.08 },
  r: { label: '岩地', color: '#9ba3ab', height: 0.2 },
  m: { label: '山地', color: '#7b7f85', height: 0.55 },
  p: { label: '沼泽', color: '#8fa876', height: -0.18 },
  i: { label: '雪地', color: '#e8eef2', height: 0.3 },
};

const CODE_ALIASES: Record<string, TerrainCode> = {
  grass: 'g', plain: 'g', '平原': 'g', '草地': 'g', g: 'g',
  forest: 'f', '树林': 'f', '森林': 'f', f: 'f',
  water: 'w', sea: 'w', lake: 'w', river: 'w', '水': 'w', w: 'w',
  sand: 's', beach: 's', '沙': 's', s: 's',
  rock: 'r', stone: 'r', '岩': 'r', r: 'r',
  mountain: 'm', hill: 'm', '山': 'm', m: 'm',
  marsh: 'p', swamp: 'p', '湿地': 'p', p: 'p',
  snow: 'i', ice: 'i', '雪': 'i', i: 'i',
};

const AGENT_COLORS = ['#0969da', '#8250df', '#bc4c00', '#1a7f37', '#9a6700', '#0550df'];
const EVENT_LIMIT = 200;
const DIALOGUE_LIMIT = 120;

export function short(value: unknown, limit = 120): string {
  return String(value ?? '').replace(/\n/g, ' ').slice(0, limit);
}
export function num(value: unknown, fallback = 0): number {
  const n = typeof value === 'number' ? value : Number(value);
  return Number.isFinite(n) ? n : fallback;
}
export function coord(value: unknown, fallback = 0): number {
  return Math.round(num(value, fallback));
}
export function asList(value: unknown): JsonObject[] {
  if (Array.isArray(value)) return value.filter((x): x is JsonObject => !!x && typeof x === 'object' && !Array.isArray(x));
  if (value && typeof value === 'object') return [value as JsonObject];
  return [];
}
function colorOf(value: unknown, fallback: string): string {
  const text = String(value ?? '').trim();
  return /^#([0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8})$/i.test(text) ? text : fallback;
}
function clamp(value: number, low: number, high: number): number {
  return Math.max(low, Math.min(high, value));
}
function nextId(rows: Array<{ id: number }>): number {
  return rows.reduce((max, row) => Math.max(max, row.id), 0) + 1;
}

export function emptyState(keyword = ''): WorldState {
  return {
    keyword, name: '未命名的世界', summary: '', tick: 0,
    game_time: { hour: 8, minute: 0, label: '第 1 日 08:00' },
    climate: { season: '-', weather: '-', rules: '' },
    map: { width: 0, height: 0, tiles: [] },
    resources: [], places: [], agents: [], animals: [], projects: [],
    relations: [], directive: '', events: [], dialogues: [], intents: [],
  };
}

export function normalizeTiles(raw: unknown, width: number, height: number): string[] {
  const rows = Array.isArray(raw) ? raw.map(x => String(x)) : [];
  const result: string[] = [];
  for (let y = 0; y < height; y++) {
    const line = rows[y] ?? '';
    let out = '';
    for (let x = 0; x < width; x++) {
      const token = (line[x] ?? 'g').trim().toLowerCase();
      out += CODE_ALIASES[token] ?? 'g';
    }
    result.push(out);
  }
  return result;
}

export function tileAt(state: WorldState, x: number, y: number): TerrainCode {
  const row = state.map.tiles[y];
  const code = row?.[x] ?? 'g';
  return (code in TERRAIN_CODES ? code : 'g') as TerrainCode;
}

export function bridgeTiles(state: WorldState): Set<string> {
  const result = new Set<string>();
  for (const p of state.places) {
    const label = `${p.kind} ${p.label}`;
    if (label.includes('桥') || label.toLowerCase().includes('bridge')) {
      result.add(`${p.x},${p.y}`);
    }
  }
  return result;
}

export function isPassable(state: WorldState, x: number, y: number): boolean {
  const { width, height } = state.map;
  if (x < 0 || y < 0 || x >= width || y >= height) return false;
  if (tileAt(state, x, y) !== 'w') return true;
  return bridgeTiles(state).has(`${x},${y}`);
}

export function findPassableNear(state: WorldState, x: number, y: number, maxRadius = 12): [number, number] {
  const { width, height } = state.map;
  const cx = clamp(coord(x, Math.floor(width / 2)), 0, Math.max(0, width - 1));
  const cy = clamp(coord(y, Math.floor(height / 2)), 0, Math.max(0, height - 1));
  if (isPassable(state, cx, cy)) return [cx, cy];
  for (let radius = 1; radius <= maxRadius; radius++) {
    for (let dy = -radius; dy <= radius; dy++) {
      for (let dx = -radius; dx <= radius; dx++) {
        if (Math.max(Math.abs(dx), Math.abs(dy)) !== radius) continue;
        if (isPassable(state, cx + dx, cy + dy)) return [cx + dx, cy + dy];
      }
    }
  }
  return [cx, cy];
}

export function pathBetween(state: WorldState, start: [number, number], goal: [number, number], limit = 4000): Array<[number, number]> {
  const [sx, sy] = start;
  let [gx, gy] = goal;
  const { width, height } = state.map;
  if (sx < 0 || sy < 0 || sx >= width || sy >= height || gx < 0 || gy < 0 || gx >= width || gy >= height) return [];
  if (!isPassable(state, gx, gy)) [gx, gy] = findPassableNear(state, gx, gy);
  if (sx === gx && sy === gy) return [[sx, sy]];
  const key = (x: number, y: number) => `${x},${y}`;
  const prev = new Map<string, [number, number]>([[key(sx, sy), [sx, sy]]]);
  const queue: Array<[number, number]> = [[sx, sy]];
  let expansions = 0;
  while (queue.length && expansions++ < limit) {
    const [cx, cy] = queue.shift()!;
    if (cx === gx && cy === gy) break;
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const nx = cx + dx, ny = cy + dy;
      const nk = key(nx, ny);
      if (!prev.has(nk) && isPassable(state, nx, ny)) {
        prev.set(nk, [cx, cy]);
        queue.push([nx, ny]);
      }
    }
  }
  const gk = key(gx, gy);
  if (!prev.has(gk)) return [[sx, sy]];
  const path: Array<[number, number]> = [];
  let cur: [number, number] = [gx, gy];
  while (cur[0] !== sx || cur[1] !== sy) {
    path.push(cur);
    cur = prev.get(key(cur[0], cur[1]))!;
  }
  path.reverse();
  return [[sx, sy], ...path];
}

function normalizeRows<T extends { id: number; x: number; y: number }>(
  raw: JsonObject[], state: WorldState, defaultColor: string,
): { rows: T[]; next: number } {
  const { width, height } = state.map;
  const rows: T[] = [];
  let id = 1;
  for (const item of raw) {
    const row = { ...item } as unknown as T;
    let ident = coord(item.id, 0);
    if (ident < 1 || rows.some(r => r.id === ident)) ident = id;
    id = Math.max(id, ident + 1);
    row.id = ident;
    row.x = clamp(coord(item.x, Math.floor(width / 2)), 0, Math.max(0, width - 1));
    row.y = clamp(coord(item.y, Math.floor(height / 2)), 0, Math.max(0, height - 1));
    const positioned = row as T & { target_x: number; target_y: number };
    positioned.target_x = clamp(coord(item.target_x ?? item.x, row.x), 0, Math.max(0, width - 1));
    positioned.target_y = clamp(coord(item.target_y ?? item.y, row.y), 0, Math.max(0, height - 1));
    (row as T & { color: string }).color = colorOf(item.color, defaultColor);
    rows.push(row);
  }
  return { rows, next: id };
}

export function normalizeState(raw: JsonObject, settings: SimSettings): WorldState {
  const state = emptyState(short(raw.keyword, 40));
  for (const [key, value] of Object.entries(raw)) {
    if (!(key in state)) (state as unknown as JsonObject)[key] = value;
  }
  state.name = short(raw.name, 80) || '未命名的世界';
  state.summary = short(raw.summary, 4000);
  state.keyword = short(raw.keyword, 40) || state.keyword;
  state.tick = Math.max(0, coord(raw.tick, 0));
  state.directive = short(raw.directive, 1000);

  const gt = (raw.game_time && typeof raw.game_time === 'object' ? raw.game_time : {}) as JsonObject;
  const hour = clamp(coord(gt.hour, settings.simulation.start_hour), 0, 23);
  const minute = clamp(coord(gt.minute, 0), 0, 59);
  state.game_time = {
    hour, minute,
    label: short(gt.label, 60) || `第 ${Math.floor(state.tick / 288) + 1} 日 ${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}`,
  };

  const climate = (raw.climate && typeof raw.climate === 'object' ? raw.climate : {}) as JsonObject;
  state.climate = {
    season: short(climate.season, 20) || '-',
    weather: short(climate.weather, 20) || '-',
    rules: short(climate.rules, 1500),
  };

  const mapData = (raw.map && typeof raw.map === 'object' ? raw.map : {}) as JsonObject;
  const width = clamp(coord(mapData.width, settings.world?.width ?? 40), 12, 80);
  const height = clamp(coord(mapData.height, settings.world?.height ?? 26), 10, 60);
  state.map = { width, height, tiles: normalizeTiles(mapData.tiles, width, height) };

  const res = normalizeRows<ResourceNode>(asList(raw.resources), state, '#2da44e');
  state.resources = res.rows.map(r => ({
    ...r,
    kind: short(r.kind, 40) || '资源',
    item: short(r.item, 40) || '物产',
    amount: Math.max(0, num(r.amount, 5)),
    desc: short(r.desc, 200),
  }));

  const places = normalizeRows<Place>(asList(raw.places), state, '#8250df');
  state.places = places.rows.map(p => ({
    ...p, kind: short(p.kind, 40) || '场所',
    label: short(p.label, 40) || p.kind, desc: short(p.desc, 300),
  }));

  const agents = normalizeRows<Agent>(asList(raw.agents), state, '#57606a');
  state.agents = agents.rows.map((a, index) => ({
    ...a,
    name: short(a.name, 40) || `居民${a.id}`,
    role: short(a.role, 40) || '居民',
    bio: short(a.bio, 600),
    task: short(a.task, 160),
    action: short(a.action, 60),
    thought: short(a.thought, 600),
    mood: clamp(num(a.mood, 60), 0, 100),
    is_mayor: Boolean(a.is_mayor),
    is_user: Boolean(a.is_user),
    color: a.is_user ? '#cf222e' : (a.color === '#57606a' ? AGENT_COLORS[index % AGENT_COLORS.length] : a.color),
    memory: Array.isArray(a.memory) ? a.memory.slice(-12).map(m => short(m, 200)) : [],
  }));

  const animals = normalizeRows<Animal>(asList(raw.animals), state, '#8a6d3b');
  state.animals = animals.rows.map(a => ({ ...a, kind: short(a.kind, 40) || '动物' }));

  const projects = normalizeRows<Project>(asList(raw.projects), state, '#9a6700');
  state.projects = projects.rows.map(p => ({
    ...p, label: short(p.label, 60) || '工程',
    status: short(p.status, 20) || 'active',
    progress: clamp(num(p.progress, 0), 0, 100),
  }));

  state.relations = asList(raw.relations).slice(0, 60);
  state.events = asList(raw.events).slice(-EVENT_LIMIT) as unknown as TownEvent[];
  state.dialogues = asList(raw.dialogues).slice(-DIALOGUE_LIMIT) as unknown as Dialogue[];
  state.intents = asList(raw.intents).slice(-40) as unknown as UserIntent[];

  state.events.forEach((row, index) => {
    row.id ??= index + 1;
    row.tick ??= state.tick;
  });
  state.dialogues.forEach((row, index) => {
    row.id ??= index + 1;
    row.tick ??= state.tick;
  });
  state.intents.forEach((row, index) => {
    row.id ??= index + 1;
    row.tick ??= state.tick;
  });
  return state;
}

export function makeAgent(raw: JsonObject, state: WorldState, id: number, defaults: {
  is_mayor?: boolean; is_user?: boolean; role?: string; color?: string;
}): Agent {
  const [x, y] = findPassableNear(state, num(raw.x, state.map.width / 2), num(raw.y, state.map.height / 2));
  return {
    id,
    name: short(raw.name, 40) || `居民${id}`,
    role: short(defaults.role ?? raw.role, 40) || '居民',
    bio: short(raw.bio, 600),
    x, y, target_x: x, target_y: y,
    task: short(raw.task, 160),
    action: short(raw.action, 60),
    thought: short(raw.thought, 600),
    mood: clamp(num(raw.mood, 65), 0, 100),
    color: colorOf(raw.color, defaults.color ?? '#8250df'),
    is_mayor: Boolean(defaults.is_mayor),
    is_user: Boolean(defaults.is_user),
    memory: [],
  };
}

export function nextIdOf<T extends { id: number }>(rows: T[]): number {
  return nextId(rows);
}
