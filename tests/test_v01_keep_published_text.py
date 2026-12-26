"""已发布的章重出 v0.1：「没依据的 AI 字」不能把 book-text 里已有的实字出成 □（GM2 12-26，CV0 补依据到期核查）。"""
import json
from pathlib import Path

import pytest

from guji_manager.launch import v01 as V


def _pack(root: Path, book="001"):
    d = root / book / "char_decide"
    d.mkdir(parents=True)
    chars = [{"id": f"{book}:5:1:{i}", "char": c, "admit": True} for i, c in enumerate("甲乙丙", 1)]
    (d / "p0005.json").write_text(json.dumps({"char_decide": {"columns": [{"col": 1, "chars": chars}]}}, ensure_ascii=False), encoding="utf-8")
    return d / "p0005.json"


def _ai(u, ch):
    return {"kind": "confirm", "unit": "cell", "u": u, "value": ch, "ts": "2026-12-01T00:00:00Z", "seq": u, "batch": "b", "id": f"e{u}", "level": "ai"}


UMAP = {"5:1:1": 11, "5:1:2": 22, "5:1:3": 33}


def _run(tmp_path, keep):
    fp = _pack(tmp_path)
    r = V.blank_unbacked_ai(tmp_path, "001", "98y4ks162q", tmp_path / "out", rows_ai=[_ai(11, "甲"), _ai(22, "乙"), _ai(33, "丙")],
                            rows_human=[], umap=UMAP, keep_text=keep)
    ch = {x["id"]: x for c in json.loads(fp.read_text(encoding="utf-8"))["char_decide"]["columns"] for x in c["chars"]}
    return r, ch


def test_new_chapter_blanks_all(tmp_path):
    r, ch = _run(tmp_path, None)
    assert r["blanked"] == 3 and not any(x["admit"] for x in ch.values())


def test_published_real_chars_kept_zero_blank(tmp_path):
    r, ch = _run(tmp_path, {"5:1:1": "甲", "5:1:2": "乙", "5:1:3": "別"})        # 书文都是实字（含现字≠AI 字）
    assert r["blanked"] == 0 and r["kept_text"] == 3
    assert all(x["admit"] is True for x in ch.values())            # 包没动：已发布实字变 □ 为 0
    assert "保现字，待挂待审卡" in (tmp_path / "out" / "keep_text_unbacked_ai.tsv").read_text(encoding="utf-8")


def test_published_blank_cells_still_blanked(tmp_path):
    r, ch = _run(tmp_path, {"5:1:1": "甲", "5:1:2": "□"})                   # 乙书文是 □、丙不在书文里
    assert r["blanked"] == 2 and r["kept_text"] == 1
    assert ch["001:5:1:1"]["admit"] is True and ch["001:5:1:2"]["admit"] is False and ch["001:5:1:3"]["admit"] is False


def test_published_state(tmp_path):
    tid = "98y4ks162q"
    assert V.published_state(None, tid, "001") == ("unknown", None)               # 没给 book-text＝当已发布
    assert V.published_state(tmp_path / "nope", tid, "001") == ("unknown", None)
    bt = V.bt_dir(tmp_path, tid)
    (bt / "default").mkdir(parents=True)
    assert V.published_state(tmp_path, tid, "001") == ("new", None)
    (bt / "default" / "001.char.json").write_text(json.dumps({"pages": [{"page": 5, "columns": [{"col": 1, "cells": [{"a": "5:1:1", "c": "甲"}]}]}]}), encoding="utf-8")
    assert V.published_state(tmp_path, tid, "001") == ("published", {"5:1:1": "甲"})
    (bt / "default" / "001.char.json").write_text("{坏", encoding="utf-8")
    assert V.published_state(tmp_path, tid, "001") == ("unknown", None)           # 读不了＝当已发布


def test_main_refuses_published_chapter(tmp_path, monkeypatch, capsys):
    tid = "98y4ks162q"
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "workspace.yaml").write_text(f"id: {tid}\n", encoding="utf-8")
    bt = V.bt_dir(tmp_path / "bt", tid) / "default"
    bt.mkdir(parents=True)
    (bt / "1.char.json").write_text(json.dumps({"pages": []}), encoding="utf-8")
    monkeypatch.setenv("GUJI_PRODUCTS_DIR", str(tmp_path / "prod"))
    with pytest.raises(SystemExit) as e:
        V.main(["-w", str(ws), "--book", "1", "--label", "x", "--no-fetch", "--chapter", "001", "--book-text", str(tmp_path / "bt")])
    assert "已有这一章" in str(e.value) and "拒绝" in str(e.value)
    with pytest.raises(SystemExit) as e2:                                         # 没给 book-text＝读不到＝也拒
        V.main(["-w", str(ws), "--book", "1", "--label", "x", "--no-fetch", "--chapter", "001"])
    assert "拒绝" in str(e2.value)
