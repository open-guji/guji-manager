from guji_manager.swap.booktext import emptied_columns


def _c(page, cols):
    return {"pages": [{"page": page, "columns": [{"col": n, "cells": [{"a": f"{page}:{n}:{i + 1}", "c": ch} for i, ch in enumerate(s)]} for n, s in cols.items()]}]}


def test_column_renumbered_not_emptied():
    old = _c(9, {6: "甲乙丙丁戊己庚辛", 7: "新莽之亂尚備此樂云六代"})
    new = _c(9, {5: "甲乙丙丁戊己庚辛", 6: "新莽之亂尚備此樂云六代"})
    assert emptied_columns(old, new) == []


def test_column_really_cut_still_reported():
    old = _c(9, {6: "甲乙丙丁戊己庚辛", 7: "新莽之亂尚備此樂云六代"})
    new = _c(9, {6: "甲乙丙丁戊己庚辛"})
    assert emptied_columns(old, new) == ["9:7（旧 11 格含 11 字）"]
