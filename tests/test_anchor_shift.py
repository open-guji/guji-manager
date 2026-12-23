from guji_manager.uid import anchor_shift as A
from guji_manager.uid.shift import right_shift_from_tables


def _pt(*rows):
    return {"pages": [{"seq": s, "page": p, "sha256": sh, "src": "s1:x", "ops": ops} for s, p, sh, ops in rows]}


def test_right_shift_uses_right_edge_and_y():
    old = _pt(("1a", 7, "a", [{"crop": [100, 50, 1000, 2000]}]), ("1b", 8, "b", [{"crop": [0, 0, 10, 10]}]))
    new = _pt(("1a", 7, "a2", [{"crop": [60, 34, 1100, 2000]}]), ("1b", 8, "b", [{"crop": [0, 0, 10, 10]}]))
    # 右缘 (60+1100)−(100+1000)=60；y 旧上−新上=16
    assert right_shift_from_tables(old, new) == {7: (60.0, 16.0)}


def test_plan_shifts_box_and_cross_checks_u_cell():
    items = [{"event": "e1", "key": "14:33:7:5a", "ts": "t", "shape": "s", "u": 5, "page": 33, "bbox": [100, 200, 140, 240]},
             {"event": "e2", "key": "14:33:2:6a", "ts": "t", "shape": "s", "u": 6, "page": 33, "bbox": [300, 200, 340, 240]},
             {"event": "e3", "key": "14:34:1:1", "ts": "t", "shape": "s", "u": 7, "page": 34, "bbox": [1, 2, 3, 4]}]
    boxes = {5: ([160, 216, 200, 256], "14:33:6:5a"), 6: ([900, 900, 940, 940], "14:33:1:6a")}
    rows, bad = A.plan(items, {33: (60.0, 16.0)}, lambda p, u: boxes[u], new_rev=9, old_rev=3)
    assert [r["event"] for r in rows] == ["e1"] and rows[0]["anchor"]["bbox"] == [160.0, 216.0, 200.0, 256.0]
    assert rows[0]["anchor"]["source_rev"] == 9 and rows[0]["anchor"]["space"] == "raw_page_px@top-right"
    assert [b["event"] for b in bad] == ["e2"] and "对不上" in bad[0]["why"]       # e3 不在平移页：不管
