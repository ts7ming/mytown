"""心智系统：把感知、可选操作、灵魂决策与行动执行串起来。"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from ..cognition import ActionDef, Decision, Perception, build_soul, soul_names
from ..souls import RuleSoul  # noqa: F401  导入即注册默认灵魂
from . import behaviors
from .core import System


class MindSystem(System):
    def __init__(self, world: Any):
        super().__init__(world)
        self.souls: Dict[int, Any] = {}
        self._manual_souls: set[int] = set()
        self.last_decisions: Dict[int, Dict[str, Any]] = {}
        self.last_perceptions: Dict[int, Dict[str, Any]] = {}

    @property
    def config(self) -> Dict[str, Any]:
        return self.world.registry.mind

    @property
    def default_soul(self) -> str:
        return str(self.config.get("default_soul", "rule"))

    @property
    def memory_size(self) -> int:
        return int(self.config.get("memory_size", 20))

    @property
    def nearby_radius(self) -> int:
        return int(self.config.get("nearby_radius", 8))

    @property
    def thought_limit(self) -> int:
        return int(self.config.get("thought_limit", 10))

    def reset(self) -> None:
        self.souls.clear()
        self._manual_souls.clear()
        self.last_decisions.clear()
        self.last_perceptions.clear()

    def _soul_options(self, name: str, agent_id: int) -> Dict[str, Any]:
        return {
            "agent_id": agent_id,
            "memory_size": self.memory_size,
            "config": dict(self.config.get(name, {})),
        }

    def soul_for(self, agent: Any) -> Any:
        agent_id = int(agent["id"])
        if agent_id not in self.souls:
            overrides = self.config.get("agent_souls", {})
            name = str(overrides.get(str(agent_id), self.default_soul))
            self.souls[agent_id] = build_soul(name, **self._soul_options(name, agent_id))
        return self.souls[agent_id]

    def set_soul(self, agent_id: int, name: str) -> str:
        agent_id = int(agent_id)
        soul = build_soul(name, **self._soul_options(name, agent_id))
        self.souls[agent_id] = soul
        self._manual_souls.add(agent_id)
        return soul.name

    def set_model(self, model: str) -> int:
        count = 0
        for soul in self.souls.values():
            if getattr(soul, "name", "") == "ollama" and hasattr(soul, "set_model"):
                soul.set_model(model)
                count += 1
        ollama_config = self.config.setdefault("ollama", {})
        ollama_config["model"] = str(model)
        return count

    def _nearest_location(self, x: int, y: int) -> Dict[str, Any]:
        best = None
        best_distance = 10 ** 9
        for loc in self.world.registry.locations.values():
            distance = abs(loc.x - x) + abs(loc.y - y)
            if distance < best_distance:
                best, best_distance = loc, distance
        if not best:
            return {"key": "home", "label": "镇中心", "x": x, "y": y, "distance": 0, "desc": ""}
        return {
            "key": best.name, "label": best.label, "x": best.x, "y": best.y,
            "distance": best_distance, "desc": best.desc,
        }

    def _relationships(self, agent: Any) -> Dict[str, Any]:
        db = self.world.db
        spouse = db.one("SELECT name FROM agents WHERE id=?", (agent["spouse_id"],)) if agent["spouse_id"] else None
        parent = db.one("SELECT name FROM agents WHERE id=?", (agent["parent_id"],)) if agent["parent_id"] else None
        children = [
            row["name"] for row in db.query(
                "SELECT name FROM agents WHERE parent_id=? ORDER BY id", (agent["id"],)
            )
        ]
        return {
            "spouse": spouse["name"] if spouse else None,
            "parent": parent["name"] if parent else None,
            "children": children,
        }

    def _nearby_agents(self, agent: Any) -> List[Dict[str, Any]]:
        rows = self.world.db.query(
            "SELECT id,name,profession,gender,spouse_id,parent_id,mood,hunger,x,y "
            "FROM agents WHERE alive=1 AND id!=? ORDER BY id",
            (agent["id"],),
        )
        result = []
        for row in rows:
            distance = abs(row["x"] - agent["x"]) + abs(row["y"] - agent["y"])
            if distance > self.nearby_radius:
                continue
            if row["id"] == agent["spouse_id"]:
                relation = "配偶"
            elif row["id"] == agent["parent_id"]:
                relation = "长辈"
            elif row["parent_id"] == agent["id"]:
                relation = "晚辈"
            else:
                relation = "邻居"
            result.append({
                "id": row["id"], "name": row["name"], "profession": row["profession"],
                "gender": row["gender"], "relation": relation,
                "mood": round(float(row["mood"]), 2), "hunger": round(float(row["hunger"]), 2),
                "x": row["x"], "y": row["y"], "distance": distance,
            })
        return result

    def available_actions(self, agent: Any, context: Dict[str, Any]) -> List[ActionDef]:
        registry = self.world.registry
        rules = registry.rules
        actions: List[ActionDef] = []

        if context.get("food"):
            actions.append(ActionDef(
                "eat", "进食", "need", description=f"食用{self.world.label(context['food'])}，缓解饥饿。"
            ))
        actions.append(ActionDef("move", "移动", "move", description="前往镇上的某个场所。"))

        if context.get("resting"):
            actions.append(ActionDef(
                "rest", "休息", "rest", behavior="rest", location=rules.get("rest_location", "residence"),
                description="回到居民区休息，并按爱好恢复心情。",
            ))

        definition = registry.professions.get(agent["profession"])
        if definition and definition.behavior:
            actions.append(ActionDef(
                "work", definition.label + "工作", "work", behavior=definition.behavior,
                location=definition.work_location, description="履行职业职责。"
            ))

        hobby = registry.hobbies.get(agent["hobby"])
        if hobby:
            actions.append(ActionDef(
                "hobby", hobby.label, "hobby", behavior="hobby", location=hobby.location,
                requires=hobby.requires, consumes=hobby.consumes, description=hobby.desc,
            ))

        actions.append(ActionDef("idle", "闲适", "idle", description="暂时不做任何事。"))
        return actions

    def perceive(self, agent: Any, context: Dict[str, Any]) -> Perception:
        world = self.world
        registry = world.registry
        tick = world.tick()
        weather = world.world_value("weather") or "-"
        season = world.world_value("season") or "-"
        actions = self.available_actions(agent, context)
        soul = self.soul_for(agent)

        self_state = {
            key: agent[key] for key in (
                "id", "name", "profession", "gender", "age", "hunger", "mood",
                "education", "skill", "personality", "hobby", "preference",
                "task", "alive", "x", "y", "target_x", "target_y", "travel_ticks",
            ) if key in agent.keys()
        }
        self_state["profession_label"] = registry.professions[agent["profession"]].label \
            if agent["profession"] in registry.professions else agent["profession"]

        nearby_locations = []
        for loc in registry.locations.values():
            distance = abs(loc.x - agent["x"]) + abs(loc.y - agent["y"])
            nearby_locations.append({
                "key": loc.name, "label": loc.label, "x": loc.x, "y": loc.y,
                "distance": distance, "desc": loc.desc,
            })
        nearby_locations.sort(key=lambda item: item["distance"])

        target = None
        if agent["target_x"] is not None and agent["target_y"] is not None:
            target = self._nearest_location(agent["target_x"], agent["target_y"])["key"]

        definition = registry.professions.get(agent["profession"])
        hobby = registry.hobbies.get(agent["hobby"])
        warehouse = [
            {"item": row["item"], "label": world.label(row["item"]), "qty": row["qty"]}
            for row in world.db.query("SELECT item,qty FROM warehouse ORDER BY qty DESC LIMIT 16")
        ]
        prices = [
            {"item": row["item"], "price": round(float(row["current_price"]), 2)}
            for row in world.db.query(
                "SELECT item,current_price FROM market_prices ORDER BY item LIMIT 16"
            )
        ]

        environment = {
            "tick": tick, "season": season, "weather": weather,
            "eat_threshold": float(registry.rules.get("eat_threshold", 25)),
            "food": context.get("food"), "arrived": context.get("arrived", True),
            "resting": context.get("resting", False),
            "rest_location": registry.rules.get("rest_location", "residence"),
            "work_location": definition.work_location if definition else None,
            "hobby_location": hobby.location if hobby else None,
            "travel_target": target,
            "season_effects": registry.climate.get("season_effects", {}).get(season, {}),
            "weather_effects": registry.climate.get("weather_effects", {}).get(weather, {}),
            "warehouse": warehouse, "prices": prices,
        }

        return Perception(
            tick=tick, season=season, weather=weather,
            self_state=self_state,
            location=self._nearest_location(agent["x"], agent["y"]),
            nearby_locations=nearby_locations[:6],
            nearby_agents=self._nearby_agents(agent),
            relationships=self._relationships(agent),
            environment=environment,
            available_actions=[action.as_dict() for action in actions],
            memory=list(soul.memory),
        )

    def _record_thought(self, agent: Any, decision: Decision) -> None:
        metadata = decision.metadata or {}
        self.world.db.execute(
            "INSERT INTO agent_thoughts"
            "(tick,agent_id,action,target,reason,thinking,confidence,model) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                self.world.tick(), int(agent["id"]), decision.action, decision.target,
                decision.reason[:500], str(metadata.get("thinking", ""))[:8000],
                float(decision.confidence), str(metadata.get("model", "")),
            ),
        )

    def decide(self, agent: Any, context: Dict[str, Any]) -> Decision:
        perception = self.perceive(agent, context)
        soul = self.soul_for(agent)
        soul.observe(perception)
        decision = soul.decide(perception)
        soul.remember(perception, decision)
        self._record_thought(agent, decision)
        self.last_perceptions[int(agent["id"])] = perception.as_dict()
        self.last_decisions[int(agent["id"])] = decision.as_dict()
        return decision

    def _behavior(self, name: str, agent: Any, fallback: str) -> str:
        handler = behaviors.get(name)
        return handler(self.world, agent) if handler else fallback

    def execute(self, agent: Any, decision: Decision,
                context: Dict[str, Any]) -> Tuple[str, float]:
        hunger = float(context.get("hunger", agent["hunger"]))
        world = self.world

        if decision.action == "eat":
            food = context.get("food")
            if food and world.take(food, 1):
                hunger = max(0.0, hunger - world.food_nutrition(food))
                world.log(agent["name"], "进食", f"{world.label(food)} -1（偏好）")
                return "进食", hunger
            return "寻找食物", hunger

        if decision.action == "move":
            if not context.get("arrived", True):
                return "移动中", hunger
            key = decision.target or "home"
            loc = world.location(key)
            if world.at(agent, loc):
                return f"停留在{loc['label']}", hunger
            world.start_travel("agents", agent, loc)
            return f"前往{loc['label']}", hunger

        if decision.action == "rest":
            return self._behavior("rest", agent, "前往居民区"), hunger

        if decision.action == "hobby":
            return self._behavior("hobby", agent, "前往休闲"), hunger

        if decision.action == "work":
            definition = world.registry.professions.get(agent["profession"])
            handler = behaviors.get(definition.behavior) if definition else None
            task = handler(world, agent) if handler else "无职业"
            decay = float(world.registry.rules.get("mood_decay_per_work", 1))
            world.db.execute(
                "UPDATE agents SET mood=MAX(0, mood - ?) WHERE id=?",
                (decay, agent["id"]),
            )
            return task, hunger

        return "闲适", hunger

    def mind_for(self, agent_id: int) -> Dict[str, Any]:
        agent_id = int(agent_id)
        soul = self.souls.get(agent_id)
        thoughts = [
            dict(row) for row in self.world.db.query(
                "SELECT id,tick,action,target,reason,thinking,confidence,model "
                "FROM agent_thoughts WHERE agent_id=? ORDER BY id DESC LIMIT ?",
                (agent_id, self.thought_limit),
            )
        ]
        return {
            "soul": soul.name if soul else self.default_soul,
            "model": soul.config.get("model") if soul and soul.name == "ollama" else None,
            "decision": self.last_decisions.get(agent_id),
            "actions": [
                action["key"]
                for action in self.last_perceptions.get(agent_id, {}).get("available_actions", [])
            ],
            "memory": list(soul.memory) if soul else [],
            "thoughts": thoughts,
        }
