"""世界引擎：只编排三层灵魂的感知/生成/落盘与几何约束，不实现任何社会规则。"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

from .llm import LLMClient, LLMResult
from .settings import Settings
from .souls import MayorSoul, ResidentSoul, WorldSoul
from .state import (
    _as_list,
    _coord,
    _num,
    find_passable_near,
    is_passable,
    normalize_state,
    path_between,
)
from .store import Store


class Engine:
    def __init__(self, settings: Settings, store: Store, client: Optional[LLMClient] = None):
        self.settings = settings
        self.store = store
        self.client = client or LLMClient(settings)
        self.world_soul = WorldSoul()
        self.mayor_soul = MayorSoul()
        self.resident_soul = ResidentSoul()
        saved_model = store.get_meta("model")
        if saved_model:
            settings.set_model(saved_model)
        raw = store.load_state()
        self.state: Optional[Dict[str, Any]] = normalize_state(raw, settings) if raw else None
        self.phase = "ready" if self.state else "unborn"
        self.error = ""
        self.last_tick_seconds = 0.0
        self._resident_cursor = 0

    def _log_thought(self, tick: int, soul: str, agent: str, result: LLMResult) -> None:
        thought = str(result.data.get("thought") or result.data.get("narrative") or "")[:2000]
        self.store.add_thought(tick, soul, agent, result.model, result.seconds, thought, result.raw)

    def _append_event(self, state: Dict[str, Any], who: Any, action: Any, detail: Any) -> None:
        state["events"].append({
            "id": len(state["events"]) + 1,
            "tick": state["tick"],
            "who": str(who or "")[:40],
            "action": str(action or "")[:40],
            "detail": str(detail or "")[:600],
        })
        state["events"] = state["events"][-200:]

    def _append_dialogue(self, state: Dict[str, Any], speaker: Any,
                         listener: Any, text: Any) -> None:
        text = str(text or "").strip()
        if not text:
            return
        state["dialogues"].append({
            "id": len(state["dialogues"]) + 1,
            "tick": state["tick"],
            "speaker": str(speaker or "")[:40],
            "listener": str(listener or "")[:40],
            "text": text[:600],
        })
        state["dialogues"] = state["dialogues"][-120:]

    def _next_id(self, rows: List[Dict[str, Any]]) -> int:
        return max((_coord(r.get("id"), 0) for r in rows), default=0) + 1

    def generate_world(self, keyword: str) -> Dict[str, Any]:
        keyword = str(keyword or "").strip()[:40]
        if not keyword:
            raise ValueError("请输入世界关键词")
        self.phase = "generating"
        self.error = ""
        try:
            result = self.world_soul.generate(keyword, self.client, self.settings)
            raw = copy.deepcopy(result.data)
            raw["keyword"] = keyword
            raw["places"] = []
            raw["projects"] = []
            raw["events"] = []
            raw["dialogues"] = []
            raw["intents"] = []
            mayor = raw.pop("mayor")
            mayor["id"] = 1
            mayor["is_mayor"] = True
            mayor["is_user"] = False
            mayor["role"] = "镇长"
            raw["agents"] = [mayor]
            state = normalize_state(raw, self.settings)
            mx, my = state["agents"][0]["x"], state["agents"][0]["y"]
            ux, uy = find_passable_near(state, mx + 1, my)
            state["agents"].append({
                "id": 2, "name": "你", "role": "化身", "bio": "用户化身，可自由移动并与居民交谈。",
                "x": ux, "y": uy, "target_x": ux, "target_y": uy,
                "task": "探索世界", "action": "", "thought": "", "mood": 80,
                "color": "#cf222e", "is_mayor": False, "is_user": True, "memory": [],
            })
            for agent in state["agents"]:
                if not agent["is_user"]:
                    agent["x"], agent["y"] = find_passable_near(state, agent["x"], agent["y"])
                    agent["target_x"], agent["target_y"] = agent["x"], agent["y"]
            state["events"] = []
            self._append_event(state, "世界之魂", "创世",
                               f"关键词「{keyword}」化作 {state['name']}：{state['summary'][:180]}")
            self._log_thought(0, "world", "世界之魂", result)
            self.state = state
            self.store.save_state(state)
            self.phase = "ready"
            self._resident_cursor = 0
            return state
        except Exception as exc:
            self.phase = "error"
            self.error = str(exc)[:300]
            raise

    def _apply_mayor(self, state: Dict[str, Any], data: Dict[str, Any]) -> None:
        climate = state["climate"]
        if data.get("season"):
            climate["season"] = str(data["season"])[:20]
        if data.get("weather"):
            climate["weather"] = str(data["weather"])[:20]
        if data.get("climate_rules"):
            climate["rules"] = str(data["climate_rules"])[:1500]
        if data.get("summary"):
            state["summary"] = str(data["summary"])[:4000]
        if data.get("directive"):
            state["directive"] = str(data["directive"])[:1000]

        sim = self.settings.simulation
        recruit_cap = int(sim.get("max_recruits_per_tick", 2))
        place_cap = int(sim.get("max_new_places_per_tick", 3))
        w = state["map"]["width"]
        h = state["map"]["height"]
        mayor = next((a for a in state["agents"] if a.get("is_mayor")), state["agents"][0] if state["agents"] else None)
        spawn_x = mayor["x"] if mayor else w // 2
        spawn_y = mayor["y"] if mayor else h // 2

        for item in _as_list(data.get("recruits"))[:recruit_cap]:
            if not item.get("name"):
                continue
            x, y = find_passable_near(state, _coord(item.get("x"), spawn_x), _coord(item.get("y"), spawn_y))
            state["agents"].append({
                "id": self._next_id(state["agents"]),
                "name": str(item["name"])[:40],
                "role": str(item.get("role") or "居民")[:40],
                "bio": str(item.get("bio") or "")[:600],
                "x": x, "y": y, "target_x": x, "target_y": y,
                "task": "", "action": "", "thought": "", "mood": 65,
                "color": str(item.get("color") or "#8250df"),
                "is_mayor": False, "is_user": False, "memory": [],
            })
            self._append_event(state, item["name"], "加入", f"受镇长招募，成为{item.get('role') or '居民'}")

        for item in _as_list(data.get("assignments")):
            agent = next((a for a in state["agents"] if a["id"] == _coord(item.get("agent_id"), -1)), None)
            if agent and not agent.get("is_user"):
                if item.get("role"):
                    agent["role"] = str(item["role"])[:40]
                if item.get("task"):
                    agent["task"] = str(item["task"])[:160]

        for item in _as_list(data.get("places"))[:place_cap]:
            label = str(item.get("label") or item.get("kind") or "").strip()
            if not label:
                continue
            if any(p.get("label") == label for p in state["places"]):
                continue
            x, y = find_passable_near(state, _coord(item.get("x"), spawn_x), _coord(item.get("y"), spawn_y))
            state["places"].append({
                "id": self._next_id(state["places"]),
                "kind": str(item.get("kind") or "场所")[:40],
                "label": label[:40],
                "desc": str(item.get("desc") or "")[:300],
                "color": str(item.get("color") or "#8250df"),
                "x": x, "y": y,
            })
            self._append_event(state, mayor["name"] if mayor else "镇长", "建成", f"{label} @({x},{y})")

        for item in _as_list(data.get("projects")):
            label = str(item.get("label") or "").strip()
            if not label:
                continue
            project = next((p for p in state["projects"] if p.get("label") == label), None)
            if project is None:
                x, y = find_passable_near(state, _coord(item.get("x"), spawn_x), _coord(item.get("y"), spawn_y))
                project = {"id": self._next_id(state["projects"]), "label": label[:60],
                           "x": x, "y": y, "status": "active", "progress": 0}
                state["projects"].append(project)
            project["status"] = str(item.get("status") or project["status"])[:20]
            project["progress"] = max(0, min(100, _num(item.get("progress"), project["progress"])))

        for item in _as_list(data.get("resources")):
            op = str(item.get("op") or "update").lower()
            if op == "add":
                x, y = find_passable_near(state, _coord(item.get("x"), spawn_x), _coord(item.get("y"), spawn_y))
                state["resources"].append({
                    "id": self._next_id(state["resources"]),
                    "kind": str(item.get("kind") or "资源")[:40],
                    "item": str(item.get("item") or "物产")[:40],
                    "amount": max(0, _num(item.get("amount"), 5)),
                    "x": x, "y": y,
                    "color": str(item.get("color") or "#2da44e"),
                    "desc": str(item.get("desc") or "")[:200],
                })
            elif op == "remove":
                rid = _coord(item.get("id"), -1)
                state["resources"] = [r for r in state["resources"] if r["id"] != rid]
            else:
                rid = _coord(item.get("id"), -1)
                node = next((r for r in state["resources"] if r["id"] == rid), None)
                if node:
                    if item.get("amount") is not None:
                        node["amount"] = max(0, _num(item.get("amount"), node["amount"]))
                    for key in ("kind", "item", "desc", "color"):
                        if item.get(key):
                            node[key] = str(item[key])[:200]

        for item in _as_list(data.get("animals")):
            kind = str(item.get("kind") or "").strip()
            if not kind:
                continue
            x, y = find_passable_near(state, _coord(item.get("x"), spawn_x), _coord(item.get("y"), spawn_y))
            if not any(a.get("kind") == kind and a["x"] == x and a["y"] == y for a in state["animals"]):
                state["animals"].append({
                    "id": self._next_id(state["animals"]), "kind": kind[:40],
                    "x": x, "y": y, "color": str(item.get("color") or "#8a6d3b"),
                })

        for item in _as_list(data.get("relations")):
            if not (item.get("a") and item.get("b")):
                continue
            signature = (str(item["a"]), str(item["b"]), str(item.get("type", "")))
            if not any((r.get("a"), r.get("b"), r.get("type")) == signature for r in state["relations"]):
                state["relations"].append({
                    "a": signature[0][:40], "b": signature[1][:40],
                    "type": signature[2][:30], "detail": str(item.get("detail") or "")[:120],
                })
        state["relations"] = state["relations"][-60:]

        if data.get("narrative"):
            self._append_event(state, mayor["name"] if mayor else "镇长", "镇务", data["narrative"])
        for item in _as_list(data.get("events"))[:8]:
            self._append_event(state, item.get("who") or "世界", item.get("action") or "发生", item.get("detail") or "")
        for item in _as_list(data.get("dialogues"))[:6]:
            self._append_dialogue(state, item.get("speaker"), item.get("listener"), item.get("text"))

        for intent in state["intents"]:
            if intent.get("status") == "pending":
                intent["status"] = "done"
        state["intents"] = state["intents"][-40:]

    def _apply_resident(self, state: Dict[str, Any], agent: Dict[str, Any],
                        data: Dict[str, Any]) -> None:
        for key in ("thought", "action", "task"):
            if data.get(key):
                agent[key] = str(data[key])[:600 if key == "thought" else 160]
        if data.get("mood") is not None:
            agent["mood"] = max(0, min(100, _num(data["mood"], agent["mood"])))
        tx = _coord(data.get("target_x"), agent["x"])
        ty = _coord(data.get("target_y"), agent["y"])
        tx, ty = find_passable_near(state, tx, ty)
        agent["target_x"], agent["target_y"] = tx, ty
        memory = str(data.get("memory") or "").strip()[:200]
        if memory and memory not in agent["memory"]:
            agent["memory"] = (agent["memory"] + [memory])[-12:]
        if data.get("dialogue"):
            self._append_dialogue(state, agent["name"], data.get("listener") or "众人", data["dialogue"])

    def _advance_geometry(self, state: Dict[str, Any]) -> None:
        """按居民选择的目标移动一格并推进展示时钟；不涉及任何社会规则。"""
        for agent in state["agents"]:
            target = (_coord(agent.get("target_x"), agent["x"]),
                      _coord(agent.get("target_y"), agent["y"]))
            current = (_coord(agent.get("x"), 0), _coord(agent.get("y"), 0))
            if current != target:
                path = path_between(state, current, target)
                if len(path) > 1:
                    agent["x"], agent["y"] = path[1]
        sim = self.settings.simulation
        minutes = max(1, int(sim.get("minutes_per_tick", 5)))
        total = state["tick"] * minutes
        hour = (int(sim.get("start_hour", 8)) + total // 60) % 24
        minute = total % 60
        day = total // (60 * 24) + 1
        state["game_time"] = {"hour": hour, "minute": minute,
                              "label": f"第 {day} 日 {hour:02d}:{minute:02d}"}

    def step(self) -> None:
        if self.state is None:
            return
        import time
        started = time.perf_counter()
        self.phase = "thinking"
        self.error = ""
        draft = copy.deepcopy(self.state)
        try:
            mayor_result = self.mayor_soul.decide(draft, self.client, self.settings)
            self._log_thought(draft["tick"], "mayor", "镇长", mayor_result)
            self._apply_mayor(draft, mayor_result.data)

            candidates = [
                a for a in draft["agents"] if not a.get("is_user")
            ]
            cap = max(0, int(self.settings.simulation.get("resident_decisions_per_tick", 12)))
            if candidates and cap > 0:
                selected: List[Dict[str, Any]] = []
                for offset in range(min(cap, len(candidates))):
                    selected.append(candidates[(self._resident_cursor + offset) % len(candidates)])
                self._resident_cursor = (self._resident_cursor + len(selected)) % len(candidates)
                for agent in selected:
                    result = self.resident_soul.decide(draft, agent, self.client, self.settings)
                    self._log_thought(draft["tick"], "resident", agent["name"], result)
                    self._apply_resident(draft, agent, result.data)

            draft["tick"] = int(draft["tick"]) + 1
            self._advance_geometry(draft)
            self.state = normalize_state(draft, self.settings)
            self.store.save_state(self.state)
            self.phase = "ready"
        except Exception as exc:
            self.phase = "error"
            self.error = str(exc)[:300]
            raise
        finally:
            self.last_tick_seconds = round(time.perf_counter() - started, 2)

    def user_intent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        kind = str(payload.get("type") or payload.get("action") or "").strip()
        if kind == "generate":
            state = self.generate_world(str(payload.get("keyword") or ""))
            return {"ok": True, "message": f"世界「{state['name']}」已诞生"}
        if self.state is None:
            return {"ok": False, "message": "请先输入关键词生成世界"}
        state = self.state

        if kind == "move":
            user = next((a for a in state["agents"] if a.get("is_user")), None)
            if not user:
                return {"ok": False, "message": "未找到用户化身"}
            tx = max(0, min(state["map"]["width"] - 1, _coord(payload.get("x"), user["x"])))
            ty = max(0, min(state["map"]["height"] - 1, _coord(payload.get("y"), user["y"])))
            user["target_x"], user["target_y"] = find_passable_near(state, tx, ty)
            self.store.save_state(state)
            return {"ok": True, "message": "化身开始移动"}

        if kind == "talk":
            agent = next((a for a in state["agents"] if a["id"] == _coord(payload.get("to_agent_id"), -1)), None)
            text = str(payload.get("text") or "").strip()[:600]
            if not agent or not text:
                return {"ok": False, "message": "请选择居民并输入对话内容"}
            self._append_dialogue(state, "你", agent["name"], text)
            result = self.resident_soul.reply(state, agent, text, self.client, self.settings)
            self._log_thought(state["tick"], "resident", agent["name"], result)
            reply = str(result.data.get("text") or "").strip()[:600]
            if reply:
                self._append_dialogue(state, agent["name"], "你", reply)
            memory = str(result.data.get("memory") or "").strip()[:200]
            if memory and memory not in agent["memory"]:
                agent["memory"] = (agent["memory"] + [memory])[-12:]
            self.store.save_state(state)
            return {"ok": True, "message": reply or "对方沉默片刻", "reply": reply}

        if kind in ("command", "order", "directive"):
            text = str(payload.get("text") or "").strip()[:600]
            if not text:
                return {"ok": False, "message": "请输入指令内容"}
            state["intents"].append({
                "id": len(state["intents"]) + 1,
                "tick": state["tick"],
                "type": "command",
                "text": text,
                "status": "pending",
            })
            self._append_dialogue(state, "你", "镇长", text)
            self.store.save_state(state)
            return {"ok": True, "message": "指令已送达镇长，将在下一次推演中被分析"}

        return {"ok": False, "message": f"未知操作：{kind}"}

    def set_model(self, model: str) -> bool:
        model = str(model or "").strip()[:100]
        if not model:
            return False
        self.settings.set_model(model)
        self.store.set_meta("model", model)
        return True

    def status(self) -> Dict[str, Any]:
        return {
            "phase": self.phase,
            "error": self.error,
            "model": self.settings.model,
            "last_tick_seconds": self.last_tick_seconds,
            "thoughts": self.store.recent_thoughts(30),
        }
