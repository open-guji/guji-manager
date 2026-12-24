"""切分档本人票点选／填的字同时落一条 confirm（GM2 12-24，SJ 缺口、GM4 定）：只认本人 + pick_src 点选；原 seg_defect 保留。"""
import pytest

from guji_manager import land_web as L
from guji_manager.feedback import web_votes as W


@pytest.fixture(autouse=True)
def _owner(monkeypatch):
    monkeypatch.setattr(W, "_is_owner_vote", lambda v: v.get("voter") == "me")
    monkeypatch.setattr(W, "_allowed_cards", lambda: set())


def vote(**kw):
    return {"item": "pi_a", "ver": 1, "choice": "cut", "char": "第", "shown": "盱", "voter": "me", "pick_src": "custom",
            "a": "2:7:10", "u": 70, "ts": 1700000000000, "_vol": "030", **kw}


def rows(votes):
    return L.event_rows(votes, "B1", "r", "2026-12-24T00:00:00Z")


def test_owner_cut_char_adds_confirm_and_keeps_seg_defect():
    r = rows([vote()])
    assert [x["payload"]["v"] for x in r] == ["seg_defect", "confirm"]
    assert r[1]["payload"]["shape"] == "第" and r[1]["payload"]["level"] == "human" and r[1]["target"]["anchor"]["u"] == 70
    assert len({x["id"] for x in r}) == 2


@pytest.mark.parametrize("kw", [{"pick_src": "machine"}, {"pick_src": "preselect"}, {"voter": "reader"}, {"choice": "damaged"}, {"char": ""}])
def test_not_owner_or_default_or_damaged_adds_nothing(kw):
    assert len(rows([vote(**kw)])) == 1                      # 只有原来那一条，没有多出 confirm


def test_extra_rows_follow_all_primary_rows_so_zip_with_votes_stays_aligned():
    vs = [vote(), vote(a="2:7:11", u=71, char="二", item="pi_b"), vote(choice="char", char="甲", item="pi_c", a="2:7:12", u=72)]
    r = rows(vs)
    assert [x["target"]["key"] for x in r[:3]] == ["030:2:7:10", "030:2:7:11", "030:2:7:12"]
    assert [x["payload"]["v"] for x in r[3:]] == ["confirm", "confirm"]
