"""AI 有字裁定（即使带 override_human=true）撤不掉人裁排除行；人裁可以（用户 12-24 20:05 PST 取消「让 AI 压过人裁的名单」）。"""
import json
from types import SimpleNamespace as NS

from guji_manager.feedback import consumers as C


def _ev(i, level, override=False):
    return NS(id=i, ts="2026-12-25T00:00:00Z", target=NS(key="inst1"),
              payload={"shape": "字", "override_human": override, "level": level})


def _run(tmp_path, monkeypatch, events):
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "event_level", lambda e: e.payload["level"], raising=False)
    path = tmp_path / "crop_exclusions.jsonl"
    path.write_text(json.dumps({"instance_id": "inst1", "origin": "human", "reason": "figure",
                                "source_event": None, "date": "2026-12-01"}, ensure_ascii=False) + "\n", encoding="utf-8")
    res = NS(withdrawn=0)
    C._lift_exclusions(events, path, res, False, [])
    return res.withdrawn, path.read_text(encoding="utf-8")


def test_ai_override_human_flag_cannot_lift_exclusion(tmp_path, monkeypatch):
    n, left = _run(tmp_path, monkeypatch, [_ev("e1", "ai", override=True)])
    assert n == 0 and "inst1" in left


def test_human_lifts_exclusion(tmp_path, monkeypatch):
    n, left = _run(tmp_path, monkeypatch, [_ev("e2", "human")])
    assert n == 1 and "inst1" not in left
