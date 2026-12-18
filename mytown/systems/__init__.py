"""世界系统模块集合。"""
from .core import StaticDataSystem
from .climate import ClimateSystem
from .economy import EconomySystem
from .mind import MindSystem
from .agents import AgentSystem
from .animals import AnimalSystem
from .population import PopulationSystem
from .snapshot import SnapshotSystem

__all__ = [
    "StaticDataSystem", "ClimateSystem", "EconomySystem", "MindSystem",
    "AgentSystem", "AnimalSystem", "PopulationSystem", "SnapshotSystem",
]
