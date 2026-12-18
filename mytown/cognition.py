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

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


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
