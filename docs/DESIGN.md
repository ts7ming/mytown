# mytown 设计文档

面向后续扩展：说明系统分层、数据模型、关键流程，以及常见功能的扩展入口。

## 1. 项目定位

`mytown` 是一个**数据驱动的小型社会模拟沙盒**：居民拥有职业、家庭、记忆与可插拔“灵魂”，在程序化生成的无限地图上劳动、交易、婚育、治理；镇长（玩家）可通过 Web 界面下达开荒与修桥指令。模拟由离散 `tick` 推进，Web 模式每秒一个 tick，CLI 模式一次性跑完指定 tick。

设计目标：

- **配置优先**：职业、物品、配方、场所、地形、气候等尽量放在 `config/*.json`，避免硬编码。
- **系统可插拔**：认知（灵魂）、行为、世界系统分别有注册表或统一接口，新增功能尽量不改动核心循环。
- **确定性可复现**：地图、天气、价格、资源刷新由种子和 tick 决定，同一存档可复现。
- **前后端同源**：地图地形算法在 Python 与 JavaScript 中保持一致，渲染与通行判定不会错位。

## 2. 分层架构

```
config/*.json              静态定义（职业/物品/配方/地图/规则/灵魂）
        ↓
Registry                   只读定义注册表 + Terrain + Navigation
        ↓
World                      世界门面：状态、事务、调度、对外 API
        ↓
systems/*                  气候/资源/经济/心智/居民/动物/人口/快照/行为
        ↓
SQLite (world.sqlite3)     全部动态状态持久化
        ↓
server.py / cli.py         HTTP API 或命令行入口
        ↓
web/                       地图渲染、仪表盘、镇长指令 UI
```

各层职责：

| 层 | 职责 | 是否持有状态 |
| --- | --- | --- |
| `config` | 静态定义，启动时加载一次 | 否 |
| `Registry` | 定义查询、地形/寻路规则 | 否（地形种子与阈值只读） |
| `World` | 状态变更的唯一入口，事务与日志 | 通过 `Database` |
| `systems` | 每 tick 的规则执行 | 部分（如 `MindSystem.souls`） |
| `web` | 只读快照 + 少量指令 API | 否 |

**约定**：外部代码不要直接写 SQLite，统一走 `World` 的方法；这样日志、记忆、寻路同步与事件记录不会被绕过。

## 3. 数据模型

### 3.1 静态定义（`config/`）

| 文件 | 内容 |
| --- | --- |
| `world.json` | 地图/地形/河流/道路、气候、市场、人口、治理、科研、资源刷新、灵魂配置 |
| `items.json` | 元素、物品、制作配方、元素转化配方、工具目标数量 |
| `professions.json` | 职业、性格、偏好、爱好、姓名库 |
| `creatures.json` | 动物定义与初始动物 |

`Registry` 在启动时把这些 JSON 转成 frozen dataclass（如 `ProfessionDef`、`RecipeDef`），字段名即 JSON 键名，拼错会在启动时报错。

### 3.2 SQLite 动态表（`mytown/db.py`）

按用途分组：

- **定义镜像**：`elements`、`items`、`recipes`、`recipe_inputs`、`element_recipes*`（由 `StaticDataSystem.setup()` 同步，便于直接 SQL 查询）。
- **人物与家庭**：`agents`、`animals`、`houses`、`inventory`、`household_storage`、`agent_relations`、`place_familiarity`、`agent_memories`、`agent_thoughts`、`agent_traits`。
- **经济与资源**：`warehouse`、`market_prices`、`trade_log`、`plots`、`resource_nodes`。
- **建设与地图**：`facilities`、`projects`、`build_sites`、`built_roads`、`built_bridges`。
- **治理**：`world_state`（键值对：`tick`、`season`、`weather`、`gold`、`science`、`governance_order`、`last_expansion_tick` 等）、`event_log`、`profession_requests`。
- **社交与时间**：`chat_log`（对话/赠礼/邀约记录）、`appointments`（预约时间表）；`agents.is_user` 标记用户化身，`agents.last_social_tick` 控制社交冷却。
- **行为模式与计划**：`agents.behavior_mode` 取 `user/rule/plan/ollama`；`agent_plans` 保存 Ollama 生成的短/中/长期步骤序列与执行进度。

`world_state` 是全局标量状态；其余实体都是独立表。新增全局状态优先加键，不要新增表。

### 3.3 地形与无边界地图

`mytown/terrain.py` 提供确定性程序化地形：

- `hash2(x, y, seed)` → 32 位整数哈希；`value_noise` / `fbm` → 高度噪声。
- `Terrain.kind_at(x, y)` 返回 `plain / forest / rock / water`。
- 镇区已有道路、桥梁、场所坐标记为 `reserved`，强制为平地，保证初始布局连通。
- 河流由配置河段 + `river_span` 范围内的程序化延伸组成，缓存在 `Terrain._river`。
- `bridge_sites()` 寻找两岸可通行、尚未架桥的河段，作为镇长修桥推荐位。

`web/js/map.js` 用相同算法实现 `hash2/valueNoise/fbm/terrainKind`；修改任一端口径必须同步修改另一端，否则会出现“看起来是水却能走”的错位。

`Navigation` 不依赖地图宽高判定边界（仅保留 ±4096 的安全上限），A* 搜索限制在起点/终点外扩 `SEARCH_MARGIN` 的窗口内，并限制最大扩展节点数，避免无限地图导致搜索爆炸。运行时新建的桥与道路通过 `sync_built()` / `add_bridge()` / `add_road()` 立即加入寻路。

## 4. 关键流程

### 4.1 一个 tick

`World.step()`：

1. `tick + 1`
2. `_process_appointments()`：回应待处理邀约，到点安排双方前往约定地点并写入会面记录
3. `PlanningSystem.update()`：顺序挑选最多 4 名 `plan` 模式居民，由 Ollama 生成短/中/长期计划并落库
4. `ClimateSystem.update()`：季节、天气、农田生长、饥饿变化
5. `ResourceSystem.update()`：再生、枯竭清理、随机刷新
6. `EconomySystem.update()`：价格、生产系数、事件
7. `AgentSystem.update()`：遍历居民；用户化身跳过 AI 决策，只推进移动与饥饿
8. `AnimalSystem.update()`：动物觅食与产出
9. `PopulationSystem.update()`：婚育、死亡、临时招募（跳过用户化身）
10. `SnapshotSystem` 在 HTTP 请求时按需生成快照（不每 tick 落库）

默认间隔由 `simulation.seconds_per_tick`（15 秒）决定，镇中时间由 `minutes_per_tick`（5 分钟/ tick）与 `start_hour` 换算；CLI 可用 `--interval` 覆盖。

### 4.2 居民决策闭环

```
MindSystem.perceive(agent) → Perception
        ↓
Soul.decide(perception) → Decision(action, target, reason, metadata)
        ↓
MindSystem.execute() → behaviors.get(action) 或内置动作
        ↓
World.start_travel / advance_project / produce / log / remember
```

- 可选操作由 `MindSystem.available_actions()` 动态生成，带 `effects` 文案，供 LLM 理解后果。
- 灵魂接口在 `mytown/cognition.py`：`Soul.decide()` 必实现，`observe()`、`marriage_decision()`、`birth_decision()`、`govern_decision()` 可覆盖。
- 已注册灵魂：`rule`（`souls/rule.py`）、`ollama`（`souls/ollama.py`，失败自动回退 rule 并有冷却）。

### 4.3 移动与寻路

`World.start_travel()` 调用 `Navigation.route()` 生成逐格路径，写入 `travel_path/travel_index/travel_ticks`；前端 `MapView.syncRoutes()` 按路径插值绘制，避免瞬移。河流不可通行，只有桥格可跨；无桥时 A* 在有限窗口内找不到路径，居民会停在原地等待镇长修桥。

### 4.4 镇长建设指令

入口：Web 工具栏 / `POST /api/order` → `World.issue_build_order(kind, x, y, ...)`。

- `reclaim`：校验地形与占用 → 规划接入道路 → 扣金/科研 → 写 `build_sites` → 建 `projects` → 发布 `governance_order`。
- `bridge`：点击吸附到最近河段 → 校验已有桥与成本 → 写 `build_sites`（`kind=bridge`）→ 建项目。

工人执行 `advance_project()` 到达工地（桥则到河岸）后进度 +1；完工 `_complete_project()` 写入 `facilities` 或 `built_bridges`，并同步 `Navigation`。旧存档自动通过 `_seed_build_sites()` 补齐配置地块。

### 4.5 资源生命周期

`ResourceSystem` 每 tick 再生存量（仅在 `amount > 0` 时），枯竭节点累计 `empty_ticks`，超过 `deplete_ttl` 删除；每隔 `spawn_interval_ticks` 按地形偏好随机刷新新节点（矿脉偏岩层、水井邻水、树林偏森林）。采集行为 `gather` 直接前往节点坐标，不再依赖固定场所。

### 4.6 快照与 Web

`SnapshotSystem.build()` 生成单一 JSON：`GET /api/state` 返回全部 UI 所需数据，包含 `map.terrain`、`map.river_tiles`、`map.bridge_suggestions`、`resource_nodes[].x/y` 等。`POST /api/state` 提供 tick/暂停/重置/聚焦；`POST /api/soul`、`/api/model`、`/api/order` 提供控制。

### 4.7 用户化身与社交

- 用户化身是 `agents.is_user=1` 的普通居民，使用与其他居民相同的像素精灵，灵魂固定为 `user`（`UserSoul` 不自动决策），由 `POST /api/user/action` 驱动交谈、赠礼、邀约、移动。
- 前端交互：点击地图空地调用 `move(x,y)`；点击居民先暂停 tick，弹出上下文菜单输入对话或选择赠礼/邀约/走近，操作完成后恢复时间。
- 居民通过 `MindSystem.available_actions()` 获得 `talk/gift/meet` 操作；`Soul.dialogue_decision()` 与 `Soul.appointment_decision()` 是可覆盖钩子，`OllamaSoul` 会生成个性化台词并写入 `Decision.metadata["text"]`。
- `behaviors.talk/gift/meet` 读取最近决策的 `text`，写入 `chat_log`、调整关系、设置社交冷却。
- `World.propose_appointment()` 创建预约；被邀请方下次 tick 用灵魂决策接受或婉拒；到点后双方自动前往约定地点。
- 用户与居民的对话同时调用 `World.remember()` 写入长期记忆，并进入 `Perception.conversations` 供后续决策使用。

### 4.8 四种行为模式

| 模式 | 灵魂 | 决策方式 |
| --- | --- | --- |
| `user` | `UserSoul` | 用户控制，不参与 AI 决策 |
| `rule` | `RuleSoul` | 纯规则模板 |
| `plan` | `PlanSoul` | 执行 `agent_plans` 中的短/中/长期步骤，不逐 tick 调用 Ollama |
| `ollama` | `OllamaSoul` | 每 tick 根据实时状态调用大模型决策 |

- `PlanningSystem` 每 tick 轮询最多 4 名 `plan` 模式居民，调用 `OllamaSoul.plan_decision()` 生成步骤；连接失败时用 `rule_plan_decision()` 回退。
- `MindSystem.perceive()` 把当前计划步骤注入 `environment["plan"]`，`PlanSoul.decide()` 按步骤返回动作，`MindSystem.execute()` 推进步骤索引。
- 用户交谈/赠礼/邀约会调用 `World._ollama_on_user_interaction()`，把目标居民立即切换为 `ollama` 模式。
- 模式可通过 `POST /api/agent/mode` 切换，配置入口为 `mind.modes`。

## 5. 扩展指南

### 新增职业

1. `config/professions.json` 的 `professions` 增加一项，指定 `behavior` 与 `work_location`。
2. 在 `mytown/systems/behaviors.py` 用 `@register("your_behavior")` 注册行为函数，签名 `(world, agent) -> str`。
3. 如需新场所，`config/world.json` 的 `map.locations` 增加坐标；需新建筑图标则在 `web/js/map.js` 的 `drawLocation()` 与 `SIGN_STYLES`/`VENUE_GROUND` 增加分支。
4. `MindSystem.available_actions()` 会根据 `professions` 自动暴露 `work` 操作，无需改认知层。

### 新增物品 / 配方

只改 `config/items.json`：`items`、`recipes`、`element_recipes`、`tool_targets`。`StaticDataSystem.setup()` 会同步到 SQLite；快照的仓库、价格、标签自动识别。`category` 决定经济行为（`food`、`tool` 等），新增类别时需检查 `behaviors.py` 与 `EconomySystem` 是否按类别分支。

### 新增灵魂

1. 在 `mytown/souls/` 新建类，继承 `Soul`，用 `@register_soul("name")` 注册。
2. 实现 `decide(perception)`；需要覆盖婚育/镇务决策则重写对应方法。
3. 在 `mytown/souls/__init__.py` 导入以触发注册；之后可在 Web 模型面板选择。
4. 若需要更多上下文，扩展 `Perception.core_dict()` / `extended_dict()`，但注意 `OllamaSoul` 的 prompt 预算裁剪。

### 新增世界系统

1. 继承 `mytown/systems/core.py::System`，实现 `setup()`/`update()`。
2. 在 `mytown/systems/__init__.py` 导出，并在 `World._register_systems()` 注册。
3. 需要每 tick 运行时在 `World.step()` 中调用；涉及重置时把新表加入 `StaticDataSystem.DYNAMIC_TABLES`。

### 新增地形类型

1. 后端 `Terrain.kind_at()` 加阈值分支；`Terrain.passable()` / `step_cost()` 定义通行代价。
2. 前端 `MapView.terrainKind()` 与 `drawGround()` 同步；`palette()` 增色。
3. 若新地形影响资源分布，在 `ResourceSystem._suitable()` 增加偏好。

### 新增镇长指令

1. `World.issue_build_order()` 增加 `kind` 分支并返回统一 `{ok, message, ...}`。
2. `POST /api/order` 无需改动，直接透传 payload。
3. 前端在 `web/index.html` 工具栏加按钮，`web/js/app.js` 的 `mapView.onToolClick` 中拼 payload，必要时在 `MapView` 中增加预览绘制。

### 新增社交行为

1. 在 `MindSystem.available_actions()` 暴露新操作键（如 `trade_gossip`）。
2. 在 `behaviors.py` 注册同名行为，读取 `MindSystem.last_decisions[agent_id]["metadata"]` 拿到灵魂给出的文本/参数。
3. 在 `Soul` 增加对应决策钩子（默认规则实现），`OllamaSoul` 覆盖并用 `_social_call()` 生成内容。
4. 需要持久化的对话写入 `chat_log`，并调用 `World.remember()` 让居民记住。

### 新增 API

在 `mytown/server.py` 的 `WorldApp` 加方法（内部加锁），并在 `HTTPHandler.do_POST()` 增加路径分支；前端通过 `fetch` 调用。用户化身动作统一走 `World.user_action()`，便于扩展动作类型而不增加端点。

## 6. 约束与已知边界

- 地图“无边界”指不按配置宽高裁剪，仍保留 ±4096 安全上限和 A* 搜索窗口；超远距离寻路可能失败。
- SQLite 单库单进程，Web 模式用线程锁串行化 API 与 tick；高 tick 频率会受锁竞争限制。
- 地形噪声前后端手工同步，改算法必须双端改。
- 新场所坐标必须避开占用格；新桥只能建在河流格，且自动吸附半径 6。
- `world_state` 里的 `governance_order` 会被镇长定期覆盖，开荒/修桥令的展示是“最近一次指令”，不做历史队列。

## 7. 优化建议（摘要）

按优先级：

1. **数据层**：为高频查询加索引（`agents.alive/project_id`、`projects.status`、`resource_nodes.kind/amount`、`event_log.tick`）；把 `event_log`/`agent_thoughts` 做分区或定期归档。
2. **性能**：`World.snapshot()` 每请求全量序列化且调用 `suggest_bridge_sites()`；可拆分“轻量快照 + 按需详情”，并对地形/桥位做缓存失效策略。
3. **寻路**：A* 目前逐格展开，长距离跨荒野开销大；可引入分层路网（道路图优先）或二叉堆之外的跳点搜索。
4. **并发**：把 tick 循环与 HTTP 处理进一步解耦（队列 + 单写者），避免锁住整个 World。
5. **认知**：`OllamaSoul` 每次决策同步 HTTP 等待，居民多时会拖慢 tick；改为异步批处理或后台决策队列。
6. **测试**：目前缺少自动化测试；优先补地形/寻路一致性、建造完工、资源刷新、快照结构的单元测试。
7. **配置校验**：`Registry` 加载时缺少 schema 校验；引入轻量 JSON Schema 可提前发现拼错字段。
8. **可观测性**：增加 tick 耗时分解、LLM 调用统计、资源/人口曲线，便于调参。
9. **地图编辑**：当前只能靠镇长指令逐格建设；可增加“规划模式”批量放置道路/场所。
10. **前端**：`MapView.draw()` 每帧重绘全部可见地形；可缓存地形底图到离屏 canvas，仅在镜头/地形变化时重绘。
