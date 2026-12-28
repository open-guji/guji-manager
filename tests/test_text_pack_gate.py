import json
from pathlib import Path

import pytest

from guji_manager import text_pack_gate as G


def _pack(root: Path, pages: dict[int, list[tuple[int, int]]], vol="1", salt=""):
    d = root / vol / "cell_shrink"
    d.mkdir(parents=True)
    for p, cells in pages.items():
        cols: dict[int, list] = {}
        for c, s in cells:
            cols.setdefault(c, []).append({"id": f"{vol}:{p}:{c}:{s}"})
        (d / f"p{p:04d}.json").write_text(json.dumps({"char_index": {"page": p, "columns": [{"col": c, "chars": x} for c, x in cols.items()], "salt": salt}}))
    return root / vol


def _char(pages: dict[int, list[tuple[int, int]]]):
    return {"pages": [{"columns": [{"cells": [{"a": f"{p}:{c}:{s}"} for c, s in cells]}]} for p, cells in pages.items()]}


def _grid(n_pages=10, n_cols=4, n_rows=5, shift_from=None):
    out = {}
    for p in range(1, n_pages + 1):
        out[p] = [(c, r + (1 if shift_from and p >= shift_from else 0)) for c in range(1, n_cols + 1) for r in range(1, n_rows + 1)]
    return out


def test_layout_same_is_aligned_and_ignores_labels(tmp_path):
    pk = G.pack_layout(_pack(tmp_path, _grid()))
    tx = G.text_layout(_char(_grid()))
    v = G.judge(None, None, pk, tx)
    assert v["state"] == "aligned" and v["basis"] == "layout"


def test_layout_shifted_pages_mismatch(tmp_path):
    pk = G.pack_layout(_pack(tmp_path, _grid()))
    tx = G.text_layout(_char(_grid(shift_from=3)))        # 第 3 页起整体错一格
    assert G.judge(None, None, pk, tx)["state"] == "mismatch"


def test_few_drifted_cells_still_aligned(tmp_path):
    g = _grid()
    g2 = dict(g)
    g2[4] = g[4][:-1]                                    # 一页少一格：重合度 0.95
    assert G.judge(None, None, G.pack_layout(_pack(tmp_path, g)), G.text_layout(_char(g2)))["state"] == "aligned"


def test_text_pages_not_in_pack_do_not_count(tmp_path):
    pk = G.pack_layout(_pack(tmp_path, {p: c for p, c in _grid().items() if p <= 5}))
    assert G.judge(None, None, pk, G.text_layout(_char(_grid())))["state"] == "aligned"


def test_pack_pages_missing_in_text_mismatch(tmp_path):
    pk = G.pack_layout(_pack(tmp_path, _grid()))
    tx = G.text_layout(_char({p: c for p, c in _grid().items() if p <= 5}))
    assert G.judge(None, None, pk, tx)["state"] == "mismatch"


def test_unreadable_is_unchecked_not_aligned(tmp_path):
    pk = G.pack_layout(_pack(tmp_path, _grid()))
    assert G.judge(None, None, pk, None)["state"] == "unchecked"
    assert G.judge(None, None, {}, G.text_layout(_char(_grid())))["state"] == "unchecked"
    assert G.judge(None, None, None, G.text_layout(_char(_grid())))["state"] == "unchecked"


def test_stamp_equal_cut_is_aligned_different_is_mismatch_even_if_layout_same(tmp_path):
    pk = G.pack_layout(_pack(tmp_path, _grid()))
    tx = G.text_layout(_char(_grid()))
    ok = G.judge({"cut_sha": "aa", "basis": "换包时记录"}, "aa", pk, tx)
    assert ok["state"] == "aligned" and ok["basis"] == "cut_sha"
    bad = G.judge({"cut_sha": "aa", "basis": "逐页核过"}, "bb", pk, tx)       # 脉经 2–6：格位置一样，书文据以落的包不是现行 main 包
    assert bad["state"] == "mismatch"
    oral = G.judge({"cut_sha": "aa", "basis": "书线口述"}, "bb", pk, tx)        # 口述不作凭据：退到位置比
    assert oral["state"] == "aligned" and oral["basis"] == "layout"


def test_pack_cut_sha_is_content_not_label(tmp_path):
    a = G.pack_cut_sha(_pack(tmp_path / "x", _grid()))
    b = G.pack_cut_sha(_pack(tmp_path / "y", _grid()))
    c = G.pack_cut_sha(_pack(tmp_path / "z", _grid(), salt="2"))
    assert a == b and a != c


def test_skip_reason_texts(monkeypatch, tmp_path):
    lay = G.pack_layout(_pack(tmp_path, _grid()))
    monkeypatch.setattr(G, "main_pack_info", lambda ws, vol, wsdir=None, label=None: {"label": "L", "cut_sha": "bb", "layout": lay})
    vdir = tmp_path / "bt"
    (vdir / "lineage" / "packs").mkdir(parents=True)
    (vdir / "lineage" / "packs" / "1.jsonl").write_text(json.dumps({"cut_sha": "aa", "basis": "换包时记录"}) + "\n")
    assert "对不上" in G.skip_reason("ws", "1", vdir, char_doc=_char(_grid()))
    (vdir / "lineage" / "packs" / "1.jsonl").write_text(json.dumps({"cut_sha": "bb", "basis": "换包时记录"}) + "\n")
    assert G.skip_reason("ws", "1", vdir, char_doc=_char(_grid())) is None
    assert "未检" in G.skip_reason("ws", "1", vdir, char_doc=None)            # 读不到书文


def test_gate_want_clears_only_when_not_aligned_and_keeps_cards(monkeypatch, tmp_path):
    want = {"1:1:1": ("甲", "src"), "1:1:2": ("乙", "src")}
    notes: list = []
    monkeypatch.setattr(G, "skip_reason", lambda *a, **k: "书文与现行 main 包对不上：x")
    assert G.gate_want("ws", "1", tmp_path, want, notes) == {} and "晚落" in notes[0] and len(want) == 2    # 原 want 不被改（卡不丢）
    notes.clear()
    monkeypatch.setattr(G, "skip_reason", lambda *a, **k: None)           # 对上了：下一趟照常落
    assert G.gate_want("ws", "1", tmp_path, want, notes) is want and not notes
    assert G.gate_want("ws", "1", tmp_path, {}, notes) == {}
