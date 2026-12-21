"""SQLite 持久化层：建表与通用读写封装。"""
from __future__ import annotations

import sqlite3
from typing import Any, List, Sequence


SCHEMA = """
CREATE TABLE IF NOT EXISTS elements (
    name TEXT PRIMARY KEY, label TEXT NOT NULL, desc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
    name TEXT PRIMARY KEY, label TEXT NOT NULL, category TEXT NOT NULL,
    element TEXT, nutrition REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS recipes (
    name TEXT PRIMARY KEY, label TEXT NOT NULL, output TEXT NOT NULL,
    qty INTEGER NOT NULL, tool TEXT, element TEXT
);
CREATE TABLE IF NOT EXISTS recipe_inputs (
    recipe_name TEXT NOT NULL, item TEXT NOT NULL, qty INTEGER NOT NULL,
    PRIMARY KEY (recipe_name, item)
);
CREATE TABLE IF NOT EXISTS element_recipes (
    name TEXT PRIMARY KEY, label TEXT NOT NULL, output TEXT NOT NULL, qty INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS element_recipe_inputs (
    recipe_name TEXT NOT NULL, item TEXT NOT NULL, qty INTEGER NOT NULL,
    PRIMARY KEY (recipe_name, item)
);
CREATE TABLE IF NOT EXISTS element_recipe_elements (
    recipe_name TEXT NOT NULL, element TEXT NOT NULL,
    PRIMARY KEY (recipe_name, element)
);
CREATE TABLE IF NOT EXISTS warehouse (
    item TEXT PRIMARY KEY, qty INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS houses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL,
    x INTEGER NOT NULL,
    y INTEGER NOT NULL,
    color TEXT NOT NULL DEFAULT '#b0885a',
    household_id INTEGER
);
CREATE TABLE IF NOT EXISTS facilities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site_key TEXT,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    x INTEGER NOT NULL,
    y INTEGER NOT NULL,
    level INTEGER NOT NULL DEFAULT 1,
    branch INTEGER NOT NULL DEFAULT 0,
    built_tick INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS built_roads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    x1 INTEGER NOT NULL, y1 INTEGER NOT NULL,
    x2 INTEGER NOT NULL, y2 INTEGER NOT NULL,
    built_tick INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS built_bridges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    x INTEGER NOT NULL, y INTEGER NOT NULL,
    built_tick INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS build_sites (
    site_key TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    x INTEGER NOT NULL,
    y INTEGER NOT NULL,
    color TEXT NOT NULL DEFAULT '#8250df',
    road TEXT NOT NULL DEFAULT '[]',
    created_tick INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site_key TEXT NOT NULL,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    worker_id INTEGER NOT NULL,
    required INTEGER NOT NULL DEFAULT 3,
    progress INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active',
    created_tick INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS inventory (
    agent_id INTEGER NOT NULL, item TEXT NOT NULL,
    qty INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (agent_id, item)
);
CREATE TABLE IF NOT EXISTS household_storage (
    house_id INTEGER NOT NULL, item TEXT NOT NULL,
    qty INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (house_id, item)
);
CREATE TABLE IF NOT EXISTS agents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    profession TEXT NOT NULL,
    gender TEXT NOT NULL DEFAULT '男',
    spouse_id INTEGER,
    parent_id INTEGER,
    education INTEGER NOT NULL DEFAULT 0,
    skill INTEGER NOT NULL DEFAULT 0,
    personality TEXT NOT NULL DEFAULT '',
    hobby TEXT NOT NULL DEFAULT '',
    preference TEXT NOT NULL DEFAULT '',
    mood REAL NOT NULL DEFAULT 60,
    hunger REAL NOT NULL DEFAULT 0,
    gold REAL NOT NULL DEFAULT 0,
    house_id INTEGER,
    task TEXT NOT NULL DEFAULT '',
    alive INTEGER NOT NULL DEFAULT 1,
    age INTEGER NOT NULL DEFAULT 0,
    x REAL NOT NULL DEFAULT 10,
    y REAL NOT NULL DEFAULT 6,
    target_x REAL,
    target_y REAL,
    travel_ticks INTEGER NOT NULL DEFAULT 0,
    travel_path TEXT NOT NULL DEFAULT '[]',
    travel_index INTEGER NOT NULL DEFAULT 0,
    former_profession TEXT,
    temporary INTEGER NOT NULL DEFAULT 0,
    temp_until INTEGER NOT NULL DEFAULT 0,
    project_id INTEGER,
    is_user INTEGER NOT NULL DEFAULT 0,
    last_social_tick INTEGER NOT NULL DEFAULT -999,
    behavior_mode TEXT NOT NULL DEFAULT 'rule'
);
CREATE TABLE IF NOT EXISTS animals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    hunger REAL NOT NULL DEFAULT 0,
    alive INTEGER NOT NULL DEFAULT 1,
    age INTEGER NOT NULL DEFAULT 0,
    x REAL NOT NULL DEFAULT 15,
    y REAL NOT NULL DEFAULT 9,
    target_x REAL,
    target_y REAL,
    travel_ticks INTEGER NOT NULL DEFAULT 0,
    travel_path TEXT NOT NULL DEFAULT '[]',
    travel_index INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS plots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    crop TEXT, growth INTEGER NOT NULL DEFAULT 0, water INTEGER NOT NULL DEFAULT 0,
    grow_need INTEGER NOT NULL, owner_id INTEGER
);
CREATE TABLE IF NOT EXISTS resource_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL, item TEXT NOT NULL, amount INTEGER NOT NULL,
    max_amount INTEGER NOT NULL, regen INTEGER NOT NULL,
    x REAL NOT NULL DEFAULT 10, y REAL NOT NULL DEFAULT 6,
    empty_ticks INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS market_prices (
    item TEXT PRIMARY KEY, base_price REAL NOT NULL, current_price REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS trade_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL, side TEXT NOT NULL, item TEXT NOT NULL,
    qty INTEGER NOT NULL, price REAL NOT NULL, gold REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS world_state (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS event_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL, who TEXT NOT NULL, action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS agent_thoughts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL,
    agent_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    target TEXT,
    reason TEXT NOT NULL DEFAULT '',
    thinking TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 0,
    model TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_agent_thoughts_agent_tick
    ON agent_thoughts(agent_id, tick DESC);
CREATE TABLE IF NOT EXISTS agent_relations (
    owner_id INTEGER NOT NULL, target_id INTEGER NOT NULL,
    affinity REAL NOT NULL DEFAULT 0, trust REAL NOT NULL DEFAULT 0,
    interactions INTEGER NOT NULL DEFAULT 0, last_tick INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (owner_id, target_id)
);
CREATE TABLE IF NOT EXISTS place_familiarity (
    agent_id INTEGER NOT NULL, place TEXT NOT NULL,
    familiarity REAL NOT NULL DEFAULT 0, visits INTEGER NOT NULL DEFAULT 0,
    last_tick INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (agent_id, place)
);
CREATE TABLE IF NOT EXISTS agent_memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id INTEGER NOT NULL, tick INTEGER NOT NULL,
    kind TEXT NOT NULL, subject TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '', importance REAL NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_agent_memories_agent_tick
    ON agent_memories(agent_id, tick DESC);
CREATE TABLE IF NOT EXISTS agent_traits (
    agent_id INTEGER NOT NULL, trait TEXT NOT NULL,
    value REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (agent_id, trait)
);
CREATE TABLE IF NOT EXISTS profession_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL,
    requester_id INTEGER NOT NULL,
    profession TEXT NOT NULL,
    target_profession TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'resource',
    item TEXT,
    qty INTEGER NOT NULL DEFAULT 1,
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    resolved_tick INTEGER
);
CREATE INDEX IF NOT EXISTS idx_profession_requests_status
    ON profession_requests(status, target_profession, tick DESC);
CREATE TABLE IF NOT EXISTS chat_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL,
    speaker_id INTEGER,
    listener_id INTEGER,
    speaker_name TEXT NOT NULL DEFAULT '',
    listener_name TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'talk',
    metadata TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_chat_log_tick ON chat_log(tick DESC);
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    proposer_id INTEGER NOT NULL,
    invitee_id INTEGER NOT NULL,
    tick_due INTEGER NOT NULL,
    place_key TEXT NOT NULL DEFAULT 'market',
    label TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    created_tick INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_appointments_due ON appointments(status, tick_due);
CREATE TABLE IF NOT EXISTS agent_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id INTEGER NOT NULL,
    steps TEXT NOT NULL DEFAULT '[]',
    step_index INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active',
    source TEXT NOT NULL DEFAULT 'rule',
    created_tick INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_agent_plans_agent ON agent_plans(agent_id, status, id DESC);
"""

AGENT_EXTRA_COLUMNS = (
    ("gender", "TEXT NOT NULL DEFAULT '男'"),
    ("spouse_id", "INTEGER"),
    ("parent_id", "INTEGER"),
    ("education", "INTEGER NOT NULL DEFAULT 0"),
    ("skill", "INTEGER NOT NULL DEFAULT 0"),
    ("personality", "TEXT NOT NULL DEFAULT ''"),
    ("hobby", "TEXT NOT NULL DEFAULT ''"),
    ("preference", "TEXT NOT NULL DEFAULT ''"),
    ("mood", "REAL NOT NULL DEFAULT 60"),
    ("gold", "REAL NOT NULL DEFAULT 0"),
    ("house_id", "INTEGER"),
    ("former_profession", "TEXT"),
    ("temporary", "INTEGER NOT NULL DEFAULT 0"),
    ("temp_until", "INTEGER NOT NULL DEFAULT 0"),
    ("project_id", "INTEGER"),
    ("is_user", "INTEGER NOT NULL DEFAULT 0"),
    ("last_social_tick", "INTEGER NOT NULL DEFAULT -999"),
    ("behavior_mode", "TEXT NOT NULL DEFAULT 'rule'"),
)
SPATIAL_COLUMNS = (
    ("x", "REAL NOT NULL DEFAULT 10"),
    ("y", "REAL NOT NULL DEFAULT 6"),
    ("target_x", "REAL"),
    ("target_y", "REAL"),
    ("travel_ticks", "INTEGER NOT NULL DEFAULT 0"),
    ("travel_path", "TEXT NOT NULL DEFAULT '[]'"),
    ("travel_index", "INTEGER NOT NULL DEFAULT 0"),
)


class Database:
    def __init__(self, path: str = ":memory:"):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row

    def init_schema(self) -> None:
        self.conn.executescript(SCHEMA)
        for table in ("agents", "animals"):
            columns = {row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})")}
            additions = (AGENT_EXTRA_COLUMNS + (("age", "INTEGER NOT NULL DEFAULT 0"),)) if table == "agents" else ()
            for column, definition in additions + SPATIAL_COLUMNS:
                if column not in columns:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        node_columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(resource_nodes)")}
        for column, definition in (
            ("x", "REAL NOT NULL DEFAULT 10"),
            ("y", "REAL NOT NULL DEFAULT 6"),
            ("empty_ticks", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if column not in node_columns:
                self.conn.execute(f"ALTER TABLE resource_nodes ADD COLUMN {column} {definition}")
        self.conn.commit()

    def execute(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
        return self.conn.execute(sql, tuple(params))

    def query(self, sql: str, params: Sequence[Any] = ()) -> List[sqlite3.Row]:
        return self.conn.execute(sql, tuple(params)).fetchall()

    def one(self, sql: str, params: Sequence[Any] = ()) -> Any:
        return self.conn.execute(sql, tuple(params)).fetchone()

    def scalar(self, sql: str, params: Sequence[Any] = ()) -> Any:
        row = self.one(sql, params)
        return row[0] if row is not None else None

    def commit(self) -> None:
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
