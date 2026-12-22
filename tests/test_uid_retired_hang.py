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


def _led(book="b"):
    from guji_manager.uid.ledger import Ledger
    led = Ledger.__new__(Ledger)
    led.book, led.lines, led.root, led.path = book, [], None, None
    return led


def _enter(prev_map, new_cells, left_solo, chars_old=None):
    """账里先有一页（prev_map：格号→u，框同新页同 id 的框），再入新切分。"""
    from guji_manager.uid import enter_page
    from guji_manager.uid.ledger import make_line
    from guji_manager.uid.match import Cell
    from guji_manager.uid.source import PageCut
    led = _led()
    boxes = {k: [i * 60, 0, 50, 50] for i, k in enumerate(prev_map)}
    led.lines.append(make_line("b", 5, "s0", prev_map, boxes=boxes, chars=chars_old, lineage=[], via={}, src="t"))
    led.page = lambda pg: led.lines[-1]
    cut = PageCut(5, "s1", new_cells, {c.id: [0, 0, 1, 1] for c in new_cells}, left_solo=left_solo)
    ctr = iter(range(100, 200))
    return enter_page(led, cut, lambda: next(ctr), src="t")


def test_fake_a_in_flagged_range_dropped_before_match_no_wrong_inherit():
    """旗标段内新页没有 a 的旧 a 先排除：它的字「叔」不会被第 5 档字序列兜底配给新页里同字的别的格；记 why。"""
    from guji_manager.uid.match import Cell
    from guji_manager.uid.source import parse_left_solo
    prev = {"b:5:3:9a": 11, "b:5:3:9b": 12, "b:5:3:40": 13}
    chars = {"b:5:3:9a": "叔", "b:5:3:9b": "玠", "b:5:3:40": "x"}
    new = [Cell("b:5:3:9b", (60, 0, 110, 50), "玠"), Cell("b:5:3:41", (500, 0, 550, 50), "叔")]
    d = _enter(prev, new, {3: parse_left_solo(["jiazhu_left_solo:9-18"])}, chars)
    assert d["map"]["b:5:3:9b"] == 12                         # b 继承
    assert d["map"]["b:5:3:41"] != 11                         # 假 a 的 u 不被同字新格错继承
    gone = {x["u"]: x for x in d["lineage"] if x.get("gone")}
    assert gone[11]["why"] == "jiazhu_left_solo"


def test_a_outside_flag_range_or_still_present_not_dropped():
    from guji_manager.uid.match import Cell
    from guji_manager.uid.source import parse_left_solo
    prev = {"b:5:3:9a": 11, "b:5:3:30a": 13, "b:5:3:10a": 14}
    new = [Cell("b:5:3:10a", (120, 0, 170, 50), "")]          # 10a 新页仍有 a（旗段内但真 a）；9a 假；30a 旗外
    d = _enter(prev, new, {3: parse_left_solo(["jiazhu_left_solo:9-18"])})
    assert d["map"]["b:5:3:10a"] == 14                        # 真 a 照旧继承
    why = {x["u"]: x.get("why") for x in d["lineage"] if x.get("gone")}
    assert why.get(11) == "jiazhu_left_solo"
    assert why.get(13) is None                                # 旗段外丢的 a：不写 why，照旧拦
