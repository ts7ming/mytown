"""本地 Ollama 灵魂：让居民通过本地大模型选择行动。"""
from __future__ import annotations

import json
import re
import urllib.request
from typing import Any, Dict, Optional

from ..cognition import Decision, Perception, Soul, register_soul
from .rule import RuleSoul


@register_soul("ollama")
class OllamaSoul(Soul):
    name = "ollama"

    def __init__(self, agent_id: Optional[int] = None, memory_size: int = 20,
                 config: Optional[Dict[str, Any]] = None):
        super().__init__(agent_id, memory_size, config)
        self.base_url = str(self.config.get("base_url", "http://127.0.0.1:11434")).rstrip("/")
        self.model = str(self.config.get("model", ""))
        self.timeout = float(self.config.get("timeout", 45))
        self.temperature = float(self.config.get("temperature", 0))
        self.num_predict = int(self.config.get("num_predict", 1024))
        self.cooldown_ticks = int(self.config.get("cooldown_ticks", 30))
        fallback = str(self.config.get("fallback_soul", "rule"))
        if fallback == self.name:
            fallback = "rule"
        self.fallback_soul = RuleSoul(agent_id=agent_id, memory_size=0)
        self.fallback_name = fallback
        self._disabled_until = 0

    def set_model(self, model: str) -> str:
        self.model = str(model)
        self.config["model"] = self.model
        self._disabled_until = 0
        return self.model

    def _fallback(self, perception: Perception, reason: str) -> Decision:
        try:
            decision = self.fallback_soul.decide(perception)
        except Exception:
            decision = Decision("idle", reason="规则灵魂也不可用")
        decision.reason = f"[Ollama回退/{self.model}] {reason}；规则建议：{decision.reason}"
        decision.metadata = {"model": self.model, "ollama": False, "fallback": reason}
        return decision

    def _prompt(self, perception: Perception) -> str:
        self_state = perception.self_state
        summary = {
            "tick": perception.tick,
            "season": perception.season,
            "weather": perception.weather,
            "self": {
                "name": self_state.get("name"),
                "profession": self_state.get("profession_label"),
                "age": self_state.get("age"),
                "hunger": round(float(self_state.get("hunger", 0)), 1),
                "mood": round(float(self_state.get("mood", 0)), 1),
                "personality": self_state.get("personality"),
                "hobby": self_state.get("hobby"),
                "x": self_state.get("x"), "y": self_state.get("y"),
            },
            "location": perception.location.get("label"),
            "relationships": perception.relationships,
            "nearby": [
                {"name": item["name"], "relation": item["relation"], "distance": item["distance"]}
                for item in perception.nearby_agents[:4]
            ],
            "situation": {
                "food": perception.environment.get("food"),
                "arrived": perception.environment.get("arrived"),
                "resting": perception.environment.get("resting"),
                "work": perception.environment.get("work_location"),
                "hobby": perception.environment.get("hobby_location"),
                "target": perception.environment.get("travel_target"),
                "warehouse": perception.environment.get("warehouse", [])[:6],
            },
            "memory": [
                {"action": item.get("action"), "reason": item.get("reason")}
                for item in perception.memory[-3:]
            ],
        }
        actions = "\n".join(
            f"- {item['key']}：{item['label']}" for item in perception.available_actions
        )
        return (
            "你是小镇居民，根据感知选择一个下一步行动。\n"
            "只输出合法 JSON，不要解释，不要 Markdown。\n"
            "字段：action、target、reason、confidence。\n"
            "action 必须严格来自可选操作 key；不需要 target 时填空字符串。\n"
            f"可选操作：\n{actions}\n"
            f"感知：{json.dumps(summary, ensure_ascii=False)}"
        )

    def _call(self, prompt: str) -> Dict[str, str]:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "按用户要求给出最终答案。"},
                {"role": "user", "content": prompt},
            ],
            "stream": False,
            "options": {"temperature": self.temperature, "num_predict": self.num_predict},
        }
        if self.config.get("json_mode", False):
            payload["format"] = "json"
        request = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
        message = data.get("message") or {}
        return {
            "content": str(message.get("content") or data.get("response") or ""),
            "thinking": str(message.get("thinking") or data.get("thinking") or ""),
        }

    def _parse(self, text: str, perception: Perception) -> Decision:
        text = text.strip()
        blocks = re.findall(r"```(?:json)?\s*(.*?)```", text, re.S)
        if blocks:
            text = blocks[-1].strip()
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("模型未返回 JSON 对象")

        data = json.loads(text[start:end + 1])
        action = str(data.get("action", "")).strip().lower()
        valid_actions = {item["key"] for item in perception.available_actions}
        if action not in valid_actions:
            raise ValueError(f"模型返回了无效操作: {action}")

        target = data.get("target")
        target = None if target in (None, "", "null") else str(target).strip()
        if target:
            valid_targets = {item["key"] for item in perception.nearby_locations}
            for key in ("rest_location", "work_location", "hobby_location"):
                value = perception.environment.get(key)
                if value:
                    valid_targets.add(str(value))
            if target not in valid_targets:
                target = None

        reason = str(data.get("reason", ""))[:160] or "模型未说明原因"
        try:
            confidence = float(data.get("confidence", 0.8))
        except (TypeError, ValueError):
            confidence = 0.8

        return Decision(
            action=action,
            target=target,
            reason=reason,
            confidence=confidence,
            metadata={"model": self.model, "ollama": True},
        )

    def decide(self, perception: Perception) -> Decision:
        if perception.tick < self._disabled_until:
            return self._fallback(perception, "Ollama 冷却中")

        try:
            response = self._call(self._prompt(perception))
            decision = self._parse(response.get("content", ""), perception)
            decision.metadata["thinking"] = response.get("thinking", "")[:8000]
            self._disabled_until = 0
            return decision
        except Exception as exc:
            self._disabled_until = perception.tick + self.cooldown_ticks
            return self._fallback(perception, str(exc)[:160])
