"""世界门面：持有注册表与数据库，编排各系统推进 tick。"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional

from .cognition import soul_names
from .registry import Registry
from .db import Database
from .navigation import decode_path, encode_path
from .systems import (
    AgentSystem, AnimalSystem, ClimateSystem, EconomySystem, MindSystem,
    PopulationSystem, SnapshotSystem, StaticDataSystem,
)


class World:
    def __init__(self, registry: Registry, db_path: str = ":memory:"):
        self.registry = registry
        self.db = Database(db_path)
        self.systems: Dict[str, Any] = {}
        self.initialized = False

    # ---------- 初始化 ----------
    def initialize(self, reset: bool = False) -> None:
        self.db.init_schema()
        static = StaticDataSystem(self)
        if reset:
            static.reset()
            if "mind" in self.systems:
                self.systems["mind"].reset()
        static.setup()
        self._register_systems()
        for name in ("economy",):
            if self.db.scalar("SELECT COUNT(*) FROM market_prices") == 0:
                self.systems[name].setup()
        if self.db.scalar("SELECT COUNT(*) FROM agents") == 0:
            self._seed_state()
        self.initialized = True
        self.db.commit()

    def _register_systems(self) -> None:
        if self.systems:
            return
        self.systems = {
            "climate": ClimateSystem(self),
            "economy": EconomySystem(self),
            "mind": MindSystem(self),
            "agents": AgentSystem(self),
            "animals": AnimalSystem(self),
            "population": PopulationSystem(self),
            "snapshot": SnapshotSystem(self),
        }

    def generate_name(self, gender: Optional[str] = None, rng: Any = None) -> tuple[str, str]:
        """生成一个未使用的姓名；随机组合优先，耗尽后才使用数字后缀。"""
        rng = rng or random
        pool = self.registry.names
        if gender is None:
            gender = rng.choice(["男", "女"])
        used = {row[0] for row in self.db.query("SELECT name FROM agents")}
        surnames = pool["surnames"]
        given_pool = pool["male"] if gender == "男" else pool["female"]
        for _ in range(200):
            name = rng.choice(surnames) + rng.choice(given_pool)
            if name not in used:
                return name, gender
        base = rng.choice(surnames) + rng.choice(given_pool)
        suffix = 2
        name = f"{base}{suffix}"
        while name in used:
            suffix += 1
            name = f"{base}{suffix}"
        return name, gender

    def _seed_state(self) -> None:
        registry = self.registry
        self.set_world_value("tick", "0")
        self.set_world_value("season", registry.climate["seasons"][0])
        self.set_world_value("weather", "阴")
        for item, qty in registry.initial_warehouse.items():
            self.add(item, qty)
        if self.db.scalar("SELECT COUNT(*) FROM market_prices") == 0:
            self.systems["economy"].setup()

        rng = random.Random(2026)
        residence = self.location("residence")
        for profession in registry.professions.values():
            for _ in range(profession.initial_count):
                name, gender = self.generate_name(rng=rng)
                self.db.execute(
                    "INSERT INTO agents(name,profession,gender,personality,hobby,preference,x,y) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (
                        name, profession.name, gender,
                        rng.choice(registry.personalities),
                        rng.choice(list(registry.hobbies)),
                        rng.choice(registry.preferences),
                        residence["x"], residence["y"],
                    ),
                )

        pasture = self.location("pasture")
        for animal in registry.initial_animals:
            definition = registry.animals.get(animal["kind"])
            if definition:
                self.db.execute(
                    "INSERT INTO animals(kind,x,y) VALUES(?,?,?)",
                    (definition.name, pasture["x"], pasture["y"]),
                )

        for _ in range(registry.plots):
            self.db.execute(
                "INSERT INTO plots(grow_need) VALUES(?)", (int(registry.rules["seed_growth_ticks"]),)
            )
        for node in registry.resource_nodes:
            self.db.execute(
                "INSERT INTO resource_nodes(kind,item,amount,max_amount,regen) VALUES(?,?,?,?,?)",
                (node["kind"], node["item"], node["amount"], node["max"], node["regen"]),
            )

    # ---------- 通用工具 ----------
    def tick(self) -> int:
        return int(self.world_value("tick") or 0)

    def world_value(self, key: str) -> Optional[str]:
        return self.db.scalar("SELECT value FROM world_state WHERE key=?", (key,))

    def set_world_value(self, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO world_state(key,value) VALUES(?,?)", (key, str(value)))

    def log(self, who: str, action: str, detail: str = "") -> None:
        self.db.execute(
            "INSERT INTO event_log(tick,who,action,detail) VALUES(?,?,?,?)",
            (self.tick(), who, action, detail),
        )

    def qty(self, item: str) -> int:
        return int(self.db.scalar("SELECT qty FROM warehouse WHERE item=?", (item,)) or 0)

    def add(self, item: str, qty: int) -> None:
        if qty == 0:
            return
        self.db.execute(
            "INSERT INTO warehouse(item,qty) VALUES(?,?) "
            "ON CONFLICT(item) DO UPDATE SET qty=qty+excluded.qty",
            (item, qty),
        )

    def take(self, item: str, qty: int) -> bool:
        if self.qty(item) < qty:
            return False
        self.add(item, -qty)
        return True

    def consume(self, requirements: Dict[str, int]) -> bool:
        if any(self.qty(item) < qty for item, qty in requirements.items()):
            return False
        for item, qty in requirements.items():
            self.add(item, -qty)
        return True

    def label(self, item: str) -> str:
        return self.registry.label(item)

    def category(self, item: str) -> str:
        return self.registry.category(item)

    def food_nutrition(self, item: str) -> float:
        value = self.registry.nutrition(item)
        return value if value else float(self.registry.rules["nutrition_per_food"])

    def element_available(self, element: Optional[str]) -> bool:
        if not element:
            return True
        names = [name for name, definition in self.registry.items.items() if definition.element == element]
        return any(self.qty(name) > 0 for name in names)

    def available_food(self, preferred: Optional[str] = None) -> Optional[str]:
        if preferred and self.category(preferred) == "food" and self.qty(preferred) > 0:
            return preferred
        candidates = [
            (self.qty(name), name)
            for name, definition in self.registry.items.items()
            if definition.category == "food" and self.qty(name) > 0
        ]
        return max(candidates)[1] if candidates else None

    def element_recipes_available(self) -> bool:
        return bool(self.registry.element_recipes)

    # ---------- 市场 ----------
    def gold(self) -> float:
        return float(self.world_value("gold") or 0)

    def adjust_gold(self, delta: float) -> None:
        self.set_world_value("gold", str(self.gold() + delta))

    def price(self, item: str) -> float:
        return float(self.db.scalar("SELECT current_price FROM market_prices WHERE item=?", (item,)) or 0)

    def set_price(self, item: str, price: float) -> None:
        self.db.execute(
            "UPDATE market_prices SET current_price=? WHERE item=?", (round(price, 2), item)
        )

    def record_trade(self, side: str, item: str, qty: int, price: float, gold: float) -> None:
        self.db.execute(
            "INSERT INTO trade_log(tick,side,item,qty,price,gold) VALUES(?,?,?,?,?,?)",
            (self.tick(), side, item, qty, round(price, 2), round(gold, 2)),
        )

    # ---------- 空间 ----------
    def location(self, key: Optional[str]) -> Dict[str, Any]:
        return self.registry.location(key)

    def plot_location(self, plot_id: int) -> Dict[str, Any]:
        field = self.location("field")
        index = (plot_id - 1) % 4
        return {
            "x": field["x"] + (index - 1) * 2,
            "y": field["y"] + (index // 2) * 2,
            "label": f"农田{plot_id}",
        }

    def _move_speed(self) -> int:
        return max(1, int(self.registry.map_config.get("move_speed", 1)))

    def at(self, entity: Any, loc: Dict[str, Any]) -> bool:
        return entity["x"] == loc["x"] and entity["y"] == loc["y"]

    def start_travel(self, table: str, entity: Any, loc: Dict[str, Any]) -> None:
        navigation = self.registry.navigation
        route = navigation.route((entity["x"], entity["y"]), (loc["x"], loc["y"]))
        if len(route) < 2:
            self.db.execute(
                f"UPDATE {table} SET target_x=?, target_y=?, travel_ticks=0, "
                "travel_path='[]', travel_index=0 WHERE id=?",
                (loc["x"], loc["y"], entity["id"]),
            )
            return
        steps = len(route) - 1
        speed = self._move_speed()
        distance = max(1, (steps + speed - 1) // speed)
        self.db.execute(
            f"UPDATE {table} SET target_x=?, target_y=?, travel_ticks=?, travel_path=?, "
            "travel_index=0 WHERE id=?",
            (route[-1][0], route[-1][1], distance, encode_path(route), entity["id"]),
        )

    def ensure_at(self, table: str, entity: Any, loc: Dict[str, Any]) -> bool:
        if self.at(entity, loc):
            return True
        self.start_travel(table, entity, loc)
        return False

    def advance_travel(self, table: str, entity: Any) -> bool:
        remaining = int(entity["travel_ticks"] or 0)
        if not remaining:
            return True
        navigation = self.registry.navigation
        raw_path = entity["travel_path"] if "travel_path" in entity.keys() else ""
        path = decode_path(raw_path)
        index = int(entity["travel_index"] or 0) if "travel_index" in entity.keys() else 0
        tx, ty = entity["target_x"], entity["target_y"]
        if tx is None or ty is None:
            self.db.execute(
                f"UPDATE {table} SET travel_ticks=0, travel_path='[]', travel_index=0 WHERE id=?",
                (entity["id"],),
            )
            return True
        if not path or index >= len(path) - 1 or (
            index == 0 and (
                abs(path[0][0] - entity["x"]) > 0.01
                or abs(path[0][1] - entity["y"]) > 0.01
            )
        ):
            path = navigation.route((entity["x"], entity["y"]), (tx, ty))
            index = 0
        if not path:
            path = [(int(round(entity["x"])), int(round(entity["y"])))]
        index = min(len(path) - 1, index + self._move_speed())
        remaining -= 1
        if remaining <= 0 or index >= len(path) - 1:
            index = len(path) - 1
            remaining = 0
        x, y = path[index]
        self.db.execute(
            f"UPDATE {table} SET x=?, y=?, travel_ticks=?, travel_index=? WHERE id=?",
            (x, y, remaining, index, entity["id"]),
        )
        return remaining <= 0

    # ---------- 主循环 ----------
    @property
    def climate(self) -> ClimateSystem:
        return self.systems["climate"]

    @property
    def mind(self) -> MindSystem:
        return self.systems["mind"]

    def set_soul(self, agent_id: int, name: str) -> str:
        return self.mind.set_soul(agent_id, name)

    def soul_names(self) -> List[str]:
        return soul_names()

    def set_model(self, model: str) -> int:
        return self.mind.set_model(model)

    def step(self) -> None:
        if not self.initialized:
            self.initialize()
        self.set_world_value("tick", str(self.tick() + 1))
        self.systems["climate"].update()
        self.systems["economy"].update()
        self.systems["agents"].update()
        self.systems["animals"].update()
        self.systems["population"].update()
        self.db.commit()

    def run(self, ticks: int, verbose: bool = True, log_every: int = 10) -> None:
        if not self.initialized:
            self.initialize()
        for _ in range(ticks):
            self.step()
            if verbose and self.tick() % log_every == 0:
                self.print_status(recent_events=4)

    def snapshot(self, running: bool = False) -> Dict[str, Any]:
        return self.systems["snapshot"].build(running)

    def print_status(self, recent_events: int = 0) -> None:
        alive = int(self.db.scalar("SELECT COUNT(*) FROM agents WHERE alive=1") or 0)
        stock = {
            row["item"]: row["qty"]
            for row in self.db.query("SELECT item, qty FROM warehouse ORDER BY item")
        }
        print(
            f"=== tick {self.tick()} | {self.world_value('season')}·{self.world_value('weather')} "
            f"| 国库 {self.gold():.0f}金 | 居民 {alive} ==="
        )
        print("仓库:", " ".join(f"{self.label(k)}x{v}" for k, v in stock.items()))
        for a in self.db.query(
            "SELECT name,profession,gender,age,hunger,task,alive FROM agents ORDER BY id"
        ):
            flag = "" if a["alive"] else " [死亡]"
            print(
                f"  {a['name']}({a['profession']}/{a['gender']}) 年龄={a['age']} "
                f"饥饿={a['hunger']:.0f} 行动={a['task']}{flag}"
            )
        print()
