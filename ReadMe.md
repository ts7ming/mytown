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

- `world.json`：地图尺寸、场所坐标、河流与桥梁、气候、市场、人口与休息规则
- `items.json`：元素、物品、工具配方与元素配方
- `professions.json`：职业、性格、爱好、偏好与姓名池
- `creatures.json`：动物定义与初始动物

修改配置后使用 `--reset` 可重新生成初始状态。

## 目录结构

- `mytown/`：后端包
  - `registry.py`：配置注册表与类型化定义
  - `db.py`：SQLite 持久化与迁移
  - `world.py`：世界门面与调度
  - `systems/`：气候、经济、居民、动物、人口、快照与行为系统
- `web/`：前端
  - `index.html`：页面骨架
  - `css/style.css`：浅色主题与像素缩放样式
  - `js/map.js`：Canvas 像素地图、人物/动物精灵、河流、桥梁与悬停提示
  - `js/dashboard.js`：仓库、价格、人物、关系、事件等面板
  - `js/app.js`：状态拉取、暂停/恢复与页面交互

## Web API

- `GET /api/state`：获取当前世界快照
- `POST /api/pause`：暂停世界推进
- `POST /api/resume`：恢复世界推进

## 已实现内容

- 职业分工、工具制作、采集、农耕、烹饪、交易与教学
- 性别、婚姻、生育、亲子关系、教育与技能成长
- 心情、轮休、居民区休息与爱好恢复
- 娱乐场所、设备消耗与情绪反馈
- 季节、天气、资源再生与市场价格波动
- 2x2 格场所地块、横穿小镇的河流与 5 座桥梁
- 像素风 Canvas 动画、场所招牌、人物/场所悬停简介
- 右侧事件、人物与关系面板，以及可切换的后台数据视图
