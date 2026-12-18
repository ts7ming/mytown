"""默认规则灵魂：保持原有模拟节奏，作为大模型灵魂的参考实现。"""
from __future__ import annotations

from ..cognition import Decision, Perception, Soul, register_soul


@register_soul("rule")
class RuleSoul(Soul):
    name = "rule"

    def decide(self, perception: Perception) -> Decision:
        state = perception.self_state
        env = perception.environment
        available = {action["key"] for action in perception.available_actions}

        if (
            "eat" in available
            and float(state.get("hunger", 0)) >= float(env.get("eat_threshold", 25))
            and env.get("food")
        ):
            return Decision(
                "eat",
                reason=f"饥饿达到 {round(float(state.get('hunger', 0)))}，且仓库有偏好食物。",
            )

        if not env.get("arrived", True) and "move" in available:
            return Decision(
                "move",
                target=env.get("travel_target"),
                reason="正在前往目标地点。",
            )

        if env.get("resting") and "rest" in available:
            return Decision(
                "rest",
                target=env.get("rest_location"),
                reason="轮休或心情过低，需要回居民区休息。",
            )

        if "work" in available:
            return Decision(
                "work",
                target=env.get("work_location"),
                reason="按职业分工进行劳动。",
            )

        if "hobby" in available and float(state.get("mood", 100)) < 40:
            return Decision(
                "hobby",
                target=env.get("hobby_location"),
                reason="心情偏低，想通过爱好舒缓。",
            )

        return Decision("idle", reason="当前没有更合适的行动。")
