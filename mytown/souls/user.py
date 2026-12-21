"""用户化身灵魂：不做自动决策，完全由 Web 指令驱动。"""
from __future__ import annotations

from ..cognition import Decision, Perception, Soul, register_soul


@register_soul("user")
class UserSoul(Soul):
    name = "user"

    def decide(self, perception: Perception) -> Decision:
        return Decision("idle", reason="用户化身由玩家亲自操控。")

    def observe(self, perception: Perception) -> None:
        self.memory.clear()
