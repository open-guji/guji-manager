import json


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


def test_emit_run_writes_one_unique_row_per_run_and_survives_sink_failure(tmp_path):
    from guji_manager import land_gate as G
    got = []
    G.set_sink(lambda r: got.append(r))
    try:
        mk = lambda ch: {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": ch, "u": 1}]}]}]}
        G.land_gate("b", "land-web", mk("甲"), mk("乙"), text_id="abcdefghij", vol="01", out_dir=None)      # out_dir 为 None 也要记中心库
        G.land_gate("b", "land-web", mk("甲"), mk("乙"), text_id="abcdefghij", vol="01", out_dir=None)
        assert len(got) == 2 and got[0][3] != got[1][3] and got[0][2] == "land_gate" and got[0][0] == "abcdefghij"
        d = json.loads(got[0][9])
        assert d["source"] == "land-web" and d["new_cells"] == 1 and "checks" in d
        def boom(r): raise RuntimeError("x")
        G.set_sink(boom)
        G.land_gate("b", "swap", mk("甲"), mk("乙"), text_id="abcdefghij", vol="01", out_dir=tmp_path)   # 写不进：不抛，落本机
        assert (tmp_path / "land_gate_unsynced.jsonl").exists()
    finally:
        G.set_sink(None)


def test_changed_u_count_and_truncation_flag():
    from guji_manager import land_gate as G
    mk = lambda cs: {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": f"1:1:{i}", "c": c, "u": i} for i, c in enumerate(cs, 1)]}]}]}
    assert G.changed_u_count(mk("甲乙□"), mk("甲丙丁")) == 1       # 乙→丙算，□→丁不算
    got = []
    G.set_sink(lambda r: got.append(r))
    try:
        big = [{"gate": "x", "level": "stop", "reason_code": "r", "cells": [f"1:1:{i}" for i in range(300)]}]
        G.emit_run("b", "01", "swap", {"ts": "2026-12-28T00:00:00Z"}, big, changed=3)
        d = json.loads(got[0][9])
        assert d["changed_cells"] == 3 and d["checks"][0]["n"] == 300 and d["checks"][0]["truncated"] is True and len(d["checks"][0]["cells"]) == 200
    finally:
        G.set_sink(None)
