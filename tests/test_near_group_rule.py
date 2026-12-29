"""形近字组定稿口径放行闸（near_group_rule）。"""
from types import SimpleNamespace

from guji_manager import ai_basis as A
from guji_manager import near_group_rule as N
from guji_manager.release_write_guard import check_event

ROW = {"group": frozenset("候𠋫"), "rule": "follow_ref", "ver": "v1", "src": "GUJI-907 评论 99999", "since": "2027-01-01T00:00:00Z"}


def _p(**k):
    return {"v": "confirm", "level": "ai", "shape": "候", "basis": "near_group_rule", "basis_class": "用户定口径", "basis_note": "定稿 v1：GUJI-907 评论 99999",
            "ws": "988g89tszv", "group": "候𠋫", "rule_ver": "v1", "ref": "候", "machine": "𠋫", "pending_reason": "variant_tie", "card_at": "2027-01-02T03:04:05Z", **k}


def _check(p, **kw):
    e = SimpleNamespace(payload=p, target=SimpleNamespace(key="1:1:1", anchor={"u": 7}), book="1", u=7)
    return check_event(e, norm=None, **kw)


def test_empty_table_releases_nothing():
    assert N.rows() == []                                   # 仓里的登记表现在是空的
    assert "不在定稿口径登记表里" in _check(_p())


def test_only_listed_group_in_sanshi(monkeypatch):
    monkeypatch.setattr(N, "rows", lambda: [ROW])
    assert _check(_p()) is None
    assert _check(_p(hold_flag="variant_tie")) is None
    for bad, why in (({"ws": "songshu-x"}, "只限三史"), ({"ws": None}, "只限三史"), ({"rule_ver": "v2"}, "不在定稿口径"), ({"group": "日曰"}, "不在定稿口径"),
                     ({"shape": "侯", "ref": "侯"}, "不在定稿组"), ({"machine": "侯"}, "分歧出了组"), ({"ref": "𠋫"}, "整理本字"),
                     ({"hold_flag": "iron_near_pair"}, "留人审"), ({"pending_reason": "diff_hold"}, "留人审"),
                     ({"basis_class": "整理本同字"}, "出处"), ({"basis_note": "GUJI-907"}, "出处"),
                     ({"card_at": "2026-12-28T00:00:00Z"}, "旧卡"), ({"card_at": ""}, "旧卡"), ({"card_at": "昨天"}, "旧卡")):
        assert why in (_check(_p(**bad)) or ""), bad


def test_rule_unknown_and_u_mismatch(monkeypatch):
    monkeypatch.setattr(N, "rows", lambda: [{**ROW, "rule": "classifier"}])
    assert "还不认得" in _check(_p())
    monkeypatch.setattr(N, "rows", lambda: [ROW])
    assert "串格" in N.problem(_p(), key="1:1:1", u=7, u_of=lambda k: 8)


def test_other_paths_still_refuse_variant_tie():
    assert "variant_tie" in _check(_p(basis="ref_same", pair_kind="同义异体"))


def test_registered_in_basis_table():
    assert A.basis_problem(_p()) is None
