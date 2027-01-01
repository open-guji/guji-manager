from guji_manager.launch.v01 import first_entry_rows


def test_first_entry_rows_only_all_zero():
    rows = [
        {"reason": "lib_missing", "detail": "all_zero:姪", "ref": "姪"},
        {"reason": "lib_missing", "detail": "own_zero_borrow_has:分", "ref": "分"},
        {"reason": "lib_sparse_dissent", "detail": "all_zero:x", "ref": "x"},
        {"reason": "lib_missing", "detail": "", "ref": "一"},
    ]
    assert [x["ref"] for x in first_entry_rows(rows)] == ["姪"]


def _rows(chars):
    return [{"reason": "lib_missing", "detail": f"all_zero:{c}", "ref": c} for c in chars]


def test_verdict_zero_and_within_line_pass():
    from guji_manager.launch.v01 import first_entry_verdict
    assert first_entry_verdict([])["ok"]
    assert first_entry_verdict(_rows("甲乙丙" * 5))["ok"]          # 15 格、每字 5 格：刚好过线


def test_verdict_over_vol_or_char_stops():
    from guji_manager.launch.v01 import first_entry_verdict
    v = first_entry_verdict(_rows("甲乙丙" * 5 + "丁"))            # 16 格
    assert not v["ok"] and v["over_vol"]
    v = first_entry_verdict(_rows("𮪍" * 6))                        # 同字 6 格
    assert not v["ok"] and v["over_chars"] == {"𮪍": 6}


def test_verdict_routed_cells_not_counted():
    from guji_manager.launch.v01 import first_entry_verdict
    rows = [{"reason": "lib_missing", "detail": "all_zero:𮪍", "ref": "𮪍", "cell": f"03:1:1:{i}"} for i in range(8)]
    assert not first_entry_verdict(rows)["ok"]                       # 同字 8 格
    v = first_entry_verdict(rows, routed={f"03:1:1:{i}" for i in range(8)})
    assert v["ok"] and v["n"] == 0 and v["routed"] == 8
