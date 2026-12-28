from types import SimpleNamespace as NS

from guji_manager.review import border_cards as bc


def test_body_windows_drops_table_cols(monkeypatch):
    wins = [NS(col=1), NS(col=21), NS(col=1010101), NS(col=1020306)]
    monkeypatch.setattr(bc, "page_column_windows", lambda res: wins)
    assert [w.col for w in bc.body_windows(None)] == [1, 21]


def test_body_windows_body_page_unchanged(monkeypatch):
    wins = [NS(col=c) for c in range(1, 22)]
    monkeypatch.setattr(bc, "page_column_windows", lambda res: wins)
    assert bc.body_windows(None) == wins


def test_is_table_col_fallback_and_reasons_by_design():
    from guji_manager.table_cols import is_table_col
    assert is_table_col(1010101) and is_table_col(9999999) and not is_table_col(21) and not is_table_col(999)


def test_drop_table_cells_body_unchanged():
    from guji_manager.table_cols import drop_table_cells, cell_col
    cells = [{"cell": "b:3:5:7"}, {"cell": "3:1010101:2"}, {"cell": "b:3:1020305:4a"}, {"cell": "b:3:21:1b"}]
    kept, held = drop_table_cells(cells)
    assert [c["cell"] for c in kept] == ["b:3:5:7", "b:3:21:1b"] and held == ["3:1010101:2", "b:3:1020305:4a"]
    assert cell_col("x") is None and cell_col("b:3:5:7") == 5
    body = [{"cell": f"b:1:{i}:1"} for i in range(1, 22)]
    assert drop_table_cells(body) == (body, [])


def test_table_cells_in_export():
    from guji_manager.land_text import table_cells_in
    chars = [("b:3:5:7", "字"), ("b:3:1010101:2", "一"), ("b:3:21:1b", "x")]
    assert table_cells_in(chars) == ["b:3:1010101:2"] and table_cells_in([("b:3:5:7", "字")]) == []
