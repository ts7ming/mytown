"""镇长之魂：采集世界感知后，决定招募、分工、建设与叙事。"""
from __future__ import annotations

from ..llm import LLMClient, LLMResult
from ..settings import Settings
from .perception import mayor_prompt


class MayorSoul:
    def decide(self, state: dict, client: LLMClient, settings: Settings) -> LLMResult:
        system, user = mayor_prompt(state, settings)
        return client.chat(system, user)
