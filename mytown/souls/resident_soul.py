"""居民之魂：采集个人感知后，生成行动、台词与记忆。"""
from __future__ import annotations

from typing import Any, Dict

from ..llm import LLMClient, LLMResult
from ..settings import Settings
from .perception import reply_prompt, resident_prompt


class ResidentSoul:
    def decide(self, state: Dict[str, Any], agent: Dict[str, Any],
               client: LLMClient, settings: Settings) -> LLMResult:
        system, user = resident_prompt(state, agent, settings)
        return client.chat(system, user)

    def reply(self, state: Dict[str, Any], agent: Dict[str, Any], text: str,
              client: LLMClient, settings: Settings) -> LLMResult:
        system, user = reply_prompt(state, agent, text)
        return client.chat(system, user)
