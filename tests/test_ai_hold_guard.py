from guji_manager import waive as _waive
from guji_manager import ai_hold as H
from guji_manager import ai_hold_guard as G


def _t(n):
    return "\n".join(f"行{i}" for i in range(n))


def test_analyze_half_drop_restores_empty_stops_verified_skips():
    hist = [("aaaaaaa1", _t(8)), ("bbbbbbb2", _t(20))]                       # 20→8：掉一半以上
    r = G.analyze("AI不落格.tsv", _t(8), hist)
    assert not r["stop"] and len(r["restore"]) == 12 and "aaaaaaa1" in r["msgs"][0]      # 掉一半以上也只补回被删行、不停整轮
    assert G.analyze("AI不落格.tsv", "", hist)["stop"]                                    # 表读成空才整轮停
    hist = [("aaaaaaa1", _t(17)), ("bbbbbbb2", _t(20))]                      # 20→17：掉一成以上、不到一半
    r = G.analyze("AI不落格.tsv", _t(17), hist)
    assert not r["stop"] and r["restore"] == ["行17", "行18", "行19"]
    assert G.analyze("已复核批.tsv", _t(17), hist)["restore"] == []         # 「放」类表不补
    assert not G.analyze("AI不落格.tsv", _t(17), hist, {"aaaaaaa"})["restore"]  # 提交号（≥7 位）登了＝核过
    assert G.analyze("AI不落格.tsv", _t(19), [("c1", _t(19)), ("c2", _t(20))])["restore"] == []   # 不到一成：不管


def test_no_baseline_stops_not_passes():
    assert "无基线" in G.analyze("AI不落格.tsv", _t(5), None)["stop"]


def test_stop_lists_and_nolib_names_are_block_tables():
    for n in ("不进字形库批名.txt", "停落名单-页.tsv", "停落名单-u.tsv", "撤放行格.tsv"):
        assert n in G.BLOCKS


def test_guard_blocks_ai_landing_swap_and_selfreview(monkeypatch, tmp_path):
    """同一道闸：AI 级落字、换包取拦字表、自审都停；闸关掉（测试缺省）不影响。"""
    monkeypatch.delenv("GUJI_AI_OVERWRITE", raising=False)
    assert H.ai_overwrite_hold("□", "乙", "wenyi") is None                    # 测试缺省关
    _waive.test_on(monkeypatch, "GUJI_AI_HOLD_GUARD")
    monkeypatch.setattr(G, "_cache", {})
    monkeypatch.setattr(G, "_gh", lambda *a: None)                            # gh 取不到＝无基线
    assert "删行闸" in H.ai_overwrite_hold("□", "乙", "wenyi")
    try:
        H.block_new("W", "1")
        assert False
    except RuntimeError as e:
        assert "删行闸" in str(e)
    monkeypatch.setattr(G, "_cache", {})
    monkeypatch.setattr(H, "self_review_enabled", lambda ws: True)
    ok, why = H.self_reviewed("W", "1", 1, "乙")
    assert not ok and "删行闸" in why


def test_restore_rows_into_checkout_without_stopping_everything(monkeypatch, tmp_path):
    """掉一成以上：被删行补回本机副本照旧挡着，不停整轮（problem 返回 None）；不设期限（旧提交也补）；登记提交号才放。"""
    _waive.test_on(monkeypatch, "GUJI_AI_HOLD_GUARD")
    monkeypatch.setattr(G, "_cache", {})
    f = tmp_path / "AI不落格.tsv"
    f.write_text(_t(17), encoding="utf-8")
    hist = [("aaaaaaa1", _t(17)), ("bbbbbbb2", _t(20))]
    monkeypatch.setattr(G, "fetch_history", lambda name, n=6, **kw: hist if name == "AI不落格.tsv" else [("c1", "x"), ("c2", "x")])
    monkeypatch.setattr(G, "_gh", lambda *a: "")
    assert G.problem(tmp_path) is None
    assert {"行17", "行18", "行19"} <= set(f.read_text(encoding="utf-8").splitlines())
    f.write_text(_t(17), encoding="utf-8"); monkeypatch.setattr(G, "_cache", {})
    monkeypatch.setattr(G, "_gh", lambda *a: "aaaaaaa1 已核")                    # 登记了提交号
    assert G.problem(tmp_path) is None and "行18" not in f.read_text(encoding="utf-8")


def test_landed_only_event_is_unbacked_for_first_release_and_swap():
    """首发闸（blank_unbacked_ai）和换包（unbacked_ai）共用 is_unbacked_ai_char：landed_only 补记事件按没依据算；普通补了依据的照常放。"""
    import json
    from guji_manager.launch.v01 import is_unbacked_ai_char
    mk = lambda p: {"value": "户", "extra": json.dumps({"_ev": {"p": p}})}      # noqa: E731
    assert is_unbacked_ai_char(mk({"basis_class": "机器首选同字", "landed_only": True, "keep_only": True}), "户", 5, set())
    assert is_unbacked_ai_char(mk({"basis_class": "机器测量", "landed_only": True}), "户", 5, set())
    assert not is_unbacked_ai_char(mk({"basis_class": "机器首选同字"}), "户", 5, set())
    assert not is_unbacked_ai_char(mk({"basis_class": "机器首选同字", "landed_only": True}), "户", 5, {5})     # 有人裁的格不算


def test_deleted_then_restored_rows_are_not_a_deletion():
    # 20→8 的提交删了 12 行，但现在的名单里补回来了：比的是「现在」与「上一版」之差，不算删
    hist = [("aaaaaaa1", _t(8)), ("bbbbbbb2", _t(20))]
    r = G.analyze("AI不落格.tsv", _t(20), hist)
    assert not r["stop"] and r["restore"] == [] and r["msgs"] == []
    r = G.analyze("AI不落格.tsv", _t(8) + "\n行12", hist)       # 只补回一行：其余仍算删
    assert len(r["restore"]) == 11


def test_cumulative_small_deletions_are_caught():
    # 20→19→18→17：每次只少一行（不到一成），逐次检查放过；有登记点（最老那版核过）时累计少 3 行（15%）要拦
    hist = [("ccccccc3", _t(17)), ("bbbbbbb2", _t(18)), ("aaaaaaa1", _t(19)), ("9999999", _t(20))]
    r = G.analyze("AI不落格.tsv", _t(17), hist, {"9999999"})
    assert sorted(r["restore"]) == ["行17", "行18", "行19"]            # 登记点之后零容忍：每次少一行也补回（协调者 12-28）
    assert G.analyze("已复核批.tsv", _t(17), hist, {"9999999"})["restore"] == []                  # 「放」类表只报不补
    # 少了 1 行（5%）不拦
    assert G.analyze("AI不落格.tsv", _t(19), [("c3", _t(19)), ("c2", _t(20))])["restore"] == []


def test_cumulative_uses_last_verified_version_as_baseline():
    hist = [("ccccccc3", _t(17)), ("bbbbbbb2", _t(18)), ("aaaaaaa1", _t(19)), ("9999999", _t(20))]
    # 最老那次删行（aaaaaaa1，20→19）已核登记：基线取它之后的 19 行，之后少了 2 行（一成多）→ 只补这 2 行，已登记的行 19 不再算
    assert G.analyze("AI不落格.tsv", _t(17), hist, {"aaaaaaa"})["restore"] == ["行17", "行18"]
    # 基线是已核的 bbbbbbb2（18 行）：之后只少 1 行 → 不拦；之前少的都算登记过的
    assert G.analyze("AI不落格.tsv", _t(17), hist, {"bbbbbbb"})["restore"] == ["行17"]       # 登记点（18 行那版）之后少的 1 行也补回；之前少的都算登记过的
    # 别人改行内容冒充补回：行内容变了，原行仍算删
    cur = _t(17) + "\n行19x\n行18x\n行17x"
    r = G.analyze("AI不落格.tsv", cur, hist, {"9999999"})
    assert set(r["restore"]) == {"行17", "行18", "行19"}


def test_cumulative_no_double_report_with_per_commit_check():
    hist = [("aaaaaaa1", _t(8)), ("bbbbbbb2", _t(20))]
    r = G.analyze("AI不落格.tsv", _t(8), hist)
    assert len(r["restore"]) == 12 and len(r["msgs"]) == 1


def test_no_checkpoint_means_no_cumulative_but_warns():
    # 窗口里没有登记过的提交：不拿没核过的老版当基线（GM4 06:03Z：不进字形库批名.txt 每轮补回 14 行的事故），只做逐次检查，并记 no_checkpoint
    old = "\n".join(["前缀甲", "前缀乙"] + [f"批{i}" for i in range(18)])          # 老版：20 行，两行是前缀写法
    new = "\n".join(["整批名甲", "整批名乙"] + [f"批{i}" for i in range(18)])      # 后来合法改成整批名全等：每次只少 ≤1 行
    hist = [("ccccccc3", new), ("bbbbbbb2", "\n".join(["整批名甲", "前缀乙"] + [f"批{i}" for i in range(18)])), ("aaaaaaa1", old)]
    r = G.analyze("不进字形库批名.txt", new, hist)
    assert r["restore"] == [] and r.get("no_checkpoint") is True
    r = G.analyze("不进字形库批名.txt", new, hist, {"aaaaaaa"})                       # 登记了最老一版＝整表核过：基线取它，改写法的 2 行（10%）不到「超一成」
    assert set(r["restore"]) == {"前缀甲", "前缀乙"} and not r.get("no_checkpoint")        # 登记点之后改写法也算删了旧行：要补登记（零容忍，协调者 12-28）


def test_fetch_history_pulls_older_checkpoint(monkeypatch):
    shas = [f"{i:07d}" for i in range(12)]
    calls = []

    def fake(*a):
        if "commits?" in a[0]:
            import json
            return json.dumps([{"sha": s} for s in shas])
        calls.append(a[0])
        return "x"
    monkeypatch.setattr(G, "_gh", fake)
    h = G.fetch_history("AI不落格.tsv", verified={"0000009"})
    assert [s for s, _ in h] == shas[:6] + ["0000009"]
    assert len(calls) == 7
    h2 = G.fetch_history("AI不落格.tsv")                                                  # 不给 verified：和以前一样只取 6 次
    assert len(h2) == 6
