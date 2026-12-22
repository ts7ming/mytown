import { OllamaClient } from './ollama.ts';
import { OpenAIClient } from './openai.ts';
import type { LLMClient, SimSettings } from './types.ts';

/** 按当前 provider 创建模型客户端；切换 provider 后需重建。 */
export function createLLMClient(settings: SimSettings): LLMClient {
  return settings.provider === 'openai'
    ? new OpenAIClient(settings)
    : new OllamaClient(settings);
}
