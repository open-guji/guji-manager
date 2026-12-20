"""Book 12-04 定稿字段表：判无字确认、放行不一致票（GM4）。"""
from guji_manager.feedback import web_votes as W
from guji_manager.feedback.levels import SETTLED_VS


def _v(a, choice, **kw):
    return {"book": "B", "rev": "r", "a": a, "choice": choice, "voter": "member:1", "ts": 1, **kw}


def test_payload_new_choices():
    assert W.payload_of("ai_confirm_none") == {"v": "nochar_ack", "note": "ai_confirm"}
    assert W.payload_of("released_unsure") == {"v": "release_withdraw"}
    assert "nochar_ack" in SETTLED_VS and "release_withdraw" not in SETTLED_VS


def test_none_rejected():
    got, dropped = W.latest_votes([_v("1:1:1", "none")], "B", "r")
    assert got == [] and any("none" in k for k in dropped)


def test_nochar_ack_ready_and_withdraw_held():
    t = W.triage([_v("1:1:1", "ai_confirm_none"), _v("1:1:2", "released_unsure")], "9", {})
    by = {d.a: d for d in t.drafts}
    assert by["1:1:1"].payload["v"] == "nochar_ack" and not by["1:1:1"].held
    assert by["1:1:2"].kind == "withdraw" and by["1:1:2"].held


def test_released_wrong_needs_u_binding():
    t = W.triage([_v("1:1:3", "char", char="王", released_wrong=True, u=5)], "9", {})
    assert t.drafts[0].held and t.drafts[0].kind == "moved"   # 册没有身份账 → u 核不了，拒收


def test_released_wrong_rows_to_votes(monkeypatch):
    import argparse
    from guji_manager import cli_cellvotes as C
    rows = [{"seq": 1, "kind": "released_wrong", "key": "rw:1", "book": "B", "ts": 1,
             "value": {"book": "B", "vol": "4", "a": "3:2:1", "u": 77, "choice": "char", "chosen_char": "王",
                       "note": "released_wrong", "ts": 5, "voter": "member:9"}},
            {"seq": 2, "kind": "released_wrong", "key": "rw:2", "book": "B", "ts": 1,
             "value": {"book": "B", "vol": "5", "a": "3:2:2", "u": 78, "choice": "ai_confirm_none", "voter": "member:9"}}]
    monkeypatch.setattr(C, "_rw_rows", lambda args: rows)
    out = C._released_wrong_votes(argparse.Namespace(site_book="B", rev="r"), "004")
    assert len(out) == 1 and out[0]["u"] == 77 and out[0]["char"] == "王" and out[0]["released_wrong"]


def test_rw_rows_tolerates_http_400(monkeypatch):
    import argparse
    from guji_manager import cli_cellvotes as C
    from guji_manager.feedback import web_inbox as WI

    def boom(*a, **k):
        raise SystemExit("读网站收件箱失败：HTTP 400（x）")
    monkeypatch.setattr(WI, "fetch", boom)
    assert C._rw_rows(argparse.Namespace(site_book="B")) == []

    def boom500(*a, **k):
        raise SystemExit("读网站收件箱失败：HTTP 500（x）")
    monkeypatch.setattr(WI, "fetch", boom500)
    import pytest
    with pytest.raises(SystemExit):
        C._rw_rows(argparse.Namespace(site_book="B"))


def test_unk_desc_votes_from_inbox_and_update_desc(monkeypatch):
    """补描述卡（GM4 12-05）：ud: 键的票转成带 u 的票；unrec 在已有『无法识别』的格上更新描述，不算与已有人裁一致。"""
    import argparse
    from types import SimpleNamespace
    from guji_manager import cli_cellvotes as C
    rows = [{"seq": 1, "kind": "cellreview", "key": "ud:B:004:77:member:9", "book": "B", "ts": 1,
             "value": {"kind": "unk_desc", "book": "B", "vol": "004", "a": "3:2:1", "u": 77, "choice": "unrec",
                       "unk": "左王右旦", "ts": 5, "voter": "member:9"}},
            {"seq": 2, "kind": "cellreview", "key": "cr:i:B:x:member:9", "book": "B", "ts": 1,
             "value": {"book": "B", "vol": "004", "a": "3:2:2", "choice": "char", "char": "王", "voter": "member:9"}}]
    monkeypatch.setattr(C, "_inbox_rows", lambda args: rows)
    out = C._unk_desc_votes(argparse.Namespace(site_book="B", rev="r"), "004")
    assert len(out) == 1 and out[0]["u"] == 77 and out[0]["unk"] == "左王右旦" and out[0]["unk_desc"]
    old = SimpleNamespace(id="e1", payload={"v": "figure", "unk": "无法识别"}, ts=1)
    t = W.triage([{**out[0], "_by_u": True}], "9", {"9:3:2:1": old})
    d = [x for x in t.drafts if x.a == "3:2:1"]
    assert d and d[0].payload["unk"] == "左王右旦" and not d[0].held
    same = SimpleNamespace(id="e2", payload={"v": "figure", "unk": "左王右旦"}, ts=1)
    t2 = W.triage([{**out[0], "_by_u": True}], "9", {"9:3:2:1": same})
    assert not t2.drafts and t2.skipped


def test_worn_flag_no_glyph_lib():
    """网站「磨损、污渍」勾选（12-15）：定字类带 no_glyph_lib，其余档不带；没勾不带。"""
    assert W.payload_of("char", "天", no_glyph_lib=True) == {"v": "confirm", "shape": "天", "no_glyph_lib": True}
    assert W.payload_of("char", "天") == {"v": "confirm", "shape": "天"}
    assert W.payload_of("cut", "日", no_glyph_lib=True)["no_glyph_lib"] is True
    assert W.payload_of("damaged", "日", no_glyph_lib=True)["no_glyph_lib"] is True
    assert "no_glyph_lib" not in W.payload_of("figure", no_glyph_lib=True)
    assert "no_glyph_lib" not in W.payload_of("unrec", no_glyph_lib=True)
    assert W.payload_of("ai_confirm_none", no_glyph_lib=True) == {"v": "nochar_ack", "note": "ai_confirm"}
    assert W.vote_worn({"no_glyph_lib": True}) and not W.vote_worn({}) and not W.vote_worn({"no_glyph_lib": "true"})
    # 已有同字人裁没标、新票勾了：不算一致，要补写；反过来不撤旧标记
    assert not W.same_verdict({"v": "confirm", "shape": "天"}, {"v": "confirm", "shape": "天", "no_glyph_lib": True})
    assert W.same_verdict({"v": "confirm", "shape": "天", "no_glyph_lib": True}, {"v": "confirm", "shape": "天"})


def test_stacked_cell_votes_sort_after_whole_cell_and_in_order():
    """叠格票（a 带 .n）合法；同格号下按 .1、.2 排，整格排在同格号叠格之前。"""
    from guji_manager.feedback import web_votes as W
    assert W.A_RE.match("27:7:5.1") and W.A_RE.match("27:7:5a.2") and not W.A_RE.match("27:7:5.0") and not W.A_RE.match("27:7:5.")
    assert sorted(["27:7:6", "27:7:5.2", "27:7:5.1", "27:7:5"], key=W.cell_order) == ["27:7:5", "27:7:5.1", "27:7:5.2", "27:7:6"]
