"""排除失效名单（cv 重放、换包护真字）：现算内容、写出格式与 cv 读口对得上。"""
import json
from datetime import datetime, timezone
from types import SimpleNamespace as NS

from guji_manager.feedback import exclusion_lift as L
from tests.test_figure_cells_guard import _patch, _row


def test_build_lift_lists_skipped_cells_with_u_and_why(monkeypatch, tmp_path):
    k1, k2 = "022:146:5:12", "022:146:5:13"
    ex = tmp_path / "crop_exclusions.jsonl"
    ex.write_text("x\n", encoding="utf-8")
    _patch(monkeypatch, {k1: _row(unk="无法识别"), k2: _row(unk="无法识别")},
           [NS(kind="confirm", payload={"v": "figure", "unk": "无法识别"}, target=NS(key=k1, anchor={"u": 77}), ts="1", id="a", level="human", actor="user", seq=1)])
    doc = L.build_lift(ex, books=["022"], text_reader=lambda b: ((lambda k, u=None: "䴬"), None),
                       now=datetime(2026, 12, 28, 16, 0, tzinfo=timezone.utc))
    assert doc["schema"] == 1 and doc["made_at"] == "2026-12-28T16:00:00Z" and len(doc["exclusions_sha256"]) == 64
    by = {c["id"]: c for c in doc["cells"]}
    assert by[k1] == {"id": k1, "u": 77, "why": "text_char"}
    assert by[k2]["u"] is None                                  # 老事件没带 u：cv 对不上、照旧排除，summary 单列
    assert "没有 u" in L.summary(doc)


def test_unreadable_text_is_lifted_too(monkeypatch, tmp_path):
    k = "022:146:5:12"
    ex = tmp_path / "e.jsonl"
    ex.write_text("x\n", encoding="utf-8")
    _patch(monkeypatch, {k: _row(unk="无法识别")}, [])

    def bad(key, u=None):
        raise OSError("读不到")
    doc = L.build_lift(ex, books=["022"], text_reader=lambda b: (bad, OSError("读不到")))
    assert [c["why"] for c in doc["cells"]] == ["unreadable"]   # 宁停不改：读不出也放开，保留包里原字


def test_write_roundtrip(tmp_path):
    ex = tmp_path / "crop_exclusions.jsonl"
    ex.write_text("x\n", encoding="utf-8")
    doc = {"schema": 1, "made_at": "2026-12-28T16:00:00Z", "exclusions_sha256": "a" * 64, "cells": []}
    p = L.write_lift(doc, ex)
    assert p.name == "exclusion_lift.json" and json.loads(p.read_text(encoding="utf-8")) == doc
