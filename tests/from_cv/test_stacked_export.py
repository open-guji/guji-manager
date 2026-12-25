"""叠格导出：cv 圈内读出叠写（in_frame.ring，两字）的格 → guji-page 两个字（cv_id 带 .1/.2）→ char v0.8／cord v0.4 两格。

没开圈内读字的册（产物里没有 ring）一字不变；人已给字的格不动。"""
from __future__ import annotations

import copy

import pytest

from guji_manager.formats import guji_char_cord as cc
from guji_manager.formats import guji_format as gf
from guji_manager.formats import guji_page as gp
from guji_manager.formats.guji_page_cv import from_cv_products
from open_guji_cv.core.spec import page_key
from open_guji_cv.products.store import ProductStore
from test_guji_page_format import BOOK, META, PAGE, _write

RING = {"text": "十五", "value": 15, "score": 0.81, "margin": 0.3, "alts": [["十五", 0.81], ["十六", 0.5]], "split": 0.5}


@pytest.fixture
def store(tmp_path):
    st = ProductStore(tmp_path / "products")
    _write(st)
    return st


def _mark_ring(store, ring=RING, slot=5, col=2):
    key = page_key(PAGE)
    chars = store.read(BOOK, "cell_shrink", key, "char_index")
    r = next(r for c in chars.columns if c.col == col for r in c.chars if r.slot == slot)
    r.in_frame = {"kind": "circle", "group": 0, "pos": 0, "n": 1, "ring": ring}
    store.write(BOOK, "cell_shrink", key, {"char_index": chars})
    return r


def _export(store):
    return from_cv_products(store, BOOK, PAGE, copy.deepcopy(META))


def test_no_ring_is_unchanged(store):
    assert _export(store) == _export(store)
    page = _export(store)
    assert not any(".1" in g["cv_id"] for g in page["glyphs"])


def test_stacked_cell_becomes_two_glyphs(store):
    base = _export(store)
    r = _mark_ring(store)
    out = _export(store)
    assert len(out["text"]) == len(base["text"]) + 1
    gs = [g for g in out["glyphs"] if g["cv_id"].startswith(r.id)]
    assert [g["cv_id"] for g in gs] == [f"{r.id}.1", f"{r.id}.2"]
    assert "".join(out["text"][g["text"][0]] for g in gs) == "十五"
    assert all(g["review"] == "pending" and "ring_read" in g["flags"] and g["slot"] == 5 for g in gs)
    b1, b2 = gs[0]["box"], gs[1]["box"]
    assert b1[0] == b2[0] and b1[2] == b2[2] and b1[1] + b1[3] == b2[1]      # 上下相接、同宽
    assert gp.check(out) == []


def test_unsure_flag_and_human_cell_untouched(store):
    r = _mark_ring(store, {**RING, "margin": 0.05})
    out = _export(store)
    assert all("ring_unsure" in g["flags"] for g in out["glyphs"] if g["cv_id"].startswith(r.id + "."))
    # 人已给字的格：不拆
    from open_guji_cv.core.spec import page_key as pk
    a = store.read(BOOK, "seed_admit", pk(PAGE), "seed_admit")
    rec = next(x for c in a.columns for x in c.chars if x.id == r.id)
    rec.channel = "human"
    rec.evidence = {"human_char": "按"}
    store.write(BOOK, "seed_admit", f"p{PAGE:04d}", {"seed_admit": a})
    out2 = _export(store)
    assert not any(g["cv_id"].startswith(r.id + ".") for g in out2["glyphs"])


def test_human_cell_split_when_ledger_has_stack(store):
    """康熙 03:35:3:14：整格上有人给的字，但账里已是 .1/.2——force_stack 里的格照拆，整格字不落，notes 列出；没登账的保持单格也列出。"""
    r = _mark_ring(store, {**RING, "margin": 0.5})
    from open_guji_cv.core.spec import page_key as pk
    a = store.read(BOOK, "seed_admit", pk(PAGE), "seed_admit")
    rec = next(x for c in a.columns for x in c.chars if x.id == r.id)
    rec.channel = "human"
    rec.evidence = {"human_char": "士"}
    store.write(BOOK, "seed_admit", f"p{PAGE:04d}", {"seed_admit": a})
    out0 = _export(store)
    assert not any(g["cv_id"].startswith(r.id + ".") for g in out0["glyphs"])       # 没登账：保持单格
    notes: list = []
    out = from_cv_products(store, BOOK, PAGE, copy.deepcopy(META), force_stack={r.id}, stack_notes=notes)
    assert [g["cv_id"] for g in out["glyphs"] if g["cv_id"].startswith(r.id + ".")] == [f"{r.id}.1", f"{r.id}.2"]
    assert notes and notes[0][1].startswith("拆格") and notes[0][2] == "十五"
    notes2: list = []
    from_cv_products(store, BOOK, PAGE, copy.deepcopy(META), stack_notes=notes2)
    assert notes2 and notes2[0][1].startswith("叠写但没登账")


def _convert(store, with_uids=True):
    page = _export(store)
    files = gf.to_guji_format([page], chapter="001")
    pj = files["001.pages.json"]
    umap = {c["a"]: i + 1 for i, c in enumerate(c for p in pj["pages"] for c in p["cells"])}
    uids = {"map": {f"{BOOK}:{k}": v for k, v in umap.items()}, "u_max": len(umap), "u_retired": []} if with_uids else None
    return cc.from_pages_json(pj, zi=files["001.zi.json"], norm=files["001.norm.json"], version="0.1.0", keys="cv",
                              chapter="001", uids=uids)


def test_stacked_without_uid_ledger_is_refused(store):
    _mark_ring(store)
    with pytest.raises(ValueError, match="身份账"):
        _convert(store, with_uids=False)


def test_char_cord_keys_and_schema(store):
    r = _mark_ring(store)
    new, rep = _convert(store)
    char, cord = new["001.char.json"], new["001.cord.json"]
    keys = [c["a"] for p in char["pages"] for col in p["columns"] for c in col["cells"]]
    assert f"{PAGE}:2:5.1" in keys and f"{PAGE}:2:5.2" in keys and f"{PAGE}:2:5" not in keys
    assert char["$schema"].endswith("char/v0.8.json") and cord["$schema"].endswith("cord/v0.4.json")
    cells = {c["a"]: c for p in cord["pages"] for c in p["cells"]}
    assert f"{PAGE}:2:5.1" in cells and f"{PAGE}:2:5.2" in cells
    assert cc.char_schema_for(char).endswith("char/v0.8.json")


def test_uid_source_splits_ring_cell(store, monkeypatch):
    from guji_manager.uid import source
    from guji_manager.uid.match import match_page
    monkeypatch.setattr(source, "cells_sha", lambda st, b, p: "shaX+p")
    before = source.from_products(store, BOOK, PAGE, with_chars=False)
    r = _mark_ring(store)
    after = source.from_products(store, BOOK, PAGE, with_chars=False)
    ids = [c.id for c in after.cells]
    assert r.id not in ids and ids.count(f"{r.id}.1") == 1 and ids.count(f"{r.id}.2") == 1
    assert ids.index(f"{r.id}.1") + 1 == ids.index(f"{r.id}.2")                       # 读序相邻
    assert len(after.cells) == len(before.cells) + 1
    assert after.boxes[f"{r.id}.1"][1] + after.boxes[f"{r.id}.1"][3] == after.boxes[f"{r.id}.2"][1]
    # 账：旧的整圈 u 由「拆」让一半继承，另一半发新号
    pu = {c.id: i + 1 for i, c in enumerate(before.cells)}
    nxt = iter(range(100, 200))
    m = match_page(before.cells, pu, after.cells, lambda: next(nxt))
    old_u = pu[r.id]
    assert sorted(m.map[f"{r.id}.{k}"] for k in (1, 2))[0] in (old_u, 100) and old_u in (m.map[f"{r.id}.1"], m.map[f"{r.id}.2"])
    assert len({m.map[f"{r.id}.1"], m.map[f"{r.id}.2"]}) == 2


def test_ledger_cell_id_accepts_stack_suffix():
    from guji_manager.uid.ledger import parse_cell
    assert parse_cell("vol03:27:7:5.2") == ("vol03", 27)
    assert parse_cell("vol03:27:7:7a.1") == ("vol03", 27)
    with pytest.raises(ValueError):
        parse_cell("vol03:27:7:5.0")


def test_char_cord_validate_stacked(store):
    _mark_ring(store)
    new, _ = _convert(store)
    assert cc.validate(new["001.char.json"], "char") == []
    assert cc.validate(new["001.cord.json"], "cord") == []
    assert cc.check(new["001.char.json"], new["001.cord.json"]) == []


def _frame(store, col, slots, kind, group=0):
    key = page_key(PAGE)
    chars = store.read(BOOK, "cell_shrink", key, "char_index")
    for pos, sl in enumerate(slots):
        r = next(r for c in chars.columns if c.col == col for r in c.chars if r.slot == sl and not r.sub)
        r.in_frame = {**(r.in_frame or {}), "kind": kind, "group": group, "pos": pos, "n": len(slots)}
    store.write(BOOK, "cell_shrink", key, {"char_index": chars})


def test_annotation_export_circle_and_shuming(store):
    from guji_manager.output import annotation_export as ae
    _mark_ring(store)                             # col 2 slot 5：圈十五（叠写）
    _frame(store, 2, [5], "circle")
    _frame(store, 2, [1, 2], "shuming", group=1)    # 列 2 第 1、2 格：書名框（謹＋阙文那格 → 含 □，不标）
    _frame(store, 1, [2, 3], "shuming", group=2)    # 列 1 第 2、3 格：臣等
    new, _ = _convert(store)
    char = new["001.char.json"]
    frames = ae.read_frames(store, BOOK, [PAGE])
    doc = ae.build(char, frames)
    anns = {(x["kind"], x["text"]): x for x in doc["annotations"]}
    c = anns[("circle", "十五")]
    assert c["role"] == "stroke_count" and c["anchor"] == {"start": f"{PAGE}:2:5.1", "end": f"{PAGE}:2:5.2"}
    cells = {x["a"]: x for p in char["pages"] for col in p["columns"] for x in col["cells"]}
    assert (c["u_start"], c["u_end"]) == (cells[c["anchor"]["start"]]["u"], cells[c["anchor"]["end"]]["u"])
    assert ("shuming", "臣等") in anns and "role" not in anns[("shuming", "臣等")]
    assert not any("□" in x["text"] for x in doc["annotations"])
    assert [x["id"] for x in doc["annotations"]] == ["n00001", "n00002"] or len(doc["annotations"]) == 2
    assert cc.validate(doc, "annotation") == []


def test_annotation_none_without_frames(store):
    from guji_manager.output import annotation_export as ae
    new, _ = _convert(store)
    assert ae.build(new["001.char.json"], ae.read_frames(store, BOOK, [PAGE])) is None


@pytest.mark.parametrize("t,v", [("十五", 15), ("十", 10), ("七", 7), ("二十", 20), ("十一", 11), ("增", None), ("十十", None), ("", None)])
def test_stroke_value(t, v):
    from guji_manager.output.annotation_export import stroke_value
    assert stroke_value(t) == v


def test_pending_cells_expand_stack(store):
    """待审单：叠写格一条拆成 .1/.2 两条（同送审原因，带 stack 说明）；不是叠写的格、没开圈内读字的册原样。"""
    from guji_manager.feedback.pending_cells import expand_stacks
    r = _mark_ring(store)
    cell = f"{r.id}".split(":", 1)[1]
    rows = [{"cell": cell, "review": "pending", "pending_reason": "x"}, {"cell": "1:1:1", "review": "pending"}]
    out = expand_stacks(rows, store, BOOK)
    assert [x["cell"] for x in out] == [f"{cell}.1", f"{cell}.2", "1:1:1"]
    assert out[0]["pending_reason"] == "x" and out[1]["stack"] == {"of": cell, "n": 2, "k": 2, "ring_char": "五", "ring_unsure": False}
    assert expand_stacks(rows[:1], ProductStore(store.root / "none"), BOOK) == rows[:1]


def test_patch_reader_cell_regex_accepts_stack():
    from guji_manager.feedback.pending_cells import _CELL
    assert _CELL.fullmatch("27:7:5.2") and _CELL.fullmatch("27:7:5a.1") and not _CELL.fullmatch("27:7:5.0")


def test_stack_ruling_overrides_ring_read(store):
    """叠格 .n 上有看图确认／人裁：用它的字（十九不被读成十八），确认过的不再标 ring_unsure；没有确认的层照圈读数。"""
    from guji_manager.stacked import StackRuling
    r = _mark_ring(store, {**RING, "margin": 0.01})
    cell = r.id
    rul = {f"{cell}.2": StackRuling("九", "ai", "vision", "2026-12-22T00:00:00Z", "b")}
    page = from_cv_products(store, BOOK, PAGE, copy.deepcopy(META), stack_rulings=rul)
    g = {x["cv_id"]: x for x in page["glyphs"] if x.get("cv_id", "").startswith(cell + ".")}
    txt = page["text"]
    assert txt[g[f"{cell}.1"]["text"][0]] == "十" and txt[g[f"{cell}.2"]["text"][0]] == "九"
    assert g[f"{cell}.1"]["review"] == "pending" and "ring_unsure" in g[f"{cell}.1"]["flags"]
    assert g[f"{cell}.2"]["review"] == "auto" and g[f"{cell}.2"]["method"] == "ai:vision" and "ring_unsure" not in g[f"{cell}.2"]["flags"]


def test_stack_rulings_reader_ranks_over_ai(tmp_path):
    import json
    from guji_manager import stacked as S
    d = tmp_path / "decisions"
    d.mkdir()
    rows = [{"book": "03", "cell_key": "03:58:6:19.2", "kind": "confirm", "value": "九", "level": "ai", "source": "vision", "ts": "2026-12-22T10:00:00Z", "batch": "a"},
            {"book": "03", "cell_key": "03:58:6:19.2", "kind": "confirm", "value": "八", "level": "reader", "source": "web_vote", "ts": "2026-12-22T09:00:00Z", "batch": "b"},
            {"book": "03", "cell_key": "03:58:6:19", "kind": "confirm", "value": "十", "level": "ai", "source": "vision", "ts": "x", "batch": "c"},
            {"book": "03", "cell_key": "03:58:6:19.1", "kind": "confirm", "value": "十五", "level": "ai", "source": "vision", "ts": "x", "batch": "c"}]
    (d / "03.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    got = S.stack_rulings("03", feedback_root=tmp_path)
    assert list(got) == ["03:58:6:19.2"] and got["03:58:6:19.2"].char == "八"     # 读者票（用户本人）高于 AI；整格键与多字值不收


def test_char_review_slot_regex_accepts_stack():
    import inspect
    from guji_manager.review_pages import char_review
    src = inspect.getsource(char_review.cmd_ingest)
    assert src.count("(?:\\.[1-9])?") >= 2        # 确认与「不对」两处都认 .n


def test_low_score_circle_enters_annotation_only_when_confirmed(store):
    """圈读数分低于 0.6 不进标注层；该圈（叠格）已有人／看图确认的，进。"""
    from guji_manager._cv import page_key, read_view
    from guji_manager.output.annotation_export import frames_of
    r = _mark_ring(store, {**RING, "score": 0.55})
    chars = read_view(store, BOOK, "cell_shrink", page_key(PAGE), "char_index")
    assert not any(f["kind"] == "circle" for f in frames_of(chars))
    assert any(f["kind"] == "circle" and r.id in f["cells"] for f in frames_of(chars, {r.id}))


def test_pending_cells_skip_ruled_stack_layers(store):
    from guji_manager.feedback.pending_cells import expand_stacks
    from guji_manager.stacked import StackRuling
    r = _mark_ring(store)
    cell = r.id.split(":", 1)[1]
    rows = [{"cell": cell, "review": "pending"}]
    ruled = lambda k: StackRuling("x", "ai", "vision", "t", "b")        # noqa: E731
    half = expand_stacks(rows, store, BOOK, {f"{BOOK}:{cell}.1": ruled(1)})
    assert [x["cell"] for x in half] == [f"{cell}.2"]
    full = expand_stacks(rows, store, BOOK, {f"{BOOK}:{cell}.1": ruled(1), f"{BOOK}:{cell}.2": ruled(2)})
    assert full == []
