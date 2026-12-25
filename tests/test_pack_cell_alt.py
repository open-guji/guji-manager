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


def test_pack_cell_id_of_u_ignores_book_text_address(monkeypatch):
    """三国志01 215:4：u45241 账 1a、书文 2a——只按 u 取账里的格号，不看书文地址；没 u／没账停（CV0 12-25）。"""
    _setup(monkeypatch, ledger={45241: "215:4:1a"}, sha="abc@alt4")
    assert H.pack_cell_id_of_u("ws", "01", 45241) == "01:215:4:1a"
    assert H.pack_cell_id_of_u("ws", "01", None) is None
    assert H.pack_cell_id_of_u("ws", "01", 999) is None
    _setup(monkeypatch, ledger=None, sha=None)
    assert H.pack_cell_id_of_u("ws", "01", 45241) is None
    _setup(monkeypatch, ledger={45241: "215:4:1a"}, sha="abc")
    assert H.pack_cell_id_of_u("ws", "01", 45241) is None       # 备选列但账这页不是备选切法


def test_shift_run_cells_handles_alt_head_slot():
    """备选切法列首格 slot=-1：按列内次序比（GM3 闸改读备选号 patch，GM2 12-25）。真平移照样标，同号无错开不标。"""
    ids = [-1, 1, 2, 3, 4, 5]
    mach = {f"01:1:1:{s}": c for s, c in zip(ids, "甲乙丙丁戊己")}
    shifted = {f"01:1:1:{s}": c for s, c in zip(ids, "X甲乙丙丁戊")}
    assert set(H.shift_run_cells(mach, shifted)) == {f"01:1:1:{s}" for s in (-1, 1, 2, 3, 4)}
    assert H.shift_run_cells(mach, dict(mach)) == {}
