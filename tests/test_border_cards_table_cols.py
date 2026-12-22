from types import SimpleNamespace as NS

from guji_manager.review import border_cards as bc


def test_body_windows_drops_table_cols(monkeypatch):
    wins = [NS(col=1), NS(col=21), NS(col=100000), NS(col=100123)]
    monkeypatch.setattr(bc, "page_column_windows", lambda res: wins)
    assert [w.col for w in bc.body_windows(None)] == [1, 21]


def test_body_windows_body_page_unchanged(monkeypatch):
    wins = [NS(col=c) for c in range(1, 22)]
    monkeypatch.setattr(bc, "page_column_windows", lambda res: wins)
    assert bc.body_windows(None) == wins


def test_is_table_col_fallback_and_reasons_by_design():
    from guji_manager.table_cols import is_table_col
    assert is_table_col(100000) and is_table_col(120305) and not is_table_col(21) and not is_table_col(99999)
