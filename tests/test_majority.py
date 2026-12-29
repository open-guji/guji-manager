from types import SimpleNamespace as NS

from guji_manager.feedback import majority as M


def T(*cs):
    return [{"char": c, "conf": "high"} for c in cs]


def row(cell="28:5:7:6", u=1, trials=None, group="jys"):
    return {"book": "28", "cell": cell, "u": u, "group": group, "trials": trials if trials is not None else T("己", "己", "己")}


def test_decide_thresholds():
    assert M.decide(T("己", "己", "已"))[0] is None                   # 2:1 退待审（12-23，用户 12-22 12:33 口径）
    assert M.decide(T("己", "己", "己"))[0] == "己"
    ch, v, why = M.decide(T("己", "已"))
    assert ch is None and "不足 3" in why
    ch, v, why = M.decide(T("己", "已", "巳"))
    assert ch is None and "并列" in why
    ch, v, why = M.decide(T("己", "己", "已", "巳"))       # 2/4 不到 2/3
    assert ch is None and "分歧" in why
    assert M.decide(T("己", "己", ""))[0] is None            # 空票占总数：2/3 不够（须全部一致）
    assert M.decide(T("己", "", ""))[0] is None              # 1/3 不够


def test_exact_codepoints_not_folded():
    ch, v, why = M.decide(T("己", "已", "已"))
    assert ch is None and v == {"己": 1, "已": 2}          # 逐码位不折叠；2:1 退待审
    ch, v, why = M.decide(T("寄", "寄", "寄"))
    assert ch == "寄"


def test_plan_skips_human_and_ai_pin_and_other_groups():
    human = NS(payload={"level": "human", "v": "confirm"}, kind="confirm", actor="user", batch="H-x")
    ai = NS(payload={"level": "ai", "v": "confirm"}, kind="confirm", actor="model", batch="zm-ai")
    rows = [row("28:1:1:1", 1), row("28:1:1:2", 2), row("28:1:1:3", 3), row("28:1:1:4", 4, group="zzz"),
            row("28:1:1:5", 5, trials=T("己", "已")), row("28:1:1:6", 6, trials=T("日", "日", "日")), row("28:1:1:7", 7),
            row("28:1:1:7", 7)]
    ok, sk = M.plan(rows, {"28:1:1:2": human, "28:1:1:3": ai})
    assert [r["u"] for r, _, _ in ok] == [1, 7]
    why = {r["u"]: w for r, w in sk}
    assert "人裁" in why[2] and "AI 钉" in why[3] and "不在多数票授权组" in why[4] and "不足" in why[5]
    assert "不在 jys 组" in why[6]


def test_build_event_shape():
    r = row(u=9)
    ev = M.build_event(r, "己", {"己": 2, "已": 1}, batch="M-t", seq=1, source_rev=4, ts="2026-12-04T00:00:00Z")
    p = ev.payload
    assert ev.kind == "confirm" and ev.target.step == "char_decide" and ev.target.unit == "cell"
    assert ev.target.anchor == {"u": 9, "v": 1, "source_rev": 4}
    assert p["v"] == "confirm" and p["shape"] == "己" and p["level"] == "ai" and p["channel"] == "llm"
    assert p["release"] == "majority" and p["admit_ok"] is False and p["low_conf"] is True
    assert p["group"] == "jys" and p["votes"] == {"己": 2, "已": 1} and "source" not in p
    from guji_manager.feedback.levels import event_level
    assert event_level(ev) == "ai"


def test_release_gate_majority_tier():
    """M 档并入 release_gate（v3 10.2）：不看把握高低；授权组、≥3 票、≥2/3 独占第一、搭配不矛盾才入档。"""
    from guji_manager import collect as C
    g = lambda ch, **k: C.release_gate(ch, "", "", {"release": "majority", "group": "jys", **k}, {}, None, {}, {})  # noqa: E731
    assert "分歧" in g("己", votes={"己": 2, "已": 1})
    assert "不足" in g("己", votes={"己": 2})                       # 2 次
    assert "分歧" in g("己", votes={"己": 2, "已": 1, "巳": 1})        # 2/4
    assert "独占" in g("己", votes={"己": 2, "已": 2})
    assert "授权" in C.release_gate("日", "", "", {"release": "majority", "group": "zzz", "votes": {"日": 3}}, {}, None, {}, {})
    assert "不在组" in g("日", votes={"日": 3})
    assert g("己", votes={"己": 3}, n_trials=3) is None
    assert "搭配矛盾" in g("己", votes={"己": 3}, ctx={"left": "辛卯癸", "right": ""})
    assert g("巳", votes={"巳": 3}, ctx={"left": "辛卯癸", "right": ""}) is None


def test_plan_applies_collocation_when_ctx_given():
    from guji_manager.feedback import majority as M
    tr = [{"char": "己", "conf": "high"}] * 3
    rows = [{"book": "28", "cell": "28:1:1:1", "u": 1, "group": "jys", "trials": tr, "ctx": {"left": "前文前文癸", "right": "后文后文"}},
            {"book": "28", "cell": "28:1:1:2", "u": 2, "group": "jys", "trials": tr, "ctx": {"left": "前文前文自", "right": "后文后文"}},
            {"book": "28", "cell": "28:1:1:3", "u": 3, "group": "jys", "trials": tr}]
    ok, skipped = M.plan(rows, {})
    assert [r["u"] for r, _, _ in ok] == [2, 3] and "搭配矛盾" in skipped[0][1]


def test_plan_holds_existing_vision_reading_and_carve_pair(monkeypatch):
    """关掉「按文意改正」（wenyi.correct_carve）时的旧口径：看图读法相反、刻形字对都不放。"""
    from guji_manager.feedback import majority as M
    from guji_manager import book_policy as BP
    monkeypatch.setitem(BP.DEFAULTS, "wenyi.correct_carve", False)
    tr = [{"char": "己", "conf": "high"}] * 3
    base = {"book": "28", "group": "jys", "trials": tr, "cand": "己已", "machine": "已", "ref": "己"}
    rows = [{**base, "cell": "28:1:1:1", "u": 1}, {**base, "cell": "28:1:1:2", "u": 2}, {**base, "cell": "28:1:1:3", "u": 3}]
    reads = {"28:1:1:1": {"已"}, "28:1:1:2": {"己"}}                       # 1 号格已有看图读已，与文意己相反；2 号一致
    ok, sk = M.plan(rows, {}, vision_reads=reads, carve_of=lambda v: {})
    assert [r["u"] for r, _, _ in ok] == [2, 3] and "已有看图读法「已」" in sk[0][1]
    ok, sk = M.plan(rows, {}, vision_reads={}, carve_of=lambda v: {"己": {"已"}, "已": {"己"}})
    assert ok == [] and all("刻形" in w for _, w in sk)                    # 己已按刻形记：三格都不放


def test_plan_corrects_by_meaning_and_records_carved():
    """用户 12-29：异义字对按文意改正、原刻字记校记（缺省开）。"""
    from guji_manager.feedback import majority as M
    tr = [{"char": "己", "conf": "high"}] * 3
    base = {"book": "28", "group": "jys", "trials": tr, "cand": "己已", "machine": "已", "ref": "己"}
    rows = [{**base, "cell": "28:1:1:1", "u": 1}, {**base, "cell": "28:1:1:2", "u": 2}]
    ok, sk = M.plan(rows, {}, vision_reads={"28:1:1:1": {"已"}, "28:1:1:2": {"已", "巳"}}, carve_of=lambda v: {})
    assert [r["u"] for r, _, _ in ok] == [1] and ok[0][0]["carved"] == "已" and ok[0][0]["carved_src"] == "看图读法"
    assert "已有看图读法" in sk[0][1]                                          # 两种看图读法：不知原刻是哪个，照拦
    ok, sk = M.plan(rows[:1], {}, vision_reads={}, carve_of=lambda v: {"己": {"已"}, "已": {"己"}})
    assert len(ok) == 1 and ok[0][0]["carved"] == "已" and ok[0][0]["carved_src"] == "机器首选"
    e = M.build_event(ok[0][0], "己", ok[0][2], batch="b", seq=0, source_rev="r")
    assert e.payload.get("carved") == "已" and e.payload.get("carved_src") == "机器首选"


def test_plan_carve_degrades_when_row_lacks_candidates():
    from guji_manager.feedback import majority as M
    row = {"book": "28", "cell": "28:1:1:1", "u": 1, "group": "jys", "trials": [{"char": "己", "conf": "high"}] * 3}
    ok, sk = M.plan([row], {}, vision_reads={}, carve_of=lambda v: {"己": {"已"}})
    assert ok == [] and "缺 cand" in sk[0][1]                                 # 核不了就不放
    ok, _ = M.plan([row], {}, vision_reads={}, carve_of=lambda v: {})        # 该字没有刻形伙伴：无需核
    assert len(ok) == 1


def test_carve_config_problems(tmp_path, monkeypatch):
    from guji_manager.feedback import majority as M
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path))
    monkeypatch.delenv("GUJI_CARVE_PAIRS", raising=False)
    monkeypatch.setattr("guji_manager.book_pairs.config_dir", lambda: None)
    assert M.carve_config_problems(["28"]) and "找不到书层配置" in M.carve_config_problems(["28"])[0]
    monkeypatch.setenv("GUJI_CARVE_PAIRS", str(tmp_path / "x.tsv"))
    assert M.carve_config_problems(["28"]) == []                            # 环境变量给了刻形表就认
    monkeypatch.delenv("GUJI_CARVE_PAIRS")
    assert M.carve_config_problems(["28"], "史記") == []                     # 书名 TSV（tools/dianjiao/carve_pairs/史記.tsv）也认


def test_release_gate_majority_tier_vision_and_carve():
    from guji_manager.collect import release_gate
    base = {"release": "majority", "group": "jys", "votes": {"己": 3}, "n_trials": 3}
    assert release_gate("己", "", "", base, {}, carve={}) is None
    assert "看图读" in release_gate("己", "", "", {**base, "vis": {"c": "已", "reads": [{"c": "已"}]}}, {}, carve={})   # 已有看图读法相反
    assert release_gate("己", "", "", {**base, "vis_c": "己"}, {}, carve={}) is None                                    # 看图读法一致不拦
    why = release_gate("己", "已", "己", base, {}, carve={"己": {"已"}, "已": {"己"}})
    assert why and "刻形" in why                                                                                          # 刻形字对
    assert "刻形" in release_gate("己", "", "", {**base, "cand": "己已"}, {}, carve={"己": {"已"}})                       # 另一候选来自 cand


def test_carve_empty_notes(monkeypatch):
    from guji_manager.feedback import majority as M
    class BL:  # 书层配置在、刻形表空
        found = True; errors = []; carve = {}
    monkeypatch.delenv("GUJI_CARVE_PAIRS", raising=False)
    monkeypatch.setattr("guji_manager.book_pairs.load", lambda **k: BL())
    monkeypatch.setattr("guji_manager.collect.carve_pairs_env", lambda **k: {})
    assert "刻形字对表是空的" in M.carve_empty_notes(["28"])[0]
    monkeypatch.setattr("guji_manager.collect.carve_pairs_env", lambda **k: {"己": {"已"}})
    assert M.carve_empty_notes(["28"]) == []


def test_registry_variant_pairs_has_hu_family():
    from guji_manager.feedback import majority as M
    v = M.registry_variant_pairs()
    assert frozenset("户戸") in v and frozenset("戶户") in v and frozenset("戶戸") in v
    assert frozenset("尸户") not in v                           # 尸户 是异义对，不是异体


def test_hold_reason_variant_form_differs_needs_image():
    from guji_manager.feedback import majority as M
    v = M.registry_variant_pairs()
    nocarve = lambda vol: {}
    # KX 04:50:2:6a 型：库首位／机器首选＝戸，文意在 尸户 对里选了 户 → 不放
    w = M.hold_reason("04:50:2:6a", "04", "户", {"戸", "尸"}, {}, nocarve, v)
    assert w and "互为异体" in w and "戸" in w
    # 户 vs 戶 同理
    assert "互为异体" in M.hold_reason("04:1:1:1", "04", "户", {"戶", "尸"}, {}, nocarve, v)
    # 放行字与库首位同一字形 → 放；异义对 尸户 本身不拦
    assert M.hold_reason("04:1:1:2", "04", "户", {"户", "尸"}, {}, nocarve, v) is None
    assert M.hold_reason("04:1:1:3", "04", "尸", {"户"}, {}, nocarve, v) is None


def test_release_gate_majority_tier_variant_form(monkeypatch):
    from guji_manager.collect import release_gate
    base = {"release": "majority", "group": "jys", "votes": {"己": 3}, "n_trials": 3}
    monkeypatch.setattr("guji_manager.feedback.majority.registry_variant_pairs", lambda *a, **k: frozenset({frozenset("己已")}))
    assert "互为异体" in release_gate("己", "已", "", base, {}, carve={})       # 多数字与机器首选互为异体而字形不同 → 不放
    assert release_gate("己", "己", "", base, {}, carve={}) is None              # 同一字形才放


def test_variant_pairs_cover_ao_shen_and_event_carries_machine_ref():
    from guji_manager.feedback import majority as M
    v = M.registry_variant_pairs()
    for pair in ("奥奧", "慎愼", "户戸", "户戶"):
        assert frozenset(pair) in v, pair
    nocarve = lambda vol: {}
    for ch, oth in (("奥", {"奧"}), ("慎", {"愼"})):                     # 三国志 07 册慎愼、奥奧：互为异体形不同，须看图
        assert "互为异体" in M.hold_reason("07:1:1:1", "07", ch, oth, {}, nocarve, v)
    ev = M.build_event({"book": "04", "cell": "04:1:1:1", "u": 1, "group": "jys", "machine": "戸", "ref": "尸", "cand": "户尸"}, "户", {"户": 3},
                       batch="B", seq=1, source_rev=None, release=True)
    assert ev.payload["machine"] == "戸" and ev.payload["ref"] == "尸" and ev.payload["cand"] == "户尸"


def test_plan_write_string_guard_candidates_and_big_group():
    from guji_manager.feedback import majority as M
    tr = [{"char": "榮", "conf": "high"}] * 3
    big = "榮末木本" + "甲乙丙丁"                                         # 字数>6 的大组
    gs = {"xjz": big, "jys": "己已巳"}
    base = {"book": "57", "group": "xjz", "trials": tr}
    rows = [{**base, "cell": "57:1:1:1", "u": 1, "cand": "末未", "machine": "末", "ref": "未"},    # 057 判末写榮：榮 不在本格候选
            {**base, "cell": "57:1:1:2", "u": 2, "cand": "榮末"},                                   # 榮在候选，放
            {**base, "cell": "57:1:1:3", "u": 3},                                                  # 大组缺字段 → 不放
            {"book": "57", "group": "jys", "cell": "57:1:1:4", "u": 4, "trials": [{"char": "己", "conf": "high"}] * 3},   # 小组缺字段 → 退回在组内，放
            {"book": "57", "group": "jys", "cell": "57:1:1:5", "u": 5, "trials": [{"char": "己", "conf": "high"}] * 3, "cand": "已巳"}]   # 小组有 cand 但 己 不在 → 不放
    ok, sk = M.plan(rows, {}, groups=gs, vision_reads={}, carve_of=lambda v: {})
    assert sorted(r["u"] for r, _, _ in ok) == [2, 4]
    why = {r["u"]: w for r, w in sk}
    assert why[1] == "放行字不在本格候选内" and why[5] == "放行字不在本格候选内" and "缺 cand" in why[3]


def test_plan_ignores_group_union_cand_when_cell_pair_known():
    """cand 长度>3＝整组并集（旧 prep 写法，祇祗放揚）：有 machine／ref 就只认本格字对，放行字不在其中不放。"""
    from guji_manager.feedback import majority as M
    tr = [{"char": "揚", "conf": "high"}] * 3
    gs = {"xjz": "祇祗揚榮末未"}
    row = {"book": "93", "group": "xjz", "cell": "93:22:1:1", "u": 1, "trials": tr, "cand": "祇祗揚榮末未", "machine": "祇", "ref": "祗"}
    ok, sk = M.plan([row], {}, groups=gs, vision_reads={}, carve_of=lambda v: {})
    assert not ok and sk[0][1] == "放行字不在本格候选内"
    ok, sk = M.plan([{**row, "u": 2, "cell": "93:22:1:2", "trials": [{"char": "祇", "conf": "high"}] * 3}], {}, groups=gs, vision_reads={}, carve_of=lambda v: {})
    assert "放行字不在本格候选内" not in [w for _, w in sk]


def test_gate_rows_uses_cell_pair_for_big_cand():
    from guji_manager import near_wenyi as N
    c = {"vol": "93", "cell": "93:22:1:1", "u": 1, "machine": "祇", "ref": "祗", "cand": "祇祗揚榮末未", "group": "xjz", "L": "a", "R": "b"}
    outs = {r: [{"idx": 0, "char": "揚", "conf": "high", "both": 0, "isname": 0, "h": N.ctx_hash({**c, "cand": "祇祗揚榮末未"}), "why": "x"}] for r in "ABC"}
    rows, _ = N.gate_rows([c], outs, lambda g: True)
    assert rows[0]["same"] is False and rows[0]["maj"] is False       # 揚 不在本格字对（祇祗）里，不放


def test_plan_skips_image_only_pairs():
    from guji_manager.feedback import majority as M
    tr = [{"char": "候", "conf": "high"}] * 3
    gs = {"dt": "候𠉀", "jys": "己已巳"}
    rows = [{"book": "28", "group": "dt", "cell": "28:1:1:1", "u": 1, "trials": tr, "cand": "候𠉀"},          # 候𠉀 须看图
            {"book": "28", "group": "dt", "cell": "28:1:1:2", "u": 2, "trials": [{"char": "候", "conf": "high"}] * 3},        # 无字段但组内含该对：同样不放
            {"book": "28", "group": "jys", "cell": "28:1:1:3", "u": 3, "trials": [{"char": "己", "conf": "high"}] * 3, "cand": "己已"}]
    ok, sk = M.plan(rows, {}, groups=gs, vision_reads={}, carve_of=lambda v: {})
    assert [r["u"] for r, _, _ in ok] == [3] and all("须看图" in w for _, w in sk)
    from guji_manager import near_wenyi as N
    assert N.IMAGE_ONLY_PAIRS is M.IMAGE_ONLY_PAIRS
    assert frozenset("太大") not in M.IMAGE_ONLY_PAIRS and frozenset("問間") not in M.IMAGE_ONLY_PAIRS   # 用户 12-22 10:57Z 直接放


def test_hold_reason_machine_ref_agree_but_meaning_differs():
    """机器首选与整理本都是于，文意读子 → 留人看图（GM3 12-22）；太大、問間 免此拦，但另有 12-22 11:50 PST 口径：机器首选等于放行字才放。"""
    nocarve = lambda v: {}
    w = M.hold_reason("60:114:6:9", "60", "子", {"子", "于"}, {}, nocarve, frozenset(), machine="于", ref="于", pure={})
    assert w and "机器首选与整理本一致" in w
    w = M.hold_reason("95:74:2:5", "95", "大", {"大", "太"}, {}, nocarve, frozenset(), machine="太", ref="太", pure={})
    assert w and "机器首选" in w and "机器首选与整理本一致" not in w       # 走太大／問間的新口径，不是「机器=整理本」那条
    assert "机器首选" in M.hold_reason("76:13:7:6", "76", "間", {"間", "問"}, {}, nocarve, frozenset(), machine="問", ref="問", pure={})
    # 机器首选就是要放的字：放（太大／問間 新口径）
    assert M.hold_reason("c", "95", "太", {"大", "太"}, {}, nocarve, frozenset(), machine="太", ref="太", pure={}) is None
    assert M.hold_reason("c", "95", "大", {"大", "太"}, {}, nocarve, frozenset(), machine="大", ref="太", pure={}) is None
    # 机器首选不是放行字（即使整理本是）：留待审
    assert M.hold_reason("c", "95", "大", {"大", "太"}, {}, nocarve, frozenset(), machine="太", ref="大", pure={})
    # 纯文意混用字组（己已巳）：不适用
    assert M.hold_reason("c", "95", "已", {"己", "已"}, {}, nocarve, frozenset(), machine="己", ref="己", pure={"己": {"已", "巳"}}) is None
    # 不给 machine：太大／問間 按「机器首选为空」留待审；pair_machine_rule=False 才跳过（recheck 用）；别的字对行为不变
    assert M.hold_reason("c", "95", "大", {"大", "太"}, {}, nocarve, frozenset())
    assert M.hold_reason("c", "95", "大", {"大", "太"}, {}, nocarve, frozenset(), pair_machine_rule=False) is None
    assert M.hold_reason("c", "95", "日", {"日", "曰"}, {}, nocarve, frozenset()) is None


def test_build_event_book_taken_from_cell_key():
    # 12-22：汉书裁定 book 曾被写成书 ID／补零（988g89tszv、026），按册读会漏；册号一律取格键首段
    for bad in ("988g89tszv", "026", "26", ""):
        r = row(u=9)
        r["cell"], r["book"] = "26:1:12", bad
        ev = M.build_event(r, "己", {"己": 3}, batch="M-t", seq=1, source_rev=None, ts="2026-12-04T00:00:00Z")
        assert ev.target.book == "26"


def test_low_conf_without_evidence_not_writable():
    from guji_manager.feedback.majority import low_conf_without_evidence as f
    tr = [{"char": "夫", "conf": "high"}, {"char": "夫", "conf": "low"}, {"char": "夫", "conf": "high"}]
    assert f(tr, "夫", {"machine": "失", "ref": "失"}) is True        # 低置信票且无第二证据
    assert f(tr, "夫", {"machine": "夫", "ref": ""}) is False         # 机器首选同字
    assert f([{"char": "夫", "conf": "mid"}] * 3, "夫", {}) is False


def test_two_one_not_writable():
    from guji_manager.feedback.majority import decide
    ch, _, why = decide([{"char": "夫"}, {"char": "夫"}, {"char": "失"}])
    assert ch is None and why


# ---- 12-29：三条写入口同一条规则（全部高把握、没有两读都通／人名地名、至少两个不同模型） ----

def _t(model="claude-opus-5-6", **k):
    return {"char": "己", "conf": "high", "both": 0, "isname": 0, "model": model, **k}


def test_plan_requires_all_high_and_no_both_or_name():
    def why(*ts, **k):
        ok, sk = M.plan([row(trials=list(ts))], {}, vision_reads={}, carve_of=lambda v: {}, **k)
        return None if ok else sk[0][1]
    assert "高把握" in why(_t(), _t(conf="mid"), _t())
    assert "两读都通" in why(_t(), _t(both=1), _t())
    assert "人名地名" in why(_t(), _t(isname=1), _t())
    assert "高把握" not in (why(_t(), _t(conf="mid"), _t(), strict=False) or "")


def test_models_problem():
    assert "同一个模型" in M.models_problem([_t(), _t(), _t()])
    assert "没写模型" in M.models_problem([_t(), _t(model=None), _t()])
    assert M.models_problem([_t(), _t("claude-sonnet-5-6"), _t()]) is None


def test_event_carries_route_model_and_passes_guard():
    from guji_manager.release_write_guard import wenyi_evidence_problem as w
    tr = [_t(), _t("claude-sonnet-5-6"), _t()]
    p = M.build_event({**row(), "trials": tr}, "己", {"己": 3}, batch="b", seq=1, source_rev=None, release=True).payload
    assert p["routes"][1]["model"] == "claude-sonnet-5-6" and p["model"] == "claude-opus-5-6,claude-sonnet-5-6" and p["basis_class"] == "文意"
    assert w(p, "己") is None
    assert "同一个模型" in w({**p, "routes": [_t()] * 3}, "己")
    assert "把握" in w({**p, "routes": [_t(), _t("claude-sonnet-5-6", conf="mid"), _t()]}, "己")


def test_unreleased_cells_get_notes(tmp_path):
    import json
    sk = [(row(u=1, trials=[_t(), _t(both=1), _t()]), "有一路判两读都通，退待审"), (row("28:5:7:8", 2, trials=[_t(), _t(char="已"), _t()]), "2/3 票有分歧"),
          (row("28:5:7:9", 3), "已有人裁，不盖")]
    assert M.write_unreleased_notes(sk, "b", tmp_path) == 2
    a, b = [json.loads(x) for x in (tmp_path / "notes/28.jsonl").read_text(encoding="utf-8").splitlines()]
    assert a["u"] == 1 and b["u"] == 2
    ta, tb = a["trace"][0], b["trace"][0]
    assert ta["status"] == "pending" and ta["char"] == "己" and "两读都通" in ta["s"] and tb["status"] == "unsure" and tb["char"] == ""
