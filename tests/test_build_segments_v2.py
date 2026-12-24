"""build_segments_v2.py：缺省整册出段，不再静默丢掉 204 页以后的尾段（Model 12-24 查出）。"""
import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "tools" / "dianjiao" / "build_segments_v2.py"


def _make(tmp_path, pages=210):
    char = {"pages": [{"page": p, "columns": [{"col": 1, "cells": [{"a": f"{p}:1:{i}", "c": "甲"} for i in range(1, 6)]}]}
                      for p in range(1, pages + 1)]}
    (tmp_path / "char.json").write_text(json.dumps(char), encoding="utf8")
    (tmp_path / "q.jsonl").write_text("", encoding="utf8")
    (tmp_path / "lay.jsonl").write_text("", encoding="utf8")


def _run(tmp_path, *extra):
    out = tmp_path / "out"
    subprocess.run([sys.executable, str(SCRIPT), str(tmp_path / "char.json"), str(tmp_path / "q.jsonl"),
                    str(tmp_path / "lay.jsonl"), str(out), "--max", "100000", *extra], check=True, capture_output=True)
    return "".join((out / f).read_text(encoding="utf8") for f in sorted(p.name for p in out.glob("*.txt") if ".base" not in p.name))


def test_default_covers_whole_volume(tmp_path):
    _make(tmp_path)
    text = _run(tmp_path)
    assert "⟨p210⟩" in text and "⟨p205⟩" in text


def test_pages_option_still_limits(tmp_path):
    _make(tmp_path)
    text = _run(tmp_path, "--pages", "1-204")
    assert "⟨p204⟩" in text and "⟨p205⟩" not in text
