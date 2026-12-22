# mytown

一款由大模型驱动的世界模拟，运行在天工引擎（ForgeAX）中。

## 玩法与目标

在 HUD 输入一个关键词（如 `平原`、`海岛`、`江南`、`山林`），世界之魂会生成一片纯原始自然环境与一位掌握现代社会知识的镇长。此后每个 tick：

- 镇长之魂采集世界感知，决定招募、分工、发明职业与场所、推进工程；
- 居民之魂采集个人感知，决定行动、目标、台词与记忆；
- 引擎把世界状态同步为 ECS 实体，由天工引擎完成渲染与交互；
- 用户可以给镇长下达指令、与居民交谈、切换模型或暂停推演。

目标：观察一个拥有现代社会全部知识的人，如何在原始自然环境中一步步建立现代社会。

## 操作

- HUD 输入框：关键词创世、给镇长下达指令、切换 Ollama 模型
- 场景内：沿用模板的第三人称 WASD / 鼠标操作（角色即用户化身）
- 事件 / 对话 / 思考三个页签可查看世界叙事与模型推理记录

## 架构

- `assets/mytown/sim/`：纯 TypeScript 模拟核心（三层灵魂、提示词、感知采集、状态归一、Ollama 客户端），不依赖引擎 API，可离线测试。
- `assets/mytown/mytown.pack.ts`：ForgeAX 插件，把世界状态同步为 ECS 实体，按 tick 驱动模拟，并通过 `MytownHud` 通道接收 UI 指令。
- `assets/mytown/town-geometry.pack.ts`：地形、资源、场所、居民、动物的几何体与材质。
- `assets/ui/mytown-controller.ts`：Frontend 域 HUD 控制器，通过引擎 UI realm 承载交互。
- `assets/shared/mytown-protocol.ts`：Engine 域与 Frontend 域之间的类型化通道契约。

Ollama 默认地址 `http://127.0.0.1:11434`，默认模型 `qwen2.5:7b`；可在 HUD 中运行时切换。
