"""换页后专名／标点锚点按字重找（GM3 12-28，汉书线：28 第2页「班固」「衡山」，同类 23:5、29:2、18:92）。"""
from guji_manager.swap import reanchor as RA


def _char(pages: dict[int, list[tuple[str, str, int]]]) -> dict:
    return {"pages": [{"page": p, "columns": [{"cells": [{"a": a, "c": c, "u": u} for a, c, u in cells]}]} for p, cells in pages.items()]}


def _ent(eid, text, s, e, us, ue):
    return {"entities": [{"id": eid, "text": text, "anchor": {"start": s, "end": e}, "u_start": us, "u_end": ue}]}


# 旧页：…漢 班 固 …；新页换页后「班」旧格并掉，字换了新 u
OLD = _char({2: [("2:3:15", "書", 58), ("2:3:16", "班", 59), ("2:3:17", "固", 60), ("2:3:18", "撰", 61)]})
NEW = _char({2: [("2:3:5", "書", 58), ("2:3:6", "班", 900), ("2:3:7", "固", 60), ("2:3:8", "撰", 61)]})
ROWS = [dict(old="2:3:16", new="", kind="删"), dict(old="2:3:15", new="2:3:5", kind="改号")]


def test_banggu_follows_text_to_new_cells():
    e = _ent("e2", "班固", "2:3:16", "2:3:17", 59, 60)
    done, skipped = RA.reanchor_entity_by_text(e, OLD, NEW, ROWS)
    x = e["entities"][0]
    assert not skipped and len(done) == 1 and done[0]["old_u"] == "59–60" and done[0]["new_u"] == "900–60" and done[0]["new"] == "2:3:6–2:3:7"
    assert x["anchor"] == {"start": "2:3:6", "end": "2:3:7"} and (x["u_start"], x["u_end"]) == (900, 60) and x["text"] == "班固"


def test_hengshan_with_neighbour_context():
    old = _char({2: [("2:5:3", "南", 88), ("2:5:4", "衡", 89), ("2:5:5", "山", 90), ("2:5:6", "王", 91)]})
    new = _char({2: [("2:5:2", "南", 88), ("2:5:3", "衡", 89), ("2:5:4", "山", 777), ("2:5:5", "王", 91)]})
    rows = [dict(old="2:5:5", new="", kind="删")]
    e = _ent("e438", "衡山", "2:5:4", "2:5:5", 89, 90)
    done, skipped = RA.reanchor_entity_by_text(e, old, new, rows)
    x = e["entities"][0]
    assert not skipped and x["anchor"] == {"start": "2:5:3", "end": "2:5:4"} and (x["u_start"], x["u_end"]) == (89, 777)


def test_not_changed_page_is_not_touched_and_listed():
    e = _ent("e2", "班固", "2:3:16", "2:3:17", 59, 60)
    done, skipped = RA.reanchor_entity_by_text(e, OLD, NEW, [dict(old="9:1:1", new="9:1:1", kind="删")])
    assert not done and "不在换掉的页" in skipped[0][3] and e["entities"][0]["anchor"]["start"] == "2:3:16"


def test_same_name_twice_in_new_page_not_attached():
    new = _char({2: [("2:3:5", "班", 1), ("2:3:6", "固", 2), ("2:3:7", "班", 3), ("2:3:8", "固", 4)]})
    e = _ent("e2", "班固", "2:3:16", "2:3:17", 59, 60)
    done, skipped = RA.reanchor_entity_by_text(e, OLD, new, ROWS)
    assert not done and "2 次" in skipped[0][3]


def test_same_name_twice_in_old_page_not_attached():
    old = _char({2: [("2:3:1", "班", 1), ("2:3:2", "固", 2), ("2:3:3", "班", 3), ("2:3:4", "固", 4)]})
    e = _ent("e2", "班固", "2:3:1", "2:3:2", 1, 2)
    done, skipped = RA.reanchor_entity_by_text(e, old, NEW, ROWS)
    assert not done and skipped and "旧页" in skipped[0][3]


def test_text_length_changed_not_attached():
    new = _char({2: [("2:3:5", "書", 58), ("2:3:6", "班", 900), ("2:3:7", "氏", 901), ("2:3:8", "撰", 61)]})
    e = _ent("e2", "班固", "2:3:16", "2:3:17", 59, 60)
    done, skipped = RA.reanchor_entity_by_text(e, OLD, new, ROWS)
    assert not done and "0 次" in skipped[0][3]


def test_stop_list_cell_not_attached():
    e = _ent("e2", "班固", "2:3:16", "2:3:17", 59, 60)
    done, skipped = RA.reanchor_entity_by_text(e, OLD, NEW, ROWS, stop_check=lambda u: "在停落名单" if u == 900 else None)
    assert not done and "停落" in skipped[0][3]


def test_context_mismatch_not_attached():
    new = _char({2: [("2:3:5", "他", 58), ("2:3:6", "班", 900), ("2:3:7", "固", 60), ("2:3:8", "也", 61)]})
    e = _ent("e2", "班固", "2:3:16", "2:3:17", 59, 60)
    done, skipped = RA.reanchor_entity_by_text(e, OLD, new, ROWS)
    assert not done and "前后文不一致" in skipped[0][3]


def test_one_side_matching_is_not_enough_when_both_sides_exist():
    new = _char({2: [("2:3:5", "書", 58), ("2:3:6", "班", 900), ("2:3:7", "固", 60), ("2:3:8", "也", 61)]})     # 前同、后不同
    e = _ent("e2", "班固", "2:3:16", "2:3:17", 59, 60)
    done, skipped = RA.reanchor_entity_by_text(e, OLD, new, ROWS)
    assert not done and "前后文不一致" in skipped[0][3]


def test_page_head_entity_single_side_allowed_only_when_new_also_head():
    old = _char({2: [("2:1:1", "班", 1), ("2:1:2", "固", 2), ("2:1:3", "撰", 3)]})
    ok = _char({2: [("2:1:5", "班", 9), ("2:1:6", "固", 2), ("2:1:7", "撰", 3)]})
    bad = _char({2: [("2:1:4", "他", 8), ("2:1:5", "班", 9), ("2:1:6", "固", 2), ("2:1:7", "撰", 3)]})
    e = _ent("e2", "班固", "2:1:1", "2:1:2", 1, 2)
    assert RA.reanchor_entity_by_text(e, old, ok, [dict(old="2:1:1", new="2:1:1", kind="改号")])[0]
    e = _ent("e2", "班固", "2:1:1", "2:1:2", 1, 2)
    done, skipped = RA.reanchor_entity_by_text(e, old, bad, [dict(old="2:1:1", new="2:1:2", kind="改号")])
    assert not done and "前后文不一致" in skipped[0][3]


def test_far_away_hit_not_attached():
    filler = [(f"2:{c}:{k}", "甲", 1000 + c * 10 + k) for c in range(1, 4) for k in range(1, 4)]    # 列高 3，窗口 6
    new = _char({2: [("2:9:1", "書", 58), ("2:9:2", "班", 900), ("2:9:3", "固", 60), ("2:9:4", "撰", 61)] + filler})
    old = _char({2: filler + [("2:3:15", "書", 58), ("2:3:16", "班", 59), ("2:3:17", "固", 60), ("2:3:18", "撰", 61)]})
    e = _ent("e2", "班固", "2:3:16", "2:3:17", 59, 60)
    done, skipped = RA.reanchor_entity_by_text(e, old, new, ROWS)
    assert not done and "窗口" in skipped[0][3]


def test_whole_volume_detected():
    assert RA.whole_volume([dict(old="2:1:1", new="", kind="删")], _char({2: [("2:1:1", "甲", 1)]}))
    two = _char({2: [("2:1:1", "甲", 1)], 3: [("3:1:1", "乙", 2)]})
    assert not RA.whole_volume([dict(old="2:1:1", new="", kind="删")], two)
    assert RA.whole_volume([dict(old="2:1:1", new="", kind="删"), dict(old="3:1:1", new="3:1:2", kind="改号")], two)


def test_fitting_entity_left_alone():
    e = _ent("e2", "班固", "2:3:6", "2:3:7", 900, 60)
    assert RA.reanchor_entity_by_text(e, OLD, NEW, ROWS) == ([], [])


def test_punct_follows_context_window():
    p = {"punctuations": [{"id": "p1", "anchor": "2:3:17", "pre_char": "固", "u": 60}]}
    old = _char({2: [("2:3:15", "書", 58), ("2:3:16", "班", 59), ("2:3:17", "固", 60), ("2:3:18", "撰", 61)]})
    new = _char({2: [("2:3:5", "書", 58), ("2:3:6", "班", 900), ("2:3:7", "固", 901), ("2:3:8", "撰", 61)]})
    done, skipped = RA.reanchor_punct_by_context(p, old, new, ROWS)
    x = p["punctuations"][0]
    assert not skipped and x["anchor"] == "2:3:7" and x["u"] == 901 and done[0]["new"] == "2:3:7"


def test_punct_ambiguous_window_not_moved():
    p = {"punctuations": [{"id": "p1", "anchor": "2:3:17", "pre_char": "固", "u": 60}]}
    new = _char({2: [("2:3:5", "書", 1), ("2:3:6", "班", 2), ("2:3:7", "固", 3), ("2:3:8", "撰", 4),
                     ("2:3:9", "書", 5), ("2:3:10", "班", 6), ("2:3:11", "固", 7), ("2:3:12", "撰", 8)]})
    old = _char({2: [("2:3:15", "書", 58), ("2:3:16", "班", 59), ("2:3:17", "固", 60), ("2:3:18", "撰", 61)]})
    done, skipped = RA.reanchor_punct_by_context(p, old, new, ROWS)
    assert not done and "2 次" in skipped[0][3] and p["punctuations"][0]["anchor"] == "2:3:17"


def test_cross_page_entity_that_still_reads_is_silent():
    old = _char({2: [("2:8:20", "甲", 1), ("2:8:21", "貫", 2)], 3: [("3:1:1", "高", 3), ("3:1:2", "乙", 4)]})
    new = _char({2: [("2:8:20", "甲", 1), ("2:8:21", "貫", 2)], 3: [("3:1:1", "高", 3), ("3:1:2", "乙", 4)]})
    e = _ent("e10", "貫高", "2:8:21", "3:1:1", 2, 3)
    assert RA.reanchor_entity_by_text(e, old, new, [dict(old="5:1:1", new="", kind="删")]) == ([], [])


def test_cross_page_entity_broken_on_changed_page_is_listed_not_lost():
    old = _char({2: [("2:8:21", "貫", 2)], 3: [("3:1:1", "高", 3)]})
    new = _char({2: [("2:8:9", "貫", 22)], 3: [("3:1:1", "高", 3)]})
    e = _ent("e10", "貫高", "2:8:21", "3:1:1", 2, 3)
    done, skipped = RA.reanchor_entity_by_text(e, old, new, [dict(old="2:8:21", new="2:8:9", kind="改号")])
    assert not done and "跨页" in skipped[0][3] and e["entities"][0]["anchor"]["start"] == "2:8:21"
    e2 = _ent("e10", "貫高", "2:8:21", "3:1:1", 2, 3)
    assert RA.reanchor_entity_by_text(e2, old, new, [dict(old="7:1:1", new="", kind="删")])[1] == []     # 两页都没换：不列
