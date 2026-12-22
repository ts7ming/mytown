"""世界状态文档：由模型生成与更新，框架只做结构归一与几何约束。"""
from __future__ import annotations

from collections import deque
from typing import Any, Dict, Iterable, List, Optional, Tuple

TERRAIN_CODES = {
    "g": ("草地", "#a7d18b"),
    "f": ("森林", "#5c9458"),
    "w": ("水域", "#6fa8dc"),
    "s": ("沙地", "#e3d3a3"),
    "r": ("岩地", "#9ba3ab"),
    "m": ("山地", "#7b7f85"),
    "p": ("沼泽", "#8fa876"),
    "i": ("雪地", "#e8eef2"),
}
CODE_ALIASES = {
    "grass": "g", "plain": "g", "平原": "g", "草地": "g", "g": "g",
    "forest": "f", "树林": "f", "森林": "f", "f": "f",
    "water": "w", "sea": "w", "lake": "w", "river": "w", "水": "w", "w": "w",
    "sand": "s", "beach": "s", "沙": "s", "s": "s",
    "rock": "r", "stone": "r", "岩": "r", "r": "r",
    "mountain": "m", "hill": "m", "山": "m", "m": "m",
    "marsh": "p", "swamp": "p", "湿地": "p", "p": "p",
    "snow": "i", "ice": "i", "雪": "i", "i": "i",
}
DEFAULT_AGENT_COLORS = ["#0969da", "#8250df", "#bc4c00", "#1a7f37", "#9a6700", "#0550ae"]
EVENT_LIMIT = 200
DIALOGUE_LIMIT = 120


def new_empty_state(keyword: str = "") -> Dict[str, Any]:
    return {
        "keyword": keyword,
        "name": "未命名的世界",
        "summary": "",
        "tick": 0,
        "game_time": {"hour": 8, "minute": 0, "label": "第 1 日 08:00"},
        "climate": {"season": "-", "weather": "-", "rules": ""},
        "map": {"width": 0, "height": 0, "tiles": []},
        "resources": [],
        "places": [],
        "agents": [],
        "animals": [],
        "projects": [],
        "relations": [],
        "directive": "",
        "events": [],
        "dialogues": [],
        "intents": [],
    }


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _coord(value: Any, default: int) -> int:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return default


def _color(value: Any, default: str) -> str:
    text = str(value or "").strip()
    return text if text.startswith("#") and len(text) in (4, 7, 9) else default


def _as_list(value: Any) -> List[Dict[str, Any]]:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        return [value]
    return []


def _next_id(rows: Iterable[Dict[str, Any]]) -> int:
    return max((_coord(row.get("id"), 0) for row in rows), default=0) + 1


def normalize_tiles(raw: Any, width: int, height: int) -> List[str]:
    """将模型产出归一为固定宽高的地形字符行，未知字符按草地处理。"""
    rows = [str(row) for row in raw] if isinstance(raw, list) else []
    result: List[str] = []
    for y in range(height):
        line = rows[y] if y < len(rows) else ""
        chars: List[str] = []
        for x in range(width):
            token = line[x] if x < len(line) else "g"
            chars.append(CODE_ALIASES.get(str(token).strip().lower(), "g"))
        result.append("".join(chars))
    return result


def tile_at(state: Dict[str, Any], x: int, y: int) -> str:
    tiles = state.get("map", {}).get("tiles") or []
    if 0 <= y < len(tiles) and 0 <= x < len(tiles[y]):
        return tiles[y][x]
    return "g"


def is_water(state: Dict[str, Any], x: int, y: int) -> bool:
    return tile_at(state, x, y) == "w"


def bridge_tiles(state: Dict[str, Any]) -> set:
    result = set()
    for place in state.get("places", []):
        label = f"{place.get('kind', '')} {place.get('label', '')}"
        if "桥" in label or "bridge" in label.lower():
            x, y = _coord(place.get("x"), -1), _coord(place.get("y"), -1)
            result.add((x, y))
    return result


def is_passable(state: Dict[str, Any], x: int, y: int) -> bool:
    w = _coord(state.get("map", {}).get("width"), 0)
    h = _coord(state.get("map", {}).get("height"), 0)
    if not (0 <= x < w and 0 <= y < h):
        return False
    return not is_water(state, x, y) or (x, y) in bridge_tiles(state)


def find_passable_near(state: Dict[str, Any], x: int, y: int, max_radius: int = 12) -> Tuple[int, int]:
    w = _coord(state.get("map", {}).get("width"), 0)
    h = _coord(state.get("map", {}).get("height"), 0)
    x = max(0, min(w - 1, x))
    y = max(0, min(h - 1, y))
    if is_passable(state, x, y):
        return x, y
    for radius in range(1, max_radius + 1):
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                if max(abs(dx), abs(dy)) != radius:
                    continue
                nx, ny = x + dx, y + dy
                if is_passable(state, nx, ny):
                    return nx, ny
    return x, y


def path_between(state: Dict[str, Any], start: Tuple[int, int],
                 goal: Tuple[int, int], limit: int = 4000) -> List[Tuple[int, int]]:
    """在地形网格上做 BFS 寻路，仅用于让精灵沿可通行地面移动。"""
    sx, sy = start
    gx, gy = goal
    w = _coord(state.get("map", {}).get("width"), 0)
    h = _coord(state.get("map", {}).get("height"), 0)
    if not (0 <= sx < w and 0 <= sy < h and 0 <= gx < w and 0 <= gy < h):
        return []
    if not is_passable(state, gx, gy):
        gx, gy = find_passable_near(state, gx, gy)
    if (sx, sy) == (gx, gy):
        return [(sx, sy)]
    queue = deque([(sx, sy)])
    prev: Dict[Tuple[int, int], Tuple[int, int]] = {(sx, sy): (sx, sy)}
    expansions = 0
    while queue and expansions < limit:
        cx, cy = queue.popleft()
        expansions += 1
        if (cx, cy) == (gx, gy):
            break
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = cx + dx, cy + dy
            if (nx, ny) not in prev and is_passable(state, nx, ny):
                prev[(nx, ny)] = (cx, cy)
                queue.append((nx, ny))
    if (gx, gy) not in prev:
        return [(sx, sy)]
    path: List[Tuple[int, int]] = []
    cur = (gx, gy)
    while cur != (sx, sy):
        path.append(cur)
        cur = prev[cur]
    path.reverse()
    return [(sx, sy)] + path


def _normalize_list(rows: List[Dict[str, Any]], state: Dict[str, Any],
                    next_id: int, default_color: str) -> Tuple[List[Dict[str, Any]], int]:
    w = _coord(state.get("map", {}).get("width"), 1)
    h = _coord(state.get("map", {}).get("height"), 1)
    result: List[Dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        ident = _coord(item.get("id"), 0)
        if ident < 1 or any(r["id"] == ident for r in result):
            ident = next_id
        next_id = max(next_id, ident + 1)
        item["id"] = ident
        x = max(0, min(w - 1, _coord(item.get("x"), w // 2)))
        y = max(0, min(h - 1, _coord(item.get("y"), h // 2)))
        tx = max(0, min(w - 1, _coord(item.get("target_x", item.get("x")), x)))
        ty = max(0, min(h - 1, _coord(item.get("target_y", item.get("y")), y)))
        item["x"], item["y"] = x, y
        item["target_x"], item["target_y"] = tx, ty
        item["color"] = _color(item.get("color"), default_color)
        result.append(item)
    return result, next_id


def normalize_state(raw: Dict[str, Any], settings) -> Dict[str, Any]:
    """保证视图层所需的最小结构完整；不引入任何社会/经济规则。"""
    state = new_empty_state(str(raw.get("keyword") or ""))
    for key, value in raw.items():
        if key not in state:
            state[key] = value

    state["name"] = str(raw.get("name") or "未命名的世界")[:80]
    state["summary"] = str(raw.get("summary") or "")[:4000]
    state["keyword"] = str(raw.get("keyword") or state["keyword"])[:40]
    state["tick"] = max(0, _coord(raw.get("tick"), 0))
    state["directive"] = str(raw.get("directive") or "")[:1000]

    game_time = raw.get("game_time") if isinstance(raw.get("game_time"), dict) else {}
    hour = max(0, min(23, _coord(game_time.get("hour"), 8)))
    minute = max(0, min(59, _coord(game_time.get("minute"), 0)))
    state["game_time"] = {
        "hour": hour, "minute": minute,
        "label": str(game_time.get("label") or f"第 {state['tick'] // 288 + 1} 日 {hour:02d}:{minute:02d}"),
    }

    climate = raw.get("climate") if isinstance(raw.get("climate"), dict) else {}
    state["climate"] = {
        "season": str(climate.get("season") or "-")[:20],
        "weather": str(climate.get("weather") or "-")[:20],
        "rules": str(climate.get("rules") or "")[:1500],
    }

    map_data = raw.get("map") if isinstance(raw.get("map"), dict) else {}
    width = max(12, min(80, _coord(map_data.get("width"), settings.world["width"])))
    height = max(10, min(60, _coord(map_data.get("height"), settings.world["height"])))
    state["map"] = {
        "width": width,
        "height": height,
        "tiles": normalize_tiles(map_data.get("tiles"), width, height),
    }

    next_id = 1
    resources, next_id = _normalize_list(
        _as_list(raw.get("resources")), state, next_id, "#2da44e"
    )
    for node in resources:
        node["kind"] = str(node.get("kind") or "资源")
        node["item"] = str(node.get("item") or "物产")
        node["amount"] = max(0, _num(node.get("amount"), 5))
        node["desc"] = str(node.get("desc") or "")
    state["resources"] = resources

    places, next_id = _normalize_list(_as_list(raw.get("places")), state, next_id, "#8250df")
    for place in places:
        place["kind"] = str(place.get("kind") or "场所")
        place["label"] = str(place.get("label") or place["kind"])
        place["desc"] = str(place.get("desc") or "")
    state["places"] = places

    agents, next_id = _normalize_list(_as_list(raw.get("agents")), state, next_id, "#57606a")
    for index, agent in enumerate(agents):
        agent["name"] = str(agent.get("name") or f"居民{agent['id']}")[:40]
        agent["role"] = str(agent.get("role") or "居民")[:40]
        agent["bio"] = str(agent.get("bio") or "")[:600]
        agent["task"] = str(agent.get("task") or "")[:160]
        agent["action"] = str(agent.get("action") or "")[:60]
        agent["thought"] = str(agent.get("thought") or "")[:600]
        agent["mood"] = max(0, min(100, _num(agent.get("mood"), 60)))
        agent["is_mayor"] = bool(agent.get("is_mayor", False))
        agent["is_user"] = bool(agent.get("is_user", False))
        if not agent["color"].startswith("#") or agent["is_user"]:
            agent["color"] = "#cf222e" if agent["is_user"] else DEFAULT_AGENT_COLORS[index % len(DEFAULT_AGENT_COLORS)]
        memory = agent.get("memory")
        agent["memory"] = [str(m)[:200] for m in memory[-12:]] if isinstance(memory, list) else []
    state["agents"] = agents

    animals, next_id = _normalize_list(_as_list(raw.get("animals")), state, next_id, "#8a6d3b")
    for animal in animals:
        animal["kind"] = str(animal.get("kind") or "动物")
    state["animals"] = animals

    projects, next_id = _normalize_list(_as_list(raw.get("projects")), state, next_id, "#9a6700")
    for project in projects:
        project["label"] = str(project.get("label") or "工程")
        project["status"] = str(project.get("status") or "active")
        project["progress"] = max(0, min(100, _num(project.get("progress"), 0)))
    state["projects"] = projects

    state["relations"] = _as_list(raw.get("relations"))[:60]
    state["events"] = _as_list(raw.get("events"))[-EVENT_LIMIT:]
    state["dialogues"] = _as_list(raw.get("dialogues"))[-DIALOGUE_LIMIT:]
    state["intents"] = _as_list(raw.get("intents"))[-40:]

    for index, row in enumerate(state["events"], 1):
        row.setdefault("id", index)
        row.setdefault("tick", state["tick"])
    for index, row in enumerate(state["dialogues"], 1):
        row.setdefault("id", index)
        row.setdefault("tick", state["tick"])
    for index, row in enumerate(state["intents"], 1):
        row.setdefault("id", index)
        row.setdefault("tick", state["tick"])
    return state
