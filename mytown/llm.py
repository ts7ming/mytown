"""Ollama 客户端：只负责文本生成与 JSON 提取，不含任何世界规则。"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .settings import Settings


class LLMError(RuntimeError):
    pass


@dataclass
class LLMResult:
    data: Dict[str, Any]
    raw: str
    model: str
    seconds: float


_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)
_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def extract_json(text: str) -> Dict[str, Any]:
    """从模型输出中稳健提取一个 JSON 对象。"""
    cleaned = _THINK_RE.sub("", text or "").strip()
    candidates = [cleaned]
    for match in _FENCE_RE.finditer(cleaned):
        candidates.append(match.group(1).strip())
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        candidates.append(cleaned[start:end + 1])

    decoder = json.JSONDecoder()
    for candidate in candidates:
        if not candidate:
            continue
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, TypeError):
            pass
        index = 0
        while index < len(candidate):
            pos = candidate.find("{", index)
            if pos < 0:
                break
            try:
                parsed, _ = decoder.raw_decode(candidate[pos:])
                if isinstance(parsed, dict):
                    return parsed
            except ValueError:
                pass
            index = pos + 1
    raise LLMError("模型未返回合法 JSON 对象")


class OllamaClient:
    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def base_url(self) -> str:
        return str(self.settings.ollama["base_url"]).rstrip("/")

    @property
    def model(self) -> str:
        return self.settings.model

    def tags(self, timeout: float = 3.0) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "ok": False, "base_url": self.base_url,
            "models": [], "current": self.model, "error": "",
        }
        try:
            with urllib.request.urlopen(f"{self.base_url}/api/tags", timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            result["models"] = sorted(
                str(m.get("name", "")) for m in payload.get("models", []) if m.get("name")
            )
            result["ok"] = True
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            result["error"] = str(exc)[:200]
        return result

    def chat(self, system: str, user: str) -> LLMResult:
        cfg = self.settings.ollama
        body: Dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "options": {
                "temperature": float(cfg.get("temperature", 0.2)),
                "num_predict": int(cfg.get("num_predict", 4096)),
            },
        }
        if "think" in cfg:
            body["think"] = bool(cfg["think"])
        request = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=float(cfg.get("timeout", 600))) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise LLMError(f"Ollama 请求失败：{exc}") from exc
        seconds = time.perf_counter() - started
        message = payload.get("message") or {}
        raw = str(message.get("content") or "")
        if not raw.strip():
            raise LLMError("Ollama 返回了空内容")
        data = extract_json(raw)
        return LLMResult(data=data, raw=raw, model=self.model, seconds=round(seconds, 2))


LLMClient = OllamaClient
