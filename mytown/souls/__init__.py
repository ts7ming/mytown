"""灵魂实现集合；导入本包即注册内置灵魂。"""
from ..cognition import Soul, build_soul, register_soul, soul_names
from .rule import RuleSoul
from .ollama import OllamaSoul
from .user import UserSoul
from .plan import PlanSoul

__all__ = [
    "Soul", "RuleSoul", "OllamaSoul", "UserSoul", "PlanSoul",
    "build_soul", "register_soul", "soul_names",
]
