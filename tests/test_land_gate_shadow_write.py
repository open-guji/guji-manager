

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


def test_shadow_file_write_without_workspace_goes_to_tmp_not_cwd(tmp_path, monkeypatch):
    """GUJI_WORKSPACE 没设：不许写 ./reports（12-28 测试把 reports/land_gate.jsonl 带进了发版提交），写临时目录，记录不丢。"""
    import json as _j
    import tempfile
    from pathlib import Path
    from guji_manager import land_gate as G
    monkeypatch.delenv("GUJI_WORKSPACE", raising=False)
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.chdir(tmp_path)
    mk = lambda c: {"pages": [{"page": 1, "columns": [{"cells": [{"u": 1, "a": "1:1:1", "c": c}]}]}]}
    f = tmp_path / "Book" / "a" / "b" / "c" / "ws1234567" / "default" / "001.char.json"
    f.parent.mkdir(parents=True)
    f.write_text(_j.dumps(mk("甲"), ensure_ascii=False), encoding="utf-8")
    G.shadow_file_write(f, _j.dumps(mk("乙"), ensure_ascii=False), "char_replace")
    assert not (tmp_path / "reports").exists()
    assert (tmp_path / "guji-land-gate-shadow" / "land_gate.jsonl").exists()
