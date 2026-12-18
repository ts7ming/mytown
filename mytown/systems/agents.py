"""居民系统：轮休调度、灵魂决策、行动执行、饥饿与衰老死亡。"""
from __future__ import annotations

from collections import defaultdict

from .core import System


class AgentSystem(System):
    def _resting_ids(self) -> set[int]:
        """按职业所需在岗人数安排轮休；心情过低者强制休息。"""
        world = self.world
        groups: dict[str, list[int]] = defaultdict(list)
        forced = float(world.registry.rules.get("forced_rest_mood", 20))
        resting: set[int] = set()
        for row in world.db.query(
            "SELECT id,profession,mood FROM agents WHERE alive = 1 ORDER BY id"
        ):
            groups[row["profession"]].append(row["id"])
            if row["mood"] < forced:
                resting.add(row["id"])
        for profession, ids in groups.items():
            definition = world.registry.professions.get(profession)
            required = definition.required_workers if definition else len(ids)
            rest_count = max(0, len(ids) - required)
            if not rest_count:
                continue
            period = int(world.registry.rules.get("rest_rotation_ticks", 30))
            offset = (world.tick() // period) % len(ids)
            for index in range(rest_count):
                resting.add(ids[(offset + index) % len(ids)])
        return resting

    def update(self) -> None:
        world = self.world
        registry = world.registry
        rules = registry.rules
        hunger_rate = float(rules["hunger_per_tick"])
        death_at = float(rules["starvation_death_at"])
        max_age = int(registry.lifespan.get("agent_max_age", 0))
        hunger_mult = world.climate.hunger_multiplier()
        resting = self._resting_ids()
        mind = world.mind

        for row in world.db.query("SELECT * FROM agents WHERE alive = 1 ORDER BY id"):
            arrived = world.advance_travel("agents", row)
            agent = world.db.one("SELECT * FROM agents WHERE id=?", (row["id"],))
            hunger = float(agent["hunger"]) + hunger_rate * hunger_mult
            food = world.available_food(agent["preference"])
            context = {
                "hunger": hunger,
                "food": food,
                "arrived": arrived,
                "resting": agent["id"] in resting,
            }

            decision = mind.decide(agent, context)
            task, hunger = mind.execute(agent, decision, context)

            alive = 1
            if hunger >= death_at:
                alive, task = 0, "饿死"
                world.log(agent["name"], task, f"饥饿值 {hunger:.0f}")
            elif max_age and agent["age"] >= max_age:
                alive, task = 0, "衰老死亡"
                world.log(agent["name"], task, f"寿命 {agent['age']}")

            world.db.execute(
                "UPDATE agents SET hunger=?, task=?, alive=?, age=? WHERE id=?",
                (hunger, task, alive, agent["age"] + (1 if alive else 0), agent["id"]),
            )
