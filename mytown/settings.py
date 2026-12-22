"""运行设置：只含 Ollama 连接、性能上限与展示参数，不含任何世界规则。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SETTINGS_PATH = ROOT / "config" / "settings.json"

DEFAULTS: Dict[str, Any] = {
    "ollama": {
        "base_url": "http://127.0.0.1:11434",
        "model": "qwen2.5:7b",
        "timeout": 600,
        "temperature": 0.2,
        "num_predict": 4096,
        "think": False,
    },
    "simulation": {
        "seconds_per_tick": 20.0,
        "minutes_per_tick": 5,
        "start_hour": 8,
        "resident_decisions_per_tick": 12,
        "max_new_places_per_tick": 3,
        "max_recruits_per_tick": 2,
        "history_limit": 24,
    },
    "world": {
        "width": 40,
        "height": 26,
        "suggested_keywords": ["平原", "海岛", "江南", "山林"],
    },
}


def _merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


class Settings:
    def __init__(self, data: Dict[str, Any] | None = None):
        self.data = _merge(DEFAULTS, data or {})

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Settings":
        target = Path(path) if path else DEFAULT_SETTINGS_PATH
        if not target.is_file():
            return cls()
        return cls(json.loads(target.read_text(encoding="utf-8")))

    @property
    def ollama(self) -> Dict[str, Any]:
        return self.data["ollama"]

    @property
    def simulation(self) -> Dict[str, Any]:
        return self.data["simulation"]

    @property
    def world(self) -> Dict[str, Any]:
        return self.data["world"]

    @property
    def model(self) -> str:
        return str(self.ollama["model"])

    def set_model(self, model: str) -> None:
        self.ollama["model"] = model
