/** 世界状态与三层灵魂的通用类型，不依赖任何引擎 API。 */
export type TerrainCode = 'g' | 'f' | 'w' | 's' | 'r' | 'm' | 'p' | 'i';
export type JsonObject = Record<string, unknown>;

export type ModelProvider = 'ollama' | 'openai';

export interface SimSettings {
  /** 当前使用的模型后端；默认 ollama。 */
  provider: ModelProvider;
  ollama: {
    base_url: string;
    model: string;
    timeout: number;
    temperature: number;
    num_predict: number;
    think: boolean;
  };
  /** OpenAI 兼容模式（如阿里云百炼 compatible-mode）。 */
  openai: {
    base_url: string;
    api_key: string;
    model: string;
    timeout: number;
    temperature: number;
    max_tokens: number;
  };
  simulation: {
    seconds_per_tick: number;
    minutes_per_tick: number;
    start_hour: number;
    resident_decisions_per_tick: number;
    max_new_places_per_tick: number;
    max_recruits_per_tick: number;
    history_limit: number;
  };
  world?: {
    width: number;
    height: number;
    suggested_keywords?: string[];
  };
}

export interface ResourceNode {
  id: number;
  kind: string;
  item: string;
  amount: number;
  x: number;
  y: number;
  color: string;
  desc: string;
}

export interface Place {
  id: number;
  kind: string;
  label: string;
  x: number;
  y: number;
  color: string;
  desc: string;
}

export interface Agent {
  id: number;
  name: string;
  role: string;
  bio: string;
  x: number;
  y: number;
  target_x: number;
  target_y: number;
  task: string;
  action: string;
  thought: string;
  mood: number;
  color: string;
  is_mayor: boolean;
  is_user: boolean;
  memory: string[];
}

export interface Animal {
  id: number;
  kind: string;
  x: number;
  y: number;
  color: string;
}

export interface Project {
  id: number;
  label: string;
  x: number;
  y: number;
  status: string;
  progress: number;
}

export interface TownEvent {
  id: number;
  tick: number;
  who: string;
  action: string;
  detail: string;
}

export interface Dialogue {
  id: number;
  tick: number;
  speaker: string;
  listener: string;
  text: string;
}

export interface UserIntent {
  id: number;
  tick: number;
  type: string;
  text: string;
  status: string;
}

export interface WorldState {
  keyword: string;
  name: string;
  summary: string;
  tick: number;
  game_time: { hour: number; minute: number; label: string };
  climate: { season: string; weather: string; rules: string };
  map: { width: number; height: number; tiles: string[] };
  resources: ResourceNode[];
  places: Place[];
  agents: Agent[];
  animals: Animal[];
  projects: Project[];
  relations: JsonObject[];
  directive: string;
  events: TownEvent[];
  dialogues: Dialogue[];
  intents: UserIntent[];
}

export interface LLMResult {
  data: JsonObject;
  raw: string;
  model: string;
  seconds: number;
}

export interface LLMClient {
  readonly provider: ModelProvider;
  readonly model: string;
  chat(system: string, user: string): Promise<LLMResult>;
  tags?(): Promise<{ ok: boolean; models: string[]; error?: string }>;
}

export interface ThoughtRecord {
  tick: number;
  soul: string;
  agent: string;
  model: string;
  seconds: number;
  thought: string;
}

export interface EngineStatus {
  phase: 'unborn' | 'generating' | 'thinking' | 'ready' | 'error';
  error: string;
  model: string;
  last_tick_seconds: number;
  thoughts: ThoughtRecord[];
}

export interface IntentResult {
  ok: boolean;
  message: string;
  reply?: string;
}

export type IntentPayload = {
  type?: string;
  action?: string;
  keyword?: string;
  x?: number;
  y?: number;
  to_agent_id?: number;
  text?: string;
  model?: string;
};
