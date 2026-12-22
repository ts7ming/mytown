"""感知采集：把世界状态压缩为三层灵魂各自可读的信息，不含任何决策逻辑。"""
from __future__ import annotations

from typing import Any, Dict

from ..state import TERRAIN_CODES, tile_at
from .prompts import MAYOR_SYSTEM, REPLY_SYSTEM, RESIDENT_SYSTEM

_CODE_LABELS = " ".join(f"{code}={label}" for code, (label, _) in TERRAIN_CODES.items())


def _short(text: Any, limit: int = 120) -> str:
    return str(text or "").replace("\n", " ")[:limit]


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _agent_line(agent: Dict[str, Any]) -> str:
    tags = []
    if agent.get("is_mayor"):
        tags.append("镇长")
    if agent.get("is_user"):
        tags.append("用户化身")
    return (f"#{agent['id']} {agent.get('name', '?')}（{agent.get('role', '?')}"
            f"{'，' + '，'.join(tags) if tags else ''}）"
            f"@({agent.get('x')},{agent.get('y')}) 心情{_num(agent.get('mood'), 60):.0f} "
            f"任务:{_short(agent.get('task'), 40)}")


def world_overview(state: Dict[str, Any], settings) -> str:
    history = int(settings.simulation.get("history_limit", 24))
    climate = state.get("climate", {})
    m = state.get("map", {})
    lines = [
        f"世界：{state.get('name')}（关键词：{state.get('keyword')}）",
        f"Tick {state['tick']}｜{state.get('game_time', {}).get('label', '')}｜"
        f"{climate.get('season', '-')}季 / {climate.get('weather', '-')}",
        f"气候规律：{_short(climate.get('rules'), 220)}",
        f"世界简报：{_short(state.get('summary'), 500)}",
        f"镇长纲领：{_short(state.get('directive'), 200)}",
        f"地图 {m.get('width')}x{m.get('height')}（{_CODE_LABELS}）:",
        *[str(row) for row in m.get("tiles", [])],
        "",
        "自然资源：" + ("；".join(
            f"#{r['id']} {r.get('kind')}→{r.get('item')} x{r.get('amount')} @({r.get('x')},{r.get('y')})"
            for r in state.get("resources", [])[:40]
        ) or "无"),
        "人工场所：" + ("；".join(
            f"{p.get('label')}[{p.get('kind')}] @({p.get('x')},{p.get('y')})"
            for p in state.get("places", [])[:40]
        ) or "无（尚无人工建筑）"),
        "在建工程：" + ("；".join(
            f"{p.get('label')} @({p.get('x')},{p.get('y')}) {p.get('status')} {p.get('progress')}%"
            for p in state.get("projects", [])[:12]
        ) or "无"),
        "动物：" + ("；".join(
            f"{a.get('kind')} @({a.get('x')},{a.get('y')})"
            for a in state.get("animals", [])[:20]
        ) or "无"),
        "居民：",
        *[_agent_line(a) for a in state.get("agents", []) if not a.get("is_user")][:30],
        "关系：" + ("；".join(
            f"{r.get('a')}-{r.get('b')} {r.get('type')} {_short(r.get('detail'), 30)}"
            for r in state.get("relations", [])[:20]
        ) or "无"),
        "最近事件：",
        *[f"#{e.get('tick')} {_short(e.get('who'), 20)} {_short(e.get('action'), 20)}: {_short(e.get('detail'), 100)}"
          for e in state.get("events", [])[-max(4, history // 2):]],
        "最近对话：",
        *[f"#{d.get('tick')} {_short(d.get('speaker'), 16)}→{_short(d.get('listener'), 16)}: {_short(d.get('text'), 100)}"
          for d in state.get("dialogues", [])[-10:]],
    ]
    pending = [i for i in state.get("intents", []) if i.get("status") == "pending"]
    if pending:
        lines.append("待处理的用户指令：")
        lines.extend(f"- {_short(i.get('text'), 160)}" for i in pending[-8:])
    return "\n".join(lines)


def mayor_prompt(state: Dict[str, Any], settings) -> tuple[str, str]:
    sim = settings.simulation
    caps = (
        f"本 tick 上限：最多新增 {int(sim.get('max_recruits_per_tick', 2))} 名居民、"
        f"{int(sim.get('max_new_places_per_tick', 3))} 处场所。请循序渐进。"
    )
    return MAYOR_SYSTEM, world_overview(state, settings) + "\n\n" + caps


def resident_prompt(state: Dict[str, Any], agent: Dict[str, Any], settings) -> tuple[str, str]:
    x, y = int(agent.get("x", 0)), int(agent.get("y", 0))
    radius = 4
    m = state.get("map", {})
    w, h = int(m.get("width", 0)), int(m.get("height", 0))
    nearby_rows = [
        "".join(
            tile_at(state, tx, ty)
            for tx in range(max(0, x - radius), min(w, x + radius + 1))
        )
        for ty in range(max(0, y - radius), min(h, y + radius + 1))
    ]

    def dist(item: Dict[str, Any]) -> int:
        return abs(int(item.get("x", 0)) - x) + abs(int(item.get("y", 0)) - y)

    resources = sorted(state.get("resources", []), key=dist)[:6]
    places = sorted(state.get("places", []), key=dist)[:6]
    people = sorted(
        (a for a in state.get("agents", []) if a["id"] != agent["id"]), key=dist
    )[:6]
    my_dialogues = [
        d for d in state.get("dialogues", [])
        if d.get("speaker") == agent.get("name") or d.get("listener") == agent.get("name")
    ][-6:]
    events = state.get("events", [])[-6:]

    user_text = "\n".join([
        f"你是：{_agent_line(agent)}",
        f"简介：{_short(agent.get('bio'), 180)}",
        f"近期记忆：{'；'.join(_short(s, 70) for s in agent.get('memory', [])) or '无'}",
        f"镇长纲领：{_short(state.get('directive'), 160)}",
        f"周边地形（中心为你，半径{radius}，{_CODE_LABELS}）:",
        *nearby_rows,
        "附近资源：" + ("；".join(
            f"{r.get('kind')}→{r.get('item')} @({r.get('x')},{r.get('y')}) 余{r.get('amount')}"
            for r in resources
        ) or "无"),
        "附近场所：" + ("；".join(
            f"{p.get('label')}[{p.get('kind')}] @({p.get('x')},{p.get('y')})"
            for p in places
        ) or "无"),
        "附近人物：" + ("；".join(_short(_agent_line(a), 70) for a in people) or "无"),
        "与我有关的对话：" + ("；".join(
            f"{d.get('speaker')}→{d.get('listener')}: {_short(d.get('text'), 80)}"
            for d in my_dialogues
        ) or "无"),
        "最近事件：" + ("；".join(
            f"{_short(e.get('detail'), 60)}" for e in events
        ) or "无"),
        f"地图尺寸：{w}x{h}，请选择地图内的目标坐标。",
    ])
    return RESIDENT_SYSTEM, user_text


def reply_prompt(state: Dict[str, Any], agent: Dict[str, Any], text: str) -> tuple[str, str]:
    user_text = "\n".join([
        f"你是：{_agent_line(agent)}",
        f"简介：{_short(agent.get('bio'), 180)}",
        f"近期记忆：{'；'.join(_short(s, 70) for s in agent.get('memory', [])) or '无'}",
        f"镇长纲领：{_short(state.get('directive'), 160)}",
        f"当前任务：{_short(agent.get('task'), 80)}",
        f"世界：{state.get('name')}，{state.get('climate', {}).get('season', '-')}季"
        f" {state.get('climate', {}).get('weather', '-')}，Tick {state['tick']}",
        f"用户化身对你说：{text}",
    ])
    return REPLY_SYSTEM, user_text
