"""点校出段 → 转 punct／entity：缺段、缺字、缺页都要报错退出，不许静默写出残稿（Model 12-24）。"""
import json
import subprocess
import sys
from pathlib import Path

DJ = Path(__file__).resolve().parent.parent / "tools" / "dianjiao"


def _book(tmp_path, pages=12, per=10):
    n = iter(range(1, 10**6))
    char = {"pages": [{"page": p, "columns": [{"col": 1, "cells": [
        {"a": f"{p}:1:{i}", "c": "甲", "u": next(n)} for i in range(1, per + 1)]}]} for p in range(1, pages + 1)]}
    (tmp_path / "char.json").write_text(json.dumps(char), encoding="utf8")
    for f in ("q.jsonl", "lay.jsonl"):
        (tmp_path / f).write_text("", encoding="utf8")


def _segment(tmp_path, *extra):
    return subprocess.run([sys.executable, str(DJ / "build_segments_v2.py"), *(str(tmp_path / f) for f in
                          ("char.json", "q.jsonl", "lay.jsonl", "seg")), "--vol", "004", "--max", "10", *extra],
                          check=True, capture_output=True, text=True)


def _answer(tmp_path, skip=(), cut=()):
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    names = [f.name.split(".")[0] for f in (tmp_path / "seg").glob("*.idx.json")]
    for nm in names:
        if nm in skip:
            continue
        base = (tmp_path / "seg" / f"{nm}.base.txt").read_text(encoding="utf8").strip()
        base = base[:-3] if nm in cut else base
        (out / f"{nm}.A.json").write_text(json.dumps({"cells": [], "text": f"⟦人:{base[:2]}⟧{base[2:]}。"}), encoding="utf8")
    return sorted(names)


def _convert(tmp_path, *extra):
    r = subprocess.run([sys.executable, str(DJ / "to_punct.py"), str(tmp_path / "seg"), str(tmp_path / "out"), "T", "bk", "004", *extra],
                       capture_output=True, text=True)
    return r, tmp_path / "out" / "004.T.punct.draft.json"


def test_complete_volume_writes_u(tmp_path):
    _book(tmp_path)
    r = _segment(tmp_path)
    assert "全册 120 字" in r.stdout and "⚠" not in r.stderr
    names = _answer(tmp_path)
    r, draft = _convert(tmp_path)
    assert r.returncode == 0, r.stderr
    us = [p["u"] for p in json.loads(draft.read_text(encoding="utf8"))["punctuations"] if p["mark"] == "。"]
    assert len(us) == len(names) and us == sorted(us) and int(us[-1]) == 120


def test_missing_segment_fails(tmp_path):
    _book(tmp_path)
    _segment(tmp_path)
    last = _answer(tmp_path)[-1]
    (tmp_path / "out" / f"{last}.A.json").unlink()
    r, draft = _convert(tmp_path)
    assert r.returncode == 1 and last in r.stderr and not draft.exists()
    r, draft = _convert(tmp_path, "--partial")
    assert r.returncode == 0 and last in r.stderr and draft.exists()


def test_short_output_fails(tmp_path):
    _book(tmp_path)
    _segment(tmp_path)
    nm = _answer(tmp_path)[0]
    _answer(tmp_path, cut=(nm,))
    r, draft = _convert(tmp_path)
    assert r.returncode == 1 and "少 3 字" in r.stderr and not draft.exists()


def test_pages_left_out_fails(tmp_path):
    _book(tmp_path)
    r = _segment(tmp_path, "--pages", "1-8")
    assert "4 页 40 字没出段" in r.stderr
    _answer(tmp_path)
    r, draft = _convert(tmp_path)
    assert r.returncode == 1 and "第 9–12 页" in r.stderr and not draft.exists()


def test_more_than_99_segments_in_order(tmp_path):
    _book(tmp_path, pages=120)
    _segment(tmp_path)
    assert len(_answer(tmp_path)) > 99
    r, draft = _convert(tmp_path)
    assert r.returncode == 0, r.stderr
    ids = [int(e["u_start"]) for e in json.loads((tmp_path / "out" / "004.T.entity.draft.json").read_text(encoding="utf8"))["entities"]]
    assert ids == sorted(ids)


def test_check_out_flags_unpunctuated_run(tmp_path):
    _book(tmp_path, pages=1, per=150)
    _segment(tmp_path)
    nm = _answer(tmp_path)[0]
    r = subprocess.run([sys.executable, str(DJ / "check_out.py"), str(tmp_path / "seg"), nm, "A"], capture_output=True, text=True)
    assert r.returncode == 1 and "连续 150 字没有标点" in r.stdout
