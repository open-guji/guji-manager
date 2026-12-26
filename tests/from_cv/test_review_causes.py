# -*- coding: utf-8 -*-
"""review/causes.py：待审格主成因码（GUJI-668）。自造 seed_admit／align_ref 片段，不碰真书。"""
from __future__ import annotations

import json

from guji_manager.review.causes import CAUSES, book_causes, causes_md, cause_of, doubt_codes, page_causes


def ch(cid="v:1:1:1", char="甲", doubts=(), **ev):
    return {"id": cid, "admit": False, "char": char, "doubts": list(doubts), "evidence": ev}


def test_doubt_codes_maps_prose():
    assert doubt_codes(["库 unsure(cov=0.977)", "上下文 margin 不足(0.49)", "replace_align", "库里没有这个字"]) == \
        {"lib_unsure", "上下文 margin 不足", "replace_align", "lib_miss"}


def test_priority_and_each_code():
    al = {"align_char": "乙", "align_op": "equal"}
    assert cause_of(ch(doubts=["occluded", "near_form"]), al, None, None)[0] == "D"
    assert cause_of(ch(char="已"), al, None, None)[0] == "C"                       # 己已巳族
    assert cause_of(ch(doubts=["group_flow_abstain"]), al, None, None)[0] == "C"
    assert cause_of(ch(), {"align_char": "〓"}, None, None)[0] == "A2"
    assert cause_of(ch(doubts=["ctx_garble_shape"]), None, None, None)[0] == "A6"
    assert cause_of(ch(), None, {"ref_char": ""}, None)[0] == "A1"
    assert cause_of(ch(), None, None, None, anchored=False)[0] == "A5"
    assert cause_of(ch(), None, None, "与现役对位冲突（…）")[0] == "A4"
    assert cause_of(ch(), None, None, "格数少于整理本字数（6 < 11）")[0] == "A3"
    assert cause_of(ch(doubts=["库里没有这个字"]), None, None, None)[0] == "F"
    assert cause_of(ch(), None, None, None)[0] == "A9"
    assert cause_of(ch(doubts=["ref_lib_variant"]), al, None, None) == ("B", "甲/乙")
    assert cause_of(ch(doubts=["context_vs_ref"]), al, None, None)[0] == "E"
    assert cause_of(ch(), {"align_char": "乙", "align_op": "replace"}, None, None)[0] == "G"
    assert cause_of(ch(char="乙"), al, None, None) == ("H", "乙")
    assert cause_of(ch(), al, None, None)[0] == "I"


def test_page_and_book_causes(tmp_path):
    seed = {"columns": [{"chars": [
        {"id": "v:1:1:1", "admit": True, "char": "甲"},
        {"id": "v:1:1:2", "admit": False, "doubts": ["excluded"]},
        ch("v:1:1:3"),
        ch("v:1:2:1")]}]}
    align = {"anchored": True, "chars": [{"id": "v:1:1:3", "align_char": "乙", "align_op": "equal"}],
             "coord": [], "coord_fallback": {"2": "格数少于整理本字数（1 < 10）"}}
    assert page_causes(seed, align) == {"v:1:1:3": ("I", "甲/乙"), "v:1:2:1": ("A3", "格数少于整理本字数（1 < 10）")}
    for step, doc in (("seed_admit", seed), ("align_ref", align)):
        d = tmp_path / "v" / step
        d.mkdir(parents=True)
        (d / "p0001.json").write_text(json.dumps({step: doc}, ensure_ascii=False), encoding="utf-8")
    res = book_causes(tmp_path, "v")
    assert res == {"1:1:3": {"cause": "I", "detail": "甲/乙", "refc": "乙"},
                   "1:2:1": {"cause": "A3", "detail": "格数少于整理本字数（1 < 10）"}}
    md = causes_md("v", res)
    assert "| A3 |" in md and CAUSES["A3"][1] in md and "50%" in md


def test_lib_miss_splits_f0_only_when_ref_char_has_zero_exemplars():
    """F＝glyph_match 判 diff（图不像库里任何刻例）；给了字形库，整理本字本书、借来库都 0 例的才拆成 F0（CV3 12-01 殿本评估）。"""
    al = {"align_char": "塔", "align_op": "equal"}
    miss = ch(doubts=["库里没有这个字"])
    assert cause_of(miss, al, None, None) == ("F", "塔")                                  # 不给库：老行为
    assert cause_of(miss, al, None, None, lib_split=lambda c: (0, 0)) == ("F0", "塔")
    assert cause_of(miss, al, None, None, lib_split=lambda c: (0, 3)) == ("F", "塔")      # 只借来库有：仍是 F
    assert cause_of(miss, al, None, None, lib_split=lambda c: (20, 0)) == ("F", "塔")
    assert cause_of(miss, None, None, None, lib_split=lambda c: (0, 0))[0] == "F"          # 整理本这位没字：不拆
    assert cause_of(ch(), al, None, None, lib_split=lambda c: (0, 0))[0] == "I"            # 没有 lib_miss：不受影响
    assert "图不像" in CAUSES["F"][0] and "0 例" in CAUSES["F0"][0]


def test_book_causes_reads_glyph_db_for_f0(tmp_path):
    import sqlite3
    seed = {"columns": [{"chars": [ch("v:1:1:1", doubts=["库里没有这个字"]), ch("v:1:1:2", doubts=["库里没有这个字"])]}]}
    align = {"anchored": True, "coord": [], "chars": [{"id": "v:1:1:1", "align_char": "塔", "align_op": "equal"},
                                                    {"id": "v:1:1:2", "align_char": "之", "align_op": "equal"}]}
    for step, doc in (("seed_admit", seed), ("align_ref", align)):
        d = tmp_path / "v" / step
        d.mkdir(parents=True)
        (d / "p0001.json").write_text(json.dumps({step: doc}, ensure_ascii=False), encoding="utf-8")
    db = tmp_path / "glyph.db"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE glyphs(glyph_id INTEGER, char TEXT, n_confirmed INTEGER);
        CREATE TABLE exemplars(glyph_id INTEGER, instance_id TEXT);
        CREATE TABLE instances(instance_id TEXT, source_id INTEGER);
        CREATE TABLE sources(source_id INTEGER, kind TEXT);
        INSERT INTO glyphs VALUES (1, '之', 1), (2, '塔', 0);
        INSERT INTO exemplars VALUES (1, 'i1'), (2, 'f1');
        INSERT INTO instances VALUES ('i1', 1), ('f1', 2);
        INSERT INTO sources VALUES (1, 'scan'), (2, 'font');
    """)
    con.commit()
    con.close()
    assert {k: v["cause"] for k, v in book_causes(tmp_path, "v").items()} == {"1:1:1": "F", "1:1:2": "F"}
    assert {k: v["cause"] for k, v in book_causes(tmp_path, "v", glyph_db=db).items()} == {"1:1:1": "F0", "1:1:2": "F"}


def test_page_facts_gives_fill_hint_only_when_no_ref_char():
    """补缺本读法（align_ref.ref_hint）进 `refh`，只给候选字；有整理本字（refc）的格不给。"""
    from guji_manager.review.causes import page_facts
    seed = {"columns": [{"chars": [
        {"id": "v:1:1:1", "admit": False}, {"id": "v:1:1:2", "admit": False}, {"id": "v:1:1:3", "admit": False}]}]}
    align = {"chars": [{"id": "v:1:1:1", "align_char": "乙"}], "coord": [],
             "ref_hint": {"v:1:1:1": "丙", "v:1:1:2": "𠃑", "v:1:1:3": "ab"}}
    f = page_facts(seed, align)
    assert f["v:1:1:1"] == {"refc": "乙"} and f["v:1:1:2"] == {"refh": "𠃑"} and f["v:1:1:3"] == {}


def test_page_facts_gives_second_opinion_from_ref_fill_when_ref_char_exists():
    """有整理本字（refc）的格，ref_fill（补缺本第二意见）读法不同才进 `refh`；相同、非单字、没有的不给；refc 不变。"""
    from guji_manager.review.causes import page_facts
    ids = [f"v:1:1:{i}" for i in range(1, 6)]
    seed = {"columns": [{"chars": [{"id": i, "admit": False} for i in ids]}]}
    align = {"chars": [{"id": i, "align_char": "乙"} for i in ids[:4]], "coord": [],
             "ref_fill": {ids[0]: {"char": "丙", "src": "光盘", "match": 5, "ctx": 6},
                          ids[1]: {"char": "乙", "src": "光盘", "match": 5, "ctx": 6},
                          ids[2]: {"char": "ab", "src": "光盘", "match": 5, "ctx": 6},
                          ids[4]: {"char": "丁", "src": "光盘", "match": 5, "ctx": 6}}}
    f = page_facts(seed, align)
    assert f[ids[0]] == {"refc": "乙", "refh": "丙"} and f[ids[1]] == {"refc": "乙"}
    assert f[ids[2]] == {"refc": "乙"} and f[ids[3]] == {"refc": "乙"}
    assert f[ids[4]] == {}     # 没有整理本字：补缺走 ref_hint，ref_fill 不当 refh（补缺本自己补的字已是对位字）


def test_cause_of_excludes_never_only_variant_edges():
    """仅含 NEVER_SOURCES 的风险边（侯/候、揚/楊、㐊/㐋）不归 B（异体），真实异体（爲/為、晩/晚）仍归 B。"""
    import pytest
    from guji_manager.review import causes

    try:
        from guji_manager._cv import variant_edge
    except (ImportError, AttributeError):
        pytest.skip("装的 cv 无 variant_edge")

    for a, b in (("侯", "候"), ("揚", "楊"), ("㐊", "㐋")):
        assert variant_edge(a, b).never_only
        assert causes._variants(a, b) is False and causes._variants(b, a) is False
        assert cause_of(ch(char=b), {"align_char": a, "align_op": "equal"}, None, None) == ("I", f"{b}/{a}")
    for a, b in (("爲", "為"), ("晩", "晚")):
        ve = variant_edge(a, b)
        assert ve.has_edge and not ve.never_only
        assert causes._variants(a, b) is True and causes._variants(b, a) is True
        assert cause_of(ch(char=b), {"align_char": a, "align_op": "equal"}, None, None) == ("B", f"{b}/{a}")

