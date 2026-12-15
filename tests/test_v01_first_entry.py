from guji_manager.launch.v01 import first_entry_rows


def test_first_entry_rows_only_all_zero():
    rows = [
        {"reason": "lib_missing", "detail": "all_zero:姪", "ref": "姪"},
        {"reason": "lib_missing", "detail": "own_zero_borrow_has:分", "ref": "分"},
        {"reason": "lib_sparse_dissent", "detail": "all_zero:x", "ref": "x"},
        {"reason": "lib_missing", "detail": "", "ref": "一"},
    ]
    assert [x["ref"] for x in first_entry_rows(rows)] == ["姪"]
