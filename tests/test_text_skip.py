"""册配置 text_skip_pages：重装重复页「留格不出正文」（#1763）——解析、导出跳页、land 不出待审、落文本人裁不拦。"""
import json

import pytest

from guji_manager import land, text_skip as TS
from guji_manager.review import pending_items as P

CFG = {"text_skip_pages": [{"pages": "94-97", "dup_of": "059:181-184", "why": "重装重复页，QTW 12-04"}]}


def test_parse_ranges_lists_and_describe():
    sk = TS.skip_pages("060", CFG)
    assert sorted(sk) == [94, 95, 96, 97] and sk[94]["dup_of"] == "059:181-184"
    assert TS.describe(sk) == "94–97（原位 059:181-184）"
    sk2 = TS.parse([{"pages": [3, "5,7", "10-11"], "why": "x"}])
    assert sorted(sk2) == [3, 5, 7, 10, 11]
    assert TS.skip_pages("060", {}) == {} and TS.parse(None) == {}


@pytest.mark.parametrize("raw", [
    {"pages": "1"},                                   # 不是列表
    [{"pages": "94-97"}],                             # 缺 why
    [{"why": "x"}],                                   # 缺 pages
    [{"pages": "97-94", "why": "x"}],                 # 倒序
    [{"pages": "0", "why": "x"}],                     # 页号从 1 起
    [{"pages": "a", "why": "x"}],
    [{"pages": "1", "why": "x", "kind": "dup"}],      # 不认识的键
    [{"pages": "1-2", "why": "x"}, {"pages": 2, "why": "y"}],   # 一页写两次
])
def test_parse_rejects_bad(raw):
    with pytest.raises(SystemExit):
        TS.parse(raw, "060")


def test_skip_pages_unreadable_config_is_empty(monkeypatch):
    monkeypatch.setattr(TS, "_effective", lambda book: (_ for _ in ()).throw(FileNotFoundError("no ws")))
    assert TS.skip_pages("060") == {}
    monkeypatch.setattr(TS, "_effective", lambda book: {"text_skip_pages": [{"pages": 1}]})
    with pytest.raises(SystemExit):                    # 写错了不能静默当没写
        TS.skip_pages("060")


def test_drop_cells():
    cells = [{"cell": "93:1:1"}, {"cell": "94:5:21"}, {"a": "95:8:1"}, {"cell": "98:1:1"}]
    kept, gone = TS.drop_cells(cells, {94, 95})
    assert [c.get("cell") or c.get("a") for c in kept] == ["93:1:1", "98:1:1"] and gone == ["94:5:21", "95:8:1"]
    assert TS.drop_cells(cells, set()) == (cells, [])


def test_export_skips_pages(tmp_path, monkeypatch):
    from guji_manager.output import guji_format_export as gx
    import guji_manager.feedback.vision as V
    monkeypatch.setattr(TS, "_effective", lambda book: CFG)
    monkeypatch.setattr(V, "vision_pending_ids", lambda *a, **k: set())
    seen = []

    class Stop(Exception):
        pass

    def fake_export(products, book, p, meta, **k):
        seen.append(p)
        raise RuntimeError("no products")
    monkeypatch.setattr(gx, "export_page", fake_export)
    monkeypatch.setattr(gx.gf, "to_guji_format", lambda *a, **k: (_ for _ in ()).throw(Stop()))
    meta = tmp_path / "meta.json"
    meta.write_text(json.dumps({"defaults": {}}), encoding="utf-8")
    argv = ["--book", "060", "--chapter", "060", "--meta", str(meta), "--out", str(tmp_path / "o"), "--pages", "92-99"]
    with pytest.raises(Stop):
        gx.main(argv)
    assert seen == [92, 93, 98, 99]
    seen.clear()
    with pytest.raises(Stop):
        gx.main(argv + ["--no-text-skip"])
    assert seen == list(range(92, 100))


def _cell(cell):
    return {"cell": cell, "why": "R01", "review": "pending", "c": "字"}


def test_land_no_pending_on_skip_pages(tmp_path, monkeypatch):
    import guji_manager.datastore.workcopy as W
    monkeypatch.setattr(W, "data_dir", lambda ws: tmp_path / "data")
    monkeypatch.setattr(TS, "_effective", lambda book: CFG)
    s = P.ItemStore.open(tmp_path / "data", "t", "060")
    P.reconcile(s, [_cell("94:5:21"), _cell("93:1:1")], src=land.ORIGIN_PIPELINE)
    s.save()
    res = {"cells": [_cell("93:1:1"), _cell("94:5:21"), _cell("96:2:2")], "fps": {}}
    r = land.land(tmp_path / "ws", "060", text_id="t", chapter="060", res=res, apply=False, by="x")
    assert r["text_skipped"] == ["94:5:21", "96:2:2"]
    assert r["summary"] == "关1，不动 1"          # 94:5:21 关掉、96:2:2 不新开、93:1:1 不变


def test_booktext_human_on_skipped_page_not_lost(monkeypatch):
    from guji_manager.swap import booktext as B
    monkeypatch.setattr(TS, "_effective", lambda book: CFG)
    new_char = {"pages": [{"page": 93, "cols": []}]}
    monkeypatch.setattr(B, "_chars", lambda ch: [("93:1:1", {"c": "甲"})])
    prot = {"93:1:1": "甲", "94:5:21": "乙", "96:1:1": "丙"}
    assert B._text_skip_off_new("060", prot, new_char) == {"94:5:21", "96:1:1"}
    monkeypatch.setattr(B, "_chars", lambda ch: [("93:1:1", {"c": "甲"}), ("94:5:21", {"c": "乙"})])
    assert B._text_skip_off_new("060", prot, new_char) == {"96:1:1"}       # 新 char 还有这页（--no-text-skip 导的）：照常核
    monkeypatch.setattr(TS, "_effective", lambda book: {})
    assert B._text_skip_off_new("060", prot, new_char) == set()
