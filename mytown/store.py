"""SQLite 持久化：单一世界状态文档 + 追加式模型思考日志。"""
from __future__ import annotations

import json
import sqlite3
import time
from typing import Any, Dict, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS world_state (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    data TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS thought_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL,
    soul TEXT NOT NULL,
    agent TEXT NOT NULL,
    model TEXT NOT NULL,
    seconds REAL NOT NULL,
    thought TEXT NOT NULL,
    raw TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_thought_tick ON thought_log(tick DESC, id DESC);
"""


class Store:
    def __init__(self, path: str = ":memory:"):
        self.path = path
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def load_state(self) -> Optional[Dict[str, Any]]:
        row = self.conn.execute("SELECT data FROM world_state WHERE id = 1").fetchone()
        if not row:
            return None
        try:
            data = json.loads(row["data"])
            return data if isinstance(data, dict) else None
        except ValueError:
            return None

    def save_state(self, data: Dict[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO world_state(id, data, updated_at) VALUES(1, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
            (json.dumps(data, ensure_ascii=False), time.time()),
        )
        self.conn.commit()

    def reset_state(self) -> None:
        self.conn.execute("DELETE FROM world_state WHERE id = 1")
        self.conn.commit()

    def get_meta(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.conn.commit()

    def add_thought(self, tick: int, soul: str, agent: str, model: str,
                    seconds: float, thought: str, raw: str) -> None:
        self.conn.execute(
            "INSERT INTO thought_log(tick, soul, agent, model, seconds, thought, raw) "
            "VALUES(?, ?, ?, ?, ?, ?, ?)",
            (tick, soul, agent, model, seconds, thought[:2000], raw[:20000]),
        )
        self.conn.commit()

    def recent_thoughts(self, limit: int = 30) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT tick, soul, agent, model, seconds, thought FROM thought_log "
            "ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(row) for row in rows]

    def close(self) -> None:
        self.conn.close()
