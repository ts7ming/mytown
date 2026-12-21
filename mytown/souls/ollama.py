"""本地 Ollama 灵魂：让居民通过本地大模型选择行动。"""
from __future__ import annotations

import json
import re
import urllib.request
from typing import Any, Dict, Optional

from ..cognition import GOVERNANCE_LABELS, Decision, Perception, Soul, register_soul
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
        self.fallback_name = fallback
        try:
            from ..cognition import build_soul
            self.fallback_soul = build_soul(fallback, agent_id=agent_id, memory_size=0)
        except Exception:
            self.fallback_soul = RuleSoul(agent_id=agent_id, memory_size=0)
            self.fallback_name = "rule"
        self._disabled_until = 0
        self._marriage_disabled_until = 0
        self._social_disabled_until = 0
        self._marriage_cooldown_ticks = max(1, int(config.get("marriage_cooldown_ticks", 20))) \
            if config else 20

    def set_model(self, model: str) -> str:
        self.model = str(model)
        self.config["model"] = self.model
        self._disabled_until = 0
        self._marriage_disabled_until = 0
        return self.model

    def _fallback(self, perception: Perception, reason: str) -> Decision:
        try:
            decision = self.fallback_soul.decide(perception)
        except Exception:
            decision = Decision("idle", reason="规则灵魂也不可用")
        decision.reason = f"[Ollama回退/{self.model}→{self.fallback_name}] {reason}；建议：{decision.reason}"
        decision.metadata = {
            "model": self.model, "ollama": False,
            "fallback": reason, "fallback_soul": self.fallback_name,
        }
        return decision

    def _extract_json(self, text: str) -> Dict[str, Any]:
        text = text.strip()
        blocks = re.findall(r"```(?:json)?\s*(.*?)```", text, re.S)
        if blocks:
            text = blocks[-1].strip()
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("模型未返回 JSON 对象")
        data = json.loads(text[start:end + 1])
        if not isinstance(data, dict):
            raise ValueError("模型返回的 JSON 不是对象")
        return data

    def _prompt(self, perception: Perception) -> str:
        """核心感知常驻，扩展感知按 token 预算裁剪，不丢失身份与行动后果。"""
        core = perception.core_dict()
        extended = perception.extended_dict(
            max(1, int(self.config.get("memory_max_items", 6)))
        )
        actions = "\n".join(
            f"- {item['key']}（{item['label']}）：{item.get('description', '')} "
            f"后果：{item.get('effects', '')}"
            for item in perception.available_actions
        )
        header = (
            "你是小镇居民，以生存（获得食物、避免饥饿）和繁衍（维持家庭、积累资源、择偶育儿）为目标，"
            "并听从镇长发布的全镇指令。\n"
            "只输出合法 JSON，不要解释，不要 Markdown。字段：action、target、reason、confidence，"
            "社交时可附带 text（要说的话）与 place（邀约地点）。\n"
            "当 action=govern 时必须附带 priority 字段，取 relief/food/birth/growth 之一。\n"
            "reason 控制在 30 字以内，只写最关键原因。\n"
            "action 必须严格来自可选操作 key；不需要 target 时填空字符串。\n"
            "target 可以是地点 key，也可以是可选交谈对象的数字 id；请选择附近的人。\n"
            "提示中包含与某人的关系史、最近对话、约定、地点熟悉度与重大事件记忆，"
            "请优先考虑自身资源与长期关系，并让对话自然延续。\n"
        )
        if (any(item["key"] == "build" for item in perception.available_actions)
                and perception.environment.get("project")):
            header += "你被派往开荒：本轮 action 必须为 build，不得选择其他操作。\n"
        elif (any(item["key"] == "govern" for item in perception.available_actions)
                and perception.environment.get("govern_due")):
            header += "你是镇长且镇务到期：本轮 action 必须为 govern，不得选择其他操作。\n"
        core_text = json.dumps(core, ensure_ascii=False)
        ext_text = json.dumps(extended, ensure_ascii=False)
        budget = max(800, int(self.config.get("prompt_max_chars", 4000)))
        drop_order = ["nearby_locations", "warehouse", "prices", "nearby_agents", "memories"]
        while (len(header) + len(actions) + len(core_text) + len(ext_text) > budget
               and drop_order):
            extended.pop(drop_order.pop(0), None)
            ext_text = json.dumps(extended, ensure_ascii=False)
        fixed = len(header) + len(actions)
        core_room = max(200, int((budget - fixed) * 0.65))
        if len(core_text) > core_room:
            core_text = core_text[:core_room] + "…（按预算截断）"
        ext_room = max(0, budget - fixed - len(core_text))
        if len(ext_text) > ext_room:
            ext_text = (ext_text[:ext_room] + "…") if ext_room > 0 else ""
        return (
            f"{header}\n可选操作及后果：\n{actions}\n"
            f"核心感知：{core_text}\n扩展感知：{ext_text}"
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
        if "think" in self.config:
            payload["think"] = bool(self.config["think"])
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
        data = self._extract_json(text)
        action = str(data.get("action", "")).strip().lower()
        valid_actions = {item["key"] for item in perception.available_actions}
        if action not in valid_actions:
            raise ValueError(f"模型返回了无效操作: {action}")

        target = data.get("target")
        target = None if target in (None, "", "null") else str(target).strip()
        if target:
            valid_targets = {item["key"] for item in perception.nearby_locations}
            valid_targets.update(str(item["id"]) for item in perception.available_targets)
            for key in ("work_location", "hobby_location"):
                value = perception.environment.get(key)
                if value:
                    valid_targets.add(str(value))
            if target not in valid_targets:
                target = None

        metadata: Dict[str, Any] = {"model": self.model, "ollama": True}
        if str(data.get("text") or "").strip():
            metadata["text"] = str(data["text"]).strip()[:240]
        if str(data.get("place") or "").strip():
            metadata["place"] = str(data["place"]).strip()[:40]
        if action == "govern":
            priority = str(data.get("priority", "")).strip().lower()
            if priority not in GOVERNANCE_LABELS:
                current = (perception.environment.get("governance_order") or {}).get(
                    "priority", "growth"
                )
                priority = current if current in GOVERNANCE_LABELS else "growth"
            target = priority
            metadata["order"] = {
                "priority": priority, "label": GOVERNANCE_LABELS[priority],
                "reason": str(data.get("reason", ""))[:160] or "模型未说明原因",
                "tick": perception.tick,
            }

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
            metadata=metadata,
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

    def _social_call(self, prompt: str, tick: int, kind: str) -> Dict[str, Any]:
        response = self._call(prompt)
        data = self._extract_json(response["content"])
        return {
            **data,
            "accept": bool(data.get("accept", False)),
            "priority": str(data.get("priority", "")),
            "reason": str(data.get("reason", ""))[:160] or "模型未说明原因",
            "confidence": data.get("confidence"),
            "thinking": str(response.get("thinking", ""))[:8000],
        }

    def _social_fallback(self, decision: Decision, reason: str) -> Decision:
        decision.reason = f"[Ollama回退/{self.model}] {reason[:100]}；{decision.reason}"
        decision.metadata = {
            **decision.metadata,
            "model": self.model, "ollama": False, "fallback": reason[:100],
            "fallback_soul": self.fallback_name,
        }
        return decision

    def marriage_decision(self, me: Dict[str, Any], other: Dict[str, Any]) -> Decision:
        tick = int(me.get("tick", 0))
        if tick < self._marriage_disabled_until:
            return self._social_fallback(
                super().marriage_decision(me, other), "Ollama 社交决策冷却中"
            )
        prompt = (
            "你是小镇居民，正在考虑是否愿意与对方结为伴侣。\n"
            "只输出合法 JSON：{\"accept\": true 或 false, \"reason\": \"简短原因\", "
            "\"confidence\": 0到1}。请结合性格、心情、财富与已有关系史判断。\n"
            f"你：{json.dumps(me, ensure_ascii=False)}\n"
            f"对方：{json.dumps(other, ensure_ascii=False)}\n"
        )
        try:
            result = self._social_call(prompt, tick, "marriage")
            try:
                confidence = float(result["confidence"])
            except (TypeError, ValueError):
                confidence = 0.8
            return Decision(
                "marry" if result["accept"] else "decline",
                reason=result["reason"], confidence=confidence,
                metadata={"model": self.model, "ollama": True,
                          "thinking": result["thinking"]},
            )
        except Exception as exc:
            self._marriage_disabled_until = tick + self._marriage_cooldown_ticks
            return self._social_fallback(super().marriage_decision(me, other), str(exc))

    def birth_decision(self, me: Dict[str, Any], partner: Dict[str, Any],
                       context: Dict[str, Any]) -> Decision:
        tick = int(me.get("tick", 0))
        if tick < self._marriage_disabled_until:
            return self._social_fallback(
                super().birth_decision(me, partner, context), "Ollama 社交决策冷却中"
            )
        prompt = (
            "你是小镇居民，正在与伴侣考虑是否要孩子。\n"
            "只输出合法 JSON：{\"accept\": true 或 false, \"reason\": \"简短原因\", "
            "\"confidence\": 0到1}。请结合双方年龄、住所、食物与财富判断。\n"
            f"你：{json.dumps(me, ensure_ascii=False)}\n"
            f"伴侣：{json.dumps(partner, ensure_ascii=False)}\n"
            f"家庭条件：{json.dumps(context, ensure_ascii=False)}\n"
        )
        try:
            result = self._social_call(prompt, tick, "birth")
            try:
                confidence = float(result["confidence"])
            except (TypeError, ValueError):
                confidence = 0.8
            return Decision(
                "birth" if result["accept"] else "delay",
                reason=result["reason"], confidence=confidence,
                metadata={"model": self.model, "ollama": True,
                          "thinking": result["thinking"]},
            )
        except Exception as exc:
            self._marriage_disabled_until = tick + self._marriage_cooldown_ticks
            return self._social_fallback(
                super().birth_decision(me, partner, context), str(exc)
            )

    def govern_decision(self, me: Dict[str, Any], context: Dict[str, Any]) -> Decision:
        tick = int(me.get("tick", 0))
        if tick < self._marriage_disabled_until:
            return self._social_fallback(
                super().govern_decision(me, context), "Ollama 社交决策冷却中"
            )
        prompt = (
            "你是小镇镇长。唯一目标是让人口越来越多、死亡越来越少。\n"
            "从 priority 中选一个：relief（救灾减亡）、food（保障粮食）、"
            "birth（鼓励生育）、growth（发展人口）。\n"
            "只输出合法 JSON：{\"priority\": \"...\", \"reason\": \"简短原因\", "
            "\"confidence\": 0到1}。\n"
            f"你：{json.dumps(me, ensure_ascii=False)}\n"
            f"镇情：{json.dumps(context, ensure_ascii=False)}\n"
        )
        try:
            result = self._social_call(prompt, tick, "govern")
            priority = str(result.get("priority", "")).strip().lower()
            if priority not in GOVERNANCE_LABELS:
                raise ValueError(f"无效镇务优先级: {priority}")
            try:
                confidence = float(result["confidence"])
            except (TypeError, ValueError):
                confidence = 0.85
            order = {
                "priority": priority, "label": GOVERNANCE_LABELS[priority],
                "reason": result["reason"], "tick": tick,
                "mayor_id": int(me.get("id", 0)),
            }
            return Decision(
                "govern", target=priority, reason=result["reason"],
                confidence=confidence,
                metadata={"model": self.model, "ollama": True,
                          "order": order, "thinking": result["thinking"]},
            )
        except Exception as exc:
            self._marriage_disabled_until = tick + self._marriage_cooldown_ticks
            return self._social_fallback(super().govern_decision(me, context), str(exc))

    def dialogue_decision(self, me: Dict[str, Any], other: Dict[str, Any],
                          context: Dict[str, Any]) -> Decision:
        tick = int(me.get("tick", 0))
        if tick < self._social_disabled_until:
            return self._social_fallback(
                super().dialogue_decision(me, other, context), "Ollama 对话冷却中"
            )
        prompt = (
            "你是小镇居民，正在和对方闲聊。说一句自然、简短、符合你性格的话。\n"
            "只输出合法 JSON：{\"text\": \"你说的话\", \"reason\": \"简短原因\", "
            "\"confidence\": 0到1}。\n"
            "请结合双方关系、心情、最近对话和当前情境，让对话有延续感。\n"
            f"你：{json.dumps(me, ensure_ascii=False)}\n"
            f"对方：{json.dumps(other, ensure_ascii=False)}\n"
            f"情境：{json.dumps(context, ensure_ascii=False)}\n"
        )
        try:
            result = self._social_call(prompt, tick, "dialogue")
            text = str(result.get("text") or "").strip()[:240]
            if not text:
                raise ValueError("模型没有给出对话内容")
            return Decision(
                "talk", target=str(other.get("id", "")), reason=result["reason"],
                metadata={"text": text, "model": self.model, "ollama": True,
                          "thinking": result["thinking"]},
            )
        except Exception as exc:
            self._social_disabled_until = tick + self._marriage_cooldown_ticks
            return self._social_fallback(
                super().dialogue_decision(me, other, context), str(exc)
            )

    def plan_decision(self, me: Dict[str, Any], context: Dict[str, Any]) -> Decision:
        tick = int(me.get("tick", 0))
        if tick < self._social_disabled_until:
            return self._social_fallback(
                super().plan_decision(me, context), "Ollama 计划冷却中"
            )
        per = max(1, int(context.get("steps_per_horizon", 3)))
        allowed = list(context.get("available_actions") or [])
        targets = list(context.get("available_targets") or [])
        prompt = (
            "你是小镇居民，请根据自己的状态、关系与镇务制定短中长期行动步骤。\n"
            f"每个阶段最多 {per} 步，总共不超过 {per * 3} 步。\n"
            "只输出合法 JSON：{\"steps\": ["
            "{\"horizon\":\"short/mid/long\",\"action\":\"动作key\","
            "\"target\":\"地点key或附近居民数字id\",\"text\":\"要说的话\","
            "\"reason\":\"简短原因\"}]}。\n"
            f"action 必须从这些 key 中选：{json.dumps(allowed, ensure_ascii=False)}。\n"
            f"附近可交谈对象：{json.dumps(targets, ensure_ascii=False)}。\n"
            f"你：{json.dumps(me, ensure_ascii=False)}\n"
            f"情境：{json.dumps(context, ensure_ascii=False)}\n"
        )
        try:
            result = self._social_call(prompt, tick, "plan")
            raw = result.get("steps") or []
            if isinstance(raw, dict):
                raw = [
                    {**item, "horizon": horizon}
                    for horizon, items in raw.items() for item in (items or [])
                ]
            steps = []
            for item in raw:
                if not isinstance(item, dict):
                    continue
                action = str(item.get("action") or "").strip().lower()
                if allowed and action not in allowed:
                    continue
                steps.append({
                    "horizon": str(item.get("horizon") or "short").strip()[:12],
                    "action": action,
                    "target": str(item.get("target") or "").strip()[:40],
                    "text": str(item.get("text") or "").strip()[:240],
                    "reason": str(item.get("reason") or "").strip()[:160],
                })
            if not steps:
                raise ValueError("模型没有给出有效计划步骤")
            return Decision(
                "plan", reason=f"Ollama 制定 {len(steps)} 步计划。",
                metadata={
                    "steps": steps[:per * 3], "model": self.model, "ollama": True,
                    "thinking": result["thinking"],
                },
            )
        except Exception as exc:
            self._social_disabled_until = tick + self._marriage_cooldown_ticks
            return self._social_fallback(super().plan_decision(me, context), str(exc))

    def appointment_decision(self, me: Dict[str, Any], other: Dict[str, Any],
                             context: Dict[str, Any]) -> Decision:
        tick = int(me.get("tick", 0))
        if tick < self._social_disabled_until:
            return self._social_fallback(
                super().appointment_decision(me, other, context), "Ollama 邀约冷却中"
            )
        prompt = (
            "你是小镇居民，对方邀请你之后在某个场所见面。\n"
            "只输出合法 JSON：{\"accept\": true 或 false, \"text\": \"你的回复\", "
            "\"reason\": \"简短原因\", \"confidence\": 0到1}。\n"
            f"你：{json.dumps(me, ensure_ascii=False)}\n"
            f"对方：{json.dumps(other, ensure_ascii=False)}\n"
            f"邀约：{json.dumps(context, ensure_ascii=False)}\n"
        )
        try:
            result = self._social_call(prompt, tick, "appointment")
            text = str(result.get("text") or "").strip()[:240]
            return Decision(
                "meet" if result["accept"] else "decline",
                target=str(other.get("id", "")), reason=result["reason"],
                metadata={"text": text, "model": self.model, "ollama": True,
                          "thinking": result["thinking"]},
            )
        except Exception as exc:
            self._social_disabled_until = tick + self._marriage_cooldown_ticks
            return self._social_fallback(
                super().appointment_decision(me, other, context), str(exc)
            )
