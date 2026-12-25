"""备选切法列：有身份账且账这页现行行是备选切法（cells_sha 带 @alt）→ 按 u 取账里的格号＝包里备选号，放行；
册没账、或账这页不是备选切法 → 照旧停（GM2 12-25，CV4 1159 / GM3 b7f79386）。"""
from pathlib import Path

from guji_manager import ai_hold as H


def _setup(monkeypatch, *, ledger, sha):
    monkeypatch.setattr(H, "_pack_vol_dir", lambda ws, book: Path("/x/products/01"))
    monkeypatch.setattr(H, "_pack_main_problem", lambda ws, d: None)
    monkeypatch.setattr(H, "_alt_col_of", lambda d, a: a.startswith("215:4:"))
    monkeypatch.setattr(H, "_uid_ledger", lambda book: ledger)
    monkeypatch.setattr(H, "_uid_page_sha", lambda book, a: sha)
    monkeypatch.setattr(H, "_PACK_SESSION", None)


def test_alt_col_with_alt_ledger_maps_by_u(monkeypatch):
    _setup(monkeypatch, ledger={45241: "215:4:1a"}, sha="abc@alt4")
    # 书文（主切号）把 u45241 记在 2a；账／包是备选号 1a：按 u 取到 1a
    assert H._pack_cell("ws", "01", "01:215:4:2a", 45241) == (Path("/x/products/01"), "01:215:4:1a")


def test_alt_col_ledger_not_alt_stays_stopped(monkeypatch):
    _setup(monkeypatch, ledger={45241: "215:4:1a"}, sha="abc")
    assert H._pack_cell("ws", "01", "01:215:4:2a", 45241) is None


def test_alt_col_without_ledger_stays_stopped(monkeypatch):
    _setup(monkeypatch, ledger=None, sha=None)
    monkeypatch.setattr(H, "_cur_addr", lambda ws, book, u: "215:4:2a")
    assert H._pack_cell("ws", "01", "01:215:4:2a", 45241) is None


def test_non_alt_col_unchanged(monkeypatch):
    _setup(monkeypatch, ledger={7: "10:1:1"}, sha=None)
    assert H._pack_cell("ws", "01", "01:10:1:1", 7) == (Path("/x/products/01"), "01:10:1:1")
