"""册名写法：查库按册取决定／裁定一律走 decisions_client.book_spellings／iter_book（12-27，001 被 lstrip 成 1 读到 0 条）。"""
import pathlib
import re

from guji_manager.decisions_client import DecisionsClient, book_spellings


def test_spellings():
    assert book_spellings("001") == ["001", "1", "01"]
    assert book_spellings("1") == ["1", "01", "001"]
    assert book_spellings("03") == ["03", "3", "003"]
    assert book_spellings("abc") == ["abc"]


def test_iter_book_covers_all_spellings_and_dedupes(monkeypatch):
    rows = {"001": [{"id": "a", "u": 1}], "1": [], "01": [{"id": "b", "u": 2}, {"id": "a", "u": 1}]}
    c = DecisionsClient.__new__(DecisionsClient)
    monkeypatch.setattr(DecisionsClient, "iter", lambda self, ws, **kw: iter(rows.get(kw["book"], [])))
    assert [d["id"] for d in c.iter_book("ws", "001")] == ["a", "b"]


def test_rulings_by_u_does_not_lstrip_book():
    """并号闸读裁定不许再 lstrip('0')（001→1，库里读 0 条）。"""
    src = pathlib.Path(__file__).resolve().parents[1].joinpath("guji_manager/uid/__init__.py").read_text(encoding="utf-8")
    body = src[src.index("def _rulings_by_u"):src.index("def enter_page")]
    assert not re.search(r"lstrip\(.0.\)", body) and "iter_book" in body


def test_no_lstrip_book_in_uid_db_queries():
    src = pathlib.Path(__file__).resolve().parents[1].joinpath("guji_manager/uid/cli.py").read_text(encoding="utf-8")
    assert 'vols = sorted({book, book.lstrip("0") or book})' not in src
