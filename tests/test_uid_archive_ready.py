from datetime import datetime, timezone

from guji_manager.uid import archive_ready as AR
from guji_manager.uid.booktext import BookTextState
from guji_manager.uid.ledger import Ledger, make_line


def _led(tmp_path):
    p = tmp_path / "feedback" / "uid"
    p.mkdir(parents=True)
    (p / "01.jsonl").write_text("", encoding="utf-8")
    led = Ledger.load("01", p)
    led.append([make_line("01", 1, "sha1", {"1:1:1": 1, "1:1:2": 2}, src="advance", ts="2026-11-01T00:00:00Z")])
    return led


def test_check_book_text_match_and_diff(tmp_path):
    led = _led(tmp_path)
    ok = BookTextState(path="x", u_max=led.u_max(), retired=set(led.retired()))
    ok.cells[1] = [(1, None, "甲"), (2, None, "乙")]
    assert AR.check_book_text(led, ok) == []
    bad = BookTextState(path="x", u_max=led.u_max() + 1, retired=set())
    bad.cells[1] = [(1, None, "甲"), (3, None, "丙")]
    errs = AR.check_book_text(led, bad)
    assert any("u 集合" in e for e in errs) and any("u_max" in e for e in errs)


def test_parse_ts():
    assert AR._parse_ts("2026-11-01T00:00:00Z") == datetime(2026, 11, 1, tzinfo=timezone.utc)
    assert AR._parse_ts("") is None
