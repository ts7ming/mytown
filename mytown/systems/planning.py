"""计划系统：每轮顺序挑选若干居民，由 Ollama 制定短中长期计划。"""
from __future__ import annotations

from typing import Any

from ..cognition import build_soul
from .core import System


class PlanningSystem(System):
    def update(self) -> None:
        world = self.world
        config = world.registry.mind.get("modes", {})
        interval = max(1, int(config.get("plan_interval_ticks", 1)))
        if world.tick() % interval:
            return
        batch = max(1, int(config.get("plan_batch_size", 4)))
        agents = [
            row for row in world.db.query(
                "SELECT * FROM agents WHERE alive=1 AND behavior_mode='plan' ORDER BY id"
            )
        ]
        if not agents:
            return

        cursor = int(world.world_value("plan_cursor") or 0) % len(agents)
        selected = [agents[(cursor + index) % len(agents)] for index in range(min(batch, len(agents)))]
        world.set_world_value("plan_cursor", str((cursor + len(selected)) % len(agents)))

        for agent in selected:
            profile = world.mind._profile(agent)
            context = world.plan_context(agent)
            decision = None
            try:
                planner = build_soul(
                    "ollama", **world.mind._soul_options("ollama", int(agent["id"]))
                )
                decision = planner.plan_decision(profile, context)
            except Exception:
                decision = None
            if not decision or not decision.metadata.get("steps"):
                decision = world.mind.soul_for(agent).plan_decision(profile, context)

            steps = decision.metadata.get("steps") or []
            source = "ollama" if decision.metadata.get("ollama") else "rule"
            world.set_agent_plan(int(agent["id"]), steps, source)
            world.log(
                "计划", "制定",
                f"{agent['name']} 制定 {len(steps)} 步短/中/长期计划（{source}）。",
            )
