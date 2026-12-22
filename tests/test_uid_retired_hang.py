from types import SimpleNamespace as NS

from guji_manager.uid import retired_hang as RH


def _ev(u, pin=False):
    return NS(target=NS(anchor={"u": u}), pin=pin)


def test_gone_us():
    lines = [{"lineage": [{"u": 3, "gone": True}, {"u": 4, "new": True}]}, {"lineage": [{"u": 9, "gone": True}]}, {}]
    assert RH.gone_us(lines) == [3, 9]


def test_count_hangers():
    evs = [_ev(3), _ev(3, pin=True), _ev(5), _ev(9), NS(target=NS(anchor=None), pin=False)]
    items = [{"u": 3, "state": "open"}, {"u": 3, "state": "closed"}, {"u": 7, "state": "open"}]
    r = RH.count_hangers({3, 9}, evs, items, lambda e: e.pin, lambda e: True)
    assert r == {"human": 2, "pin": 1, "pending": 1}


def test_report_empty_and_unreadable(monkeypatch):
    assert RH.report("b", []) == {"gone": 0, "human": 0, "pin": 0, "pending": 0}
