"""换图页人裁出账（page_ledger）：合计对上才过；没跑迁移、有无去处的人裁就停。"""
from guji_manager.feedback import page_ledger as L


def _t(shas):
    return {"pages": [{"page": i + 1, "sha256": s, "ops": [{"crop": [0, 0, 10, 10 + i]}]} for i, s in enumerate(shas)]}


def _ev(i, page, u=None, level="human", book="01"):
    an = {"u": u} if u else {}
    return {"id": f"e{i}", "payload": {"level": level}, "target": {"book": book, "page": page, "key": f"{book}:{page}:2:3", "anchor": an}}


def test_changed_pages_by_sha():
    ch = L.changed_pages(_t(["a", "b", "c"]), _t(["a", "B", "c", "d"]))
    assert sorted(ch) == [2, 4] and ch[4]["kind"] == "新增" and ch[2]["kind"] == "换图"


def test_human_on_changed_only_human_changed_book():
    evs = [_ev(1, 2), _ev(2, 1), _ev(3, 2, level="ai"), _ev(4, 2, book="02")]
    assert [e["id"] for e in L.human_on_changed(evs, "01", {2: {}})] == ["e1"]


def test_account_balanced_and_stop():
    evs = [_ev(1, 2, u=5), _ev(2, 2), _ev(3, 3)]
    for e, k in zip(evs, ("01:2:2:3", "01:2:9:9", "01:3:2:3")):
        e["target"]["key"] = k
    led = L.account(evs, {"e1"}, {"01:2:9:9": "IoU 低于门槛", "01:3:2:3": "作废：原图删页"})
    assert (led["迁到"], led["回待审"], led["作废"], led["无去处"], led["ok"]) == (1, 1, 1, 0, True)
    assert led["key_only"] == 2
    led = L.account(evs, {"e1"}, {})
    assert led["无去处"] == 2 and not led["ok"]
    assert L.account(evs, None, None)["ok"] is False
    assert "停" in L.message("01", {2: {}, 3: {}}, led, True) and "还没跑迁移" in L.message("01", {2: {}}, led, False)


def test_merged_same_cell_counts_as_moved():
    a, b = _ev(1, 2), _ev(2, 2)            # 同格两条，迁移只迁最新一条 e2，e1 并进它
    led = L.account([a, b], {"e2"}, {})
    assert led["迁到"] == 2 and led["ok"]


def test_others_and_pins_listed():
    evs = [_ev(1, 2), _ev(2, 2, level="ai"), _ev(3, 5, level="ai")]
    assert L.others_on_changed(evs, "01", {2: {}}) == {"ai": 1}
    assert L.pins_on_changed([{"anchor": {"page": 2}}, {"anchor": {"page": 9}}, {}], {2: {}}) == 1


def test_cell_of_ignores_alt_view_rows():
    """alt-view（view 非空）行晚于主行入账，cell_of／current 仍按主切法（12-23 脉经 cell_now 写错 75 条的回归）。"""
    from guji_manager.uid.ledger import Ledger, make_line
    main = make_line("02", 27, "a", {"02:27:7:12": 6416, "02:27:7:8": 6412}, src="advance", ts="2026-01-01T00:00:00Z")
    alt = make_line("02", 27, "b", {"02:27:7:8": 6416}, src="alt-view", ts="2026-02-01T00:00:00Z")
    alt["view"] = "alt_cand"
    led = Ledger(book="02", path=None, lines=[main, alt])
    assert led.cell_of(6416) == "02:27:7:12"
    assert led.current()["02:27:7:8"] == 6412
