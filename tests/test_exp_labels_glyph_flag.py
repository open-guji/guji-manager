"""训练标签排除「异体字形」(approx)／「磨损、污渍」(no_glyph_lib) 勾选的格（与建字形库同口径，12-25）。"""
import json

from guji_manager.exp.labels import glyph_flagged, load_human_events


def _row(key, shape, **p):
    return {"actor": "user", "kind": "confirm", "ts": "1", "batch": "vol01-x-decide", "seq": 1,
            "target": {"key": key, "unit": "cell", "step": "char_decide", "book": "vol01"},
            "payload": {"v": "confirm", "shape": shape, "level": "human", **p}}


def test_glyph_flagged_only_true():
    assert glyph_flagged({"approx": True}) and glyph_flagged({"no_glyph_lib": True, "channel": "web_vote"})
    assert not glyph_flagged({"no_glyph_lib": True, "channel": "opinion"}) and not glyph_flagged({"no_glyph_lib": True})
    assert not glyph_flagged({"approx": False, "no_glyph_lib": "yes"}) and not glyph_flagged(None)


def test_load_human_events_skips_flagged(tmp_path):
    d = tmp_path / "events"
    d.mkdir()
    rows = [_row("vol01:1:1:1", "甲"), _row("vol01:1:1:2", "乙", approx=True), _row("vol01:1:1:3", "丙", no_glyph_lib=True, channel="web_vote"), _row("vol01:1:1:4", "丁", no_glyph_lib=True, channel="opinion")]
    (d / "vol01-x-decide.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    labs = load_human_events({"path": str(d)}, ["vol01"])
    assert [l.truth for l in labs] == ["甲", "丁"]


def test_reason_in_note_excluded():
    assert glyph_flagged({"no_glyph_lib": True, "channel": "script", "note": "用户本人残损票点选字，不入字形库"})
    assert not glyph_flagged({"no_glyph_lib": True, "channel": "script", "note": "整簇口头答复"})
