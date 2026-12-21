"""地图通行判定与路径规划：河流与险地不可通行，桥梁与道路构成路网。

地图不设边界：网格坐标可以是任意整数，通行判定交给程序化地形，
寻路只在起点与终点附近的有限窗口内搜索以保证性能。
"""
from __future__ import annotations

import heapq
import json
from itertools import count
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

Point = Tuple[int, int]
WORLD_LIMIT = 4096
SEARCH_MARGIN = 64
MAX_EXPANSIONS = 40000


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


def segment_to_tiles(segment: Sequence[int]) -> Set[Point]:
    if len(segment) < 4:
        return set()
    return segment_tiles([{
        "x1": int(segment[0]), "y1": int(segment[1]),
        "x2": int(segment[2]), "y2": int(segment[3]),
    }])


class Navigation:
    def __init__(self, config: Dict[str, Any], terrain: Any = None):
        # 尺寸仅作为镇区参考，不再限定活动范围。
        self.width = int(config.get("width", 30))
        self.height = int(config.get("height", 18))
        self.terrain = terrain
        self.bridges: Set[Point] = {
            (int(bridge["x"]), int(bridge["y"])) for bridge in config.get("bridges", [])
        }
        self.river: Set[Point] = set(terrain.river_tiles()) if terrain else set(
            segment_tiles(config.get("river", []))
        )
        self.roads: Set[Point] = segment_tiles(config.get("roads", [])) | set(self.bridges)
        self._refresh_blocked()

    def _refresh_blocked(self) -> None:
        self.blocked: Set[Point] = self.river - self.bridges

    def sync_built(self, bridges: Iterable[Sequence[int]] = (),
                   roads: Iterable[Sequence[int]] = ()) -> None:
        """把地图建成后的桥梁与道路纳入通行与寻路。"""
        for x, y in bridges:
            point = (int(x), int(y))
            self.bridges.add(point)
            self.roads.add(point)
        for segment in roads:
            self.roads.update(segment_to_tiles(segment))
        self._refresh_blocked()

    def add_bridge(self, point: Point) -> None:
        self.bridges.add((int(point[0]), int(point[1])))
        self.roads.add((int(point[0]), int(point[1])))
        self._refresh_blocked()

    def add_road(self, segment: Sequence[int]) -> None:
        self.roads.update(segment_to_tiles(segment))

    def in_bounds(self, point: Point) -> bool:
        x, y = point
        return -WORLD_LIMIT <= x <= WORLD_LIMIT and -WORLD_LIMIT <= y <= WORLD_LIMIT

    def passable(self, point: Point) -> bool:
        if not self.in_bounds(point) or point in self.blocked:
            return False
        if self.terrain is not None:
            return self.terrain.passable(point)
        return True

    def snap(self, point: Sequence[float]) -> Point:
        cell = (int(round(float(point[0]))), int(round(float(point[1]))))
        return cell if self.passable(cell) else self.nearest_passable(cell) or cell

    def nearest_passable(self, point: Point) -> Optional[Point]:
        if self.passable(point):
            return point
        x, y = point
        for radius in range(1, 64):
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

    def nearest_river_tile(self, point: Point, radius: int = 6) -> Optional[Point]:
        """把修桥点击位置吸附到附近最近的河段。"""
        x, y = int(point[0]), int(point[1])
        if (x, y) in self.river and (x, y) not in self.bridges:
            return (x, y)
        best: Optional[Point] = None
        best_dist = radius + 1
        for dx in range(-radius, radius + 1):
            for dy in range(-radius, radius + 1):
                cell = (x + dx, y + dy)
                if cell not in self.river or cell in self.bridges:
                    continue
                dist = abs(dx) + abs(dy)
                if dist < best_dist:
                    best, best_dist = cell, dist
        return best if best_dist <= radius else None

    def step_cost(self, point: Point) -> int:
        if point in self.roads:
            return 2
        if self.terrain is not None:
            return self.terrain.step_cost(point)
        return 6

    def neighbors(self, point: Point, bounds: Optional[Tuple[int, int, int, int]] = None
                  ) -> Iterable[Point]:
        x, y = point
        for cell in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if bounds and not (bounds[0] <= cell[0] <= bounds[1]
                               and bounds[2] <= cell[1] <= bounds[3]):
                continue
            if self.passable(cell):
                yield cell

    def route_to_road(self, point: Point, limit: int = 24) -> Optional[Point]:
        """广度优先寻找最近的可通行道路格，用于自动接路。"""
        origin = self.snap(point)
        if origin in self.roads:
            return origin
        seen = {origin}
        queue = [origin]
        while queue:
            cell = queue.pop(0)
            if abs(cell[0] - origin[0]) > limit or abs(cell[1] - origin[1]) > limit:
                continue
            for neighbor in self.neighbors(cell):
                if neighbor in seen:
                    continue
                seen.add(neighbor)
                if neighbor in self.roads:
                    return neighbor
                queue.append(neighbor)
        return None

    def route(self, start: Sequence[float], goal: Sequence[float]) -> List[Point]:
        """返回包含起点和终点的逐格路径；不可达时只返回起点。"""
        origin = self.snap(start)
        target = self.snap(goal)
        if origin == target:
            return [origin]

        bounds = (
            min(origin[0], target[0]) - SEARCH_MARGIN,
            max(origin[0], target[0]) + SEARCH_MARGIN,
            min(origin[1], target[1]) - SEARCH_MARGIN,
            max(origin[1], target[1]) + SEARCH_MARGIN,
        )

        def heuristic(cell: Point) -> int:
            return 2 * (abs(cell[0] - target[0]) + abs(cell[1] - target[1]))

        tie = count()
        heap: List[Tuple[int, int, int, Point]] = [(heuristic(origin), 0, next(tie), origin)]
        best: Dict[Point, int] = {origin: 0}
        previous: Dict[Point, Point] = {}
        expansions = 0

        while heap and expansions < MAX_EXPANSIONS:
            _, cost, _, cell = heapq.heappop(heap)
            if cost != best.get(cell):
                continue
            expansions += 1
            if cell == target:
                path = [cell]
                while path[-1] != origin:
                    path.append(previous[path[-1]])
                path.reverse()
                return path
            for neighbor in self.neighbors(cell, bounds):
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
        roads = self.reachable(origin, roads_only=True)
        problems = []
        for key, location in locations.items():
            cell = (int(location["x"]), int(location["y"]))
            if cell not in roads:
                problems.append(f"{key} 未接入道路")
        if problems:
            raise ValueError("地图场所连通性检查失败：" + "、".join(problems))
