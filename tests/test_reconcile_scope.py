import json
from guji_manager.swap.booktext import reconcile_char_cord


def _w(tmp_path, char_cells, cord_cells):
    (tmp_path / "1.char.json").write_text(json.dumps({"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": a, "c": "字"} for a in char_cells]}]}]}), encoding="utf-8")
    (tmp_path / "1.cord.json").write_text(json.dumps({"pages": [{"page": 1, "cells": [{"a": a} for a in cord_cells]}]}), encoding="utf-8")


def test_scope_ignores_out_of_scope_page(tmp_path):
    _w(tmp_path, ["10:1:1", "69:1:22"], ["10:1:1"])
    assert reconcile_char_cord(tmp_path, "1")[1]                                 # 整册检查：报错
    assert reconcile_char_cord(tmp_path, "1", scope_pages={10})[1] == []         # 页单换包：69 页存量不拦
    assert reconcile_char_cord(tmp_path, "1", scope_pages={69})[1]               # 范围内仍拦
