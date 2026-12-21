"""land --text-apply 落文本时标注层跟着终稿 char 重建（swap.booktext.sync_annotation／declare_annotation_file）。"""
import json

from guji_manager.output import annotation_export as ae
from guji_manager.swap import booktext as B


def _char(chars):
    cells = [{"a": f"3:1:{i + 1}", "c": c, "u": 100 + i} for i, c in enumerate(chars)]
    return {"book_id": "988mhdsvsz", "volume": 4, "pages": [{"page": 3, "columns": [{"col": 1, "cells": cells}]}]}


def _vdir(tmp_path, chars, with_index=True):
    d = tmp_path / "default"
    d.mkdir()
    (d / f"04.char.json").write_text(json.dumps(_char(chars), ensure_ascii=False), encoding="utf-8")
    if with_index:
        (d / "index.json").write_text(json.dumps({"chapters": [{"n": 4, "file": "04"}]}), encoding="utf-8")
    return d


def _frames(monkeypatch, frames):
    monkeypatch.setattr(ae, "read_frames", lambda store, book, pages: frames)
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "ProductStore", lambda *a, **k: object(), raising=False)


FR = {3: [{"kind": "shuming", "group": 0, "col": 1, "cells": ["04:3:1:2", "04:3:1:3"]}]}


def test_rebuilds_from_final_char_and_declares(tmp_path, monkeypatch):
    d = _vdir(tmp_path, "甲乙丙丁")
    _frames(monkeypatch, FR)
    assert B.sync_annotation(d, "04", "04") == 1
    doc = json.loads((d / "04.annotation.json").read_text(encoding="utf-8"))
    assert doc["annotations"][0]["text"] == "乙丙" and doc["annotations"][0]["u_start"] == 101
    assert json.loads((d / "index.json").read_text(encoding="utf-8"))["chapters"][0]["annotation_file"] == "04.annotation.json"
    # 写回文字后（乙→己）：text 跟终稿走
    (d / "04.char.json").write_text(json.dumps(_char("甲己丙丁"), ensure_ascii=False), encoding="utf-8")
    B.sync_annotation(d, "04", "04")
    assert json.loads((d / "04.annotation.json").read_text(encoding="utf-8"))["annotations"][0]["text"] == "己丙"


def test_no_frames_removes_stale_file_and_declaration(tmp_path, monkeypatch):
    d = _vdir(tmp_path, "甲乙丙丁")
    _frames(monkeypatch, FR)
    B.sync_annotation(d, "04", "04")
    _frames(monkeypatch, {})
    assert B.sync_annotation(d, "04", "04") == 0
    assert not (d / "04.annotation.json").exists()
    assert "annotation_file" not in json.loads((d / "index.json").read_text(encoding="utf-8"))["chapters"][0]


def test_nothing_to_do_without_frames_or_old_file(tmp_path, monkeypatch):
    d = _vdir(tmp_path, "甲乙丙丁")
    _frames(monkeypatch, {})
    assert B.sync_annotation(d, "04", "04") == 0
    assert not (d / "04.annotation.json").exists()
    assert "annotation_file" not in json.loads((d / "index.json").read_text(encoding="utf-8"))["chapters"][0]


def test_unreadable_products_leave_file_alone(tmp_path, monkeypatch):
    d = _vdir(tmp_path, "甲乙丙丁")
    (d / "04.annotation.json").write_text('{"keep": 1}', encoding="utf-8")

    def boom(*a, **k):
        raise FileNotFoundError("没有产物")
    monkeypatch.setattr(ae, "read_frames", boom)
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "ProductStore", lambda *a, **k: object(), raising=False)
    assert B.sync_annotation(d, "04", "04") is None
    assert (d / "04.annotation.json").read_text(encoding="utf-8") == '{"keep": 1}'
