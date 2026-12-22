import type { SimSettings } from './types.ts';

/**
 * 大模型配置（独立文件）。
 * api_key 故意留空：浏览器端请通过 HUD 输入；本地开发可填入 config/llm.local.json（已被 gitignore）。
 */
export const LLM_CONFIG: Pick<SimSettings, 'provider' | 'ollama' | 'openai'> = {
  provider: 'openai',
  ollama: {
    base_url: 'http://127.0.0.1:11434',
    model: 'qwen2.5:7b',
    timeout: 600,
    temperature: 0.2,
    num_predict: 4096,
    think: false,
  },
  openai: {
    base_url: 'https://cn-beijing.maas.qianwenaiapi.com/compatible-mode/v1',
    api_key: '',
    model: 'qwen4-max',
    timeout: 600,
    temperature: 0.2,
    max_tokens: 4096,
  },
};
