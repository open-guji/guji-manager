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
