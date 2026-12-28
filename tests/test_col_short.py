# -*- coding: utf-8 -*-
from __future__ import annotations

import numpy as np

from guji_manager import col_short as CS

W, H = 1000, 2600
PERIOD = 100


def _docs(n_short=10, ncols=8, kind="char"):
    lines, cols = [], []
    for i in range(ncols):
        x0 = 20 + i * 110
        lines.append({"col": i + 1, "x0": x0, "x1": x0 + 110})
        n = n_short if i == ncols - 1 else 21
        cells = [{"kind": kind, "quad_page": [(W - (x0 + 100), 100 + k * PERIOD), (W - (x0 + 10), 100 + k * PERIOD),
                                              (W - (x0 + 10), 100 + (k + 1) * PERIOD - 5), (W - (x0 + 100), 100 + (k + 1) * PERIOD - 5)]} for k in range(n)]
        cols.append({"col": i + 1, "cells": cells})
    return {"cells": {"columns": cols, "period": PERIOD}}, {"lines": lines}


def _gray(lost_ink=True):
    """图上 8 列各 21 个字；lost_ink=False 时最后一列只有 5 个字（段末短列）。"""
    g = np.full((H, W), 255, np.uint8)
    for i in range(8):
        x0 = 20 + i * 110
        a = W - (x0 + 110)
        n = 10 if (i == 7 and not lost_ink) else 21
        for k in range(n):
            g[100 + k * PERIOD + 15:100 + (k + 1) * PERIOD - 20, a + 40:a + 70] = 0
    return g


def test_short_column_with_ink_in_empty_slots_is_reported():
    rs, bd = _docs()
    r = CS.check_page(rs, bd, _gray(True))
    assert len(r) == 1 and r[0]["列"] == 8 and r[0]["格"] == 10 and r[0]["缺墨段"] >= 10


def test_short_column_without_ink_is_quiet_paragraph_end():
    rs, bd = _docs()
    assert CS.check_page(rs, bd, _gray(False)) == []


def test_booktext_already_filled_or_sparse_page_is_quiet():
    rs, bd = _docs()
    g = _gray(True)
    assert CS.check_page(rs, bd, g, None, {8: 21})  == []                 # 书文该列已补
    assert CS.check_page(rs, bd, g, None, {8: 10})                         # 书文也短：报
    rs2, bd2 = _docs(kind="blank")                                        # 其他列都是空格（卷题页等）：不报
    for c in rs2["cells"]["columns"][:-1]:
        for x in c["cells"]:
            x["kind"] = "blank"
    assert CS.candidate_cols(rs2) == []


def test_candidate_cols_pack_only_and_book_text_reader(tmp_path):
    import json
    rs, _ = _docs()
    assert CS.candidate_cols(rs) == [(8, 10, 21.0)]
    f = tmp_path / "x" / "y" / "z" / "bkxyz" / "default"
    f.mkdir(parents=True)
    (f / "01.char.json").write_text(json.dumps({"pages": [{"page": 5, "columns": [{"col": 1, "cells": [1, 2]}, {"col": 2, "cells": []}]}]}))
    assert CS.book_text_col_cells("bkxyz", "01", 5, tmp_path) == {1: 2, 2: 0}
    assert CS.book_text_col_cells("bkxyz", "01", 6, tmp_path) is None


def test_short_title_column_under_nine_cells_is_not_candidate():
    rs, _ = _docs(n_short=6)
    assert CS.candidate_cols(rs) == []
