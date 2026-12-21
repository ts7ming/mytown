"""居民系统：生存繁衍目标下的灵魂决策、行动执行、饥饿与衰老死亡。"""
from __future__ import annotations

from .core import System


class AgentSystem(System):
    def update(self) -> None:
        world = self.world
        registry = world.registry
        rules = registry.rules
        hunger_rate = float(rules["hunger_per_tick"])
        death_at = float(rules["starvation_death_at"])
        max_age = int(registry.lifespan.get("agent_max_age", 0))
        hunger_mult = world.climate.hunger_multiplier()
        mind = world.mind

        for row in world.db.query("SELECT * FROM agents WHERE alive = 1 ORDER BY id"):
            arrived = world.advance_travel("agents", row)
            agent = world.db.one("SELECT * FROM agents WHERE id=?", (row["id"],))
            hunger = float(agent["hunger"]) + hunger_rate * hunger_mult
            if agent["is_user"]:
                hunger = min(hunger, death_at - 1)
            food = world.agent_food(agent, agent["preference"])
            own_food = next(
                (item for item, qty in world.inventory(agent["id"]).items()
                 if qty > 0 and world.category(item) == "food"), None
            )
            house_id = world.house_of(agent)
            house_food = next(
                (row["item"] for row in world.db.query(
                    "SELECT item FROM household_storage WHERE house_id=? AND qty>0", (house_id,)
                ) if world.category(row["item"]) == "food"), None
            ) if house_id is not None else None
            shared_food = next(
                (row["item"] for row in world.db.query(
                    "SELECT item FROM household_storage "
                    "WHERE qty>0 AND house_id IS NOT ? ORDER BY qty DESC", (house_id,)
                ) if world.category(row["item"]) == "food"), None
            ) if house_id is not None else None
            context = {
                "hunger": hunger,
                "food": food,
                "own_food": own_food,
                "house_food": house_food,
                "shared_food": shared_food,
                "arrived": arrived,
                "task": agent["task"],
            }

            if agent["is_user"]:
                task = agent["task"] or "由你操控"
            else:
                decision = mind.decide(agent, context)
                task, hunger = mind.execute(agent, decision, context)

            alive = 1
            if hunger >= death_at:
                alive, task = 0, "饿死"
                world.log(agent["name"], task, f"饥饿值 {hunger:.0f}")
                world.remember(agent["id"], "death", "饥饿",
                               f"因饥饿值达到 {hunger:.0f} 而死亡。", 10)
            elif max_age and agent["age"] >= max_age:
                alive, task = 0, "衰老死亡"
                world.log(agent["name"], task, f"寿命 {agent['age']}")
                world.remember(agent["id"], "death", "衰老",
                               f"寿命达到 {agent['age']}，自然死亡。", 10)

            if not alive:
                for item, qty in world.inventory(agent["id"]).items():
                    world.inv_take(agent["id"], item, qty)
                    if house_id is not None:
                        world.household_add(house_id, item, qty)
                    else:
                        world.add(item, qty)
                world.adjust_agent_gold(agent["id"], -world.agent_gold(agent["id"]))

            world.db.execute(
                "UPDATE agents SET hunger=?, task=?, alive=?, age=? WHERE id=?",
                (hunger, task, alive, agent["age"] + (1 if alive else 0), agent["id"]),
            )
