# mytown v2

大模型驱动的世界模拟：框架只负责**世界表现与交互**，地形、资源、气候、种群、职业、场所、镇长与居民的一切行为均由本地 Ollama 采集信息后生成。

目标：模拟一个拥有现代社会全部知识的人，被置于原始自然环境中，如何一步步认识环境、招募人手、发明职业与场所、建立现代社会。

当前版本保存在 `v1` 分支（规则驱动实现），`main` 分支为本次重构后的 v2。

## 运行

需要 Python 3.10+ 与本地 [Ollama](https://ollama.com/)，无需 Python 第三方依赖。

```bash
ollama pull qwen2.5:7b
python run.py
```

浏览器打开 <http://127.0.0.1:8000>，输入关键词（如 `平原`、`海岛`、`江南`、`山林`）后点击「生成世界」。世界之魂推演期间页面会显示等待状态，耗时可能达到几十秒到数分钟。

常用参数：

```bash
python run.py --port 8010                    # 修改端口
python run.py --interval 30                  # 调整 tick 间隔（秒）
python run.py --model qwen2.5:14b            # 覆盖模型
python run.py --keyword 海岛 --reset          # 启动时直接生成新世界
python run.py --cli --keyword 平原 --ticks 5  # 命令行推演 5 个 tick
```

## 三层灵魂与模拟流程

| 灵魂 | 触发 | 输入感知 | 产出 |
|---|---|---|---|
| 世界之魂 `WorldSoul` | 用户输入关键词 | 关键词、地图尺寸 | 纯自然地图（不含任何人工建筑）、自然资源、物种布局、气候规律、镇长 |
| 镇长之魂 `MayorSoul` | 每个 tick | 世界总览、资源、场所、居民、关系、事件、对话、待办用户指令 | 招募、职业分配、发明场所与工程、资源变动、气候叙事、纲领与事件 |
| 居民之魂 `ResidentSoul` | 每个 tick 轮选居民 + 用户交谈时即时触发 | 自身状态、周边地形/资源/场所/人物、镇长纲领、记忆与对话 | 行动、目标坐标、台词、心情、记忆 |

框架对模型输出只做结构归一与几何约束（坐标越界修正、水域不可通行、ID 唯一、每次新增数量上限），**不实现任何职业、经济、社交或建设规则**。模型不可用时世界暂停并明确报错，不回退到规则逻辑。

## 设置

`config/settings.json` 仅含运行参数，不含世界规则：

```json
{
  "ollama": { "base_url": "http://127.0.0.1:11434", "model": "qwen2.5:7b",
              "timeout": 600, "temperature": 0.2, "num_predict": 4096, "think": false },
  "simulation": { "seconds_per_tick": 20.0, "minutes_per_tick": 5, "start_hour": 8,
                  "resident_decisions_per_tick": 12, "max_new_places_per_tick": 3,
                  "max_recruits_per_tick": 2, "history_limit": 24 },
  "world": { "width": 40, "height": 26,
             "suggested_keywords": ["平原", "海岛", "江南", "山林", "沙漠绿洲", "高原湖泊"] }
}
```

`resident_decisions_per_tick` 控制每 tick 调用居民之魂的次数（轮转覆盖全部居民）；`max_*` 是防止一次输出失控的技术上限；`timeout` 与 `num_predict` 已按本地模型的长输出预留。模型可在后台面板或 `POST /api/model` 运行时切换。

## 目录结构

```
mytown/
  cli.py          入口与命令行参数
  settings.py     最小运行设置
  llm.py          Ollama /api/chat 客户端与稳健 JSON 提取
  state.py        世界状态文档归一与地形网格几何
  store.py        SQLite 单文档持久化 + 思考日志
  engine.py       三层灵魂编排、决策落盘、用户意图
  snapshot.py     视图契约（与绘图工具无关）
  server.py       ticker 线程、HTTP API、静态前端
  souls/          prompts.py / perception.py / world_soul.py / mayor_soul.py / resident_soul.py
web/
  index.html      沿用原布局，增加创世与指令入口
  css/style.css
  js/config.js    仅视觉常量与工具
  js/api.js       传输层
  js/renderer.js  纯 Canvas 绘图层
  js/interaction.js 纯手势→语义事件层
  js/ui.js        HUD / 侧栏 / 后台面板
  js/app.js       装配层
tests/test_engine.py  离线回归测试（假模型客户端，不参与运行）
```

### 解耦边界

- **后端契约** `mytown/snapshot.py` 输出 `{born, status, hud, map, actors, relations, feed, thoughts}`，与具体绘图工具无关；后续若改用 Leaflet / D3 / Three.js 等，只需按该契约提供新的渲染与交互模块。
- **前端分层** `renderer.js` 只读取视图状态绘制，`interaction.js` 只把指针手势翻译为语义事件，`ui.js` 只渲染 DOM，`app.js` 负责连接 API。
- **地形单一来源** 地图由世界之魂以地形字符网格生成，前端直接按 `map.legend` 上色，不再存在前后端两套噪声算法。

## Web API

- `GET /api/state`：视图契约快照（含 `revision` 与 `server` 计时信息）
- `GET /api/model/health`：探测 Ollama 与可用模型
- `POST /api/pause`、`POST /api/resume`：暂停/恢复推进
- `POST /api/generate`：`{"keyword": "海岛"}`
- `POST /api/intents`：统一意图入口
  - 创世 `{"type": "generate", "keyword": "江南"}`
  - 移动化身 `{"type": "move", "x": 12, "y": 8}`
  - 与居民交谈 `{"type": "talk", "to_agent_id": 1, "text": "你好"}`
  - 向镇长下达指令 `{"type": "command", "text": "先搭建避雨的棚子"}`
- `POST /api/model`：`{"model": "qwen2.5:7b"}`

## 测试

```bash
python -m unittest discover -s tests -v
```
