import importlib.util
from pathlib import Path

p = Path(__file__).resolve().parent.parent / "scripts" / "glyph_mark_daily.py"
m = importlib.util.module_from_spec(importlib.util.spec_from_file_location("gmd", p))
m.__spec__.loader.exec_module(m)


def test_drift_lines():
    ok = {"book": "b", "vols": {"01": {"glyph_added": 0, "glyph_removed": 0, "glyph_unchanged": 2}}}
    assert m.drift_lines(ok) == []
    bad = {"book": "b", "vols": {"01": {"glyph_added": 1, "glyph_removed": 0}, "02": {"glyph_removed": 2, "glyph_skipped": ["x"]}}}
    out = m.drift_lines(bad)
    assert len(out) == 3 and "未落" in out[0] and "未撤 2" in out[1]
