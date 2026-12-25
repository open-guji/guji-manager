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


def test_may_land_by_role(monkeypatch):
    monkeypatch.delenv("GUJI_NOROLE_OLD_LAND", raising=False)
    assert not may_land(vote())                               # 无 role：缺省不落（12-25；新票都带 role）
    monkeypatch.setenv("GUJI_NOROLE_OLD_LAND", "1")           # 对账落老票的一趟显式放开（GM4）
    assert may_land(vote())
    monkeypatch.delenv("GUJI_NOROLE_OLD_LAND")
    assert not may_land(vote(voter=ANON))                     # 12-23：无 role 的匿名号老票暂停自动落（等用户定）
    for role in ("reviewer", "editor", "admin"):
        assert may_land(vote(role=role))
    assert not may_land(vote(role="reader"))
    assert not may_land(vote(role="anon", voter=ANON))
    assert not may_land(vote(role="admin", voter=ANON))        # 自称 admin 的匿名 voter 不算（必须是会员号）


def test_land_web_classify_reader_vote_waits(monkeypatch):
    monkeypatch.delenv("GUJI_NOROLE_OLD_LAND", raising=False)
    item = {"state": "open", "u": 5}
    why = classify(vote(role="reader"), "001", {"001"}, item, None)
    assert why and "读者票" in why
    assert classify(vote(role="editor"), "001", {"001"}, item, None) is None
    assert classify(vote(), "001", {"001"}, item, None)           # 无 role 的票缺省不落（12-25）


def test_collect_latest_votes_drops_reader_votes(monkeypatch):
    monkeypatch.delenv("GUJI_NOROLE_OLD_LAND", raising=False)
    rows = [vote(role="reader", a="1:1:1"), vote(role="admin", a="1:1:2", voter=_code("ABCDEFG")), vote(role="anon", voter=ANON, a="1:1:3"),
            vote(a="1:1:4")]
    got, dropped = latest_votes(rows, "b", "r1")
    assert sorted(v["a"] for v in got) == ["1:1:2"]
    assert dropped["读者票（匿名／reader，不自动落字，等 editor 确认）"] == 3


def test_anon_old_land_switch_and_window(monkeypatch):
    """无 role 的匿名老票：缺省暂停；GUJI_ANON_OLD_LAND=1 放开，但 12-10 01:39–01:51Z 的票（非用户本人）仍不落；会员票不受影响。"""
    from guji_manager.voter import NOT_OWNER_WINDOW_MS as W_, anon_old_blocked
    monkeypatch.delenv("GUJI_ANON_OLD_LAND", raising=False)
    import guji_manager.voter as VV
    monkeypatch.setattr(VV, "_window_voters_cache", frozenset())
    assert "等用户定" in anon_old_blocked(vote(voter=ANON))
    assert not may_land(vote(voter=ANON))
    assert anon_old_blocked(vote()) is None                                   # 会员票
    monkeypatch.setenv("GUJI_ANON_OLD_LAND", "1")
    monkeypatch.setenv("GUJI_NOROLE_OLD_LAND", "1")                           # 无 role 缺省不落（12-25），本测试测匿名老票自己的开关
    assert anon_old_blocked(vote(voter=ANON, ts=W_[0] - 1)) is None
    assert may_land(vote(voter=ANON, ts=W_[1] + 1))
    for t in (W_[0], (W_[0] + W_[1]) // 2, W_[1]):
        assert "01:39" in anon_old_blocked(vote(voter=ANON, ts=t))
        assert not may_land(vote(voter=ANON, ts=t))
    assert anon_old_blocked(vote(voter=ANON, role="reader", ts=W_[0])) is None   # 有 role 的不归这条管（may_land 另判）
    assert not may_land(vote(voter=ANON, role="reader"))
    monkeypatch.setenv("GUJI_ANON_OLD_LAND", "0")
    assert not may_land(vote(voter=ANON, ts=W_[0] - 1))



def test_anon_blocked_by_number_and_lookup_failure(monkeypatch):
    """放开后：窗口里投票的那个号，在任何书、任何时间的票都不自动落；查不到是哪个号＝拒落。"""
    import guji_manager.voter as VV
    monkeypatch.setenv("GUJI_ANON_OLD_LAND", "1")
    other = "fedcba9876543210"
    monkeypatch.setattr(VV, "_window_voters_cache", frozenset({ANON}))
    assert "这个号" in VV.anon_old_blocked(vote(voter=ANON, ts=VV.NOT_OWNER_WINDOW_MS[1] + 10**9))     # 窗外的同号票也挡
    assert not may_land(vote(voter=ANON, ts=VV.NOT_OWNER_WINDOW_MS[1] + 10**9))
    assert VV.anon_old_blocked(vote(voter=other, ts=VV.NOT_OWNER_WINDOW_MS[1] + 10**9)) is None        # 别的匿名号照常
    assert VV.anon_old_blocked(vote(voter=MEM)) is None

    def boom():
        raise OSError("x")
    monkeypatch.setattr(VV, "_window_voters_cache", None)
    monkeypatch.setattr(VV, "_central_window_voters", boom)
    assert "查不到" in VV.anon_old_blocked(vote(voter=other))                                           # 查不到＝拒落
    assert not may_land(vote(voter=other))


def test_norole_owner_vote_still_lands_by_default(monkeypatch):
    """无 role 缺省不落，但用户本人（登记的本人会员号／匿名号）的老票照落（GM4 12-25：殿本本人票 488＋983 张）；别人的无 role 票不落。"""
    monkeypatch.delenv("GUJI_NOROLE_OLD_LAND", raising=False)
    from guji_manager.feedback import web_votes as WV
    monkeypatch.setattr(WV, "_is_owner_vote", lambda v: v.get("voter") == MEM)
    assert may_land(vote())                                   # 本人会员号，无 role：照落
    assert not may_land(vote(voter=_code("ABCDEFG")))         # 别的会员，无 role：缺省不落
    monkeypatch.setattr(WV, "_is_owner_vote", lambda v: (_ for _ in ()).throw(RuntimeError("名单读不到")))
    assert not may_land(vote())                               # 认不出本人＝不落
