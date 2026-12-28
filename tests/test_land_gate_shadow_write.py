

def test_shadow_file_write_records_and_never_raises(tmp_path, monkeypatch):
    import json as _j
    from guji_manager import land_gate as G
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    f = tmp_path / "Book" / "a" / "abcdefghij" / "default" / "01.char.json"
    f.parent.mkdir(parents=True)
    mk = lambda ch: {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": ch, "u": 1}]}]}]}
    f.write_text(_j.dumps(mk("蒙"), ensure_ascii=False), encoding="utf-8")
    G.shadow_file_write(f, _j.dumps(mk("𫎇"), ensure_ascii=False), "char_replace")
    rows = [_j.loads(l) for l in (tmp_path / "reports" / "land_gate.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows[0]["kind"] == "run" and rows[0]["source"] == "char_replace"
    G.shadow_file_write(tmp_path / "nonexistent" / "x.json", "not json", "x")      # 不抛
