# -*- coding: utf-8 -*-
"""网站判字卡的「字外的框」(fmt) 合进标注层：人＞cv、撤销、叠格圈、幂等、text 跟字走。"""
from guji_manager.formats.guji_char_cord import validate
from guji_manager.output.annotation_merge import apply_decisions, decisions_from_votes, preserve_human

CHAR = {"book_id": "988mhdsvsz", "volume": 3, "pages": [{"page": 27, "columns": [{"col": 7, "cells": [
    {"a": "27:7:4", "c": "字", "u": 100}, {"a": "27:7:5.1", "c": "十", "u": 101}, {"a": "27:7:5.2", "c": "五", "u": 102},
    {"a": "27:7:6", "c": "二", "u": 103}, {"a": "27:7:7", "c": "廣", "u": 104}, {"a": "27:7:8", "c": "韻", "u": 105},
    {"a": "27:7:9", "c": "□", "u": 106}]}]}]}
CV = {"$schema": "https://open-guji.org/schema/annotation/v0.1.json", "book_id": "988mhdsvsz", "volume": 3, "annotations": [
    {"id": "n00001", "type": "frame", "kind": "shuming", "text": "廣韻", "anchor": {"start": "27:7:7", "end": "27:7:8"},
     "u_start": 104, "u_end": 105, "source": "cv:frame_detect"}]}


def dec(u, **fmt):
    return {"u": u, "fmt": fmt, "by": "member:7", "ts": 1}


def ok(doc):
    assert validate(doc, "annotation") == []


def test_human_circle_roles_and_stack():
    doc, rep = apply_decisions(None, CHAR, [dec(103, kind="circle"), dec(102, kind="circle")])   # 二 → 笔画数；叠格圈从 .2 点也框整组
    ok(doc)
    by_u = {x["u_start"]: x for x in doc["annotations"]}
    assert by_u[103]["role"] == "stroke_count" and by_u[103]["source"] == "human:web"
    assert (by_u[101]["u_end"], by_u[101]["text"], by_u[101]["role"]) == (102, "十五", "stroke_count")
    assert rep["applied"] == 2


def test_human_beats_cv_and_none_removes_cv():
    doc, _ = apply_decisions(CV, CHAR, [dec(104, kind="circle")])         # 读者说那是圈：压掉重叠的 cv 书名框
    assert [(x["kind"], x["source"]) for x in doc["annotations"]] == [("circle", "human:web")]
    doc2, rep = apply_decisions(CV, CHAR, [dec(105, kind="none")])        # 读者说没框：撤 cv 误检
    assert doc2 is None and rep["removed"] == 1


def test_square_span_idempotent_and_text_follows_char():
    doc, _ = apply_decisions(CV, CHAR, [dec(103, kind="square", span=2)])
    ok(doc)
    sq = [x for x in doc["annotations"] if x["kind"] == "square"][0]
    assert (sq["text"], sq["u_end"]) == ("二廣", 104)
    doc2, rep = apply_decisions(doc, CHAR, [dec(103, kind="square", span=2)])
    assert rep["unchanged"] == 1 and doc2 == doc                          # 幂等：不重编号
    char2 = {**CHAR, "pages": [{"page": 27, "columns": [{"col": 7, "cells": [dict(c, c="貳") if c["u"] == 103 else c for c in CHAR["pages"][0]["columns"][0]["cells"]]}]}]}
    doc3, _ = apply_decisions(doc, char2, [])
    assert [x for x in doc3["annotations"] if x["kind"] == "square"][0]["text"] == "貳廣"


def test_skips_lacuna_and_missing_u_and_other_needs_note():
    doc, rep = apply_decisions(None, CHAR, [dec(106, kind="circle"), dec(999, kind="circle")])
    assert doc is None and len(rep["skipped"]) == 2
    doc, _ = apply_decisions(None, CHAR, [dec(100, kind="other", note="菱形框")])
    ok(doc)
    assert doc["annotations"][0]["note"] == "菱形框"


def test_circle_without_numeric_text_has_no_role_and_zeng():
    doc, _ = apply_decisions(None, CHAR, [dec(100, kind="circle", role="stroke_count")])   # 「字」解不成数：不写 role（不然过不了校验）
    ok(doc)
    assert "role" not in doc["annotations"][0]


def test_preserve_human_on_reexport_and_votes_latest_per_u():
    human, _ = apply_decisions(None, CHAR, [dec(103, kind="circle")])
    cv_new = {**CV, "annotations": CV["annotations"] + [{"id": "n00002", "type": "frame", "kind": "circle", "role": "stroke_count", "text": "二",
              "anchor": {"start": "27:7:6", "end": "27:7:6"}, "u_start": 103, "u_end": 103, "source": "cv:frame_detect"}]}
    doc, _ = preserve_human(cv_new, human, CHAR)
    ok(doc)
    assert [x["source"] for x in doc["annotations"] if x["u_start"] == 103] == ["human:web"]
    votes = [{"u": 5, "fmt": {"kind": "circle"}, "ts": 1, "voter": "a"}, {"u": 5, "fmt": {"kind": "none"}, "ts": 2, "voter": "a"},
             {"u": 6, "ts": 3}, {"u": 7, "fmt": {"kind": "bogus"}, "ts": 3}]
    assert [(d["u"], d["fmt"]["kind"]) for d in decisions_from_votes(votes)] == [(5, "none")]


# ── 跨列框 parts（spec 11，2026-12-21 方案 A）────────────────────────────────

PCHAR = {"book_id": "988mhdsvsz", "volume": 3, "pages": [{"page": 27, "columns": [
    {"col": 7, "cells": [{"a": "27:7:1a", "c": "左", "u": 1}, {"a": "27:7:2a", "c": "傳", "u": 2}, {"a": "27:7:3a", "c": "字", "u": 3}]},
    {"col": 8, "cells": [{"a": "27:8:1a", "c": "成", "u": 4}, {"a": "27:8:2a", "c": "十", "u": 5}]}]}]}


def test_export_cross_column_frame_makes_one_entry_with_parts():
    from guji_manager.output.annotation_export import _build_cv
    frames = {27: [{"kind": "shuming", "group": 0, "col": 7, "cells": ["03:27:7:1a", "03:27:7:2a", "03:27:8:1a"]}]}
    doc = _build_cv(PCHAR, {27: [{**frames[27][0], "fid": 1}]})
    assert doc and len(doc["annotations"]) == 1
    e = doc["annotations"][0]
    assert (e["text"], e["anchor"], e["u_start"], e["u_end"]) == ("左傳成", {"start": "27:7:1a", "end": "27:7:2a"}, 1, 2)
    assert e["parts"] == [{"anchor": {"start": "27:8:1a", "end": "27:8:1a"}, "u_start": 4, "u_end": 4}]
    ok(doc)


def test_none_on_a_part_cell_removes_whole_frame():
    doc = {"$schema": "https://open-guji.org/schema/annotation/v0.1.json", "book_id": "988mhdsvsz", "volume": 3, "annotations": [
        {"id": "n00001", "type": "frame", "kind": "shuming", "text": "左傳成", "anchor": {"start": "27:7:1a", "end": "27:7:2a"},
         "u_start": 1, "u_end": 2, "parts": [{"anchor": {"start": "27:8:1a", "end": "27:8:1a"}, "u_start": 4, "u_end": 4}], "source": "cv:frame_detect"}]}
    out, rep = apply_decisions(doc, PCHAR, [dec(4, kind="none")])
    assert out is None and rep["removed"] == 1


def test_export_skips_circle_on_non_numeral_non_zeng_text():
    """圈里既不是笔画数也不是「增」（乃、冊…）多半是误检圈，cv 标注层不自动标（CV0 12-22）。"""
    from guji_manager.output.annotation_export import _build_cv
    char = {"book_id": "988mhdsvsz", "volume": 3, "pages": [{"page": 27, "columns": [{"col": 7, "cells": [
        {"a": "27:7:1", "c": "乃", "u": 1}, {"a": "27:7:2", "c": "二", "u": 2}, {"a": "27:7:3", "c": "增", "u": 3}]}]}]}
    fr = [{"kind": "circle", "group": i, "col": 7, "cells": [f"03:27:7:{i + 1}"]} for i in range(3)]
    doc = _build_cv(char, {27: fr})
    assert [(e["text"], e.get("role")) for e in doc["annotations"]] == [("二", "stroke_count"), ("增", "zeng")]


# ── 字形标注 glyph（异体字形 approx／磨损污渍 no_glyph_lib，2026-12-25） ──────────────

from guji_manager.output.annotation_merge import apply_glyph_marks, glyph_marks_from_votes  # noqa: E402


def gv(u, ts, char="字", **kw):
    return {"u": u, "ts": ts, "choice": "char", "char": char, "by": "member:7", **kw}


def test_glyph_marks_latest_same_char_and_no_retract():
    # 最新一票为准：先勾后没勾＝撤；改了字也看最新票；最新票不是定字档不动
    ms = glyph_marks_from_votes([gv(100, 1, approx=True), gv(100, 2), gv(103, 1, char="二", approx=True), gv(103, 2, char="三"),
                                 gv(104, 1, approx=True, no_glyph_lib=True), {"u": 105, "ts": 1, "choice": "unrec", "approx": True}])
    got = {m["u"]: m["kinds"] for m in ms}
    assert got == {100: [], 103: [], 104: ["variant", "worn"]}


def test_glyph_retract_on_latest_unticked_vote():
    doc, _ = apply_glyph_marks(CV, CHAR, [{"u": 100, "kinds": ["variant", "worn"], "by": "m", "ts": 1}])
    out, rep = apply_glyph_marks(doc, CHAR, [{"u": 100, "kinds": ["worn"], "by": "m", "ts": 2}])
    assert [x["kind"] for x in out["annotations"] if x["type"] == "glyph"] == ["worn"] and rep["removed"] == 1
    out2, _ = apply_glyph_marks(out, CHAR, [{"u": 100, "kinds": [], "by": "m", "ts": 3}])
    assert not [x for x in out2["annotations"] if x["type"] == "glyph"] and any(x["type"] == "frame" for x in out2["annotations"])


def test_apply_glyph_marks_idempotent_keeps_frames_and_skips_lacuna():
    marks = [{"u": 100, "kinds": ["variant", "worn"], "by": "member:7", "ts": 1}, {"u": 106, "kinds": ["worn"], "by": "x", "ts": 1},
             {"u": 999, "kinds": ["worn"], "by": "x", "ts": 1}]
    doc, rep = apply_glyph_marks(CV, CHAR, marks)
    ok(doc)
    g = [x for x in doc["annotations"] if x["type"] == "glyph"]
    assert [(x["kind"], x["text"], x["source"], x["u_start"] == x["u_end"]) for x in g] == [("variant", "字", "human:web", True), ("worn", "字", "human:web", True)]
    assert any(x["type"] == "frame" for x in doc["annotations"]) and rep["added"] == 2 and len(rep["skipped"]) == 2
    doc2, rep2 = apply_glyph_marks(doc, CHAR, marks[:1])
    assert doc2 == doc and rep2["added"] == 0 and rep2["unchanged"] == 2


def test_glyph_survives_reexport_and_fmt_decisions():
    doc, _ = apply_glyph_marks(None, CHAR, [{"u": 100, "kinds": ["variant"], "by": "m", "ts": 1}])
    new, _ = preserve_human(CV, doc, CHAR)                       # cv 重新找框后的新文档：字形标注要带回
    ok(new)
    assert sorted((x["type"], x["kind"]) for x in new["annotations"]) == [("frame", "shuming"), ("glyph", "variant")]
    out, _ = apply_decisions(new, CHAR, [dec(104, kind="none")])  # 撤框不碰 glyph
    assert any(x["type"] == "glyph" for x in out["annotations"])
