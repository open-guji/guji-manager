"""AI 裁定不盖按 u 的人裁／读者票（GM2 12-23 I2/B6）。回归格：全唐文 006 u23929 宫/官、u29539 誔/誕，022 u724 已/巳、u20260 祇/祗。"""
import json

from guji_manager import collect as C


def _row(u, v, level, ts, confirmed=0, cell="006:1:1:%d"):
    return {"kind": "confirm", "value": v, "level": level, "confirmed": confirmed, "u": u, "ts": ts, "cell_key": cell % u if "%d" in cell else cell}


def _setup(tmp_path, rows):
    d = tmp_path / "feedback" / "decisions"
    d.mkdir(parents=True)
    (d / "006.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows if r["level"] == "human"), encoding="utf-8")
    (d / "006".zfill(3) if False else d / "006.jsonl").touch()
    return tmp_path


def _char(pairs):
    return {"pages": [{"columns": [{"cells": [{"a": f"1:1:{u}", "u": u, "c": c} for u, c in pairs]}]}]}


def test_ai_does_not_override_human(tmp_path):
    data = _setup(tmp_path, [_row(23929, "宫", "human", "2025-11-24"), _row(29539, "誔", "human", "2025-11-24")])
    ch = _char([(23929, "官"), (29539, "誕"), (5, "x")])
    ai = {"1:1:23929": ("官", "AI"), "1:1:29539": ("誕", "AI"), "1:1:5": ("乃", "AI")}
    held = C.ai_overrides_pin(data, "006", ch, ai)
    assert set(held) == {"1:1:23929", "1:1:29539"} and "宫" in held["1:1:23929"]


def test_same_char_not_held(tmp_path):
    data = _setup(tmp_path, [_row(7, "宫", "human", "t")])
    assert not C.ai_overrides_pin(data, "006", _char([(7, "x")]), {"1:1:7": ("宫", "AI")})


def test_voided_human_row_not_counted(tmp_path, monkeypatch):
    r = _row(9, "宫", "human", "t"); r["id"] = "evt_voided"
    data = _setup(tmp_path, [r])
    import guji_manager.feedback.glyph_audit as G
    monkeypatch.setattr(G, "voided_event_ids", lambda: frozenset({"evt_voided"}))
    assert not C.ai_overrides_pin(data, "006", _char([(9, "x")]), {"1:1:9": ("官", "AI")})
    monkeypatch.setattr(G, "voided_event_ids", lambda: frozenset())
    assert C.ai_overrides_pin(data, "006", _char([(9, "x")]), {"1:1:9": ("官", "AI")})
