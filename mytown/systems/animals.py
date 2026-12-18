"""动物系统：在觅食点与牧场间移动，抵达后进食或产出。"""
from __future__ import annotations

from .core import System


class AnimalSystem(System):
    def update(self) -> None:
        world = self.world
        registry = world.registry
        hunger_mult = world.climate.hunger_multiplier()
        death_at = float(registry.rules["starvation_death_at"])
        max_ages = registry.lifespan.get("animal_max_age", {})

        for row in world.db.query("SELECT * FROM animals WHERE alive = 1 ORDER BY id"):
            definition = registry.animals.get(row["kind"])
            if not definition:
                continue
            arrived = world.advance_travel("animals", row)
            animal = world.db.one("SELECT * FROM animals WHERE id=?", (row["id"],))
            threshold = float(definition.eat_threshold)
            hunger = float(animal["hunger"]) + definition.hunger_per_tick * hunger_mult

            if hunger >= threshold:
                if not world.ensure_at("animals", animal, world.location("field")):
                    action = "前往觅食"
                elif world.take(definition.feed, 1):
                    hunger, action = 0.0, "进食"
                else:
                    action = "饥饿"
            else:
                if not world.ensure_at("animals", animal, world.location("pasture")):
                    action = "返回牧场"
                elif arrived and hunger <= threshold * definition.produce_ratio:
                    world.add(definition.product, definition.product_qty)
                    action = f"产出{world.label(definition.product)} +{definition.product_qty}"
                else:
                    action = "游荡"

            alive = 1
            if hunger >= death_at:
                alive, action = 0, "饿死"
                world.log(definition.label, action, "")
            elif max_ages.get(row["kind"]) and animal["age"] >= int(max_ages[row["kind"]]):
                alive, action = 0, "衰老死亡"
                world.log(definition.label, action, f"寿命 {animal['age']}")

            world.db.execute(
                "UPDATE animals SET hunger=?, alive=?, age=? WHERE id=?",
                (hunger, alive, animal["age"] + (1 if alive else 0), animal["id"]),
            )
