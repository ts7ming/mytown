"""世界系统模块集合。"""
from .core import StaticDataSystem
from .climate import ClimateSystem
from .resources import ResourceSystem
from .planning import PlanningSystem
from .economy import EconomySystem
from .mind import MindSystem
from .agents import AgentSystem
from .animals import AnimalSystem
from .population import PopulationSystem
from .snapshot import SnapshotSystem

__all__ = [
    "StaticDataSystem", "ClimateSystem", "ResourceSystem", "PlanningSystem",
    "EconomySystem", "MindSystem", "AgentSystem", "AnimalSystem",
    "PopulationSystem", "SnapshotSystem",
]
