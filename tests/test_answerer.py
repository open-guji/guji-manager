from guji_manager import answerer as A
from guji_manager.owner_ids import member_codes


def _c(level, sb, **kw):
    return A.classify({"level": level, "submitted_by": sb, **kw})


def test_own_names_and_registry():
    own = "member:" + sorted(member_codes())[0]
    assert _c("reader", own) == "own"                       # 本人票记成读者级也是本人
    for n in ("user", "sheldon", "Sheldon", "sheldon-B", "sheldon@review-page"):
        assert _c("human", n) == "own", n
    assert _c("human", "") == "own" and _c("reader", "") == "other"


def test_other_members_and_unseen_are_other():
    assert _c("human", "member:ZZZZZZZZ") == "other"          # 别的会员记成人裁级也不算
    assert _c("reader", "anon:0123456789abcdef") == "other"
    assert _c("human", "some-new-writer") == "other"          # 没见过的写法一律 other
    assert _c("human", "claude-newchar-review") == "other" and _c("human", "model") == "other"
    assert _c("human", "ZM-AI文意") == "other"


def test_647_agy_is_other():
    """全唐文 r14 压审 AI 判定升成的人裁（写入者 user-authorized/AGY）一定不算本人，也不算内部写入者。"""
    assert _c("human", "user-authorized/AGY") == "other"
    assert not A.is_own_or_internal({"level": "human", "submitted_by": "user-authorized/AGY"})


def test_internal_writers_only_at_human_level():
    for n in ("ZM", "ZM-vol01", "ZM/user-confirmpage", "用户按簇选页(ZM代写)", "user_batch", "orphan-backfill", "zizhai/kan-merge", "CV0/variant-clicks-1224", "KX/requery-1224"):
        assert _c("human", n) == "internal", n
        assert _c("reader", n) == "other", n
    assert A.is_own_or_internal({"level": "human", "submitted_by": "ZM"}) and not A.is_own({"level": "human", "submitted_by": "ZM"})


def test_capitalized_name_needs_registered_source():
    assert _c("human", "Sheldon", source="v01_closeout_card") == "own"
    assert _c("human", "Sheldon", source="some-random-page") == "pending"      # 显示名谁都能填
    assert _c("human", "Sheldon") == "own"                                   # 行里没带来源就按名字


def test_multi_submitter_takes_worst():
    own = "member:" + sorted(member_codes())[0]
    assert _c("reader", f"{own}、anon:0123456789abcdef") == "own"     # GM2 12-28 定：会员号＋未登记匿名号同一次提交归本人
    assert _c("reader", f"{own}、claude-x") == "other"                # 带了别的作答者仍取最差


def test_other_classification_does_not_lower_human_rank_or_priority():
    """GM2 12-28：归 other 只影响「无字保护／两次认不出／护字」的计数，分类本身不动裁定级别：
    换包取裁定的级别由 load_ai_hold 的 rank（human>reader>ai）与 human_source.is_model_row 定，与 answerer 无关；归 other 的别的人裁行仍是 human 级、不被当模型。
    （注：human_source.MODEL_SUBMITTERS 里本来就有 anon:sheldon，殿本这 487 条在换包里早已按 AI 级对待，见 GM3 12-28 报告。）"""
    from guji_manager import human_source
    row = {"level": "human", "submitted_by": "some-other-human-writer", "batch": "H-x-20261228"}
    before = human_source.is_model_row(row)
    assert A.classify(row) == "other"
    assert human_source.is_model_row(row) == before and before is False      # 分类不改它是不是模型行
    rank = {"ai": 0, "reader": 1, "human": 2}
    assert rank["human"] > rank["ai"]


def test_answerer_does_not_import_ranking_modules():
    """answerer 是叶子：不碰换包／裁定排序模块，所以不可能改级别或优先级。"""
    import ast, inspect
    tree = ast.parse(inspect.getsource(A))
    mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not any("swap" in (m or "") or "human_source" in (m or "") for m in mods)


def test_real_row_shapes_source_in_extra():
    """真行：row.source 多半空，来源在 extra.source；字段名 submittedBy／submitted_by 都认。"""
    # 全唐文 647 行真写法（批 H-qtw-r14-promote-1228，事件号 evt_H-qtw-r14-promote-1228_064_61_9_1）
    r647 = {"level": "human", "submitted_by": "user-authorized/AGY", "confirmed_by": "user:explicit-chat-2026-12-28",
            "extra": {"source": "user_authorized_promote", "_ev": {"actor": "user", "reviewer": "sheldon"}}}
    assert A.classify(r647) == "other"
    assert A.classify({**r647, "submitted_by": None, "submittedBy": "user-authorized/AGY"}) == "other"
    # 「网站精校意见；意见来源 <号>」：号太短（01／KP／bc）认不了人，归别人
    for code in ("bc", "01", "KP"):
        row = {"level": "human", "submitted_by": "sheldon", "extra": {"source": f"网站精校意见（001-r1）；意见来源 {code}"}}
        assert A.classify(row) == "other"
    # 没有意见来源的 sheldon 行仍是本人
    assert A.classify({"level": "human", "submitted_by": "sheldon", "extra": {"source": "char_review"}}) == "own"


def test_source_in_extra_counts_for_capitalized_name():
    """12-28 史記 08:1807 等：row.source 是空串，真来源在 extra.source（登记页 v01_closeout_card）：Sheldon 行算本人；extra 里来源不在登记页仍不认。"""
    ok = {"level": "human", "submitted_by": "Sheldon", "source": "", "extra": {"source": "v01_closeout_card"}}
    assert A.classify(ok) == "own"
    assert A.classify({**ok, "extra": {"source": "random-page"}}) == "pending"
    assert A.classify({"level": "human", "submitted_by": "Sheldon", "source": "", "extra": {}}) == "own"


def test_gm2_final_rules_1228():
    own_member = next(iter(__import__("guji_manager.owner_ids", fromlist=["x"]).member_codes()), None)
    # 网站精校意见：没写来源归别人
    assert A.classify({"level": "human", "submitted_by": "sheldon", "extra": {"source": "网站精校意见（001-r1）"}}) == "other"
    # 殿本 A32／A33 24 条
    assert A.classify({"level": "human", "submitted_by": "A32", "extra": {"source": "A32 改字（book-text 8d485d36d9），协调者 10-27 转 A31 落人裁"}}) == "other"
    # GM4 代落史記 1 条归内部
    assert A.classify({"level": "human", "submitted_by": "GM4/sj-vote-char"}) == "internal"
    # 按事件号认本人并分档（殿本 502 条）
    t = A._tiers()
    assert set(t.values()) == {0, 1, 2} and sum(1 for v in t.values() if v) >= 500   # 档0＝补扫里的「只有备注」「误记成本人」
    assert "evt_H-chat-sheldon-shitu-1225_07_1688" not in t and "evt_H-chat-sheldon-shitu-1225_83_2054" not in t
    assert A.classify({"level": "human", "submitted_by": "ZM/user-chat-shitu"}) == "other"
    e1 = next(k for k, v in t.items() if v == 1); e2 = next(k for k, v in t.items() if v == 2)
    r1 = {"id": e1, "level": "human", "submitted_by": "anon:sheldon"}
    assert A.classify(r1) == "own" and A.own_tier(r1) == 1
    assert A.own_tier({**r1, "id": e2}) == 2
    assert A.classify({"id": "evt_not_in_table", "level": "human", "submitted_by": "anon:sheldon"}) == "other"
    # 脉经 52 条：本人登记会员号＋未登记匿名号，整行归本人；匿名号单独仍归别人
    if own_member:
        assert A.classify({"level": "human", "submitted_by": f"member:{own_member}、anon:ffffffffffffffff"}) == "own"
    assert A.classify({"level": "human", "submitted_by": "anon:ffffffffffffffff"}) == "other"


def test_buscan_tier0_is_other_even_if_submitted_as_sheldon():
    t = A._tiers()
    e0 = next(k for k, v in t.items() if v == 0 and k not in A._PENDING_IDS)
    r = {"id": e0, "level": "human", "submitted_by": "sheldon"}
    assert A.classify(r) == "other" and A.own_tier(r) == 0
    # 4 行 H-chat-sheldon-96mid1ogzk：01 u13996 单独点过，其余 3 行整批
    assert A.own_tier({"id": "evt_H-chat-sheldon-96mid1ogzk-20261224_000001", "level": "human", "submitted_by": "sheldon"}) == 1
    assert t["evt_H-chat-sheldon-96mid1ogzk-20261223_000001"] == 2


def test_pending_origin_not_own_but_protected():
    t = A._tiers()
    ep = next(k for k in t if k in A._PENDING_IDS)
    r = {"id": ep, "level": "human", "submitted_by": "sheldon@GUJI-638"}
    assert A.classify(r) == "pending" and not A.is_own(r) and not A.is_own_or_internal(r)
    assert A.is_protected(r) and A.own_tier(r) == 0
    e0 = next(k for k, v in t.items() if v == 0 and k not in A._PENDING_IDS)   # 误记成本人的 76 行：别人，不保护
    assert not A.is_protected({"id": e0, "level": "human", "submitted_by": "sheldon"})


def test_tiers_nonstandard_event_id_and_unique():
    ids = [l.split("\t")[0] for l in open(A.__file__.replace("answerer.py", "config/answerer_tiers.tsv"), encoding="utf-8") if l.strip() and not l.startswith("#")]
    assert len(ids) == len(set(ids))                       # 同一事件号只留一行
    assert A.own_tier({"id": "w3_95bf1fe65ad87743", "level": "human", "submitted_by": "本人登记号"}) == 1   # 老事件号不以 evt_ 开头


def test_five_w3_ids_are_tier2():
    for e in "w3_3bebced7cf21f1f7 w3_20fe66fe4a7d55ae w3_44213b522ee9cee6 w3_9c672e490762e784 w3_bb9c7a6f1128ad48".split():
        assert A.own_tier({"id": e, "level": "human", "submitted_by": "sheldon"}) == 2


def test_capital_sheldon_unregistered_source_only_by_event_id():
    e = "evt_H-web-vol04-2026-10-20_000001~q~r"
    r = {"id": e, "level": "human", "submitted_by": "Sheldon", "extra": {"source": "某个没登记的页"}}
    assert A.classify(r) == "own" and A.own_tier(r) == 1
    assert A.classify({**r, "id": "evt_not_in_table"}) == "pending"   # 大写 Sheldon 没放宽成本人，只按事件号补；表外归待查


def test_capital_sheldon_unregistered_source_is_pending_not_other():
    def row(sb, src, level="human"):
        return {"level": level, "submitted_by": sb, "extra": {"source": src}}
    for src in ("cold_start_char_card", "新字确认页，人点确认", "keep_human 改标（人裁不作废）", "human_pair_page"):
        r = row("Sheldon", src)
        assert A.classify(r) == "pending" and A.is_protected(r) and not A.is_own(r) and not A.is_own_or_internal(r) and A.own_tier(r) == 0
    assert A.classify(row("Sheldon", "char_review")) == "own"                       # 登记页仍是本人
    assert A.classify(row("Sheldon-A", "某个没登记的页")) == "pending"
    assert A.classify(row("Sheldon", "网站精校意见（001-r1）；意见来源 ffffffffffffffff")) == "other"   # 来源明写别人号
    assert A.classify(row("claude-newchar-review", "新字确认页")) == "other"
    assert A.classify(row("GM3", "新字确认页")) == "other"
    assert A.classify(row("user-authorized/AGY", "user_authorized_promote")) == "other"
    assert A.classify(row("Sheldon", "新字确认页", level="ai")) == "other"
    # 冷启动种子：不算本人（哪怕写入者是 user），但无字保护照护
    r = row("user", "cold_start_char_card")
    assert A.classify(r) == "pending" and A.is_protected(r) and not A.is_own(r)


def test_local_dev_pending_until_origin_known():
    r = {"level": "human", "submitted_by": "local-dev@127.0.0.1", "batch": "vol01-all-decide"}
    assert A.classify(r) == "pending" and A.is_protected(r) and not A.is_own(r)


def test_local_dev_zero_dwell_is_ai_filled_other():
    base = {"level": "human", "submitted_by": "local-dev@127.0.0.1"}
    assert A.classify({**base, "extra": {"dwell_ms": 0}}) == "other"                 # 10-06 gapfill／recheck 代填批
    assert A.classify({**base, "extra": {"dwell_ms": 53191}}) == "pending"
    assert A.classify({**base, "extra": {}}) == "pending"                            # 没有停留字段：保守按待查


def test_placeholder_expands_back_to_real_event_ids():
    """tsv 里殿本册库 id 写成 {殿本ws}，读入后必须还原成真事件号（库里的事件靠它查档）。"""
    t = A._tiers()
    assert not any("{" in k for k in t)
    real = [k for k in t if "96mid1ogzk" in k]
    assert len(real) >= 400
    assert A.own_tier({"id": real[0], "level": "human", "submitted_by": "sheldon"}) == t[real[0]] or t[real[0]] == 0


def test_q4_gongguan_bc22_41_cells_tier1_but_anon_group_stays_other():
    for e in ("evt_H-quick-gongguan-vol98-20261127_000001", "evt_zm-human-bc22-20261203_000007~s"):
        assert A.own_tier({"id": e, "level": "human", "submitted_by": "sheldon"}) == 1


def test_tiers_unrecognized_placeholder_raises(tmp_path, monkeypatch):
    import pytest
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "answerer_tiers.tsv").write_text("evt_H-web-{某占位}-lw_1\t1\t单独点过\n", encoding="utf-8")
    monkeypatch.setattr(A, "__file__", str(tmp_path / "answerer.py"))
    monkeypatch.setattr(A, "_TIERS", None)
    with pytest.raises(ValueError):
        A._tiers()
    monkeypatch.setattr(A, "_TIERS", None)   # 复位，免得污染别的用例


def test_newchar_1102_r1_registered_tiers():
    t = A._tiers()
    ids = [k for k in t if "H-newchar-1102-r1" in k]
    assert sum(1 for k in ids if t[k] == 1) >= 3 and sum(1 for k in ids if t[k] == 2) >= 113


def test_cluster_pick_is_tier2_for_all_books():
    def row(sb, src, lv="human"):
        return {"level": lv, "submitted_by": sb, "extra": {"source": src}}
    assert A.own_tier(row("sheldon", "sheldon_cluster_label")) == 2             # 全唐文
    assert A.own_tier(row("sheldon", "cluster_judge")) == 2                      # 康熙
    assert A.own_tier(row("用户按簇选页(ZM代写)", "cluster_judge")) == 0          # 殿本（内部转写）：不能靠整簇二字升档，等追到原票
    assert A.own_tier(row("sheldon", "用户11-30按簇快审页（artifact）")) == 2      # 脉经
    assert A.own_tier(row("sheldon", "char_review")) == 1                        # 单格点选仍第一档
    assert A.own_tier(row("claude-x", "cluster_judge")) == 0                     # 不是本人不算


def test_cluster_pick_by_selection_or_not_gold_fields():
    r = {"level": "human", "submitted_by": "sheldon", "extra": {"selection": "整簇点选", "not_gold": True}}
    assert A.own_tier(r) == 2
    assert A.own_tier({"level": "human", "submitted_by": "sheldon", "extra": {"not_gold": True}}) == 1      # not_gold 只管当不当金标，不降档（GM4 2168）
    assert A.own_tier({"level": "human", "submitted_by": "sheldon", "batch": "R-kx-zeng-1224", "extra": {}}) == 2   # 康熙口述更正先第二档
    assert A.own_tier({"level": "human", "submitted_by": "sheldon", "extra": {"selection": "单格点选"}}) == 1


def test_internal_cluster_needs_trace_list_and_zhengye_narrowed():
    inner = {"level": "human", "submitted_by": "用户按簇选页(ZM代写)", "extra": {"source": "cluster_judge"}}
    assert A.own_tier(inner) == 0
    A._tiers()["evt_trace_test"] = 2                        # 进追溯名单才升
    try:
        assert A.own_tier({**inner, "id": "evt_trace_test"}) == 2
    finally:
        A._tiers().pop("evt_trace_test", None)
    assert A.own_tier({"level": "human", "submitted_by": "sheldon", "extra": {"source": "整页别的字样"}}) == 1   # 只写「整页」不命中
    assert A.own_tier({"level": "human", "submitted_by": "sheldon", "extra": {"source": "整页确认"}}) == 2


def test_cv0_variant_click_trace_tiers():
    t = A._tiers()
    e2 = "evt_cf_349ff9a8d29bbb7b77a4"      # 随整簇一次点选（CV0/variant-clicks-1224，内部代写，追到原票）
    e1 = "evt_cf_02e8187b61c3510a550d"      # 本格单独改
    assert t[e2] == 2 and t[e1] == 1
    assert A.own_tier({"id": e2, "level": "human", "submitted_by": "CV0/variant-clicks-1224"}) == 2
    assert A.own_tier({"id": e1, "level": "human", "submitted_by": "CV0/variant-clicks-1224"}) == 1
    assert A.own_tier({"id": "evt_cf_unknown", "level": "human", "submitted_by": "CV0/variant-clicks-1224", "extra": {"source": "cf-variant-clicks"}}) == 0


def test_hs_cluster_batch_tier2_until_wyg_answers():
    assert A.own_tier({"level": "human", "submitted_by": "sheldon", "batch": "R-hs-cluster-1224", "extra": {}}) == 2


def test_dianben_cluster_bian_909_tiers():
    """殿本按簇选页 909 行（ZM 代写）：随整簇第2档、单格例外第1档、被用户后判取代的档0。"""
    t = A._tiers()
    assert t["w_4fc3c869808245fe"] == 2 and t["w2_4fc3c869808245fe"] == 2
    vals = [t[k] for k in t if k.startswith(("w_", "w2_"))]
    assert {0, 1, 2} <= set(vals)


def test_qtw_r14_promote_647(monkeypatch):
    """全唐文 H-qtw-r14-promote-1228：用户 12-28 整批认可→第2档（本人、受保护）；12 格与旧人裁冲突先待查。"""
    monkeypatch.setattr(A, "_TIERS", None)   # 重读表，免得被别的用例留下的待查集合污染
    base = {"level": "human", "submitted_by": "user-authorized/AGY", "source": "user_authorized_promote",
            "batch": "H-qtw-r14-promote-1228"}
    ok = dict(base, id="evt_H-qtw-r14-promote-1228_084_126_6_22")
    assert A.classify(ok) == A.OWN and A.own_tier(ok) == 2 and A.is_protected(ok)
    old = dict(base, id="evt_H-qtw-r14-promote-1228_068_14_8_3")
    assert A.classify(old) == A.PENDING and A.own_tier(old) == 0 and A.is_protected(old)
    other = dict(base, id="evt_H-qtw-r14-promote-1228_999_1_1_1_x")
    assert A.classify(other) == A.OTHER
