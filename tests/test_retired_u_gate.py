from types import SimpleNamespace as NS

from guji_manager.ops import retired_u_gate as G


def _led(map_):
    return [{"kind": "uid", "page": 2, "map": map_, "ts": "t"}]


def test_hits_current_in_retired():
    assert G.hits({"2:1:1": 30606, "2:1:2": 5}, {30606, 30607}) == [("2:1:1", 30606)]


def _bt(**kw):
    d = {"retired": set(), "retired_into": {}, "retired_known": set()}
    d.update(kw)
    return NS(**d)


def test_gone_class_is_hint_only_not_block():
    bt = _bt(retired={30606}, retired_known={30606})
    led = lambda w, b: _led({"2:1:1": 30606, "2:1:2": 5})  # noqa: E731
    assert G.problems("31", "ws", read_ledger=led, read_bt=lambda b, w: bt) == []
    assert "不拦" in G.hint_line("31", "ws", read_ledger=led, read_bt=lambda b, w: bt)


def test_into_class_blocks_and_unknown_origin_blocks():
    led = lambda w, b: _led({"2:1:1": 30606, "2:1:2": 30607})  # noqa: E731
    bt = _bt(retired={30606, 30607}, retired_into={30606: 99}, retired_known={30606})
    p = G.problems("31", "ws", read_ledger=led, read_bt=lambda b, w: bt)
    assert p and "u30606" in p[0] and "并入 u99" in p[0] and "u30607" in p[0] and "来路没记" in p[0]


def test_problems_ok_when_no_overlap_or_book_absent():
    bt = _bt(retired={9})
    assert G.problems("31", "ws", read_ledger=lambda w, b: _led({"2:1:1": 1}), read_bt=lambda b, w: bt) == []
    assert G.problems("31", "ws", read_ledger=lambda w, b: _led({"2:1:1": 9}), read_bt=lambda b, w: None) == []


def test_unreadable_is_not_pass():
    from guji_manager.uid.booktext import BookTextUnreadable

    def boom(b, w):
        raise BookTextUnreadable("main 取不到")
    p = G.problems("31", "ws", read_ledger=lambda w, b: [], read_bt=boom)
    assert p and "没查成" in p[0]
    p = G.problems("31", "ws", read_ledger=lambda w, b: (_ for _ in ()).throw(OSError("x")), read_bt=lambda b, w: _bt())
    assert p and "没查成" in p[0]
