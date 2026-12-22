# -*- coding: utf-8 -*-
"""标注层按书开关 keep_all_frames（工作区 workspace.yaml `annotation:`）：缺省口径一字不变；开了之后
weak 框、低分圈、圈内没认成数字的圈都标，a→b 续框（读序里 u 不连续）收进 parts，not_frames 的格不标。"""
from guji_manager.output import annotation_export as ae


class Ch:
    def __init__(self, i, fr):
        self.id, self.in_frame = i, fr


class Col:
    def __init__(self, col, chars):
        self.col, self.chars = col, chars


class V:
    def __init__(self, cols):
        self.columns = cols


def _char(cells):
    """cells: [(a, c)] 按读序，u 从 1 起；返回只有一页（页 1）的 char。"""
    return {"book_id": "b", "volume": 1, "pages": [{"page": 1, "columns": [
        {"cells": [{"a": a, "c": c, "u": i + 1} for i, (a, c) in enumerate(cells)]}]}]}


def test_options_default_and_workspace(tmp_path):
    assert ae.options(tmp_path) == {"keep_all": False, "exclude": frozenset(), "weak_ok": None}
    (tmp_path / "workspace.yaml").write_text("annotation:\n  keep_all_frames: true\n  not_frames: ['04:1:1:3']\n", encoding="utf-8")
    assert ae.options(tmp_path) == {"keep_all": True, "exclude": frozenset({"04:1:1:3"}), "weak_ok": None}


def test_weak_and_low_score_circle_kept_only_with_keep_all():
    weak = {"kind": "shuming", "group": 1, "pos": 0, "n": 1, "weak": True}
    low = {"kind": "circle", "group": 0, "pos": 0, "n": 1, "ring": {"score": 0.2}}
    v = V([Col(1, [Ch("b:1:1:1", weak), Ch("b:1:1:2", low)])])
    assert ae.frames_of(v) == []
    got = ae.frames_of(v, keep_all=True)
    assert sorted(g["kind"] for g in got) == ["circle", "shuming"]


def test_unread_circle_kept_without_role_and_excluded_cell_dropped():
    char = _char([("1:1:1", "因"), ("1:1:2", "為"), ("1:1:3", "九")])
    fr = {1: [{"kind": "circle", "cells": ["b:1:1:1"]}, {"kind": "circle", "cells": ["b:1:1:2"]}, {"kind": "circle", "cells": ["b:1:1:3"]}]}
    old = ae.build(char, fr)
    assert [e["text"] for e in old["annotations"]] == ["九"]                      # 缺省：认不成数字的圈不标
    new = ae.build(char, fr, keep_all=True, exclude={"b:1:1:2"})
    assert [(e["text"], e.get("role")) for e in new["annotations"]] == [("因", None), ("九", "stroke_count")]


def test_a_to_b_continued_frame_goes_to_parts_when_keep_all():
    # 读序里 24a 在 1b 之后（u 倒着）：框的片序是 24a→1b、2b
    char = _char([("1:2:1b", "雅"), ("1:2:2b", "釋"), ("1:2:3b", "訓"), ("1:2:24a", "爾")])
    v = V([Col(2, [Ch("b:1:2:24a", {"kind": "shuming", "group": 0, "pos": 0, "n": 1, "fid": 7, "part": 0, "parts": 2}),
                   *[Ch(f"b:1:2:{i}b", {"kind": "shuming", "group": 0, "pos": j, "n": 3, "fid": 7, "part": 1, "parts": 2})
                     for j, i in enumerate((1, 2, 3))]])])
    fr = {1: ae.frames_of(v, keep_all=True)}
    assert fr[1][0]["fid"] == 7 and "fid" not in ae.frames_of(v)[0]
    assert ae.build(char, fr) is None                                              # 缺省：不连续整框不标
    doc = ae.build(char, fr, keep_all=True)
    (e,) = doc["annotations"]
    # anchor／parts 按 char 读序（u）递增，text 随 char 的字序
    assert e["anchor"] == {"start": "1:2:1b", "end": "1:2:3b"} and e["text"] == "雅釋訓爾"
    assert [(q["u_start"], q["u_end"]) for q in e["parts"]] == [(4, 4)]


def test_weak_frames_ok_lists_only_reviewed_weak_frames(tmp_path):
    (tmp_path / "workspace.yaml").write_text("annotation:\n  keep_all_frames: true\n  weak_frames_ok: ['b:1:1:3']\n", encoding="utf-8")
    opt = ae.options(tmp_path)
    assert opt["weak_ok"] == frozenset({"b:1:1:3"})
    assert ae.options(tmp_path / "none")["weak_ok"] is None
    weak = {"kind": "shuming", "pos": 0, "n": 1, "weak": True}
    strong = {"kind": "shuming", "pos": 0, "n": 1}
    char = _char([("1:1:1", "甲"), ("1:1:2", "乙"), ("1:1:3", "丙"), ("1:1:4", "丁")])
    v = V([Col(1, [Ch("b:1:1:1", {**weak, "group": 1}), Ch("b:1:1:2", {**strong, "group": 2}),
                   Ch("b:1:1:3", {**weak, "group": 3}), Ch("b:1:1:4", {**weak, "group": 4})])])
    fr = {1: ae.frames_of(v, keep_all=True)}
    all_ = ae.build(char, fr, keep_all=True)
    assert [e["text"] for e in all_["annotations"]] == ["甲", "乙", "丙", "丁"]
    got = ae.build(char, fr, keep_all=True, weak_ok=opt["weak_ok"])
    assert [e["text"] for e in got["annotations"]] == ["乙", "丙"]                 # 强框照标，weak 只留名单里的


def _two_pieces(a_cells, b_cells, a_open, b_open, rows):
    """两个紧挨读序的书名框（不同 fid），a_open＝前一个末片开口，b_open＝后一个首片开口；rows＝全部格 (a, c)。"""
    cs = []
    for i, cid in enumerate(a_cells):
        cs.append(Ch(f"b:{cid}", {"kind": "shuming", "group": 0, "pos": i, "n": len(a_cells), "fid": 1, "part": 0,
                                  **({"cont": "next", "bottom_open": True} if a_open and i == len(a_cells) - 1 else {})}))
    for i, cid in enumerate(b_cells):
        cs.append(Ch(f"b:{cid}", {"kind": "shuming", "group": 0, "pos": i, "n": len(b_cells), "fid": 2, "part": 0,
                                  **({"cont": "prev", "top_open": True} if b_open and i == 0 else {})}))
    return _char(rows), {1: ae.frames_of(V([Col(1, cs)]), keep_all=True)}


def test_adjacent_open_pieces_join_across_a_to_b_seam():
    # 集（a 行底 24a）接 韻（b 行顶 2b）：前一片末开口、紧挨读序、格号落差够大 → 一个框
    rows = [("1:1:23a", "鄭"), ("1:1:24a", "集"), ("1:1:2b", "韻"), ("1:1:3b", "云")]
    char, fr = _two_pieces(["1:1:24a"], ["1:1:2b"], True, False, rows)
    doc = ae.build(char, fr, keep_all=True)
    assert [e["text"] for e in doc["annotations"]] == ["集韻"]


def test_side_by_side_frames_without_seam_do_not_join():
    # 同列 a／b 两行并排各有各的框（格号相近）：不并；两头都没开口也不并
    rows = [("1:1:23a", "廣"), ("1:1:24a", "韻"), ("1:1:23b", "渠"), ("1:1:24b", "玉")]
    char, fr = _two_pieces(["1:1:23a", "1:1:24a"], ["1:1:23b", "1:1:24b"], True, True, rows)
    assert [e["text"] for e in ae.build(char, fr, keep_all=True)["annotations"]] == ["廣韻", "渠玉"]
    rows = [("1:1:24a", "集"), ("1:1:1b", "韻")]
    char, fr = _two_pieces(["1:1:24a"], ["1:1:1b"], False, False, rows)
    assert [e["text"] for e in ae.build(char, fr, keep_all=True)["annotations"]] == ["集", "韻"]
