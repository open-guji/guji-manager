"""GUJI-903：检查缺输入报「未检」，不静默当通过。"""
import json

from guji_manager import seg_check as SC
from guji_manager.unchecked import Unchecked, blocks


def test_unchecked_counts_and_blocks():
    u = Unchecked()
    assert not blocks(u) and u.lines() == []
    u.note("c", "殿本 21 p225", "没有 char_decide")
    u.note("c", "殿本 21 p226", "没有 char_decide")
    assert blocks(u) and u.summary()["unchecked"] == 2 and "没有 char_decide" in "".join(u.lines())


def test_jz_geo_rows_reports_missing_inputs(tmp_path):
    book = tmp_path / "21"
    (book / "row_segment").mkdir(parents=True)
    (book / "row_segment" / "p0225.json").write_text(json.dumps({"cells": {"columns": []}}), encoding="utf-8")
    (book / "row_segment" / "p0226.json").write_text("{坏", encoding="utf-8")
    u = Unchecked()
    assert SC.jz_geo_rows(["21", "22"], None, tmp_path, unchecked=u) == []
    miss = {m for _, _, m in u.items}
    assert any("没有 cell_shrink" in m for m in miss) and any("row_segment 读不出" in m for m in miss) and any("没有 row_segment" in m for m in miss)
