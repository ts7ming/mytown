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

    @property
    def prompt_max_chars(self) -> int:
        return max(800, int(self.config.get("prompt_max_chars", 4000)))

    @property
    def memory_max_items(self) -> int:
        return max(1, int(self.config.get("memory_max_items", 8)))

    @property
    def conversation_max_items(self) -> int:
        return max(1, int(self.config.get("conversation_max_items", 8)))

    def reset(self) -> None:
        self.souls.clear()
        self._manual_souls.clear()
        self.last_decisions.clear()
        self.last_perceptions.clear()

    def _soul_options(self, name: str, agent_id: int) -> Dict[str, Any]:
        options = {
            "agent_id": agent_id,
            "memory_size": self.memory_size,
            "config": dict(self.config.get(name, {})),
        }
        if name == "ollama":
            options["config"]["prompt_max_chars"] = self.prompt_max_chars
            options["config"]["memory_max_items"] = self.memory_max_items
            options["config"]["marriage_cooldown_ticks"] = int(
                self.config.get("marriage_cooldown_ticks", 20)
            )
        return options

    def soul_name_for(self, agent: Any) -> str:
        agent_id = int(agent["id"])
        if "is_user" in agent.keys() and agent["is_user"]:
            return "user"
        if "behavior_mode" in agent.keys() and agent["behavior_mode"]:
            return str(agent["behavior_mode"])
        overrides = self.config.get("agent_souls", {})
        if str(agent_id) in overrides:
            return str(overrides[str(agent_id)])
        if self.config.get("mayor_soul_enabled", True) and self.world.is_mayor(agent):
            return str(self.config.get("mayor_soul", "ollama"))
        return self.default_soul

    def refresh_mayor_souls(self) -> None:
        """镇长更替后切换对应灵魂，保留已有记忆。"""
        for agent in self.world.db.query("SELECT * FROM agents"):
            agent_id = int(agent["id"])
            current = self.souls.get(agent_id)
            if current is None:
                continue
            name = self.soul_name_for(agent)
            if current.name == name:
                continue
            soul = build_soul(name, **self._soul_options(name, agent_id))
            if soul.memory_size:
                soul.memory = list(current.memory)[-soul.memory_size:]
            self.souls[agent_id] = soul

    def soul_for(self, agent: Any) -> Any:
        agent_id = int(agent["id"])
        if agent_id not in self.souls:
            name = self.soul_name_for(agent)
            self.souls[agent_id] = build_soul(name, **self._soul_options(name, agent_id))
        return self.souls[agent_id]

    def apply_mode(self, agent_id: int, name: str) -> None:
        """重建指定居民的灵魂实例，保留已有记忆。"""
        old = self.souls.get(agent_id)
        soul = build_soul(name, **self._soul_options(name, agent_id))
        if old is not None:
            soul.memory = list(old.memory)[-soul.memory_size:] if soul.memory_size else []
        self.souls[agent_id] = soul

    def set_soul(self, agent_id: int, name: str) -> str:
        agent_id = int(agent_id)
        self.world.set_agent_mode(agent_id, name)
        self._manual_souls.add(agent_id)
        return name

    def set_all_souls(self, name: str) -> int:
        """批量切换所有居民灵魂，并清除个人覆盖。"""
        build_soul(name, **self._soul_options(name, 0))
        self.config["default_soul"] = name
        self.config["agent_souls"] = {}
        self.config["mayor_soul"] = name
        self.config["mayor_soul_enabled"] = name == "ollama"
        self.world.db.execute(
            "UPDATE agents SET behavior_mode=? WHERE is_user=0", (name,)
        )
        count = 0
        for agent_id, old in list(self.souls.items()):
            soul = build_soul(name, **self._soul_options(name, agent_id))
            if old is not None:
                soul.memory = list(old.memory)[-soul.memory_size:] if soul.memory_size else []
            self.souls[agent_id] = soul
            count += 1
        self._manual_souls.clear()
        return count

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
        nearby = self._nearby_agents(agent)
        actions: List[ActionDef] = []

        if context.get("food"):
            own = context.get("own_food") == context.get("food")
            source = (
                "自己的背包" if own else
                "自家储备" if context.get("house_food") == context.get("food") else
                "其他家庭互助" if context.get("shared_food") == context.get("food") else
                "公共仓库"
            )
            actions.append(ActionDef(
                "eat", "进食", "need",
                description=f"食用{self.world.label(context['food'])}，缓解饥饿。",
                effects=f"消耗1份{self.world.label(context['food'])}（来源：{source}），饥饿-{round(self.world.food_nutrition(context['food']))}，心情不变。",
            ))
        actions.append(ActionDef(
            "move", "移动", "move", description="前往镇上的某个场所。",
            effects="消耗若干 tick 行走，不改变物品与金币。",
        ))

        project = self.world.project_for(agent)
        if project:
            site = next(
                (s for s in self.world.registry.science.get("expansion_sites", [])
                 if s["key"] == project["site_key"]), None
            )
            actions.append(ActionDef(
                "build", "开荒建设", "build", behavior="build",
                location=site["key"] if site else "home",
                description=f"继续建设{project['label']}。",
                effects=(f"前往工地，进度 +1（{project['progress']}/{project['required']}），"
                         "完工后新增场所与道路。"),
            ))

        if self.world.is_mayor(agent):
            actions.append(ActionDef(
                "govern", "发布镇务", "govern", behavior="govern", location="home",
                description="根据人口、粮食与死亡情况发布全镇指令。",
                effects=("更新全镇指令（救灾减亡/保障粮食/鼓励生育/发展人口），"
                         "影响其他居民的劳动优先级、进食警戒与婚育门槛。"),
            ))

        home = self.world.house_location(self.world.house_of(agent))

        definition = registry.professions.get(agent["profession"])
        if definition and definition.behavior:
            actions.append(ActionDef(
                "work", definition.label + "工作", "work", behavior=definition.behavior,
                location=definition.work_location, description="履行职业职责。",
                effects=(f"前往{self.world.location(definition.work_location)['label'] if definition.work_location else '工作点'}，"
                         "消耗原料与体力，产出归个人与公共仓库，商人用个人金币交易，心情小幅下降。"),
            ))

        hobby = registry.hobbies.get(agent["hobby"])
        if hobby:
            cost = f"消耗1份{self.world.label(hobby.consumes)}，" if hobby.consumes else ""
            actions.append(ActionDef(
                "hobby", hobby.label, "hobby", behavior="hobby", location=hobby.location,
                requires=hobby.requires, consumes=hobby.consumes, description=hobby.desc,
                effects=f"前往{self.world.location(hobby.location)['label']}，{cost}心情+{rules.get('mood_gain_per_hobby', 8)}。",
            ))

        if nearby and self.world.social_ready(agent, "talk"):
            actions.append(ActionDef(
                "talk", "交谈", "talk", behavior="talk",
                description="与附近居民聊天，交流近况与心情。",
                effects="对话内容进入双方记忆，提升好感，冷却若干 tick。",
            ))
            actions.append(ActionDef(
                "gift", "赠礼", "gift", behavior="gift",
                description="把背包里的物品送给附近居民。",
                effects="消耗 1 份物品，明显提升对方好感与信任。",
            ))
            actions.append(ActionDef(
                "meet", "邀约", "meet", behavior="meet",
                description="约附近居民在指定时间到公共场所碰面。",
                effects="预约到将来某个 tick，双方到点自动前往约定地点。",
            ))
        actions.append(ActionDef(
            "idle", "闲适", "idle", description="暂时不做任何事。",
            effects="不消耗资源，饥饿随时间继续增长。",
        ))
        return actions

    def perceive(self, agent: Any, context: Dict[str, Any]) -> Perception:
        world = self.world
        registry = world.registry
        tick = world.tick()
        weather = world.world_value("weather") or "-"
        season = world.world_value("season") or "-"
        agent_id = int(agent["id"])
        soul = self.soul_for(agent)
        home = world.house_location(world.house_of(agent))
        location = self._nearest_location(agent["x"], agent["y"])
        nearby = self._nearby_agents(agent)
        relationships = self._relationships(agent)
        game_time = world.game_time()["label"]
        conversations = world.chat_for(agent_id, self.conversation_max_items)
        appointments = [
            dict(row) for row in world.db.query(
                "SELECT id,proposer_id,invitee_id,tick_due,place_key,label,status "
                "FROM appointments WHERE (proposer_id=? OR invitee_id=?) "
                "AND status IN ('pending','accepted') ORDER BY tick_due LIMIT 5",
                (agent_id, agent_id),
            )
        ]
        available_targets = [
            {
                "id": other["id"], "name": other["name"],
                "relation": other["relation"], "distance": other["distance"],
                "is_user": bool(world.db.scalar(
                    "SELECT is_user FROM agents WHERE id=?", (other["id"],)
                )),
            }
            for other in nearby
        ]
        plan = world.plan_step(agent_id) if agent["behavior_mode"] == "plan" else None

        world.visit_place(agent_id, location["key"])
        for other in nearby:
            if other["distance"] <= 3:
                world.adjust_relation(agent_id, other["id"], 0.2, 0.1)
        if context.get("task") and context["task"] not in (
            "闲适", "移动中", "寻找食物", "观望", "前往住所"
        ):
            world.adjust_trait(agent_id, "勤勉", 0.01)

        self_state = {
            key: agent[key] for key in (
                "id", "name", "profession", "gender", "age", "hunger", "mood", "gold",
                "education", "skill", "personality", "hobby", "preference", "house_id",
                "task", "alive", "x", "y", "target_x", "target_y", "travel_ticks",
            ) if key in agent.keys()
        }
        self_state["profession_label"] = registry.professions[agent["profession"]].label \
            if agent["profession"] in registry.professions else agent["profession"]
        self_state["inventory"] = world.inventory(agent_id)
        self_state["traits"] = world.traits(agent_id)
        self_state["house_label"] = home["label"]

        nearby_locations = []
        for loc in registry.locations.values():
            distance = abs(loc.x - agent["x"]) + abs(loc.y - agent["y"])
            nearby_locations.append({
                "key": loc.name, "label": loc.label, "x": loc.x, "y": loc.y,
                "distance": distance, "desc": loc.desc,
            })
        nearby_locations.append({
            "key": home["key"], "label": home["label"], "x": home["x"], "y": home["y"],
            "distance": abs(home["x"] - agent["x"]) + abs(home["y"] - agent["y"]),
            "desc": home["desc"],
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
        own_food = next(
            (item for item, qty in self_state["inventory"].items()
             if qty > 0 and world.category(item) == "food"), None
        )
        house_food = next(
            (row["item"] for row in world.db.query(
                "SELECT item FROM household_storage WHERE house_id=? AND qty>0",
                (world.house_of(agent),)
            ) if world.category(row["item"]) == "food"), None
        ) if world.house_of(agent) is not None else None
        affordable_food = next(
            (row["item"] for row in prices
             if world.category(row["item"]) == "food" and row["price"] <= self_state["gold"]),
            None,
        )
        shared_food = next(
            (row["item"] for row in world.db.query(
                "SELECT item FROM household_storage "
                "WHERE qty>0 AND house_id IS NOT ? ORDER BY qty DESC",
                (world.house_of(agent),)
            ) if world.category(row["item"]) == "food"), None
        )

        mayor = world.mayor()
        order = world.governance_order()
        project = world.project_for(agent)
        project_info = dict(project) if project else None
        if project_info:
            site = next(
                (s for s in registry.science.get("expansion_sites", [])
                 if s["key"] == project_info["site_key"]), None
            )
            project_info["x"] = site["x"] if site else None
            project_info["y"] = site["y"] if site else None
        environment = {
            "tick": tick, "game_time": game_time, "season": season, "weather": weather,
            "eat_threshold": float(registry.rules.get("eat_threshold", 25)),
            "mayor_id": world.mayor_id(),
            "mayor_name": mayor["name"] if mayor else "空缺",
            "is_mayor": world.is_mayor(agent),
            "governance_order": order,
            "govern_due": world.governor_due(),
            "project": project_info,
            "food": context.get("food"),
            "own_food": own_food, "house_food": house_food, "shared_food": shared_food,
            "affordable_food": affordable_food,
            "house_label": home["label"],
            "goals": list(registry.rules.get("goals", ["生存", "繁衍"])),
            "arrived": context.get("arrived", True),
            "work_location": definition.work_location if definition else None,
            "hobby_location": hobby.location if hobby else None,
            "travel_target": target,
            "season_effects": registry.climate.get("season_effects", {}).get(season, {}),
            "weather_effects": registry.climate.get("weather_effects", {}).get(weather, {}),
            "warehouse": warehouse, "prices": prices,
            "available_targets": available_targets,
            "conversations": conversations,
            "appointments": appointments,
            "plan": plan,
        }

        actions = self.available_actions(agent, context)
        relation_history = world.relations_for(agent_id, 4)
        for item in relation_history:
            item["name"] = item.get("name") or f"居民{item['id']}"
        memory_subjects = [
            context.get("food"), location["key"], home["key"],
            *[str(row["id"]) for row in nearby],
            *[str(item["id"]) for item in relation_history],
        ]
        persona = (
            f"你是{self_state['name']}，{self_state['age']}岁{self_state['gender']}性，"
            f"职业是{self_state['profession_label']}，性格{self_state['personality']}，"
            f"爱好{registry.hobbies[agent['hobby']].label if agent['hobby'] in registry.hobbies else agent['hobby']}，"
            f"偏好{world.label(agent['preference']) if agent['preference'] else '无'}。"
            f"家庭：配偶{relationships['spouse'] or '无'}，长辈{relationships['parent'] or '无'}，"
            f"子女{len(relationships['children'])}人；住所{home['label']}。"
            f"性格倾向：{'、'.join(f'{k}{v:+.2f}' for k, v in self_state['traits'].items()) or '尚无形成'}。"
        )

        return Perception(
            tick=tick, season=season, weather=weather,
            self_state=self_state,
            location=location,
            nearby_locations=nearby_locations[:6],
            nearby_agents=nearby,
            relationships=relationships,
            environment=environment,
            available_actions=[action.as_dict() for action in actions],
            memory=list(soul.memory),
            persona=persona,
            relation_history=relation_history,
            place_familiarity=world.familiar_places(agent_id, 4),
            memories=world.relevant_memories(agent_id, self.memory_max_items, memory_subjects),
            conversations=conversations,
            appointments=appointments,
            game_time=game_time,
            available_targets=available_targets,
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

    def _record_thought_for(self, agent_id: int, decision: Decision) -> None:
        metadata = decision.metadata or {}
        self.world.db.execute(
            "INSERT INTO agent_thoughts"
            "(tick,agent_id,action,target,reason,thinking,confidence,model) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                self.world.tick(), agent_id, decision.action, decision.target,
                decision.reason[:500], str(metadata.get("thinking", ""))[:8000],
                float(decision.confidence), str(metadata.get("model", "")),
            ),
        )

    def _profile(self, agent: Any, other: Any = None) -> Dict[str, Any]:
        agent_id = int(agent["id"])
        profile = {
            "id": agent_id, "tick": self.world.tick(),
            "role": "镇长" if self.world.is_mayor(agent) else "居民",
            "name": agent["name"], "profession": agent["profession"],
            "gender": agent["gender"], "age": int(agent["age"]),
            "mood": round(float(agent["mood"]), 2),
            "gold": self.world.agent_gold(agent_id),
            "personality": agent["personality"], "skill": int(agent["skill"]),
            "education": int(agent["education"]),
            "house_id": self.world.house_of(agent),
            "traits": self.world.traits(agent_id),
            "marriage_threshold": max(0.05, float(
                self.world.registry.population.get("marriage_score_threshold", 0.55)
            ) - (0.05 if self.world.governance_order().get("priority") in ("growth", "birth") else 0)),
        }
        if other is not None:
            profile["relation"] = self.world.relation(agent_id, int(other["id"]))
        return profile

    def _model_of(self, soul: Any) -> str:
        return str(soul.config.get("model", "")) if getattr(soul, "name", "") == "ollama" else ""

    def marriage_decision(self, agent: Any, other: Any) -> Decision:
        soul = self.soul_for(agent)
        decision = soul.marriage_decision(self._profile(agent, other), self._profile(other))
        decision.metadata = {**decision.metadata, "model": self._model_of(soul)}
        self._record_thought_for(int(agent["id"]), decision)
        return decision

    def birth_decision(self, agent: Any, partner: Any,
                       context: Dict[str, Any]) -> Decision:
        soul = self.soul_for(agent)
        decision = soul.birth_decision(
            self._profile(agent, partner), self._profile(partner), context
        )
        decision.metadata = {**decision.metadata, "model": self._model_of(soul)}
        self._record_thought_for(int(agent["id"]), decision)
        return decision

    def govern_decision(self, agent: Any) -> Decision:
        soul = self.soul_for(agent)
        decision = soul.govern_decision(
            self._profile(agent), self.world.governance_context()
        )
        decision.metadata = {**decision.metadata, "model": self._model_of(soul)}
        self._record_thought_for(int(agent["id"]), decision)
        return decision

    def dialogue_decision(self, agent: Any, other: Any, context: Dict[str, Any]) -> Decision:
        soul = self.soul_for(agent)
        decision = soul.dialogue_decision(
            self._profile(agent, other), self._profile(other), context
        )
        decision.metadata = {**decision.metadata, "model": self._model_of(soul)}
        self._record_thought_for(int(agent["id"]), decision)
        return decision

    def appointment_decision(self, agent: Any, other: Any, context: Dict[str, Any]) -> Decision:
        soul = self.soul_for(agent)
        decision = soul.appointment_decision(
            self._profile(agent, other), self._profile(other), context
        )
        decision.metadata = {**decision.metadata, "model": self._model_of(soul)}
        self._record_thought_for(int(agent["id"]), decision)
        return decision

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

        if agent["behavior_mode"] == "plan" and (decision.metadata or {}).get("plan_step") is not None:
            world.advance_plan(int(agent["id"]))

        if decision.action == "eat":
            food = context.get("food")
            if food and world.take_for(agent, food, 1):
                hunger = max(0.0, hunger - world.food_nutrition(food))
                world.log(agent["name"], "进食",
                          f"{world.label(food)} -1（偏好，优先个人/家庭储备）")
                return "进食", hunger
            return "寻找食物", hunger

        if decision.action == "move":
            if not context.get("arrived", True):
                return "移动中", hunger
            key = decision.target or "home"
            loc = world.house_location(int(str(key)[5:])) if str(key).startswith("house") \
                else world.location(key)
            if world.at(agent, loc):
                return f"停留在{loc['label']}", hunger
            world.start_travel("agents", agent, loc)
            return f"前往{loc['label']}", hunger

        if decision.action == "govern":
            return self._behavior("govern", agent, "镇务停滞"), hunger

        if decision.action == "build":
            return self._behavior("build", agent, "工程停滞"), hunger

        if decision.action in ("talk", "gift", "meet"):
            return self._behavior(decision.action, agent, "社交停顿"), hunger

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
        agent = self.world.db.one("SELECT id FROM agents WHERE id=?", (agent_id,))
        name = self.soul_name_for(agent) if agent else self.default_soul
        thoughts = [
            dict(row) for row in self.world.db.query(
                "SELECT id,tick,action,target,reason,thinking,confidence,model "
                "FROM agent_thoughts WHERE agent_id=? ORDER BY id DESC LIMIT ?",
                (agent_id, self.thought_limit),
            )
        ]
        return {
            "soul": soul.name if soul else name,
            "model": soul.config.get("model")
            if soul and soul.name == "ollama" else None,
            "decision": self.last_decisions.get(agent_id),
            "actions": [
                action["key"]
                for action in self.last_perceptions.get(agent_id, {}).get("available_actions", [])
            ],
            "memory": list(soul.memory) if soul else [],
            "thoughts": thoughts,
        }
