"""blank_cells：账有书无的格里分出空格／有墨无字（GM2 12-24）。"""
import json
from guji_manager.ops.blank_cells import judge_fn


def _w(root, vol, step, pg, obj):
    d = root / vol / step
    d.mkdir(parents=True, exist_ok=True)
    (d / f"p{pg:04d}.json").write_text(json.dumps(obj), encoding="utf-8")


def _cd(cells):
    return {"char_decide": {"columns": [{"col": 1, "ok": True, "chars": [{"id": f"01:5:{c}", "char": ch, "admit": True} for c, ch in cells]}]}}


def _sh(cells):
    return {"char_index": {"columns": [{"chars": [{"id": f"01:5:{c}", "cell_type": t, "ink_ratio": r} for c, t, r in cells]}]}}


def test_char_decide_ink_and_column_ends(tmp_path):
    _w(tmp_path, "01", "char_decide", 5, _cd([("1:3", "甲"), ("1:4", "乙"), ("1:6", "丙")]))
    j = judge_fn(tmp_path, "01")
    assert j("5:1:4")[0] == "ink"          # 包有字、书文没有 → 有墨无字
    assert j("5:1:1")[0] == "blank"        # 列首（第一个有墨格之前）
    assert j("5:1:9")[0] == "blank"        # 列尾
    assert j("5:1:5")[0] is None           # 夹在有墨格之间、包里无此格 → 判不出，不算空格
    assert j("5:2:1")[0] is None           # 本列包里全无有墨格 → 判不出


def test_shrink_ink_thresholds_and_empty(tmp_path):
    _w(tmp_path, "01", "cell_shrink", 5, _sh([("1:2", "char", 0.25), ("1:3", "char", 0.01), ("1:4", "empty", 0.0), ("1:5", "char", 0.06), ("1:7", "char", 0.3)]))
    j = judge_fn(tmp_path, "01")
    assert j("5:1:2")[0] == "ink"
    assert j("5:1:3")[0] == "blank"        # 墨量 <0.03
    assert j("5:1:4")[0] == "blank"        # cell_type=empty
    assert j("5:1:5")[0] is None           # 墨量介于有无之间
    assert j("5:1:6")[0] is None           # 夹在 1:2 与 1:7 两个有墨格之间


def test_whole_page_and_no_product(tmp_path):
    _w(tmp_path, "01", "char_decide", 6, {"char_decide": {"columns": [{"col": 1, "ok": True, "chars": []}]}})
    _w(tmp_path, "01", "char_decide", 7, {"char_decide": {"columns": [{"col": 1, "ok": False, "chars": []}]}})
    j = judge_fn(tmp_path, "01")
    assert j("6:1:1")[0] == "blank"        # 整页无格且每列 ok
    assert j("7:1:1")[0] is None           # 整页无格但有列报错：不当空
    assert j("9:1:1") == (None, "无包产物")  # 没有产物的页判不出，不当通过
    assert j("5:1:2.2")[0] is None         # 叠格后缀不判
