"""资源与节奏常数读口（GM4 清开关 12-27）：缺省值只在 ``config/resources.json`` 一处登记，环境变量 ``GUJI_<名字>`` 可临时覆盖。
不放改变数据判定的开关；类型照登记的缺省值（int／float），环境变量写空串＝用缺省。"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

_F = Path(__file__).with_name("config") / "resources.json"


@lru_cache(maxsize=1)
def table() -> dict:
    return {k: v for k, v in json.loads(_F.read_text(encoding="utf-8")).items() if not k.startswith("_")}


def get(name: str):
    """取常数：环境变量 GUJI_<name> 非空就按缺省值的类型转，否则登记的缺省值。名字没登记＝KeyError（不悄悄给 0）。"""
    d = table()[name]["default"]
    raw = os.environ.get("GUJI_" + name, "").strip()
    return type(d)(raw) if raw else d
