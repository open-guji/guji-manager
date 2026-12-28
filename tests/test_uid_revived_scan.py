from guji_manager.uid.ledger import Ledger
from guji_manager.uid.revived_scan import scan


def _row(page, ts, m, lin, src="advance"):
    return {"kind": "uid_ledger", "page": page, "ts": ts, "src": src, "map": m, "lineage": lin}


def _led(rows):
    return Ledger(book="41", path=None, lines=rows)


def test_revived_replacing_new_number_is_found():
    rows = [_row(9, "1", {"1:9:2:21a": 100}, []),
            _row(9, "2", {"1:9:2:21a": 200}, [{"u": 200, "new": True}, {"u": 100, "gone": True}]),
            _row(9, "3", {"1:9:2:21a": 100}, [{"u": 100, "revived": True}, {"u": 200, "gone": True}])]
    r = scan(_led(rows))
    assert len(r) == 1 and r[0]["revived"] == 100 and r[0]["replaced_new"] == [200] and r[0]["current"]


def test_plain_revive_without_replacement_not_reported():
    rows = [_row(9, "1", {"a": 100}, []),
            _row(9, "2", {}, [{"u": 100, "gone": True}]),
            _row(9, "3", {"a": 100}, [{"u": 100, "revived": True}])]
    assert scan(_led(rows)) == []
