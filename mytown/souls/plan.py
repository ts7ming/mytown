"""计划集灵魂：按已生成的短中长期计划逐步行动，不逐 tick 调用大模型。"""
from __future__ import annotations

from typing import Any, Dict

from ..cognition import Decision, Perception, register_soul
from .rule import RuleSoul


@register_soul("plan")
class PlanSoul(RuleSoul):
    name = "plan"

    def decide(self, perception: Perception) -> Decision:
        plan = perception.environment.get("plan") or {}
        available = {item["key"] for item in perception.available_actions}
        action = str(plan.get("action") or "")
        if action and action in available:
            metadata: Dict[str, Any] = {
                "soul": self.name,
                "plan_step": plan.get("step_index"),
                "plan_horizon": plan.get("horizon", ""),
                "plan_id": plan.get("plan_id"),
                "text": plan.get("text", ""),
            }
            return Decision(
                action,
                target=str(plan.get("target") or "") or None,
                reason=f"执行{plan.get('horizon', '')}期计划：{plan.get('reason') or action}",
                metadata=metadata,
            )
        return super().decide(perception)
