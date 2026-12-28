"""册配置 text_skip_pages：重装重复页「留格不出正文」（#1763）——解析、导出跳页、land 不出待审、落文本人裁不拦。"""
from guji_manager import waive as _waive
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
    s = P.ItemStore.open(tmp_path / "data", "tbk0000000", "060")
    P.reconcile(s, [_cell("94:5:21"), _cell("93:1:1")], src=land.ORIGIN_PIPELINE)
    s.save()
    res = {"cells": [_cell("93:1:1"), _cell("94:5:21"), _cell("96:2:2")], "fps": {}}
    r = land.land(tmp_path / "ws", "060", text_id="tbk0000000", chapter="060", res=res, apply=False, by="x")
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


def _pg_char(pages):
    return {"pages": [{"page": pg, "columns": [{"col": 1, "cells": [{"a": f"{pg}:1:{i + 1}", "c": ch, "u": pg * 10 + i + 1}
                                                                   for i, ch in enumerate(s)]}]} for pg, s in pages.items()]}


def _pg_cord(pages):
    return {"pages": [{"page": pg, "cells": [{"a": f"{pg}:1:{i + 1}", "box": [90, 10 * i, 10, 10]} for i, _ in enumerate(s)]}
                      for pg, s in pages.items()]}


def test_drop_on_pages_punct_entity():
    from guji_manager.swap import booktext as B
    old = _pg_char({1: "甲乙", 2: "丙丁", 3: "戊己"})
    punct = {"punctuations": [{"anchor": "1:1:2", "u": 12, "kind": "point", "mark": "。"},
                              {"anchor": "2:1:1", "u": 21, "kind": "point", "mark": "，"},
                              {"anchor": "2:1:2", "kind": "break"}]}
    entity = {"entities": [{"id": "e1", "text": "丙丁", "anchor": {"start": "2:1:1", "end": "2:1:2"}, "u_start": 21, "u_end": 22},
                           {"id": "e2", "text": "乙丙", "anchor": {"start": "1:1:2", "end": "2:1:1"}},
                           {"id": "e3", "text": "乙…戊", "anchor": {"start": "1:1:2", "end": "3:1:1"}},
                           {"id": "e4", "text": "甲", "anchor": {"start": "1:1:1", "end": "1:1:1"}}]}
    out = B.drop_on_pages(punct, entity, old, {2})
    assert [p["anchor"] for p in punct["punctuations"]] == ["1:1:2"]
    assert [x["id"] for x in entity["entities"]] == ["e3", "e4"]
    assert [r[0] for r in out] == ["punct", "punct", "entity", "entity", "entity-跨页专名"]
    assert B.drop_on_pages(punct, entity, old, set()) == []


def test_remap_in_repo_drops_layers_on_skip_pages(tmp_path, monkeypatch):
    _waive.grant(monkeypatch, "swap_no_ai_hold_reason", "test：没给 ws_id")
    import subprocess
    from guji_manager.closeout import remap_lib
    from guji_manager.swap import booktext as B
    monkeypatch.setattr(TS, "_effective", lambda book: {"text_skip_pages": [{"pages": 2, "why": "重装重复页"}]})
    repo = tmp_path / "bt"
    vdir = repo / "Book" / "default"
    vdir.mkdir(parents=True)
    (repo / "scripts").mkdir()
    (repo / "scripts" / "original_version.py").write_text(
        "import json\ndef dump_json(p, d):\n    open(p, 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False))\n", encoding="utf-8")
    old_pages = {1: "甲乙", 2: "丙丁"}
    punct = {"punctuations": [{"anchor": "1:1:2", "u": 12, "kind": "point", "mark": "。"},
                              {"anchor": "2:1:2", "u": 22, "kind": "point", "mark": "。"}]}
    entity = {"entities": [{"id": "e1", "type": "people", "text": "丙丁", "anchor": {"start": "2:1:1", "end": "2:1:2"}}]}
    for t, x in (("char", _pg_char(old_pages)), ("cord", _pg_cord(old_pages)), ("punct", punct), ("entity", entity)):
        (vdir / f"060.{t}.json").write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
    g = ["git", "-C", str(repo), "-c", "user.email=a@b", "-c", "user.name=t"]
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-qm", "x"], check=True)
    for t, x in (("char", _pg_char({1: "甲乙"})), ("cord", _pg_cord({1: "甲乙"}))):     # 新包：第 2 页按 text_skip_pages 没导出
        (vdir / f"060.{t}.json").write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(B, "load_human", lambda book: {})

    class _RA:
        def load_cells(self, p):
            return p
    monkeypatch.setattr(remap_lib, "load_ra", lambda repo: _RA())
    monkeypatch.setattr(remap_lib, "run", lambda ra, ch, nc, p, e, cells: {"punct": json.loads(json.dumps(p)), "entity": json.loads(json.dumps(e)),
                                                                          "report": [], "moved": 0, "left": 0})
    r = B.remap_in_repo(repo, vdir, "060", out_dir=tmp_path / "o", book="060")
    assert r["ok"], r["problems"]
    assert [x[0] for x in r["text_skip_dropped"]] == ["punct", "entity"]
    assert [p["anchor"] for p in json.loads((vdir / "060.punct.json").read_text(encoding="utf-8"))["punctuations"]] == ["1:1:2"]
    assert json.loads((vdir / "060.entity.json").read_text(encoding="utf-8"))["entities"] == []
    assert (tmp_path / "o" / "text_skip_dropped_vol60.tsv").exists()


def test_stacked_cell_keeps_book_text_when_pack_merges(tmp_path, monkeypatch):
    """KX 12-22（康熙 03:35:3:14）：账里是叠格 .1/.2、新包并成一格——包字不落，保书文，不拦整册，列清单。"""
    _waive.grant(monkeypatch, "swap_no_ai_hold_reason", "test：没给 ws_id")
    import subprocess
    from guji_manager import cell_ref
    from guji_manager.closeout import remap_lib
    from guji_manager.swap import booktext as B
    monkeypatch.setattr(TS, "_effective", lambda book: {})
    repo = tmp_path / "bt"
    vdir = repo / "Book" / "default"
    vdir.mkdir(parents=True)
    (repo / "scripts").mkdir()
    (repo / "scripts" / "original_version.py").write_text(
        "import json\ndef dump_json(p, d):\n    open(p, 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False))\n", encoding="utf-8")
    old_pages = {1: "甲□"}
    for t, x in (("char", _pg_char(old_pages)), ("cord", _pg_cord(old_pages)), ("punct", {"punctuations": []}), ("entity", {"entities": []})):
        (vdir / f"060.{t}.json").write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
    g = ["git", "-C", str(repo), "-c", "user.email=a@b", "-c", "user.name=t"]
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-qm", "x"], check=True)
    for t, x in (("char", _pg_char({1: "甲十"})), ("cord", _pg_cord({1: "甲十"}))):       # 新包把第 2 格（账里 1:1:2.1/.2 叠格）并成一格「十」
        (vdir / f"060.{t}.json").write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(B, "load_human", lambda book: {})

    class _L:
        exists = True

        def current(self):
            return {"1:1:1": 11, "1:1:2.1": 12, "1:1:2.2": 99}
    monkeypatch.setattr(cell_ref, "_ledger", lambda bk, root=None: _L())

    class _RA:
        def load_cells(self, p):
            return p
    monkeypatch.setattr(remap_lib, "load_ra", lambda repo: _RA())
    monkeypatch.setattr(remap_lib, "run", lambda ra, ch, nc, p, e, cells: {"punct": json.loads(json.dumps(p)), "entity": json.loads(json.dumps(e)),
                                                                          "report": [], "moved": 0, "left": 0})
    r = B.remap_in_repo(repo, vdir, "060", out_dir=tmp_path / "o", book="060")
    got = json.loads((vdir / "060.char.json").read_text(encoding="utf-8"))
    assert [c["c"] for c in got["pages"][0]["columns"][0]["cells"]] == ["甲", "□"]
    assert any("叠格" in n for n in r["notes"]), r["notes"]


def test_skip_page_cards_close_with_reason_unless_human_or_unreadable(monkeypatch):
    """登记不出书文的页：卡没地方落字，「页已登记不出书文」就是合格的关卡理由；有人裁／读者票、或有 u 却读不到库判不了的不关。"""
    monkeypatch.setattr(TS, "_effective", lambda book: CFG)
    no_u = {"id": "a", "cell": "94:5:21", "u": None}
    with_u = {"id": "b", "cell": "95:1:1", "u": 7}
    other = {"id": "c", "cell": "93:1:1", "u": 8}
    hb = land._skip_page_basis(None, "060")                      # 读不到库
    assert hb(no_u) and not hb(with_u) and not hb(other)
    assert hb.why["a"] == "页已登记不出书文"

    def base(r):
        return r["id"] == "c"
    base.human = lambda r: r["id"] == "b"
    hb2 = land._skip_page_basis(base, "060")
    assert hb2(no_u) and hb2(other) and not hb2(with_u)          # b 页上有人裁：不关
    base.human = lambda r: False
    assert land._skip_page_basis(base, "060")(with_u)            # 没人裁：关


def test_cli_reconcile_uses_skip_page_basis(tmp_path, monkeypatch):
    """guji pending reconcile 与 land 同一口径（GM4 补）：登记不出书文页上的开卡照关，别页没依据的不关。"""
    import argparse
    from guji_manager import cli_pending
    from guji_manager.review import settle_sync as SS
    monkeypatch.setattr(TS, "_effective", lambda book: CFG)
    monkeypatch.setattr(cli_pending, "_blank_cells_in_book_text", lambda *a, **k: frozenset())
    monkeypatch.setattr(SS, "close_basis_checker", lambda *a, **k: None)            # 读不到库
    s = P.ItemStore.open(tmp_path, "tbk0000000", "060")
    P.reconcile(s, [_cell("94:5:21"), _cell("93:1:1")], src="pipeline")
    s.save()
    sheet = tmp_path / "sheet.json"
    sheet.write_text(json.dumps({"cells": []}), encoding="utf-8")
    sub = argparse.ArgumentParser().add_subparsers()
    cli_pending.add_parser(sub)
    ns = sub.choices["pending"].parse_args(["reconcile", "060", "--sheet", str(sheet), "--data", str(tmp_path), "--text-id", "tbk0000000",
                                            "--chapter", "060", "--by", "t"])
    cli_pending.cmd_pending(ns)
    st = {r["cell"]: r["state"] for r in P.ItemStore.open(tmp_path, "tbk0000000", "060").items.values()}
    assert st == {"94:5:21": "closed", "93:1:1": "open"}
