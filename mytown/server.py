"""常驻 Web 服务：后台推进世界，提供视图契约 API 与静态前端。"""
from __future__ import annotations

import json
import mimetypes
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional

from .engine import Engine
from .settings import Settings
from .snapshot import build_view
from .store import Store

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
}
HEALTH_TTL = 10.0


class WorldApp:
    def __init__(self, settings: Settings, db_path: str, tick_seconds: float = 20.0):
        self.settings = settings
        self.settings.simulation["seconds_per_tick"] = max(0.05, float(tick_seconds))
        self.engine = Engine(settings, Store(db_path))
        self.running = True
        self.lock = threading.RLock()
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._cache_lock = threading.Lock()
        self._cache: Optional[Dict[str, Any]] = None
        self._revision = 0
        self._health_time = 0.0
        self._health: Dict[str, Any] = {}
        self.publish()

    def _build(self) -> None:
        view = build_view(self.engine, self.running)
        self._revision += 1
        view["revision"] = self._revision
        view["server"] = {
            "tick_seconds": self.settings.simulation["seconds_per_tick"],
            "last_tick_seconds": self.engine.last_tick_seconds,
        }
        with self._cache_lock:
            self._cache = view

    def publish(self) -> None:
        with self.lock:
            self._build()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True, name="world-ticker")
        self._thread.start()

    def _loop(self) -> None:
        interval = float(self.settings.simulation["seconds_per_tick"])
        while not self._stop_event.is_set():
            if self._stop_event.wait(interval):
                break
            if not self.running or self.engine.state is None:
                continue
            if self.engine.phase in ("generating", "thinking"):
                continue
            with self.lock:
                try:
                    self.engine.step()
                except Exception:
                    pass
                self._build()

    def view(self) -> Dict[str, Any]:
        with self._cache_lock:
            return self._cache or {}

    def set_running(self, value: bool) -> None:
        with self.lock:
            self.running = bool(value)
            self._build()

    def intent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        with self.lock:
            try:
                result = self.engine.user_intent(payload)
            except Exception as exc:
                result = {"ok": False, "message": str(exc)[:300]}
            self._build()
            return result

    def set_model(self, model: str) -> Dict[str, Any]:
        with self.lock:
            ok = self.engine.set_model(model)
            self._build()
            return {"ok": ok, "model": self.settings.model}

    def health(self) -> Dict[str, Any]:
        now = time.monotonic()
        if now - self._health_time > HEALTH_TTL:
            self._health = self.engine.client.tags()
            self._health_time = now
        return {**self._health, "current": self.settings.model}

    def close(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=5)
        with self.lock:
            self.engine.store.close()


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
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(data, dict):
            raise ValueError("payload must be an object")
        return data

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
            self._json(self.app.view())
        elif path == "api/model/health":
            self._json(self.app.health())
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
        elif path == "/api/intents":
            try:
                self._json(self.app.intent(self._body()))
            except (ValueError, TypeError):
                self._json({"ok": False, "message": "请求格式无效"}, 400)
        elif path == "/api/generate":
            try:
                payload = self._body()
                self._json(self.app.intent({"type": "generate", "keyword": payload.get("keyword", "")}))
            except (ValueError, TypeError):
                self._json({"ok": False, "message": "请求格式无效"}, 400)
        elif path == "/api/model":
            try:
                self._json(self.app.set_model(str(self._body().get("model", ""))))
            except (ValueError, TypeError):
                self._json({"ok": False, "message": "请求格式无效"}, 400)
        else:
            self._json({"error": "not found"}, 404)


def serve(settings: Settings, db_path: str, host: str = "127.0.0.1",
          port: int = 8000, tick_seconds: float = 20.0) -> None:
    if db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    app = WorldApp(settings, db_path, tick_seconds)
    Handler.app = app
    app.start()

    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"mytown v2 已启动: http://{host}:{port}")
    print(f"模型: {settings.model} | 每 {app.settings.simulation['seconds_per_tick']}s 一个 tick "
          f"| 数据文件: {db_path} | Ctrl+C 停止")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n正在停止...")
    finally:
        httpd.server_close()
        app.close()
