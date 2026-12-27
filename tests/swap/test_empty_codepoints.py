"""换包读到空的码位归一表就拒跑（GM2 12-25，协调者令；和名单读不到就拒同一做法）。"""
from guji_manager import waive as _waive
import json
import subprocess

import pytest

from guji_manager.closeout import remap_lib
from guji_manager.swap import booktext as B


def _pg_char(pages):
    return {"pages": [{"page": p, "columns": [{"col": 1, "cells": [{"a": f"{p}:1:{i + 1}", "c": c, "u": p * 10 + i + 1} for i, c in enumerate(t)]}]}
                      for p, t in pages.items()]}


def _pg_cord(pages):
    return {"pages": [{"page": p, "cells": [{"a": f"{p}:1:{i + 1}", "u": p * 10 + i + 1, "x": 0, "y": i, "w": 1, "h": 1} for i, _ in enumerate(t)]}
                      for p, t in pages.items()]}


def _setup(tmp_path, monkeypatch, book):
    _waive.grant(monkeypatch, "swap_no_ai_hold_reason", "test：没给 ws_id")
    repo = tmp_path / f"bt{book}"
    vdir = repo / "Book" / "default"
    vdir.mkdir(parents=True)
    (repo / "scripts").mkdir()
    (repo / "scripts" / "original_version.py").write_text(
        "import json\ndef dump_json(p, d):\n    open(p, 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False))\n", encoding="utf-8")
    pages = {1: "甲乙"}
    for t, x in (("char", _pg_char(pages)), ("cord", _pg_cord(pages)), ("punct", {"punctuations": []}), ("entity", {"entities": []})):
        (vdir / f"{book}.{t}.json").write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
    g = ["git", "-C", str(repo), "-c", "user.email=a@b", "-c", "user.name=t"]
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-qm", "x"], check=True)
    monkeypatch.setattr(B, "load_human", lambda b: {})

    class _RA:
        def load_cells(self, p):
            return p
    monkeypatch.setattr(remap_lib, "load_ra", lambda repo: _RA())
    monkeypatch.setattr(remap_lib, "run", lambda ra, ch, nc, p, e, cells: {"punct": json.loads(json.dumps(p)), "entity": json.loads(json.dumps(e)),
                                                                          "report": [], "moved": 0, "left": 0})
    return repo, vdir


def test_empty_table_refuses_swap(tmp_path, monkeypatch):
    _waive.revoke(monkeypatch, "swap_allow_empty_codepoints")
    repo, vdir = _setup(tmp_path, monkeypatch, "060")
    with pytest.raises(SystemExit) as e:
        B.remap_in_repo(repo, vdir, "060", out_dir=tmp_path / "o", book="060")
    assert "码位归一表是空的" in str(e.value) and "swap_allow_empty_codepoints" in str(e.value)


def test_explicit_override_with_reason_runs(tmp_path, monkeypatch):
    _waive.grant(monkeypatch, "swap_allow_empty_codepoints", "本书没有码位表")
    repo, vdir = _setup(tmp_path, monkeypatch, "060")
    r = B.remap_in_repo(repo, vdir, "060", out_dir=tmp_path / "o", book="060")
    assert r["ok"], r.get("problems")


def test_non_empty_table_runs_without_override(tmp_path, monkeypatch):
    """第二本书：码位表有内容就照常跑，不需要放行口。"""
    _waive.revoke(monkeypatch, "swap_allow_empty_codepoints")
    repo, vdir = _setup(tmp_path, monkeypatch, "061")
    import guji_manager.charnorm as C
    monkeypatch.setattr(C, "load_norm", lambda book=None, extra=None: C.CharNorm({"別": "别"}))
    r = B.remap_in_repo(repo, vdir, "061", out_dir=tmp_path / "o", book="061")
    assert r["ok"], r.get("problems")


def test_non_merge_path_not_refused(tmp_path, monkeypatch):
    """collect／land-web（merge=False）只落人裁定字，不受这道限制。"""
    _waive.revoke(monkeypatch, "swap_allow_empty_codepoints")
    repo, vdir = _setup(tmp_path, monkeypatch, "060")
    r = B.remap_in_repo(repo, vdir, "060", out_dir=tmp_path / "o", book="060", merge=False)
    assert r["ok"], r.get("problems")
