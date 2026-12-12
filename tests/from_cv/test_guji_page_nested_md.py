"""夹注里再夹双行小注（两字母子列，cv doc/design/夹注嵌套小注坐标.md）：guji-page 导出的 lines.md 要写嵌套
`<…|…<…|…>…>`，与 char 生成的分行稿同一写法，`parse_lines_md` 读回字序不变（脉经 2:17:1，MJ 12-12 land 2 往返不同）。"""
from guji_manager.formats import guji_char_cord as cc
from guji_manager.formats import guji_format as gf
from guji_manager.formats import guji_page as gp

# 读序：正文、外层右行、外层左行（沙、嵌套右行、嵌套左行、嵌套后续号的「達」）、正文
CELLS = [("時", "1", "main"), ("其", "2", "main"), ("脉", "3", "main"),
         ("甲", "4a", "jz_r"), ("乙", "5a", "jz_r"),
         ("沙", "4b", "jz_l"), ("一", "5ba", "jz_r"), ("作", "6ba", "jz_r"), ("涉", "7ba", "jz_r"),
         ("又", "5bb", "jz_l"), ("作", "6bb", "jz_l"), ("妙", "7bb", "jz_l"), ("達", "8b", "jz_l"),
         ("於", "9", "main")]


def _page(cells):
    runs = []
    for i, (_, _, ln) in enumerate(cells):
        if runs and runs[-1]["lane"] == ln:
            runs[-1]["text"][1] = i + 1
        else:
            runs.append({"lane": ln, "text": [i, i + 1]})
    return {"page": {"index": 17}, "text": "".join(c[0] for c in cells),
            "regions": [{"columns": [{"id": "c1", "runs": runs}]}],
            "glyphs": [{"text": [i, i + 1], "cv_id": f"2:17:1:{k}"} for i, (_, k, _) in enumerate(cells)]}


def test_nested_md_written_and_parsed_back():
    page = _page(CELLS)
    md = gp.to_guji_markdown(page)
    assert md.splitlines()[1] == "時其脉<甲乙|沙<一作涉|又作妙>達>於"
    toks = [t for pg in gf.parse_lines_md(md) for ln in pg["lines"] for t in ln["tokens"]]
    assert "".join(t["t"] for t in toks) == page["text"]
    assert cc.lines_slots(md) == [f"17:1:{k}" for _, k, _ in CELLS]


def test_flat_columns_unchanged():
    cells = [("時", "1", "main"), ("甲", "2a", "jz_r"), ("乙", "2b", "jz_l"), ("於", "3", "main")]
    assert gp.to_guji_markdown(_page(cells)).splitlines()[1] == "時<甲|乙>於"


def test_roundtrip_with_char_lines_md():
    """核 9.1 往返：char 生成（guess_c_as_qz=True）与 guji-page 导出的 lines.md 逐字节相同。"""
    md = gp.to_guji_markdown(_page(CELLS)) + "\n"
    char = {"pages": [{"page": 17, "columns": [{"col": 1, "cells": [{"a": f"17:1:{k}", "c": c} for c, k, _ in CELLS]}]}]}
    assert cc.char_to_lines_md(char, guess_c_as_qz=True) == md
