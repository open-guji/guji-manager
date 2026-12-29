"""取 ``tools/dianjiao/write_notes.py``（AI 判字备注的写法）。单独成叶子模块：wenyi_batch 和 feedback.majority 都用，放在任一边都会多一个 import 环。"""
from __future__ import annotations

from pathlib import Path


def load_write_notes():
    import importlib.util
    p = Path(__file__).resolve().parents[1] / "tools" / "dianjiao" / "write_notes.py"
    if not p.is_file():
        raise SystemExit(f"✗ 找不到 {p}（wheel 安装没带 tools/；用检出安装）")
    spec = importlib.util.spec_from_file_location("write_notes", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m
