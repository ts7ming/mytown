"""人口系统：教育培养、婚姻与生育。"""
from __future__ import annotations

import random

from .core import System


class PopulationSystem(System):
    def update(self) -> None:
        self._education()
        self._marriage()
        self._birth()

    def _education(self) -> None:
        world = self.world
        config = world.registry.population
        adult_age = int(config["adult_age"])
        per_tick = int(config["education_per_tick"])
        per_skill = int(config["education_per_skill"])
        db = world.db

        for child in db.query(
            "SELECT id,education,skill FROM agents WHERE alive = 1 AND age < ?", (adult_age,)
        ):
            education = child["education"] + per_tick
            skill = child["skill"]
            while education >= per_skill:
                skill += 1
                education -= per_skill
            db.execute(
                "UPDATE agents SET education=?, skill=? WHERE id=?",
                (education, skill, child["id"]),
            )

        for scholar in db.query(
            "SELECT id,education,skill FROM agents WHERE alive = 1 AND profession = 'scholar'"
        ):
            education = scholar["education"] + 1
            skill = scholar["skill"]
            while education >= per_skill:
                skill += 1
                education -= per_skill
            db.execute(
                "UPDATE agents SET education=?, skill=? WHERE id=?",
                (education, skill, scholar["id"]),
            )

    def _marriage(self) -> None:
        world = self.world
        age = int(world.registry.population["marriage_age"])
        db = world.db
        males = db.query(
            "SELECT id,name FROM agents WHERE alive=1 AND gender='男' "
            "AND spouse_id IS NULL AND age >= ? ORDER BY id LIMIT 1", (age,)
        )
        females = db.query(
            "SELECT id,name FROM agents WHERE alive=1 AND gender='女' "
            "AND spouse_id IS NULL AND age >= ? ORDER BY id LIMIT 1", (age,)
        )
        if males and females:
            male, female = males[0], females[0]
            db.execute("UPDATE agents SET spouse_id=? WHERE id=?", (female["id"], male["id"]))
            db.execute("UPDATE agents SET spouse_id=? WHERE id=?", (male["id"], female["id"]))
            world.log("人口", "结婚", f"{male['name']} 与 {female['name']} 成婚")

    def _birth(self) -> None:
        world = self.world
        config = world.registry.population
        interval = int(config["birth_interval"])
        tick = world.tick()
        if tick % interval:
            return
        cost = int(config["birth_food_cost"])
        fertile_max = int(config["fertile_age_max"])
        db = world.db

        fathers = db.query(
            "SELECT * FROM agents WHERE alive=1 AND gender='男' "
            "AND spouse_id IS NOT NULL AND age <= ? ORDER BY id LIMIT 1", (fertile_max,)
        )
        if not fathers:
            return
        father = fathers[0]
        mother = db.one(
            "SELECT * FROM agents WHERE id=? AND alive=1 AND age <= ?",
            (father["spouse_id"], fertile_max),
        )
        if not mother or world.qty("food") < cost:
            return
        world.take("food", cost)

        rng = random.Random(tick * 1000 + father["id"])
        gender = rng.choice(["男", "女"])
        name, gender = world.generate_name(gender=gender, rng=rng)
        profession = rng.choice([father["profession"], mother["profession"]])
        residence = world.location("residence")
        registry = world.registry
        db.execute(
            "INSERT INTO agents(name,profession,gender,parent_id,personality,hobby,preference,x,y,age) "
            "VALUES(?,?,?,?,?,?,?,?,?,0)",
            (
                name, profession, gender, mother["id"],
                rng.choice(registry.personalities),
                rng.choice(list(registry.hobbies)),
                rng.choice(registry.preferences),
                residence["x"], residence["y"],
            ),
        )
        world.log("人口", "出生", f"{name}（{gender}）诞生，师承{profession}")
