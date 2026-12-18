"""居民系统：轮休调度、移动、进食、职业/休闲行为、饥饿与衰老死亡。"""
from __future__ import annotations

from collections import defaultdict

from . import behaviors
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
        threshold = float(rules["eat_threshold"])
        death_at = float(rules["starvation_death_at"])
        max_age = int(registry.lifespan.get("agent_max_age", 0))
        hunger_mult = world.climate.hunger_multiplier()
        resting = self._resting_ids()
        rest_handler = behaviors.get("rest")
        hobby_handler = behaviors.get("hobby")

        for row in world.db.query("SELECT * FROM agents WHERE alive = 1 ORDER BY id"):
            arrived = world.advance_travel("agents", row)
            agent = world.db.one("SELECT * FROM agents WHERE id=?", (row["id"],))
            hunger = float(agent["hunger"]) + hunger_rate * hunger_mult
            food = world.available_food(agent["preference"])

            if hunger >= threshold and food:
                world.take(food, 1)
                hunger = max(0.0, hunger - world.food_nutrition(food))
                task = "进食"
                world.log(agent["name"], task, f"{world.label(food)} -1（偏好）")
            elif not arrived:
                task = "移动中"
            elif agent["id"] in resting:
                if rest_handler:
                    task = rest_handler(world, agent)
                elif hobby_handler:
                    task = hobby_handler(world, agent)
                else:
                    task = "休息"
            else:
                definition = registry.professions.get(agent["profession"])
                handler = behaviors.get(definition.behavior) if definition else None
                task = handler(world, agent) if handler else "无职业"
                decay = float(rules.get("mood_decay_per_work", 1))
                world.db.execute(
                    "UPDATE agents SET mood = MAX(0, mood - ?) WHERE id=?", (decay, agent["id"])
                )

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
