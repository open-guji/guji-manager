"""票能不能自动落字（用户 12-12）：匿名、reader 不落；reviewer／editor／admin 自动落；老票（没有 role）照旧。"""
from guji_manager.feedback.web_votes import latest_votes
from guji_manager.land_web import classify
from guji_manager.voter import _CODE_ALPHABET as A, _CODE_WEIGHTS as W, may_land


def _code(body: str) -> str:
    return body + A[sum(w * A.index(c) for w, c in zip(W, body)) % 32]


MEM = _code("K7QM2XR")
ANON = "0123456789abcdef"


def vote(**kw):
    return {"book": "b", "rev": "r1", "vol": "001", "a": "1:2:3", "item": "pi_x", "ver": 1, "u": 5, "choice": "char", "char": "甲",
            "voter": MEM, "ts": 5, **kw}


def test_may_land_by_role():
    assert may_land(vote())                                   # 老票：没有 role，照旧
    assert not may_land(vote(voter=ANON))                     # 12-23：无 role 的匿名号老票暂停自动落（等用户定）
    for role in ("reviewer", "editor", "admin"):
        assert may_land(vote(role=role))
    assert not may_land(vote(role="reader"))
    assert not may_land(vote(role="anon", voter=ANON))
    assert not may_land(vote(role="admin", voter=ANON))        # 自称 admin 的匿名 voter 不算（必须是会员号）


def test_land_web_classify_reader_vote_waits():
    item = {"state": "open", "u": 5}
    why = classify(vote(role="reader"), "001", {"001"}, item, None)
    assert why and "读者票" in why
    assert classify(vote(role="editor"), "001", {"001"}, item, None) is None
    assert classify(vote(), "001", {"001"}, item, None) is None   # 老票不变


def test_collect_latest_votes_drops_reader_votes():
    rows = [vote(role="reader", a="1:1:1"), vote(role="admin", a="1:1:2", voter=_code("ABCDEFG")), vote(role="anon", voter=ANON, a="1:1:3"),
            vote(a="1:1:4")]
    got, dropped = latest_votes(rows, "b", "r1")
    assert sorted(v["a"] for v in got) == ["1:1:2", "1:1:4"]
    assert dropped["读者票（匿名／reader，不自动落字，等 editor 确认）"] == 2
