"""闸回归集（GM2 12-12，共同痛点 4「闸读错对象或误拦、报错指错方向」）。

每个夹具对应一次真事故；原则：闸读空／读错对象必须拒绝（退出 2）且报错写明「读了哪个对象」，误拦的情形要有夹具钉住不再拦。
- 史記 15 册并存目录：产物根下并存多册，闸只读被点名的册，册名对不上读 0 页就拒。
- 2b 出口闸 053:76：align-gate 不给 --products 时取各册 ★main 包，不能读老包；--pack 与 --products 不能同给。
- 051:39:7：列尾空位格（context_blank_cell）不算切分疑点。
- pending-stats 缺省书：连库必给 --ws/--text，读空（目录／册范围筛空）拒绝出报告。
"""
import argparse
import json

import pytest

from guji_manager import cli_seg, pending_stats, seg_align_gate as ag, seg_premain as sp
from guji_manager.review.reasons import Cell


def _c(slot, h, **kw):
    return {"slot": slot, "height": h, "cell_type": "char", "ink_ratio": 0.3, **kw}


def _write_pack(root, book, pages, tall=False):
    d = root / book / "cell_shrink"
    d.mkdir(parents=True)
    chars = [_c(i, 110) for i in range(1, 6)] + ([_c(6, 230)] if tall else [])
    for pg in pages:
        (d / f"p{pg:04d}.json").write_text(json.dumps({"char_index": {"columns": [{"col": 1, "chars": chars}]}}), encoding="utf-8")


# ---- 史記 15 册并存目录 ----
def test_shiji_15_books_coexist_gate_reads_only_named_book(tmp_path):
    for i in range(1, 16):
        _write_pack(tmp_path, f"{i:02d}", [1, 2, 3], tall=(i == 7))
    read = {}
    rows = sp.run(["07"], tmp_path, set(), read=read)
    assert read == {"07": (str(tmp_path / "07" / "cell_shrink"), 3)}
    assert {r[0] for r in rows} == {"07"} and rows
    read = {}
    assert sp.run(["08"], tmp_path, set(), read=read) == [] and read["08"][1] == 3     # 邻册干净，不被 07 的命中串味


def test_shiji_unpadded_book_id_reads_zero_and_is_refused(tmp_path, capsys):
    for i in range(1, 16):
        _write_pack(tmp_path, f"{i:02d}", [1])
    a = argparse.Namespace(books=["7"], products=str(tmp_path), allow="", pages="", out="")   # 册名 7 对不上 07
    with pytest.raises(SystemExit) as e:
        cli_seg._cmd_premain(a)
    assert e.value.code == 2
    cap = capsys.readouterr()
    assert "读了" in cap.out and str(tmp_path) in cap.out and "一页都没读到" in cap.err


# ---- 2b 出口闸 053:76 ----
def _align_args(**kw):
    d = dict(books=["053"], products="", pack="main", workspace="/ws", top_score=0.96, ok_share=0.8, block=False, out="")
    d.update(kw)
    return argparse.Namespace(**d)


def test_align_gate_default_fetches_main_pack_not_old(tmp_path, monkeypatch, capsys):
    from guji_manager import round_check as rc
    fetched = []
    monkeypatch.setattr(rc, "_fetch", lambda b, label, ws, to: fetched.append((b, label)) or "main-pack")
    monkeypatch.setattr(ag.RS, "book_cells", lambda root, b: {})
    with pytest.raises(SystemExit) as e:
        cli_seg._cmd_align_gate(_align_args())
    assert fetched == [("053", "main")] and e.value.code == 2
    cap = capsys.readouterr()
    assert "读了 包 main-pack：0 格" in cap.out and "包 main-pack" in cap.err      # 报错写明读了哪个对象


def test_align_gate_pack_and_products_cannot_both_be_given(tmp_path):
    with pytest.raises(SystemExit) as e:
        cli_seg._cmd_align_gate(_align_args(products=str(tmp_path), pack="ms4"))
    assert "不能同给" in str(e.value)


def test_align_gate_old_pack_only_one_book(monkeypatch):
    with pytest.raises(SystemExit) as e:
        cli_seg._cmd_align_gate(_align_args(books=["053", "054"], pack="ms4"))
    assert "一次查一册" in str(e.value)


# ---- 051:39:7 列尾空位格 ----
def test_blank_tail_column_not_blocked():
    cells = {f"39:7:{i}": Cell(id=f"51:39:7:{i}", char="𭽖", cands=[["𭽖", 0.42]], doubts=["context_blank_cell"]) for i in range(1, 13)}
    rows = ag.evaluate(cells)
    assert rows and all(r["verdict"] == "空位格·非切分" for r in rows)


def test_blank_seats_do_not_hide_a_real_bad_cut():
    """列里混着真切坏的格（库首位不是机器字、分低）：空位格算好证据，但占比不够时仍判疑切分。"""
    cells = {f"39:7:{i}": Cell(id=f"51:39:7:{i}", char="𭽖", cands=[["𭽖", 0.42]], doubts=["context_blank_cell"]) for i in range(1, 3)}
    for i in range(3, 13):
        cells[f"39:7:{i}"] = Cell(id=f"51:39:7:{i}", char="字", cands=[["它", 0.5]])
    assert any(r["verdict"] == "疑切分" for r in ag.evaluate(cells, legacy=True))   # 旧判据（读字分）；新判据见 test_seg_align_gate


# ---- pending-stats 缺省书 ----
def test_pending_stats_db_mode_needs_ws_and_text(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        pending_stats.main(["--out", str(tmp_path / "o")])
    assert e.value.code == 2 and "--ws" in capsys.readouterr().err


def test_pending_stats_empty_dir_refused_and_names_object(tmp_path, capsys):
    out = tmp_path / "o"
    assert pending_stats.main(["--from-dir", str(tmp_path), "--out", str(out)]) == 2
    cap = capsys.readouterr()
    assert f"读了 目录 {tmp_path}" in cap.out and "一册都没读到" in cap.err
    assert not (out / "report.md").exists()


def test_pending_stats_vols_filter_empty_refused(tmp_path, capsys):
    (tmp_path / "01.pending.json").write_text(json.dumps({"cells": []}), encoding="utf-8")
    assert pending_stats.main(["--from-dir", str(tmp_path), "--vols", "5-9", "--out", str(tmp_path / "o")]) == 2
    assert "册范围 5-9" in capsys.readouterr().out
