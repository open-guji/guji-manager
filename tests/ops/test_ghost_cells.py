from guji_manager.ops import ghost_cells as G


def _col(ci, text):
    return [(i + 1, f"14:1:{ci}:{i + 1}", c) for i, c in enumerate(text)]


def test_ghost_run_found():
    cols = {1: _col(1, "及諸王八月立子霸為魯王" + "諸葛恪征六安破魏將謝"), 2: _col(2, "六年春正月新都言白虎見諸葛恪征六安破魏將謝")}
    r = G.scan_page(cols)
    assert r["ghost"] and r["ghost"][0]["col"] == 1


def test_empty_columns():
    cols = {i: _col(i, "") if False else [(j, f"14:2:{i}:{j}", "") for j in range(1, 22)] for i in range(1, 4)}
    assert G.scan_page(cols)["empty_cells"] == 63


def test_normal_page_clean():
    cols = {1: _col(1, "天地玄黃宇宙洪荒日月盈昃"), 2: _col(2, "辰宿列張寒來暑往秋收冬藏")}
    assert G.scan_page(cols) == {"ghost": [], "empty_cells": 0}
