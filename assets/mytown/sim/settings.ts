import type { SimSettings } from './types.ts';
import { LLM_CONFIG } from './llm.config.ts';

export const DEFAULT_SETTINGS: SimSettings = {
  ...structuredClone(LLM_CONFIG),
  simulation: {
    seconds_per_tick: 20,
    minutes_per_tick: 5,
    start_hour: 8,
    resident_decisions_per_tick: 12,
    max_new_places_per_tick: 3,
    max_recruits_per_tick: 2,
    history_limit: 24,
  },
  world: {
    width: 40,
    height: 26,
    suggested_keywords: ['平原', '海岛', '江南', '山林', '沙漠绿洲', '高原湖泊'],
  },
};

export function mergeSettings(override?: Partial<SimSettings>): SimSettings {
  const base = structuredClone(DEFAULT_SETTINGS);
  if (!override) return base;
  return {
    provider: override.provider ?? base.provider,
    ollama: { ...base.ollama, ...(override.ollama ?? {}) },
    openai: { ...base.openai, ...(override.openai ?? {}) },
    simulation: { ...base.simulation, ...(override.simulation ?? {}) },
    world: { ...base.world!, ...(override.world ?? {}) },
  };
}
