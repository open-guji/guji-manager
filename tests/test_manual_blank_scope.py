from guji_manager.swap.booktext import manual_blank_in_scope, drop_manual_blank


def test_only_pages_keeps_out_of_scope_blank_cells():
    manual = {"92:3:4", "174:2:9", "190:1:1"}
    assert manual_blank_in_scope(manual, {92: None, 190: None}) == {"92:3:4", "190:1:1"}
    assert manual_blank_in_scope(manual, None) == manual      # 整册换包不限
    ch = {"pages": [{"page": 174, "columns": [{"col": 2, "cells": [{"a": "174:2:9", "c": "□", "u": 32470}]}]}]}
    drop = drop_manual_blank(ch, None, manual_blank_in_scope(manual, {92: None, 190: None}))
    assert drop == [] and ch["pages"][0]["columns"][0]["cells"][0]["u"] == 32470
