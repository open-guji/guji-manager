"""框几何导出：cv frame_detect 的 in_frame.poly／circ（右上原点）→ guji-page 字框 `fr` → cord 页 `frames` 表＋`cells[].fr` 下标（左上原点 canvas）。

没带几何的格（没开 geometry、旧产物）一字不变；weak 框不进标注层。"""
from __future__ import annotations

import copy

import pytest

from guji_manager.formats import guji_char_cord as cc
from guji_manager.formats import guji_format as gf
from guji_manager.formats import guji_page as gp
from guji_manager.formats.guji_page_cv import frame_geom, from_cv_products
from guji_manager.output import annotation_export as ae
from open_guji_cv.core.spec import page_key
from open_guji_cv.products.store import ProductStore
from test_guji_page_format import BOOK, META, PAGE, _write

POLY = [[1000.0, 100.0], [900.0, 100.0], [880.0, 120.0], [880.0, 400.0], [900.0, 420.0], [1000.0, 420.0], [1020.0, 400.0], [1020.0, 120.0]]


@pytest.fixture
def store(tmp_path):
    st = ProductStore(tmp_path / "products")
    _write(st)
    return st


def _mark(store, in_frame, slot=5, col=2):
    key = page_key(PAGE)
    chars = store.read(BOOK, "cell_shrink", key, "char_index")
    r = next(r for c in chars.columns if c.col == col for r in c.chars if r.slot == slot)
    r.in_frame = in_frame
    store.write(BOOK, "cell_shrink", key, {"char_index": chars})
    return r


def test_frame_geom_converts_tr_to_tl():
    g = frame_geom({"kind": "shuming", "group": 0, "pos": 0, "n": 2, "poly": POLY}, 1200)
    assert g["k"] == "s" and len(g["p"]) == 16
    assert g["p"][:2] == [1199 - 1000.0, 100.0]                       # x_tl＝(W-1)-x_tr
    c = frame_geom({"kind": "circle", "group": 0, "pos": 0, "n": 1, "circ": [800.0, 300.0, 70.5]}, 1200)
    assert c == {"k": "c", "p": [399.0, 300.0, 70.5]}
    for bad in (None, {"kind": "shuming"}, {"kind": "shuming", "poly": POLY[:3]}, {"kind": "circle", "circ": [1, 2]}):
        assert frame_geom(bad, 1200) is None


def test_no_geometry_page_unchanged(store):
    base = from_cv_products(store, BOOK, PAGE, copy.deepcopy(META))
    _mark(store, {"kind": "shuming", "group": 0, "pos": 0, "n": 1})        # 在框里，但产物没几何
    out = from_cv_products(store, BOOK, PAGE, copy.deepcopy(META))
    assert out == base and not any("fr" in g for g in out["glyphs"])


def test_fr_reaches_cord_cell(store):
    r = _mark(store, {"kind": "shuming", "group": 0, "pos": 0, "n": 1, "poly": POLY})
    page = from_cv_products(store, BOOK, PAGE, copy.deepcopy(META))
    g = next(g for g in page["glyphs"] if g["cv_id"] == r.id)
    assert g["fr"]["k"] == "s" and gp.check(page) == []
    files = gf.to_guji_format([page], chapter="001")
    pj = files["001.pages.json"]
    umap = {c["a"]: i + 1 for i, c in enumerate(c for p in pj["pages"] for c in p["cells"])}
    new, _ = cc.from_pages_json(pj, zi=files["001.zi.json"], norm=files["001.norm.json"], version="0.1.0", keys="cv", chapter="001",
                                uids={"map": {f"{BOOK}:{k}": v for k, v in umap.items()}, "u_max": len(umap), "u_retired": []})
    cord = new["001.cord.json"]
    cells = {c["a"]: c for p in cord["pages"] for c in p["cells"]}
    pg = next(p for p in cord["pages"] if p["page"] == PAGE)
    assert pg["frames"] == [g["fr"]] and cells[f"{PAGE}:2:5"]["fr"] == 0     # 页内框几何表＋格上写下标
    assert sum("fr" in c for c in cells.values()) == 1                 # 只框里的格有
    assert cc.validate(cord, "cord") == []


def test_weak_frames_skip_annotation():
    class Ch:
        def __init__(self, i, fr):
            self.id, self.in_frame = i, fr

    class Col:
        col = 1

        def __init__(self, chars):
            self.chars = chars

    class V:
        def __init__(self, cols):
            self.columns = cols

    strong = {"kind": "shuming", "group": 0, "pos": 0, "n": 1}
    weak = {"kind": "shuming", "group": 1, "pos": 0, "n": 1, "weak": True}
    got = ae.frames_of(V([Col([Ch("b:1:1:1a", strong), Ch("b:1:1:2a", weak)])]))
    assert [g["cells"] for g in got] == [["b:1:1:1a"]]


def test_continued_frame_pieces_merge_by_fid():
    """cv seam_open：跨小行／跨列续框，同 fid 的各片合成一个框（按 part、pos 排）；无 fid 的仍按 (kind, group, 列)。"""
    class Ch:
        def __init__(self, i, fr):
            self.id, self.in_frame = i, fr

    class Col:
        def __init__(self, col, chars):
            self.col, self.chars = col, chars

    class V:
        def __init__(self, cols):
            self.columns = cols

    p0 = {"kind": "shuming", "group": 0, "pos": 0, "n": 1, "fid": 3, "part": 0, "parts": 2, "cont": "next"}
    p1 = [{"kind": "shuming", "group": 0, "pos": i, "n": 2, "fid": 3, "part": 1, "parts": 2} for i in (0, 1)]
    other = {"kind": "shuming", "group": 1, "pos": 0, "n": 1}
    got = ae.frames_of(V([Col(2, [Ch("b:1:2:24b", p0), Ch("b:1:2:23b", other)]),
                          Col(3, [Ch("b:1:3:1a", p1[0]), Ch("b:1:3:2a", p1[1])])]))
    cells = sorted(g["cells"] for g in got)
    assert cells == [["b:1:2:23b"], ["b:1:2:24b", "b:1:3:1a", "b:1:3:2a"]]


def test_frames_of_carries_pgedge():
    class Ch:
        def __init__(self, i, fr):
            self.id, self.in_frame = i, fr

    class Col:
        col = 1

        def __init__(self, chars):
            self.chars = chars

    class V:
        def __init__(self, cols):
            self.columns = cols

    got = ae.frames_of(V([Col([Ch("b:1:1:9a", {"kind": "shuming", "group": 0, "pos": 0, "fid": 1, "part": 0, "pgedge": "next"}),
                               Ch("b:1:1:2a", {"kind": "shuming", "group": 1, "pos": 0})])]))
    assert sorted(((g.get("pgedge") or "", g["cells"][0]) for g in got)) == [("", "b:1:1:2a"), ("next", "b:1:1:9a")]
