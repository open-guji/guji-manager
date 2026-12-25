"""网页票的身份：非本人的不记 reviewer=sheldon；非本人匿名号不升 human；会员票照旧算人裁。"""
from guji_manager import voter as V
from guji_manager.cli_pick2 import build_events
from guji_manager.feedback.web_votes import Draft
from guji_manager.owner_ids import anon_ids, member_codes

ANON = "0123456789abcdef"
MEMBER = "ABCDEF23"


def _row(voter):
    return Draft("1:2:3:4", "2:3:4", {"v": "confirm", "shape": "字"}, [{"voter": voter, "choice": "char", "char": "字"}]).row("s")


def test_level_by_voter():
    assert _row(ANON)["level"] == "reader"
    assert _row(MEMBER)["level"] == "human"
    assert _row(next(iter(anon_ids())))["level"] == "human"


def test_reviewer():
    assert V.vote_reviewer("anon:" + ANON, "sheldon") == "anon:" + ANON
    assert V.vote_reviewer("member:" + MEMBER, "sheldon") == "member:" + MEMBER
    assert V.vote_reviewer("member:" + next(iter(member_codes())), "sheldon") == "sheldon"
    assert V.vote_reviewer(None, "sheldon") == "sheldon"


def test_pick2_anon_is_reader(monkeypatch):
    monkeypatch.setattr("guji_manager.cli_refvotes._src_rev", lambda *a: None)
    vote = {"vol": "001", "a": "2:3:4", "u": 5, "choice": "other", "char": "字", "at": "2026-12-25T00:00:00Z", "by": ANON}
    e = build_events([vote], "b", "sheldon")[0]
    assert e["payload"]["level"] == "reader" and e["reviewer"] == "anon:" + ANON
