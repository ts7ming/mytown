"""世界之魂：根据关键词生成纯自然世界与初始镇长。"""
from __future__ import annotations

from typing import Any, Dict

from ..llm import LLMClient, LLMResult
from ..settings import Settings
from .prompts import WORLD_SYSTEM


class WorldSoul:
    def generate(self, keyword: str, client: LLMClient, settings: Settings) -> LLMResult:
        user = (
            f"关键词：{keyword}\n"
            f"地图尺寸：{int(settings.world['width'])} x {int(settings.world['height'])}\n"
            "请据此设计原始自然世界，并输出完整 JSON。"
        )
        result = client.chat(WORLD_SYSTEM, user)
        if not self._is_complete(result.data):
            correction = (
                "上一次输出缺少必要字段（map.tiles 或 mayor）。"
                "请重新输出完整 JSON，务必包含 width/height 与等长等高的 tiles 行，以及 mayor 对象。\n\n" + user
            )
            result = client.chat(WORLD_SYSTEM, correction)
        if not self._is_complete(result.data):
            raise ValueError("世界之魂返回缺少地图或镇长字段")
        return result

    @staticmethod
    def _is_complete(data: Dict[str, Any]) -> bool:
        m = data.get("map")
        return (
            isinstance(m, dict)
            and isinstance(m.get("tiles"), list)
            and len(m["tiles"]) > 0
            and isinstance(data.get("mayor"), dict)
            and bool(data["mayor"].get("name"))
        )
