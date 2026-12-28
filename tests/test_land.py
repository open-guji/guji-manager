"""guji land：待审条目对账（没变不动，变了就地覆盖）与 pipeline --land 路由。"""
import copy
import json
import subprocess
from pathlib import Path

import pytest

from guji_manager import land
from guji_manager.review import pending_items as P
from guji_manager.steps import land_argv


def _cell(cell, why="R01", c="字"):
    return {"cell": cell, "why": why, "review": "pending", "c": c}


def _store(tmp_path, cells):
    s = P.ItemStore(tmp_path / "pending" / "tbk0000000" / "001.items.jsonl", "t", "001")
    P.reconcile(s, cells, src="seed")
    s.save()
    return P.ItemStore(s.path, "t", "001")


def test_unchanged_sheet_is_not_changed(tmp_path):
    st = _store(tmp_path, [_cell("1:1:1"), _cell("1:2:3")])
    res = land.plan_book(st, [_cell("1:1:1"), _cell("1:2:3")], src="land")
    assert not res["changed"] and res["不变"] == 2
    assert land.summarize(res).startswith("没变")


def test_changed_cell_overwritten_and_new_opened_missing_closed(tmp_path):
    st = _store(tmp_path, [_cell("1:1:1"), _cell("1:2:3"), _cell("2:1:1")])
    res = land.plan_book(st, [_cell("1:1:1"), _cell("1:2:3", why="R02"), _cell("9:9:9")], src="land", has_basis=lambda r: True)
    assert res["changed"]
    assert res["改"] == ["1:2:3"] and res["开"] == ["9:9:9"] and res["关"] == ["2:1:1"] and res["不变"] == 1
    assert len(st.pending) == 0          # plan 不动原 store


def test_resolved_not_reopened(tmp_path):
    st = _store(tmp_path, [_cell("1:1:1")])
    st.resolve("1:1:1", by="h")
    st.save()
    st = P.ItemStore(st.path, "t", "001")
    res = land.plan_book(st, [_cell("1:1:1")], src="land")
    assert not res["changed"] and res["保持已裁"] == ["1:1:1"]


def test_land_argv_routes_text_id_only_to_land():
    out = land_argv(["main-pipe", "vol05", "-w", "/ws", "--text-id", "tbk0000000", "--land", "--force"])
    assert out[:7] == ["land", "vol05", "-w", "/ws", "--text-id", "tbk0000000", "--run"]
    assert out[7:] == ["main-pipe", "vol05", "-w", "/ws", "--force"]


def test_land_skips_on_same_digest_and_flags_structural(tmp_path, monkeypatch):
    import guji_manager.datastore.workcopy as W
    monkeypatch.setattr(W, "data_dir", lambda ws: tmp_path / "data")
    ws = tmp_path / "ws"
    res = {"cells": [_cell("1:1:1")], "fps": {}, "digest": "d1"}
    r = land.land(ws, "vol05", text_id="tbk0000000", chapter="005", res=res, apply=False, by="x", digest="d1")
    assert r["changed"] and "开" in r["summary"]                  # 条目是空的 → 新开
    f = land.landed_path(ws, "vol05")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"digest": "d1"}), encoding="utf-8")
    r = land.land(ws, "vol05", text_id="tbk0000000", chapter="005", res=res, apply=False, by="x", digest="d1")
    assert r["skipped"] == "digest" and not r["changed"]


def test_apply_not_open_yet(tmp_path, monkeypatch):
    import pytest
    import guji_manager.datastore.workcopy as W
    monkeypatch.setattr(W, "data_dir", lambda ws: tmp_path / "data")
    with pytest.raises(SystemExit):
        land.land(tmp_path / "ws", "vol05", text_id="tbk0000000", chapter="005", res={"cells": [_cell("1:1:1")]}, apply=True, by="x")


def test_merge_recheck_and_read_recheck(tmp_path):
    from guji_manager import land_enrich as E
    f = tmp_path / "rc.tsv"
    f.write_text("格位\t说明\n# x\nvol05:1:1:1\t机器改判\tev1\t甲\t2026-11-01\n2:2:2\n", encoding="utf-8")
    rc = E.read_recheck(f, "vol05")
    assert rc["1:1:1"] == {"note": "机器改判", "prior": {"c": "甲", "id": "ev1", "ts": "2026-11-01"}}
    assert rc["2:2:2"] == {}
    out = E.merge_recheck([{"cell": "1:1:1"}, {"cell": "2:2:2"}, {"cell": "3:3:3"}], rc)
    assert out[0]["recheck"] and out[0]["note"] == "机器改判" and out[1]["recheck"] and "recheck" not in out[2]


def test_merge_cards_cv_keys_win():
    import pytest
    pytest.importorskip("cv2")
    from guji_manager import land_enrich as E
    out = E.merge_cards([{"cell": "1:1:1", "review": "pending", "img": {"s": "c1"}}],
                        {"1:1:1": {"cell": "1:1:1", "ctx": {"char": "甲", "margin": 0.5, "source": "x"}}})
    assert out[0]["img"] == {"s": "c1"} and out[0]["ctx"]["c"] == "甲"


def test_land_apply_route_flag():
    out = land_argv(["p", "vol05", "-w", "/ws", "--text-id", "tbk0000000", "--land-apply"])
    assert "--apply" in out and out.index("--apply") < out.index("--run")


def test_apply_seg_and_added_cells():
    from guji_manager import land_enrich as E
    rows = [{"格号": "1:1:1", "seg_kind": "clipped", "特征": "f1", "放行": "是", "通道": "machine"},
            {"格号": "2:2:2", "seg_kind": "clipped", "特征": "f2", "放行": "是", "通道": "human"},
            {"格号": "3:3:3", "seg_kind": "other", "特征": "", "放行": "是", "通道": "machine"},
            {"格号": "9:9:9", "seg_kind": "clipped", "特征": "f9", "放行": "否", "通道": "machine"}]
    kinds = ["clipped"]
    assert E.seg_added_cells(rows, kinds, {"9:9:9"}) == ["1:1:1"]
    out, tagged = E.apply_seg([{"cell": "1:1:1", "why": ["x"]}, {"cell": "9:9:9"}], rows, kinds, {"1:1:1"})
    assert out[0]["why"] == ["x", "seg_defect"] and out[0]["seg_kind"] == "clipped" and out[0]["src"] == "seg_selfcheck"
    assert out[1]["selfcheck_kind"] == "clipped" and tagged == 1


def test_strip_images_drops_img_ex_and_alt_glyph():
    from guji_manager import land_enrich as E
    cells = [{"cell": "1:1:1", "img": {"s": "c1"}, "ex": [{"s": "e"}], "alt": [{"c": "甲", "g": {"s": "a"}, "s": 0.5}]}]
    out = E.strip_images(cells)
    assert out == [{"cell": "1:1:1", "alt": [{"c": "甲", "s": 0.5}]}]
    assert "img" in cells[0]                                                  # 不改入参


def test_hand_added_cells_not_closed_and_detail(tmp_path):
    s = P.ItemStore(tmp_path / "pending" / "tbk0000000" / "001.items.jsonl", "t", "001")
    P.reconcile(s, [_cell("1:1:1")], src="pack:x")
    s.add("9:9:9", {"note": "手加"}, by="u", src="human:u")
    s.save()
    st = P.ItemStore(s.path, "t", "001")
    plan = land.plan_book(st, [_cell("1:1:1", why="R02")], src="land")
    assert "9:9:9" not in plan["关"] and plan["改"] == ["1:1:1"]
    rows = land.detail_rows(st, plan["_store"])
    assert [r["cell"] for r in rows] == ["1:1:1"] and rows[0]["doc_keys"] == "why"
    f = land.write_detail(tmp_path / "ws", "vol01", rows)
    assert f.read_text(encoding="utf-8").splitlines()[0].startswith("cell\taction")


def test_human_deduct_only_for_cells_without_item(tmp_path):
    st = _store(tmp_path, [_cell("1:1:1")])
    keep, drop = land.human_deduct(st, [_cell("1:1:1"), _cell("2:2:2"), {**_cell("3:3:3"), "recheck": True}], {"1:1:1", "2:2:2", "3:3:3"})
    assert [c["cell"] for c in keep] == ["1:1:1", "3:3:3"] and drop == ["2:2:2"]


def test_human_src_doc_untouched(tmp_path):
    s = P.ItemStore(tmp_path / "pending" / "tbk0000000" / "001.items.jsonl", "t", "001")
    s.add("5:5:5", {"note": "人写的备注"}, by="u", src="human:qtw-web")
    s.save()
    st = P.ItemStore(s.path, "t", "001")
    plan = land.plan_book(st, [{**_cell("5:5:5"), "note": "机器想改", "pending_reason": "R01"}], src="land")
    doc = plan["_store"].find("5:5:5")[0]["doc"]
    assert doc == {"note": "人写的备注"} or doc.get("note") == "人写的备注"
    assert "pending_reason" not in doc and plan["改"] == []


def test_resolved_reopen_on_image_change_marks_recheck(tmp_path):
    st = _store(tmp_path, [{**_cell("1:1:1")}])
    st2 = P.ItemStore(st.path, "t", "001")
    P.reconcile(st2, [_cell("1:1:1")], src="x", fps={"1:1:1": "aaa"})
    st2.resolve("1:1:1", by="h", event="ev9")
    st2.save()
    st3 = P.ItemStore(st.path, "t", "001")
    plan = land.plan_book(st3, [_cell("1:1:1")], src="land", fps={"1:1:1": "bbb"})
    assert plan["重开"] == [] and not plan["changed"]       # 指纹变不算图变：已裁保持已裁
    assert plan["_store"].find("1:1:1")[0]["state"] == "resolved"
    # 机器明确要求复审（recheck）才重开，带上原人裁
    plan = land.plan_book(st3, [{**_cell("1:1:1"), "recheck": True}], src="land", fps={"1:1:1": "bbb"})
    assert plan["重开"] == ["1:1:1"]
    d = plan["_store"].find("1:1:1")[0]["doc"]
    assert d["recheck"] is True


def test_apply_changes_only_syncs_items_and_writes_no_sheet(tmp_path, monkeypatch):
    """落地只存条目、只推条目文件：不再导整张单、不碰 pending.json。"""
    data = tmp_path / "data"
    items_p = P.items_path(data, "tbk0000000", "001")
    items_p.parent.mkdir(parents=True)
    st = P.ItemStore(items_p, "t", "001")
    P.reconcile(st, [_cell("1:1:1"), _cell("2:2:2")], src="seed")
    calls = []
    monkeypatch.setattr(land, "db_only", lambda ws, verb, paths, force=False: calls.append((verb, tuple(p.rsplit("/", 1)[-1] for p in paths))) or 0)
    out = land.apply_changes(tmp_path, "vol01", data=data, text_id="tbk0000000", chapter="001", work=st)
    assert out["synced"] and out["cells"] == 2
    assert calls == [("sync", (items_p.name,))]
    assert not P.sheet_path(data, "t", "001").exists()
    assert not (tmp_path / "reports" / "vol01" / "_land" / "needs_sync.json").exists()      # 推成就删标记


def test_apply_changes_sync_failure_keeps_marker(tmp_path, monkeypatch):
    import pytest
    data = tmp_path / "data"
    items_p = P.items_path(data, "tbk0000000", "001")
    items_p.parent.mkdir(parents=True)
    st = P.ItemStore(items_p, "t", "001")
    P.reconcile(st, [_cell("1:1:1")], src="seed")
    monkeypatch.setattr(land, "db_only", lambda *a, **k: 1)
    with pytest.raises(SystemExit):
        land.apply_changes(tmp_path, "vol01", data=data, text_id="tbk0000000", chapter="001", work=st)
    assert (tmp_path / "reports" / "vol01" / "_land" / "needs_sync.json").exists()


def test_alt_added_counts_as_change_and_digest_not_skipped(tmp_path, monkeypatch):
    """出单时没有相似字（空）→ 补了 audit alt（有）：doc 级改动里 alt 要算有变、要写；digest 不同不被整册跳过。"""
    st = _store(tmp_path, [_cell("1:1:1")])
    alt = [{"c": "柳", "s": 0.9}]
    plan = land.plan_book(st, [{**_cell("1:1:1"), "alt": alt}], src="land")
    assert plan["改"] == ["1:1:1"]
    assert land.alt_changed(st, plan["_store"], plan["改"]) == ["1:1:1"]
    # 没变 alt 时不算
    st2 = _store(tmp_path / "b", [{**_cell("1:1:1"), "alt": alt}])
    plan2 = land.plan_book(st2, [{**_cell("1:1:1"), "alt": alt, "why": "R02"}], src="land")
    assert land.alt_changed(st2, plan2["_store"], plan2["改"]) == []


def test_cands_only_change_counts_as_visible_change(tmp_path):
    """只有 cands/1 变了（alt 没动）：网站先读 cands，要算有变、要写（清理审计 3.1）。"""
    c1 = {"v": "cands/1", "by": "t", "top": 3, "list": [{"c": "柳"}]}
    st = _store(tmp_path, [{**_cell("1:1:1"), "cands": c1}])
    c2 = {**c1, "list": [{"c": "柳"}, {"c": "桺"}]}
    plan = land.plan_book(st, [{**_cell("1:1:1"), "cands": c2}], src="land")
    assert land.alt_changed(st, plan["_store"], plan["改"]) == ["1:1:1"]


def _char(cells):
    return {"version": "1", "pages": [{"page": 1, "columns": [{"cells": [{"a": a, "c": c, **({"lacuna": True} if c == "□" else {})} for a, c in cells]}]}]}


def test_text_plan_fills_blank_from_pack_and_keeps_human(tmp_path, monkeypatch):
    """包放行（含人裁放行）的字补进 book-text 的 □；人裁字与包冲突时保人裁；没变的不进计划。"""
    from guji_manager import land_text as T
    from guji_manager.swap import booktext as B
    old = _char([("1:1:1", "□"), ("1:1:2", "甲"), ("1:1:3", "乙")])
    new = _char([("1:1:1", "巿"), ("1:1:2", "甲"), ("1:1:3", "丙")])
    exp = tmp_path / "exp"
    exp.mkdir()
    (exp / "001.char.json").write_text(json.dumps(new), encoding="utf-8")
    monkeypatch.setattr(B, "_git", lambda *a, **k: "")
    monkeypatch.setattr(B, "_bt_dir", lambda repo, tid: tmp_path / "bt" / tid)
    monkeypatch.setattr(T, "_show_dev", lambda src, rel: old if rel.endswith(".char.json") else None)
    monkeypatch.setattr(B, "load_human", lambda book: {"1:1:3": "乙"})
    (tmp_path / "bt" / "t").mkdir(parents=True)
    plan = T.text_plan(tmp_path, "vol01", text_id="tbk0000000", book_text=tmp_path / "bt", pending={}, export=exp)
    got = {c[0]: c for c in plan["changes"]}
    assert got["1:1:1"][3] == "巿"                      # □ 补包字
    assert "1:1:2" not in got                           # 没变
    assert "1:1:3" not in got or got["1:1:3"][3] == "乙"   # 人裁最高，不被包改


def test_hand_cell_gets_alt_but_nothing_else(tmp_path):
    """手加格没有候选字：补 alt；doc 里别的键一律不碰（机器的 note／原因不覆盖）。"""
    s = P.ItemStore(tmp_path / "pending" / "tbk0000000" / "001.items.jsonl", "t", "001")
    s.add("5:5:5", {"note": "人写的备注"}, by="u", src="human:qtw-web")
    s.save()
    st = P.ItemStore(s.path, "t", "001")
    alt = [{"c": "柳", "s": 0.9}]
    plan = land.plan_book(st, [{**_cell("5:5:5"), "note": "机器想改", "alt": alt}], src="land")
    doc = plan["_store"].find("5:5:5")[0]["doc"]
    assert doc["alt"] == alt and doc["note"] == "人写的备注" and "pending_reason" not in doc
    assert land.alt_changed(st, plan["_store"], plan["改"]) == ["5:5:5"]


def test_load_cards_keys_by_bare_cell_and_old_alt_kept(tmp_path):
    """review.cards 出的卡只有 id（册:格号）：按裸格号存，land 才找得到；新判没算出 alt 就保留条目里原有的，不冲掉。"""
    from guji_manager import land_enrich as E
    d = tmp_path / "reports" / "vol19"
    d.mkdir(parents=True)
    (d / "vol19.cards.alt.json").write_text(json.dumps([{"id": "vol19:86:8:19", "alt": [{"c": "柳"}]}, {"id": "vol19:1:1:1", "cell": "1:1:1"}]), encoding="utf-8")
    cards = E.load_cards(tmp_path, "vol19")
    assert set(cards) == {"86:8:19", "1:1:1"}
    alt = [{"c": "柳", "s": 0.9}]
    st = _store(tmp_path, [{**_cell("1:1:1"), "alt": alt}])
    kept = land.keep_old_alt(st, [_cell("1:1:1")])
    assert kept[0]["alt"] == alt
    plan = land.plan_book(st, kept, src="land")
    assert not plan["改"]                                  # alt 没被冲掉：没变


def test_cands_overlay_reaches_item_doc_and_is_kept(tmp_path):
    """候选字线：`guji audit cands` 的 cards.cands.json 按裸格号并进卡 → merge_cards 带出 cands → 条目 doc；
    这次没现算 cands 时保留条目里原有的，不冲掉；坏文件当没有。"""
    from guji_manager import land_enrich as E
    d = tmp_path / "reports" / "vol19"
    d.mkdir(parents=True)
    (d / "vol19.cards.alt.json").write_text(json.dumps([{"id": "vol19:1:1:1", "cell": "1:1:1", "alt": [{"c": "柳"}]}, {"id": "vol19:2:2:2", "cell": "2:2:2"}]), encoding="utf-8")
    cands = {"v": "cands/1", "by": "t", "top": 2, "list": [{"c": "柳", "p": 0.5, "src": {"a": 1}}, {"c": "桺", "src": {"c": 1}}], "p_other": None}
    (d / "vol19.cards.cands.json").write_text(json.dumps([{"id": "vol19:1:1:1", "cell": "1:1:1", "cands": cands}, {"id": "vol19:9:9:9", "cands": cands}]), encoding="utf-8")
    cards = E.load_cards(tmp_path, "vol19")
    assert cards["1:1:1"]["cands"] == cands and "cands" not in cards["2:2:2"] and "9:9:9" not in cards   # 不在 alt 卡里的格不凭空多出
    cells = E.merge_cards([_cell("1:1:1"), _cell("2:2:2")], cards)
    assert cells[0]["cands"] == cands and "cands" not in cells[1]
    st = _store(tmp_path, [{**_cell("1:1:1"), "cands": cands}])
    kept = land.keep_old_alt(st, [_cell("1:1:1")])
    assert kept[0]["cands"] == cands
    plan = land.plan_book(st, kept, src="land")
    assert not plan["改"] and plan["_store"].find("1:1:1")[0]["doc"]["cands"] == cands
    fresh = land.plan_book(_store(tmp_path / "x", []), cells, src="land")
    assert fresh["_store"].find("1:1:1")[0]["doc"]["cands"] == cands          # 新开的条目 doc 带 cands
    (d / "vol19.cards.cands.json").write_text("{半截", encoding="utf-8")
    assert "cands" not in E.load_cards(tmp_path, "vol19")["1:1:1"]


def test_clean_book_cache_and_products(tmp_path):
    for d in ("cache/b1", "products/b1", "_packs/x/b1"):
        (tmp_path / d).mkdir(parents=True)
        (tmp_path / d / "f").write_bytes(b"1")
    land.clean_book(tmp_path, "b1")
    assert not (tmp_path / "cache/b1").exists() and not (tmp_path / "_packs/x/b1").exists()
    assert (tmp_path / "products/b1").exists()          # 默认不动 products
    land.clean_book(tmp_path, "b1", products=True)
    assert not (tmp_path / "products/b1").exists()


def test_alt_pending_bypasses_digest_skip(tmp_path, monkeypatch):
    monkeypatch.setattr(land, "hand_without_alt", lambda *a, **k: ["1:2:3"])
    res = {"cells": [{"cell": "1:2:3", "alt": ["x"]}]}
    assert land.alt_pending(tmp_path, "b", "t", "001", res)
    assert not land.alt_pending(tmp_path, "b", "t", "001", {"cells": [{"cell": "1:2:3"}]})


@pytest.mark.needs_disk
def test_ensure_alt_cards_reruns_for_card_without_alt(tmp_path, monkeypatch):
    ws = tmp_path
    f = ws / "reports" / "b" / "b.cards.alt.json"
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps([{"id": "b:1:2:3", "admit": True}]), encoding="utf-8")
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        if "audit" in cmd:                                   # 第二次（补拉后）才算出 alt
            if sum("audit" in c for c in calls) >= 2:
                f.write_text(json.dumps([{"id": "b:1:2:3", "admit": True, "alt": [{"c": "字"}]}]), encoding="utf-8")
        return type("R", (), {"returncode": 0})()

    monkeypatch.setattr(land.subprocess, "run", fake_run)
    monkeypatch.setattr(land, "run_killing", lambda cmd, env, timeout: (calls.append(cmd), True)[1])
    land.ensure_alt_cards(ws, "b", ["1:2:3"], None, need_alt=["1:2:3"])
    assert sum("audit" in c for c in calls) == 2 and any("source" in c for c in calls)
    assert land._E.load_cards(ws, "b")["1:2:3"].get("alt")
    calls.clear()
    land.ensure_alt_cards(ws, "b", ["1:2:3"], None, need_alt=["1:2:3"])   # 已有 alt：不再跑
    assert not calls


def test_resolved_recheck_cell_gets_alt_only(tmp_path):
    s = P.ItemStore(tmp_path / "pending" / "tbk0000000" / "001.items.jsonl", "t", "001")
    r = s.put(None, op="open", by="x", at="2026-11-01", id="pi_1", cell="1:2:3", fp="f", state="resolved",
              doc={"recheck": True, "review": "human"}, src="import:r11")
    s.save()
    s = P.ItemStore(s.path, "t", "001")
    out = P.reconcile(s, [{"cell": "1:2:3", "review": "pending", "alt": [{"c": "字"}]}], src="land:b", fps={"1:2:3": "f"})
    assert out["改"] == ["1:2:3"] and out["保持已裁"] == ["1:2:3"]
    it = s.find("1:2:3")[0]
    assert it["state"] == "resolved" and it["doc"]["alt"] and it["doc"]["review"] == "human"


def test_hand_resolved_recheck_not_reopened_and_restored(tmp_path):
    s = P.ItemStore(tmp_path / "pending" / "tbk0000000" / "001.items.jsonl", "t", "001")
    s.put(None, op="open", by="x", at="2026-11-01", id="pi_1", cell="1:2:3", fp="f", state="resolved",
          doc={"recheck": True, "review": "human"}, src="human:qtw-web")
    s.put(None, op="machine:doc+reopen", by="x", at="2026-11-01", id="pi_2", cell="1:2:4", fp="g", state="open",
          doc={"recheck": True, "review": "human"}, src="human:qtw-web")
    s.save()
    s = P.ItemStore(s.path, "t", "001")
    out = P.reconcile(s, [{"cell": "1:2:3", "review": "pending", "alt": [{"c": "字"}]}], src="land:b",
                      fps={"1:2:3": "f"}, keep_src=land.HAND_SRC, fp_reopen=False)
    assert out["重开"] == [] and s.find("1:2:3")[0]["state"] == "resolved"
    assert land.repair_reopened(s) == ["1:2:4"] and s.find("1:2:4")[0]["state"] == "resolved"


def test_zero_byte_state_files_are_ignored(tmp_path):
    f = tmp_path / "x" / "alt-tried.json"
    f.parent.mkdir()
    f.write_text("", encoding="utf-8")
    assert land.read_json(f, []) == []
    land.atomic_write(f, "[1]")
    assert land.read_json(f) == [1] and not list(f.parent.glob("*.tmp"))
    c = tmp_path / "reports" / "b" / "b.cards.alt.json"
    c.parent.mkdir(parents=True)
    c.write_text("", encoding="utf-8")
    assert land._E.load_cards(tmp_path, "b") == {}


def test_ensure_alt_cards_low_disk_and_warm_timeout(tmp_path, monkeypatch, capsys):
    f = tmp_path / "reports" / "b" / "b.cards.alt.json"
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps([{"id": "b:7:2:3", "admit": True}]), encoding="utf-8")
    calls = []

    def fake_run(cmd, **kw):
        return type("R", (), {"returncode": 1})()

    def fake_kill(cmd, env, timeout):
        calls.append(cmd)
        return "warm" not in cmd                       # warm 超时

    monkeypatch.setattr(land.subprocess, "run", fake_run)
    monkeypatch.setattr(land, "run_killing", fake_kill)
    monkeypatch.setattr(land, "MIN_FREE_GB", 10 ** 9)           # 盘不够：不补拉
    land.ensure_alt_cards(tmp_path, "b", ["7:2:3"], None, need_alt=["7:2:3"])
    assert not calls and "盘只剩" in capsys.readouterr().err
    monkeypatch.setattr(land, "MIN_FREE_GB", 0)                 # warm 超时：清楚报错、不抛，且只 warm 缺图的页
    land.ensure_alt_cards(tmp_path, "b", ["7:2:3"], None, need_alt=["7:2:3"])
    assert "超过" in capsys.readouterr().err
    w = [c for c in calls if "warm" in c][0]
    assert w[w.index("--pages") + 1] == "7"


def test_run_killing_kills_group(tmp_path):
    import sys
    import time
    t0 = time.time()
    ok = land.run_killing([sys.executable, "-c", "import time,subprocess,sys; subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)']); time.sleep(30)"], {}, 1)
    assert not ok and time.time() - t0 < 10


def test_default_text_id_from_workspace(tmp_path):
    import pytest
    from guji_manager.collect import default_text_id
    ws = tmp_path / "995ejelvk0-quan-tang-wen"
    ws.mkdir()
    assert default_text_id(ws) == "995ejelvk0"
    (ws / "workspace.yaml").write_text("text_id: abc1234567\n", encoding="utf-8")
    assert default_text_id(ws) == "abc1234567"
    other = tmp_path / "ws"
    other.mkdir()
    with pytest.raises(SystemExit):            # 取不到又不是殿本：不再悄悄按殿本（12-06）
        default_text_id(other)
    (other / "workspace.yaml").write_text("id: siku-zongmu\n", encoding="utf-8")
    assert default_text_id(other) == "96mid1ogzk"


def test_sync_fig_boxes_follows_rebased_cord():
    from guji_manager.formats import guji_char_cord as cc
    char = {"pages": [{"page": 158, "columns": [{"col": 4, "cells": [{"a": "158:4:19", "c": "□", "fig": "f1"}]}]}]}
    cord = {"pages": [{"page": 158, "cells": [{"a": "158:4:19", "box": [1039, 2106, 96, 117]}], "marks": []}]}
    fig = {"figures": [{"id": "f1", "kind": "inline", "page": 158, "box": [1039, 2107, 96, 117]}]}
    assert cc.sync_fig_boxes(char, cord, fig) == 1 and fig["figures"][0]["box"] == [1039, 2106, 96, 117]
    assert cc.sync_fig_boxes(char, cord, fig) == 0


def test_warm_if_cold_runs_parallel_warm_only_when_cache_empty(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(land, "run_killing", lambda cmd, env, timeout: (calls.append(cmd), True)[1])
    monkeypatch.setattr(land, "MIN_FREE_GB", 0)
    assert land.warm_if_cold(tmp_path, "b", jobs=4) is True
    w = calls[0]
    assert "warm" in w and w[w.index("--jobs") + 1] == "4" and w[w.index("--book") + 1] == "b"
    d = tmp_path / "cache" / "b"
    d.mkdir(parents=True)
    for i in range(25):
        (d / f"{i}.png").write_bytes(b"1")
    calls.clear()
    assert land.warm_if_cold(tmp_path, "b") is False and not calls


_NOTE = {"book": "b", "u": 7, "cell": "b:1:2:3", "cands": ["甲", "乙"],
         "trace": [{"level": "L2", "char": "甲", "conf": "high", "why": "文意", "status": "pending"}]}


def test_merge_cards_attaches_notes_by_book_u():
    from guji_manager import land_enrich as E
    from guji_manager.review.dian_trace import find_note  # noqa: F401
    idx = {("u", "b", 7): _NOTE}
    out = E.merge_cards([{"cell": "1:2:3", "review": "pending"}], {}, idx, {"1:2:3": 7}, "b")
    assert out[0]["ctx"]["c"] == "甲" and out[0]["ctx"]["src"] == "punct_llm"
    assert E.merge_cards([{"cell": "1:2:3"}], {}, idx, {"1:2:3": 8}, "b")[0].get("ctx") is None


def test_hand_item_backfills_ai_without_touching_other_keys(tmp_path):
    s = P.ItemStore(tmp_path / "pending" / "tbk0000000" / "001.items.jsonl", "t", "001")
    s.put(None, op="open", by="x", at="2026-11-01", id="pi_1", cell="1:2:3", fp="f", state="open",
          doc={"why": ["人工"], "review": "pending"}, src="human:qtw-web")
    s.save()
    s = P.ItemStore(s.path, "t", "001")
    P.reconcile(s, [{"cell": "1:2:3", "review": "pending", "why": ["机器"], "ai": {"s": "摘要"}, "dnote": "n"}],
                src="land:b", fps={"1:2:3": "f"}, keep_src=land.HAND_SRC, fp_reopen=False)
    d = s.find("1:2:3")[0]["doc"]
    assert d["ai"] == {"s": "摘要"} and d["dnote"] == "n" and d["why"] == ["人工"]


def test_attach_dian_finds_note_from_card_id(monkeypatch):
    from guji_manager.review import dian_attach as DA
    import guji_manager.u_stamp as U
    monkeypatch.setattr(U, "u_map", lambda book, ids: {i: 7 for i in ids})
    cards, n = DA.attach_dian([{"id": "b:1:2:3"}], {("u", "b", 7): _NOTE})
    assert n == 1 and cards[0]["dian"]["char"] == "甲"


def test_ai_summary_change_counts_as_changed_and_applies(tmp_path, monkeypatch):
    import guji_manager.datastore.workcopy as W
    monkeypatch.setattr(W, "data_dir", lambda ws: tmp_path / "data")
    ws = tmp_path / "ws"
    data = tmp_path / "data"
    s = P.ItemStore(P.items_path(data, "tbk0000000", "005"), "t", "005")
    P.reconcile(s, [_cell("1:1:1")], src="seed", fps={"1:1:1": "f"})
    s.save()
    cells = [{**_cell("1:1:1"), "ai": {"s": "摘要"}, "dnote": "n"}]
    r = land.land(ws, "vol05", text_id="tbk0000000", chapter="005", res={"cells": cells, "fps": {"1:1:1": "f"}, "digest": "d2"},
                  apply=False, by="x")
    assert r["changed"] and r["alt_changed"] == ["1:1:1"]


def test_refresh_export_uses_char_cord_args_like_from_pack(tmp_path, monkeypatch):
    """MJ 11-27：不走 `guji export format <册> -w …`（cv 0.9.7 把册后参数当 REMAINDER），
    改调本包导出器，参数同 republish.py from-pack：char-cord、--keys cv、dev 上的 --text-version、--meta、--prev-char。"""
    from guji_manager import land_text as T
    from guji_manager.swap import booktext as B
    bt = tmp_path / "bt"
    (bt / "Book" / "x").mkdir(parents=True)
    monkeypatch.setattr(B, "_git", lambda *a, **k: "")
    monkeypatch.setattr(B, "_bt_dir", lambda repo, tid: bt / "Book" / "x")
    idx = {"chapters": [{"n": 1, "file": "001", "text_version": "0.1.3"}]}
    dev_char = _char([("1:1:1", "甲")])
    monkeypatch.setattr(T, "_show_dev", lambda src, rel: idx if rel.endswith("index.json") else dev_char)
    monkeypatch.setattr(T, "export_meta", lambda book, d: (d / f"meta_{book}.json", (d / f"meta_{book}.json").write_text("{}"))[0])
    seen = {}

    def fake_run(cmd, env=None, timeout=None):
        seen["cmd"], seen["env"] = cmd, env
        out = Path(cmd[cmd.index("--out") + 1])
        (out / "001.char.json").write_text("{}", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(T.subprocess, "run", fake_run)
    ws = tmp_path / "ws"
    out = T.refresh_export(ws, "01", chapter="001", book_text=bt, text_id="tbk0000000")
    cmd = seen["cmd"]
    assert cmd[1:3] == ["-m", "guji_manager.output.guji_format_export"]
    assert "-w" not in cmd and "format" not in cmd[:4]
    got = dict(zip(cmd[3::2], cmd[4::2]))
    assert got["--book"] == "01" and got["--chapter"] == "001" and got["--out"] == str(out)
    assert got["--format"] == "char-cord" and got["--keys"] == "cv" and got["--text-version"] == "0.1.3"
    assert got["--meta"].endswith("meta_01.json")
    assert json.loads(Path(got["--prev-char"]).read_text(encoding="utf-8")) == dev_char
    assert seen["env"]["GUJI_WORKSPACE"] == str(ws)


def test_refresh_export_fails_when_no_char_even_if_exit_0(tmp_path, monkeypatch):
    """导出退出 0 却没出 char.json（老命令只出 pages）要停；旧导出目录先清掉，不能让旧 char.json 混过。"""
    import pytest
    from guji_manager import land_text as T
    from guji_manager.swap import booktext as B
    bt = tmp_path / "bt"
    (bt / "Book" / "x").mkdir(parents=True)
    monkeypatch.setattr(B, "_git", lambda *a, **k: "")
    monkeypatch.setattr(B, "_bt_dir", lambda repo, tid: bt / "Book" / "x")
    monkeypatch.setattr(T, "_show_dev", lambda src, rel: {"text_version": "0.1.0"} if rel.endswith("index.json") else None)
    monkeypatch.setattr(T, "export_meta", lambda book, d: d / "m.json")
    ws = tmp_path / "ws"
    stale = T.export_dir(ws, "01")
    stale.mkdir(parents=True)
    (stale / "001.char.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(T.subprocess, "run", lambda cmd, **k: subprocess.CompletedProcess(cmd, 0))
    with pytest.raises(SystemExit, match="没出 001.char.json"):
        T.refresh_export(ws, "01", chapter="001", book_text=bt, text_id="tbk0000000")


def test_dev_text_version_missing_stops(tmp_path, monkeypatch):
    import pytest
    from guji_manager import land_text as T
    from guji_manager.swap import booktext as B
    monkeypatch.setattr(B, "_bt_dir", lambda repo, tid: tmp_path / "Book" / "x")
    monkeypatch.setattr(T, "_show_dev", lambda src, rel: {"chapters": [{"n": 2, "text_version": "0.1.1"}]})
    with pytest.raises(SystemExit, match="没有 text_version"):
        T.dev_text_version(tmp_path, "x", "001")


def test_export_meta_non_dianben_from_book_config(tmp_path, monkeypatch):
    """非殿本没有 meta_<册>.json：按册配置现生成（同 republish.meta_file）。"""
    from types import SimpleNamespace
    from guji_manager import _cv, land_text as T
    monkeypatch.setattr(_cv, "cv_repo", lambda: tmp_path / "nocv", raising=False)
    monkeypatch.setattr(_cv, "volume_of", lambda b: SimpleNamespace(book_id="99k3i35yww", volume=1), raising=False)
    monkeypatch.setattr(T, "_book_dict", lambda b: {"book_title": "脈經", "book_edition": "x"})
    f = T.export_meta("01", tmp_path / "o")
    m = json.loads(f.read_text(encoding="utf-8"))["defaults"]
    assert m["book"] == {"id": "99k3i35yww", "title": "脈經", "edition": "x"}
    assert m["volume"] == {"index": 1, "cv_book": "01"}


def test_maybe_ensure_cands_gating(tmp_path, monkeypatch, capsys):
    """缺省自动：前置条件缺了跳过（不白等 40 分钟）、齐了才跑；--audit-cands 强制、--no-audit-cands 不跑。"""
    import argparse
    calls = []
    monkeypatch.setattr(land, "ensure_cands", lambda ws, book: calls.append(book) or True)
    ns = lambda **k: argparse.Namespace(audit_cands=False, no_audit_cands=False, **k)       # noqa: E731
    monkeypatch.setattr(land, "cands_prereqs_missing", lambda ws, book: "缺 CNN 权重")
    assert land.maybe_ensure_cands(tmp_path, "vol01", ns()) == "skipped" and calls == []
    assert "缺 CNN 权重" in capsys.readouterr().err
    assert land.maybe_ensure_cands(tmp_path, "vol01", argparse.Namespace(audit_cands=True, no_audit_cands=False)) == "forced" and calls == ["vol01"]
    monkeypatch.setattr(land, "cands_prereqs_missing", lambda ws, book: None)
    assert land.maybe_ensure_cands(tmp_path, "vol02", ns()) == "auto" and calls == ["vol01", "vol02"]
    assert land.maybe_ensure_cands(tmp_path, "vol03", argparse.Namespace(audit_cands=False, no_audit_cands=True)) == "off" and len(calls) == 2


def test_cands_prereqs_missing_cold_cache(tmp_path):
    """字块缓存是空的：直接说缺，不去 import 重模块。"""
    assert "字块缓存是空的" in land.cands_prereqs_missing(tmp_path, "vol01")


def test_human_deduct_union_old_behavior_without_u(tmp_path):
    """不传 u 的老调用：与旧口径逐位相同。"""
    st = _store(tmp_path, [_cell("1:1:1")])
    cells = [_cell("1:1:1"), _cell("2:2:2"), {**_cell("3:3:3"), "recheck": True}]
    a = land.human_deduct(st, cells, {"1:1:1", "2:2:2", "3:3:3"})
    b = land.human_deduct(st, cells, {"1:1:1", "2:2:2", "3:3:3"}, human_us=set(), us_of={})
    assert a == b


def test_human_deduct_union_u_hit_when_cell_key_misses(tmp_path):
    """人裁那边的格号没对上（human 里是别的号），但这一格的 u 在人裁格的 u 集合里：并集也扣，不新开。"""
    st = _store(tmp_path, [_cell("1:1:1")])
    keep, drop = land.human_deduct(st, [_cell("2:2:2")], {"9:9:9"}, human_us={77}, us_of={"2:2:2": 77})
    assert [c["cell"] for c in keep] == [] and drop == ["2:2:2"]
    keep, drop = land.human_deduct(st, [_cell("2:2:2")], {"9:9:9"}, human_us={88}, us_of={"2:2:2": 77})     # u 也对不上：不扣
    assert [c["cell"] for c in keep] == ["2:2:2"] and drop == []


def test_human_deduct_union_item_under_old_cell_same_u_is_not_new(tmp_path):
    """条目停在旧格号 2:2:1、同 u=5；新单里这格是 2:2:2（格号漂了）、人裁也在 2:2:2：已有条目（按 u 认），不能扣——
    扣了 reconcile 会把旧格号上的条目当「机器不再判待审」关掉。"""
    st = _store(tmp_path, [_cell("2:2:1")])
    for r in st.items.values():
        r["u"] = 5
    keep, drop = land.human_deduct(st, [_cell("2:2:2")], {"2:2:2"}, human_us={5}, us_of={"2:2:2": 5})
    assert [c["cell"] for c in keep] == ["2:2:2"] and drop == []
    keep, drop = land.human_deduct(st, [_cell("2:2:2")], {"2:2:2"})          # 旧口径（不带 u）：会误扣——这就是要补的洞
    assert [c["cell"] for c in keep] == [] and drop == ["2:2:2"]


def test_human_deduct_union_recheck_never_deducted(tmp_path):
    st = _store(tmp_path, [_cell("1:1:1")])
    keep, drop = land.human_deduct(st, [{**_cell("2:2:2"), "recheck": True}], {"2:2:2"}, human_us={7}, us_of={"2:2:2": 7})
    assert [c["cell"] for c in keep] == ["2:2:2"] and drop == []


def test_text_plan_reports_structure_change(tmp_path, monkeypatch):
    """包与 book-text 格号不同（增删格）：按格号自对自的计划看不出，计划带 structure，land --text-apply 要落（GM4 12-03 030 b14）。"""
    from guji_manager import land_text as T
    from guji_manager.swap import booktext as B
    old = _char([("1:1:1", "甲"), ("1:1:2", "乙"), ("1:1:3", "卜")])
    new = _char([("1:1:1", "甲"), ("1:1:2", "乙")])
    exp = tmp_path / "exp"
    exp.mkdir()
    (exp / "001.char.json").write_text(json.dumps(new), encoding="utf-8")
    monkeypatch.setattr(B, "_git", lambda *a, **k: "")
    monkeypatch.setattr(B, "_bt_dir", lambda repo, tid: tmp_path / "bt" / tid)
    monkeypatch.setattr(T, "_show_dev", lambda src, rel: old if rel.endswith(".char.json") else None)
    monkeypatch.setattr(B, "load_human", lambda book: {})
    (tmp_path / "bt" / "t").mkdir(parents=True)
    plan = T.text_plan(tmp_path, "vol01", text_id="tbk0000000", book_text=tmp_path / "bt", pending={}, export=exp)
    assert plan["n"] == 0 and plan["structure"] == 1
    assert land.text_left_status(plan) == "未落"
    assert land.text_left_status({**plan, "apply": {"status": "pushed"}}) is None
    assert land.text_left_status({"n": 0, "structure": 0}) is None
    assert land.text_left_status({"status": "blocked", "why": "没有 01.char.json"}).startswith("blocked：")   # 被拦不再静默当一致


def test_text_plan_half_jz_lacuna_needs_pending(tmp_path, monkeypatch):
    """单边夹注整段阙文（导出器只提示，GM4 12-03 全唐文 039:66:6:1a）：格在待审条目里照常计划，不在的拦下。"""
    from guji_manager import land_text as T
    from guji_manager.swap import booktext as B
    old = _char([("1:1:1", "甲"), ("1:1:2a", "□"), ("1:1:3", "乙")])
    new = _char([("1:1:1", "甲"), ("1:1:2a", "□"), ("1:1:3", "乙")])
    exp = tmp_path / "exp"
    exp.mkdir()
    (exp / "001.char.json").write_text(json.dumps(new), encoding="utf-8")
    monkeypatch.setattr(B, "_git", lambda *a, **k: "")
    monkeypatch.setattr(B, "_bt_dir", lambda repo, tid: tmp_path / "bt" / tid)
    monkeypatch.setattr(T, "_show_dev", lambda src, rel: old if rel.endswith(".char.json") else None)
    monkeypatch.setattr(B, "load_human", lambda book: {})
    (tmp_path / "bt" / "t").mkdir(parents=True)
    plan = T.text_plan(tmp_path, "vol01", text_id="tbk0000000", book_text=tmp_path / "bt", pending={}, export=exp)
    assert plan["status"] == "blocked" and "1:1:2a" in plan["why"]
    plan = T.text_plan(tmp_path, "vol01", text_id="tbk0000000", book_text=tmp_path / "bt", pending={"1:1:2a": {"cell": "1:1:2a"}}, export=exp)
    assert plan["status"] == "planned" and len(plan["half_jz_pending"]) == 1


def _pages_doc(pages):
    """{页: [(格, 字, u)]} → char；cord 同页同格给框。"""
    ch = {"version": "1", "u_max": 0, "pages": [{"page": p, "columns": [{"col": 1, "cells": [{"a": a, "c": c, "u": u} for a, c, u in cs]}]}
                                              for p, cs in pages.items()]}
    cd = {"pages": [{"page": p, "columns": [{"col": 1, "cells": [{"a": a, "box": [0, 0, 1, 1]} for a, _, _ in cs]}]} for p, cs in pages.items()]}
    return ch, cd


def test_restrict_export_only_pages(tmp_path, monkeypatch):
    """--only-pages（GM2 12-03 全唐文对齐 main 切分）：范围内页取包、范围外页整页换回 book-text 现行；旧 u 照留不算作废。"""
    from guji_manager import land_text as T
    from guji_manager.swap import booktext as B
    old_ch, old_cd = _pages_doc({1: [("1:1:1", "升", 1)], 2: [("2:1:1", "甲", 2), ("2:1:2", "乙", 3)]})
    new_ch, new_cd = _pages_doc({1: [("1:1:1", "𦫵", 1)], 2: [("2:1:1", "甲", 4)]})
    new_ch["u_retired"] = [{"u": 2, "gone": True}, {"u": 3, "gone": True}, {"u": 9, "gone": True}]
    new_ch["u_max"] = 4
    exp = tmp_path / "exp"
    exp.mkdir()
    (exp / "001.char.json").write_text(json.dumps(new_ch), encoding="utf-8")
    (exp / "001.cord.json").write_text(json.dumps(new_cd), encoding="utf-8")
    monkeypatch.setattr(B, "_bt_dir", lambda repo, tid: tmp_path / "bt" / tid)
    (tmp_path / "bt" / "t").mkdir(parents=True)
    monkeypatch.setattr(T, "_show_dev", lambda src, rel: old_ch if rel.endswith(".char.json") else old_cd)
    out = T.restrict_export(exp, book_text=tmp_path / "bt", text_id="tbk0000000", chapter="001", pages={2})
    ch = json.loads((out / "001.char.json").read_text(encoding="utf-8"))
    cells = {a: (x["c"], x["u"]) for a, x in B._chars(ch)}
    assert cells == {"1:1:1": ("升", 1), "2:1:1": ("甲", 4)}            # 第 1 页的异体差不落；第 2 页按包
    assert [r["u"] for r in ch["u_retired"]] == [2, 3, 9]
    cd = json.loads((out / "001.cord.json").read_text(encoding="utf-8"))
    assert [p["page"] for p in cd["pages"]] == [1, 2] and len(cd["pages"][1]["columns"][0]["cells"]) == 1
    out = T.restrict_export(exp, book_text=tmp_path / "bt", text_id="tbk0000000", chapter="001", pages={1})
    ch = json.loads((out / "001.char.json").read_text(encoding="utf-8"))
    assert {a: x["c"] for a, x in B._chars(ch)} == {"1:1:1": "𦫵", "2:1:1": "甲", "2:1:2": "乙"}
    assert [r["u"] for r in ch["u_retired"]] == [9]                      # 第 2 页旧 u 2、3 还在用
    assert json.loads((exp / "001.char.json").read_text(encoding="utf-8"))["pages"][1]["columns"][0]["cells"][0]["u"] == 4   # 原导出不动


def test_restrict_export_refuses_u_moved_across_pages(tmp_path, monkeypatch):
    import pytest
    from guji_manager import land_text as T
    from guji_manager.swap import booktext as B
    old_ch, old_cd = _pages_doc({1: [("1:1:1", "甲", 1)], 2: [("2:1:1", "乙", 2)]})
    new_ch, new_cd = _pages_doc({1: [("1:1:1", "甲", 1), ("1:1:2", "乙", 2)], 2: []})
    exp = tmp_path / "exp"
    exp.mkdir()
    (exp / "001.char.json").write_text(json.dumps(new_ch), encoding="utf-8")
    (exp / "001.cord.json").write_text(json.dumps(new_cd), encoding="utf-8")
    monkeypatch.setattr(B, "_bt_dir", lambda repo, tid: tmp_path / "bt" / tid)
    (tmp_path / "bt" / "t").mkdir(parents=True)
    monkeypatch.setattr(T, "_show_dev", lambda src, rel: old_ch if rel.endswith(".char.json") else old_cd)
    with pytest.raises(SystemExit, match="u2"):
        T.restrict_export(exp, book_text=tmp_path / "bt", text_id="tbk0000000", chapter="001", pages={1})


def test_parse_pages():
    from guji_manager import land_text as T
    assert T.parse_pages("176") == {176}
    assert T.parse_pages("47,80") == {47, 80}
    assert T.parse_pages("10-12，15") == {10, 11, 12, 15}


def _cols_doc(pages):
    """{页: {列: [(格, 字, u)]}} → char、cord（cord 格平铺、列框、记号带 col）。"""
    ch = {"version": "1", "u_max": 0, "pages": [{"page": p, "columns": [{"col": c, "cells": [{"a": a, "c": z, "u": u} for a, z, u in cs]}
                                                                        for c, cs in cols.items()]} for p, cols in pages.items()]}
    cd = {"pages": [{"page": p, "columns": [{"col": c, "box": [c, 0, 1, 9]} for c in cols],
                     "cells": [{"a": a, "box": [c, 0, 1, 1]} for c, cs in cols.items() for a, _, _ in cs],
                     "marks": [{"kind": "seal", "col": c, "box": [c, 0, 1, 1]} for c in cols]} for p, cols in pages.items()]}
    return ch, cd


def _restrict(tmp_path, monkeypatch, old, new, scope, retired=()):
    from guji_manager import land_text as T
    from guji_manager.swap import booktext as B
    old_ch, old_cd = _cols_doc(old)
    new_ch, new_cd = _cols_doc(new)
    new_ch["u_retired"] = [{"u": u, "gone": True} for u in retired]
    exp = tmp_path / "exp"
    exp.mkdir(exist_ok=True)
    (exp / "001.char.json").write_text(json.dumps(new_ch), encoding="utf-8")
    (exp / "001.cord.json").write_text(json.dumps(new_cd), encoding="utf-8")
    monkeypatch.setattr(B, "_bt_dir", lambda repo, tid: tmp_path / "bt" / tid)
    (tmp_path / "bt" / "t").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(T, "_show_dev", lambda src, rel: old_ch if rel.endswith(".char.json") else old_cd)
    out = T.restrict_export(exp, book_text=tmp_path / "bt", text_id="tbk0000000", chapter="001", pages=T.parse_scope(scope))
    return (json.loads((out / "001.char.json").read_text(encoding="utf-8")),
            json.loads((out / "001.cord.json").read_text(encoding="utf-8")))


def test_restrict_export_page_cols(tmp_path, monkeypatch):
    """--only-pages 12:2（GM2 12-04，脉经局部落钉）：这页只有第 2 列取包（重切多出一格），第 1 列和别页按 book-text 现行。"""
    from guji_manager.swap import booktext as B
    old = {12: {1: [("12:1:1", "升", 1)], 2: [("12:2:1", "之", 2)]}, 13: {1: [("13:1:1", "甲", 3)]}}
    new = {12: {1: [("12:1:1", "𦫵", 1)], 2: [("12:2:1", "之", 2), ("12:2:2", "在", 5)]}, 13: {1: [("13:1:1", "乙", 3)]}}
    ch, cd = _restrict(tmp_path, monkeypatch, old, new, "12:2", retired=(9,))
    assert {a: x["c"] for a, x in B._chars(ch)} == {"12:1:1": "升", "12:2:1": "之", "12:2:2": "在", "13:1:1": "甲"}
    assert [c["col"] for c in ch["pages"][0]["columns"]] == [1, 2]
    pg = cd["pages"][0]
    assert [x["a"] for x in pg["cells"]] == ["12:1:1", "12:2:1", "12:2:2"]
    assert [c["col"] for c in pg["columns"]] == [1, 2] and [m["col"] for m in pg["marks"]] == [1, 2]
    assert ch["u_max"] == 5 and [r["u"] for r in ch["u_retired"]] == [9]


def test_restrict_export_cols_keep_descending_order(tmp_path, monkeypatch):
    from guji_manager.swap import booktext as B
    old = {1: {3: [("1:3:1", "甲", 1)], 2: [("1:2:1", "乙", 2)], 1: [("1:1:1", "丙", 3)]}}
    new = {1: {3: [("1:3:1", "丁", 1)], 2: [("1:2:1", "戊", 2)], 1: [("1:1:1", "己", 3)]}}
    ch, cd = _restrict(tmp_path, monkeypatch, old, new, "1:2")
    assert [a for a, _ in B._chars(ch)] == ["1:3:1", "1:2:1", "1:1:1"]
    assert {a: x["c"] for a, x in B._chars(ch)} == {"1:3:1": "甲", "1:2:1": "戊", "1:1:1": "丙"}
    assert [x["a"] for x in cd["pages"][0]["cells"]] == ["1:3:1", "1:2:1", "1:1:1"]


def test_restrict_export_cols_refuses_u_moved_out(tmp_path, monkeypatch):
    """包把格从范围内列挪到范围外列（或反之）：拼出来 u 重复或丢，停。"""
    import pytest
    old = {1: {1: [("1:1:1", "甲", 1)], 2: [("1:2:1", "乙", 2), ("1:2:2", "丙", 3)]}}
    moved_in = {1: {1: [("1:1:1", "甲", 1)], 2: [("1:2:1", "乙", 2), ("1:2:2", "丙", 3), ("1:2:3", "甲", 1)]}}
    with pytest.raises(SystemExit, match="u1"):
        _restrict(tmp_path, monkeypatch, old, moved_in, "1:2")
    moved_out = {1: {1: [("1:1:1", "甲", 1), ("1:1:2", "丙", 3)], 2: [("1:2:1", "乙", 2)]}}
    with pytest.raises(SystemExit, match="u3"):
        _restrict(tmp_path, monkeypatch, old, moved_out, "1:2")


def test_parse_scope():
    from guji_manager import land_text as T
    assert T.parse_scope("12:12，13:8,54:6") == {12: {12}, 13: {8}, 54: {6}}
    assert T.parse_scope("10-11,12:3-4,12:7") == {10: None, 11: None, 12: {3, 4, 7}}
    assert T.parse_scope("12:3,12") == {12: None}
    assert T.parse_pages("12:3,47") == {12, 47}


def test_text_plan_pairs_by_u_shiji_15_238(tmp_path, monkeypatch):
    """史記 15:238（12-04）：重切后 4、6 列段首多切一空格位、格号整体 +1，u 跟着挪；字按 u 全对。
    以前计划按格号自对自，报 15 格 machine_change（照落会写错一格）；按 u 配格应 0 格要改，结构变动照报。"""
    from guji_manager import land_text as T
    from guji_manager.swap import booktext as B
    rows = [  # (book-text 格, u, 字, 现行包格)
        ("238:4:1", 48839, "祝", "238:4:2"), ("238:4:2", 48840, "犂", "238:4:3"), ("238:4:3", 48841, "協", "238:4:4"),
        ("238:4:4", 48842, "洽", "238:4:5"), ("238:4:5", 48843, "五", "238:4:6"), ("238:4:6", 48844, "年", "238:4:7"),
        ("238:4:18", 48845, "十", "238:4:18"), ("238:4:19", 48846, "二", "238:4:19"),
        ("238:6:4", 48859, "大", "238:6:5"), ("238:6:5", 48860, "餘", "238:6:6"), ("238:6:6", 48861, "四", "238:6:7"),
        ("238:6:7", 48862, "十", "238:6:8"), ("238:6:8", 48863, "六", "238:6:9"), ("238:6:13", 48864, "小", "238:6:14"),
        ("238:6:14", 48865, "餘", "238:6:15"), ("238:6:15", 48866, "十", "238:6:16"), ("238:6:16", 48867, "六", "238:6:17")]

    def doc(idx):
        cols: dict = {}
        for r in rows:
            cols.setdefault(int(r[idx].split(":")[1]), []).append({"a": r[idx], "c": r[2], "u": r[1]})
        return {"version": "1", "u_max": 55873,
                "pages": [{"page": 238, "columns": [{"col": c, "cells": cs} for c, cs in sorted(cols.items())]}]}

    old, new = doc(0), doc(3)
    exp = tmp_path / "exp"
    exp.mkdir()
    (exp / "15.char.json").write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(B, "_chapter", lambda book: "15")
    monkeypatch.setattr(B, "_git", lambda *a, **k: "")
    monkeypatch.setattr(B, "_bt_dir", lambda repo, tid: tmp_path / "bt" / tid)
    monkeypatch.setattr(T, "_show_dev", lambda src, rel: copy.deepcopy(old) if rel.endswith(".char.json") else None)
    monkeypatch.setattr(B, "load_human", lambda book: {})
    (tmp_path / "bt" / "t").mkdir(parents=True)
    plan = T.text_plan(tmp_path, "15", text_id="tbk0000000", book_text=tmp_path / "bt", pending={}, export=exp)
    assert plan["status"] == "planned" and plan["pair"] == "u"
    assert plan["n"] == 0, plan["changes"]               # 按格号比会报 238:4:2 犂→祝 等 15 格
    assert plan["structure"] == 15                       # 15 格改号（4:18/19 没动），落时走对照表

    # 包有格没 u、book-text 带 u：拦下，不退回按格号比
    for c in new["pages"][0]["columns"][0]["cells"]:
        c.pop("u")
    (exp / "15.char.json").write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
    plan = T.text_plan(tmp_path, "15", text_id="tbk0000000", book_text=tmp_path / "bt", pending={}, export=exp)
    assert plan["status"] == "blocked" and "u" in plan["why"]


def test_pending_in_scope_limits_first_choice_fill():
    from guji_manager import land_text as T
    pend = {"42:1:17": {"x": 1}, "42:2:3": {"x": 2}, "5:2:4": {"x": 3}, "18:8:1": {"x": 4}}
    assert set(T.pending_in_scope(pend, {42: {1}})) == {"42:1:17"}
    assert set(T.pending_in_scope(pend, {42: None, 5: {2}})) == {"42:1:17", "42:2:3", "5:2:4"}
    assert T.pending_in_scope(pend, None) is pend


def test_land_apply_refuses_without_glyph_db(tmp_path, monkeypatch):
    """land --apply 缺本机 glyph.db 时拒落（否则字类待审被默默标成 C01 stage_missing）；只出计划或设放行变量照旧。"""
    import inspect
    from guji_manager import land
    src = inspect.getsource(land.prepare)
    assert "land_allow_no_glyphdb" in src and "SystemExit" in src


def _text_plan_with_rulings(tmp_path, monkeypatch, nonuser):
    from guji_manager import land_text as T
    from guji_manager.swap import booktext as B
    old = _char([("1:1:1", "甲"), ("1:1:2", "乙")])
    new = _char([("1:1:1", "甲"), ("1:1:2", "丙")])
    exp = tmp_path / "exp"
    exp.mkdir()
    (exp / "001.char.json").write_text(json.dumps(new), encoding="utf-8")
    monkeypatch.setattr(B, "_git", lambda *a, **k: "")
    monkeypatch.setattr(B, "_bt_dir", lambda repo, tid: tmp_path / "bt" / tid)
    monkeypatch.setattr(T, "_show_dev", lambda src, rel: old if rel.endswith(".char.json") else None)
    monkeypatch.setattr(B, "load_human", lambda book: {})

    def fake_hold(ws_id, book, old_char, client=None, report=None):
        if report is not None:
            report["nonuser"] = {"1:1:2"} if nonuser else set()
        return {"1:1:2": "丙"}
    monkeypatch.setattr(B, "load_ai_hold", fake_hold)
    (tmp_path / "bt" / "t").mkdir(parents=True)
    return T.text_plan(tmp_path, "vol01", text_id="tbk0000000", book_text=tmp_path / "bt", pending={}, export=exp)


def test_text_plan_ruling_needs_user(tmp_path, monkeypatch):
    """保现字门（CV0 12-24）：land --text 也一样——包字＝裁定字但依据不是用户本人（读者票／AI／会员），书文有实字不改；用户本人裁定照改。"""
    plan = _text_plan_with_rulings(tmp_path, monkeypatch, nonuser=True)
    assert "1:1:2" not in {c[0] for c in plan["changes"]}
    plan2 = _text_plan_with_rulings(tmp_path / "u", monkeypatch, nonuser=False) if (tmp_path / "u").mkdir() is None else None
    assert {c[0]: c[3] for c in plan2["changes"]}.get("1:1:2") == "丙"


def test_text_plan_flags_unread_rulings(tmp_path, monkeypatch):
    """读不到逐格裁定（返回 None／令牌缺）：计划带 rulings_unread，land 不拿去落；读到空裁定（这册确实没有）不算。"""
    from guji_manager import land_text as T
    from guji_manager.swap import booktext as B
    old = _char([("1:1:1", "甲")])
    exp = tmp_path / "exp"
    exp.mkdir()
    (exp / "001.char.json").write_text(json.dumps(old), encoding="utf-8")
    monkeypatch.setattr(B, "_git", lambda *a, **k: "")
    monkeypatch.setattr(B, "_bt_dir", lambda repo, tid: tmp_path / "bt" / tid)
    monkeypatch.setattr(T, "_show_dev", lambda src, rel: old if rel.endswith(".char.json") else None)
    monkeypatch.setattr(B, "load_human", lambda book: {})
    (tmp_path / "bt" / "t").mkdir(parents=True)
    monkeypatch.setattr(B, "load_ai_hold", lambda *a, **k: None)
    assert T.text_plan(tmp_path, "vol01", text_id="tbk0000000", book_text=tmp_path / "bt", pending={}, export=exp)["rulings_unread"] is True
    monkeypatch.setattr(B, "load_ai_hold", lambda *a, **k: {})
    assert T.text_plan(tmp_path, "vol01", text_id="tbk0000000", book_text=tmp_path / "bt", pending={}, export=exp)["rulings_unread"] is False


def test_plan_book_keep_blank_and_skip_close(tmp_path):
    """书文仍是 □ 的格卡不关；close_missing=False（书文读不到）整步不关（GM2 12-25）。"""
    st = P.ItemStore(tmp_path / "1.items.jsonl", "bk", "1")
    land.plan_book(st, [_cell("1:1:1"), _cell("1:2:3")], src="land")["_store"].save()
    st = P.ItemStore(tmp_path / "1.items.jsonl", "bk", "1")
    r = land.plan_book(st, [], src="land", keep_blank=frozenset({"1:1:1"}), has_basis=lambda r: True)
    assert r["关"] == ["1:2:3"] and r["留（书文仍□）"] == ["1:1:1"]
    assert land.plan_book(st, [], src="land", close_missing=False)["关"] == []


def test_warm_jobs_explicit_and_bounds(monkeypatch):
    assert land.warm_jobs(3) == 3
    monkeypatch.setattr(land.os, "cpu_count", lambda: 8)
    assert 1 <= land.warm_jobs() <= 8


def test_ensure_alt_cards_warm_passes_jobs(tmp_path, monkeypatch):
    """GM2 12-28：补拉后的 cache warm 要带 --jobs（康熙 04 单进程逐页 108 分钟）。"""
    calls = []
    monkeypatch.setattr(land, "run_killing", lambda cmd, env, timeout: (calls.append(cmd), True)[1])
    monkeypatch.setattr(land.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 1})())
    monkeypatch.setattr(land, "MIN_FREE_GB", 0)
    land.ensure_alt_cards(tmp_path, "b", ["7:2:3"], None, need_alt=["7:2:3"])
    w = [c for c in calls if "warm" in c]
    assert w and "--jobs" in w[0]


def test_warm_incomplete_blocks_land_and_resumes(tmp_path, monkeypatch):
    import json
    import pytest
    d = tmp_path / "cache" / "b"
    d.mkdir(parents=True)
    for i in range(25):
        (d / f"{i}.png").write_bytes(b"1")
    (d / "_warm_progress.json").write_text(json.dumps({"total": 10, "done": {"1": "x"}}), encoding="utf-8")
    assert land.warm_incomplete(tmp_path, "b") is True
    calls = []
    monkeypatch.setattr(land, "run_killing", lambda cmd, env, timeout: (calls.append(cmd), False)[1])   # 超时
    monkeypatch.setattr(land, "MIN_FREE_GB", 0)
    with pytest.raises(SystemExit) as e:
        land.warm_if_cold(tmp_path, "b", jobs=2)
    assert e.value.code == 3 and len(calls) == 1                     # 缓存不空也要接着热；超时就退出，不另起一轮
    (d / "_warm_progress.json").write_text(json.dumps({"total": 2, "done": {"1": "x", "2": "y"}}), encoding="utf-8")
    assert land.warm_incomplete(tmp_path, "b") is False
