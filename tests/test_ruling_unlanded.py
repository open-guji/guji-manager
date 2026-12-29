import datetime as dt

from guji_manager.ops.ruling_unlanded import compare, latest, origin_problem, recent_ids, records, unsettled_pages


def _own(rows):
    return [{**r, "origin": "", "channel": "console"} for r in rows]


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
    assert recent_ids(_own(rows), now) == ["w_3"]
    recs = {r["tag"].rsplit(".", 1)[1]: r for r in records("ws", rows, "t", "dev")}
    assert recs["UNLANDED_CELLS"]["value"] == 1 and recs["DEFERRED_CELLS"]["detail"]["by_reason"] == {"等字组": 1}
    assert [r["deferred"] for r in compare(picks, {"1": CHAR}, {}, set(), {("*", "*"): "停收"})] == ["停收", "停收"]


def test_recent_ids_only_old_enough_owner_non_web():
    now = dt.datetime(2026, 12, 29, 12, 0, tzinfo=dt.timezone.utc)
    picks = latest([_d("w_ok", 1, "蓨"), _d("w_web", 3, "她", source="web_vote"), _d("w_new", 2, "外", ts="2026-12-29T11:30:00Z"),
                    _d("w_gone", 6, "字"), _d("evt_reader", 4, "坏", level="reader")])
    rows = compare(picks, {"1": CHAR}, {}, set())
    assert recent_ids(rows, now) == []                                        # 没核过出处的一条都不补
    rows = [{**r, "origin": "", "channel": "web_vote" if r["source"] == "web_vote" else "console"} for r in rows]
    assert recent_ids(rows, now) == ["w_ok"]


def test_mixed_group_reading_is_what_the_text_takes():
    char = {"pages": [{"columns": [{"cells": [{"u": 1, "c": "已"}, {"u": 2, "c": "巳"}]}]}]}
    picks = latest([{**_d("w_1", 1, "巳"), "reading": "已"}, {**_d("w_2", 2, "巳"), "reading": "已"}])
    assert [(r["u"], r["want"]) for r in compare(picks, {"1": char}, {}, set())] == [(2, "已")]


def test_origin_only_owner_clicks():
    def row(channel="console", actor="user", by="sheldon-B", source="console", extra=None):
        ev = {"actor": actor, "p": ({"channel": channel} if channel else {})}
        return {"id": "evt_x_000001", "level": "human", "u": 1, "book": "01", "value": "好", "source": source, "note": "", "submitted_by": by,
                "extra": {"_ev": ev, **(extra or {})}}
    assert origin_problem("ws", row()) == ""
    assert origin_problem("ws", row(channel="cell_file"))                      # 脚本批量点名
    assert origin_problem("ws", row(channel="chat"))
    assert origin_problem("ws", row(channel="manual", actor=None, by="SJ"))    # 书线代记
    assert origin_problem("ws", row(channel=""))                               # 老格式没记通道
    assert origin_problem("ws", row(by="user-authorized/AGY", source="user_authorized_promote"))   # 代写的自称授权
    assert origin_problem("ws", row(channel="web_vote", by="member:someone"))  # 别的会员的网站票


def test_unsettled_pages_and_unverified_are_not_auto_landed(tmp_path):
    now = dt.datetime(2026, 12, 29, 12, 0, tzinfo=dt.timezone.utc)
    char = {"pages": [{"page": 161, "columns": [{"cells": [{"u": 1, "c": "甲"}]}]}, {"page": 162, "columns": [{"cells": [{"u": 2, "c": "甲"}]}]}]}
    rows = _own(compare(latest([_d("w_1", 1, "乙"), _d("w_2", 2, "乙")]), {"1": char}, {}, set()))
    assert [r["page"] for r in rows] == [161, 162]
    table = tmp_path / "p.tsv"
    table.write_text("# 表头\nws\t1\t161\t麻点页\n", encoding="utf-8")
    assert recent_ids(rows, now, skip_pages=unsettled_pages("ws", table)) == ["w_2"]
    assert recent_ids([{**r, "origin": "通道「cell_file」不是亲手点选"} for r in rows], now) == []
