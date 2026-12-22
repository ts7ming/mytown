import type { JsonObject, LLMClient, LLMResult } from './types.ts';
import type { SimSettings } from './types.ts';

const THINK_RE = /<think>[\s\S]*?<\/think>/g;
const FENCE_RE = /```(?:json)?\s*([\s\S]*?)```/gi;

export function extractJson(text: string): JsonObject {
  const cleaned = (text || '').replace(THINK_RE, '').trim();
  const candidates: string[] = [cleaned];
  for (const match of cleaned.matchAll(FENCE_RE)) {
    candidates.push((match[1] ?? '').trim());
  }
  const start = cleaned.indexOf('{');
  const end = cleaned.lastIndexOf('}');
  if (start >= 0 && end > start) candidates.push(cleaned.slice(start, end + 1));

  for (const candidate of candidates) {
    if (!candidate) continue;
    try {
      const parsed: unknown = JSON.parse(candidate);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        return parsed as JsonObject;
      }
    } catch {
      let index = 0;
      while (index < candidate.length) {
        const pos = candidate.indexOf('{', index);
        if (pos < 0) break;
        try {
          const parsed: unknown = JSON.parse(
            candidate.slice(pos, balancedEnd(candidate, pos) + 1),
          );
          if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
            return parsed as JsonObject;
          }
        } catch {
          // 继续扫描下一个候选起点
        }
        index = pos + 1;
      }
    }
  }
  throw new Error('模型未返回合法 JSON 对象');
}

function balancedEnd(text: string, start: number): number {
  let depth = 0;
  let inString = false;
  let escaped = false;
  for (let i = start; i < text.length; i++) {
    const ch = text[i];
    if (inString) {
      if (escaped) escaped = false;
      else if (ch === '\\') escaped = true;
      else if (ch === '"') inString = false;
      continue;
    }
    if (ch === '"') inString = true;
    else if (ch === '{') depth++;
    else if (ch === '}') {
      depth--;
      if (depth === 0) return i;
    }
  }
  return -1;
}

export class OllamaClient implements LLMClient {
  readonly provider = 'ollama' as const;

  constructor(private readonly settings: SimSettings) {}

  get baseUrl(): string {
    return this.settings.ollama.base_url.replace(/\/+$/, '');
  }

  get model(): string {
    return this.settings.ollama.model;
  }

  async tags(): Promise<{ ok: boolean; models: string[]; error?: string }> {
    try {
      const response = await fetch(`${this.baseUrl}/api/tags`, {
        signal: AbortSignal.timeout(3000),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json() as { models?: Array<{ name?: string }> };
      return {
        ok: true,
        models: (payload.models ?? []).map(m => m.name ?? '').filter(Boolean).sort(),
      };
    } catch (err) {
      return { ok: false, models: [], error: String(err).slice(0, 200) };
    }
  }

  async chat(system: string, user: string): Promise<LLMResult> {
    const cfg = this.settings.ollama;
    const body: Record<string, unknown> = {
      model: this.model,
      messages: [
        { role: 'system', content: system },
        { role: 'user', content: user },
      ],
      stream: false,
      options: {
        temperature: cfg.temperature,
        num_predict: cfg.num_predict,
      },
    };
    if ('think' in cfg) body.think = cfg.think;

    const started = performance.now();
    let response: Response;
    try {
      response = await fetch(`${this.baseUrl}/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(cfg.timeout * 1000),
      });
    } catch (err) {
      throw new Error(`Ollama 请求失败：${String(err)}`);
    }
    if (!response.ok) {
      throw new Error(`Ollama 返回 HTTP ${response.status}`);
    }
    const payload = await response.json() as { message?: { content?: string } };
    const raw = payload.message?.content ?? '';
    if (!raw.trim()) throw new Error('Ollama 返回了空内容');
    return {
      data: extractJson(raw),
      raw,
      model: this.model,
      seconds: Math.round((performance.now() - started) / 100) / 10,
    };
  }
}
