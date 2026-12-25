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


def _tab(rev, created, left, status="final"):
    return (rev, created, {"status": status, "created": created, "pages": [{"seq": "1a", "page": 7, "sha256": f"s{rev}", "src": "s1:x",
                                                                          "ops": [{"crop": [left, 50, 1000, 2000]}]}]})


def test_rev_at_and_auto_shifts_per_page_time():
    from guji_manager.uid.shift import rev_at, auto_shifts
    hist = [_tab(1, "2026-12-01T00:00:00Z", 300), _tab(2, "2026-12-20T00:00:00Z", 250), _tab(3, "2026-12-22T00:00:00Z", 200)]
    assert rev_at(hist, "2026-12-13T05:00:00Z") == 1 and rev_at(hist, "2026-12-21T00:00:00Z") == 2 and rev_at(hist, "2026-11-01T00:00:00Z") == 1
    sh, used = auto_shifts(hist, 3, {7: "2026-12-13T05:00:00Z"})
    assert sh == {7: (100.0, 0.0)} and used == {7: 1}                    # 账／裁决在 r1 时代：r1→r3
    sh, used = auto_shifts(hist, 3, {7: "2026-12-21T00:00:00Z"}, right=True)
    assert used == {7: 2} and sh[7][0] == -50.0                           # 右缘：(200+1000)−(250+1000)
    assert auto_shifts(hist, 3, {7: "2026-12-23T00:00:00Z"})[0] == {}     # 账已在现行版：不平移
    import pytest
    with pytest.raises(ValueError, match="对不上"):
        auto_shifts(hist, 3, {7: "2026-12-13T05:00:00Z"}, expect_old=2)    # 人填 r2 与自动 r1 不符：停
    assert auto_shifts(hist, 3, {7: "2026-12-13T05:00:00Z"}, expect_old=1)[0]


def test_staged_rev_not_counted_as_in_use(monkeypatch):
    from guji_manager.datastore import sources as S
    from guji_manager.uid import shift as SH
    tabs = {1: _tab(1, "2026-12-01T00:00:00Z", 300)[2], 2: _tab(2, "2026-12-10T00:00:00Z", 250, "staged")[2]}
    monkeypatch.setattr(S, "revisions", lambda src, b, v: [1, 2])
    monkeypatch.setattr(S, "read_table", lambda src, b, v, r: tabs[r])
    monkeypatch.setattr(S, "norm_vol", lambda v: v)
    assert [r for r, _, _ in SH.rev_history(None, "b", "1")] == [1]
    assert [r for r, _, _ in SH.rev_history(None, "b", "1", extra_rev=2)] == [1, 2]


def test_plan_u_lost_falls_back_to_box_and_char():
    items = [{"event": f"e{i}", "key": f"14:83:8:{i}", "ts": "t", "shape": sh, "u": i, "page": 83, "bbox": [100, 200, 140, 240]}
             for i, sh in ((1, "仕"), (2, "逋"), (3, "全"), (4, None))]
    hits = {"e1": [(0.72, "14:83:8:12b", "仕"), (0.06, "14:83:8:12a", "曰")],
            "e2": [(0.9, "14:83:7:2", "年"), (0.0, "14:83:8:1", "陵")],      # 字对不上
            "e3": [],                                                      # 版心残字：新框处没格
            "e4": [(0.9, "14:83:7:3", "一"), (0.0, "14:83:8:1", "陵")]}       # 裁定没带字
    seq = iter(["e1", "e2", "e3", "e4"])
    rows, bad = A.plan(items, {83: (0.0, 0.0)}, lambda p, u: (None, f"u{u} 不在本页现行账行"), new_rev=2,
                       match_box=lambda p, b: hits[next(seq)])
    assert [r["event"] for r in rows] == ["e1"] and rows[0]["evidence"]["method"] == "shift+char" and rows[0]["evidence"]["u_lost"]
    assert [b["event"] for b in bad] == ["e2", "e3", "e4"] and all(b["u_lost"] for b in bad)
