"""定义注册表：所有职业、物品、地点、生物、配方均由此统一加载。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .config import load_config
from .navigation import Navigation
from .terrain import Terrain


@dataclass(frozen=True)
class ItemDef:
    name: str
    label: str
    category: str
    element: Optional[str] = None
    nutrition: float = 0.0


@dataclass(frozen=True)
class ProfessionDef:
    name: str
    label: str
    behavior: str
    work_location: Optional[str]
    tool: Optional[str]
    color: str
    initial_count: int = 1
    required_workers: int = 1


@dataclass(frozen=True)
class AnimalDef:
    name: str
    label: str
    color: str
    feed: str
    product: str
    product_qty: int
    hunger_per_tick: float
    eat_threshold: float
    produce_ratio: float


@dataclass(frozen=True)
class LocationDef:
    name: str
    label: str
    x: int
    y: int
    color: str
    desc: str = ""


@dataclass(frozen=True)
class RecipeDef:
    name: str
    label: str
    output: str
    qty: int
    tool: Optional[str]
    element: Optional[str]
    inputs: Dict[str, int]
    target: int = 0
    element_names: Tuple[str, ...] = ()


@dataclass(frozen=True)
class HobbyDef:
    name: str
    label: str
    location: str
    effect: str
    color: str
    desc: str = ""
    requires: Optional[str] = None
    consumes: Optional[str] = None


@dataclass(frozen=True)
class ElementDef:
    name: str
    label: str
    desc: str


class Registry:
    def __init__(self, world: Dict[str, Any], items: Dict[str, Any],
                 professions: Dict[str, Any], creatures: Dict[str, Any]):
        self.world = world
        self.rules = world["world"]
        self.simulation = world.get("simulation", {})
        self.social = world.get("social", {})
        self.governance = world.get("governance", {})
        self.science = world.get("science", {})
        self.mind = world.get("mind", {})
        self.map_config = world["map"]
        self.market = world["market"]
        self.climate = world["climate"]
        self.lifespan = world["lifespan"]
        self.population = world["population"]
        self.plots = int(self.rules["plots"])
        self.resource_nodes = world["resource_nodes"]
        self.resources = world.get("resources", {})
        self.initial_warehouse = self.rules["initial_warehouse"]
        self.houses = self.map_config.get("houses", [])

        self.elements: Dict[str, ElementDef] = {}
        for raw in items["elements"]:
            self.elements[raw["name"]] = ElementDef(**raw)

        self.items: Dict[str, ItemDef] = {}
        for raw in items["items"]:
            self.items[raw["name"]] = ItemDef(**raw)

        self.recipes: List[RecipeDef] = [
            RecipeDef(
                name=r["name"], label=r["label"], output=r["output"], qty=r["qty"],
                tool=r.get("tool"), element=r.get("element"), inputs=r["inputs"],
            )
            for r in items["recipes"]
        ]
        self.tool_targets: Dict[str, int] = items["tool_targets"]
        self.element_recipes: List[RecipeDef] = [
            RecipeDef(
                name=r["name"], label=r["label"], output=r["output"], qty=r["qty"],
                tool=None, element=None, inputs=r["inputs"], target=r.get("target", 0),
                element_names=tuple(r.get("elements", [])),
            )
            for r in items["element_recipes"]
        ]

        self.professions: Dict[str, ProfessionDef] = {}
        for raw in professions["professions"]:
            self.professions[raw["name"]] = ProfessionDef(**raw)
        self.dependencies: Dict[str, Dict[str, str]] = professions.get("dependencies", {})
        self.personalities = professions["personalities"]
        self.preferences = professions["preferences"]
        self.hobbies: Dict[str, HobbyDef] = {}
        for raw in professions["hobbies"]:
            self.hobbies[raw["name"]] = HobbyDef(**raw)
        self.names = professions["names"]

        self.animals: Dict[str, AnimalDef] = {}
        for raw in creatures["animals"]:
            self.animals[raw["name"]] = AnimalDef(**raw)
        self.initial_animals = creatures["initial_animals"]

        self.locations: Dict[str, LocationDef] = {}
        for key, raw in self.map_config["locations"].items():
            self.locations[key] = LocationDef(
                key, raw["label"], raw["x"], raw["y"], raw["color"], raw.get("desc", "")
            )
        self.terrain = Terrain(self.map_config)
        self.navigation = Navigation(self.map_config, self.terrain)
        self.navigation.validate(self.map_config["locations"])

    @classmethod
    def load(cls, config_dir: str | Path) -> "Registry":
        config_dir = Path(config_dir)
        return cls(
            world=load_config(config_dir / "world.json"),
            items=load_config(config_dir / "items.json"),
            professions=load_config(config_dir / "professions.json"),
            creatures=load_config(config_dir / "creatures.json"),
        )

    def location(self, key: Optional[str]) -> Dict[str, Any]:
        loc = self.locations.get(key or "home")
        if loc:
            return {
                "key": loc.name, "x": loc.x, "y": loc.y,
                "label": loc.label, "color": loc.color, "desc": loc.desc,
            }
        return {
            "key": "home", "x": 10, "y": 6, "label": "镇中心",
            "color": "#656d76", "desc": "",
        }

    def label(self, item: str) -> str:
        definition = self.items.get(item)
        return definition.label if definition else item

    def category(self, item: str) -> str:
        definition = self.items.get(item)
        return definition.category if definition else ""

    def nutrition(self, item: str) -> float:
        definition = self.items.get(item)
        return definition.nutrition if definition else 0.0
