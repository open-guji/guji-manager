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









def test_pack_cut_sha_is_content_not_label(tmp_path):
    a = G.pack_cut_sha(_pack(tmp_path / "x", _grid()))
    b = G.pack_cut_sha(_pack(tmp_path / "y", _grid()))
    c = G.pack_cut_sha(_pack(tmp_path / "z", _grid(), salt="2"))
    assert a == b and a != c



def test_gate_want_clears_only_when_not_aligned_and_keeps_cards(monkeypatch, tmp_path):
    want = {"1:1:1": ("甲", "src"), "1:1:2": ("乙", "src")}
    notes: list = []
    monkeypatch.setattr(G, "skip_reason", lambda *a, **k: "书文与现行 main 包对不上：x")
    assert G.gate_want("ws", "1", tmp_path, want, notes) == {} and "晚落" in notes[0] and len(want) == 2    # 原 want 不被改（卡不丢）
    notes.clear()
    monkeypatch.setattr(G, "skip_reason", lambda *a, **k: None)           # 对上了：下一趟照常落
    assert G.gate_want("ws", "1", tmp_path, want, notes) is want and not notes
    assert G.gate_want("ws", "1", tmp_path, {}, notes) == {}


def _txt(grid, u_of=lambda p, c, r: p * 1000 + c * 10 + r):
    return {"pages": [{"columns": [{"cells": [{"a": f"{p}:{c}:{r}", "u": u_of(p, c, r)} for c, r in cells]}]} for p, cells in grid.items()]}


def _led(grid, u_of=lambda p, c, r: p * 1000 + c * 10 + r):
    return {f"{p}:{c}:{r}": u_of(p, c, r) for p, cells in grid.items() for c, r in cells}


def _j(tmp_path, pack_grid, char, ledger):
    pk = G.pack_layout(_pack(tmp_path, pack_grid))
    return G.judge(pk, G.text_layout(char), G.text_u(char), ledger)


def test_same_layout_same_u_aligned(tmp_path):
    v = _j(tmp_path, _grid(), _txt(_grid()), _led(_grid()))
    assert v["state"] == "aligned" and v["basis"] == "layout+u"


def test_same_address_but_different_u_is_mismatch(tmp_path):
    """同一格号上换了图上另一个字：位置表看不出来，u 看得出（协调者要求的测试）。"""
    other = lambda p, c, r: p * 1000 + c * 10 + r + 500000        # noqa: E731 —— 书文里同一格号挂的是别的 u
    v = _j(tmp_path, _grid(), _txt(_grid(), other), _led(_grid()))
    assert v["state"] == "mismatch" and "u" in v["why"]


def test_few_u_differences_tolerated(tmp_path):
    led = _led(_grid())
    led["3:1:1"] += 1
    assert _j(tmp_path, _grid(), _txt(_grid()), led)["state"] == "aligned"


def test_layout_shift_mismatch_even_when_u_agree(tmp_path):
    g = _grid(shift_from=3)
    v = _j(tmp_path, _grid(), _txt(g), _led(_grid()))
    assert v["state"] == "mismatch"


def test_no_ledger_or_no_u_only_layout_and_says_so(tmp_path):
    v = _j(tmp_path, _grid(), _txt(_grid()), None)
    assert v["state"] == "aligned" and v["basis"] == "layout" and "身份账读不到" in v["why"]
    c = _char(_grid())          # 书文格没带 u
    v2 = _j(tmp_path / "z", _grid(), c, _led(_grid()))
    assert v2["state"] == "aligned" and "没带 u" in v2["why"]


def test_unreadable_is_unchecked_never_aligned(tmp_path):
    pk = G.pack_layout(_pack(tmp_path, _grid()))
    assert G.judge(pk, None)["state"] == "unchecked"
    assert G.judge({}, G.text_layout(_char(_grid())))["state"] == "unchecked"
    assert G.judge(None, G.text_layout(_char(_grid())))["state"] == "unchecked"


def test_text_pages_not_in_pack_do_not_count_but_pack_pages_missing_do(tmp_path):
    part = {p: c for p, c in _grid().items() if p <= 5}
    assert _j(tmp_path / "a", part, _txt(_grid()), _led(_grid()))["state"] == "aligned"
    assert _j(tmp_path / "b", _grid(), _txt(part), _led(_grid()))["state"] == "mismatch"


def test_cut_stamp_difference_is_only_a_note_not_the_criterion(monkeypatch, tmp_path):
    lay = G.pack_layout(_pack(tmp_path, _grid()))
    monkeypatch.setattr(G, "main_pack_info", lambda ws, vol, wsdir=None, label=None: {"label": "L", "cut_sha": "bb", "layout": lay})
    vdir = tmp_path / "bt"
    (vdir / "lineage" / "packs").mkdir(parents=True)
    (vdir / "lineage" / "packs" / "1.jsonl").write_text(json.dumps({"cut_sha": "aa", "basis": "换包时记录"}) + "\n")
    data = tmp_path / "data"
    (data / "feedback" / "uid").mkdir(parents=True)
    monkeypatch.setattr(G, "read_ledger_u", lambda d, v: _led(_grid()))
    v = G.verdict("ws", "1", vdir, char_doc=_txt(_grid()), datadir=data)
    assert v["state"] == "aligned" and "参考" in v["why"]                 # 切分指纹不同、格号和 u 一致：不影响收单对账，判一致
    assert "未检" in G.skip_reason("ws", "1", vdir, char_doc=None, datadir=data)       # 读不到书文


def test_read_text_char_falls_back_to_git_for_sparse_checkout(tmp_path):
    import subprocess
    r = tmp_path / "bt"
    d = r / "Book" / "x" / "default"
    d.mkdir(parents=True)
    (d / "1.char.json").write_text(json.dumps(_char(_grid())))
    g = lambda *a: subprocess.run(["git", "-C", str(r), *a], check=True, capture_output=True)    # noqa: E731
    g("init", "-q"); g("add", "."); g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
    (d / "1.char.json").unlink()                                   # 稀疏检出：工作区没有这册，git 里有
    assert G.read_text_char(d, "1") is not None
    assert G.read_text_char(d, "9") is None
