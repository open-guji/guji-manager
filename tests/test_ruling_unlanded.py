import datetime as dt

from guji_manager.ops.ruling_unlanded import compare, latest, recent_ids, records


def _d(i, u, value, *, ts="2026-12-27T00:00:00Z", kind="confirm", source="console", level="human", confirmed=1, book="1"):
    return {"id": i, "book": book, "u": u, "kind": kind, "value": value, "level": level, "source": source, "batch": "b", "ts": ts, "confirmed": confirmed}


CHAR = {"pages": [{"page": 1, "columns": [{"cells": [{"u": 1, "c": "□"}, {"u": 2, "c": "内"}, {"u": 3, "c": "他"}, {"u": 4, "c": "好"}]}]}],
        "u_retired": [{"u": 5, "into": 4}, {"u": 6, "gone": True}]}


def test_latest_decision_wins_and_unconfirmed_ignored():
    picks = latest([_d("w_1", 1, "甲", ts="2026-12-26T00:00:00Z"), _d("w_2", 1, "乙"), _d("w_3", 1, "丙", ts="2026-12-28T00:00:00Z", confirmed=0)])
    assert picks[("1", 1)]["value"] == "乙"


def test_compare_kinds_and_exemptions():
    picks = latest([_d("w_1", 1, "蓨"), _d("w_2", 2, "內"), _d("w_3", 3, "她"), _d("w_5", 5, "好"), _d("w_6", 6, "字"),
                    _d("w_7", 4, "", kind="seg_defect")])
    rows = compare(picks, {"1": CHAR}, {"內": "内"}, set())
    assert [(r["u"], r["kind"]) for r in rows] == [(1, "blank"), (3, "differs"), (6, "gone")]      # 内／內 按码位归一不算；5 并进 4 字同不算
    assert compare(picks, {"1": CHAR}, {"內": "内"}, {("1", 1), ("1", 3), ("1", 6)}) == []                              # 人核过的不再计
    assert compare(picks, {"1": None}, {}, set()) == []                                            # 没出过书文不查
    recs = records("ws", rows, "t", "dev")
    assert [(r["tag"].rsplit(".", 1)[1], r["value"]) for r in recs] == [
        ("UNLANDED_CELLS", 3), ("UNLANDED_BLANK_CELLS", 1), ("UNLANDED_DIFFERS_CELLS", 1), ("UNLANDED_GONE_CELLS", 1), ("DEFERRED_CELLS", 0)]


def test_deferred_counted_apart_and_not_auto_landed():
    now = dt.datetime(2026, 12, 29, 12, 0, tzinfo=dt.timezone.utc)
    picks = latest([_d("w_1", 1, "蓨"), _d("w_3", 3, "她")])
    rows = compare(picks, {"1": CHAR}, {}, set(), {("1", "1"): "等字组"})
    assert [(r["u"], r["deferred"]) for r in rows] == [(1, "等字组"), (3, "")]
    assert recent_ids(rows, now) == ["w_3"]
    recs = {r["tag"].rsplit(".", 1)[1]: r for r in records("ws", rows, "t", "dev")}
    assert recs["UNLANDED_CELLS"]["value"] == 1 and recs["DEFERRED_CELLS"]["detail"]["by_reason"] == {"等字组": 1}
    assert [r["deferred"] for r in compare(picks, {"1": CHAR}, {}, set(), {("*", "*"): "停收"})] == ["停收", "停收"]


def test_recent_ids_only_old_enough_owner_non_web():
    now = dt.datetime(2026, 12, 29, 12, 0, tzinfo=dt.timezone.utc)
    picks = latest([_d("w_ok", 1, "蓨"), _d("w_web", 3, "她", source="web_vote"), _d("w_new", 2, "外", ts="2026-12-29T11:30:00Z"),
                    _d("w_gone", 6, "字"), _d("evt_reader", 4, "坏", level="reader")])
    rows = compare(picks, {"1": CHAR}, {}, set())
    assert recent_ids(rows, now) == ["w_ok"]
