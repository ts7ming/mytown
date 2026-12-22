"""离线回归测试：用假模型客户端验证三层灵魂、引擎与视图契约。"""
from __future__ import annotations

import json
import sys
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mytown.engine import Engine
from mytown.llm import LLMResult, extract_json
from mytown.settings import Settings
from mytown.snapshot import build_view
from mytown.store import Store


class FakeClient:
    """仅在测试中模拟 Ollama 输出，生产代码不含任何规则回退。"""

    def __init__(self):
        self.calls = []

    def chat(self, system: str, user: str) -> LLMResult:
        self.calls.append((system, user))
        if "你是「世界之魂」" in system:
            data = {
                "name": "沧澜岛",
                "summary": "被海峡环绕的肥沃岛屿，森林与淡水资源丰富。",
                "climate": {"season": "春", "weather": "晴", "rules": "四季分明，夏季多雨"},
                "map": {
                    "width": 20, "height": 12,
                    "tiles": ["wwwwwwwwwwwwwwwwwwww"] + ["w" + "g" * 18 + "w"] * 10 + ["wwwwwwwwwwwwwwwwwwww"],
                },
                "resources": [
                    {"kind": "野果林", "item": "野果", "amount": 8, "x": 5, "y": 4,
                     "color": "#1a7f37", "desc": "可采集的野果"},
                    {"kind": "淡泉", "item": "水", "amount": 6, "x": 8, "y": 6,
                     "color": "#0969da", "desc": "山脚清泉"},
                ],
                "animals": [{"kind": "海鸟", "x": 12, "y": 5, "color": "#8a6d3b"}],
                "mayor": {"name": "林澈", "role": "镇长", "bio": "熟悉农学与工程",
                          "x": 10, "y": 6, "color": "#0969da"},
            }
        elif "你是「镇长之魂」" in system:
            data = {
                "thought": "岛上有淡水与野果，先搭建庇护所并招募帮手。",
                "narrative": "镇长勘测了淡水泉，决定建立营地。",
                "summary": "初创营地，发现淡水与野果。",
                "directive": "优先采集野果与搭建木屋。",
                "recruits": [{"name": "阿禾", "role": "采集者", "bio": "熟悉植物", "x": 9, "y": 6}],
                "places": [{"kind": "营地", "label": "简陋营地", "x": 11, "y": 6,
                            "color": "#9a6700", "desc": "遮风避雨之所"}],
                "projects": [{"label": "搭建粮仓", "x": 12, "y": 6, "status": "active", "progress": 30}],
                "events": [{"who": "林澈", "action": "勘测", "detail": "发现淡水泉"}],
                "dialogues": [{"speaker": "林澈", "listener": "阿禾", "text": "先去采集些野果。"}],
            }
        elif "你是「居民之魂」" in system and "用户化身对你说" in user:
            data = {"thought": "回应用户", "text": "一起去泉边吧！", "memory": "用户邀我同行"}
        elif "你是「居民之魂」" in system:
            data = {
                "thought": "按纲领去采集野果", "action": "采集", "task": "采摘野果",
                "target_x": 5, "target_y": 4, "dialogue": "今天果子真多。",
                "mood": 72, "memory": "在野果林采到果实",
            }
        else:
            raise AssertionError("未知的提示词类型")
        return LLMResult(data=data, raw="```json\n" + json.dumps(data, ensure_ascii=False) + "\n```",
                         model="fake-model", seconds=0.01)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.store = Store(":memory:")
        self.client = FakeClient()
        self.engine = Engine(self.settings, self.store, self.client)

    def tearDown(self):
        self.store.close()

    def test_extract_json(self):
        text = "<think>分析</think>\n```json\n{\"a\": 1}\n```"
        self.assertEqual(extract_json(text), {"a": 1})

    def test_genesis_and_step(self):
        self.assertEqual(self.engine.phase, "unborn")
        state = self.engine.generate_world("海岛")
        self.assertEqual(state["name"], "沧澜岛")
        self.assertEqual(state["places"], [])
        self.assertEqual(state["projects"], [])
        self.assertEqual(len(state["agents"]), 2)
        self.assertTrue(state["agents"][0]["is_mayor"])
        self.assertTrue(state["agents"][1]["is_user"])

        self.engine.user_intent({"type": "command", "text": "先建一个营地"})
        self.engine.step()
        state = self.engine.state
        self.assertEqual(state["tick"], 1)
        self.assertEqual(len(state["places"]), 1)
        self.assertEqual(len(state["agents"]), 3)
        self.assertEqual(state["projects"][0]["progress"], 30)
        self.assertTrue(all(i["status"] == "done" for i in state["intents"]))
        self.assertTrue(any(a["task"] == "采摘野果" for a in state["agents"] if not a["is_user"]))
        self.assertEqual(self.engine.phase, "ready")

        view = build_view(self.engine, True)
        self.assertTrue(view["born"])
        self.assertEqual(view["hud"]["population"], 2)
        self.assertEqual(view["hud"]["mayor_name"], "林澈")
        self.assertEqual(view["map"]["places"][0]["label"], "简陋营地")
        self.assertEqual(view["status"]["phase"], "ready")
        self.assertGreater(len(view["status"]["thoughts"]), 0)
        self.assertGreater(len(view["feed"]["dialogues"]), 0)

    def test_user_intents(self):
        self.engine.generate_world("海岛")
        res = self.engine.user_intent({"type": "talk", "to_agent_id": 1, "text": "你好"})
        self.assertEqual(res["reply"], "一起去泉边吧！")
        self.assertTrue(any(d["speaker"] == "你" for d in self.engine.state["dialogues"]))
        res = self.engine.user_intent({"type": "move", "x": 2, "y": 0})
        self.assertTrue(res["ok"])
        user = next(a for a in self.engine.state["agents"] if a["is_user"])
        self.assertNotEqual((user["target_x"], user["target_y"]), (2, 0))  # 水域不可通行

    def test_persistence(self):
        self.engine.generate_world("海岛")
        reloaded = Engine(self.settings, self.store, self.client)
        self.assertEqual(reloaded.state["name"], "沧澜岛")
        self.assertEqual(reloaded.state["tick"], 0)

    def test_server_api(self):
        from mytown.server import Handler, WorldApp

        app = WorldApp(Settings(), ":memory:", tick_seconds=60.0)
        app.engine.client = FakeClient()
        Handler.app = app
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        try:
            with urllib.request.urlopen(base + "/api/state") as r:
                self.assertFalse(json.load(r)["born"])
            req = urllib.request.Request(
                base + "/api/generate",
                data=json.dumps({"keyword": "海岛"}).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST",
            )
            with urllib.request.urlopen(req) as r:
                self.assertTrue(json.load(r)["ok"])
            with urllib.request.urlopen(base + "/api/state") as r:
                view = json.load(r)
            self.assertTrue(view["born"])
            self.assertEqual(view["hud"]["world_name"], "沧澜岛")
            self.assertEqual(view["map"]["width"], 20)
            req = urllib.request.Request(base + "/api/pause", data=b"", method="POST")
            with urllib.request.urlopen(req) as r:
                self.assertFalse(json.load(r)["running"])
            with urllib.request.urlopen(base + "/index.html") as r:
                self.assertIn("genesis-form", r.read().decode("utf-8"))
        finally:
            httpd.shutdown()
            httpd.server_close()
            app.close()


if __name__ == "__main__":
    unittest.main()
