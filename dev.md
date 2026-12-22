# dev.md — 给后续开发模型的项目说明书

> 目标是让接手会话在最短时间内理解现状并继续开发。先读本文件，再按需读源码。
> 本文件描述的是当前 `main` 分支的状态；历史版本见下方“分支”。

## 1. 项目一句话

`mytown` 是一个世界模拟：用户输入一个关键词（平原/海岛/江南/山林…），世界之魂生成纯原始自然环境与一位掌握现代社会知识的镇长；此后每个 tick 由镇长之魂和居民之魂通过 Ollama 或 OpenAI 兼容接口采集世界信息后生成行为，逐步建立现代社会。**框架只实现模拟目标，不实现任何世界规则。**

当前世界载体是**天工引擎（ForgeAX）**：引擎负责实体、渲染、输入、UI realm；本项目只提供模拟核心 + 一个引擎插件 + 一个 HUD。

## 2. 分支与历史（重要）

| 分支 | HEAD | 内容 |
|---|---|---|
| `v1` | `9bc991b` | 最初的规则驱动 Python 版本（2029 行 world.py + 大量规则配置） |
| `v2-python` | `d2ba44f` | 大模型驱动的 Python + 自研 Canvas/Web 版本 |
| `main` | `cbb9d42` 起 | 当前：移植到 ForgeAX 的 TypeScript 版本 |

**不要从 v1 或 v2-python 拷贝规则代码回来。** 原始需求明确要求“不受当前文档和配置的限制”“所有逻辑由大模型智能分析生成”。

## 3. 技术栈与运行

- 项目本质是 ForgeAX 游戏目录，基于官方 `game-3d` 模板。启动需用**稳定版** CLI：`npm install -g @forgeax/engine@0.7.1`，然后在本目录执行 `forgeax project check` 与 `forgeax dev start`。前置 Node ≥ 22.13、pnpm、WebGPU 浏览器。**不要装 `@next`（是开发版，命令变成 `forgeax new` 且需要 SDK）；`forgeax-studio` 仓库未公开，GitHub 返回 404。**
- 本机未验证引擎运行：当前 Node 20.19（低于 22.13），CLI 直接报 `node-version-unsupported`。已验证的是模拟核心（类型检查 + 离线测试）与全部 TS 语法。
- 模型后端有两种，HUD 可运行时切换：① 本地 Ollama（默认 `http://127.0.0.1:11434`，`ollama pull qwen2.5:7b`）；② OpenAI 兼容模式（默认 `https://cn-beijing.maas.qianwenaiapi.com/compatible-mode/v1`，需填 API Key，默认模型 `qwen-plus`）。
- 自测：`npm install && npm test`（等价于 `tsx --test tests/sim.test.ts`）。引擎侧完整校验需在 SDK 中执行 `forgeax project check`。
- 无第三方运行时依赖；`package.json` 中 `@forgeax/engine: workspace:*`，dev 依赖仅 `tsx`。

## 4. 目录与职责

| 路径 | 职责 | 注意 |
|---|---|---|
| `assets/mytown/sim/types.ts` | `WorldState`、`Agent`、`SimSettings`、`LLMResult` 等纯类型 | 不依赖引擎，可单独读 |
| `assets/mytown/sim/llm.config.ts` | 大模型独立配置（provider / Ollama / OpenAI 端点与模型名，`api_key` 留空） | 真实 Key 不得写入仓库；本地用 `config/llm.local.json`（已 gitignore） |
| `assets/mytown/sim/settings.ts` | 默认设置 + `mergeSettings()` | 组合 `llm.config.ts` 与模拟参数，**没有任何世界规则** |
| `assets/mytown/sim/prompts.ts` | 四个系统提示词 + 地形图例 `TERRAIN_LEGEND` | 世界规则在这里以“要求模型自行发明”的方式表达 |
| `assets/mytown/sim/perception.ts` | 把 `WorldState` 压缩成每层灵魂的感知文本 | 世界总览含 ASCII 地形网格、资源、场所、居民、关系、事件、对话、待办指令 |
| `assets/mytown/sim/souls.ts` | `WorldSoul` / `MayorSoul` / `ResidentSoul` | 只调用 `LLMClient.chat(system, user)`，不改状态 |
| `assets/mytown/sim/client.ts` | `createLLMClient(settings)` 工厂 | 按 `settings.provider` 创建后端客户端 |
| `assets/mytown/sim/ollama.ts` | Ollama `/api/chat` 客户端 + `extractJson()` | 兼容 `<think>` 块与 ```json 代码块；失败抛错，不回退规则 |
| `assets/mytown/sim/openai.ts` | OpenAI 兼容客户端 | `/chat/completions` + `/models`，Bearer API Key，响应取 `choices[0].message.content` |
| `assets/mytown/sim/state.ts` | `normalizeState()`、地形字符表 `TERRAIN_CODES`、`findPassableNear()` / `pathBetween()` | 归一 + 几何约束（坐标、水域不可通行、ID 唯一、数量上限） |
| `assets/mytown/sim/engine.ts` | `SimulationEngine`：编排三层灵魂、应用决策、用户意图、状态恢复 | 公开 API 见第 6 节 |
| `assets/mytown/town-geometry.pack.ts` | 6 个网格 + 1 个可 tint 材质 | `mesh/tile|resource|place|agent|animal|project` |
| `assets/mytown/mytown.pack.ts` | ForgeAX 插件：tick 系统、ECS 同步、命令处理 | 世界状态 → ECS 实体的唯一入口 |
| `assets/shared/mytown-protocol.ts` | `MytownHud` 通道 + `toHudState()` | Engine 域 ↔ Frontend 域契约 |
| `assets/ui/mytown-controller.ts` | HUD 控制器 | 创世/指令/暂停/模型切换/事件对话思考面板 |
| `assets/ui/mytown.ui.html|css|meta.json` | HUD 资产 | GUID `019fb7ce-4000-7000-8000-000000000001` |
| `assets/shared/asset-refs.ts` | GUID 派生与包 ID | 新增资产时优先用 `assetGuid()`，不要手写随机 GUID |
| `assets/world/world.pack.ts` | 场景插件挂载点 | `children` 中含 `MYTOWN_PLUGIN_GUID` |
| `assets/ui/ui.pack.ts` | UI 插件 | config 同时含 `guide` 与 `town` 两个 UI 资产 |
| `tests/sim.test.ts` | 假模型客户端的离线回归测试 | 7 项：JSON 提取、创世、tick、用户意图、恢复、OpenAI 兼容客户端、后端切换 |

官方模板的 `scene.pack.ts`、`assets/camera/`、`assets/player/`、`assets/shaders/` 等保持原样：场景、相机、第三人称玩家、光照由引擎提供。

## 5. 数据流（读代码时按这个顺序）

```
HUD 用户操作
  → MytownHud.send(command)                       assets/ui/mytown-controller.ts
  → hud.onCommand() → handleCommand()             assets/mytown/mytown.pack.ts
  → SimulationEngine.generateWorld/step/userIntent assets/mytown/sim/engine.ts
      → perception.ts 采集感知
      → souls.ts 调用 LLMClient（Ollama 或 OpenAI 兼容：世界之魂 / 镇长之魂 / 居民之魂）
      → state.ts 归一、几何约束
      → WorldState（内存中的权威状态）
  → syncEntities() → ECS 实体（Transform / MeshFilter / MeshRenderer.tint）
  → toHudState() → hud.set() → HUD 重新渲染
```

后台 tick：`mytown.pack.ts` 在 `Update` 中注册 `mytown-tick` 系统（`after: [FixedUpdate]`, `before: [PropagateTransforms]`），按 `seconds_per_tick` 累加 `Time.delta` 触发 `engine.step()`；`busy` 标志防止模型调用期间重入。模型失败时 `phase='error'` 并暴露错误，下一 tick 自动重试，不回退规则。

## 6. 模拟核心 API（`SimulationEngine`）

```ts
state: WorldState | null
phase: 'unborn' | 'generating' | 'thinking' | 'ready' | 'error'
error: string
model: string
provider: 'ollama' | 'openai'          // 来自 client.provider
lastTickSeconds: number
onChange?: (state: WorldState | null) => void

generateWorld(keyword: string): Promise<void>   // 创世；强制 places/projects=[]，生成镇长(id=1)与用户化身(id=2)
step(): Promise<void>                            // 一个 tick：镇长决策 + 轮选居民决策 + tick++ + 移动一格
userIntent(payload: IntentPayload): Promise<IntentResult>
setModel(model: string): boolean                // 写入当前后端的模型名
setProvider(provider: 'ollama' | 'openai', apiKey?: string): void  // 切换后端并重建客户端
restore(state: JsonObject): void                 // 从 localStorage 恢复
status(): EngineStatus                           // phase/error/model/lastTickSeconds/thoughts
```

`userIntent` 的 `type`：`generate` / `move` / `talk`（`to_agent_id`）/ `command`（也接受 `order` / `directive`，用户给镇长的指令）。模型切换不走 `userIntent`，用 `setModel()`；后端切换用 `setProvider()`。HUD 侧对应 `MytownCommand.kind='model'` 与 `'provider'`（后者带 `provider` 与 `apiKey`）。`LLMClient` 接口要求 `provider` / `model` 两个只读属性，新增后端时须实现它们。

## 7. 三层灵魂的输出契约

模型必须返回 JSON 对象（系统提示词中已给出示例）。关键字段：

- **世界之魂**：`name`, `summary`, `climate{season,weather,rules}`, `map{width,height,tiles}`, `resources[]`, `animals[]`, `mayor{name,bio,x,y,color}`。`tiles` 是等高字符串数组，每字符一种地形。**禁止人工建筑**。
- **镇长之魂**：`thought`, `narrative`, `summary`, `directive`, 可选 `season/weather/climate_rules`, `recruits[]`, `places[]`, `projects[]`, `resources[]`（`op:add|remove|update` + `id`）, `animals[]`, `assignments[]`（`agent_id`）, `relations[]`, `events[]`, `dialogues[]`。
- **居民之魂**：`thought`, `action`, `task`, `target_x`, `target_y`, `dialogue`, `mood`, `memory`。用户交谈时是 `reply` 提示词：`thought`, `text`, `memory`。

`normalizeState()` 会把模型输出裁剪到合理范围；新增字段只要不破坏现有必填字段即可透传，但 `snapshot` 与 UI 只消费已知字段。

地形码：`g` 草地、`f` 森林、`w` 水域（不可通行）、`s` 沙地、`r` 岩地、`m` 山地、`p` 沼泽、`i` 雪地。颜色表与高度在 `sim/state.ts` 的 `TERRAIN_CODES`。

## 8. 引擎集成约定 / 易踩坑

- **GUID 不要随意改**：`MYTOWN_PLUGIN_GUID = d7bc2de8-0c57-571c-a69c-bf61f3679c70` 同时出现在 `asset-refs.ts` 与 `world.pack.ts`；`MYTOWN_UI_GUID` 同时出现在 `asset-refs.ts`、`ui.pack.ts`、`mytown.ui.html.meta.json`。改一处必须同步全部。
- 新建 ECS 实体用 `world.addComponent(entity, { component, data })`；`world.set()` 只更新已存在的组件（可整体替换数组字段）。不要对未添加的组件调用 `set`。
- `MeshRenderer.tint` 是 `array<f32,4>`，用于把模型返回的任意 hex 颜色直接着色；`hexToTint()` 已做 sRGB→linear 转换。
- 地形只渲染用户化身/镇长周围 `TERRAIN_RADIUS=11` 的瓦片，避免 80×60 全图实体过多；改大前先评估性能。
- 世界状态同步为 ECS 实体时以 `key`（如 `tile:x,y`、`agent:3`）为身份，`syncEntities()` 负责增/改/删；不要在别处手动 spawn 这些实体。
- `ctx.effect()` 内的 `yield` 是清理函数，注册组件/系统/通道都要在 effect 内完成并 yield 逆操作。
- HUD 状态里的 `snapshot` 会持续写入 `localStorage`（key `mytown.world.v2`），启动通过 `restore` 命令恢复；不要把它当成权威存储，权威状态是内存中的 `WorldState`。
- 通道契约在 `assets/shared/mytown-protocol.ts`；新增命令要同时改 `MytownCommand` 联合类型、命令校验器、`handleCommand()` 和 HUD 控件。

## 9. 当前限制与建议的后续方向

**已验证**：模拟核心严格类型检查（`tsc --noEmit` 语义）、7 项离线测试、全部 TS 文件语法解析、JSON 配置解析。

**未验证**：ForgeAX 引擎运行时。本机 Node 20、未装 CLI/WebGPU；需在 Node ≥ 22 环境中执行 `forgeax project check` 与 `forgeax dev start` 后确认：
1. 插件 GUID 是否被资产系统解析、插件是否按 `world.pack.ts` 顺序挂载；
2. `TownEntity` 组件注册与 ECS 实体创建/销毁是否正常；
3. HUD 是否被 `ui.pack.ts` 正确加载、MytownHud 通道是否连通；
4. `MeshRenderer.tint` 与材质 `material/town-tint` 的实际渲染效果。

**建议开发顺序**：
1. 先在 SDK 环境跑通引擎，修复上述 4 点运行时问题；
2. 再把“点击地图移动化身 / 点击居民交谈”从模板输入扩展到引擎鼠标拾取（目前交谈/指令主要在 HUD 输入框）；
3. 增强记忆与上下文压缩（长 tick 后提示词会膨胀，`history_limit` 目前控制事件回溯）；
4. 可考虑把世界状态持久化到引擎侧 storage 而非仅 localStorage。

## 10. 不要做的事

1. 不要恢复 v1 的职业表、配方表、需求表、角色 ruled-based 行为。
2. 不要引入 Web 服务器、Python 或自研 Canvas 渲染器；表现与交互已适配引擎。
3. 不要改动 `forge.json` 的 `roots`（它们由 `game.pack.ts` / `ui.pack.ts` 的包 ID 派生）。
4. 不要把模型失败静默降级为规则生成——需求明确要求失败时报错并等待。
5. 删除 `.codebuddy/` 目录是禁止的（项目数据，不是缓存）。

## 11. 快速核对命令

```bash
git log --oneline -4                     # 确认分支与提交
npm install && npm test                  # 模拟核心离线测试
npx tsc --noEmit                         # 需要 @forgeax/engine workspace 与 .forgeax/generated 类型
# 在 Node ≥ 22.13 + 全局 @forgeax/engine@0.7.1 环境：
forgeax project check
forgeax dev start
```
