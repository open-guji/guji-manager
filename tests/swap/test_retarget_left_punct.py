from guji_manager.swap.booktext import _retarget_left_punct

CHAR = {"pages": [{"columns": [{"cells": [
    {"a": "92:2:13", "c": "古"}, {"a": "92:2:14a", "c": "川"}, {"a": "92:2:14b", "c": "□"},
    {"a": "92:2:15", "c": "無"}, {"a": "143:9:7", "c": "日"}]}]}]}


def _p(anchor, pre):
    return {"punctuations": [{"mark": "，", "anchor": anchor, "pre_char": pre}]}


def test_lacuna_recognized_same_anchor():
    p = _p("143:9:7", "□")
    left, done = _retarget_left_punct(p, CHAR, [("punct", "#0", "143:9:7", "143:9:7", "，", "ANCHOR_MISS｜校验字变了（非单字替换，也找不到平移位置）：□→日")])
    assert not left and done[0][5] == "□识出字"
    assert p["punctuations"][0] == {"mark": "，", "anchor": "143:9:7", "pre_char": "日"}


def test_lacuna_wrong_char_not_moved():
    p = _p("143:9:7", "□")
    row = ("punct", "#0", "143:9:7", "143:9:7", "，", "ANCHOR_MISS｜校验字变了：□→月")
    left, done = _retarget_left_punct(p, CHAR, [row])
    assert left == [row] and not done and p["punctuations"][0]["pre_char"] == "□"


def test_split_cell_goes_to_last_new_cell():
    p = _p("92:2:14", "則")
    left, done = _retarget_left_punct(p, CHAR, [("punct", "#0", "92:2:14", "", "，", "ADD_DEL｜旧格无对应（删除格）")])
    assert not left and done[0][3] == "92:2:14b"
    assert p["punctuations"][0]["anchor"] == "92:2:14b" and p["punctuations"][0]["pre_char"] == "□"


def test_unrelated_left_stays():
    p = _p("1:1:1", "古")
    row = ("punct", "#0", "1:1:1", "", "，", "ADD_DEL｜旧格无对应（删除格）")
    left, done = _retarget_left_punct(p, CHAR, [row])
    assert left == [row] and not done


MERGED = {"pages": [{"columns": [{"cells": [
    {"a": "92:2:13", "c": "古"}, {"a": "92:2:14", "c": "則"}, {"a": "92:2:15", "c": "無"}]}]}]}


def test_split_halves_merged_back_goes_to_whole_cell():
    p = _p("92:2:14b", "貝")
    left, done = _retarget_left_punct(p, MERGED, [("punct", "#0", "92:2:14b", "", "，", "ADD_DEL｜旧格无对应（删除格）")])
    assert not left and done[0][5] == "劈开的格合回一格"
    assert p["punctuations"][0]["anchor"] == "92:2:14" and p["punctuations"][0]["pre_char"] == "則"


def test_first_half_a_not_merged():
    p = _p("92:2:14a", "川")
    row = ("punct", "#0", "92:2:14a", "", "，", "ADD_DEL｜旧格无对应（删除格）")
    left, done = _retarget_left_punct(p, MERGED, [row])
    assert left == [row] and not done


# ---- 列末删格后标点前移（原 tests/test_retarget_tail_delete.py）----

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


def _p140(cells):
    return {"pages": [{"page": 140, "columns": [{"col": 8, "cells": [{"a": f"140:8:{k}", "c": c, "u": u} for k, c, u in cells]}]}]}


def test_point_after_fragment_merged_into_prev_moves_there():
    """12-03 全唐文 047 #5029：140:8:11b（u27663）是 10「麄」的残片，身份账 into 27661；「。」挂到 140:8:10 之后，断段同（⑦）。"""
    char = _p140([("9", "苴", 27659), ("10", "麄", 27661)])
    rows = [dict(old="140:8:10", new="140:8:10", kind="同格", note="按u"),
            dict(old="140:8:11a", new="", kind="删", note="u27662 并入 u27661"),
            dict(old="140:8:11b", new="", kind="删", note="u27663 并入 u27661")]
    punct = {"punctuations": [
        {"mark": "。", "kind": "point", "pos": "after", "pre_char": "一", "anchor": "140:8:11b", "u": 27663},
        {"mark": "\n\n", "kind": "break", "pos": "after", "pre_char": "一", "anchor": "140:8:11b", "u": 27663}]}
    left = [["punct", "#0", "140:8:11b", "", "。", "ADD_DEL｜旧格无对应（删除格）"],
            ["punct", "#1", "140:8:11b", "", "\n\n", "ADD_DEL｜旧格无对应（删除格）"]]
    rest, done = _retarget_left_punct(punct, char, left, rows)
    assert rest == []
    assert [(p["anchor"], p["pre_char"], p["u"]) for p in punct["punctuations"]] == [("140:8:10", "麄", 27661)] * 2
    assert [d[-1] for d in done] == ["残片并入前一格，句读跟过去", "删格后断段挂前一真格"]


def test_point_after_fragment_kept_when_split_half_still_live():
    """11a 还活着（新包里是 140:8:11a）：11b 的句读不能越过它挂到 10；断段同理（_cell_key 带后缀）。"""
    char = _p140([("10", "麄", 27661), ("11a", "一", 27662)])
    rows = [dict(old="140:8:10", new="140:8:10", kind="同格", note="按u"),
            dict(old="140:8:11a", new="140:8:11a", kind="同格", note="按u"),
            dict(old="140:8:11b", new="", kind="删", note="u27663 并入 u27661")]
    punct = {"punctuations": [
        {"mark": "。", "kind": "point", "pos": "after", "pre_char": "一", "anchor": "140:8:11b", "u": 27663},
        {"mark": "\n\n", "kind": "break", "pos": "after", "pre_char": "一", "anchor": "140:8:11b", "u": 27663}]}
    left = [["punct", "#0", "140:8:11b", "", "。", "ADD_DEL｜旧格无对应（删除格）"],
            ["punct", "#1", "140:8:11b", "", "\n\n", "ADD_DEL｜旧格无对应（删除格）"]]
    rest, done = _retarget_left_punct(punct, char, left, rows)
    assert all(d[-1] != "残片并入前一格，句读跟过去" for d in done)
    # ⑬：被删格后的句读挂前一真格（11a），不是「并入」那条
    assert punct["punctuations"][0]["anchor"] == "140:8:11a"
    # 断段 ⑦ 现在找到的前一真格是 11a（不越过它）
    assert punct["punctuations"][1]["anchor"] == "140:8:11a"


def test_point_after_deleted_not_merged_kept():
    """被删格的 u 只是 gone（没并进前一格）：⑬ 句读挂前一真格（交书线看图），不再整册卡住。"""
    char = _p140([("10", "麄", 27661)])
    rows = [dict(old="140:8:10", new="140:8:10", kind="同格", note="按u"),
            dict(old="140:8:11b", new="", kind="删", note="u27663 删掉")]
    punct = {"punctuations": [{"mark": "。", "kind": "point", "pos": "after", "pre_char": "一", "anchor": "140:8:11b", "u": 27663}]}
    left = [["punct", "#0", "140:8:11b", "", "。", "ADD_DEL｜旧格无对应（删除格）"]]
    rest, done = _retarget_left_punct(punct, char, left, rows)
    assert rest == [] and punct["punctuations"][0]["anchor"] == "140:8:10" and done[0][-1].startswith("删格后句读挂前一真格")


def _p2(cells):
    return {"pages": [{"page": 2, "columns": [{"col": 5, "cells": [{"a": f"2:5:{k}", "c": c, "u": u} for k, c, u in cells]}]}]}


_MERGE_ROWS = [dict(old="2:5:4", new="2:5:5", kind="改号", note="按u"),
               dict(old="2:5:5", new="", kind="删", note="u137 删掉")]
_MERGE_LEFT = ["punct", "#0", "2:5:5", "", "\n\n", "ADD_DEL｜旧格无对应（删除格）"]


def test_break_after_cell_merged_into_prev_same_key():
    """12-04 全唐文 013 #25：旧 2:5:4 文 u136＋2:5:5 乂 u137 并成新 2:5:5 文 u136；断段锚键不变，校验字、u 刷成新格。"""
    char = _p2([("4", "大", 135), ("5", "文", 136)])
    punct = {"punctuations": [{"mark": "\n\n", "kind": "break", "pos": "after", "pre_char": "乂", "anchor": "2:5:5", "u": 137}]}
    rest, done = _retarget_left_punct(punct, char, [list(_MERGE_LEFT)], _MERGE_ROWS)
    assert rest == []
    assert punct["punctuations"][0] == {"mark": "\n\n", "kind": "break", "pos": "after", "pre_char": "文", "anchor": "2:5:5", "u": 136}
    assert done[0][-1] == "被删格并入前一格、格号沿用"


def test_break_after_merged_cell_dup_dropped():
    """前一格（旧 2:5:4）本已带断段、跟着改号到 2:5:5：被删格上的断段重复，去掉。"""
    char = _p2([("5", "文", 136)])
    punct = {"punctuations": [{"mark": "\n\n", "kind": "break", "pos": "after", "pre_char": "文", "anchor": "2:5:5", "u": 136},
                              {"mark": "\n\n", "kind": "break", "pos": "after", "pre_char": "乂", "anchor": "2:5:5", "u": 137}]}
    left = [["punct", "#1", "2:5:5", "", "\n\n", "ADD_DEL｜旧格无对应（删除格）"]]
    rest, done = _retarget_left_punct(punct, char, left, _MERGE_ROWS)
    assert rest == [] and len(punct["punctuations"]) == 1 and done[0][-1] == "并格后断段重复去掉"


def test_point_after_merged_cell_needs_into():
    """句读：被删格的 u 只是 gone（没并进那格）留人工；并入了才迁。"""
    char = _p2([("5", "文", 136)])
    punct = {"punctuations": [{"mark": "。", "kind": "point", "pos": "after", "pre_char": "乂", "anchor": "2:5:5", "u": 137}]}
    left = [["punct", "#0", "2:5:5", "", "。", "ADD_DEL｜旧格无对应（删除格）"]]
    rest, done = _retarget_left_punct(punct, char, left, _MERGE_ROWS)
    assert rest == left and not done
    rows = [_MERGE_ROWS[0], dict(old="2:5:5", new="", kind="删", note="u137 并入 u136")]
    rest, done = _retarget_left_punct(punct, char, left, rows)
    assert rest == [] and punct["punctuations"][0]["pre_char"] == "文" and punct["punctuations"][0]["u"] == 136


def test_deleted_cell_key_reused_by_unrelated_cell_kept():
    """新格号 2:5:5 来自别的旧格（不是读序紧挨的前一格）：不迁，留人工。"""
    char = _p2([("4", "文", 136), ("5", "新", 200)])
    rows = [dict(old="2:5:4", new="2:5:4", kind="同格", note="按u"), dict(old="2:5:5", new="", kind="删", note="u137 删掉"),
            dict(old="", new="2:5:5", kind="新增", note="u200")]
    punct = {"punctuations": [{"mark": "\n\n", "kind": "break", "pos": "after", "pre_char": "乂", "anchor": "2:5:5", "u": 137}]}
    rest, done = _retarget_left_punct(punct, char, [list(_MERGE_LEFT)], rows)
    assert rest == [list(_MERGE_LEFT)] and not done


def test_punct_follows_char_into_added_cell():
    """SJ 史記 30:2:7：旧 2:7:11 六 的框＝新 2:7:10 十；新 2:7:11 六 是新增格。after 断段跟字，锚点不变。"""
    char = {"pages": [{"columns": [{"cells": [{"a": "2:7:10", "c": "十", "u": 71}, {"a": "2:7:11", "c": "六", "u": 35391}]}]}]}
    p = {"punctuations": [{"mark": "\n\n", "kind": "break", "pos": "after", "anchor": "2:7:11", "pre_char": "六", "u": 71}]}
    rows = [dict(old="2:7:11", new="2:7:10", kind="改号", oc="六", nc="十"), dict(old="", new="2:7:11", kind="新增", oc="", nc="六")]
    left, done = _retarget_left_punct(p, char, [("punct", "#0", "2:7:11", "2:7:10", "\n\n", "ANCHOR_MISS｜校验字变了：六→十")], rows)
    assert not left and done[0][5] == "重切后字落在新增格，标点跟字"
    assert p["punctuations"][0]["anchor"] == "2:7:11" and p["punctuations"][0]["u"] == 35391


def test_punct_follows_char_when_column_boxes_shift_by_one():
    """史記 42:43:4：整列框平移一格（商及旦 的框各挪一号），文本读序不变，after 标点校验字 及 仍在原格号上。"""
    char = {"pages": [{"columns": [{"cells": [{"a": "43:4:9", "c": "商", "u": 8827}, {"a": "43:4:10", "c": "及", "u": 8828},
                                             {"a": "43:4:11", "c": "旦", "u": 28230}]}]}]}
    p = {"punctuations": [{"mark": "，", "kind": "point", "pos": "after", "anchor": "43:4:10", "pre_char": "及", "u": 8827}]}
    left, done = _retarget_left_punct(p, char, [("punct", "#0", "43:4:10", "43:4:9", "，", "ANCHOR_MISS｜校验字变了：及→商")], [])
    assert not left and p["punctuations"][0]["anchor"] == "43:4:10" and p["punctuations"][0]["u"] == 8828


def test_punct_not_moved_when_old_key_char_differs():
    char = {"pages": [{"columns": [{"cells": [{"a": "43:4:9", "c": "商", "u": 1}, {"a": "43:4:10", "c": "旦", "u": 2}]}]}]}
    p = {"punctuations": [{"mark": "，", "kind": "point", "pos": "after", "anchor": "43:4:10", "pre_char": "及", "u": 8827}]}
    row = ("punct", "#0", "43:4:10", "43:4:9", "，", "ANCHOR_MISS｜校验字变了：及→商")
    left, done = _retarget_left_punct(p, char, [row], [])
    assert left == [row] and not done


def test_break_after_deleted_cell_goes_to_previous_live_cell_in_column():
    """朱楓林集册1 25:2:6：同列改号（旧 2:4→新 2:1），其后 5、6 被删；断段挂到新 25:2:1 之后。"""
    char = {"pages": [{"columns": [{"cells": [{"a": "25:2:1", "c": "其", "u": 7}]}]}]}
    p = {"punctuations": [{"mark": "\n\n", "kind": "break", "pos": "after", "anchor": "25:2:6", "pre_char": "二", "u": 1456}]}
    rows = [dict(old="25:2:4", new="25:2:1", kind="改号"), dict(old="25:2:5", new="", kind="删"), dict(old="25:2:6", new="", kind="删")]
    left, done = _retarget_left_punct(p, char, [("punct", "#0", "25:2:6", "", "\n\n", "ADD_DEL｜旧格无对应（删除格）")], rows)
    assert not left and p["punctuations"][0]["anchor"] == "25:2:1" and p["punctuations"][0]["pre_char"] == "其"
    # 中间有活格（改号来的别的新格）→ 不动
    rows2 = [dict(old="25:2:4", new="25:2:1", kind="改号"), dict(old="25:2:5", new="25:2:2", kind="改号"), dict(old="25:2:6", new="", kind="删")]
    p2 = {"punctuations": [{"mark": "\n\n", "kind": "break", "pos": "after", "anchor": "25:2:6", "pre_char": "二", "u": 1456}]}
    char2 = {"pages": [{"columns": [{"cells": [{"a": "25:2:1", "c": "其"}, {"a": "25:2:2", "c": "云"}]}]}]}
    left, done = _retarget_left_punct(p2, char2, [("punct", "#0", "25:2:6", "", "\n\n", "ADD_DEL｜旧格无对应（删除格）")], rows2)
    assert p2["punctuations"][0]["anchor"] == "25:2:2"      # 最近的活格是 25:2:2（读序上就在它后面）


def test_retarget_finds_punct_when_index_shifted():
    """报告序号在 remap 删标点后错位：按（锚点＋标点）唯一找回，仍能迁（后汉书 04）。"""
    char = _p140([("10", "麄", 27661)])
    rows = [dict(old="140:8:10", new="140:8:10", kind="同格", note="按u"),
            dict(old="140:8:11b", new="", kind="删", note="u27663 删掉")]
    punct = {"punctuations": [{"mark": "#", "kind": "heading", "pos": "before", "anchor": "140:8:10", "u": 27661},
                              {"mark": "。", "kind": "point", "pos": "after", "pre_char": "一", "anchor": "140:8:11b", "u": 27663}]}
    left = [["punct", "#5", "140:8:11b", "", "。", "ADD_DEL｜旧格无对应（删除格）"]]
    rest, done = _retarget_left_punct(punct, char, left, rows)
    assert rest == [] and len(done) == 1
