"""常驻 Web 服务：后台推进世界，提供状态 API 与静态前端。"""
from __future__ import annotations

import json
import mimetypes
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional

from .registry import Registry
from .world import World

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
}


class WorldApp:
    def __init__(self, registry: Registry, db_path: str, tick_seconds: float = 1.0,
                 reset: bool = False):
        self.world = World(registry, db_path)
        self.world.initialize(reset=reset)
        self.tick_seconds = max(0.05, float(tick_seconds))
        self.running = True
        self.lock = threading.RLock()
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._cache_lock = threading.Lock()
        self._state_cache: Optional[Dict[str, Any]] = None
        self._revision = 0
        self._last_tick_seconds = 0.0
        self._publish_snapshot()

    def _build_snapshot_locked(self) -> None:
        state = self.world.snapshot(self.running)
        self._revision += 1
        state["revision"] = self._revision
        state["server"] = {
            "tick_seconds": self.tick_seconds,
            "last_tick_seconds": round(self._last_tick_seconds, 2),
        }
        with self._cache_lock:
            self._state_cache = state

    def _publish_snapshot(self) -> None:
        with self.lock:
            self._build_snapshot_locked()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True, name="world-ticker")
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            if self._stop_event.wait(self.tick_seconds):
                break
            if self.running:
                with self.lock:
                    started = time.perf_counter()
                    self.world.step()
                    self._last_tick_seconds = time.perf_counter() - started
                    self._build_snapshot_locked()

    def is_running(self) -> bool:
        return self.running

    def set_running(self, value: bool) -> None:
        with self.lock:
            self.running = bool(value)
            self._build_snapshot_locked()

    def snapshot(self) -> Dict[str, Any]:
        """API 直接读缓存，避免前端在模型思考期间被世界锁阻塞。"""
        with self._cache_lock:
            if self._state_cache is None:
                placeholder: Dict[str, Any] = {}
            else:
                placeholder = self._state_cache
        if placeholder:
            return placeholder
        self._publish_snapshot()
        with self._cache_lock:
            return self._state_cache or {}

    def mind(self, agent_id: int) -> Dict[str, Any]:
        with self.lock:
            return self.world.mind.mind_for(agent_id)

    def set_soul(self, agent_id: int, name: str) -> str:
        with self.lock:
            result = self.world.set_soul(agent_id, name)
            self._build_snapshot_locked()
            return result

    def set_all_souls(self, name: str) -> int:
        with self.lock:
            result = self.world.set_all_souls(name)
            self._build_snapshot_locked()
            return result

    def set_model(self, model: str) -> int:
        with self.lock:
            result = self.world.mind.set_model(model)
            self._build_snapshot_locked()
            return result

    def issue_order(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        with self.lock:
            result = self.world.issue_build_order(
                str(payload.get("kind", "")), payload.get("x"), payload.get("y"),
                payload.get("place_kind"), payload.get("label"),
            )
            self._build_snapshot_locked()
            return result

    def user_action(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        with self.lock:
            result = self.world.user_action(payload)
            self._build_snapshot_locked()
            return result

    def respond_appointment(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        with self.lock:
            result = self.world.respond_appointment(
                int(payload.get("appointment_id") or 0), bool(payload.get("accept"))
            )
            self._build_snapshot_locked()
            return result

    def set_agent_mode(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        with self.lock:
            ok = self.world.set_agent_mode(
                int(payload.get("agent_id") or 0), str(payload.get("mode", ""))
            )
            self._build_snapshot_locked()
            return {"ok": ok, "message": "模式已更新" if ok else "模式无效或居民不存在"}

    def model_health(self) -> Dict[str, Any]:
        """探测 Ollama 服务健康状态与可用模型，供后台面板展示。"""
        config = self.world.registry.mind.get("ollama", {})
        base_url = str(config.get("base_url", "http://127.0.0.1:11434")).rstrip("/")
        result: Dict[str, Any] = {
            "ok": False, "base_url": base_url,
            "models": [], "error": "", "current": config.get("model", ""),
        }
        try:
            with urllib.request.urlopen(f"{base_url}/api/tags", timeout=2) as response:
                data = json.loads(response.read().decode("utf-8"))
            result["models"] = sorted(
                str(model.get("name", "")) for model in data.get("models", []) if model.get("name")
            )
            result["ok"] = True
            result["current"] = self.world.registry.mind.get("ollama", {}).get("model", "")
        except Exception as exc:
            result["error"] = str(exc)[:160]
        return result

    def close(self) -> None:
        self.set_running(False)
        self._stop_event.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=10)
        with self.lock:
            self.world.db.close()


class Handler(BaseHTTPRequestHandler):
    app: WorldApp

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: Dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _static(self, relative: str) -> None:
        path = (WEB_DIR / relative).resolve()
        if not str(path).startswith(str(WEB_DIR.resolve())) or not path.is_file():
            self._json({"error": "not found"}, 404)
            return
        content_type = STATIC_TYPES.get(path.suffix, mimetypes.guess_type(path)[0] or "text/plain")
        self._send(200, path.read_bytes(), content_type)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0].lstrip("/") or "index.html"
        if path == "api/state":
            self._json(self.app.snapshot())
        elif path == "api/souls":
            self._json({"souls": self.app.world.soul_names()})
        elif path == "api/model/health":
            self._json(self.app.model_health())
        elif path.startswith("api/mind/"):
            try:
                agent_id = int(path.rsplit("/", 1)[1])
                self._json(self.app.mind(agent_id))
            except (ValueError, KeyError):
                self._json({"error": "invalid agent"}, 400)
        elif path == "favicon.ico":
            self._send(204, b"", "text/plain")
        else:
            self._static(path)

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/api/pause":
            self.app.set_running(False)
            self._json({"running": False})
        elif path == "/api/resume":
            self.app.set_running(True)
            self._json({"running": True})
        elif path == "/api/souls":
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
                name = str(payload["soul"])
                updated = self.app.set_all_souls(name)
                self._json({"soul": name, "updated": updated})
            except (KeyError, TypeError, ValueError):
                self._json({"error": "soul is required"}, 400)
        elif path == "/api/soul":
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
                agent_id = int(payload["agent_id"])
                name = str(payload["soul"])
                soul = self.app.set_soul(agent_id, name)
                self._json({"agent_id": agent_id, "soul": soul})
            except (KeyError, TypeError, ValueError):
                self._json({"error": "agent_id and soul are required"}, 400)
        elif path == "/api/model":
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
                model = str(payload["model"])
                updated = self.app.set_model(model)
                self._json({"model": model, "updated": updated})
            except (KeyError, TypeError, ValueError):
                self._json({"error": "model is required"}, 400)
        elif path == "/api/order":
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
                self._json(self.app.issue_order(payload))
            except (TypeError, ValueError):
                self._json({"ok": False, "message": "请求格式无效"}, 400)
        elif path == "/api/user/action":
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
                self._json(self.app.user_action(payload))
            except (TypeError, ValueError):
                self._json({"ok": False, "message": "请求格式无效"}, 400)
        elif path == "/api/user/appoint":
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
                self._json(self.app.respond_appointment(payload))
            except (TypeError, ValueError):
                self._json({"ok": False, "message": "请求格式无效"}, 400)
        elif path == "/api/agent/mode":
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
                self._json(self.app.set_agent_mode(payload))
            except (TypeError, ValueError):
                self._json({"ok": False, "message": "请求格式无效"}, 400)
        else:
            self._json({"error": "not found"}, 404)


def serve(config_dir: str, db_path: str, host: str = "127.0.0.1", port: int = 8000,
          tick_seconds: float = 15.0, reset: bool = False) -> None:
    if db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    registry = Registry.load(config_dir)
    app = WorldApp(registry, db_path, tick_seconds, reset=reset)
    Handler.app = app
    app.start()

    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"{registry.rules['name']}已启动: http://{host}:{port}")
    print(f"每 {app.tick_seconds}s 推进一个 tick | 数据文件: {db_path} | Ctrl+C 停止")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n正在停止...")
    finally:
        httpd.server_close()
        app.close()
