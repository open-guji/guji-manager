import json
from guji_manager.swap.booktext import record_punct_pending


def _char(pages):
    return {"pages": [{"page": p, "columns": [{"cells": [{"a": f"{p}:1:{i}", "c": "字", "u": p * 100 + i} for i in range(1, n + 1)]}]} for p, n in pages]}


def test_records_only_zero_cell_pages_without_punct(tmp_path):
    wt = tmp_path
    vdir = wt / "Book" / "x" / "default"
    vdir.mkdir(parents=True)
    (vdir / "14.char.json").write_text(json.dumps(_char([(1, 5), (2, 5), (3, 5)])), encoding="utf-8")
    (vdir / "14.punct.json").write_text(json.dumps({"punctuations": [{"anchor": "1:1:2", "mark": "。"}]}), encoding="utf-8")
    old = _char([(1, 5), (2, 0)])               # 2 页原来 0 格；3 页原来没有这页
    got = record_punct_pending(wt, vdir, "14", old)
    assert got == [2, 3]
    t = (wt / "scripts" / "punct_pending.tsv").read_text(encoding="utf-8").splitlines()
    assert t[0].startswith("册路径") and t[1].startswith("Book/x/default/14\t2\t")
    assert record_punct_pending(wt, vdir, "14", old) == [2, 3]
    assert len((wt / "scripts" / "punct_pending.tsv").read_text(encoding="utf-8").splitlines()) == 3   # 不重复记


def test_no_punct_layer_skips(tmp_path):
    vdir = tmp_path / "Book" / "x" / "default"
    vdir.mkdir(parents=True)
    (vdir / "14.char.json").write_text(json.dumps(_char([(1, 5)])), encoding="utf-8")
    assert record_punct_pending(tmp_path, vdir, "14", _char([])) == []
