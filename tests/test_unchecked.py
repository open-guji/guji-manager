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


def test_basis_ok_ids_user_rule_and_two_unrec():
    """用户整批同意（user_rule 的 AI 事件，load_events 已放行）算够格；认不出一次不算，两次作答才算，一次作答留两条记录只算一次（GM3 12-28）。"""
    from guji_manager.review.settle_sync import basis_ok_ids
    it = lambda i, u, cell: {"id": i, "u": u, "cell": cell, "state": "open"}
    withu = [it("a", 1, "1:1:1"), it("b", 2, "1:1:2"), it("c", 3, "1:1:3"), it("d", 4, "1:1:4")]
    ev = lambda u, v, ts, lv="human", **k: {"id": f"e{u}{ts}", "u": u, "key": f"01:{ {1:'1:1:1',2:'1:1:2',3:'1:1:3',4:'1:1:4'}[u] }", "v": v, "ts": ts, "lv": lv, **k}
    events = [
        ev(1, "confirm", "t1", lv="ai", shape="甲", batch="user_rule"),            # 用户定口径的 AI 事件：够格
        ev(2, "unrec", "t1", voted_ts="v1"),                                       # 只答一次认不出：不算
        ev(3, "unrec", "t1", voted_ts="v1"), ev(3, "unrec", "t2", voted_ts="v1"),  # 一次作答两条记录：只算一次，不算
        ev(4, "unrec", "t1", voted_ts="v1"), ev(4, "unrec", "t9", voted_ts="v9"),  # 两次作答：算，记「两次认不出，留原字」
    ]
    ok, why = basis_ok_ids(withu, events, "01", {})
    assert ok == {"a", "d"} and why == {"d": "两次认不出，留原字"}


def test_basis_checker_unreadable_db_returns_none(tmp_path, monkeypatch, capsys):
    """读不到中心库：basis_checker 返回 None（调用方一张也不关），有开卡但没 u 的返回恒假。"""
    from guji_manager.review import pending_items as P
    from guji_manager.review.settle_sync import close_basis_checker as basis_checker
    st = P.ItemStore(tmp_path / "items.jsonl", "tx", "01")
    P.reconcile(st, [{"cell": "1:1:1", "doc": {}}], src="pipeline", by="t", close_missing=False)
    for r in st.items.values():
        r["u"] = 7
    assert basis_checker(tmp_path, tmp_path, "tx", "01", st) is None
    assert "不关任何" in capsys.readouterr().err
    for r in st.items.values():
        r["u"] = None
    f = basis_checker(tmp_path, tmp_path, "tx", "01", st)
    assert f is not None and not any(f(r) for r in st.items.values())


def test_gone_cell_cards_close_unless_human(monkeypatch, tmp_path):
    """格已删（书文无此 u 且账里已退役）、没人裁的开卡：关并写明；格上有人裁／读者票的不关；书文或账读不到判不了、不关。"""
    from guji_manager.review import settle_sync as S
    from guji_manager.review import pending_items as P
    st = P.ItemStore(tmp_path / "items.jsonl", "tx", "01")
    P.reconcile(st, [{"cell": f"1:1:{i}", "doc": {}} for i in (1, 2, 3)], src="p", by="t", close_missing=False,
                us={"1:1:1": 11, "1:1:2": 12, "1:1:3": 13})
    ids = {r["cell"]: r["id"] for r in st.items.values()}
    monkeypatch.setattr(S, "_gone_u_sets", lambda *a: ({13}, {13}))           # u11、u12 书文和账里都没了
    events = [{"id": "e", "u": 12, "key": "01:1:1:2", "v": "confirm", "shape": "甲", "ts": "t", "lv": "human"}]
    monkeypatch.setattr(S, "load_events", lambda *a, **k: events)
    monkeypatch.setattr(S, "alias_map_for", lambda d: {})
    import guji_manager._cv as CV, guji_manager.datastore.connect as CN
    monkeypatch.setattr(CV, "central_marker", lambda ws: {"ws": "w"}, raising=False)
    monkeypatch.setattr(CN, "connect", lambda: object())
    hb = S.close_basis_checker(tmp_path, tmp_path, "tx", "01", st)
    by = {c: st.items[i] for c, i in ids.items()}
    assert hb(by["1:1:1"]) and hb.why[ids["1:1:1"]] == "格已删"        # 没人裁的已删格：关
    assert hb(by["1:1:2"])                                            # u12 有人裁 confirm＝有依据，本来就能关（不靠格已删）
    monkeypatch.setattr(S, "load_events", lambda *a, **k: [{**events[0], "v": "unrec", "shape": ""}])
    hb2 = S.close_basis_checker(tmp_path, tmp_path, "tx", "01", st)
    assert not hb2(by["1:1:2"]) and hb2.cat(by["1:1:2"]) == "格已删·有人裁（单列，不关）"    # 只答认不出：不算依据，有人裁所以格已删也不关
    monkeypatch.setattr(S, "_gone_u_sets", lambda *a: None)
    hb3 = S.close_basis_checker(tmp_path, tmp_path, "tx", "01", st)
    assert not hb3(by["1:1:1"])                                        # 书文／账读不到：判不了，不关
