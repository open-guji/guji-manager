"""已删环境变量的拦截（GM4 清开关 12-27）：删掉一个绕行口后，要是谁的环境里还设着旧变量，直接报错并说明新用法，
不让它悄悄失效（失效＝闸比他以为的更严，或更糟：他以为放行了其实没放）。不引本包任何模块。"""
from __future__ import annotations

import os


def reject(name: str, use: str) -> None:
    """``name``（含 GUJI_ 前缀）在环境里设了任何非空值就 SystemExit；``use`` 写新用法。"""
    if os.environ.get(name, "").strip():
        raise SystemExit(f"❌ 环境变量 {name} 已删除，现在设它不起作用，请去掉它。新用法：{use}")
