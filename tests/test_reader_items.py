"""读者改字意见 → 待审条目（review/reader_items.py）。"""
from guji_manager.opinions.schema import Opinion, make_id
from guji_manager.review import pending_items as P
from guji_manager.review import reader_items as R


def _op(n, c, u, voter, cell="1:1:1", note=None, cat="wrong"):
    return Opinion(id=make_id("charfix", f"k{n}"), book="96mid1ogzk", vol="001", channel="charfix", raw_id=f"cf:{n}",
                   ts="2026-12-10T00:00:00Z", voter=voter, target={"start": cell, "end": cell, "text_version": "1.0", "check": "題"},
                   category=cat, proposal={"text": c}, note=note, extra={"u": u})


def _store(tmp_path):
    return P.ItemStore.open(tmp_path, "96mid1ogzk", "001")


def test_open_new_item_and_idempotent(tmp_path):
    s = _store(tmp_path)
    ops = [_op(1, "提", 7, "a", note="据文渊阁本"), _op(2, "提", 7, "b"), _op(3, "是", 7, "c")]
    st = {o.id: "new" for o in ops}
    r = R.sync(s, ops, st)
    assert len(r["开"]) == 1
    it = next(iter(s.items.values()))
    assert it["src"] == "human:reader" and it["u"] == 7 and it["state"] == "open"
    assert it["doc"]["pending_reason"] == "reader_report"
    assert it["doc"]["reader"] == [{"c": "提", "n": 2, "note": "据文渊阁本"}, {"c": "是", "n": 1}]
    assert [x["c"] for x in it["doc"]["cands"]["list"]] == ["提", "是"]
    s.save()
    s2 = _store(tmp_path)
    r = R.sync(s2, ops, st)
    assert r == {"开": [], "并": [], "不变": 1, "跳过": []} and not s2.pending


def test_merge_into_machine_item_keeps_ranks(tmp_path):
    s = _store(tmp_path)
    P.reconcile(s, [{"cell": "1:1:1", "u": 7, "review": "pending", "pending_reason": "hard_pair",
                     "cands": {"v": "cands/1", "by": "x", "top": 3, "list": [{"c": "題", "src": {"ref": 1}}, {"c": "提", "src": {"a": 0.5}}]}}],
                src="rev:1")
    ops = [_op(1, "提", 7, "a"), _op(2, "堤", 7, "b")]
    r = R.sync(s, ops, {o.id: "to_user" for o in ops})
    assert len(r["并"]) == 1
    it = next(iter(s.items.values()))
    lst = it["doc"]["cands"]["list"]
    assert [x["c"] for x in lst] == ["題", "提", "堤"]
    assert lst[1]["src"] == {"a": 0.5, "reader": 1} and lst[2]["src"] == {"reader": 1}
    assert it["doc"]["pending_reason"] == "hard_pair" and it["op"] == "reader"


def test_skips_settled_withdrawn_and_decided(tmp_path):
    s = _store(tmp_path)
    P.reconcile(s, [{"cell": "1:1:1", "u": 7, "review": "human"}], src="r")          # 已落定
    s.add("1:1:2", {}, by="x", src="human:x", u=8)
    s.withdraw("1:1:2", by="x")
    ops = [_op(1, "提", 7, "a"), _op(2, "提", 8, "a", cell="1:1:2"), _op(3, "提", 9, "a", cell="1:1:3"), _op(4, "提", 10, "a", cat="missing")]
    st = {ops[0].id: "new", ops[1].id: "new", ops[2].id: "accepted", ops[3].id: "new"}
    r = R.sync(s, ops, st)
    assert r["开"] == [] and len(r["跳过"]) == 2


def test_dry_run_writes_nothing(tmp_path):
    s = _store(tmp_path)
    ops = [_op(1, "提", 7, "a")]
    r = R.sync(s, ops, {ops[0].id: "new"}, dry_run=True)
    assert len(r["开"]) == 1 and not s.pending and not s.items


def test_writeback_decides_by_settled_shape(tmp_path):
    from guji_manager.opinions.store import open_store
    pool = open_store("96mid1ogzk", root=tmp_path)
    a, b, c = _op(1, "提", 7, "a"), _op(2, "是", 7, "b"), _op(3, "提", 8, "c", cell="1:1:2")
    for o in (a, b, c):
        pool.add(o)
    other = _op(9, "提", 7, "z")                      # 别册（002）同 u 7 的意见：不能被本册（001）的落定带走（GM3 12-25，两册同 u）
    other.vol = "002"
    pool.add(other)
    n = R.writeback(pool, [{"u": 7, "event": "ev1", "shape": "提"}, {"u": 8, "event": "ev2", "shape": None}], vol="001")
    assert n == 3 and pool.statuses()[other.id] == "new"
    st = pool.statuses()
    assert st[a.id] == "accepted" and st[b.id] == "rejected" and st[c.id] == "discussing"
    assert R.writeback(pool, [{"u": 7, "event": "ev1", "shape": "提"}, {"u": 8, "event": "ev2", "shape": None}], vol="001") == 0     # 已定的、已记「再看」的不再记
