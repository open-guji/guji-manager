from guji_manager.swap.booktext import _retarget_left_punct


def test_tail_after_delete_moves_to_new_last_cell():
    char = {"pages": [{"cells": [{"a": f"147:3:{i}", "c": c} for i, c in enumerate("別集類二十六", 1)]}]}
    rows = [dict(old="147:3:8", new="147:3:6", kind="改号"), dict(old="147:3:9", new="", kind="删")]
    punct = {"punctuations": [{"mark": "\n\n", "kind": "break", "pos": "after", "pre_char": "六", "anchor": "147:3:9", "u": 23680}]}
    left = [["punct", "#0", "147:3:9", "", "\n\n", "ADD_DEL｜旧格无对应（删除格）"]]
    rest, done = _retarget_left_punct(punct, char, left, rows)
    assert rest == [] and punct["punctuations"][0]["anchor"] == "147:3:6"
    assert done[0][-1] == "列末删格后前移"


def test_tail_after_delete_keeps_when_char_differs():
    char = {"pages": [{"cells": [{"a": f"147:3:{i}", "c": c} for i, c in enumerate("別集類二十", 1)]}]}
    rows = [dict(old="147:3:8", new="147:3:6", kind="改号")]
    punct = {"punctuations": [{"mark": "\n\n", "kind": "break", "pos": "after", "pre_char": "六", "anchor": "147:3:9"}]}
    left = [["punct", "#0", "147:3:9", "", "\n\n", "ADD_DEL｜旧格无对应（删除格）"]]
    rest, done = _retarget_left_punct(punct, char, left, rows)
    assert rest == left and not done


def test_dup_break_after_deleted_cell_dropped():
    char = {"pages": [{"cells": [{"a": "86:1:19", "c": "碑"}]}]}
    punct = {"punctuations": [
        {"mark": "\n\n", "kind": "break", "pos": "after", "pre_char": "碑", "anchor": "86:1:19", "u": 1},
        {"mark": "\n\n", "kind": "break", "pos": "after", "pre_char": "卜", "anchor": "86:9:1", "u": 2}]}
    left = [["punct", "#1", "86:9:1", "", "\n\n", "ADD_DEL｜旧格无对应（删除格）"]]
    rest, done = _retarget_left_punct(punct, char, left, [])
    assert rest == [] and [p["anchor"] for p in punct["punctuations"]] == ["86:1:19"]
    assert done[0][-1] == "删格后断段重复去掉"


def test_heading_anchor_moves_to_next_after_head_delete():
    char = {"pages": [{"cells": [{"a": "91:2:2", "c": "崔"}, {"a": "91:2:3", "c": "融"}]}]}
    rows = [dict(old="91:2:1", new="", kind="删"), dict(old="91:2:2", new="91:2:2", kind="同格")]
    punct = {"punctuations": [{"mark": "##", "kind": "heading", "pos": "before", "anchor": "91:2:1", "u": 17753}]}
    left = [["punct", "#0", "91:2:1", "", "##", "ADD_DEL｜旧格无对应（删除格）"]]
    rest, done = _retarget_left_punct(punct, char, left, rows)
    assert rest == [] and punct["punctuations"][0]["anchor"] == "91:2:2"


def test_heading_on_lone_deleted_cell_dropped():
    char = {"pages": [{"cells": [{"a": "90:2:16", "c": "饗"}]}]}
    rows = [dict(old="90:9:1", new="", kind="删"), dict(old="90:2:16", new="90:2:16", kind="同格")]
    punct = {"punctuations": [{"mark": "##", "kind": "heading", "pos": "before", "anchor": "90:9:1", "u": 17739}]}
    left = [["punct", "#0", "90:9:1", "", "##", "ADD_DEL｜旧格无对应（删除格）"]]
    rest, done = _retarget_left_punct(punct, char, left, rows)
    assert rest == [] and punct["punctuations"] == []


def test_break_after_deleted_cells_moves_to_prev_real_cell():
    """030:92:2:1–3 人工钉空位删格，挂在 92:2:3 后的断段（原在 92:1:9 后）回到 92:1:9 之后。"""
    char = {"pages": [{"cells": [{"a": "92:1:9", "c": "勅"}, {"a": "92:2:4", "c": "申"}]}]}
    rows = [dict(old="92:1:9", new="92:1:9", kind="同格"), dict(old="92:2:1", new="", kind="删"),
            dict(old="92:2:2", new="", kind="删"), dict(old="92:2:3", new="", kind="删"), dict(old="92:2:4", new="92:2:4", kind="同格")]
    punct = {"punctuations": [{"mark": "\n\n", "kind": "break", "pos": "after", "pre_char": "小", "anchor": "92:2:3"}]}
    left = [["punct", "#0", "92:2:3", "", "\n\n", "ADD_DEL｜旧格无对应（删除格）"]]
    rest, done = _retarget_left_punct(punct, char, left, rows)
    assert rest == [] and punct["punctuations"][0]["anchor"] == "92:1:9" and punct["punctuations"][0]["pre_char"] == "勅"


def test_break_after_deleted_kept_when_live_cell_between():
    char = {"pages": [{"cells": [{"a": "92:1:8", "c": "死"}]}]}
    rows = [dict(old="92:1:8", new="92:1:8", kind="同格"), dict(old="92:1:9", new="92:1:7", kind="改号"),
            dict(old="92:2:1", new="", kind="删")]
    punct = {"punctuations": [{"mark": "\n\n", "kind": "break", "pos": "after", "pre_char": "隧", "anchor": "92:2:1"}]}
    left = [["punct", "#0", "92:2:1", "", "\n\n", "ADD_DEL｜旧格无对应（删除格）"]]
    rest, done = _retarget_left_punct(punct, char, left, rows)
    assert rest == left and not done


def test_split_half_anchor_merged_back_by_u_moves_to_whole_cell():
    """12-03 全唐文 039:21:3:14a 申＋才 → 神：对照表按 u 给出新锚 21:3:14，只是校验字变了（申→神），标点挂到 NN 并刷新校验字。"""
    char = {"pages": [{"cells": [{"a": "21:3:13a", "c": "闕"}, {"a": "21:3:14", "c": "神"}, {"a": "21:3:15", "c": "采"}]}]}
    punct = {"punctuations": [{"mark": "，", "kind": "point", "pos": "after", "pre_char": "申", "anchor": "21:3:14a", "u": 4036}]}
    left = [["punct", "#0", "21:3:14a", "21:3:14", "，", "ANCHOR_MISS｜校验字变了：申→神"]]
    rest, done = _retarget_left_punct(punct, char, left, [])
    assert rest == [] and punct["punctuations"][0]["anchor"] == "21:3:14" and punct["punctuations"][0]["pre_char"] == "神"
    assert done[0][-1] == "劈开的格按u合回一格"


def test_anchor_miss_other_char_change_not_retargeted():
    char = {"pages": [{"cells": [{"a": "21:3:14", "c": "神"}]}]}
    punct = {"punctuations": [{"mark": "，", "kind": "point", "pos": "after", "pre_char": "申", "anchor": "21:3:14"}]}
    left = [["punct", "#0", "21:3:14", "21:3:14", "，", "ANCHOR_MISS｜校验字变了：申→神"]]
    rest, done = _retarget_left_punct(punct, char, left, [])
    assert rest == left and not done                      # 同格改字（不是劈格合回）仍留人工清单
