import { defineGameChannel } from '@forgeax/engine/app';
import type { WorldState } from '../mytown/sim/types.ts';

/** 世界模拟引擎（Engine 域）与 HUD（Frontend 域）之间的契约。 */
export interface MytownHudState {
  readonly phase: string;
  readonly error: string;
  readonly model: string;
  readonly provider: string;
  readonly tick: number;
  readonly worldName: string;
  readonly keyword: string;
  readonly season: string;
  readonly weather: string;
  readonly gameTime: string;
  readonly population: number;
  readonly mayor: string;
  readonly directive: string;
  readonly summary: string;
  readonly climateRules: string;
  readonly lastTickSeconds: number;
  readonly events: readonly string[];
  readonly dialogues: readonly string[];
  readonly thoughts: readonly string[];
  readonly paused: boolean;
  readonly snapshot?: unknown;
}

export type MytownCommand =
  | { kind: 'generate'; keyword: string }
  | { kind: 'command'; text: string }
  | { kind: 'talk'; agentId: number; text: string }
  | { kind: 'move'; x: number; y: number }
  | { kind: 'model'; model: string }
  | { kind: 'provider'; provider: 'ollama' | 'openai'; apiKey?: string }
  | { kind: 'pause'; paused: boolean }
  | { kind: 'restore'; state: unknown };

export const MytownHud = defineGameChannel<MytownHudState, MytownCommand>('mytown/hud', {
  command: isCommand,
});

function isCommand(value: unknown): value is MytownCommand {
  if (!value || typeof value !== 'object') return false;
  const obj = value as Record<string, unknown>;
  return typeof obj.kind === 'string' && [
    'generate', 'command', 'talk', 'move', 'model', 'provider', 'pause', 'restore',
  ].includes(obj.kind);
}

export function toHudState(state: WorldState | null, info: {
  phase: string; error: string; model: string; provider: string; lastTickSeconds: number;
  thoughts: string[]; paused: boolean;
}): MytownHudState {
  if (!state) {
    return {
      phase: info.phase, error: info.error, model: info.model, provider: info.provider, tick: 0,
      worldName: 'mytown', keyword: '', season: '-', weather: '-', gameTime: '-',
      population: 0, mayor: '-', directive: '', summary: '', climateRules: '',
      lastTickSeconds: info.lastTickSeconds, events: [], dialogues: [],
      thoughts: info.thoughts, paused: info.paused, snapshot: undefined,
    };
  }
  return {
    phase: info.phase, error: info.error, model: info.model, provider: info.provider, tick: state.tick,
    worldName: state.name, keyword: state.keyword,
    season: state.climate.season, weather: state.climate.weather,
    gameTime: state.game_time.label,
    population: state.agents.filter(a => !a.is_user).length,
    mayor: state.agents.find(a => a.is_mayor)?.name ?? '-',
    directive: state.directive, summary: state.summary,
    climateRules: state.climate.rules,
    lastTickSeconds: info.lastTickSeconds,
    events: state.events.slice(-12).reverse().map(e => `#${e.tick} ${e.who} ${e.action}：${e.detail}`),
    dialogues: state.dialogues.slice(-12).map(d => `#${d.tick} ${d.speaker}→${d.listener}：${d.text}`),
    thoughts: info.thoughts,
    paused: info.paused,
    snapshot: state,
  };
}
