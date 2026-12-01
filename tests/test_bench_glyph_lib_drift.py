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


def test_joblayer_cause_from_note_and_job():
    from guji_manager.jobs import params_note as PN
    d = {"env": {"frozen_config_drift": {"053": ["cell_shrink"], "031": ["row_segment"], "040": ["cell_shrink"]},
                 "frozen": {"sources": {"053": {"book_id": "995ejelvk0", "pack": "pA"},
                                        "031": {"book_id": "995ejelvk0", "pack": "pB"},
                                        "040": {"book_id": "995ejelvk0", "pack": "pC"}}}}}
    notes = {"pA": f"补跑；{PN.NOTE_TAG}cell_shrink.manual_ink_fit（任务 #20165）",
             "pB": "切分线修（任务 #18508）",
             "pC": "老单子（任务 #20153）"}
    jobs = {18508: {"char_decide": {"x": 1}}, 20153: {"cell_shrink": {"manual_ink_fit": True}}}
    got = cli.joblayer_cause(d, lambda b, v, p: notes[p], lambda n: jobs[n])
    assert got == "040:cell_shrink.manual_ink_fit；053:cell_shrink.manual_ink_fit"
    assert cli.joblayer_cause(d, None) == ""
    assert cli.joblayer_cause({"env": {}}, lambda *x: "") == ""


def test_joblayer_table_separate_from_drift(tmp_path):
    base = {"pv": "x", "cls": "ok", "reason": "", "cmp": None, "skip": ""}
    rows = [{"id": "#1", "bench": "cut-2d", "book": "995ejelvk0", "drift": "053:cell_shrink",
             "joblayer": "053:cell_shrink.manual_ink_fit", **base},
            {"id": "#2", "bench": "cut-2d", "book": "988g89tszv", "drift": "26:column_band", "joblayer": "", **base}]
    f = tmp_path / "t.md"
    cli._write_table(f, rows, "总表")
    t = f.read_text(encoding="utf-8")
    jl, dr = t.split(f"## {cli.JOBLAYER_CLS}（1）")[1].split(f"## {cli.DRIFT_CLS}（1）")
    assert "#1" in jl and "#2" not in jl and "#2" in dr and "#1" not in dr


def test_params_note_helpers():
    from guji_manager.jobs import params_note as PN
    layers = [["基础配置", {"cell_shrink": {"ink_trim": False}}], ["册 yaml", {"seed_admit": {"a": 1}}],
              ["运行覆盖", {"cell_shrink": {"manual_ink_fit": True}}]]
    miss = PN.not_in_book({"cell_shrink": {"manual_ink_fit": True, "ink_trim": True},
                           "char_decide": {"a": 2, "b": 3}}, layers)
    assert miss == {"cell_shrink": ["manual_ink_fit"], "char_decide": ["b"]}
    assert PN.fmt(miss) == "cell_shrink.manual_ink_fit、char_decide.b"
    assert PN.not_in_book({"cell_shrink": {"ink_trim": 1}}, layers) == {}
    note = f"补跑；{PN.NOTE_TAG}{PN.fmt(miss)}（任务 #42）"
    assert PN.note_keys(note) == miss and PN.note_job(note) == 42
    assert PN.parse_probe('warn\n[["册 yaml", {}]]\n') == [["册 yaml", {}]] and PN.parse_probe("x") is None
