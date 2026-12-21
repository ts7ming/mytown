"""人物认知层：可执行操作、可感知信息、决策结果与“灵魂”接口。"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, List, Optional


@dataclass
class ActionDef:
    """一个人物在当前世界中可以执行的操作。"""

    key: str
    label: str
    kind: str
    behavior: Optional[str] = None
    location: Optional[str] = None
    description: str = ""
    requires: Optional[str] = None
    consumes: Optional[str] = None
    effects: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Perception:
    """人物做决定时能够知道的全部信息。"""

    tick: int
    season: str
    weather: str
    self_state: Dict[str, Any]
    location: Dict[str, Any]
    nearby_locations: List[Dict[str, Any]]
    nearby_agents: List[Dict[str, Any]]
    relationships: Dict[str, Any]
    environment: Dict[str, Any]
    available_actions: List[Dict[str, Any]]
    memory: List[Dict[str, Any]] = field(default_factory=list)
    persona: str = ""
    relation_history: List[Dict[str, Any]] = field(default_factory=list)
    place_familiarity: List[Dict[str, Any]] = field(default_factory=list)
    memories: List[Dict[str, Any]] = field(default_factory=list)
    conversations: List[Dict[str, Any]] = field(default_factory=list)
    appointments: List[Dict[str, Any]] = field(default_factory=list)
    game_time: str = ""
    available_targets: List[Dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def core_dict(self) -> Dict[str, Any]:
        """核心感知：每次决策都必须进入提示词，长度稳定。"""
        return {
            "tick": self.tick, "season": self.season, "weather": self.weather,
            "game_time": self.game_time, "persona": self.persona,
            "self": {
                key: self.self_state.get(key)
                for key in ("name", "profession_label", "gender", "age", "hunger", "mood",
                            "personality", "hobby", "preference", "gold", "house_id")
            },
            "location": self.location.get("label"),
            "relationships": self.relationships,
            "relation_history": self.relation_history[:3],
            "place_familiarity": self.place_familiarity[:3],
            "situation": {
                key: self.environment.get(key)
                for key in ("goals", "mayor_name", "is_mayor", "governance_order",
                            "govern_due", "project", "food", "own_food", "house_food", "shared_food",
                            "affordable_food", "house_label", "arrived", "work_location",
                            "hobby_location", "travel_target", "weather_effects",
                            "season_effects")
                            },
                            "recent_conversation": self.conversations[:2],
                            "appointments": self.appointments[:2],
            "actions": self.available_actions,
        }

    def extended_dict(self, max_memories: int = 6) -> Dict[str, Any]:
        """扩展感知：按预算裁剪，不影响核心决策信息。"""
        return {
            "nearby_locations": self.nearby_locations[:4],
            "nearby_agents": self.nearby_agents[:4],
            "warehouse": self.environment.get("warehouse", [])[:8],
            "prices": self.environment.get("prices", [])[:8],
            "memories": self.memories[:max_memories],
            "conversations": self.conversations[:max_memories],
            "available_targets": self.available_targets[:6],
        }


@dataclass
class Decision:
    """灵魂对人物下一步行动的裁决。"""

    action: str
    target: Optional[str] = None
    reason: str = ""
    confidence: float = 1.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


def rule_marriage_decision(me: Dict[str, Any], other: Dict[str, Any]) -> Decision:
    """默认择偶评分：性格、心情、技能、财富与关系史共同决定。"""
    traits_a = me.get("traits") or {}
    traits_b = other.get("traits") or {}
    rel = me.get("relation") or {}
    score = 0.42
    mood = (float(me.get("mood", 50)) + float(other.get("mood", 50))) / 2
    score += 0.12 if mood >= 55 else -0.12 if mood < 25 else 0
    score += 0.06 if abs(int(me.get("age", 0)) - int(other.get("age", 0))) <= 30 else -0.04
    gap = abs(float(me.get("gold", 0)) - float(other.get("gold", 0)))
    score += 0.09 * max(0, 1 - gap / 200)
    score += 0.10 * (traits_a.get("友善", 0) + traits_b.get("友善", 0)) / 2
    score += 0.05 if (traits_a.get("谨慎", 0) + traits_b.get("谨慎", 0)) / 2 > 0.4 else 0
    score += 0.03 if me.get("personality") == other.get("personality") else 0.05
    score += max(-0.10, min(0.10, float(rel.get("affinity", 0)) / 200))
    score += 0.04 if me.get("profession") != other.get("profession") else 0
    threshold = float(me.get("marriage_threshold", 0.55))
    accept = score >= threshold
    return Decision(
        "marry" if accept else "decline",
        reason=(f"择偶评分 {score:.2f}（门槛 {threshold:.2f}）："
                f"性格{me.get('personality')}/{other.get('personality')}，"
                f"心情{round(mood)}，财富差{round(gap)}，"
                f"好感{round(float(rel.get('affinity', 0)), 1)}。"),
        confidence=min(1.0, abs(score - threshold) + 0.5),
    )


def rule_birth_decision(me: Dict[str, Any], partner: Dict[str, Any],
                        context: Dict[str, Any]) -> Decision:
    """默认生育评分：储备、住所、年龄、心情与财富共同决定。"""
    score = 0.35
    score += 0.18 if context.get("has_home") else -0.20
    score += 0.15 if context.get("food_available") else -0.25
    score += 0.10 if float(me.get("mood", 50)) >= 60 else -0.08
    score += 0.08 if float(me.get("gold", 0)) >= 60 else -0.06
    age = int(me.get("age", 0))
    score += 0.06 if 80 <= age <= 300 else -0.04
    threshold = float(context.get("birth_threshold", 0.55))
    accept = score >= threshold
    return Decision(
        "birth" if accept else "delay",
        reason=(f"生育评分 {score:.2f}（门槛 {threshold:.2f}）："
                f"住所{'有' if context.get('has_home') else '无'}，"
                f"食物储备{'足' if context.get('food_available') else '不足'}，"
                f"心情{round(float(me.get('mood', 50)))}。"
                + ("决定生育。" if accept else "暂缓生育。")),
        confidence=min(1.0, abs(score - threshold) + 0.5),
    )


GOVERNANCE_LABELS = {
    "relief": "救灾减亡",
    "food": "保障粮食",
    "birth": "鼓励生育",
    "growth": "发展人口",
}


def rule_govern_decision(me: Dict[str, Any], context: Dict[str, Any]) -> Decision:
    """默认镇务：先减少死亡，再保障粮食，最后扩张人口。"""
    population = int(context.get("population", 0))
    goal = int(context.get("goal", 0))
    hungry = int(context.get("hungry", 0))
    hungry_alert = int(context.get("hungry_alert", 2))
    deaths = int(context.get("deaths", 0))
    food = int(context.get("food", 0))
    food_alert = int(context.get("food_alert", 10))

    if deaths > 0 or hungry >= max(hungry_alert, population // 4):
        priority, reason = "relief", (
            f"近段死亡 {deaths} 人、饥饿者 {hungry} 人，先减少死亡。"
        )
    elif food < food_alert:
        priority, reason = "food", (
            f"全镇食物仅 {food}，低于警戒 {food_alert}，先保障粮食。"
        )
    elif population < goal:
        priority, reason = "birth", (
            f"人口 {population} 未达目标 {goal}，鼓励婚育与家庭储备。"
        )
    else:
        priority, reason = "growth", (
            f"人口 {population} 已达目标 {goal}，维持持续增长与风险预防。"
        )

    order = {
        "priority": priority, "label": GOVERNANCE_LABELS[priority],
        "reason": reason, "tick": int(context.get("tick", 0)),
        "mayor_id": int(me.get("id", 0)),
    }
    return Decision(
        "govern", target=priority, reason=reason,
        confidence=0.85, metadata={"order": order, "soul": "rule"},
    )


def rule_plan_decision(me: Dict[str, Any], context: Dict[str, Any]) -> Decision:
    """默认计划集：按短/中/长期生成可逐步执行的动作序列。"""
    steps: List[Dict[str, Any]] = []
    allowed = set(context.get("available_actions") or [])
    targets = context.get("available_targets") or []
    per = max(1, int(context.get("steps_per_horizon", 3)))
    name = str(me.get("name", "居民"))

    def add(horizon: str, action: str, target: Any, text: str, reason: str) -> None:
        if allowed and action not in allowed:
            return
        if len([s for s in steps if s["horizon"] == horizon]) >= per:
            return
        steps.append({
            "horizon": horizon, "action": action,
            "target": str(target) if target is not None else "",
            "text": text, "reason": reason,
        })

    other = targets[0] if targets else None
    for _ in range(per):
        add("short", "eat", "", "先吃点东西，保持体力。", "短期目标：避免饥饿。")
        add("short", "work", context.get("work_location"), "", "短期目标：完成本职工作。")
        add("short", "hobby", context.get("hobby_location"), "", "短期目标：恢复心情。")
    for _ in range(per):
        if other:
            add("mid", "talk", other["id"], f"{other['name']}，最近过得怎么样？",
                "中期目标：维护邻里关系。")
            add("mid", "gift", other["id"], "", "中期目标：用赠礼增进感情。")
        add("mid", "meet", other["id"] if other else "", "", "中期目标：与邻居约定碰面。")
    for _ in range(per):
        add("long", "move", "market", "", "长期目标：多去公共场所活动。")
        add("long", "work", context.get("work_location"), "", "长期目标：积累财富与技能。")
        add("long", "meet", other["id"] if other else "", "", "长期目标：建立稳定社交圈。")
    if not steps:
        steps.append({
            "horizon": "short", "action": "idle", "target": "", "text": "",
            "reason": f"{name} 暂时没有可执行的目标。",
        })
    return Decision(
        "plan", reason=f"为{name}制定短中长期计划，共 {len(steps)} 步。",
        metadata={"steps": steps, "soul": "rule"},
    )


def rule_dialogue_decision(me: Dict[str, Any], other: Dict[str, Any],
                           context: Dict[str, Any]) -> Decision:
    """默认闲聊：根据关系、心情和当前情境生成一句话。"""
    affinity = float((me.get("relation") or {}).get("affinity", 0))
    mood = float(me.get("mood", 50))
    name = str(other.get("name", "邻居"))
    if affinity >= 60:
        text = f"{name}，好久不见，最近一切都好吗？"
    elif affinity <= -20:
        text = f"{name}，我们得聊聊之前那件事。"
    elif mood < 30:
        text = f"{name}，今天我有点累，先歇会儿。"
    else:
        topic = context.get("topic") or "天气"
        text = f"{name}，今天的{topic}真不错，你也在忙吗？"
    return Decision("talk", target=str(other.get("id", "")),
                    reason=f"与{name}闲聊，当前心情 {round(mood)}。",
                    metadata={"text": text, "soul": "rule"})


def rule_appointment_decision(me: Dict[str, Any], other: Dict[str, Any],
                              context: Dict[str, Any]) -> Decision:
    """默认邀约：在约定地点碰面。"""
    name = str(other.get("name", "邻居"))
    place = str(context.get("place") or "market")
    text = f"{name}，我们约个时间在{place}碰面吧。"
    return Decision("meet", target=str(other.get("id", "")),
                    reason=f"邀请{name}在{place}见面。",
                    metadata={"text": text, "place": place, "soul": "rule"})


class Soul(ABC):
    """人物行动的“灵魂”接口。

    接入本地大模型时，只需实现 `decide`：读取 `Perception`，返回 `Decision`。
    """

    name = "base"

    def __init__(self, agent_id: Optional[int] = None, memory_size: int = 20,
                 config: Optional[Dict[str, Any]] = None):
        self.agent_id = agent_id
        self.memory_size = max(0, int(memory_size))
        self.config: Dict[str, Any] = dict(config or {})
        self.memory: List[Dict[str, Any]] = []

    def observe(self, perception: Perception) -> None:
        """可选观察钩子，用于持续记忆或情绪累积。"""

    def remember(self, perception: Perception, decision: Decision) -> None:
        if not self.memory_size:
            return
        thinking = str(decision.metadata.get("thinking", ""))
        metadata = {k: v for k, v in decision.metadata.items() if k != "thinking"}
        self.memory.append({
            "tick": perception.tick,
            "hunger": round(float(perception.self_state.get("hunger", 0)), 2),
            "mood": round(float(perception.self_state.get("mood", 0)), 2),
            "action": decision.action,
            "target": decision.target,
            "reason": decision.reason,
            "thinking": thinking[:4000],
            "metadata": metadata,
        })
        if len(self.memory) > self.memory_size:
            del self.memory[:-self.memory_size]

    def marriage_decision(self, me: Dict[str, Any], other: Dict[str, Any]) -> Decision:
        """择偶也交给灵魂裁决；默认使用评分规则。"""
        return rule_marriage_decision(me, other)

    def birth_decision(self, me: Dict[str, Any], partner: Dict[str, Any],
                       context: Dict[str, Any]) -> Decision:
        decision = rule_birth_decision(me, partner, context)
        decision.metadata = {"soul": self.name}
        return decision

    def govern_decision(self, me: Dict[str, Any], context: Dict[str, Any]) -> Decision:
        """镇长发布镇务指令；默认以人口增长和减少死亡为目标。"""
        decision = rule_govern_decision(me, context)
        decision.metadata = {**decision.metadata, "soul": self.name}
        return decision

    def plan_decision(self, me: Dict[str, Any], context: Dict[str, Any]) -> Decision:
        """制定短中长期计划；Ollama 灵魂可覆盖以生成个性化计划集。"""
        return rule_plan_decision(me, context)

    def dialogue_decision(self, me: Dict[str, Any], other: Dict[str, Any],
                          context: Dict[str, Any]) -> Decision:
        """社交对话；大模型灵魂可覆盖此接口生成个性化台词。"""
        return rule_dialogue_decision(me, other, context)

    def appointment_decision(self, me: Dict[str, Any], other: Dict[str, Any],
                             context: Dict[str, Any]) -> Decision:
        """邀约共同赴某地；默认使用规则模板。"""
        return rule_appointment_decision(me, other, context)

    @abstractmethod
    def decide(self, perception: Perception) -> Decision:
        raise NotImplementedError


_SOUL_FACTORIES: Dict[str, Callable[..., Soul]] = {}


def register_soul(name: str):
    """注册一种新的灵魂实现。"""

    def decorator(cls: Callable[..., Soul]) -> Callable[..., Soul]:
        _SOUL_FACTORIES[name] = cls
        return cls

    return decorator


def build_soul(name: str, **kwargs: Any) -> Soul:
    factory = _SOUL_FACTORIES.get(name)
    if not factory:
        raise KeyError(f"未知灵魂: {name}，可选: {', '.join(soul_names())}")
    return factory(**kwargs)


def soul_names() -> List[str]:
    return sorted(_SOUL_FACTORIES)
