import assert from 'node:assert/strict';
import test from 'node:test';
import { SimulationEngine } from '../assets/mytown/sim/engine.ts';
import { OpenAIClient } from '../assets/mytown/sim/openai.ts';
import { extractJson } from '../assets/mytown/sim/ollama.ts';
import { mergeSettings } from '../assets/mytown/sim/settings.ts';
import type { LLMResult, SimSettings } from '../assets/mytown/sim/types.ts';

class FakeClient {
  readonly provider = 'ollama' as const;
  readonly model = 'fake-model';
  calls: Array<[string, string]> = [];
  async chat(system: string, user: string): Promise<LLMResult> {
    this.calls.push([system, user]);
    let data: Record<string, unknown>;
    if (system.includes('你是「世界之魂」')) {
      data = {
        name: '沧澜岛',
        summary: '被海峡环绕的肥沃岛屿，森林与淡水资源丰富。',
        climate: { season: '春', weather: '晴', rules: '四季分明' },
        map: {
          width: 20, height: 12,
          tiles: ['wwwwwwwwwwwwwwwwwwww', ...Array.from({ length: 10 }, () => 'w' + 'g'.repeat(18) + 'w'), 'wwwwwwwwwwwwwwwwwwww'],
        },
        resources: [
          { kind: '野果林', item: '野果', amount: 8, x: 5, y: 4, color: '#1a7f37', desc: '可采集' },
          { kind: '淡泉', item: '水', amount: 6, x: 8, y: 6, color: '#0969da', desc: '清泉' },
        ],
        animals: [{ kind: '海鸟', x: 12, y: 5, color: '#8a6d3b' }],
        mayor: { name: '林澈', role: '镇长', bio: '熟悉农学', x: 10, y: 6, color: '#0969da' },
      };
    } else if (system.includes('你是「镇长之魂」')) {
      data = {
        thought: '先搭建庇护所并招募帮手。', narrative: '镇长勘测了淡泉，决定建立营地。',
        summary: '初创营地。', directive: '优先采集野果与搭建木屋。',
        recruits: [{ name: '阿禾', role: '采集者', bio: '熟悉植物', x: 9, y: 6 }],
        places: [{ kind: '营地', label: '简陋营地', x: 11, y: 6, color: '#9a6700', desc: '庇护所' }],
        projects: [{ label: '搭建粮仓', x: 12, y: 6, status: 'active', progress: 30 }],
        events: [{ who: '林澈', action: '勘测', detail: '发现淡泉' }],
        dialogues: [{ speaker: '林澈', listener: '阿禾', text: '先去采集些野果。' }],
      };
    } else if (user.includes('用户化身对你说')) {
      data = { thought: '回应用户', text: '一起去泉边吧！', memory: '用户邀我同行' };
    } else if (system.includes('你是「居民之魂」')) {
      data = {
        thought: '按纲领去采集野果', action: '采集', task: '采摘野果',
        target_x: 5, target_y: 4, dialogue: '今天果子真多。', mood: 72,
        memory: '在野果林采到果实',
      };
    } else {
      throw new Error('未知的提示词类型');
    }
    return {
      data, raw: '```json\n' + JSON.stringify(data) + '\n```',
      model: 'fake-model', seconds: 0.01,
    };
  }
}

function createEngine(): { engine: SimulationEngine; client: FakeClient; settings: SimSettings } {
  const settings = mergeSettings();
  const client = new FakeClient();
  return { engine: new SimulationEngine(settings, client), client, settings };
}

test('extractJson 处理 think 标签与代码块', () => {
  assert.deepEqual(extractJson('<think>分析</think>\n```json\n{"a": 1}\n```'), { a: 1 });
});

test('创世：纯自然世界、镇长与化身', async () => {
  const { engine } = createEngine();
  assert.equal(engine.phase, 'unborn');
  const state = await engine.generateWorld('海岛');
  assert.equal(state.name, '沧澜岛');
  assert.deepEqual(state.places, []);
  assert.deepEqual(state.projects, []);
  assert.equal(state.agents.length, 2);
  assert.equal(state.agents[0].is_mayor, true);
  assert.equal(state.agents[1].is_user, true);
  assert.equal(engine.status().thoughts[0].soul, 'world');
});

test('tick 推进：镇长与居民均由模型生成', async () => {
  const { engine } = createEngine();
  await engine.generateWorld('海岛');
  await engine.userIntent({ type: 'command', text: '先建一个营地' });
  await engine.step();
  const state = engine.state!;
  assert.equal(state.tick, 1);
  assert.equal(state.places.length, 1);
  assert.equal(state.places[0].label, '简陋营地');
  assert.equal(state.agents.length, 3);
  assert.equal(state.projects[0].progress, 30);
  assert.ok(state.intents.every(i => i.status === 'done'));
  assert.ok(state.agents.some(a => a.task === '采摘野果'));
  assert.equal(engine.phase, 'ready');
  assert.ok(engine.status().thoughts.some(t => t.soul === 'mayor'));
  assert.ok(engine.status().thoughts.some(t => t.soul === 'resident'));
  assert.ok(state.dialogues.length > 0);
});

test('用户意图：交谈、移动与几何约束', async () => {
  const { engine } = createEngine();
  await engine.generateWorld('海岛');
  const res = await engine.userIntent({ type: 'talk', to_agent_id: 1, text: '你好' });
  assert.equal(res.reply, '一起去泉边吧！');
  assert.ok(engine.state!.dialogues.some(d => d.speaker === '你'));
  const move = await engine.userIntent({ type: 'move', x: 2, y: 0 });
  assert.equal(move.ok, true);
  const user = engine.state!.agents.find(a => a.is_user)!;
  assert.notDeepEqual([user.target_x, user.target_y], [2, 0]);
});

test('状态恢复', async () => {
  const { engine, client } = createEngine();
  await engine.generateWorld('海岛');
  const snapshot = structuredClone(engine.state!);
  const restored = new SimulationEngine(mergeSettings(), client);
  restored.restore(snapshot as unknown as Record<string, unknown>);
  assert.equal(restored.state!.name, '沧澜岛');
  assert.equal(restored.state!.tick, 0);
});

test('OpenAI 兼容模式：chat/completions 与 models', async () => {
  const settings = mergeSettings();
  settings.provider = 'openai';
  settings.openai.api_key = 'sk-test';
  settings.openai.model = 'qwen-plus';
  const client = new OpenAIClient(settings);
  const originalFetch = globalThis.fetch;
  const seen: Array<{ url: string; init?: RequestInit }> = [];
  globalThis.fetch = async (input, init) => {
    const url = String(input);
    seen.push({ url, init });
    const body = url.endsWith('/chat/completions')
      ? { choices: [{ message: { content: '```json\n{"ok": true}\n```' } }] }
      : { data: [{ id: 'qwen-plus' }, { id: 'qwen-max' }] };
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
  };
  try {
    const result = await client.chat('system', 'user');
    assert.deepEqual(result.data, { ok: true });
    assert.equal(result.model, 'qwen-plus');
    assert.ok(seen[0].url.includes('/compatible-mode/v1/chat/completions'));
    const sent = JSON.parse(String(seen[0].init?.body));
    assert.equal(sent.model, 'qwen-plus');
    assert.equal(sent.stream, false);
    assert.ok((seen[0].init?.headers as Record<string, string>).Authorization.includes('sk-test'));

    const tags = await client.tags();
    assert.deepEqual(tags.models, ['qwen-max', 'qwen-plus']);
    assert.ok(seen[1].url.endsWith('/compatible-mode/v1/models'));
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('OpenAI 兼容模式：reasoning_content 兜底与空内容诊断', async () => {
  const settings = mergeSettings();
  settings.provider = 'openai';
  const client = new OpenAIClient(settings);
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => new Response(JSON.stringify({
      choices: [{ message: { content: '', reasoning_content: '```json\n{"from": "reasoning"}\n```' } }],
    }), { status: 200, headers: { 'Content-Type': 'application/json' } });
    const result = await client.chat('system', 'user');
    assert.deepEqual(result.data, { from: 'reasoning' });

    globalThis.fetch = async () => new Response(JSON.stringify({
      choices: [{ message: { content: null, reasoning_content: null }, finish_reason: 'length' }],
      usage: { completion_tokens: 4096 },
    }), { status: 200, headers: { 'Content-Type': 'application/json' } });
    await assert.rejects(client.chat('system', 'user'), /finish_reason=length.*completion_tokens=4096/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('运行时切换后端并更新模型', () => {
  const settings = mergeSettings();
  settings.provider = 'ollama';
  settings.openai.model = 'qwen-plus';
  settings.ollama.model = 'qwen2.5:7b';
  const engine = new SimulationEngine(settings, new FakeClient());
  assert.equal(engine.provider, 'ollama');
  engine.setProvider('openai', 'sk-test');
  assert.equal(engine.provider, 'openai');
  assert.equal(engine.model, 'qwen-plus');
  assert.equal(engine.setModel('qwen-max'), true);
  assert.equal(engine.model, 'qwen-max');
  assert.equal(engine.settings.openai.api_key, 'sk-test');
  assert.equal(engine.settings.ollama.model, 'qwen2.5:7b');
  engine.setProvider('ollama');
  assert.equal(engine.model, 'qwen2.5:7b');
});
