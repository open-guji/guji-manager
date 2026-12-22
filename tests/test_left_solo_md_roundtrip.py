"""只有左行的夹注（b-only）写 <|字>，读回是 jz_l、锚点 b；只有右行仍写 <字>、锚点 a（CV0 12-22）。"""
import dataclasses

from guji_manager.formats import guji_char_cord as CC
from guji_manager.formats import guji_format as GF
from guji_manager.render import guji_markdown as g


def _cell(a, c):
    return {"a": a, "c": c}


def test_char_cord_column_line_left_only_and_right_only():
    left = {"cells": [_cell("5:1:1", "梁"), _cell("5:1:2b", "叔"), _cell("5:1:3b", "玠"), _cell("5:1:4", "二")]}
    assert CC.column_line(left) == "梁<|叔玠>二"
    right = {"cells": [_cell("5:1:1a", "叔"), _cell("5:1:2a", "玠")]}
    assert CC.column_line(right) == "<叔玠>"
    both = {"cells": [_cell("5:1:1a", "甲"), _cell("5:1:2a", "乙"), _cell("5:1:1b", "丙"), _cell("5:1:2b", "丁")]}
    assert CC.column_line(both) == "<甲乙|丙丁>"


def test_roundtrip_left_only_anchors_are_b():
    md = "<!-- p5 -->\n梁<|叔玠>二\n"
    anchors = [(x["a"], x["lane"]) for x in GF.derive_anchors(md) if x["lane"].startswith("jz")]
    assert anchors == [("5:1:2b", "jz_l"), ("5:1:3b", "jz_l")]


def test_roundtrip_right_only_anchors_are_a():
    md = "<!-- p5 -->\n梁<叔玠>二\n"
    anchors = [(x["a"], x["lane"]) for x in GF.derive_anchors(md) if x["lane"].startswith("jz")]
    assert anchors == [("5:1:2a", "jz_r"), ("5:1:3a", "jz_r")]


def test_guji_markdown_render_left_only():
    from guji_manager._cv import SlotRec
    fields = {f.name for f in dataclasses.fields(SlotRec)}
    base = {f.name: None for f in dataclasses.fields(SlotRec)}

    def rec(slot, sub, ch):
        d = dict(base)
        d.update(col=1, slot=slot, sub=sub, kind=f"jiazhu_{sub}", char=ch, excluded=False)
        if "doubts" in fields:
            d["doubts"] = []
        return SlotRec(**{k: v for k, v in d.items() if k in fields})
    assert "<|叔玠>" in g.render_column([rec(1, "b", "叔"), rec(2, "b", "玠")], 0, 0, None)
    assert "<叔玠>" in g.render_column([rec(1, "a", "叔"), rec(2, "a", "玠")], 0, 0, None)
    assert "<甲|丙>" in g.render_column([rec(1, "a", "甲"), rec(1, "b", "丙")], 0, 0, None)
