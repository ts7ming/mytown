import { mayorPrompt, replyPrompt, residentPrompt } from './perception.ts';
import { WORLD_SYSTEM } from './prompts.ts';
import type { Agent, LLMClient, LLMResult, SimSettings, WorldState } from './types.ts';

export class WorldSoul {
  async generate(keyword: string, client: LLMClient, settings: SimSettings): Promise<LLMResult> {
    const user = `关键词：${keyword}\n地图尺寸：${settings.world!.width} x ${settings.world!.height}\n请据此设计原始自然世界，并输出完整 JSON。`;
    let result = await client.chat(WORLD_SYSTEM, user);
    if (!this._isComplete(result.data)) {
      const correction = '上一次输出缺少必要字段（map.tiles 或 mayor）。请重新输出完整 JSON，务必包含 width/height 与等长等高的 tiles 行，以及 mayor 对象。\n\n' + user;
      result = await client.chat(WORLD_SYSTEM, correction);
    }
    if (!this._isComplete(result.data)) throw new Error('世界之魂返回缺少地图或镇长字段');
    return result;
  }

  private _isComplete(data: Record<string, unknown>): boolean {
    const map = data.map;
    const mayor = data.mayor;
    return !!map && typeof map === 'object' && Array.isArray((map as Record<string, unknown>).tiles)
      && ((map as Record<string, unknown>).tiles as unknown[]).length > 0
      && !!mayor && typeof mayor === 'object' && Boolean((mayor as Record<string, unknown>).name);
  }
}

export class MayorSoul {
  async decide(state: WorldState, client: LLMClient, settings: SimSettings): Promise<LLMResult> {
    const [system, user] = mayorPrompt(state, settings);
    return client.chat(system, user);
  }
}

export class ResidentSoul {
  async decide(state: WorldState, agent: Agent, client: LLMClient, settings: SimSettings): Promise<LLMResult> {
    const [system, user] = residentPrompt(state, agent, settings);
    return client.chat(system, user);
  }

  async reply(state: WorldState, agent: Agent, text: string,
              client: LLMClient, settings: SimSettings): Promise<LLMResult> {
    const [system, user] = replyPrompt(state, agent, text);
    return client.chat(system, user);
  }
}
