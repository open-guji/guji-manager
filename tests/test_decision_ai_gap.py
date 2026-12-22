from guji_manager.decision_ai_gap import classify


def _r(u, v, lvl="ai", ts="2026-12-01", **kw):
    return {"id": f"{lvl}{u}{ts}", "book": "1", "u": u, "value": v, "level": lvl, "ts": ts, "cell_key": f"1:1:1:{u}", **kw}


def test_classify():
    cells = {1: {"c": "甲"}, 2: {"c": "□", "lacuna": True}, 3: {"c": "丙"}, 4: {"c": "丁"}}
    ai = [_r(1, "甲"), _r(2, "乙"), _r(3, "乙"), _r(4, "丁", ts="2026-11-01"), _r(4, "戊", ts="2026-12-02"), _r(5, "己")]
    hum = [_r(4, "丁", "human")]
    out = classify(ai, hum, ["1"], lambda v, u: cells.get(u), lambda v: (lambda a, b: a == b))["1"]
    assert (out["ai_cells"], out["landed"], out["gap"], out["gap_blank"], out["gap_diff"], out["human_covered"], out["no_cell"]) == (5, 1, 2, 1, 1, 1, 1)
    assert out["why"] == {"blank_fill_ok": 1, "diff_other": 1} or out["why"] == {"blank_fill_ok": 1, "diff_older_ai": 1}


def test_ai_hold(monkeypatch):
    from guji_manager import ai_hold
    monkeypatch.setattr(ai_hold, "hold_rules", lambda: [("995ejelvk0", "R-qtw-jys-1215*", "测试"), ("995ejelvk0", "*near*", "测试")])
    held = ai_hold.held
    assert held("995ejelvk0", "R-qtw-jys-1215-x")
    assert held("995ejelvk0", "R-qtw-jys-1215-x", "human") is None
    assert held("995ejelvk0", "confirm-oldctx-1128") is None
    assert held("99k3i35yww", "R-qtw-jys-1215") is None
    assert ai_hold.held.__module__ and ai_hold.hold_rules() != []


def test_ai_hold_file_empty_now():
    from guji_manager import ai_hold
    assert ai_hold.hold_rules() == []        # 12-22 QTW 抽查报完，名单撤空


def test_reviewed_batches_file():
    from guji_manager import ai_hold
    r = ai_hold.reviewed_batches("995ejelvk0")
    assert r.get("R-qtw-jys-1215") == "QTW" and "R-qtw-near4-1216" in r
    assert ai_hold.is_reviewed("995ejelvk0", "R-qtw-yiyi-1216") and not ai_hold.is_reviewed("995ejelvk0", "M-qtw-yiyi-1215")
    assert not ai_hold.is_reviewed("99k3i35yww", "R-qtw-jys-1215")
    assert ai_hold.held_vols("988g25ri0x") == {} and ai_hold.held_vols("988g89tszv") == {}   # 12-22 暂缓册已清空
