"""人口系统：教育培养、镇长选举、婚姻与生育。"""
from __future__ import annotations

import random
from typing import Any

from .core import System


def _heritable_profession(row: Any) -> str:
    if row["profession"] == "mayor" and row["former_profession"]:
        return row["former_profession"]
    return "gatherer" if row["profession"] == "mayor" else row["profession"]


class PopulationSystem(System):
    def update(self) -> None:
        self.world.expire_requests()
        self._temporary_workers()
        self._election()
        self._education()
        self._marriage()
        self._birth()

    def _temporary_workers(self) -> None:
        world = self.world
        for row in world.db.query(
            "SELECT id,name,house_id FROM agents "
            "WHERE alive=1 AND is_user=0 AND temporary=1 AND temp_until>0 AND temp_until<=?",
            (world.tick(),),
        ):
            for item, qty in world.inventory(row["id"]).items():
                world.inv_take(row["id"], item, qty)
                if row["house_id"] is not None:
                    world.household_add(row["house_id"], item, qty)
                else:
                    world.add(item, qty)
            world.db.execute(
                "UPDATE agents SET alive=0, task='任期结束离镇' WHERE id=?", (row["id"],)
            )
            world.log("招募", "临时人手离镇", f"{row['name']} 任期结束，离开小镇。")

    def _election(self) -> None:
        world = self.world
        mayor = world.mayor()
        if mayor and mayor["alive"]:
            return
        world.elect_mayor()

    def _education(self) -> None:
        world = self.world
        config = world.registry.population
        adult_age = int(config["adult_age"])
        per_tick = int(config["education_per_tick"])
        per_skill = int(config["education_per_skill"])
        db = world.db

        for child in db.query(
            "SELECT id,education,skill FROM agents WHERE alive = 1 AND is_user = 0 AND age < ?", (adult_age,)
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
            "SELECT id,education,skill FROM agents WHERE alive = 1 AND is_user = 0 AND profession = 'scholar'"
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
        mind = world.mind
        males = db.query(
            "SELECT * FROM agents WHERE alive=1 AND is_user=0 AND gender='男' "
            "AND spouse_id IS NULL AND age >= ? ORDER BY id", (age,)
        )
        females = db.query(
            "SELECT * FROM agents WHERE alive=1 AND is_user=0 AND gender='女' "
            "AND spouse_id IS NULL AND age >= ? ORDER BY id", (age,)
        )
        married = 0
        for male in males:
            if married >= 3:
                break
            current = db.one("SELECT spouse_id FROM agents WHERE id=?", (male["id"],))
            if not current or current["spouse_id"] is not None:
                continue
            for female in females:
                suitor = db.one("SELECT spouse_id FROM agents WHERE id=?", (female["id"],))
                if not suitor or suitor["spouse_id"] is not None:
                    continue
                his = mind.marriage_decision(male, female)
                hers = mind.marriage_decision(female, male)
                if his.action != "marry" or hers.action != "marry":
                    continue
                db.execute("UPDATE agents SET spouse_id=? WHERE id=?", (female["id"], male["id"]))
                db.execute("UPDATE agents SET spouse_id=? WHERE id=?", (male["id"], female["id"]))
                home = world.assign_house(int(female["id"]), world.house_of(male))
                db.execute("UPDATE houses SET household_id=? WHERE id=?", (male["id"], home))
                for first, second in ((male, female), (female, male)):
                    world.adjust_relation(int(first["id"]), int(second["id"]), 30, 20)
                    world.adjust_trait(int(first["id"]), "友善", 0.05)
                    reason = his.reason if first is male else hers.reason
                    world.remember(
                        int(first["id"]), "marriage", second["name"],
                        f"与{second['name']}成婚，迁入住宅{home}。我的理由：{reason}", 8,
                    )
                world.log("人口", "结婚",
                          f"{male['name']} 与 {female['name']} 成婚，入住住宅{home}")
                married += 1
                break

    def _birth(self) -> None:
        world = self.world
        config = world.registry.population
        interval = int(config["birth_interval"])
        tick = world.tick()
        if tick % interval:
            return
        cost = int(config["birth_food_cost"])
        fertile_max = int(config["fertile_age_max"])
        priority = world.governance_order().get("priority")
        threshold = float(config.get("birth_score_threshold", 0.55))
        situation = world.governance_context()
        if situation["food"] < situation["food_alert"] * 2:
            return
        if priority in ("growth", "birth"):
            threshold = max(0.05, threshold - 0.05)
            max_births = 3
        elif priority in ("relief", "food"):
            threshold = min(0.95, threshold + 0.10)
            max_births = 1
        else:
            max_births = 2
        db = world.db
        mind = world.mind
        registry = world.registry

        fathers = db.query(
            "SELECT * FROM agents WHERE alive=1 AND is_user=0 AND gender='男' "
            "AND spouse_id IS NOT NULL AND age <= ? ORDER BY id", (fertile_max,)
        )
        births = 0
        for father in fathers:
            if births >= max_births:
                break
            mother = db.one(
                "SELECT * FROM agents WHERE id=? AND alive=1 AND age <= ?",
                (father["spouse_id"], fertile_max),
            )
            if not mother:
                continue
            if not world.has(mother, "food", cost):
                continue
            home = world.house_location(world.house_of(father))
            context = {
                "has_home": bool(world.house_of(father)),
                "food_available": world.has(mother, "food", cost),
                "birth_threshold": threshold,
                "cost": cost,
            }
            decision = mind.birth_decision(father, mother, context)
            if decision.action != "birth":
                continue
            world.take_for(mother, "food", cost)

            rng = random.Random(tick * 1000 + father["id"])
            gender = rng.choice(["男", "女"])
            name, gender = world.generate_name(gender=gender, rng=rng)
            mentor = max(
                (father, mother), key=lambda p: int(p["skill"]) + int(p["education"]) // 3
            )
            candidates = [
                _heritable_profession(father),
                _heritable_profession(mother),
                _heritable_profession(mentor),
            ]
            profession = rng.choice(candidates)
            if int(mentor["education"]) >= 40 and rng.random() < 0.25:
                profession = "scholar"
            inherited_skill = min(int(mentor["skill"]) // 4, 3)
            personality = rng.choice(registry.personalities)
            house_id = world.house_of(father)
            cursor = db.execute(
                "INSERT INTO agents(name,profession,gender,parent_id,personality,hobby,preference,"
                "skill,gold,house_id,x,y,age) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,0)",
                (
                    name, profession, gender, mother["id"], personality,
                    rng.choice(list(registry.hobbies)),
                    rng.choice(registry.preferences), inherited_skill, 10.0,
                    house_id, home["x"], home["y"],
                ),
            )
            child_id = int(cursor.lastrowid)
            world._seed_traits(child_id, personality)
            for trait, value in world.traits(int(father["id"])).items():
                other = world.trait(int(mother["id"]), trait)
                world.adjust_trait(child_id, trait, (value + other) / 4)
            for parent in (father, mother):
                world.adjust_relation(int(parent["id"]), child_id, 20, 15)
                world.remember(
                    int(parent["id"]), "birth", name,
                    f"{name}（{gender}）出生，师承{profession}。理由：{decision.reason}", 9,
                )
            world.log("人口", "出生",
                      f"{name}（{gender}）诞生，师承{profession}，入住住宅{house_id or '-'}")
            births += 1
