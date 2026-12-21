"""确定性程序化地形：无限网格、随机地貌与向外延伸的河流。

地形只由坐标与种子决定，不需要存储整张地图；前端使用同样的算法绘制，
后端使用同样的结果判定通行与资源分布。
"""
from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from .navigation import segment_tiles

Point = Tuple[int, int]
MASK = 0xFFFFFFFF
PLAIN, FOREST, ROCK, WATER = "plain", "forest", "rock", "water"


def hash2(x: int, y: int, seed: int) -> float:
    """32 位整数哈希，与前端 MapView.hash 保持一致。"""
    n = (x * 374761393 + y * 668265263 + seed * 2246822519) & MASK
    n = ((n ^ (n >> 13)) * 1274126177) & MASK
    return ((n ^ (n >> 16)) & MASK) / 4294967296.0


def value_noise(x: float, y: float, scale: float, seed: int) -> float:
    """双线性平滑值噪声。"""
    fx, fy = x / scale, y / scale
    x0, y0 = math.floor(fx), math.floor(fy)
    tx, ty = fx - x0, fy - y0
    sx = tx * tx * (3 - 2 * tx)
    sy = ty * ty * (3 - 2 * ty)
    a = hash2(x0, y0, seed)
    b = hash2(x0 + 1, y0, seed)
    c = hash2(x0, y0 + 1, seed)
    d = hash2(x0 + 1, y0 + 1, seed)
    top = a + (b - a) * sx
    bottom = c + (d - c) * sx
    return top + (bottom - top) * sy


def fbm(x: int, y: int, seed: int) -> float:
    """三层分形噪声，返回 0~1 的高度值。"""
    return (
        value_noise(x, y, 26, seed) * 0.55
        + value_noise(x, y, 11, seed + 17) * 0.30
        + value_noise(x, y, 4, seed + 31) * 0.15
    )


class Terrain:
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.seed = int(config.get("terrain_seed", 2026))
        params = config.get("terrain", {})
        self.water_line = float(params.get("water_line", 0.34))
        self.rock_line = float(params.get("rock_line", 0.72))
        self.forest_line = float(params.get("forest_line", 0.60))
        self.river_span = int(params.get("river_span", 220))
        self.reserved: Set[Point] = self._reserved_tiles(config)
        self._river: Optional[Set[Point]] = None

    @staticmethod
    def _reserved_tiles(config: Dict[str, Any]) -> Set[Point]:
        """镇区已有设施强制为平地，保证初始布局始终连通。"""
        tiles: Set[Point] = set()
        tiles.update(segment_tiles(config.get("roads", [])))
        tiles.update(segment_tiles(config.get("river", [])))
        for bridge in config.get("bridges", []):
            tiles.add((int(bridge["x"]), int(bridge["y"])))
        for house in config.get("houses", []):
            tiles.add((int(house["x"]), int(house["y"])))
        for raw in config.get("locations", {}).values():
            x, y = int(raw["x"]), int(raw["y"])
            for dx in (0, 1):
                for dy in (0, 1):
                    tiles.add((x + dx, y + dy))
        return tiles

    def kind_at(self, x: int, y: int) -> str:
        point = (int(x), int(y))
        if point in self.reserved:
            return PLAIN
        if point in self.river_tiles():
            return WATER
        height = fbm(point[0], point[1], self.seed)
        if height < self.water_line:
            return WATER
        if height > self.rock_line:
            return ROCK
        if height > self.forest_line:
            return FOREST
        return PLAIN

    def passable(self, point: Point) -> bool:
        return self.kind_at(point[0], point[1]) not in (WATER, ROCK)

    def step_cost(self, point: Point) -> int:
        if self.kind_at(point[0], point[1]) == FOREST:
            return 4
        return 6

    def _river_offset(self, x: int, seed: int) -> float:
        wave = 2.0 * math.sin(x / 11.0)
        noise = 4.0 * (value_noise(x, 0, 18, seed) - 0.5)
        return wave + noise

    def river_tiles(self) -> Set[Point]:
        if self._river is not None:
            return self._river
        tiles: Set[Point] = set(segment_tiles(self.config.get("river", [])))
        anchors: List[Tuple[int, int]] = []
        for segment in self.config.get("river", []):
            x1, y1 = int(segment["x1"]), int(segment["y1"])
            x2, y2 = int(segment["x2"]), int(segment["y2"])
            anchors.append((min(x1, x2), y1 if x1 <= x2 else y2))
            anchors.append((max(x1, x2), y2 if x1 <= x2 else y1))
        if anchors:
            left_x = min(x for x, _ in anchors)
            right_x = max(x for x, _ in anchors)
            left_y = next(y for x, y in anchors if x == left_x)
            right_y = next(y for x, y in anchors if x == right_x)
            base_left = self._river_offset(left_x, self.seed)
            base_right = self._river_offset(right_x, self.seed)

            previous_y = left_y
            for x in range(left_x - 1, -self.river_span - 1, -1):
                y = left_y + round(self._river_offset(x, self.seed) - base_left)
                tiles.add((x, y))
                if y != previous_y:
                    tiles.add((x, previous_y))
                previous_y = y

            previous_y = right_y
            for x in range(right_x + 1, self.river_span + 1):
                y = right_y + round(self._river_offset(x, self.seed) - base_right)
                tiles.add((x, y))
                if y != previous_y:
                    tiles.add((x, previous_y))
                previous_y = y
        self._river = tiles
        return tiles

    def bridge_sites(self, limit: int = 6, radius: int = 44,
                     center: Optional[Point] = None) -> List[Dict[str, Any]]:
        """寻找尚未架桥、两岸可通行的河段，供镇长选择修桥位置。"""
        center = center or (24, 16)
        sites: List[Dict[str, Any]] = []
        for x, y in sorted(self.river_tiles()):
            if abs(x - center[0]) > radius or abs(y - center[1]) > radius:
                continue
            if not self.passable((x, y - 1)) or not self.passable((x, y + 1)):
                continue
            sites.append({
                "x": x, "y": y,
                "score": abs(x - center[0]) + abs(y - center[1]),
            })
        sites.sort(key=lambda site: site["score"])
        return sites[:limit]

    def snapshot(self) -> Dict[str, Any]:
        return {
            "seed": self.seed,
            "water_line": self.water_line,
            "rock_line": self.rock_line,
            "forest_line": self.forest_line,
            "reserved": [[x, y] for x, y in sorted(self.reserved)],
            "river_tiles": [{"x": x, "y": y} for x, y in sorted(self.river_tiles())],
        }
