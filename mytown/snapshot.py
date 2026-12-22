"""视图契约：把世界状态翻译为与绘图工具无关的中间数据，供任意前端消费。"""
from __future__ import annotations

from typing import Any, Dict

from .state import TERRAIN_CODES


def build_view(engine, running: bool) -> Dict[str, Any]:
    status = engine.status()
    state = engine.state
    settings = engine.settings
    if state is None:
        return {
            "born": False,
            "status": {**status, "running": running, "model": settings.model,
                       "tick_seconds": float(settings.simulation["seconds_per_tick"]),
                       "suggested_keywords": settings.world["suggested_keywords"]},
            "hud": {}, "map": None, "actors": [], "relations": [],
            "feed": {"events": [], "dialogues": []}, "thoughts": status["thoughts"],
            "user_agent_id": None,
        }

    agents = [
        {
            "id": a["id"], "name": a["name"], "role": a["role"],
            "x": a["x"], "y": a["y"], "target_x": a["target_x"], "target_y": a["target_y"],
            "color": a["color"], "bio": a["bio"], "task": a["task"],
            "action": a["action"], "thought": a["thought"], "mood": round(a["mood"]),
            "is_mayor": a["is_mayor"], "is_user": a["is_user"], "memory": a["memory"],
            "role_label": "你（化身）" if a["is_user"] else ("镇长" if a["is_mayor"] else a["role"]),
        }
        for a in state["agents"]
    ]
    mayor = next((a for a in agents if a["is_mayor"]), None)
    user = next((a for a in agents if a["is_user"]), None)
    climate = state["climate"]

    return {
        "born": True,
        "status": {**status, "running": running, "model": settings.model,
                   "tick_seconds": float(settings.simulation["seconds_per_tick"]),
                   "suggested_keywords": settings.world["suggested_keywords"]},
        "hud": {
            "world_name": state["name"],
            "keyword": state["keyword"],
            "tick": state["tick"],
            "game_time": state["game_time"]["label"],
            "season": climate["season"],
            "weather": climate["weather"],
            "population": len([a for a in agents if not a["is_user"]]),
            "mayor_id": mayor["id"] if mayor else None,
            "mayor_name": mayor["name"] if mayor else "空缺",
            "summary": state["summary"],
            "directive": state["directive"],
            "climate_rules": climate["rules"],
        },
        "map": {
            "width": state["map"]["width"],
            "height": state["map"]["height"],
            "tiles": state["map"]["tiles"],
            "legend": {code: {"label": label, "color": color}
                       for code, (label, color) in TERRAIN_CODES.items()},
            "resources": state["resources"],
            "places": state["places"],
            "projects": state["projects"],
            "animals": state["animals"],
        },
        "actors": agents,
        "user_agent_id": user["id"] if user else None,
        "relations": state["relations"],
        "feed": {
            "events": state["events"][-40:][::-1],
            "dialogues": state["dialogues"][-40:],
        },
        "thoughts": status["thoughts"],
    }
