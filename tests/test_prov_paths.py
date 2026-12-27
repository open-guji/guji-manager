"""land_web／basis_supplement 写事件时带 payload.prov（GM3 12-27）；会员号、匿名号不进 prov（只记类别）。"""
import json

from guji_manager import basis_class as BC
from guji_manager import basis_supplement as BS
from guji_manager import land_web as LW
from guji_manager import prov as P

VOTER_MEMBER = "member:SECRETMEMBER1"
VOTER_ANON = "a" * 32


def _vote(voter, **kw):
    v = {"item": "i1", "ver": 1, "ts": 1_700_000_000_000, "a": "3:2:1", "_vol": "01", "u": 7, "char": "已", "choice": "char", "voter": voter}
    v.update(kw)
    return v


def test_event_rows_carry_valid_prov_without_voter_ids():
    for voter in (VOTER_MEMBER, VOTER_ANON):
        rows = LW.event_rows([_vote(voter)], "b1", "rv", "2026-12-27T00:00:00Z")
        p = rows[0]["payload"]["prov"]
        assert P.check_prov(p) == []
        assert p["src"][0]["k"] == "human" and p["src"][0]["who"] in ("owner", "member", "reader", "anon")
        assert p["review"]["by"] == "human" and p["review"]["blind"] is None
        assert voter not in json.dumps(p, ensure_ascii=False)          # 会员号、匿名号只进中心库，prov 只记类别


def test_blind_flag_is_not_guessed():
    p = LW.vote_prov(_vote(VOTER_ANON, blind=True), "human")
    assert p["review"]["blind"] is True
    assert LW.vote_prov(_vote(VOTER_ANON), "human")["review"]["blind"] is None


def test_cell_file_events_are_backfill_unknown():
    v = {"_vol": "01", "u": 7, "char": "已", "a": "3:2:1", "_cf_level": "human", "_cf_src": "wyg", "prov": "出处文字", "_cf_batch": "b"}
    ev = LW.cell_event_rows([v], "2026-12-27T00:00:00Z")[0]
    pv = ev["payload"]["prov"]
    assert P.check_prov(pv) == [] and pv["src"][0]["k"] == "unknown" and pv["src"][0]["backfill"] is True
    assert ev["payload"]["note"] == "出处文字"          # 「出处」文字变量与 payload.prov 无关，原行为不变


def test_basis_supplement_prov_mapping():
    class Old:
        payload = {"cands": ["己", "已"]}
    for cls, k in ((BC.WENYI, "wenyi"), (BC.REF_SAME, "ref_same"), (BC.MACHINE_SAME, "machine_top"), (BC.FIXED, "fixed_form"), (BC.MEASURE, "glyph_lib")):
        p = BS._basis_prov(cls, "已", Old())
        assert P.check_prov(p) == [] and p["src"][0]["k"] == k and p["src"][0]["backfill"] is True and p["review"]["blind"] is None
        assert p["cands"] == ["己", "已"]
    assert BS._basis_prov(BC.USER_RULE, "已", Old())["src"][0]["who"] == "owner"
