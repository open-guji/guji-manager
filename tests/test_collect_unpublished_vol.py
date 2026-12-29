from guji_manager.collect import _vol_never_published


def test_never_published(tmp_path):
    d = tmp_path / "default"
    d.mkdir()
    assert not _vol_never_published(d, "2")          # 书都没取到：照旧挡住
    (d / "index.json").write_text("{}")
    (d / "1.char.json").write_text("{}")
    assert _vol_never_published(d, "2")
    assert not _vol_never_published(d, "1")
    (d / "02.cord.json").write_text("{}")             # 只缺一半不算未首发
    assert not _vol_never_published(d, "2")


def test_new_votes_on_unpublished_vol_then_land_after_publish(tmp_path, monkeypatch):
    """连跑三趟（CV0 来信 #234）：未首发记账 → 再来新票照样落人裁、报待首发 → 首发后落进书文。"""
    import argparse
    import json

    from guji_manager import charnorm, text_pack_gate
    from guji_manager import collect as C
    from guji_manager.datastore import workcopy
    from guji_manager.swap import booktext as BT

    vdir = tmp_path / "bt" / "default"
    vdir.mkdir(parents=True)
    (vdir / "index.json").write_text("{}")
    (vdir / "1.char.json").write_text("{}")
    calls, landed_cells = [], []

    def fake_run(cmd, env, tries=1):
        cmd = [str(c) for c in cmd]
        calls.append(" ".join(cmd))
        if "draft" in cmd:
            d = C.Path(cmd[cmd.index("--out") + 1])
            d.mkdir(parents=True, exist_ok=True)
            (d / "meta.json").write_text(json.dumps({"ready": 1}))
            (d / "drafts.jsonl").write_text(json.dumps({"id": "2:1:1:1", "v": "confirm", "shape": "地"}, ensure_ascii=False) + "\n",
                                            encoding="utf-8")
        return 0

    def fake_do_book(wt, ws, book, text_id, exp, **kw):
        new = json.loads((C.Path(exp) / "2.char.json").read_text(encoding="utf-8"))
        landed_cells.extend(x["c"] for x in new["pages"][0]["columns"][0]["cells"])
        return {"status": "pushed", "commit": "x"}

    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    monkeypatch.setattr(C, "_run", fake_run)
    monkeypatch.setattr(C, "current_human", lambda *a, **k: {"1:1:1": "地"})
    monkeypatch.setattr(C, "_box_problem_fn", lambda *a_, **k: (lambda cell: None))
    monkeypatch.setattr(C, "resolve_items", lambda *a, **k: 0)
    monkeypatch.setattr(C, "hand_cards_closable", lambda *a, **k: {})
    monkeypatch.setattr(charnorm, "load_norm_strict", lambda *a, **k: {})
    monkeypatch.setattr(BT, "_worktree", lambda *a, **k: None)
    monkeypatch.setattr(BT, "_bt_dir", lambda *a, **k: tmp_path / "bt")
    monkeypatch.setattr(BT, "do_book", fake_do_book)
    monkeypatch.setattr(workcopy, "data_dir", lambda ws: tmp_path)
    monkeypatch.setattr(text_pack_gate, "skip_reason", lambda *a_, **k: None)
    monkeypatch.setattr(text_pack_gate, "gate_cells", lambda ws, vol, vdir, datadir, want, notes, **k: want)
    monkeypatch.setattr(text_pack_gate, "gate_want", lambda ws, vol, vdir, want, notes, **k: want)
    a = argparse.Namespace(text_id="98y6h42f41", auto_h_batches=False, batch=None, no_pull=True, fresh=False, dry_run=False,
                           no_publish=False, pack="p", worktree=str(tmp_path / "wt"), book_text=str(tmp_path / "src"),
                           child=False, policy=None, no_ai=True, reviewer="r", no_push=False)

    def n(word):
        return sum(f"cellvotes {word}" in c for c in calls)

    for i in (1, 2):
        r = C._collect_book(a, tmp_path, "2")
        assert r["status"] == "synced" and r["unpublished"] and r["wait_first_publish"] == 1
        assert n("draft") == i and n("write") == i and not landed_cells

    (vdir / "2.char.json").write_text(json.dumps(
        {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": "□"}]}]}]}, ensure_ascii=False), encoding="utf-8")
    (vdir / "2.cord.json").write_text("{}")
    monkeypatch.setattr(C, "publish_and_verify", lambda a_, ws, books: {b: {"status": "published"} for b in books})
    r = C._collect_book(a, tmp_path, "2")
    assert n("draft") == 3 and landed_cells == ["地"], (r, calls)
