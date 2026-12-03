"""bench 按册分报（metrics.by_vol）：按册比基线、按册判 regressed；没有 by_vol 照旧（CV0 12-03）。"""
from guji_manager.bench import autoguard as AG
from guji_manager.bench import baseline as BL


def _d(status="ok", by_vol=None, pv=0.93):
    m = {"col_exact": pv, "lost_cols": 0}
    if by_vol is not None:
        m["by_vol"] = by_vol
    return {"bench": "cut-2d", "book": "bk", "status": status, "primary": {"name": "col_exact", "value": pv},
            "metrics": m, "guards": [{"metric": "lost_cols", "dir": "max", "limit": 0, "value": 0, "status": "ok"}],
            "env": {"cv": "0.10.27"}}


def G(v, lim, st):
    return [{"metric": "lost_cols", "dir": "max", "limit": lim, "value": v, "status": st}]


def test_no_by_vol_unchanged():
    d = _d("regressed")
    assert BL.by_vol(d) == {} and BL.vol_regressed(d) is None and BL.effective_status(d) == "regressed"
    assert BL.classify(d)[0] == BL.REGRESSED
    c = BL.compare(d, {"primary_value": 0.93, "metrics": {}})
    assert c["by_vol"] == {} and c["value_changed"] is False


def test_vol_guards_decide_status():
    ok_both = {"1": {"col_exact": 0.93, "lost_cols": 4, "guards": G(4, 4, "ok")},
               "2": {"col_exact": 0.95, "lost_cols": 0, "guards": G(0, 0, "ok")}}
    d = _d("regressed", ok_both)                    # 总的 lost_cols 4 越了缺省 0，按册各自都过
    assert BL.vol_regressed(d) == [] and BL.effective_status(d) == "ok"
    cls, why = BL.classify(d)
    assert cls == BL.OK and "各册都过" in why
    bad2 = {"1": {"col_exact": 0.93, "lost_cols": 4, "guards": G(4, 4, "ok")},
            "2": {"col_exact": 0.95, "lost_cols": 1, "guards": G(1, 0, "regressed")}}
    d2 = _d("ok", bad2)
    assert BL.effective_status(d2) == "regressed"
    cls, why = BL.classify(d2)
    assert cls == BL.REGRESSED and "册 2 lost_cols=1" in why
    assert BL.effective_status(_d("failed", bad2)) == "failed"      # 不可信／跑崩不被按册盖掉


def test_compare_and_hold_by_vol():
    base = {"primary_value": 0.93, "score_rev": None, "gold_tree": None,
            "metrics": {"col_exact": 0.93, "lost_cols": 4,
                        "by_vol": {"1": {"col_exact": 0.94, "lost_cols": 4}, "2": {"col_exact": 0.90, "lost_cols": 0}}}}
    d = _d("ok", {"1": {"col_exact": 0.90, "lost_cols": 4, "guards": G(4, 4, "ok")},
                  "2": {"col_exact": 0.95, "lost_cols": 0, "guards": G(0, 0, "ok")}})
    c = BL.compare(d, base)
    assert c["by_vol"]["1"]["base"] == 0.94 and c["by_vol"]["1"]["worse"] == ["col_exact 0.94→0.9"]
    assert c["by_vol"]["2"]["worse"] == [] and c["value_changed"] is True
    c["gold_changed"] = False
    why = AG.hold_reason(d, base, c)
    assert why and "册 1 col_exact 0.94→0.9" in why
    # 基线没分册：各册 base None、不算变差
    c2 = BL.compare(d, {"primary_value": 0.93, "metrics": {"col_exact": 0.93}})
    assert c2["by_vol"]["1"]["base"] is None and c2["by_vol"]["1"]["worse"] == []


def test_other_total_guard_still_regressed():
    """按册门只管 lost_cols：各册都过、但总的 flip_worse 越线，照旧 regressed；有的册没 guards 也容。"""
    vols = {"1": {"col_exact": 0.93, "lost_cols": 4, "guards": G(4, 4, "ok")}, "2": {"col_exact": 0.95, "lost_cols": 0}}
    d = _d("regressed", vols)
    d["guards"] = [{"metric": "lost_cols", "dir": "max", "limit": 4, "value": 4, "status": "ok"},
                   {"metric": "flip_worse", "dir": "max", "limit": 0, "value": 2, "status": "regressed"}]
    assert BL.vol_regressed(d) == [] and BL.effective_status(d) == "regressed"
    d["guards"][1]["status"] = "ok"
    d["guards"][0]["status"] = "regressed"
    assert BL.effective_status(d) == "ok"
