from guji_manager import seg_premain as sp


def _col(chars):
    return {"char_index": {"columns": [{"col": 1, "chars": chars}]}}


def _c(slot, h, **kw):
    return {"slot": slot, "height": h, "cell_type": "char", "ink_ratio": 0.3, **kw}


def test_tall_and_inkblank_and_fewer():
    chars = [_c(i, 110) for i in range(1, 6)] + [_c(6, 230), {**_c(7, 60), "cell_type": "empty", "ink_ratio": 0.15}]
    hits = sp.scan_page(_col(chars), {"align_ref": {"coord_fallback": {"1": "格数少于整理本字数（16 < 17）"}}})
    kinds = sorted(h[1] for h in hits)
    assert kinds == ["FEWER", "INK_BLANK", "TALL"]


def test_big_head_not_tall():
    """字头大字并格（cv `big_head` 旗）占 2 格高，不报 TALL。"""
    chars = [_c(i, 110) for i in range(1, 6)] + [_c(6, 230, flags=["big_head"])]
    assert sp.scan_page(_col(chars), None) == []


def test_clean_column_and_jiazhu_ignored():
    chars = [_c(i, 110) for i in range(1, 8)] + [_c(8, 240, step3_kind="jiazhu", sub="a")]
    assert sp.scan_page(_col(chars), None) == []


def test_allow(tmp_path):
    f = tmp_path / "a.tsv"
    f.write_text("vol01\t5\t*\t看过\n", encoding="utf-8")
    a = sp.load_allow(f)
    assert sp._allowed(a, "vol01", 5, 3) and not sp._allowed(a, "vol01", 6, 3)


def test_empty_sliver_not_inkblank():
    """列尾 11px 的框线残片格（Step4 判空、tail_junk）墨比再高也不报 INK_BLANK。"""
    chars = [_c(i, 110) for i in range(1, 6)] + [{**_c(6, 11), "cell_type": "empty", "ink_ratio": 0.46}]
    assert sp.scan_page(_col(chars), None) == []


# ---- 闸夹具（GM2 12-06）：事故＝闸读错包／读空包却报「0 命中」放行（053:76、051:39:7 读老包，史記 15 册并存目录）----
import json as _json

import pytest as _pytest


def _pack(root, book, pages, chars):
    d = root / book / "cell_shrink"
    d.mkdir(parents=True)
    for pg in pages:
        (d / f"p{pg:04d}.json").write_text(_json.dumps(_col(chars)), encoding="utf-8")


def test_run_reports_what_was_read(tmp_path):
    _pack(tmp_path, "05", [1, 2], [_c(i, 110) for i in range(1, 6)] + [_c(6, 230)])
    read = {}
    rows = sp.run(["05"], tmp_path, set(), read=read)
    assert read == {"05": (str(tmp_path / "05" / "cell_shrink"), 2)}
    assert {r[3] for r in rows} == {"TALL"} and len(rows) == 2


def test_run_reads_zero_pages_when_book_missing(tmp_path):
    read = {}
    assert sp.run(["05"], tmp_path, set(), read=read) == []
    assert read["05"][1] == 0          # 调用方据此拒绝「0 命中＝过」


def test_cli_premain_refuses_empty_read(tmp_path, monkeypatch, capsys):
    from guji_manager import cli_seg
    import argparse
    a = argparse.Namespace(books=["05"], products=str(tmp_path), allow="", pages="", out="")
    with _pytest.raises(SystemExit) as e:
        cli_seg._cmd_premain(a)
    assert e.value.code == 2
    assert "一页都没读到" in capsys.readouterr().err


def test_cli_premain_prints_read_and_hits(tmp_path, capsys):
    from guji_manager import cli_seg
    import argparse
    _pack(tmp_path, "05", [1], [_c(i, 110) for i in range(1, 6)])
    a = argparse.Namespace(books=["05"], products=str(tmp_path), allow="", pages="", out="")
    with _pytest.raises(SystemExit) as e:
        cli_seg._cmd_premain(a)
    assert e.value.code == 0
    assert "读了" in capsys.readouterr().out


def test_short_row_cell_grown_back():
    """GUJI-792 第6项（汉书 32:131:2）：行线落在字里，格高 63（0.54×中位）、收缩后字块高 107——TALL 看不见，SHORT 要报；光矮不报。"""
    chars = [_c(i, 116) for i in range(1, 9)] + [_c(9, 107)]
    rs = {"cells": {"columns": [{"col": 1, "cells": [{"slot": i, "kind": "char", "y0": 0, "y1": 116} for i in range(1, 9)]
                                + [{"slot": 9, "kind": "char", "y0": 1000, "y1": 1063}]}]}}
    hits = sp.scan_page(_col(chars), None, rs)
    assert [h[1] for h in hits] == ["SHORT"] and "格9" in hits[0][2]
    assert sp.scan_page(_col(chars), None) == []            # 没给 row_segment 不查
    chars2 = chars[:-1] + [_c(9, 66)]                       # 字块没长回来＝本来就矮（一、列尾残格）
    assert sp.scan_page(_col(chars2), None, rs) == []


def test_short_flat_glyph_yi_not_reported():
    """P0-C（12-21）：一横的字（「一」，字块宽／高 ≥ 2）行线格矮、字块也矮，不报 SHORT（汉书 12:67:8、39:2:2、42:36:2 一类，实扫 54 条里 49 条）；
    真 SHORT（32:131:2「侯」字块 107×123，宽高比 1.15）照报。"""
    chars = [_c(i, 116, width=120) for i in range(1, 9)] + [_c(9, 39, width=122)]     # 「一」：格高 21，块 39×122
    rs = {"cells": {"columns": [{"col": 1, "cells": [{"slot": i, "kind": "char", "y0": 0, "y1": 116} for i in range(1, 9)]
                                + [{"slot": 9, "kind": "char", "y0": 1000, "y1": 1021}]}]}}
    assert sp.scan_page(_col(chars), None, rs) == []
    chars_real = chars[:-1] + [_c(9, 107, width=123)]
    rs_real = {"cells": {"columns": [{"col": 1, "cells": rs["cells"]["columns"][0]["cells"][:-1]
                                      + [{"slot": 9, "kind": "char", "y0": 1000, "y1": 1063}]}]}}
    hits = sp.scan_page(_col(chars_real), None, rs_real)
    assert [h[1] for h in hits] == ["SHORT"]
    # 没有宽度数据时不放过：照旧按高度判
    chars_nowidth = chars[:-1] + [_c(9, 107)]
    assert [h[1] for h in sp.scan_page(_col(chars_nowidth), None, rs_real)] == ["SHORT"]
