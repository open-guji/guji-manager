"""progress_sync：看板自动对账的「找落后」纯函数，和占位轮次被汇总后升成 main。"""
from guji_manager import progress_sync as PS


def v(vol, rev, main=None, pack=None, book="bk", ws=None, n=None, at=None):
    """rev 参数留作旧测试的位置参数，现只当「看板上的待审数」用：n 缺省 0、at 缺省 T0。"""
    ex = {}
    if main:
        ex["a31.main"] = {"label": main}
    if pack:
        ex["cv.pack"] = {"label": pack}
    return {"book": book, "vol": vol, "ws": ws, "pending_review": 0 if n is None else n, "pending_at": at or T0,
            "extra": ex}


T0 = "2026-11-27T08:00:00Z"


def live(n=0, at=T0):
    return {"open": n, "at": at}


def test_find_stale_lists_packs_rounds():
    vols = [
        v("020", "020-r8", "cv0.6.17-c25-g19-r7", "cv0.6.17-c25-g19-r7"),      # 全齐
        v("021", "021-r8", "cv0.6.17-c25-g19-r7", "cv0.6.4-c25-g19-r5"),        # 包口径落后
        v("022", "022-r8", None, None),                                          # 没标过 main，不查包口径
    ]
    lists = {("bk", "20"): live(), ("bk", "21"): live(3, "2026-11-27T09:00:00Z"), ("bk", "22"): live()}
    st = PS.find_stale(vols, lists, {})
    assert [x["vol"] for x in st["lists"]] == ["021"] and st["lists"][0]["open"] == 3
    assert [x["vol"] for x in st["packs"]] == ["021"]
    assert st["packs"][0]["ws"] == "bk"
    # r7 这一轮：两册标了 main，一册包口径没跟上 → 要补轮次，但还没到齐
    assert st["rounds"] == [{"book": "bk", "key": "r7", "vols": 2, "packs_ready": False}]


def test_find_stale_round_done_or_placeholder():
    vols = [v("020", "020-r8", "cv0.6.17-c25-g19-r7", "cv0.6.17-c25-g19-r7")]
    lists = {("bk", "20"): live()}
    assert PS.find_stale(vols, lists, {("bk", "r7"): {"rate": 0.002, "verdict": "main"}})["rounds"] == []
    # 占位（没有人审率）和「待统计」都算没收
    for have in ({"rate": None, "verdict": "pending"}, {"rate": 0.002, "verdict": "pending"}):
        st = PS.find_stale(vols, lists, {("bk", "r7"): have})
        assert st["rounds"] == [{"book": "bk", "key": "r7", "vols": 1, "packs_ready": True}]
    assert PS.find_stale(vols, lists, {})["lists"] == [] and PS.find_stale(vols, lists, {})["packs"] == []


def test_cv_name():
    dian = [("01", ["vol01"]), ("44", ["vol44"]), ("86", ["vol86"])]       # 殿本 11-30 改名 01–99，旧名在 aliases
    assert PS._cv_name("044", dian) == "44" and PS._cv_name("86", dian) == "86" and PS._cv_name("vol86", dian) == "86"
    assert PS._cv_name("1", dian) == "01"
    assert PS._cv_name("005", [("005", [])]) == "005" and PS._cv_name("01", None) == "01"   # 查不到册表：册号本身


def test_vol_filter():
    vols = [{"book": "b", "vol": v, "ws": "w", "pending_review": 0, "pending_at": None, "extra": {}} for v in ("028", "28", "86", "96", "05")]

    class C:
        def execute(self, sql, *a):
            class R:
                def fetchall(_):
                    if "progress.volume" in sql:
                        return [tuple(v.values()) for v in vols]
                    return []
            return R()
    got = PS.load(C(), ["b"], ["86", "096"])[0]
    assert [v["vol"] for v in got] == ["86", "96"]
    assert [v["vol"] for v in PS.load(C(), ["b"], ["28"])[0]] == ["028", "28"]
    assert len(PS.load(C(), ["b"])[0]) == 5


def test_vol_needs_book():
    import pytest
    with pytest.raises(SystemExit):
        PS.main(["--vol", "86"])


def test_pending_from_items_not_rev():
    """2.7：看板待审数＝条目现算 open 数＋最后变更时间；册号 01／001 同一册。"""
    assert PS.vol_key("001") == PS.vol_key("01") == "1" and PS.vol_key("vol3") == "vol3"
    vols = [v("01", None, n=5), v("02", None, n=2), v("03", None, n=0, at="2026-11-26T00:00:00Z"), v("04", None)]
    lists = {("bk", "1"): live(5), ("bk", "2"): live(0), ("bk", "3"): live(0)}       # 04 没有条目：不动
    lists[("bk", "4")] = live(0)
    st = PS.find_stale(vols, lists, {})["lists"]
    assert [(x["vol"], x["open"]) for x in st] == [("02", 0), ("03", 0)]
    assert PS.find_stale([v("09", None)], {}, {})["lists"] == []


def test_fix_lists_writes_open_count(monkeypatch):
    import contextlib
    calls = []

    class C:
        def execute(self, sql, args=()):
            calls.append((sql, args))

    import guji_manager._cv as cvmod
    monkeypatch.setattr(cvmod, "connect", lambda: contextlib.nullcontext(C()), raising=False)
    res = PS.fix_lists([{"book": "bk", "vol": "02", "open": 0, "at": T0}])
    assert res == {"bk/02": "ok"}
    import json
    sql, args = calls[0]
    assert "progress.put_volume" in sql and json.loads(args[2]) == {"pending_review": 0, "pending_at": T0}


def test_fix_rounds_waits_for_packs(monkeypatch):
    called = []
    import guji_manager.iterate.progress_rounds as pr
    monkeypatch.setattr(pr, "auto_round", lambda b, k: called.append((b, k)) or {"key": k})
    res = PS.fix_rounds([{"book": "bk", "key": "r7", "vols": 2, "packs_ready": False},
                         {"book": "bk", "key": "r6", "vols": 2, "packs_ready": True}])
    assert res["bk/r7"].startswith("wait") and res["bk/r6"] == "ok" and called == [("bk", "r6")]


def test_find_stale_ignores_vols_without_pack_rate():
    vols = [v("005", "005-r1", "v0119k", None)]     # 文本层册：没有包口径，不替它开
    st = PS.find_stale(vols, {("bk", "5"): live()}, {})
    assert st["packs"] == []


def test_find_stale_fill_top_columns():
    """12-21：★main 包有统计，看板顶层列 cells_total／human_judged／stage 空着就补；stage 已有（人定的 rough）不覆盖。"""
    ex = {"a31.main": {"label": "L"}, "cv.packs": {"L": {"cells": 1000, "review": 3, "judged": 40}}}
    vols = [{"book": "bk", "vol": "01", "ws": None, "pending_review": 0, "pending_at": T0, "extra": ex,
             "cells_total": None, "human_judged": None, "stage": None, "frozen_version": None},
            {"book": "bk", "vol": "02", "ws": None, "pending_review": 0, "pending_at": T0, "extra": ex,
             "cells_total": 1000, "human_judged": 40, "stage": "rough", "frozen_version": None},
            {"book": "bk", "vol": "03", "ws": None, "pending_review": 0, "pending_at": T0, "extra": ex,
             "cells_total": 900, "human_judged": 40, "stage": "fine", "frozen_version": "1.0.0"}]
    st = PS.find_stale(vols, {}, {})
    by = {x["vol"]: x["fields"] for x in st["fill"]}
    assert by["01"] == {"cells_total": 1000, "human_judged": 40, "stage": "pipeline"}
    assert "02" not in by
    assert by["03"] == {"cells_total": 1000}


def test_board_fields_released_and_no_judged():
    from guji_manager.pack_stats import board_fields, mixed_decide
    ex = {"cv.packs": {"L": {"cells": 50, "review": 1}}}
    assert board_fields(ex, "L", {"frozen_version": "1.0.0"}) == {"cells_total": 50, "stage": "released"}   # 包没记 judged：不写
    assert board_fields(ex, "X") == {}
    assert mixed_decide({"steps": {"seed_admit": 232, "char_decide": 8}}) and not mixed_decide({"steps": {"seed_admit": 232}})


def test_pending_alerts_thresholds():
    from guji_manager.progress_sync import pending_alerts
    rows = [{"book": "b", "vol": "01", "board": 1000, "open": 800, "board_at": "t"},     # 差 200、20% → 报
            {"book": "b", "vol": "02", "board": 1000, "open": 960, "board_at": "t"},     # 差 40 ≤ 50 → 不报
            {"book": "b", "vol": "03", "board": 5000, "open": 4800, "board_at": "t"},    # 差 200 但 4% → 不报
            {"book": "b", "vol": "04", "board": None, "open": 120, "board_at": None}]    # 差 120、100% → 报
    got = pending_alerts(rows)
    assert [(g["vol"], g["diff"]) for g in got] == [("01", 200), ("04", 120)]
