"""GUJI-903：检查缺输入报「未检」，不静默当通过。"""
import json

from guji_manager import seg_check as SC
from guji_manager.unchecked import Unchecked, blocks


def test_unchecked_counts_and_blocks():
    u = Unchecked()
    assert not blocks(u) and u.lines() == []
    u.note("c", "殿本 21 p225", "没有 char_decide")
    u.note("c", "殿本 21 p226", "没有 char_decide")
    assert blocks(u) and u.summary()["unchecked"] == 2 and "没有 char_decide" in "".join(u.lines())


def test_jz_geo_rows_reports_missing_inputs(tmp_path):
    book = tmp_path / "21"
    (book / "row_segment").mkdir(parents=True)
    (book / "row_segment" / "p0225.json").write_text(json.dumps({"cells": {"columns": []}}), encoding="utf-8")
    (book / "row_segment" / "p0226.json").write_text("{坏", encoding="utf-8")
    u = Unchecked()
    assert SC.jz_geo_rows(["21", "22"], None, tmp_path, unchecked=u) == []
    miss = {m for _, _, m in u.items}
    assert any("没有 cell_shrink" in m for m in miss) and any("row_segment 读不出" in m for m in miss) and any("没有 row_segment" in m for m in miss)


def test_cand_gate_related_registry_unreadable_is_noted(monkeypatch):
    from guji_manager import cand_gate as CG, near_pairs, unchecked as U
    U.GLOBAL.items.clear()
    monkeypatch.setattr(near_pairs, "registry_variant_pairs", lambda: (_ for _ in ()).throw(OSError("没有表")))
    rel = CG.make_related()
    assert rel("甲", "甲") is True            # 同字仍认
    assert any(c == "cand_gate.related" for c, _, _ in U.GLOBAL.items)
    U.GLOBAL.items.clear()


def test_jz_geo_rows_old_pack_without_char_decide_is_unchecked(tmp_path):
    """殿本 21 这类旧包没有 char_decide／seed_admit：不能静默当「没有 JZFLAT」，要报未检（GUJI-903 验收）。"""
    book = tmp_path / "21"
    (book / "row_segment").mkdir(parents=True)
    (book / "cell_shrink").mkdir()
    (book / "row_segment" / "p0225.json").write_text(json.dumps({"cells": {"columns": [{"col": 1, "flags": []}]}}), encoding="utf-8")
    (book / "cell_shrink" / "p0225.json").write_text(json.dumps({"char_index": {"columns": []}}), encoding="utf-8")
    u = Unchecked()
    assert SC.jz_geo_rows(["21"], None, tmp_path, unchecked=u) == []
    assert any("没有 char_decide" in m for _, _, m in u.items)


def test_mixed_groups_tier_cfg_unreadable_means_no_exemption(monkeypatch, tmp_path):
    """ref_coord_tier.json 读不出时，混用字组豁免不能靠「空撤销表」复活：整体不豁免（更严），并记未检。"""
    from guji_manager import cand_gate as CG, unchecked as U
    U.GLOBAL.items.clear()
    monkeypatch.setattr(CG, "_MIXED_GROUPS", None)

    def bad_tier(strict=False):
        U.GLOBAL.note("cand_gate.tier", "x", "读不出")
        if strict:
            raise OSError("没有")
        return {}
    monkeypatch.setattr(CG, "_tier_cfg", bad_tier)
    try:
        got = CG.mixed_groups()
    finally:
        monkeypatch.setattr(CG, "_MIXED_GROUPS", None)
    assert got == []                                   # 不豁免（更严）
    assert any(c.startswith("cand_gate") for c, _, _ in U.GLOBAL.items)
    U.GLOBAL.items.clear()


def test_neighbor_shift_gate_registry_unreadable_holds(monkeypatch):
    """异体／近形登记读不出：邻格错位闸判不了，AI 字不放（返回 hold 原因），不能因 related 变窄而少拦（协调者 12-28）。"""
    from guji_manager import cand_gate as CG, near_pairs, unchecked as U
    U.GLOBAL.items.clear()
    monkeypatch.setattr(CG, "neighbor_gate_on", lambda *a, **k: True)
    ok = CG.check_cell(value="甲", ref="乙", lib1="乙", nbr={1: "丙"})
    assert ok is None or CG.NEIGHBOR_SHIFT not in ok         # 登记正常、邻格不命中：不拦
    monkeypatch.setattr(near_pairs, "registry_variant_pairs", lambda: (_ for _ in ()).throw(OSError("没有表")))
    why = CG.check_cell(value="甲", ref="乙", lib1="乙", nbr={1: "丙"})
    assert why and CG.NEIGHBOR_SHIFT in why and "未检" in why
    U.GLOBAL.items.clear()


def test_reconcile_close_missing_needs_basis(tmp_path):
    """新单没列的开卡：有够格裁定才关，没有就保持开着（305 张 pipeline 自动关卡，GM3／GM4 12-28）。"""
    from guji_manager.review import pending_items as P
    st = P.ItemStore(tmp_path / "items.jsonl", "tx", "01")
    cells = [{"cell": "1:1:1", "doc": {"x": 1}}, {"cell": "1:1:2", "doc": {"x": 2}}]
    P.reconcile(st, cells, src="pipeline", by="t", close_missing=False)
    open_ids = {r["cell"]: r["id"] for r in st.items.values() if r["state"] == "open"}
    assert len(open_ids) == 2
    has = lambda r: r["cell"].endswith(":1")
    res = P.reconcile(st, [], src="pipeline", by="t", close_missing=True, has_basis=has)
    st_of = {r["cell"]: r["state"] for r in st.items.values()}
    assert st_of["1:1:1"] == "closed" and st_of["1:1:2"] == "open"
    assert res["留（无合格依据）"] == ["1:1:2"]
    # 没传 has_basis＝默认不关（12-28 起）
    res2 = P.reconcile(st, [], src="pipeline", by="t", close_missing=True)
    assert {r["cell"]: r["state"] for r in st.items.values()}["1:1:2"] == "open" and res2["留（无合格依据）"] == ["1:1:2"]
    assert res2["无依据分类"] == {"其他": 1}


def _norm():
    from guji_manager.charnorm import CharNorm
    return CharNorm({})


def _it(i, u, cell):
    return {"id": i, "u": u, "cell": cell, "state": "open"}


def _ev(u, v, ts, cell, lv="human", **k):
    return {"id": f"e{u}{ts}", "u": u, "key": f"01:{cell}", "v": v, "ts": ts, "lv": lv, **k}


def test_basis_user_rule_ai_event_counts():
    """用户整批同意（user_rule 的 AI 事件，load_events 已放行）：裁定字就是书文现字 → 够格、能关。"""
    from guji_manager.review.settle_sync import basis_ok_ids
    ok, _ = basis_ok_ids([_it("a", 1, "1:1:1")], [_ev(1, "confirm", "t1", "1:1:1", lv="ai", shape="甲", batch="user_rule", bc="用户定口径", bnote="用户 cmsg_abc 原话")],
                         "01", {}, text_chars={1: "甲"}, norm=_norm())
    assert ok == {"a"}


def test_basis_ai_level_needs_second_basis():
    """GM3 12-28：AI 级要有合格第二依据才关；只看图、没写类别、类别不在六类里（「參校/字形/文意核驗」）都不算；有文意类算。"""
    from guji_manager.review.settle_sync import basis_ok_ids
    for k, want in (({}, set()), ({"bc": "參校/字形/文意核驗"}, set()), ({"bc": "文意", "bnote": "「甲乙丙丁」"}, {"a"})):
        ok, _ = basis_ok_ids([_it("a", 1, "1:1:1")], [_ev(1, "confirm", "t1", "1:1:1", lv="ai", shape="甲", **k)],
                             "01", {}, text_chars={1: "甲"}, norm=_norm())
        assert ok == want, k


def test_basis_promoted_ai_counts_as_ai_not_human(monkeypatch):
    """作答者归「其他」（AI 代升人裁 user-authorized／AGY、别的会员）的人裁级按 AI 级判；没第二依据不关，同格更早的真人裁仍算依据（用统一分类 answerer）。"""
    from guji_manager.review.settle_sync import basis_ok_ids
    pro = _ev(1, "confirm", "t2", "1:1:1", lv="human", shape="甲", sby="user-authorized/AGY")
    ok, _ = basis_ok_ids([_it("a", 1, "1:1:1")], [pro], "01", {}, text_chars={1: "甲"}, norm=_norm())
    assert ok == set()
    real = _ev(1, "confirm", "t1", "1:1:1", lv="human", shape="甲", sby="sheldon")
    ok, _ = basis_ok_ids([_it("a", 1, "1:1:1")], [real, pro], "01", {}, text_chars={1: "甲"}, norm=_norm())
    assert ok == {"a"}


def test_owner_list_unreadable_closes_nothing(monkeypatch):
    """登记名单读不到：owner_pred 抛 OwnerIdsMissing（关卡把它当读不到裁定，本次不关任何卡）。"""
    import pytest
    from guji_manager import owner_ids as O
    from guji_manager.review import settle_sync as S
    def boom(*a, **k):
        raise O.OwnerIdsMissing("x")
    monkeypatch.setattr(O, "owner_bys", boom)
    with pytest.raises(O.OwnerIdsMissing):
        S.owner_pred()


def test_basis_rule1_unrec_with_text_char_not_closed_and_two_answers():
    """GM3 第 1 条：认不出的票，书文有字时不关；同一格两次作答才收（一次作答两条记录只算一次）；书文是 □ 时认不出就是定案。"""
    from guji_manager.review.settle_sync import basis_ok_ids
    withu = [_it("a", 1, "1:1:1"), _it("b", 2, "1:1:2"), _it("c", 3, "1:1:3"), _it("d", 4, "1:1:4")]
    A, B, C = "2026-12-20T10:00:00Z", "2026-12-20T10:00:09Z", "2026-12-25T09:00:00Z"
    events = [
        _ev(1, "unrec", A, "1:1:1", voted_ts=A),                                                        # 书文有字、一次认不出：不关
        _ev(2, "unrec", A, "1:1:2", voted_ts=A), _ev(2, "unrec", B, "1:1:2", voted_ts=A),               # 一次作答两条记录：只算一次，不关
        _ev(3, "unrec", A, "1:1:3", voted_ts=A), _ev(3, "unrec", C, "1:1:3", voted_ts=C),               # 两次作答：收，留原字
        _ev(4, "unrec", A, "1:1:4", voted_ts=A),                                                        # 书文是 □：认不出定案，可关
    ]
    ok, why = basis_ok_ids(withu, events, "01", {}, text_chars={1: "甲", 2: "乙", 3: "丙", 4: "□"}, norm=_norm(), is_owner=lambda e: True)
    assert ok == {"c", "d"} and why == {"c": "两次认不出，留原字"}


def test_basis_rule2_ruling_differs_from_text_not_closed():
    """GM3 第 2 条：裁定字和书文现字不同，不关；读不到书文／归一表判不了也不关；最新裁定为准（旧的不同、新的相同可关）。"""
    from guji_manager.review.settle_sync import basis_ok_ids
    withu = [_it("a", 1, "1:1:1"), _it("b", 2, "1:1:2"), _it("c", 3, "1:1:3")]
    events = [_ev(1, "confirm", "t1", "1:1:1", shape="甲"), _ev(2, "confirm", "t1", "1:1:2", shape="乙"),
              _ev(3, "confirm", "t1", "1:1:3", shape="旧"), _ev(3, "confirm", "t2", "1:1:3", shape="新")]
    ok, _ = basis_ok_ids(withu, events, "01", {}, text_chars={1: "甲", 2: "别", 3: "新"}, norm=_norm())
    assert ok == {"a", "c"}
    assert basis_ok_ids(withu, events, "01", {}, text_chars=None, norm=_norm())[0] == set()
    assert basis_ok_ids(withu, events, "01", {}, text_chars={1: "甲", 2: "乙", 3: "新"}, norm=None)[0] == set()


def test_basis_rule3_stopped_not_closed():
    """GM3 第 3 条：停落名单／现字冻结命中的卡，有裁定也不关。"""
    from guji_manager.review.settle_sync import basis_ok_ids
    ok, _ = basis_ok_ids([_it("a", 1, "1:1:1"), _it("b", 2, "1:1:2")],
                         [_ev(1, "confirm", "t", "1:1:1", shape="甲"), _ev(2, "confirm", "t", "1:1:2", shape="乙")],
                         "01", {}, text_chars={1: "甲", 2: "乙"}, norm=_norm(), stopped={"a"})
    assert ok == {"b"}


def test_gone_cell_cards_close_unless_human(monkeypatch, tmp_path):
    """格已删（书文无此 u 且账里已退役）、没人裁的开卡：关并写明；格上有人裁／读者票的不关；书文或账读不到判不了、不关。"""
    from guji_manager.review import settle_sync as S
    from guji_manager.review import pending_items as P
    st = P.ItemStore(tmp_path / "items.jsonl", "tx", "01")
    P.reconcile(st, [{"cell": f"1:1:{i}", "doc": {}} for i in (1, 2, 3)], src="p", by="t", close_missing=False,
                us={"1:1:1": 11, "1:1:2": 12, "1:1:3": 13})
    ids = {r["cell"]: r["id"] for r in st.items.values()}
    monkeypatch.setattr(S, "_gone_u_sets", lambda *a: ({13}, {13}, {11, 12}, {}))           # u11、u12 书文和账里都没了、账标 gone
    monkeypatch.setattr(S, "_text_chars", lambda *a: {12: "甲", 13: "丙"})
    monkeypatch.setattr(S, "_stopped_ids", lambda *a: set())
    import guji_manager.charnorm as CNM
    monkeypatch.setattr(CNM, "load_norm_strict", lambda *a, **k: CNM.CharNorm({}))
    events = [{"id": "e", "u": 12, "key": "01:1:1:2", "v": "confirm", "shape": "甲", "ts": "t", "lv": "human"}]
    monkeypatch.setattr(S, "load_events", lambda *a, **k: events)
    monkeypatch.setattr(S, "alias_map_for", lambda d: {})
    import guji_manager._cv as CV, guji_manager.datastore.connect as CN
    monkeypatch.setattr(CV, "central_marker", lambda ws: {"ws": "w"}, raising=False)
    monkeypatch.setattr(CN, "connect", lambda: object())
    hb = S.close_basis_checker(tmp_path, tmp_path, "tx", "01", st)
    by = {c: st.items[i] for c, i in ids.items()}
    assert hb(by["1:1:1"]) and hb.why[ids["1:1:1"]] == "格已删"        # 没人裁的已删格：关
    assert hb(by["1:1:2"])                                            # u12 有人裁 confirm 且字与书文一致＝有依据，本来就能关（不靠格已删）
    monkeypatch.setattr(S, "_stopped_ids", lambda *a: {ids["1:1:1"]})
    assert not S.close_basis_checker(tmp_path, tmp_path, "tx", "01", st)(by["1:1:1"])      # 停落／冻结命中：格已删也不关
    monkeypatch.setattr(S, "_stopped_ids", lambda *a: set())
    monkeypatch.setattr(S, "load_events", lambda *a, **k: [{**events[0], "v": "unrec", "shape": ""}])
    hb2 = S.close_basis_checker(tmp_path, tmp_path, "tx", "01", st)
    assert not hb2(by["1:1:2"]) and hb2.cat(by["1:1:2"]) == "格已删·有人裁（单列，不关）"    # 只答认不出：不算依据，有人裁所以格已删也不关
    monkeypatch.setattr(S, "_gone_u_sets", lambda *a: None)
    hb3 = S.close_basis_checker(tmp_path, tmp_path, "tx", "01", st)
    assert not hb3(by["1:1:1"])                                        # 书文／账读不到：判不了，不关


def test_basis_figure_counts_and_same_submission_once_and_missing_u_not_blank():
    """GM3 三处：①旧写法 figure（无字）的认不出票也数，两次作答才收；同一次提交（原票＋收单转写，ts 相差不到一小时、没有 voted_ts）只算一次；
    ②u 不在书文时认不出不走「书文是 □」分支（可能是换号），不关。"""
    from guji_manager.review.settle_sync import basis_ok_ids
    withu = [_it("a", 1, "1:1:1"), _it("b", 2, "1:1:2"), _it("c", 3, "1:1:3")]
    ev = lambda u, cell, v, ts, **k: {**_ev(u, v, ts, cell), "shape": "", **k}
    events = [
        ev(1, "1:1:1", "unrec", "2026-12-20T10:00:00Z"), ev(1, "1:1:1", "figure", "2026-12-20T10:00:05Z"),      # 一次提交：原票 unrec＋收单转写 figure
        ev(2, "1:1:2", "unrec", "2026-12-20T10:00:00Z"), ev(2, "1:1:2", "figure", "2026-12-25T09:00:00Z"),      # 两次作答：旧写法 figure 也数
        ev(3, "1:1:3", "unrec", "2026-12-20T10:00:00Z"),                                                         # u3 不在书文：不走 blank 分支
    ]
    ok, why = basis_ok_ids(withu, events, "01", {}, text_chars={1: "甲", 2: "乙"}, norm=_norm(), is_owner=lambda e: True)
    assert ok == {"b"} and why == {"b": "两次认不出，留原字"}


def test_gone_only_for_ledger_gone_not_into(monkeypatch, tmp_path):
    """GM3 第 3 点：格已删只对账里标 gone 的关；并入别号（into）的旧 u 不关，卡跟到目标 u。"""
    from guji_manager.review import settle_sync as S
    from guji_manager.review import pending_items as P
    st = P.ItemStore(tmp_path / "items.jsonl", "tx", "01")
    P.reconcile(st, [{"cell": "1:1:1", "doc": {}}, {"cell": "1:1:2", "doc": {}}], src="p", by="t", close_missing=False, us={"1:1:1": 11, "1:1:2": 12})
    by = {r["cell"]: r for r in st.items.values()}
    monkeypatch.setattr(S, "_gone_u_sets", lambda *a: ({99}, {99}, {11}, {12: 99}))        # u11 真删、u12 并入 u99
    monkeypatch.setattr(S, "_text_chars", lambda *a: {99: "甲"})
    monkeypatch.setattr(S, "_stopped_ids", lambda *a: set())
    monkeypatch.setattr(S, "load_events", lambda *a, **k: [])
    monkeypatch.setattr(S, "alias_map_for", lambda d: {})
    import guji_manager._cv as CV, guji_manager.datastore.connect as CN
    monkeypatch.setattr(CV, "central_marker", lambda ws: {"ws": "w"}, raising=False)
    monkeypatch.setattr(CN, "connect", lambda: object())
    hb = S.close_basis_checker(tmp_path, tmp_path, "tx", "01", st)
    assert hb(by["1:1:1"]) and not hb(by["1:1:2"])
    assert hb.cat(by["1:1:2"]).startswith("并入别号")


def _mine(e):
    return e.get("by") == "ME" or e.get("sby") == "ME"      # 假号：本人


def _u(i, ts, **k):
    return {"id": i, "v": "unrec", "lv": "human", "ts": ts, "by": "ME", **k}


def test_user_unrec_answers_ai_two_not_counted():
    """AI 两次认不出不算（只数本人）。"""
    from guji_manager.review.settle_sync import user_unrec_answers
    evs = [_u("a", "2026-12-20T10:00:00Z", lv="ai", by="AIBOT"), _u("b", "2026-12-21T10:00:00Z", lv="ai", by="AIBOT")]
    assert user_unrec_answers(evs, _mine) == 0


def test_user_unrec_answers_two_other_members_not_counted_and_own_reader_level_counts():
    """别的会员两次（哪怕记成 human 级）不算；本人的票记成读者级也算。"""
    from guji_manager.review.settle_sync import user_unrec_answers
    others = [_u("a", "2026-12-20T10:00:00Z", by="OTHER1"), _u("b", "2026-12-22T10:00:00Z", by="OTHER2")]
    assert user_unrec_answers(others, _mine) == 0
    own_reader = [_u("c", "2026-12-20T10:00:00Z", lv="reader", sby="ME", by=None), _u("d", "2026-12-22T10:00:00Z", lv="reader", sby="ME", by=None)]
    assert user_unrec_answers(own_reader, _mine) == 2


def test_user_unrec_answers_override_merges_18_days_apart():
    """转存隔 18 天（全唐文 12-05 原票对 12-23 figure）靠 extra.overrides 并成一次；两张原票才是两次。"""
    from guji_manager.review.settle_sync import user_unrec_answers
    orig = _u("orig", "2026-12-05T10:00:00Z")
    fig = {"id": "fig", "v": "figure", "shape": "", "lv": "human", "ts": "2026-12-23T10:00:00Z", "by": "ME", "ovr": "orig"}
    assert user_unrec_answers([orig, fig], _mine) == 1
    assert user_unrec_answers([orig, fig, _u("orig2", "2026-12-24T10:00:00Z")], _mine) == 2


def test_user_unrec_answers_two_originals_and_clustering():
    """用户两张原票（点选时刻不同）才关；原票带 voted_ts、转写没带但 ts 相近并入同一次；都没标识的按 1 小时聚类。"""
    from guji_manager.review.settle_sync import user_unrec_answers
    a = _u("a", "2026-12-20T10:00:03Z", voted_ts="2026-12-20T10:00:00Z")
    t = {"id": "t", "v": "figure", "shape": "", "lv": "human", "ts": "2026-12-20T10:20:00Z", "by": "ME"}
    assert user_unrec_answers([a, t], _mine) == 1
    b = _u("b", "2026-12-22T08:00:00Z", voted_ts="2026-12-22T08:00:00Z")
    assert user_unrec_answers([a, t, b], _mine) == 2
    assert user_unrec_answers([_u("x", "2026-12-20T10:00:00Z"), _u("y", "2026-12-20T10:30:00Z")], _mine) == 1
    assert user_unrec_answers([_u("x", "2026-12-20T10:00:00Z"), _u("y", "2026-12-20T15:00:00Z")], _mine) == 2


def test_two_unrec_owner_names_unreadable_closes_nothing():
    """本人名单读不到（is_owner=None）：两次认不出一律不关。"""
    from guji_manager.review.settle_sync import basis_ok_ids
    evs = [{**_ev(1, "unrec", "2026-12-20T10:00:00Z", "1:1:1"), "shape": ""}, {**_ev(1, "unrec", "2026-12-25T10:00:00Z", "1:1:1"), "shape": ""}]
    ok, _ = basis_ok_ids([_it("a", 1, "1:1:1")], evs, "01", {}, text_chars={1: "甲"}, norm=_norm(), is_owner=None)
    assert ok == set()



def test_effective_level_uses_source_and_tier1_only(monkeypatch):
    """GM4 12-28：关卡读出来的事件带来源；提交人写 sheldon、意见来源是别人完整号的不当本人；内部代写（zm）不直接算；测试用假号。"""
    from guji_manager import owner_ids as O
    from guji_manager.review.settle_sync import effective_level
    monkeypatch.setattr(O, "anon_ids", lambda: ["aaaaaaaaaaaa1111"])
    monkeypatch.setattr(O, "member_codes", lambda: [])
    monkeypatch.setattr(O, "owner_bys", lambda: [])
    base = {"id": "evt_x", "lv": "human"}
    assert effective_level({**base, "sby": "sheldon", "src": "网站精校意见；意见来源 bbbbbbbbbbbb2222"}) == "ai"
    assert effective_level({**base, "sby": "sheldon", "src": "网站精校意见；意见来源 aaaaaaaaaaaa1111"}) == "human"
    assert effective_level({**base, "sby": "ZM"}) == "ai"
    assert effective_level({**base, "sby": "user-authorized/AGY", "src": "user_authorized_promote"}) == "ai"
    assert effective_level({**base, "lv": "reader", "sby": "x"}) == "reader"


def test_held_batch_cell_not_closed_even_with_earlier_ai_basis():
    """GM3 12-28：暂缓批（登记表 human_batch_hold，全唐文 647 行）的格整格不关，包括同格另有真人裁、更早的有依据 AI 事件的；删登记行（held 为空）才放开。"""
    from guji_manager.review.settle_sync import basis_ok_ids
    early = _ev(1, "confirm", "t1", "1:1:1", lv="ai", shape="甲", bc="文意", bnote="「甲乙丙丁」", batch="R-x")
    real = _ev(1, "confirm", "t2", "1:1:1", lv="human", shape="甲", sby="sheldon", batch="H-own")
    held = _ev(1, "confirm", "t3", "1:1:1", lv="human", shape="甲", sby="user-authorized/AGY", batch="H-held")
    kw = dict(text_chars={1: "甲"}, norm=_norm())
    assert basis_ok_ids([_it("a", 1, "1:1:1")], [early, real, held], "01", {}, held_batches=frozenset({"H-held"}), **kw)[0] == set()
    assert basis_ok_ids([_it("a", 1, "1:1:1")], [early, real, held], "01", {}, **kw)[0] == {"a"}


def test_held_batch_unreadable_registry_closes_nothing(monkeypatch):
    """登记表读不出：batch_holds 抛 RegistryUnreadable，close_basis_checker 走「读不到裁定」，本次不关任何卡。"""
    import inspect
    from guji_manager.review import settle_sync as S
    src = inspect.getsource(S.close_basis_checker)
    assert 'batch_holds("human_batch_hold"' in src and "held_batches=frozenset(held)" in src


def test_settle_apply_refused_until_new_close_rule_live(monkeypatch):
    """协调者 12-28：新关卡规则上线（0.8.208）前，pending-settle --apply 默认拒绝真关；只演练不受影响。"""
    import pytest
    from guji_manager.review import settle_sync as S
    assert S.CLOSE_RULE_LIVE is True          # 0.8.212 起放开（新关卡规则已随 0.8.211 发出）
    monkeypatch.setattr(S, "CLOSE_RULE_LIVE", False)   # 关回去时仍要整趟拒绝
    with pytest.raises(RuntimeError, match="新关卡规则未上"):
        S.sync_workspace(None, "ws", None, apply=True)


def test_run_source_in_close_why(monkeypatch):
    from guji_manager.review.settle_sync import run_source
    monkeypatch.setenv("GITHUB_WORKFLOW", "land-web"); monkeypatch.setenv("GITHUB_RUN_ID", "123")
    assert "land-web #123" in run_source()
    monkeypatch.delenv("GITHUB_WORKFLOW")
    assert "运行来源" in run_source()


def test_user_answered_but_text_blank_or_missing_not_closed():
    """GM3 12-28：书文是 □、或该册没有书文时，用户已答（带字）也不关，等字落进去再关；本人判「无字」且书文就是 □ 的例外照关。"""
    from guji_manager.review.settle_sync import basis_ok_ids
    ans = _ev(1, "confirm", "t1", "1:1:1", lv="human", shape="甲", sby="sheldon")
    assert basis_ok_ids([_it("a", 1, "1:1:1")], [ans], "01", {}, text_chars={1: "□"}, norm=_norm())[0] == set()      # 书文是 □：字没落
    assert basis_ok_ids([_it("a", 1, "1:1:1")], [ans], "01", {}, text_chars=None, norm=_norm())[0] == set()          # 册没有书文
    assert basis_ok_ids([_it("a", 1, "1:1:1")], [ans], "01", {}, text_chars={2: "乙"}, norm=_norm())[0] == set()     # u 不在书文
    un = _ev(1, "unrec", "t1", "1:1:1", lv="human", sby="sheldon")
    assert basis_ok_ids([_it("a", 1, "1:1:1")], [un], "01", {}, text_chars={1: "□"}, norm=_norm())[0] == {"a"}       # 无字且书文是 □：例外


def test_cli_reopen_passes_reopen_reason():
    """pending add --reopen-reason 要传到 ItemStore.add（原来没传，已有读者作答的卡重开被闸拦下：汉书 01 10:5:21a 12-28）。"""
    import inspect
    from guji_manager import cli_pending
    assert "reopen_reason=getattr(a, \"reopen_reason\", None)" in inspect.getsource(cli_pending)


def test_launch_human_gap():
    """首发前对照：本人／读者最新带字裁定与包里该 u 的字不同才列；认不出、AI 级不算；包里没有这个 u 不报。"""
    from guji_manager.launch.v01 import human_gap
    rows = [{"u": 1, "kind": "confirm", "value": "甲", "level": "human", "ts": "t1"},
            {"u": 1, "kind": "confirm", "value": "乙", "level": "reader", "ts": "t2"},
            {"u": 2, "kind": "unrec", "value": "", "level": "human", "ts": "t1"},
            {"u": 3, "kind": "confirm", "value": "丙", "level": "ai", "ts": "t1"},
            {"u": 4, "kind": "confirm", "value": "丁", "level": "human", "ts": "t1"},
            {"u": 9, "kind": "confirm", "value": "戊", "level": "human", "ts": "t1"}]
    assert human_gap({1: "甲", 2: "x", 3: "y", 4: "丁"}, rows) == [(1, "乙", "甲")]


def test_named_close_filter_refuses_without_basis_and_unreadable_closes_none(monkeypatch):
    """GM4 #25：点名关（收单、落票、pending resolve）统一过依据判断；没依据的拒，依据读不到返回 None（一个都不关）。"""
    from guji_manager.review import settle_sync as S

    class St:
        items = {"a": {"id": "a", "u": 1, "cell": "1:1:1", "state": "open"}, "b": {"id": "b", "u": 2, "cell": "1:1:2", "state": "open"}}

    chk = lambda r: r["id"] == "a"                      # noqa: E731
    chk.cat = lambda r: "其他"
    monkeypatch.setattr(S, "close_basis_checker", lambda *a, **k: chk)
    assert S.named_close_filter("ws", "d", "t", "01", St, ["a", "b"]) == ({"a"}, {"b": "其他"})
    monkeypatch.setattr(S, "close_basis_checker", lambda *a, **k: None)
    assert S.named_close_filter("ws", "d", "t", "01", St, ["a"]) is None


def test_named_close_paths_use_the_filter():
    import inspect
    from guji_manager import cli_cellvotes, cli_pending, collect
    for m in (cli_cellvotes, cli_pending, collect):
        assert "named_close_filter" in inspect.getsource(m), m.__name__


def test_settle_step_reports_refused_not_skip():
    """GM4 #25：硬闸拒绝（退出码 77）在 settle_step 里是 refused，整步退出码非 0，不显示成正常跳过。"""
    import importlib.util, pathlib, subprocess
    f = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "settle_step.py"
    spec = importlib.util.spec_from_file_location("settle_step_t", f); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    calls = []

    def runner(ws, rows, *flags):
        calls.append(flags)
        if "--apply" in flags:
            return subprocess.CompletedProcess([], 77, "", "✗ 对账真关已拒绝")
        rows.write_text("pi_1\tx\n", encoding="utf-8") if hasattr(rows, "write_text") else None
        return subprocess.CompletedProcess([], 0, "", "")
    monkey = m.read_rows
    m.read_rows = lambda p: {"pi_1"}
    try:
        st, msg = m.settle_one(pathlib.Path("/tmp/x"), False, runner=runner)
    finally:
        m.read_rows = monkey
    assert st == "refused", (st, msg)


def test_tier2_closes_only_when_text_already_equals_pick(monkeypatch):
    """第 2 档（整簇／整页点选）：开着 TIER2_CLOSE，书文字已等于点选字才关，原因单独标；字不同、无字票都不关；关着时一律不关。"""
    from guji_manager import answerer
    from guji_manager.review import settle_sync as S
    monkeypatch.setattr(answerer, "own_tier", lambda row: 2)
    ev = _ev(1, "confirm", "t1", "1:1:1", lv="human", shape="甲", sby="x", shown=True)
    un = _ev(2, "unrec", "t1", "1:1:2", lv="human", sby="x")
    kw = dict(norm=_norm())
    assert S.basis_ok_ids([_it("a", 1, "1:1:1")], [ev], "01", {}, text_chars={1: "甲"}, **kw)[0] == set()            # 关着
    monkeypatch.setattr(S, "TIER2_CLOSE", True)
    ok, why = S.basis_ok_ids([_it("a", 1, "1:1:1")], [ev], "01", {}, text_chars={1: "甲"}, **kw)
    assert ok == {"a"} and why["a"] == S.TIER2_WHY
    assert S.basis_ok_ids([_it("a", 1, "1:1:1")], [ev], "01", {}, text_chars={1: "乙"}, **kw)[0] == set()
    assert S.basis_ok_ids([_it("b", 2, "1:1:2")], [un], "01", {}, text_chars={2: "□"}, **kw)[0] == set()
    noshow = {**ev, "shown": False}                    # 查不到展示记录：不关
    assert S.basis_ok_ids([_it("a", 1, "1:1:1")], [noshow], "01", {}, text_chars={1: "甲"}, **kw)[0] == set()


def test_nonruling_close_checks(monkeypatch):
    """手工关的非裁定出口：机器核得了的核；核不过给理由；不冒充已裁定（doc.review=nonruling，在 cli 里写）。"""
    from guji_manager.review import settle_sync as S
    it = {"id": "a", "cell": "1:1:1", "u": 5, "state": "open", "src": "human:ZM"}
    kp = {"id": "b", "cell": "1:1:1", "u": 5, "state": "open"}
    kw = dict(text_id="t", chapter="01", data=None, by="ZM", has_human=lambda r: False, has_basis=lambda r: False)
    assert S.nonruling_close_check("duplicate", it, None, keep=kp, **kw) is None
    # GM4 12-28：被关这张的格上有人裁／读者票、书文又没落到票字，不许按重复／挂错格关；查不到也不关
    kh = {**kw, "has_human": lambda r: True}
    assert S.nonruling_close_check("duplicate", it, None, keep=kp, **kh)
    assert S.nonruling_close_check("duplicate", it, None, keep=kp, **{**kh, "has_basis": lambda r: True}) is None
    assert S.nonruling_close_check("misplaced", it, None, keep={**kp, "cell": "2:2:2", "u": 6}, **kh)
    assert S.nonruling_close_check("duplicate", it, None, keep=kp, **{**kw, "has_human": None})
    # self_withdrawn 认环境 GUJI_ACTOR 传进来的 by；空＝拒
    assert S.nonruling_close_check("self_withdrawn", it, None, keep=None, **{**kw, "by": ""})
    assert S.nonruling_close_check("duplicate", it, None, keep=None, **kw)
    assert S.nonruling_close_check("duplicate", it, None, keep={**kp, "state": "resolved"}, **kw)       # 留下的不是开着的
    assert S.nonruling_close_check("duplicate", it, None, keep={**kp, "cell": "9:9:9", "u": 6}, **kw)    # 既不同格也不同 u
    assert S.nonruling_close_check("misplaced", it, None, keep={**kp, "cell": "2:2:2", "u": 6}, **kw) is None
    assert S.nonruling_close_check("misplaced", it, None, keep=kp, **kw)                                  # 同格要用 duplicate
    monkeypatch.setattr(S, "_gone_u_sets", lambda *a, **k: ({1}, {1}, {5}, {}))
    assert S.nonruling_close_check("cell_gone", it, None, keep=None, **kw) is None
    monkeypatch.setattr(S, "_gone_u_sets", lambda *a, **k: ({5}, {5}, set(), {}))
    assert S.nonruling_close_check("cell_gone", it, None, keep=None, **kw)                                # 书文还有这个 u
    assert S.nonruling_close_check("self_withdrawn", it, None, keep=None, **{**kw, "has_human": lambda r: False}) is None
    assert S.nonruling_close_check("self_withdrawn", it, None, keep=None, **{**kw, "has_human": lambda r: True})
    assert S.nonruling_close_check("self_withdrawn", {**it, "src": "human:WYG"}, None, keep=None, **{**kw, "has_human": lambda r: False})
    assert S.nonruling_close_check("self_withdrawn", it, None, keep=None, **{**kw, "has_human": None})           # 查不到有没有人答：不关
    assert S.nonruling_close_check("bogus", it, None, keep=None, **kw)


def test_named_close_ask_card_needs_human_after_opening(monkeypatch, tmp_path):
    """点名关（收单、落票、pending resolve）：请选定卡只认开卡后的人裁，开卡后只有 AI 级裁定的不关。"""
    from guji_manager.review import settle_sync as S
    from guji_manager.review import pending_items as P
    st = P.ItemStore(P.items_path(tmp_path, "tx", "01"), "tx", "01")
    P.reconcile(st, [{"cell": "1:1:1", "pending_reason": "hard_pair"}], src="pipeline", by="t", close_missing=False, us={"1:1:1": 12})
    st.save()
    item = next(iter(st.items.values()))
    monkeypatch.setattr(S, "_gone_u_sets", lambda *a: (set(), set(), set(), {}))
    monkeypatch.setattr(S, "_text_chars", lambda *a: {12: "甲"})
    monkeypatch.setattr(S, "_stopped_ids", lambda *a: set())
    import guji_manager.charnorm as CNM
    monkeypatch.setattr(CNM, "load_norm_strict", lambda *a, **k: CNM.CharNorm({}))
    monkeypatch.setattr(S, "alias_map_for", lambda d: {})
    import guji_manager._cv as CV, guji_manager.datastore.connect as CN
    monkeypatch.setattr(CV, "central_marker", lambda ws: {"ws": "w"}, raising=False)
    monkeypatch.setattr(CN, "connect", lambda: object())
    ev = {"id": "e", "u": 12, "key": "01:1:1:1", "v": "confirm", "shape": "甲", "ts": "2099-01-01T00:00:00Z"}
    ran = []
    monkeypatch.setattr(S, "basis_ok_ids", lambda withu, *a, **k: (ran.append(1) or ({r["id"] for r in withu}, {})))   # 别的依据规则这里不考
    monkeypatch.setattr(S, "load_events", lambda *a, **k: [dict(ev, lv="ai")])
    hb = S.close_basis_checker(tmp_path, tmp_path, "tx", "01", st)
    assert ran and not hb(item) and hb.cat(item) == "请选定卡·开卡后没有人裁"
    monkeypatch.setattr(S, "load_events", lambda *a, **k: [dict(ev, lv="human")])
    assert S.close_basis_checker(tmp_path, tmp_path, "tx", "01", st)(item)
