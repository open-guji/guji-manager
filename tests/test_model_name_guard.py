"""模型名守卫（0.8.200）：完整型号认、别名要标 model_alias、占位不认；每路各记型号。"""
import pytest
from guji_manager.release_write_guard import real_model_problem, wenyi_evidence_problem
from guji_manager.wenyi_batch import confirm_payload

@pytest.mark.parametrize("model,alias,ok", [
    ("", False, False), (None, False, False), ("claude-session", False, False), ("claude-session-abc", True, False),
    ("unknown", False, False), ("model", True, False), ("default", False, False),
    ("claude-sonnet-5-5", False, True), ("claude-opus-4-1-20250805", False, True),
    ("sonnet", False, False), ("opus", True, True), ("Haiku", True, True),
    ("gpt-4", True, False), ("claude-x", False, False),
])
def test_real_model_problem(model, alias, ok):
    assert (real_model_problem(model, alias_ok=alias) is None) is ok

def _p(**kw):
    p = {"basis": "wenyi_2lu", "routes": [{"char": "己", "conf": "high"}, {"char": "己", "conf": "high"}]}
    p.update(kw); return p

@pytest.mark.parametrize("p,ok", [
    (_p(model="claude-sonnet-5-5"), True),
    (_p(), False),
    (_p(model="claude-session"), False),
    (_p(model="sonnet"), False),
    (_p(model="sonnet", model_alias=True), True),
    (_p(routes=[{"char": "己", "conf": "high", "model": "sonnet", "model_alias": True}, {"char": "己", "conf": "high", "model": "opus", "model_alias": True}]), True),
    (_p(routes=[{"char": "己", "conf": "high", "model": "sonnet"}, {"char": "己", "conf": "high", "model": "opus"}]), False),
    (_p(model="claude-sonnet-5-5", routes=[{"char": "己", "conf": "high"}, {"char": "己", "conf": "high", "model": "claude-session"}]), False),
])
def test_wenyi_evidence_models(p, ok):
    assert (wenyi_evidence_problem(p, "己") is None) is ok

def test_confirm_payload_route_models():
    r = {"ai": "己", "u": 1, "a": {"char": "己", "conf": "high"}, "b": {"char": "己", "conf": "high"}}
    pl = confirm_payload(r, None, "x", model_alias=True, route_models=["sonnet", "opus"])
    assert [x["model"] for x in pl["routes"]] == ["sonnet", "opus"] and pl["model_alias"] is True and pl["model_verified"] is False
    assert pl["model"] == "sonnet,opus"
    assert wenyi_evidence_problem(pl, "己") is None


def test_confirm_payload_writes_basis_class_only_when_all_high():
    from guji_manager.launch.v01 import is_unbacked_ai_char
    hi = {"char": "己", "conf": "high"}
    r = {"ai": "己", "u": 1, "a": hi, "b": dict(hi)}
    pl = confirm_payload(r, None, "x", model="claude-sonnet-5-5")
    assert pl["basis_class"] == "文意"
    assert not is_unbacked_ai_char({"value": "己", "extra": pl}, "己", 1, set())
    r2 = {"ai": "己", "u": 1, "a": hi, "b": {"char": "己", "conf": "mid"}}
    assert "basis_class" not in confirm_payload(r2, None, "x", model="claude-sonnet-5-5")


def test_majority_event_basis_class_matches_guard():
    from guji_manager.feedback.majority import build_event
    row = {"u": 5, "cell": "04:1:1:1", "book": "04", "group": "jys", "ctx": {"left": "甲乙丙丁", "right": "戊己庚辛"}}
    tr_mid = [{"char": "己", "conf": "mid"}, {"char": "己", "conf": "high"}, {"char": "己", "conf": "high"}]
    ev = build_event(row, "己", {"己": 3}, batch="b", seq=1, source_rev=None, release=True, trials=tr_mid, model="claude-sonnet-5-5")
    assert (getattr(ev, "p", None) or getattr(ev, "payload", None)).get("basis_class") == "文意"
    tr_low = [{"char": "己", "conf": "low"}] * 3
    ev = build_event(row, "己", {"己": 3}, batch="b", seq=2, source_rev=None, release=True, trials=tr_low, model="claude-sonnet-5-5")
    assert "basis_class" not in (getattr(ev, "p", None) or getattr(ev, "payload", None))
