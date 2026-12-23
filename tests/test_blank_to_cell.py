"""cord blank 标记 → 字格（全唐文 051:82:1:1「二」）。"""
import copy

import pytest

from guji_manager.ops.blank_to_cell import plan


def _docs():
    char = {"u_max": 50, "u_retired": [{"u": 7, "gone": True}],
            "pages": [{"page": 82, "columns": [{"col": 1, "lead_blank": 1, "cells": [{"a": "82:1:2", "c": "妃", "u": 10}, {"a": "82:1:3", "c": "湘", "u": 11}]}]}]}
    cord = {"pages": [{"page": 82, "cells": [{"a": "82:1:2", "box": [1, 2, 3, 4]}, {"a": "82:1:3", "box": [5, 6, 7, 8]}],
                       "marks": [{"kind": "blank", "id": "x", "slot": 1, "col": 1, "box": [9, 9, 9, 9]}]}]}
    return char, cord


def test_plan_inserts_cell_removes_mark_and_lead_blank():
    char, cord = _docs()
    r = plan(char, cord, 82, 1, 1, "二", 40)
    assert r["box"] == [9, 9, 9, 9]
    assert [c["a"] for c in cord["pages"][0]["cells"]] == ["82:1:1", "82:1:2", "82:1:3"] and "marks" not in cord["pages"][0]
    col = char["pages"][0]["columns"][0]
    assert col["cells"][0] == {"a": "82:1:1", "c": "二", "u": 40} and "lead_blank" not in col


@pytest.mark.parametrize("kw,msg", [({"u": 10}, "已在"), ({"u": 7}, "u_retired"), ({"u": 99}, "u_max"), ({"ch": "二二"}, "单字")])
def test_plan_refuses(kw, msg):
    char, cord = _docs()
    args = {"u": 40, "ch": "二"} | kw
    with pytest.raises(ValueError, match=msg):
        plan(char, cord, 82, 1, 1, args["ch"], args["u"])


def test_plan_needs_blank_mark_and_free_slot():
    char, cord = _docs()
    with pytest.raises(ValueError, match="没有 col=1 slot=5"):
        plan(char, cord, 82, 1, 5, "二", 40)
    char2, cord2 = _docs()
    cord2["pages"][0]["cells"].insert(0, {"a": "82:1:1", "box": [0, 0, 0, 0]})
    with pytest.raises(ValueError, match="已存在"):
        plan(char2, cord2, 82, 1, 1, "二", 40)


def test_ink_outside_flags_stroke_beyond_box():
    from PIL import Image, ImageDraw
    from guji_manager.ops.blank_to_cell import ink_outside
    im = Image.new("L", (400, 400), 255)
    d = ImageDraw.Draw(im)
    d.rectangle([110, 100, 190, 110], fill=0)          # 框内上横
    d.rectangle([110, 175, 190, 185], fill=0)          # 下横落在框外（框 y=100..160）
    assert "下" in ink_outside(im, [100, 100, 100, 60]) and "上" not in ink_outside(im, [100, 100, 100, 60])
    assert not ink_outside(im, [100, 100, 100, 100])    # 框加高后罩住
