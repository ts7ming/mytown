# mytown

一个基于 Python 与浏览器 Canvas 的规则驱动世界模拟。居民、动物、物品、职业、场所和行为均由配置驱动，后端用 SQLite 持久化世界状态，前端以像素风实时展示小镇。


![](view.png)

## 运行

需要 Python 3.10+，无需额外依赖。

```bash
python run.py
```

浏览器打开 <http://127.0.0.1:8000>。

常用参数：

```bash
python run.py --port 8010              # 修改端口
python run.py --reset                  # 重置动态世界状态
python run.py --interval 0.5           # 调整 tick 间隔
python run.py --cli --ticks 300        # 命令行模拟 300 tick
python run.py --cli --ticks 300 --quiet
```

## 配置

所有世界规则都在 `config/` 中：

- `world.json`：tick 与现实/镇中时间映射、地形种子与阈值、镇区场所坐标、河流与道路、开荒/修桥造价、社交冷却、资源刷新规则、气候、市场、人口与 Ollama 灵魂规则
- `items.json`：元素、物品、工具配方与元素配方
- `professions.json`：职业、性格、爱好、偏好与姓名池
- `creatures.json`：动物定义与初始动物

修改配置后使用 `--reset` 可重新生成初始状态。

## 目录结构

- `mytown/`：后端包
  - `cognition.py`：人物认知契约：操作、感知、决策与灵魂注册接口
  - `souls/`：灵魂实现，内置规则灵魂 `rule` 与本地 Ollama 灵魂 `ollama`
  - `registry.py`：配置注册表与类型化定义
  - `db.py`：SQLite 持久化与迁移
  - `terrain.py`：确定性程序化地形、河流延伸与桥位推荐
  - `navigation.py`：无边界网格通行判定与 A* 寻路
  - `world.py`：世界门面、镇长建设指令与调度
  - `systems/`：气候、资源、经济、心智、居民、动物、人口、快照与行为系统
- `web/`：前端
  - `index.html`：页面骨架
  - `css/style.css`：浅色主题与像素缩放样式
  - `js/map.js`：Canvas 像素地图、人物/动物精灵、河流、桥梁与悬停提示
  - `js/dashboard.js`：仓库、价格、人物、关系、事件等面板
  - `js/app.js`：状态拉取、暂停/恢复与页面交互

## Web API

- `GET /api/state`：获取当前世界快照（含每个居民的灵魂与最近决策）
- `GET /api/souls`：获取已注册的灵魂名称
- `GET /api/mind/{agent_id}`：查看某个居民的最近决策与可执行操作
- `POST /api/pause`：暂停世界推进
- `POST /api/resume`：恢复世界推进
- `POST /api/soul`：切换某个居民的灵魂，JSON 体为 `{"agent_id": 1, "soul": "rule"}`
- `POST /api/model`：切换 Ollama 模型，JSON 体为 `{"model": "deepseek-r1:1.5b"}`
- `POST /api/order`：镇长发布建设指令。开荒：`{"kind":"reclaim","x":30,"y":14,"place_kind":"field"}`；修桥：`{"kind":"bridge","x":24,"y":17}`。返回 `{"ok":true,"message":"...","project_id":1}`
- `POST /api/user/action`：用户化身行动。交谈：`{"action":"talk","to_agent_id":2,"text":"你好"}`；赠礼：`{"action":"gift","to_agent_id":2,"item":"food","qty":1}`；邀约：`{"action":"appoint","to_agent_id":2,"target":"market"}`；移动：`{"action":"move","target":"home"}`
- `POST /api/user/appoint`：回应居民邀约，`{"appointment_id":1,"accept":true}`
- `POST /api/agent/mode`：切换居民行为模式，`{"agent_id":2,"mode":"plan"}`（可选 `user/rule/plan/ollama`）

## 接入本地 Ollama

已内置 `ollama` 灵魂，当前默认模型为 `qwen2.5:7b`。默认只有镇长使用 Ollama，其余居民使用 `rule`。配置位于 `config/world.json`：

```json
"mind": {
  "default_soul": "rule",
  "mayor_soul": "ollama",
  "mayor_soul_enabled": true,
  "agent_souls": {},
  "memory_size": 20,
  "thought_limit": 10,
  "nearby_radius": 8,
  "ollama": {
    "base_url": "http://127.0.0.1:11434",
    "model": "qwen2.5:7b",
    "timeout": 120,
    "temperature": 0,
    "num_predict": 1024,
    "json_mode": false,
    "cooldown_ticks": 30,
    "fallback_soul": "rule"
  }
}
```

推理模型会先生成 `thinking` 内容，因此需要保留足够的 `num_predict`。换用非推理模型后可以把 `json_mode` 改为 `true` 并降低 `num_predict`。

- `default_soul` 控制普通居民默认灵魂。
- `mayor_soul` 与 `mayor_soul_enabled` 控制镇长专属灵魂；镇长更替时会自动切换。
- `agent_souls` 可为指定居民覆盖默认灵魂。
- 也可通过 `POST /api/soul` 即时切换任意居民，或通过“全员 Ollama/Rule”批量切换。
- 模型调用失败或返回无效操作时，会自动回退到规则灵魂，并记录 `fallback` 原因。
- 后续换用更强模型，只需修改 `ollama.model` 或调用 `POST /api/model`，无需改代码。
- 每次决策的 `reason` 与模型 `thinking` 会写入 SQLite 的 `agent_thoughts` 表，`thought_limit` 控制 API 返回条数。
- 首页右侧“思考”页签可查看最近行动依据与模型思考过程。

`Perception` 会提供给模型：自身状态、环境、位置、周边场所、附近人物、亲属关系、可执行操作与近期记忆。模型只需返回 JSON：

```json
{"action": "work", "target": "field", "reason": "田里有活要做", "confidence": 0.8}
```

若要新增其他模型后端，实现 `Soul.decide(perception)` 并用 `register_soul()` 注册即可。

## 已实现内容

- 职业分工、工具制作、采集、农耕、烹饪、交易与教学
- 性别、婚姻、生育、亲子关系、教育与技能成长
- 初始随机镇长、死亡后选举、镇务指挥与人口增长目标
- 镇长为独立职业；资源紧缺时职业间发起协作请求，镇长可有限招募临时人手
- 科学家职业产出科研点，可升级场所、开设分店；人口增长后镇长派人开荒建新场所与道路
- 心情、生存/繁衍目标驱动与爱好恢复（已移除轮休）
- 娱乐场所、设备消耗与情绪反馈
- 季节、天气、资源再生与市场价格波动
- 默认 15 秒一个 tick、每 tick 对应镇中 5 分钟，便于和居民约定时间；可用 `--interval` 或 `simulation.seconds_per_tick` 调整
- 四种行为模式：`user`（用户控制）、`rule`（基础规则灵魂）、`plan`（Ollama 生成的短/中/长期计划集，逐步执行）、`ollama`（按实时状态决策）
- 每 tick 顺序挑选最多 4 名 `plan` 模式居民，由 Ollama 制定短/中/长期计划；无法连接 Ollama 时自动回退到规则计划
- 用户向居民交谈/赠礼/邀约时，该居民立即切换为 `ollama` 模式
- 用户化身：与其他居民相同的像素角色（红圈标记），点击地图空地即可移动；点击居民会暂停时间并弹出菜单，可交谈、赠礼、邀约或走近
- 居民之间可自主交谈、赠礼、邀约；Ollama 灵魂可生成个性化台词，规则灵魂使用自然语言模板
- 人物感知、可执行操作、长期记忆（默认 60 条记忆 / 16 条相关记忆 / 8 条最近对话）与可插拔灵魂接口
- 程序化随机地形：平地、森林、岩石与湖泊由种子确定性生成，地图向外无限延伸，可自由拖拽探索
- 河流向地图两端自然延伸；桥梁与道路可在运行时扩建，并立即纳入 A* 寻路
- 镇长可在地图工具栏选择场所类型并点击空地发布开荒令，也可在河道附近发布修桥令；地图上的金色「桥」标记是推荐桥位
- 资源点拥有坐标：水源靠近水域、矿脉位于岩层，枯竭后消失，荒野中会随机刷新新资源点
- 道路规划与 A* 寻路：河流不可通行，人物和动物跨河必须走桥，移动过程逐格沿路径推进
- 本地 Ollama 灵魂，默认仅镇长使用，模型 `qwen2.5:7b`，可运行时切换
- 像素风 Canvas 动画、场所招牌、人物/场所悬停简介
- 地图拖拽、滚轮缩放、复位、场所下拉聚焦，以及点击人物/场所查看详情
- 右侧事件、人物与关系面板，以及可切换的后台数据视图
