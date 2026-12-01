"""bench 结果记字形库（res.glyph_lib／env.glyph_lib_files，CV3 12-01 字段方案）与冻结包书层不符单列（cv #2424，CV0 12-01）。"""
import hashlib

from guji_manager.bench import cli
from guji_manager.bench import resources as R


def test_glyph_lib_first_vol_and_by_vol(tmp_path):
    out = tmp_path / "output"
    out.mkdir()
    (out / "glyph-g28.db").write_bytes(b"g28")
    (out / "glyph.db").write_bytes(b"cur")
    res, files = R.glyph_lib(tmp_path, {"02": 28, "05": None}, ["02", "05"])
    assert res["pin"] == 28 and res["db"].endswith("glyph-g28.db")
    assert res["by_vol"]["05"] == {"pin": None, "db": str(out / "glyph.db")}
    assert files == {"glyph-g28.db": hashlib.sha256(b"g28").hexdigest()[:16],
                     "glyph.db": hashlib.sha256(b"cur").hexdigest()[:16]}
    res, files = R.glyph_lib(tmp_path, {"02": None, "03": None}, ["02", "03"])
    assert res == {"pin": None, "db": str(out / "glyph.db")} and list(files) == ["glyph.db"]
    res, files = R.glyph_lib(tmp_path, {"07": 3}, ["07"])
    assert files == {"glyph-g3.db": None}                 # 库文件不在：记 None，不抛
    assert R.glyph_lib(tmp_path, {}, []) == ({}, {})


def test_frozen_drift_not_blocking_and_tabled(tmp_path):
    assert cli.frozen_drift({"env": {"frozen_config_drift": {"02": ["row_segment", "cell_shrink"], "03": []}}}) == \
        "02:row_segment、cell_shrink"
    assert cli.frozen_drift({"env": {}}) == "" and cli.frozen_drift(None) == ""

    class BL:
        def compare(self, d):
            return None
    d = {"status": "regressed", "guards": [{"metric": "m", "status": "regressed", "value": 1, "limit": 0}],
         "env": {"frozen_config_drift": {"02": ["row_segment"]}}, "metrics": {}}
    j = cli._judge(d, True, BL())
    assert j["bad"] is False and j["drift"] == "02:row_segment"
    rows = [{"id": "#1", "bench": "cut-2d", "book": "988g3f0wsu", "pv": "x", "skip": "", **j},
            {"id": "#2", "bench": "cut-gate", "book": "988g3f0wsu", "pv": "y", "cls": "ok", "reason": "", "cmp": None,
             "skip": "", "drift": ""}]
    f = tmp_path / "t.md"
    cli._write_table(f, rows, "总表")
    t = f.read_text(encoding="utf-8")
    assert f"## {cli.DRIFT_CLS}（1）" in t and "| #1 | cut-2d · 988g3f0wsu |" in t and "02:row_segment" in t
    assert "| #2 | cut-gate" not in t.split(f"## {cli.DRIFT_CLS}")[1]
