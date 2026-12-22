import type { JsonObject, LLMClient, LLMResult, SimSettings } from './types.ts';
import { extractJson } from './ollama.ts';

interface ChatChoice {
  message?: {
    content?: string | null;
    reasoning_content?: string | null;
  };
  finish_reason?: string | null;
}

interface ChatPayload {
  choices?: ChatChoice[];
  usage?: { completion_tokens?: number; total_tokens?: number };
  error?: { message?: string; type?: string };
}

/** OpenAI 兼容模式客户端（百炼 compatible-mode、OpenAI 及兼容网关）。 */
export class OpenAIClient implements LLMClient {
  readonly provider = 'openai' as const;

  constructor(private readonly settings: SimSettings) {}

  get baseUrl(): string {
    return this.settings.openai.base_url.replace(/\/+$/, '');
  }

  get model(): string {
    return this.settings.openai.model;
  }

  private headers(): Record<string, string> {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    const key = this.settings.openai.api_key.trim();
    if (key) headers.Authorization = `Bearer ${key}`;
    return headers;
  }

  async tags(): Promise<{ ok: boolean; models: string[]; error?: string }> {
    try {
      const response = await fetch(`${this.baseUrl}/models`, {
        headers: this.headers(),
        signal: AbortSignal.timeout(5000),
      });
      if (!response.ok) throw new Error(await errorBody(response));
      const payload = await response.json() as { data?: Array<{ id?: string }> };
      return {
        ok: true,
        models: (payload.data ?? []).map(m => m.id ?? '').filter(Boolean).sort(),
      };
    } catch (err) {
      return { ok: false, models: [], error: String(err).slice(0, 200) };
    }
  }

  async chat(system: string, user: string): Promise<LLMResult> {
    const cfg = this.settings.openai;
    const body: JsonObject = {
      model: this.model,
      messages: [
        { role: 'system', content: system },
        { role: 'user', content: user },
      ],
      temperature: cfg.temperature,
      max_tokens: cfg.max_tokens,
      stream: false,
      // 百炼 compatible-mode 支持；思考模型关闭思考可避免 token 全耗在 reasoning 上。
      enable_thinking: false,
    };
    const started = performance.now();
    let response: Response;
    try {
      response = await fetch(`${this.baseUrl}/chat/completions`, {
        method: 'POST',
        headers: this.headers(),
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(cfg.timeout * 1000),
      });
    } catch (err) {
      throw new Error(`OpenAI 兼容接口请求失败：${String(err)}`);
    }
    const payload = await response.json().catch(() => ({})) as ChatPayload;
    if (!response.ok) {
      throw new Error(
        `OpenAI 兼容接口返回 HTTP ${response.status}：${payload.error?.message ?? await errorBody(response)}`,
      );
    }
    const choice = payload.choices?.[0];
    const message = choice?.message;
    const content = str(message?.content);
    const reasoning = str(message?.reasoning_content);
    // 部分思考模型把最终 JSON 放在 reasoning_content，content 为空。
    const candidates = [content, reasoning].filter(Boolean);
    if (!candidates.length) {
      throw new Error(
        `OpenAI 兼容接口返回了空内容（finish_reason=${choice?.finish_reason ?? '?'}，`
        + `completion_tokens=${payload.usage?.completion_tokens ?? '?'}）。`
        + '若使用 qwen3 等思考模型，请确认 enable_thinking=false 或增大 max_tokens。',
      );
    }
    for (const raw of candidates) {
      try {
        return {
          data: extractJson(raw),
          raw,
          model: this.model,
          seconds: Math.round((performance.now() - started) / 100) / 10,
        };
      } catch {
        // 继续尝试下一个候选字段
      }
    }
    throw new Error(
      `OpenAI 兼容接口返回内容中未找到 JSON（finish_reason=${choice?.finish_reason ?? '?'}）：`
      + candidates[0].slice(0, 200),
    );
  }
}

function str(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

async function errorBody(response: Response): Promise<string> {
  try {
    return (await response.text()).slice(0, 300);
  } catch {
    return '';
  }
}
