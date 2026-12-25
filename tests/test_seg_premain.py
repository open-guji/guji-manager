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


# ---- SLIVER（过小）与 PAIR（相邻两格合起来是一字），12-24 查「过小格为何没被拦下」----
def _g(slot, y0, h, w=100, **kw):
    return {**_c(slot, h, **kw), "width": w, "bbox_page": [0, y0, w, y0 + h]}


def _chain(n=12, h=100, **kw):
    return [_g(i, (i - 1) * h, h, **kw) for i in range(1, n + 1)]


def test_sliver_small_cell_reported():
    chars = _chain()
    chars[4] = _g(5, 400, 20, w=30)      # 0.2× 中位：一个字只留下一截
    hits = sp.scan_page(_col(chars), None)
    assert [h[1] for h in hits] == ["SLIVER"] and "格5" in hits[0][2]


def test_sliver_not_for_flat_or_junk():
    chars = _chain()
    chars[4] = _g(5, 400, 30, w=110)     # 一横的字（宽／高 3.7，本列中位 1.0）：「一」本来就矮
    chars[8] = _g(9, 800, 8)             # 矮于 0.12× 是框线残片，不在这里报
    assert sp.scan_page(_col(chars), None) == []


def test_sliver_flat_is_relative_to_column():
    """史記序文页整页格都扁（宽／高中位 ≈ 2）：绝对 2.0 会把整页当「一」，漏掉过小格；要比本列再扁 1.5 倍才算一横。"""
    chars = _chain(h=60, w=120)
    chars[4] = _g(5, 240, 15, w=120)     # 0.25×，宽高比 8＝本列 4 倍 → 是一横，不报
    chars[6] = _g(7, 360, 20, w=50)      # 0.33×，宽高比 2.5＝本列 1.25 倍 → 不是一横，报
    kinds = [(h[1], h[2][:3]) for h in sp.scan_page(_col(chars), None)]
    assert kinds == [("SLIVER", "格7 ")]


def test_pair_two_halves_of_one_char():
    """康熙 04:91:3「爲」：夹注 a 链里相邻两格各 ≈ 0.5 个字高，合起来 1 个字高。"""
    a = [_g(i, (i - 1) * 100, 100, sub="a", step3_kind="jiazhu") for i in range(1, 21)]
    a[10] = _g(11, 1000, 38, w=60, sub="a", step3_kind="jiazhu")
    a[11] = _g(12, 1040, 40, w=60, sub="a", step3_kind="jiazhu")
    hits = sp.scan_page(_col(a), None)
    assert [h[1] for h in hits] == ["PAIR"] and "11a+12a" in hits[0][2]


def test_pair_needs_adjacent_slots_and_small_span():
    chars = _chain()
    chars[4] = _g(5, 400, 40, w=60)
    chars[5] = _g(6, 500, 40, w=60)            # 两格之间隔着 60px 空：合占 1.4× 中位，不是一个字
    assert sp.scan_page(_col(chars), None) == []
    chars[5] = _g(6, 440, 40, w=60)      # 紧挨着：合占 0.8×
    assert [h[1] for h in sp.scan_page(_col(chars), None)] == ["PAIR"]


def test_pair_skipped_when_column_heights_uneven():
    """反例（SJ 12-24 核过）：史記 01:42:6:34、01:40:4:13、01:42:7:30 是「三」「等」两个挤在一起的字，分两格是对的。
    这类页格高本来就不匀（序文页、一二三成串）：矮格占本列 ≥ 20% 就不报邻格对。"""
    chars = _chain(n=20, h=100)
    for i in (3, 4, 9, 10, 13):          # 5/20 个格是矮格
        chars[i] = _g(i + 1, i * 100, 52, w=60)
    assert [h for h in sp.scan_page(_col(chars), None) if h[1] == "PAIR"] == []


def test_pair_flat_cells_not_paired():
    chars = _chain()
    chars[4] = _g(5, 400, 40, w=120)     # 「二」「三」类扁块
    chars[5] = _g(6, 440, 40, w=120)
    assert sp.scan_page(_col(chars), None) == []
