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


def test_ai_hold_files_parse():
    """暂缓名单文件只查格式能解析、规则形状对，不查内容多少（名单随复核增减，12-24 CV4：断言内容会拖红别的 PR）。"""
    from guji_manager import ai_hold
    rules = ai_hold.hold_rules()
    assert isinstance(rules, (list, tuple, set, frozenset, dict))
    for r in rules:
        assert len(r) >= 2 and all(isinstance(x, str) or x is None or isinstance(x, (int, tuple, list, set, frozenset)) for x in r)
    for ws in ("995ejelvk0", "96mid1ogzk", "988g89tszv"):
        assert isinstance(ai_hold.reviewed_batches(ws), dict)
        assert isinstance(ai_hold.held_vols(ws), dict)


def test_reviewed_batches_file():
    from guji_manager import ai_hold
    r = ai_hold.reviewed_batches("995ejelvk0")
    assert r.get("R-qtw-jys-1215") == "QTW" and "R-qtw-near4-1216" in r
    assert ai_hold.is_reviewed("995ejelvk0", "R-qtw-yiyi-1216") and not ai_hold.is_reviewed("995ejelvk0", "M-qtw-yiyi-1215")
    assert not ai_hold.is_reviewed("99k3i35yww", "R-qtw-jys-1215")
    assert ai_hold.held_vols("988g25ri0x") == {} and ai_hold.held_vols("988g89tszv") == {}   # 12-22 暂缓册已清空


def test_classify_nochar_held():
    """最新人裁是无字（figure）：AI 的字不盖，不算漏写；人裁字在 figure 之后才算有字人裁；AI 比 figure 新也一样挡。"""
    cells = {1: {"c": "偩"}, 2: {"c": "甲"}, 3: {"c": "□", "lacuna": True}}
    ai = [_r(1, "傊", ts="2026-12-02"), _r(2, "乙"), _r(3, "丙")]
    nochar = [_r(1, "", "human", ts="2026-11-30", kind="figure"), _r(3, "", "human", ts="2026-11-30", kind="unrec")]
    hum = [_r(3, "丙", "human", ts="2026-12-03")]          # 3 号 figure 之后用户自己点了字：照常算人裁盖
    out = classify(ai, hum, ["1"], lambda v, u: cells.get(u), lambda v: (lambda a, b: a == b), nochar=nochar)["1"]
    assert out["nochar_held"] == 1 and out["nochar_cells"][0]["u"] == 1
    assert out["human_covered"] == 1 and out["gap"] == 1


def test_reviewed_batches_need_consent_columns(tmp_path, monkeypatch):
    """已复核批.tsv 第 6、7 列（书线同意人、依据位置）空着或缺列不生效；旧行标「旧例」照常生效。"""
    from guji_manager import ai_hold
    f = tmp_path / "已复核批.tsv"
    f.write_text("w1\tA\tGM3\t2026-12-24\t备注\t旧例\t旧例\n"
                 "w1\tB\tGM3\t2026-12-24\t备注\n"
                 "w1\tC\tGM3\t2026-12-24\t备注\tZM\t\n"
                 "w1\tD\tGM3\t2026-12-24\t备注\tZM\tai-team 某文件\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_REV", f)
    assert set(ai_hold.reviewed_batches("w1")) == {"A", "D"}
