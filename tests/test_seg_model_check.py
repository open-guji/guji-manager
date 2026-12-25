"""`guji seg model-check`：产物框与模型的格逐框比位置。几何用手写的框，模型用假的 predict，不取权重。"""
import json

import numpy as np
import pytest

from guji_manager import seg_model_check as mk
from guji_manager.colnet import _pad_short
from guji_manager.seg_model_check import Box, compare


def _col(n=6, side="f", h=100):
    return [Box(side, [0, i * h + 5, 80, i * h + 95], i + 1, "" if side == "f" else side) for i in range(n)]


def _model(n=6, kind="char", h=100):
    return [(kind, i * h, i * h + h) for i in range(n)]


def _kinds(cells, model):
    return [a.kind for a in compare(cells, model)]


def test_same_cut_no_alarm():
    assert _kinds(_col(), _model()) == []


def test_missing_first_char_even_when_count_matches():
    """首字没框、末尾多框一条版框线：格数一样，比格数看不出来。"""
    cells = _col()[1:] + [Box("f", [0, 620, 80, 640], 7, "")]
    got = compare(cells, _model())
    assert [a.kind for a in got] == ["漏框", "版框线"]
    assert got[0].prev is None and got[0].next.slot == 2


def test_two_chars_in_one_box():
    cells = _col()
    cells[2:4] = [Box("f", [0, 205, 80, 395], 3, "")]
    assert _kinds(cells, _model()) == ["并字"]


def test_jiazhu_pair_in_one_whole_box():
    model = [("a", 0, 100), ("b", 0, 100)] + _model()[1:]
    assert _kinds(_col(), model) == ["并字"]


def test_two_chars_in_one_box_counts_as_missing_char():
    """两字并一框，书文只出一个字：要算少 1 字；框只是偏了、数得平的不算（脉经「當溫之」，12-25）。"""
    def miss(cells, model):
        for a in compare(cells, model):
            if a.kind in ("并字", "漏框"):
                return mk.missing(a, cells, model)
    cells = _col()
    cells[2:4] = [Box("f", [0, 205, 80, 395], 3, "")]
    assert miss(cells, _model()) == 1
    shifted = _col()
    shifted[2:4] = [Box("f", [0, 205, 80, 355], 3, ""), Box("f", [0, 360, 80, 395], 4, "")]
    assert miss(shifted, _model()) == 0
    assert miss(_col()[1:], _model()) == 1
    assert miss(_col(), [("a", 0, 100), ("b", 0, 100)] + _model()[1:]) == 1
    gone = _col()[:1] + _col()[4:]                         # 连丢三字：每处各算 1，不把邻格的算进来
    assert [mk.missing(a, gone, _model()) for a in compare(gone, _model())] == [1, 1, 1]


def test_split_char_and_jiazhu_pair_is_not_split():
    cells = _col()
    cells[2:3] = [Box("f", [0, 205, 80, 245], 3, ""), Box("f", [0, 250, 80, 295], 4, "")]
    got = compare(cells, _model())
    assert [a.kind for a in got] == ["一字两框"] and len(got[0].also) == 1
    pair = [Box("a", [0, 5, 40, 95], 1, "a"), Box("b", [40, 5, 80, 95], 1, "b")] + _col()[1:]
    assert "一字两框" not in _kinds(pair, _model())


def test_overrun_into_next_char():
    cells = _col()
    cells[2] = Box("f", [0, 205, 80, 340], 3, "")
    assert _kinds(cells, _model()) == ["框带进邻字"]


def test_half_written_as_whole_is_second_tier():
    model = [("a", 0, 100)] + _model()[1:]
    assert _kinds(_col(), model) == ["整格半格写法不同"]
    assert not set(mk.FIRST) & set(mk.SECOND)


def test_thin_yi_in_other_side_is_not_missing():
    """「一」的框很扁、写成整格，模型给的是右半格：写法不同，不是漏框。"""
    cells = _col()
    cells[2] = Box("f", [0, 245, 80, 258], 3, "")
    model = _model()[:2] + [("a", 200, 300)] + _model()[3:]
    assert _kinds(cells, model) == ["整格半格写法不同"]


def test_model_doubling_one_char_is_not_merge():
    cells = _col(6)
    model = _model(5) + [("a", 500, 560), ("char", 550, 650)]
    assert "并字" not in _kinds(cells, model)


def test_blank_box_is_ignored():
    cells = _col()
    cells.append(Box("f", [0, 700, 80, 790], 7, "", ink=0.0))
    assert _kinds(cells, _model()) == []


def _pack(tmp_path, chars, alt=None, alt_cols=()):
    vol = tmp_path / "01"
    for step in ("cell_shrink", "char_decide"):
        (vol / step).mkdir(parents=True)
    ci = {"columns": [{"col": 3, "chars": chars}], "alt_columns": [{"col": 3, "chars": alt}] if alt else [], "page": 5}
    (vol / "cell_shrink" / "p0005.json").write_text(json.dumps({"char_index": ci}), encoding="utf-8")
    (vol / "cell_shrink" / "_manifest.jsonl").write_text(json.dumps({"key": "p0005", "status": "ok", "cv_commit": "abcdef0123"}) + "\n", encoding="utf-8")
    dec = {"alt_cols": list(alt_cols), "columns": [{"chars": [{"id": c["id"], "char": "字"} for c in chars]}]}
    (vol / "char_decide" / "p0005.json").write_text(json.dumps({"char_decide": dec}), encoding="utf-8")
    return vol


def _chars(n, first=0):
    return [{"id": f"01:5:3:{i + 1}", "slot": i + 1, "sub": None, "cell_type": "char", "bbox_page": [20.0, i * 100 + 105.0, 100.0, i * 100 + 195.0]}
            for i in range(first, n)]


def _gray():
    g = np.full((1000, 300), 255, np.uint8)
    g[100:1000, 205:275] = np.where(np.arange(70) % 4 < 2, 0, 255)       # 字位一片竖纹：每个框都有墨也有白
    return g


def _predict(n):
    def f(img):
        return [("char", i * 100 + 100 - f.top, i * 100 + 200 - f.top) for i in range(n)]
    f.top = 0
    return f


@pytest.fixture
def predict7(monkeypatch):
    p = _predict(7)
    real = mk.check_column

    def wrap(col, gray, predict, width=None):
        ys = [q["bbox_page"][1] for q in col["chars"]]
        predict.top = max(0, int(min(ys) - 80 * 1.15))      # 与 check_column 的列窗上边同一算法
        return real(col, gray, predict, width)
    monkeypatch.setattr(mk, "check_column", wrap)
    return p


def test_volume_reads_final_view(tmp_path, predict7):
    """主切法漏首字、备选切法是对的：收尾选了备选就不报，没选就报。"""
    bad, good = _chars(7, first=1), _chars(7)
    r = mk.check_volume(_pack(tmp_path / "a", bad, good, alt_cols=[3]), lambda p: _gray(), predict7)
    assert r["checked"] == 1 and r["rows"] == []
    r = mk.check_volume(_pack(tmp_path / "b", bad, good), lambda p: _gray(), predict7)
    assert [x["类型"] for x in r["rows"]] == ["漏框"]


def test_row_carries_address_and_uid(tmp_path, predict7):
    class Led:
        def latest(self):
            return {5: {"map": {"01:5:3:2": 77}, "boxes": {"01:5:3:2": [200, 205, 80, 90]}}}
    r = mk.check_volume(_pack(tmp_path, _chars(7, first=1)), lambda p: _gray(), predict7, book="bk", vol="01", uids=mk.UidIndex(Led()))
    row = r["rows"][0]
    assert (row["u"], row["后格u"], row["source_rev"], row["页:列"]) == ("", "77", "abcdef01", "5:3")
    assert row["框x"] == 200 and row["框w"] == 80            # cord 框左上原点，x 与产物框镜像


def test_emptied_cell_is_named(tmp_path, predict7):
    """格子在、框也在，却判了空（汉书正文「日」被当墨团）：说明里写明判空和旗，现址给到那一格，免得看框的人当误报。"""
    chars = _chars(7)
    chars[2] |= {"cell_type": "empty", "flags": ["ink_blob", "lost_patch"]}
    row, = mk.check_volume(_pack(tmp_path, chars), lambda p: _gray(), predict7)["rows"]
    assert row["类型"] == "漏框" and row["现址"] == "5:3:3（判空）" and "ink_blob" in row["说明"]


def test_uid_needs_matching_box():
    class Led:
        def latest(self):
            return {5: {"map": {"01:5:3:2": 77}, "boxes": {"01:5:3:2": [0, 0, 10, 10]}}}
    ix = mk.UidIndex(Led())
    assert ix.find(5, [500, 500, 50, 50])[0] is None and "对得上" in ix.find(5, [500, 500, 50, 50])[2]
    assert ix.find(6, [0, 0, 10, 10])[0] is None


def test_nonbody_and_short_columns_not_checked(tmp_path, predict7):
    vol = _pack(tmp_path, _chars(4))
    assert mk.check_volume(vol, lambda p: _gray(), predict7, nonbody={"5": "roster"})["skipped"] == [5]
    r = mk.check_volume(vol, lambda p: _gray(), predict7)
    assert (r["checked"], r["short"]) == (0, 1)
    assert mk.check_volume(vol, lambda p: None, predict7)["no_image"] == [5]


def test_model_cell_on_blank_paper_is_not_missing(tmp_path, predict7):
    """段末留白处模型多画一格：没墨，不报漏框；同一处有墨就报。"""
    chars = _chars(6)
    clean = _gray()
    clean[700:800] = 255
    assert mk.check_volume(_pack(tmp_path / "a", chars), lambda p: clean, predict7)["rows"] == []
    assert [x["类型"] for x in mk.check_volume(_pack(tmp_path / "b", chars), lambda p: _gray(), predict7)["rows"]] == ["漏框"]


def test_short_column_borrows_page_width():
    short = {"col": 1, "chars": _chars(4)}
    assert mk.page_width([short]) is None and mk.page_width([short, {"col": 2, "chars": _chars(8)}]) == 80
    p = _predict(4)
    p.top = 13
    assert mk.check_column(short, _gray(), p) is None
    assert mk.check_column(short, _gray(), p, 80) is not None


def test_pad_short_does_not_cross_neighbour():
    got = _pad_short([("char", 0, 40), ("char", 60, 70), ("char", 72, 112)])
    assert got[1][1] >= 40 and got[1][2] <= 72


def test_cuts_row_feeds_model_cuts():
    """报警列的模型格写成 model-cuts 收的格式。"""
    r = mk.cuts_row("37", 51, 7, [("char", 100.04, 210.0), ("a", 210, 300)])
    assert r == {"id": "37:51:7", "cells": [["char", 100.0, 210.0], ["a", 210.0, 300.0]]}


def _ink_pack(tmp_path, with_text=True, windows=True, decided=True):
    """一页 7 个列窗，最左列线之外还有一整列字（网格外整列）；第 3 列有窗有墨却 0 字。"""
    from test_col_leak import _ink_page
    bd, wins, a = _ink_page(with_text=with_text)
    for c, w in wins.items():
        x = 1000 - 1 - (800 - 100 * (c - 1))
        w.update(col=c, right_line={"x_at_top": x, "slope": 0.0}, left_line={"x_at_top": x + 100, "slope": 0.0}, top_y=100, bottom_y=1300)
    vol = _pack(tmp_path, [])
    docs = {"border_detect": bd}
    if windows:
        docs["column_warp"] = {"column_windows": {"columns": list(wins.values())}}
    for step, doc in docs.items():
        (vol / step).mkdir()
        (vol / step / "p0005.json").write_text(json.dumps(doc), encoding="utf-8")
    if not decided:
        (vol / "char_decide" / "p0005.json").unlink()
    return vol, a


def test_whole_column_outside_grid_is_reported(tmp_path):
    """整列落在列窗外：逐列比对没有这一列可比，要单独报；没字的页不报。"""
    vol, a = _ink_pack(tmp_path, decided=False)
    seen = []
    r = mk.check_volume(vol, lambda p: a, lambda img: [], book="bk", vol="01", on_page=lambda *x: seen.append(x[:2]))
    row, = r["rows"]
    assert (row["类型"], row["页:列"], row["现址"], row["source_rev"]) == (mk.WHOLE, "5:左缘外", "5:左缘外（无格）", "abcdef01")
    assert row["框x"] < 125 and row["框x"] + row["框w"] > 175        # 框盖住那一列字（原图左上原点）
    assert seen[0][0] == 5 and mk.page_tile(a, seen[0][1], "t").shape == (1026, 760, 3)
    assert mk.page_tile(np.zeros((1000, 1000), np.uint8), [], "t")[300, 750].sum() == 0        # 宽页缩到放得下，右边不裁掉
    vol, a = _ink_pack(tmp_path / "b", with_text=False, decided=False)
    assert mk.check_volume(vol, lambda p: a, lambda img: [])["rows"] == []


def test_empty_column_is_reported_without_char_decide(tmp_path):
    """只重切到切字步、没有定字层的产物：有列窗有墨却 0 字的列照样要报，不能不声不响漏掉。"""
    vol, a = _ink_pack(tmp_path, with_text=False, decided=False)
    a = a.copy()
    for c in range(1, 8):                                     # 每列都有字墨
        x = 1000 - 1 - (199 + 100 * (c - 1)) - 100
        for y in range(110, 1190, 90):
            a[y:y + 45, x + 20:x + 80:4] = 0      # 每条竖纹占列高不到六成，不会被当成长竖线去掉
    cell = lambda i, x: {"id": f"c{i}", "slot": i, "cell_type": "char", "bbox_page": [x, 100.0 + i * 90, x + 80, 185.0 + i * 90]}
    cols = [{"col": c, "chars": [] if c == 3 else [cell(i, 210.0 + 100 * (c - 1)) for i in range(1, 12)]} for c in range(1, 8)]
    cols[2]["error"] = "未过交接闸: non_body_column：疑是一列被假竖线劈开"
    (vol / "cell_shrink" / "p0005.json").write_text(json.dumps({"char_index": {"columns": cols}}), encoding="utf-8")
    assert "5:3" in [x["页:列"] for x in mk.check_volume(vol, lambda p: a, lambda img: [])["rows"] if x["类型"] == mk.WHOLE]


def test_missing_steps_are_not_counted_as_clean(tmp_path):
    vol, a = _ink_pack(tmp_path, windows=False)
    r = mk.check_volume(vol, lambda p: a, lambda img: [])
    assert (r["whole_unchecked"], r["rows"]) == ([5], [])


def test_mostly_blank_column_does_not_take_smudge_for_ink():
    """只有几个字、下面全空的长列（字貫 29:9）：列内暗端取不到字墨，空白处的纸斑不算漏框；真有字的照报。"""
    g = np.full((6000, 300), 190, np.uint8)
    g[:, ::6] = 183                                          # 全页淡纹
    boxes = []
    for i in range(6):
        y = 100 + i * 100
        g[y + 30:y + 70, 145:152] = 40
        boxes.append({"id": f"c{i}", "slot": i + 1, "cell_type": "char", "bbox_page": [101.0, y + 5.0, 199.0, y + 95.0]})
    boxes.append({"id": "e", "slot": 7, "cell_type": "char", "bbox_page": [101.0, 5805.0, 199.0, 5895.0]})
    g[2000:2100, 110:190:8] = 150                            # 纸斑
    g[3030:3070, 145:152] = 40                               # 真漏的字
    top = max(0, int(105 - 98 * 1.15))
    ys = [100 + i * 100 for i in range(6)] + [2000, 3000]
    r = mk.check_column({"col": 1, "chars": boxes}, g, lambda img: [("char", y - top, y - top + 100) for y in ys])
    assert [(a.kind, round(a.y0)) for a in r[0] if a.kind == "漏框"] == [("漏框", 3000)]


def test_blank_half_with_frame_line_or_bleed_is_not_missing(monkeypatch):
    """灰度页（康熙）：右半有字、左半是空的，空半格里只有边上的框线和背面透过来的淡墨，不算漏框；真有字的照报。"""
    g = np.full((1000, 300), 190, np.uint8)
    boxes = []
    for i in range(7):
        y = 100 + i * 100
        g[y + 20:y + 80, 165:175] = 40                       # 右半：一竖
        g[y + 20:y + 80, 115:125] = 40 if i != 3 else 140    # 左半：第 4 行只有透墨
        boxes += [{"id": f"r{i}", "slot": i + 1, "sub": "a", "cell_type": "char", "bbox_page": [101.0, y + 5.0, 150.0, y + 95.0]}]
        if i not in (3, 5):                                  # 第 6 行左半真有字、包里没框
            boxes += [{"id": f"l{i}", "slot": i + 1, "sub": "b", "cell_type": "char", "bbox_page": [150.0, y + 5.0, 199.0, y + 95.0]}]
    g[400:500, 100:103] = 40                                 # 空半格外缘的框线
    top = max(0, int(105 - 98 * 1.15))
    r = mk.check_column({"col": 1, "chars": boxes}, g, lambda img: [(k, i * 100 + 100 - top, i * 100 + 200 - top) for i in range(7) for k in "ab"])
    assert [(a.kind, a.side, round(a.y0)) for a in r[0]] == [("漏框", "b", 600)]
