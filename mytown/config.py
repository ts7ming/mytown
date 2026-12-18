"""配置加载工具。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Union


def load_config(path: Union[str, Path]) -> Dict[str, Any]:
    path = Path(path)
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)
