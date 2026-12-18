"""地图通行判定与路径规划：河流不可通行，桥梁与道路构成路网。"""
from __future__ import annotations

import heapq
import json
from itertools import count
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

Point = Tuple[int, int]


def segment_tiles(segments: Iterable[Dict[str, Any]]) -> Set[Point]:
    """把轴对齐线段（也兼容斜线）展开为格子集合。"""
    result: Set[Point] = set()
    for segment in segments:
        x1, y1 = int(segment["x1"]), int(segment["y1"])
        x2, y2 = int(segment["x2"]), int(segment["y2"])
        steps = max(abs(x2 - x1), abs(y2 - y1))
        if steps == 0:
            result.add((x1, y1))
            continue
        dx = (x2 - x1) / steps
        dy = (y2 - y1) / steps
        for index in range(steps + 1):
            result.add((round(x1 + dx * index), round(y1 + dy * index)))
    return result


def encode_path(path: Sequence[Point]) -> str:
    return json.dumps([[int(x), int(y)] for x, y in path], separators=(",", ":"))


def decode_path(raw: Any) -> List[Point]:
    """兼容数据库里的 JSON 字符串与快照里的数组。"""
    if not raw:
        return []
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, str):
        try:
            items = json.loads(raw)
        except (TypeError, ValueError):
            return []
    else:
        return []
    path: List[Point] = []
    for item in items:
        try:
            path.append((int(item[0]), int(item[1])))
        except (TypeError, ValueError, IndexError, KeyError):
            continue
    return path


class Navigation:
    def __init__(self, config: Dict[str, Any]):
        self.width = int(config.get("width", 30))
        self.height = int(config.get("height", 18))
        self.bridges = frozenset(
            (int(bridge["x"]), int(bridge["y"])) for bridge in config.get("bridges", [])
        )
        self.river = frozenset(segment_tiles(config.get("river", [])))
        self.blocked = frozenset(self.river - self.bridges)
        self.roads = frozenset(segment_tiles(config.get("roads", [])) | set(self.bridges))

    def in_bounds(self, point: Point) -> bool:
        x, y = point
        return 0 <= x < self.width and 0 <= y < self.height

    def passable(self, point: Point) -> bool:
        return self.in_bounds(point) and point not in self.blocked

    def snap(self, point: Sequence[float]) -> Point:
        cell = (int(round(float(point[0]))), int(round(float(point[1]))))
        return cell if self.passable(cell) else self.nearest_passable(cell) or cell

    def nearest_passable(self, point: Point) -> Optional[Point]:
        if self.passable(point):
            return point
        x, y = point
        for radius in range(1, max(self.width, self.height)):
            candidates = []
            for dx in range(-radius, radius + 1):
                for dy in range(-radius, radius + 1):
                    if max(abs(dx), abs(dy)) != radius:
                        continue
                    cell = (x + dx, y + dy)
                    if self.passable(cell):
                        candidates.append((abs(dx) + abs(dy), cell))
            if candidates:
                return min(candidates)[1]
        return None

    def step_cost(self, point: Point) -> int:
        if point in self.roads:
            return 2
        return 6

    def neighbors(self, point: Point) -> Iterable[Point]:
        x, y = point
        for cell in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if self.passable(cell):
                yield cell

    def route(self, start: Sequence[float], goal: Sequence[float]) -> List[Point]:
        """返回包含起点和终点的逐格路径；不可达时只返回起点。"""
        origin = self.snap(start)
        target = self.snap(goal)
        if origin == target:
            return [origin]

        def heuristic(cell: Point) -> int:
            return 2 * (abs(cell[0] - target[0]) + abs(cell[1] - target[1]))

        tie = count()
        heap: List[Tuple[int, int, int, Point]] = [(heuristic(origin), 0, next(tie), origin)]
        best: Dict[Point, int] = {origin: 0}
        previous: Dict[Point, Point] = {}

        while heap:
            _, cost, _, cell = heapq.heappop(heap)
            if cost != best.get(cell):
                continue
            if cell == target:
                path = [cell]
                while path[-1] != origin:
                    path.append(previous[path[-1]])
                path.reverse()
                return path
            for neighbor in self.neighbors(cell):
                new_cost = cost + self.step_cost(neighbor)
                if new_cost < best.get(neighbor, 1 << 30):
                    best[neighbor] = new_cost
                    previous[neighbor] = cell
                    heapq.heappush(
                        heap, (new_cost + heuristic(neighbor), new_cost, next(tie), neighbor)
                    )
        return [origin]

    def reachable(self, start: Sequence[float], roads_only: bool = False) -> Set[Point]:
        origin = self.snap(start)
        seen = {origin}
        queue = [origin]
        while queue:
            cell = queue.pop()
            for neighbor in self.neighbors(cell):
                if neighbor in seen:
                    continue
                if roads_only and neighbor not in self.roads:
                    continue
                seen.add(neighbor)
                queue.append(neighbor)
        return seen

    def validate(self, locations: Dict[str, Any]) -> None:
        """启动时确保每个场所都可通行且接入路网。"""
        if not locations:
            return
        keys = list(locations)
        first = locations[keys[0]]
        origin = (int(first["x"]), int(first["y"]))
        walkable = self.reachable(origin)
        roads = self.reachable(origin, roads_only=True)
        problems = []
        for key, location in locations.items():
            cell = (int(location["x"]), int(location["y"]))
            if cell not in walkable:
                problems.append(f"{key} 不可通行")
            elif cell not in roads:
                problems.append(f"{key} 未接入道路")
        if problems:
            raise ValueError("地图场所连通性检查失败：" + "、".join(problems))
