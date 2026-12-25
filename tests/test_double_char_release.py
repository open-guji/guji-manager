"""叠字看图放行表（MJ 12-25）：登了且框／页状态戳／u／字都对得上的能过「相邻同字」这一道；没登、框变、戳变、字不符仍挡；两本书。"""
import pytest

from guji_manager import land_stop as LS

MAI, SGZ = "99k3i35yww", "988g44mdch"
BOX = [882, 1488, 116, 180]
SHA = "ab12" * 16


def _table(tmp_path, *rows):
    p = tmp_path / "叠字看图放行表.tsv"
    p.write_text("# 注释\n" + "\t".join(LS.DOUBLE_COLS) + "\n" + "".join("\t".join(map(str, r)) + "\n" for r in rows), encoding="utf-8")
    return LS.load_double(p)


def _doc(*chars):
    return {"pages": [{"columns": [{"cells": [{"a": f"47:8:{i + 1}", "c": c} for i, c in enumerate(chars)]}]}]}


@pytest.mark.parametrize("ws,vol,u", [(MAI, "3", 10109), (SGZ, "14", 777)])
def test_registered_passes_adjacent_gate_unregistered_blocked(monkeypatch, tmp_path, ws, vol, u):
    monkeypatch.setenv("GUJI_LAND_STOP", "list")
    why = LS.ab_blocked(ws, "47:8:2", "翕", _doc("翕", "熱", "發"))
    assert why and "相邻" in why                                  # 叠字先被挡
    v = {"u": u, "char": "翕"}
    rows = _table(tmp_path, (ws, vol, u, "翕", str(BOX), SHA, "MJ", "看图叠字，整理本同字"))
    hit, bad = LS.double_release(ws, vol, v, BOX, SHA, rows)
    assert hit and bad is None                                    # 登了放行
    hit, bad = LS.double_release(ws, vol, {"u": u + 1, "char": "翕"}, BOX, SHA, rows)
    assert hit is None and bad is None                            # 没登的 u 仍挡（没有行＝不提示失效）


def test_box_sha_char_change_invalidates(tmp_path):
    rows = _table(tmp_path, (MAI, "3", 10109, "翕", str(BOX), SHA, "MJ", "依据"))
    v = {"u": 10109, "char": "翕"}
    hit, why = LS.double_release(MAI, "3", v, [1, 2, 3, 4], SHA, rows)
    assert hit is None and "框" in why
    hit, why = LS.double_release(MAI, "3", v, BOX, "other", rows)
    assert hit is None and "页状态戳" in why
    hit, why = LS.double_release(MAI, "3", {"u": 10109, "char": "發"}, BOX, SHA, rows)
    assert hit is None and "字" in why
    hit, why = LS.double_release(MAI, "3", v, None, SHA, rows)
    assert hit is None and why


def test_row_without_checker_or_basis_ignored(tmp_path):
    rows = _table(tmp_path, (MAI, "3", 10109, "翕", str(BOX), SHA, "", "依据"), (MAI, "3", 10110, "發", str(BOX), SHA, "MJ", ""))
    assert rows == []
