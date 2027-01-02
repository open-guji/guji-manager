"""char_review ingest 的 --human-ref：人裁凭据进事件 payload（落库后是 extra.human_ref）；格式不对直接停，缺了要提示。"""
import json
import types

import pytest

from guji_manager import _cv
from guji_manager.review_pages import char_review


def test_check_human_refs_format():
    assert char_review.check_human_refs(None) == []
    assert char_review.check_human_refs("cmsg_016fGCyknQwY2jLvRyNwp5xu666ufxMBu2Q9mshDTNebEd") == ["cmsg_016fGCyknQwY2jLvRyNwp5xu666ufxMBu2Q9mshDTNebEd"]
    assert char_review.check_human_refs("GUJI-12, evt_H-a_000001") == ["GUJI-12", "evt_H-a_000001"]
    with pytest.raises(SystemExit):
        char_review.check_human_refs("用户授权")
    with pytest.raises(SystemExit):
        char_review.check_human_refs("cmsg_short")


def _run(monkeypatch, tmp_path, **kw):
    got = []

    class FakeLog:
        def latest_seq(self, b):
            return 0

        def _rev_gate(self):
            return types.SimpleNamespace(rev=lambda b: None)

        def append(self, evs):
            got.extend(evs)
            return len(evs)
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    monkeypatch.setattr(_cv, "EventLog", FakeLog, raising=False)
    monkeypatch.setattr(char_review, "_review_boxes", lambda b, ids: ({}, []))
    import guji_manager.feedback.consumers as C
    monkeypatch.setattr(C, "route_and_consume", lambda *a, **k: None, raising=False)
    r = tmp_path / "r.json"
    r.write_text(json.dumps({"book": "03", "ok": [["03:1:2:3", "甲"]], "bad": []}))
    a = types.SimpleNamespace(result=str(r), batch="b1", reviewer="sheldon", level=kw.pop("level", "human"), dry_run=False, allow_no_box=True, **kw)
    char_review.cmd_ingest(a)
    return got


def test_ingest_human_ref_in_payload(monkeypatch, tmp_path):
    ref = "cmsg_016fGCyknQwY2jLvRyNwp5xu666ufxMBu2Q9mshDTNebEd"
    (ev,) = _run(monkeypatch, tmp_path, human_ref=ref)
    assert ev.payload["human_ref"] == ref and ev.payload["level"] == "human"


def test_ingest_human_without_ref_warns(monkeypatch, tmp_path, capsys):
    (ev,) = _run(monkeypatch, tmp_path)
    assert "human_ref" not in ev.payload
    assert "没带 --human-ref" in capsys.readouterr().err


def test_ingest_ai_level_ignores_ref_and_no_warning(monkeypatch, tmp_path, capsys):
    (ev,) = _run(monkeypatch, tmp_path, level="ai", human_ref="GUJI-5")
    assert "human_ref" not in ev.payload
    assert "没带 --human-ref" not in capsys.readouterr().err
