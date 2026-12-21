"""基础系统：静态定义加载与重置。"""
from __future__ import annotations

from typing import Any, Dict, Tuple

from ..registry import Registry


class System:
    def __init__(self, world: Any):
        self.world = world

    def setup(self) -> None:
        pass

    def update(self) -> None:
        pass


class StaticDataSystem(System):
    """把 Registry 中的定义同步到 SQLite，并负责动态状态重置。"""

    DYNAMIC_TABLES = (
        "event_log", "trade_log", "agent_thoughts", "plots", "resource_nodes",
        "agents", "animals", "warehouse", "world_state", "market_prices",
        "recipe_inputs", "recipes", "element_recipe_inputs",
        "element_recipe_elements", "element_recipes", "items", "elements",
        "houses", "inventory", "household_storage", "agent_relations",
        "place_familiarity", "agent_memories", "agent_traits",
        "facilities", "projects", "built_roads", "built_bridges", "build_sites",
        "profession_requests", "chat_log", "appointments", "agent_plans",
    )

    def reset(self) -> None:
        for table in self.DYNAMIC_TABLES:
            self.world.db.execute(f"DELETE FROM {table}")

    def setup(self) -> None:
        db = self.world.db
        registry: Registry = self.world.registry
        if db.scalar("SELECT COUNT(*) FROM items"):
            return
        for definition in registry.elements.values():
            db.execute(
                "INSERT OR REPLACE INTO elements(name,label,desc) VALUES(?,?,?)",
                (definition.name, definition.label, definition.desc),
            )
        for definition in registry.items.values():
            db.execute(
                "INSERT OR REPLACE INTO items(name,label,category,element,nutrition) VALUES(?,?,?,?,?)",
                (definition.name, definition.label, definition.category,
                 definition.element, definition.nutrition),
            )
        for recipe in registry.recipes:
            db.execute(
                "INSERT OR REPLACE INTO recipes(name,label,output,qty,tool,element) VALUES(?,?,?,?,?,?)",
                (recipe.name, recipe.label, recipe.output, recipe.qty, recipe.tool, recipe.element),
            )
            for item, qty in recipe.inputs.items():
                db.execute(
                    "INSERT OR REPLACE INTO recipe_inputs(recipe_name,item,qty) VALUES(?,?,?)",
                    (recipe.name, item, qty),
                )
        for recipe in registry.element_recipes:
            db.execute(
                "INSERT OR REPLACE INTO element_recipes(name,label,output,qty) VALUES(?,?,?,?)",
                (recipe.name, recipe.label, recipe.output, recipe.qty),
            )
            for item, qty in recipe.inputs.items():
                db.execute(
                    "INSERT OR REPLACE INTO element_recipe_inputs(recipe_name,item,qty) VALUES(?,?,?)",
                    (recipe.name, item, qty),
                )
            for element in recipe.element_names:
                db.execute(
                    "INSERT OR REPLACE INTO element_recipe_elements(recipe_name,element) VALUES(?,?)",
                    (recipe.name, element),
                )
