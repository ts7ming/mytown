"""资源系统：资源点拥有坐标，随季节再生、枯竭消失并在荒野随机刷新。"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Set, Tuple

from .core import System

Point = Tuple[int, int]


class ResourceSystem(System):
    @property
    def config(self) -> Dict[str, Any]:
        return self.world.registry.resources

    def _center(self) -> Point:
        home = self.world.location("home")
        return int(home["x"]), int(home["y"])

    def _rng(self, salt: int = 0) -> random.Random:
        seed = int(self.world.registry.map_config.get("terrain_seed", 2026))
        return random.Random(seed + self.world.tick() * 7919 + salt)

    def _occupied(self) -> Set[Point]:
        db = self.world.db
        tiles: Set[Point] = set()
        for raw in self.world.registry.map_config.get("locations", {}).values():
            tiles.add((int(raw["x"]), int(raw["y"])))
        for table in ("houses", "facilities", "resource_nodes"):
            for row in db.query(f"SELECT x,y FROM {table}"):
                tiles.add((int(row["x"]), int(row["y"])))
        for plot in db.query("SELECT id FROM plots"):
            loc = self.world.plot_location(int(plot["id"]))
            tiles.add((int(loc["x"]), int(loc["y"])))
        return tiles

    def _near_water(self, point: Point) -> bool:
        x, y = point
        terrain = self.world.registry.terrain
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                if terrain.kind_at(x + dx, y + dy) == "water":
                    return True
        return False

    def _suitable(self, definition: Dict[str, Any], point: Point,
                  occupied: Set[Point]) -> bool:
        if point in occupied:
            return False
        kind = definition.get("kind", "")
        nav = self.world.registry.navigation
        if not nav.passable(point):
            return False
        terrain = self.world.registry.terrain.kind_at(point[0], point[1])
        if kind == "ore_vein":
            return terrain == "rock"
        if kind in ("tree", "forest"):
            return terrain in ("forest", "plain")
        if kind == "water_well":
            return self._near_water(point)
        return True

    def find_spot(self, definition: Dict[str, Any], rng: random.Random) -> Optional[Point]:
        cx, cy = self._center()
        radius = max(8, int(self.config.get("search_radius", 36)))
        occupied = self._occupied()
        for _ in range(400):
            point = (cx + rng.randint(-radius, radius), cy + rng.randint(-radius, radius))
            if self._suitable(definition, point, occupied):
                return point
        for _ in range(400):
            point = (cx + rng.randint(-radius, radius), cy + rng.randint(-radius, radius))
            if point not in occupied and self.world.registry.navigation.passable(point):
                return point
        return None

    def spawn_node(self, definition: Dict[str, Any], rng: Optional[random.Random] = None
                   ) -> Optional[int]:
        rng = rng or self._rng()
        point = self.find_spot(definition, rng)
        if point is None:
            return None
        cursor = self.world.db.execute(
            "INSERT INTO resource_nodes(kind,item,amount,max_amount,regen,x,y) "
            "VALUES(?,?,?,?,?,?,?)",
            (
                definition["kind"], definition["item"], int(definition["amount"]),
                int(definition["max"]), int(definition["regen"]), point[0], point[1],
            ),
        )
        return int(cursor.lastrowid)

    def seed_initial(self) -> None:
        count = max(1, int(self.config.get("initial_per_kind", 2)))
        for definition in self.world.registry.resource_nodes:
            rng = self._rng(len(definition["kind"]))
            for _ in range(count):
                self.spawn_node(definition, rng)

    def update(self) -> None:
        db = self.world.db
        tick = self.world.tick()
        season = self.world.world_value("season")
        effect = self.world.registry.climate["season_effects"].get(season, {})
        regen = max(0, round(float(effect.get("regen", 1.0))))
        db.execute(
            "UPDATE resource_nodes SET amount=MIN(max_amount,amount+?), empty_ticks=0 "
            "WHERE amount>0", (regen,)
        )
        db.execute("UPDATE resource_nodes SET empty_ticks=empty_ticks+1 WHERE amount<=0")
        ttl = max(1, int(self.config.get("deplete_ttl", 24)))
        db.execute("DELETE FROM resource_nodes WHERE empty_ticks>?", (ttl,))

        interval = max(1, int(self.config.get("spawn_interval_ticks", 12)))
        if tick % interval:
            return
        total = int(db.scalar("SELECT COUNT(*) FROM resource_nodes") or 0)
        max_nodes = int(self.config.get("max_nodes", 24))
        if total >= max_nodes:
            return
        per_kind = int(self.config.get("max_per_kind", 6))
        chance = float(self.config.get("spawn_chance", 0.55))
        spawned: List[str] = []
        for definition in self.world.registry.resource_nodes:
            if total >= max_nodes:
                break
            owned = int(db.scalar(
                "SELECT COUNT(*) FROM resource_nodes WHERE kind=?", (definition["kind"],)
            ) or 0)
            if owned >= per_kind:
                continue
            rng = self._rng(len(definition["kind"]) * 13)
            if rng.random() > chance:
                continue
            if self.spawn_node(definition, rng) is not None:
                spawned.append(definition["kind"])
                total += 1
        if spawned:
            self.world.log("世界", "资源刷新",
                           "荒野出现新资源点：" + "、".join(sorted(set(spawned))))
