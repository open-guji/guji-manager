from guji_manager.ops import ledger_booktext_check as C


def test_compare_categories():
    cur = {"03:1:1:1": 1, "03:1:1:2": 2, "03:1:1:3a": 3, "03:1:2:1": 4, "03:1:1:5": 5, "03:2:1:1": 6, "03:2:1:2": 7}
    bt_u = {1: "1:1:1", 2: "1:1:3", 3: "1:1:3", 4: "1:2:9", 8: "2:1:1"}
    bt_at = {"1:1:1": 1, "1:1:3": 2, "1:2:9": 4, "2:1:1": 8}
    rows = {r[1]: r[5] for r in C.compare(cur, {9, 8}, bt_u, bt_at, vol="03")}
    assert 1 not in rows                                  # 一致不列
    assert rows[2] == "shift1" and rows[3] == "suffix" and rows[4] == "shift_n"
    assert rows[5] == "bt_no_cell"                         # 书文 1:1:5 没号
    assert rows[6] == "bt_renumbered"                      # 账现格 2:1:1 上书文是 u8
    assert rows[7] == "bt_no_cell"
    assert rows[8] == "bt_has_retired" or 8 in rows


def test_pages_filter():
    cur = {"03:1:1:1": 1, "03:2:1:1": 2}
    rows = C.compare(cur, set(), {}, {}, pages={2}, vol="03")
    assert [r[1] for r in rows] == [2]


def test_alt_column_not_counted_as_missing_cell():
    cur = {"03:1:3:1": 1, "03:1:1:2": 2}
    rows = {r[1]: r[5] for r in C.compare(cur, set(), {}, {"1:1:1": 9}, vol="03", bt_cols={(1, 1)})}
    assert rows[1] == "bt_no_col" and rows[2] == "bt_no_cell"
