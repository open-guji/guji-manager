from types import SimpleNamespace as NS

from guji_manager.ops import retired_u_gate as G


def _led(map_):
    return [{"kind": "uid", "page": 2, "map": map_, "ts": "t"}]


def test_hits_current_in_retired():
    assert G.hits({"2:1:1": 30606, "2:1:2": 5}, {30606, 30607}) == [("2:1:1", 30606)]


def test_problems_blocks_when_current_u_is_retired():
    bt = NS(retired={30606, 30607})
    p = G.problems("31", "ws", read_ledger=lambda w, b: _led({"2:1:1": 30606, "2:1:2": 5}), read_bt=lambda b, w: bt)
    assert p and "作废号被用了" in p[0] and "u30606" in p[0]


def test_problems_ok_when_no_overlap_or_book_absent():
    bt = NS(retired={9})
    assert G.problems("31", "ws", read_ledger=lambda w, b: _led({"2:1:1": 1}), read_bt=lambda b, w: bt) == []
    assert G.problems("31", "ws", read_ledger=lambda w, b: _led({"2:1:1": 9}), read_bt=lambda b, w: None) == []


def test_unreadable_is_not_pass():
    from guji_manager.uid.booktext import BookTextUnreadable

    def boom(b, w):
        raise BookTextUnreadable("main 取不到")
    p = G.problems("31", "ws", read_ledger=lambda w, b: [], read_bt=boom)
    assert p and "没查成" in p[0]
    p = G.problems("31", "ws", read_ledger=lambda w, b: (_ for _ in ()).throw(OSError("x")), read_bt=lambda b, w: NS(retired=set()))
    assert p and "没查成" in p[0]
