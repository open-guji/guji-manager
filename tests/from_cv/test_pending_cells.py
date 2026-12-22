# -*- coding: utf-8 -*-
"""feedback/pending_cells：产物 → 待审格的纯函数入口（给 manager 收尾对账）。自造 seed_admit 与字块图。
12-07 随模块从 cv `tests/feedback/` 搬来。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from guji_manager.feedback import pending_cells as PC


def make_products(tmp_path: Path, n_review: int = 2) -> Path:
    seed = tmp_path / "products" / "vol01" / "seed_admit"
    seed.mkdir(parents=True)
    doc = {"seed_admit": {"n_review": n_review, "columns": [
        {"chars": [
            {"id": "vol01:1:1:1", "admit": True},
            {"id": "vol01:1:1:2", "admit": False, "doubts": ["lib_miss"]},
            {"id": "vol01:1:1:3", "admit": False, "doubts": ["excluded"], "evidence": {"excluded": "human:seg_defect"}},
        ]},
        {"chars": [{"id": "vol01:1:2:1a", "admit": False}]},
    ]}}
    (seed / "p0001.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path / "products"


def patches(tmp_path: Path, shades: dict[str, int]):
    d = tmp_path / "patches"
    d.mkdir(exist_ok=True)
    out = {}
    for cell, v in shades.items():
        p = d / (cell.replace(":", "_") + ".png")
        Image.fromarray(np.full((40, 30), v, dtype=np.uint8)).save(p)
        out[cell] = p
    return out.get


def test_machine_pending_same_rule_as_pending_list(tmp_path):
    cells, n, every = PC.machine_pending(make_products(tmp_path), "vol01")
    none = {"pending_reason": None, "pending_reason_detail": None, "pending_reason_kind": None, "form_src": None}      # P3a-1：字段在，值本版留 None
    assert cells == [{"cell": "1:1:2", "review": "pending", **none}, {"cell": "1:2:1a", "review": "pending", **none}]
    assert n == 2 and every == {"1:1:1", "1:1:2", "1:1:3", "1:2:1a"}


def test_fps_fingerprints_and_no_images(tmp_path):
    prod = make_products(tmp_path)
    read = patches(tmp_path, {"1:1:2": 10, "1:2:1a": 200})
    r = PC.pending_cells(prod, "vol01", read_patch=read)
    assert r["schema"] == PC.SCHEMA and r["no_image"] == [] and r["missing"] == []
    assert r["fps"]["1:1:2"] == hashlib.sha1(read("1:1:2").read_bytes()).hexdigest()
    assert "sprites" not in r and all("img" not in c for c in r["cells"])


def test_cell_doc_does_not_shift_when_neighbour_added(tmp_path):
    """整页雪碧图的坑：同页多一格，别的格坐标就挪。按内容寻址的单格图下，没变的格 doc 一字不变。"""
    prod = make_products(tmp_path)
    read = patches(tmp_path, {"1:1:2": 10, "1:2:1a": 200, "1:1:1": 90})
    a = PC.pending_cells(prod, "vol01", read_patch=read)
    b = PC.pending_cells(prod, "vol01", read_patch=read, extra=["vol01:1:1:1"])
    da = {c["cell"]: c for c in a["cells"]}
    db = {c["cell"]: c for c in b["cells"]}
    assert set(db) - set(da) == {"1:1:1"}
    for cell in da:
        assert da[cell] == db[cell]
    assert a["digest"] != b["digest"]
    assert PC.pending_cells(prod, "vol01", read_patch=read)["digest"] == a["digest"]


def test_extra_not_in_segmentation_goes_to_missing(tmp_path):
    r = PC.pending_cells(make_products(tmp_path), "vol01", read_patch=lambda c: None, extra=["9:9:9", "1:1:2"])
    assert r["missing"] == ["9:9:9"] and [c["cell"] for c in r["cells"]] == ["1:1:2", "1:2:1a"]
    assert r["no_image"] == ["1:1:2", "1:2:1a"] and r["fps"] == {} and "img" not in r["cells"][0]


def test_extra_off_segmentation_with_patch_still_listed(tmp_path):
    """seed_admit 里没有、但字块图在的复审点名格（夹注异体格等）照样上单，不悄悄漏掉。"""
    prod = make_products(tmp_path)
    read = patches(tmp_path, {"1:1:2": 10, "1:2:1a": 200, "9:9:9": 120})
    r = PC.pending_cells(prod, "vol01", read_patch=read, extra=["9:9:9", "8:8:8"])
    assert r["missing"] == ["8:8:8"] and "9:9:9" in {c["cell"] for c in r["cells"]}


def test_n_review_mismatch_raises_unless_not_strict(tmp_path):
    prod = make_products(tmp_path, n_review=5)
    with pytest.raises(ValueError):
        PC.pending_cells(prod, "vol01", read_patch=lambda c: None)
    assert len(PC.pending_cells(prod, "vol01", read_patch=lambda c: None, strict=False)["cells"]) == 2


def test_cv_facade_names_route_to_local_copy():
    """`_cv.pending_cells` 等老写法走本包这份（_LOCAL），不再问 cv。"""
    from guji_manager import _cv
    assert _cv.pending_cells is PC.pending_cells
    assert _cv.machine_pending is PC.machine_pending and _cv.patch_reader is PC.patch_reader


def _drift_products(tmp_path: Path, *, total_ok: bool) -> Path:
    """混版本包里 cv0.10.70 重跑页的样子：页头 n_review 少算 1（n_auto 多 1），总数仍＝格数。"""
    seed = tmp_path / "products" / "vol01" / "char_decide"
    seed.mkdir(parents=True)
    chars = [{"id": "vol01:1:1:1", "admit": True}, {"id": "vol01:1:1:2", "admit": False, "doubts": ["lib_miss"]}]
    n_auto = 2 if total_ok else 5
    doc = {"char_decide": {"page": 1, "n_auto": n_auto, "n_review": 0, "n_excluded": 0, "columns": [{"chars": chars}]}}
    (seed / "p0001.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path / "products"


def test_head_drift_tolerated_when_page_total_consistent(tmp_path, capsys):
    r = PC.pending_cells(_drift_products(tmp_path, total_ok=True), "vol01", read_patch=patches(tmp_path, {"1:1:2": 10}))
    assert [c["cell"] for c in r["cells"]] == ["1:1:2"] and r["n_review"] == 1
    assert r["head_drift"] == [{"page": 1, "cells": 1, "head": 0, "total_ok": True}]
    assert "页头 n_review" in capsys.readouterr().err


def test_head_drift_still_stops_when_page_total_wrong(tmp_path):
    with pytest.raises(ValueError, match="待审格数不符.*总数也对不上"):
        PC.pending_cells(_drift_products(tmp_path, total_ok=False), "vol01", read_patch=patches(tmp_path, {"1:1:2": 10}))


def test_head_drift_empty_when_consistent(tmp_path):
    r = PC.pending_cells(make_products(tmp_path), "vol01", read_patch=patches(tmp_path, {"1:1:2": 10, "1:2:1a": 200}))
    assert r["head_drift"] == []


def test_page_stamps_only_when_product_fresh_and_alt_state_matches(tmp_path, monkeypatch):
    """页状态戳（2026-12-22）：产物新鲜、产物里的 alt_cols 与现行页状态一致才给；否则不给、不报错。"""
    from guji_manager.uid import source as U
    prod = make_products(tmp_path)
    p1 = prod / "vol01" / "seed_admit" / "p0001.json"
    d = json.loads(p1.read_text(encoding="utf-8"))
    d["seed_admit"]["alt_cols"] = [2]
    p1.write_text(json.dumps(d), encoding="utf-8")
    fresh = {"v": True}
    sha = {"v": "abc@alt2+pp"}
    monkeypatch.setattr(U, "chars_fresh", lambda store, book, key: fresh["v"])
    monkeypatch.setattr(U, "page_cells_sha", lambda book, page, store: sha["v"])
    assert PC.page_stamps(prod, "vol01", [1]) == {1: "abc@alt2+pp"}
    sha["v"] = "abc+pp"                                   # 现行页状态不再是备选列：产物按备选列跑的 → 不给
    assert PC.page_stamps(prod, "vol01", [1]) == {}
    sha["v"] = "abc@alt2+pp"
    fresh["v"] = False                                    # 字块不新鲜 → 不给
    assert PC.page_stamps(prod, "vol01", [1]) == {}
    fresh["v"] = True
    assert PC.page_stamps(prod, "vol01", [9]) == {}       # 没有这页产物 → 不给
    r = PC.pending_cells(prod, "vol01", read_patch=patches(tmp_path, {"1:1:2": 10, "1:2:1a": 200}))
    assert r["stamps"] == {"1:1:2": "abc@alt2+pp", "1:2:1a": "abc@alt2+pp"}
    assert all("page_sha" not in c for c in r["cells"])    # 格行不带（进 doc 会让已有卡全被重写）
