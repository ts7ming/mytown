"""世界门面：持有注册表与数据库，编排各系统推进 tick。"""
from __future__ import annotations

import json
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


PERSONALITY_TRAITS: Dict[str, Dict[str, float]] = {
    "开朗": {"外向": 0.7, "友善": 0.5},
    "内向": {"外向": -0.6, "谨慎": 0.4},
    "勤劳": {"勤勉": 0.8},
    "沉稳": {"谨慎": 0.6, "友善": 0.2},
    "好奇": {"外向": 0.3, "勤勉": 0.2},
    "温和": {"友善": 0.8},
    "急躁": {"友善": -0.4, "谨慎": -0.5},
    "谨慎": {"谨慎": 0.8},
}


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
        else:
            self._upgrade_state()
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

    def _seed_traits(self, agent_id: int, personality: str) -> None:
        for trait, value in PERSONALITY_TRAITS.get(personality, {}).items():
            self.db.execute(
                "INSERT OR REPLACE INTO agent_traits(agent_id,trait,value) VALUES(?,?,?)",
                (agent_id, trait, value),
            )

    def _seed_houses(self) -> None:
        for index, house in enumerate(self.registry.houses, start=1):
            self.db.execute(
                "INSERT INTO houses(label,x,y,color) VALUES(?,?,?,?)",
                (
                    house.get("label", f"住宅{index}"),
                    int(house["x"]), int(house["y"]),
                    house.get("color", "#b0885a"),
                ),
            )

    def _seed_facilities(self) -> None:
        for kind in self.registry.science.get(
            "facility_kinds", ["field", "kitchen", "workshop", "market", "lab"]
        ):
            loc = self.registry.locations.get(kind)
            if not loc or self.db.scalar(
                "SELECT COUNT(*) FROM facilities WHERE kind=? AND branch=0", (kind,)
            ):
                continue
            self.db.execute(
                "INSERT INTO facilities(site_key,kind,label,x,y,level,branch,built_tick) "
                "VALUES(?,?,?,?,?,1,0,0)",
                (kind, kind, loc.label, loc.x, loc.y),
            )

    def _upgrade_state(self) -> None:
        """给旧存档补齐住宅、人格倾向和初始背包。"""
        if self.db.scalar("SELECT COUNT(*) FROM houses") == 0:
            self._seed_houses()
        self._seed_facilities()
        base_inventory = self.registry.rules.get("initial_inventory", {})
        for row in self.db.query("SELECT id,personality FROM agents"):
            agent_id = int(row["id"])
            if row["personality"] and not self.db.scalar(
                "SELECT COUNT(*) FROM agent_traits WHERE agent_id=?", (agent_id,)
            ):
                self._seed_traits(agent_id, row["personality"])
            if not self.inventory(agent_id):
                for item, qty in base_inventory.items():
                    self.inv_add(agent_id, item, int(qty))
            if self.db.scalar("SELECT house_id FROM agents WHERE id=?", (agent_id,)) is None:
                self.assign_house(agent_id)
        current = self.mayor()
        if current and current["alive"] and current["profession"] != "mayor":
            self.db.execute(
                "UPDATE agents SET profession='mayor', "
                "former_profession=COALESCE(former_profession, profession) WHERE id=?",
                (current["id"],),
            )
        if not current or not current["alive"]:
            self.elect_mayor(initial=not current)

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
        self._seed_houses()
        self._seed_facilities()
        gold_range = registry.rules.get("initial_gold", {})
        gold_min = float(gold_range.get("min", 30))
        gold_max = float(gold_range.get("max", 120))
        base_inventory = registry.rules.get("initial_inventory", {})
        residence = self.location("residence")
        for profession in registry.professions.values():
            for _ in range(profession.initial_count):
                name, gender = self.generate_name(rng=rng)
                personality = rng.choice(registry.personalities)
                cursor = self.db.execute(
                    "INSERT INTO agents(name,profession,gender,personality,hobby,preference,gold,x,y) "
                    "VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        name, profession.name, gender, personality,
                        rng.choice(list(registry.hobbies)),
                        rng.choice(registry.preferences),
                        round(rng.uniform(gold_min, gold_max), 2),
                        residence["x"], residence["y"],
                    ),
                )
                agent_id = int(cursor.lastrowid)
                self.assign_house(agent_id)
                personal = dict(base_inventory)
                if profession.name == "merchant":
                    personal["food"] = personal.get("food", 0) + 1
                for item, qty in personal.items():
                    self.inv_add(agent_id, item, int(qty))
                self._seed_traits(agent_id, personality)

        self.elect_mayor(initial=True, rng=rng)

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

    # ---------- 镇长与镇务 ----------
    def mayor_id(self) -> Optional[int]:
        value = self.world_value("mayor_id")
        return int(value) if value and str(value).isdigit() else None

    def mayor(self) -> Optional[Any]:
        mayor_id = self.mayor_id()
        return self.db.one("SELECT * FROM agents WHERE id=?", (mayor_id,)) if mayor_id else None

    def is_mayor(self, agent: Any) -> bool:
        mayor_id = self.mayor_id()
        return mayor_id is not None and int(agent["id"]) == mayor_id

    def set_mayor(self, agent_id: int, reason: str = "", rng: Any = None) -> Optional[Any]:
        agent = self.db.one("SELECT * FROM agents WHERE id=? AND alive=1", (agent_id,))
        if not agent:
            return None
        old_id = self.mayor_id()
        if old_id == int(agent_id) and agent["profession"] == "mayor":
            return agent

        if old_id and old_id != int(agent_id):
            old = self.db.one("SELECT * FROM agents WHERE id=?", (old_id,))
            if old and old["alive"]:
                restore = old["former_profession"] or "gatherer"
                self.db.execute(
                    "UPDATE agents SET profession=?, former_profession=NULL, task='' WHERE id=?",
                    (restore, old_id),
                )
                self.remember(old_id, "election", "镇长",
                              f"{agent['name']} 接任镇长，你卸任后恢复{restore}职责。", 6)
            elif old:
                self.db.execute(
                    "UPDATE agents SET former_profession=NULL WHERE id=?", (old_id,)
                )

        former = agent["profession"] if agent["profession"] != "mayor" else agent["former_profession"]
        self.db.execute(
            "UPDATE agents SET profession='mayor', former_profession=?, task='治理小镇' WHERE id=?",
            (former, agent_id),
        )
        self.set_world_value("mayor_id", str(agent_id))
        self.set_world_value("mayor_since", str(self.tick()))
        cooldown = int(self.registry.governance.get("order_cooldown_ticks", 12))
        self.set_world_value("governance_order", json.dumps({
            "priority": "growth", "label": "发展人口", "reason": "新镇长上任。",
            "tick": self.tick() - cooldown, "mayor_id": int(agent_id),
        }, ensure_ascii=False))
        if "mind" in self.systems:
            self.mind.refresh_mayor_souls()
        self.log("选举", "镇长", f"{agent['name']} 当选镇长，不再兼任原职业。{reason}")
        self.remember(agent_id, "election", "镇长",
                      f"你当选镇长，专职治理小镇、增长人口并减少死亡。{reason}", 9)
        return self.db.one("SELECT * FROM agents WHERE id=?", (agent_id,))

    def elect_mayor(self, initial: bool = False, rng: Any = None) -> Optional[Any]:
        candidates = list(self.db.query(
            "SELECT * FROM agents WHERE alive=1 AND profession!='mayor' "
            "AND COALESCE(temporary,0)=0 ORDER BY id"
        ))
        if not candidates:
            self.set_world_value("mayor_id", "")
            return None
        rng = rng or random
        if initial:
            chosen = rng.choice(candidates)
            return self.set_mayor(int(chosen["id"]), "初始镇长由抽签随机产生。")
        min_age = int(self.registry.governance.get("election_min_age", 60))
        adults = [row for row in candidates if int(row["age"]) >= min_age] or candidates
        scored = []
        for row in adults:
            score = (
                int(row["skill"]) * 0.08 + int(row["education"]) * 0.03
                + float(row["mood"]) * 0.02
                + self.trait(int(row["id"]), "勤勉") * 5
                + self.trait(int(row["id"]), "友善") * 3
                + rng.random()
            )
            scored.append((score, row))
        scored.sort(key=lambda item: item[0], reverse=True)
        chosen = scored[0][1]
        detail = "、".join(
            f"{row['name']}:{score:.2f}" for score, row in scored[:4]
        )
        self.log("选举", "镇长", f"候选人得分：{detail}。")
        return self.set_mayor(int(chosen["id"]), "镇长死亡或空缺，经选举产生。")

    def governance_order(self) -> Dict[str, Any]:
        raw = self.world_value("governance_order")
        if raw:
            try:
                data = json.loads(raw)
                if isinstance(data, dict):
                    return data
            except (TypeError, ValueError):
                pass
        return {
            "priority": "growth", "label": "发展人口", "reason": "默认镇务。",
            "tick": 0, "mayor_id": self.mayor_id(),
        }

    def issue_order(self, order: Dict[str, Any]) -> Dict[str, Any]:
        clean = {
            "priority": str(order.get("priority", "growth")),
            "label": str(order.get("label", "发展人口")),
            "reason": str(order.get("reason", ""))[:200],
            "tick": self.tick(), "mayor_id": self.mayor_id(),
        }
        self.set_world_value("governance_order", json.dumps(clean, ensure_ascii=False))
        self.log("镇务", clean["label"], clean["reason"])
        return clean

    def governor_due(self) -> bool:
        cooldown = max(1, int(self.registry.governance.get("order_cooldown_ticks", 12)))
        return self.tick() - int(self.governance_order().get("tick", 0)) >= cooldown

    def governance_context(self) -> Dict[str, Any]:
        config = self.registry.governance
        alive = int(self.db.scalar("SELECT COUNT(*) FROM agents WHERE alive=1") or 0)
        hungry = int(self.db.scalar(
            "SELECT COUNT(*) FROM agents WHERE alive=1 AND hunger>=?",
            (float(config.get("hunger_alert", 45)),)
        ) or 0)
        deaths = int(self.db.scalar(
            "SELECT COUNT(*) FROM event_log WHERE tick>=? "
            "AND (action='饿死' OR action='衰老死亡')",
            (self.tick() - int(config.get("deaths_window", 20)),)
        ) or 0)
        food_total = self.total_item("food")
        return {
            "tick": self.tick(), "population": alive,
            "goal": int(config.get("population_goal", 12)),
            "hungry": hungry,
            "hungry_alert": int(config.get("hungry_count_alert", 2)),
            "deaths": deaths,
            "food": int(food_total),
            "food_alert": int(config.get("food_alert", 10)),
            "previous": self.governance_order(),
        }

    def dispatch_relief(self) -> Dict[str, int]:
        """镇长特权：归集家庭余粮，优先救济饥饿居民，再回补困难家庭。"""
        result = {"collected": 0, "delivered": 0, "topped": 0}
        mayor = self.mayor()
        if not mayor or not mayor["alive"]:
            return result
        config = self.registry.governance
        reserve = max(0, int(config.get("relief_household_reserve", 6)))
        limit = max(1, int(config.get("relief_dispatch_limit", 24)))
        hunger_line = float(config.get("relief_hunger", 40))
        bag_reserve = max(0, int(config.get("relief_bag_reserve", 2)))

        for row in self.db.query(
            "SELECT house_id,qty FROM household_storage "
            "WHERE item=? AND qty>? ORDER BY qty DESC", ("food", reserve)
        ):
            if result["collected"] >= limit:
                break
            amount = min(row["qty"] - reserve, limit - result["collected"])
            self.household_add(row["house_id"], "food", -amount)
            self.add("food", amount)
            result["collected"] += amount

        for agent in self.db.query(
            "SELECT * FROM agents WHERE alive=1 AND hunger>=? ORDER BY hunger DESC",
            (hunger_line,)
        ):
            if result["delivered"] >= limit or self.qty("food") <= 0:
                break
            need = max(0, bag_reserve - self.inv_qty(agent["id"], "food"))
            amount = min(need, self.qty("food"), limit - result["delivered"])
            if amount <= 0:
                continue
            self.add("food", -amount)
            self.inv_add(agent["id"], "food", amount)
            result["delivered"] += amount

        for house in self.db.query("SELECT id FROM houses ORDER BY id"):
            if self.qty("food") <= 0 or result["topped"] >= limit:
                break
            current = self.household_qty(house["id"], "food")
            if current >= reserve:
                continue
            amount = min(reserve - current, self.qty("food"), limit - result["topped"])
            if amount <= 0:
                continue
            self.add("food", -amount)
            self.household_add(house["id"], "food", amount)
            result["topped"] += amount

        if any(result.values()):
            detail = (f"归集余粮 {result['collected']}，救济饥饿居民 {result['delivered']}，"
                      f"回补家庭 {result['topped']}")
            self.log("镇务", "资源调度", detail)
            self.remember(int(mayor["id"]), "govern", "food",
                          f"以镇长权限调度粮食：{detail}", 7)
        return result

    # ---------- 科研、设施与建设 ----------
    def science(self) -> int:
        return int(float(self.world_value("science") or 0))

    def adjust_science(self, delta: int) -> int:
        value = max(0, self.science() + int(delta))
        self.set_world_value("science", str(value))
        return value

    def facility_multiplier(self, kind: str) -> float:
        base = self.db.one(
            "SELECT level FROM facilities WHERE kind=? AND branch=0", (kind,)
        )
        branches = int(self.db.scalar(
            "SELECT COUNT(*) FROM facilities WHERE kind=? AND branch=1", (kind,)
        ) or 0)
        config = self.registry.science
        level = int(base["level"]) if base else 1
        return round(
            1.0 + (level - 1) * float(config.get("output_per_level", 0.25))
            + branches * float(config.get("output_per_branch", 0.15)), 3
        )

    def facility_for_item(self, item: str) -> str:
        mapping = {
            "crop": "field", "food": "kitchen", "ale": "market", "tea": "market",
            "hammer": "workshop", "hoe": "workshop", "pot": "workshop",
            "chess_set": "workshop", "instrument": "workshop", "costume": "workshop",
        }
        if item in mapping:
            return mapping[item]
        row = self.db.one("SELECT kind FROM resource_nodes WHERE item=? LIMIT 1", (item,))
        return row["kind"] if row else "home"

    def upgrade_facility(self, kind: str) -> bool:
        config = self.registry.science
        facility = self.db.one(
            "SELECT * FROM facilities WHERE kind=? AND branch=0", (kind,)
        )
        if not facility or int(facility["level"]) >= int(config.get("max_level", 5)):
            return False
        level = int(facility["level"])
        science_cost = int(config.get("upgrade_science_base", 10)) * level
        gold_cost = int(config.get("upgrade_gold_base", 20)) * level
        if self.science() < science_cost or self.gold() < gold_cost:
            return False
        self.adjust_science(-science_cost)
        self.adjust_gold(-gold_cost)
        self.db.execute("UPDATE facilities SET level=? WHERE id=?", (level + 1, facility["id"]))
        self.log("科研", "设施升级",
                 f"{facility['label']} 升至 {level + 1} 级，产量系数 "
                 f"{self.facility_multiplier(kind):.2f}，耗 science {science_cost}、金 {gold_cost}")
        return True

    def add_branch(self, kind: str) -> bool:
        config = self.registry.science
        branches = int(self.db.scalar(
            "SELECT COUNT(*) FROM facilities WHERE kind=? AND branch=1", (kind,)
        ) or 0)
        science_cost = int(config.get("branch_science_base", 20)) * (branches + 1)
        gold_cost = int(config.get("branch_gold_base", 40)) * (branches + 1)
        if self.science() < science_cost or self.gold() < gold_cost:
            return False
        site = next(
            (s for s in config.get("expansion_sites", [])
             if s["kind"] == kind and not self.db.scalar(
                 "SELECT COUNT(*) FROM facilities WHERE site_key=?", (s["key"],)
             )),
            None,
        )
        if not site:
            return False
        self.adjust_science(-science_cost)
        self.adjust_gold(-gold_cost)
        self.db.execute(
            "INSERT INTO facilities(site_key,kind,label,x,y,level,branch,built_tick) "
            "VALUES(?,?,?,?,?,1,1,?)",
            (site["key"], kind, site["label"], site["x"], site["y"], self.tick()),
        )
        road = site.get("road")
        if road:
            self.db.execute(
                "INSERT INTO built_roads(x1,y1,x2,y2,built_tick) VALUES(?,?,?,?,?)",
                (*road, self.tick()),
            )
        self.log("科研", "开设分店",
                 f"{site['label']} 建成（{kind}），全镇产能系数 {self.facility_multiplier(kind):.2f}")
        return True

    def project_for(self, agent: Any) -> Optional[Any]:
        project_id = agent["project_id"] if "project_id" in agent.keys() else None
        if not project_id:
            return None
        return self.db.one(
            "SELECT * FROM projects WHERE id=? AND status='active'", (project_id,)
        )

    def create_project(self, site: Dict[str, Any], worker_id: int) -> Optional[int]:
        worker = self.db.one("SELECT * FROM agents WHERE id=? AND alive=1", (worker_id,))
        if not worker or self.project_for(worker):
            return None
        required = max(1, int(self.registry.science.get("construction_required", 4)))
        cursor = self.db.execute(
            "INSERT INTO projects(site_key,kind,label,worker_id,required,created_tick) "
            "VALUES(?,?,?,?,?,?)",
            (site["key"], site["kind"], site["label"], worker_id, required, self.tick()),
        )
        project_id = int(cursor.lastrowid)
        self.db.execute(
            "UPDATE agents SET project_id=?,task=? WHERE id=?",
            (project_id, f"开荒·{site['label']}", worker_id),
        )
        self.log("建设", "开荒", f"{worker['name']} 被派往开荒：{site['label']}")
        self.remember(worker_id, "construction", site["key"],
                      f"受镇长派遣开荒 {site['label']}，需 {required} 个工时。", 6)
        return project_id

    def _complete_project(self, project: Any) -> None:
        site = next(
            (s for s in self.registry.science.get("expansion_sites", [])
             if s["key"] == project["site_key"]), None
        )
        if not site:
            return
        self.db.execute(
            "INSERT INTO facilities(site_key,kind,label,x,y,level,branch,built_tick) "
            "VALUES(?,?,?,?,?,1,1,?)",
            (site["key"], site["kind"], site["label"], site["x"], site["y"], self.tick()),
        )
        road = site.get("road")
        if road:
            self.db.execute(
                "INSERT INTO built_roads(x1,y1,x2,y2,built_tick) VALUES(?,?,?,?,?)",
                (*road, self.tick()),
            )
        self.db.execute("UPDATE projects SET status='done' WHERE id=?", (project["id"],))
        self.db.execute(
            "UPDATE agents SET project_id=NULL,task='' WHERE project_id=?", (project["id"],)
        )
        self.log("建设", "新场所",
                 f"{site['label']} 建成并接入道路，{site['kind']} 产能系数 "
                 f"{self.facility_multiplier(site['kind']):.2f}")

    def advance_project(self, agent: Any) -> str:
        project = self.project_for(agent)
        if not project:
            return "无建设任务"
        site = next(
            (s for s in self.registry.science.get("expansion_sites", [])
             if s["key"] == project["site_key"]), None
        )
        if not site:
            return "工地不存在"
        target = {
            "key": site["key"], "label": site["label"],
            "x": site["x"], "y": site["y"],
        }
        if not self.ensure_at("agents", agent, target):
            return "前往工地"
        new_progress = int(project["progress"]) + 1
        self.db.execute(
            "UPDATE projects SET progress=? WHERE id=?", (new_progress, project["id"])
        )
        if new_progress >= int(project["required"]):
            self._complete_project(project)
            return "建设完工"
        self.log(agent["name"], "开荒", f"{site['label']} 进度 {new_progress}/{project['required']}")
        return "开荒"

    def expand_town(self) -> None:
        config = self.registry.science
        population = int(self.db.scalar("SELECT COUNT(*) FROM agents WHERE alive=1") or 0)
        if population < int(config.get("expansion_min_population", 14)):
            return
        last = int(float(self.world_value("last_expansion_tick") or -9999))
        if self.tick() - last < int(config.get("expansion_interval_ticks", 60)):
            return
        if self.db.scalar("SELECT COUNT(*) FROM projects WHERE status='active'"):
            return
        site = next(
            (s for s in config.get("expansion_sites", [])
             if population >= int(s.get("min_population", 999))
             and not self.db.scalar(
                 "SELECT COUNT(*) FROM facilities WHERE site_key=?", (s["key"],)
             )),
            None,
        )
        if not site:
            return
        science_cost = int(config.get("expansion_science", 12))
        gold_cost = int(config.get("expansion_gold", 25))
        if self.science() < science_cost or self.gold() < gold_cost:
            return
        worker = self.db.one(
            "SELECT * FROM agents WHERE alive=1 AND temporary=0 AND project_id IS NULL "
            "AND profession IN ('gatherer','farmer','craftsman') ORDER BY skill DESC LIMIT 1"
        )
        if not worker:
            return
        self.adjust_science(-science_cost)
        self.adjust_gold(-gold_cost)
        self.create_project(site, int(worker["id"]))
        self.set_world_value("last_expansion_tick", str(self.tick()))
        self.log("镇务", "开荒令",
                 f"人口 {population}，镇长下令建设 {site['label']}，"
                 f"耗 science {science_cost}、金 {gold_cost}")

    # ---------- 职业协作请求与临时招募 ----------
    def request_resource(self, agent: Any, item: str, qty: int = 1,
                         reason: str = "", escalate: bool = False) -> Optional[int]:
        config = self.registry.governance
        cooldown = int(config.get("request_cooldown_ticks", 20))
        kind = "labor" if escalate else "resource"
        target = "mayor" if escalate else self.registry.dependencies.get(
            agent["profession"], {}
        ).get(item)
        if not target or target == agent["profession"]:
            target = "mayor"
            kind = "labor"
        existing = self.db.scalar(
            "SELECT COUNT(*) FROM profession_requests WHERE requester_id=? AND item=? "
            "AND status='open' AND kind=? AND tick>=?",
            (int(agent["id"]), item, kind, self.tick() - cooldown),
        )
        if existing:
            return None
        cursor = self.db.execute(
            "INSERT INTO profession_requests"
            "(tick,requester_id,profession,target_profession,kind,item,qty,reason) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                self.tick(), int(agent["id"]), agent["profession"], target,
                kind, item, max(1, int(qty)), reason[:160],
            ),
        )
        label = self.label(item)
        who = f"{agent['name']}·{self.registry.professions.get(agent['profession']).label if agent['profession'] in self.registry.professions else agent['profession']}"
        self.log("请求", f"{who}→{target}", f"需要{label}x{qty}：{reason}")
        return int(cursor.lastrowid)

    def expire_requests(self) -> None:
        cooldown = int(self.registry.governance.get("request_cooldown_ticks", 20))
        cutoff = self.tick() - max(60, cooldown * 3)
        self.db.execute(
            "UPDATE profession_requests SET status='expired' "
            "WHERE status='open' AND tick<?", (cutoff,)
        )

    def open_requests(self, target_profession: Optional[str] = None) -> List[Any]:
        if target_profession:
            return list(self.db.query(
                "SELECT * FROM profession_requests WHERE status='open' "
                "AND target_profession=? ORDER BY tick,id", (target_profession,)
            ))
        return list(self.db.query(
            "SELECT * FROM profession_requests WHERE status='open' ORDER BY tick,id"
        ))

    def requested_item(self, profession: str) -> Optional[str]:
        row = self.db.one(
            "SELECT item FROM profession_requests WHERE status='open' "
            "AND target_profession=? AND kind='resource' AND item IS NOT NULL "
            "ORDER BY tick DESC,id DESC LIMIT 1", (profession,)
        )
        return row["item"] if row else None

    def fulfill_requests(self, item: str, qty: int = 1) -> None:
        if qty <= 0:
            return
        rows = self.db.query(
            "SELECT id,qty FROM profession_requests WHERE status='open' "
            "AND item=? ORDER BY tick,id", (item,)
        )
        for row in rows:
            if qty < row["qty"]:
                self.db.execute(
                    "UPDATE profession_requests SET qty=qty-? WHERE id=?", (qty, row["id"])
                )
                return
            qty -= row["qty"]
            self.db.execute(
                "UPDATE profession_requests SET status='fulfilled', resolved_tick=? WHERE id=?",
                (self.tick(), row["id"]),
            )
            if qty <= 0:
                return

    def recruit_temporary_worker(self, profession: str, reason: str = "") -> Optional[int]:
        mayor = self.mayor()
        if not mayor or not mayor["alive"] or profession not in self.registry.professions:
            return None
        config = self.registry.governance
        current = int(self.db.scalar(
            "SELECT COUNT(*) FROM agents WHERE alive=1 AND temporary=1"
        ) or 0)
        if current >= int(config.get("max_temporary_workers", 3)):
            self.log("招募", "临时人手", "已达临时人手上限，暂缓招募。")
            return None
        cost = int(config.get("recruit_food_cost", 6))
        if not self.take_for(mayor, "food", cost):
            self.log("招募", "临时人手", "粮食不足以支付招募报酬。")
            return None
        rng = random.Random(self.tick() * 991 + len(profession))
        name, gender = self.generate_name(gender=rng.choice(["男", "女"]), rng=rng)
        duration = int(config.get("temporary_duration_ticks", 80))
        cursor = self.db.execute(
            "INSERT INTO agents"
            "(name,profession,gender,personality,hobby,preference,skill,gold,"
            "temporary,temp_until,x,y) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                name, profession, gender, rng.choice(self.registry.personalities),
                rng.choice(list(self.registry.hobbies)),
                rng.choice(self.registry.preferences), 2, 10.0, 1,
                self.tick() + duration, 24, 8,
            ),
        )
        agent_id = int(cursor.lastrowid)
        self.assign_house(agent_id)
        self.inv_add(agent_id, "food", 2)
        self.log("招募", "临时人手",
                 f"{name}（{profession}）受雇 {duration} tick，报酬 {cost} 份食物。{reason}")
        self.remember(int(mayor["id"]), "govern", "recruit",
                      f"招募临时{profession} {name}以缓解资源紧缺，期限 {duration} tick。", 7)
        return agent_id

    def process_mayor_requests(self) -> None:
        mayor = self.mayor()
        if not mayor or not mayor["alive"]:
            return
        config = self.registry.governance
        situation = self.governance_context()
        severe = (
            situation["food"] < int(config.get("severe_food_threshold", 6))
            or situation["hungry"] >= int(config.get("severe_hungry_count", 3))
            or len(self.open_requests("mayor")) >= int(config.get("max_open_labor_requests", 2))
        )
        if not severe:
            return
        request = next(
            (r for r in self.open_requests("mayor") if r["kind"] == "labor"), None
        )
        if not request:
            return
        agent_id = self.recruit_temporary_worker(
            request["profession"], f"响应{request['reason']}"
        )
        if agent_id:
            self.db.execute(
                "UPDATE profession_requests SET status='fulfilled',resolved_tick=? WHERE id=?",
                (self.tick(), request["id"]),
            )

    def log(self, who: str, action: str, detail: str = "") -> None:
        self.db.execute(
            "INSERT INTO event_log(tick,who,action,detail) VALUES(?,?,?,?)",
            (self.tick(), who, action, detail),
        )

    def qty(self, item: str) -> int:
        return int(self.db.scalar("SELECT qty FROM warehouse WHERE item=?", (item,)) or 0)

    def total_item(self, item: str) -> int:
        return int((
            self.db.scalar("SELECT COALESCE(SUM(qty),0) FROM warehouse WHERE item=?", (item,))
            or 0
        ) + (
            self.db.scalar("SELECT COALESCE(SUM(qty),0) FROM household_storage WHERE item=?", (item,))
            or 0
        ) + (
            self.db.scalar("SELECT COALESCE(SUM(qty),0) FROM inventory WHERE item=?", (item,))
            or 0
        ))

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

    # ---------- 个人经济 ----------
    def agent_gold(self, agent_id: int) -> float:
        return float(self.db.scalar("SELECT gold FROM agents WHERE id=?", (agent_id,)) or 0)

    def adjust_agent_gold(self, agent_id: int, delta: float) -> None:
        self.db.execute(
            "UPDATE agents SET gold=MAX(0, gold+?) WHERE id=?", (round(float(delta), 2), agent_id)
        )

    def inv_qty(self, agent_id: int, item: str) -> int:
        return int(self.db.scalar(
            "SELECT qty FROM inventory WHERE agent_id=? AND item=?", (agent_id, item)
        ) or 0)

    def inv_add(self, agent_id: int, item: str, qty: int) -> None:
        if not qty:
            return
        self.db.execute(
            "INSERT INTO inventory(agent_id,item,qty) VALUES(?,?,?) "
            "ON CONFLICT(agent_id,item) DO UPDATE SET qty=qty+excluded.qty",
            (agent_id, item, qty),
        )

    def inv_take(self, agent_id: int, item: str, qty: int) -> bool:
        if self.inv_qty(agent_id, item) < qty:
            return False
        self.inv_add(agent_id, item, -qty)
        return True

    def inventory(self, agent_id: int) -> Dict[str, int]:
        return {
            row["item"]: row["qty"]
            for row in self.db.query(
                "SELECT item,qty FROM inventory WHERE agent_id=? AND qty>0 ORDER BY item",
                (agent_id,),
            )
        }

    def house_of(self, agent: Any) -> Optional[int]:
        if agent is None:
            return None
        value = agent["house_id"] if "house_id" in agent.keys() else None
        return int(value) if value is not None else None

    def household_qty(self, house_id: Optional[int], item: str) -> int:
        if house_id is None:
            return 0
        return int(self.db.scalar(
            "SELECT qty FROM household_storage WHERE house_id=? AND item=?", (house_id, item)
        ) or 0)

    def household_add(self, house_id: Optional[int], item: str, qty: int) -> None:
        if house_id is None or not qty:
            return
        self.db.execute(
            "INSERT INTO household_storage(house_id,item,qty) VALUES(?,?,?) "
            "ON CONFLICT(house_id,item) DO UPDATE SET qty=qty+excluded.qty",
            (house_id, item, qty),
        )

    def household_take(self, house_id: Optional[int], item: str, qty: int) -> bool:
        if self.household_qty(house_id, item) < qty:
            return False
        self.household_add(house_id, item, -qty)
        return True

    def other_household_qty(self, own_house_id: Optional[int], item: str) -> int:
        return int(self.db.scalar(
            "SELECT COALESCE(SUM(qty),0) FROM household_storage "
            "WHERE item=? AND qty>0 AND house_id IS NOT ?", (item, own_house_id)
        ) or 0)

    def other_bag_qty(self, owner_id: int, item: str) -> int:
        return int(self.db.scalar(
            "SELECT COALESCE(SUM(qty),0) FROM inventory "
            "WHERE item=? AND qty>0 AND agent_id IS NOT ?", (item, owner_id)
        ) or 0)

    def has(self, agent: Any, item: str, qty: int = 1) -> bool:
        """可用物品 = 个人 + 自家 + 公共仓库 + 其他家庭 + 其他居民（生存互助）。"""
        agent_id = int(agent["id"])
        need = max(0, int(qty))
        if self.inv_qty(agent_id, item) >= need:
            return True
        remaining = need - self.inv_qty(agent_id, item)
        house_id = self.house_of(agent)
        if self.household_qty(house_id, item) >= remaining:
            return True
        remaining -= self.household_qty(house_id, item)
        if self.qty(item) >= remaining:
            return True
        remaining -= self.qty(item)
        remaining -= self.other_household_qty(house_id, item)
        return self.other_bag_qty(agent_id, item) >= remaining

    def take_for(self, agent: Any, item: str, qty: int = 1) -> bool:
        """按个人 → 自家 → 公共仓库 → 其他家庭 → 其他背包互助的顺序消耗。"""
        agent_id = int(agent["id"])
        need = max(0, int(qty))
        if need == 0:
            return True
        from_bag = min(need, self.inv_qty(agent_id, item))
        if from_bag:
            self.inv_add(agent_id, item, -from_bag)
        need -= from_bag
        house_id = self.house_of(agent)
        from_home = min(need, self.household_qty(house_id, item))
        if from_home:
            self.household_add(house_id, item, -from_home)
        need -= from_home
        if need:
            from_public = min(need, self.qty(item))
            if from_public:
                self.add(item, -from_public)
                need -= from_public
        if need:
            for row in self.db.query(
                "SELECT house_id,qty FROM household_storage "
                "WHERE item=? AND qty>0 AND house_id IS NOT ? ORDER BY qty DESC",
                (item, house_id),
            ):
                amount = min(need, row["qty"])
                self.household_add(row["house_id"], item, -amount)
                need -= amount
                if need <= 0:
                    break
        if need:
            for row in self.db.query(
                "SELECT agent_id,qty FROM inventory "
                "WHERE item=? AND qty>0 AND agent_id IS NOT ? ORDER BY qty DESC",
                (item, agent_id),
            ):
                amount = min(need, row["qty"])
                self.inv_add(row["agent_id"], item, -amount)
                need -= amount
                if need <= 0:
                    break
        return need <= 0

    def consume_for(self, agent: Any, requirements: Dict[str, int]) -> bool:
        if any(not self.has(agent, item, qty) for item, qty in requirements.items()):
            return False
        for item, qty in requirements.items():
            self.take_for(agent, item, qty)
        return True

    def produce(self, agent: Any, item: str, qty: int) -> int:
        """劳动产出分成三份：个人背包、家庭储备、公共仓库。"""
        if qty <= 0:
            return 0
        share = max(1, int(self.registry.rules.get("personal_share", 3)))
        personal = min(qty, max(1, qty // share) if qty >= 2 else 0)
        if personal:
            self.inv_add(int(agent["id"]), item, personal)
        remainder = qty - personal
        home_share = max(1, remainder // 10) if remainder >= 5 else 0
        if home_share:
            self.household_add(self.house_of(agent), item, home_share)
            remainder -= home_share
        if remainder:
            self.add(item, remainder)
        self.fulfill_requests(item, qty)
        return personal

    def agent_food(self, agent: Any, preferred: Optional[str] = None) -> Optional[str]:
        """优先吃自己的、家里的，最后才动用公共仓库。"""
        agent_id = int(agent["id"])
        house_id = self.house_of(agent)
        sources = (
            [(item, self.inv_qty(agent_id, item)) for item in self.inventory(agent_id)],
            [(row["item"], self.household_qty(house_id, row["item"]))
             for row in self.db.query(
                 "SELECT item FROM household_storage WHERE house_id=? AND qty>0", (house_id,)
             )] if house_id is not None else [],
            [(row["item"], self.qty(row["item"])) for row in self.db.query(
                "SELECT item FROM warehouse WHERE qty>0"
            )],
            [(row["item"], row["qty"]) for row in self.db.query(
                "SELECT item,qty FROM household_storage "
                "WHERE qty>0 AND house_id IS NOT ? ORDER BY qty DESC", (house_id,)
            )],
            [(row["item"], row["qty"]) for row in self.db.query(
                "SELECT item,qty FROM inventory "
                "WHERE qty>0 AND agent_id IS NOT ? ORDER BY qty DESC", (agent_id,)
            )],
        )
        for stock in sources:
            options = [
                (qty, item) for item, qty in stock
                if qty > 0 and self.category(item) == "food"
            ]
            if not options:
                continue
            if preferred:
                match = next((item for _, item in options if item == preferred), None)
                if match:
                    return match
            return max(options)[1]
        return None

    def element_available_for(self, agent: Any, element: Optional[str]) -> bool:
        if not element:
            return True
        return any(
            self.has(agent, name)
            for name, definition in self.registry.items.items()
            if definition.element == element
        )

    # ---------- 住宅 ----------
    def house_location(self, house_id: Optional[int]) -> Dict[str, Any]:
        row = self.db.one("SELECT * FROM houses WHERE id=?", (house_id,)) if house_id else None
        if not row:
            return self.location("residence")
        return {
            "key": f"house{row['id']}", "x": row["x"], "y": row["y"],
            "label": row["label"], "color": row["color"],
            "desc": f"{row['label']}，住户在此休息，家庭物品存放在这里。",
        }

    def assign_house(self, agent_id: int, house_id: Optional[int] = None) -> int:
        agent = self.db.one("SELECT * FROM agents WHERE id=?", (agent_id,))
        if not agent:
            return 0
        if house_id is None and agent["spouse_id"]:
            spouse = self.db.one("SELECT house_id FROM agents WHERE id=?", (agent["spouse_id"],))
            house_id = spouse["house_id"] if spouse else None
        if house_id is None:
            row = self.db.one("SELECT id FROM houses WHERE household_id IS NULL ORDER BY id LIMIT 1")
            if row:
                house_id = row["id"]
            else:
                row = self.db.one("SELECT id FROM houses ORDER BY id LIMIT 1")
                house_id = row["id"] if row else 0
        if house_id:
            row = self.db.one("SELECT household_id FROM houses WHERE id=?", (house_id,))
            if row and row["household_id"] is None:
                self.db.execute("UPDATE houses SET household_id=? WHERE id=?",
                                (agent_id, house_id))
                self.household_add(
                    house_id, "food",
                    int(self.registry.rules.get("initial_household_food", 12)),
                )
        self.db.execute("UPDATE agents SET house_id=? WHERE id=?", (house_id, agent_id))
        return int(house_id)

    def household_members(self, house_id: Optional[int]) -> List[Dict[str, Any]]:
        if house_id is None:
            return []
        return [
            dict(row) for row in self.db.query(
                "SELECT id,name,profession,task FROM agents WHERE house_id=? AND alive=1 ORDER BY id",
                (house_id,),
            )
        ]

    # ---------- 长期记忆与关系 ----------
    def relation(self, owner_id: int, target_id: int) -> Dict[str, Any]:
        row = self.db.one(
            "SELECT affinity,trust,interactions,last_tick FROM agent_relations "
            "WHERE owner_id=? AND target_id=?", (owner_id, target_id),
        )
        return dict(row) if row else {
            "affinity": 0.0, "trust": 0.0, "interactions": 0, "last_tick": 0,
        }

    def adjust_relation(self, owner_id: int, target_id: int,
                        affinity: float = 0, trust: float = 0) -> None:
        if owner_id == target_id:
            return
        self.db.execute(
            "INSERT INTO agent_relations(owner_id,target_id,affinity,trust,interactions,last_tick) "
            "VALUES(?,?,?,?,1,?) "
            "ON CONFLICT(owner_id,target_id) DO UPDATE SET "
            "affinity=MAX(-100,MIN(100,affinity+excluded.affinity)), "
            "trust=MAX(-100,MIN(100,trust+excluded.trust)), "
            "interactions=interactions+1, last_tick=excluded.last_tick",
            (owner_id, target_id, round(float(affinity), 2), round(float(trust), 2), self.tick()),
        )

    def relations_for(self, agent_id: int, limit: int = 8) -> List[Dict[str, Any]]:
        return [
            dict(row) for row in self.db.query(
                "SELECT r.target_id AS id, a.name, r.affinity, r.trust, r.interactions, r.last_tick "
                "FROM agent_relations r LEFT JOIN agents a ON a.id=r.target_id "
                "WHERE r.owner_id=? ORDER BY ABS(r.affinity) DESC, r.last_tick DESC LIMIT ?",
                (agent_id, limit),
            )
        ]

    def familiarity(self, agent_id: int, place: str) -> float:
        return float(self.db.scalar(
            "SELECT familiarity FROM place_familiarity WHERE agent_id=? AND place=?",
            (agent_id, place),
        ) or 0)

    def visit_place(self, agent_id: int, place: str) -> None:
        self.db.execute(
            "INSERT INTO place_familiarity(agent_id,place,familiarity,visits,last_tick) "
            "VALUES(?,?,1,1,?) "
            "ON CONFLICT(agent_id,place) DO UPDATE SET "
            "familiarity=MIN(100,familiarity+0.5), visits=visits+1, last_tick=excluded.last_tick",
            (agent_id, place, self.tick()),
        )

    def familiar_places(self, agent_id: int, limit: int = 6) -> List[Dict[str, Any]]:
        return [
            dict(row) for row in self.db.query(
                "SELECT place,familiarity,visits,last_tick FROM place_familiarity "
                "WHERE agent_id=? ORDER BY familiarity DESC, visits DESC LIMIT ?",
                (agent_id, limit),
            )
        ]

    def remember(self, agent_id: int, kind: str, subject: str,
                 content: str, importance: float = 1) -> None:
        self.db.execute(
            "INSERT INTO agent_memories(agent_id,tick,kind,subject,content,importance) "
            "VALUES(?,?,?,?,?,?)",
            (agent_id, self.tick(), kind, subject, str(content)[:500], round(float(importance), 2)),
        )

    def relevant_memories(self, agent_id: int, limit: int = 6,
                          subjects: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        rows = [
            dict(row) for row in self.db.query(
                "SELECT tick,kind,subject,content,importance FROM agent_memories "
                "WHERE agent_id=? ORDER BY tick DESC LIMIT 80", (agent_id,)
            )
        ]
        keys = {str(key) for key in (subjects or []) if key}
        rows.sort(key=lambda row: (
            (1 if row["subject"] in keys else 0),
            float(row["importance"]),
            row["tick"],
        ), reverse=True)
        return rows[:limit]

    def trait(self, agent_id: int, name: str) -> float:
        return float(self.db.scalar(
            "SELECT value FROM agent_traits WHERE agent_id=? AND trait=?", (agent_id, name)
        ) or 0)

    def traits(self, agent_id: int) -> Dict[str, float]:
        return {
            row["trait"]: round(float(row["value"]), 3)
            for row in self.db.query(
                "SELECT trait,value FROM agent_traits WHERE agent_id=? ORDER BY trait", (agent_id,)
            )
        }

    def adjust_trait(self, agent_id: int, name: str, delta: float) -> None:
        self.db.execute(
            "INSERT INTO agent_traits(agent_id,trait,value) VALUES(?,?,?) "
            "ON CONFLICT(agent_id,trait) DO UPDATE SET "
            "value=MAX(-1,MIN(1,value+excluded.value))",
            (agent_id, name, round(float(delta), 4)),
        )

    # ---------- 市场 ----------
    def gold(self) -> float:
        return float(self.world_value("gold") or 0)

    def adjust_gold(self, delta: float) -> None:
        self.set_world_value("gold", str(self.gold() + delta))

    def collect_taxes(self) -> float:
        rate = float(self.registry.governance.get("tax_rate", 0.08))
        total = 0.0
        for row in self.db.query("SELECT id,gold FROM agents WHERE alive=1 AND gold>0"):
            tax = round(float(row["gold"]) * rate, 2)
            if tax < 1:
                continue
            self.adjust_agent_gold(row["id"], -tax)
            self.adjust_gold(tax)
            total += tax
        if total >= 1:
            self.log("镇务", "税收", f"按 {rate:.0%} 税率归集公共财政 {total:.0f} 金")
        return total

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

    def set_all_souls(self, name: str) -> int:
        return self.mind.set_all_souls(name)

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
