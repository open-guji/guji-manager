import pytest

from guji_manager import ai_hold as H
from guji_manager.uid.ledger import ledger_book_name


def test_resolves_to_actual_ledger_name(tmp_path):
    (tmp_path / "001.jsonl").write_text("")
    (tmp_path / "14.jsonl").write_text("")
    assert ledger_book_name("1", tmp_path) == "001"
    assert ledger_book_name("01", tmp_path) == "001"
    assert ledger_book_name("001", tmp_path) == "001"
    assert ledger_book_name("14", tmp_path) == "14" and ledger_book_name("014", tmp_path) == "14"
    assert ledger_book_name("2", tmp_path) == "2"          # 没账：原样
    assert ledger_book_name("abc", tmp_path) == "abc"


def test_mixed_names_refuse_to_guess(tmp_path):
    (tmp_path / "001.jsonl").write_text("")
    (tmp_path / "1.jsonl").write_text("")
    assert ledger_book_name("1", tmp_path) == "1"          # 原样有账就用原样
    with pytest.raises(ValueError):
        ledger_book_name("01", tmp_path)


def test_unlanded_u_ok_uses_actual_ledger_name(monkeypatch, tmp_path):
    (tmp_path / "001.jsonl").write_text("")
    monkeypatch.setenv("GUJI_FEEDBACK_DIR", str(tmp_path.parent))
    monkeypatch.setattr("guji_manager.uid.ledger.default_root", lambda: tmp_path)
    seen = []
    monkeypatch.setattr("guji_manager.u_stamp.u_map", lambda b, cells, ref=None: seen.append(b) or {cells[0]: 7})
    monkeypatch.setattr(H, "vol_unlanded", lambda ws, book: True)
    assert H._unlanded_u_ok("ws", "1", "3:2:1", 7) is True and seen == ["001"]
