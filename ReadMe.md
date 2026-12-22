# mytown · 天工引擎版

> ## ⚠️ 项目当前不可用（开发中止）
>
> 本项目目前**尚未达到可用状态**：创世流程与 OpenAI 兼容接口调用仍存在未解决的问题，浏览器端可能报错或无法推进世界。当前提交仅为阶段性存档，**后续有空再继续开发**。
>
> 已知待办见 `dev.md` 的“当前限制与建议的后续方向”。不要将其视为可运行的成品。

世界模拟现在运行在**天工引擎（ForgeAX）**中：引擎是世界载体，负责实体、渲染、输入与 UI realm；框架只保证模拟目标——三层灵魂由 Ollama 或 OpenAI 兼容接口采集信息后生成从原始自然到现代社会的全过程。交互与绘图已适配为引擎原生方式，不再维护独立的 Python HTTP 服务与 Canvas 前端。

历史版本：`v1` 分支（规则驱动）、`v2-python` 分支（Python + Canvas 的大模型驱动版）。

## 运行

项目是 ForgeAX 游戏目录（基于官方 `game-3d` 模板），用 `@forgeax/engine` **稳定版** CLI 启动。前置：Node ≥ 22.13、pnpm、支持 WebGPU 的浏览器。

```bash
npm install -g @forgeax/engine@0.7.1   # 不要用 @next（开发版命令不同且需要 SDK）
cd d:/BaiduSyncdisk/xProject/mytown
forgeax project check
forgeax dev start                      # 打开命令输出的本地地址
```

若需新建工程：`forgeax project new mytown --template game-3d`，再把本目录的 `assets/` 与 `forge.json` 覆盖进去（本项目清单与稳定版模板格式一致）。注意：文档站提到的 `forgeax-studio` 仓库目前未公开（GitHub 返回 404），**不要用它克隆**。

需要一个模型后端：默认本地 Ollama，或 OpenAI 兼容接口（如百炼 compatible-mode）。本地 Ollama 安装方式：

```bash
ollama pull qwen2.5:7b
```

在 HUD 输入关键词（平原 / 海岛 / 江南 / 山林…）即可创世。世界之魂的一次推演可能耗时几十秒到数分钟；期间按钮禁用并显示等待状态。Ollama 不可用时模拟暂停并明确报错，不回退到规则逻辑。

## 三层灵魂与模拟流程

| 灵魂 | 触发 | 输入感知 | 产出 |
|---|---|---|---|
| 世界之魂 `WorldSoul` | 用户输入关键词 | 关键词、地图尺寸 | 纯自然地图（不含人工建筑）、自然资源、物种布局、气候规律、镇长 |
| 镇长之魂 `MayorSoul` | 每个 tick | 世界总览、资源、场所、居民、关系、事件、对话、待办用户指令 | 招募、职业分配、发明场所与工程、资源变动、气候叙事、纲领与事件 |
| 居民之魂 `ResidentSoul` | 每 tick 轮选居民 + 用户交谈时即时触发 | 自身状态、周边地形/资源/场所/人物、镇长纲领、记忆与对话 | 行动、目标坐标、台词、心情、记忆 |

`assets/mytown/sim/` 是纯 TypeScript 模拟核心，不导入任何引擎 API；框架只做结构归一与几何约束（坐标越界、水域不可通行、ID 唯一、新增数量上限），不实现任何社会/经济规则。

## 引擎集成

- **世界载体**：官方 `game-3d` 模板骨架（`forge.json`、`assets/world/`、`assets/scene.pack.ts` 等），场景、相机、光照、玩家化身由天工引擎提供。
- **表现适配**：`assets/mytown/mytown.pack.ts` 把世界状态同步为 ECS 实体（地形瓦片、资源、场所、工程、动物、居民），`Transform` 定位、`MeshFilter` + `MeshRenderer.tint` 着色；`assets/mytown/town-geometry.pack.ts` 提供几何体与材质。
- **交互适配**：`assets/ui/mytown-controller.ts` 通过引擎 UI realm 挂载 HUD，`assets/shared/mytown-protocol.ts` 的 `MytownHud` 通道连接 Frontend 域与 Engine 域命令；按键/指针沿用引擎输入系统。
- **连续世界**：HUD 状态携带世界快照，浏览器 `localStorage` 保存并在启动时通过 `restore` 命令恢复。

## 关键设置

`assets/mytown/sim/settings.ts` 中的 `DEFAULT_SETTINGS`：

```ts
provider: 'ollama',          // 可选 'openai'（OpenAI 兼容模式）
ollama: {
  base_url: 'http://127.0.0.1:11434',
  model: 'qwen2.5:7b',
  timeout: 600,            // 单个 tick 允许多次模型调用
  temperature: 0.2,
  num_predict: 4096,
  think: false,
},
openai: {
  base_url: 'https://cn-beijing.maas.qianwenaiapi.com/compatible-mode/v1',
  api_key: '',             // 在 HUD 中填写，不写入代码库
  model: 'qwen-plus',
  timeout: 600,
  temperature: 0.2,
  max_tokens: 4096,
},
simulation: {
  seconds_per_tick: 20,
  minutes_per_tick: 5,
  start_hour: 8,
  resident_decisions_per_tick: 12,  // 每 tick 调用居民之魂的上限（轮转覆盖）
  max_new_places_per_tick: 3,
  max_recruits_per_tick: 2,
  history_limit: 24,
}
```

模型与后端可在 HUD 中运行时切换：选择 `Ollama` 或 `OpenAI 兼容`，填写模型名（OpenAI 模式还需 API Key）后点击「切换」与「应用后端」。OpenAI 兼容模式默认指向百炼北京兼容端点 `https://cn-beijing.maas.qianwenaiapi.com/compatible-mode/v1`，使用标准 `/chat/completions` 与 `/models` 接口。

## 测试

模拟核心可脱离引擎离线验证（假模型客户端，不参与运行）：

```bash
npm install
npm test
```

`tests/sim.test.ts` 覆盖 JSON 提取、创世、tick 推进、用户意图、几何约束与状态恢复。引擎项目的完整校验需在 ForgeAX SDK 中执行 `forgeax project check`。
