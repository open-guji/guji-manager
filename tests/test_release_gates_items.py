"""resolve_pending：先由条目现拼待审单，没有条目文件才退回旧整张单（清理审计第 3 步，2026-11-29）。"""
from __future__ import annotations

import json

from guji_manager.ops import release_gates as RG
from guji_manager.review import pending_items as P


def _items(data, text_id, chap):
    st = P.ItemStore(P.items_path(data, text_id, chap), text_id, chap)
    P.reconcile(st, [{"cell": "3:1:2", "why": ["R02"]}], src="pipeline")
    st.save()


def test_resolve_pending_prefers_items_over_stale_sheet(tmp_path, monkeypatch):
    data = tmp_path / "data"
    lists = data / "feedback" / "lists"
    _items(data, "tbk0000000", "004")
    stale = lists / "proofing" / "tbk0000000" / "004.pending.json"
    stale.parent.mkdir(parents=True)
    stale.write_text(json.dumps({"cells": [{"cell": "9:9:9"}]}), encoding="utf-8")       # 旧的整张单：现已不更新
    monkeypatch.setattr(RG, "book_text_id", lambda b: "tbk0000000")
    monkeypatch.setattr(RG, "chapter_of", lambda b, c=None: c or "004")
    path, note = RG.resolve_pending(None, "vol04", "004", root=lists)
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert [c["cell"] for c in doc["cells"]] == ["3:1:2"]
    assert "条目现拼" in note and path != stale


def test_resolve_pending_falls_back_to_sheet_without_items(tmp_path, monkeypatch):
    lists = tmp_path / "data" / "feedback" / "lists"
    stale = lists / "proofing" / "tbk0000000" / "004.pending.json"
    stale.parent.mkdir(parents=True)
    stale.write_text(json.dumps({"cells": [{"cell": "9:9:9"}]}), encoding="utf-8")
    monkeypatch.setattr(RG, "book_text_id", lambda b: "tbk0000000")
    monkeypatch.setattr(RG, "chapter_of", lambda b, c=None: c or "004")
    path, _ = RG.resolve_pending(None, "vol04", "004", root=lists)
    assert path == stale


def test_pick2_never_released_and_zi_evidence():
    from guji_manager.collect import release_gate
    r = {"conf": "high", "pick2": True}
    assert release_gate("市", "市", "巿", r, {}, carve={}, groups={}) is not None
    r2 = {"conf": "mid"}      # 12-13：高置信 ref_gap 也放，zi 只在中低置信里算证据
    assert release_gate("槖", "", "", r2, {}, carve={}, groups={}, zi=("槖", 0.6, 0.3)) is None
    assert release_gate("槖", "", "", r2, {}, carve={}, groups={}, zi=("槖", 0.4, 0.3)) is not None
    assert release_gate("槖", "", "", r2, {}, carve={}, groups={}, zi=("槖", 0.6, 0.1)) is not None


def test_ref_simplified_hold_release_gate():
    """R05（CV4 12-17）：AI 字＝整理本简体字、库首位是繁体 → 硬拦；库首位也是它自己时要有看图路；非强简体字不管。"""
    from guji_manager.collect import release_gate
    r = {"conf": "high", "ab": ["实", "实"], "conf_ab": ["high", "high"]}
    why = release_gate("实", "實", "实", r, {})
    assert why and "参校本简体字" in why and "實" in why
    assert release_gate("實", "實", "实", {**r, "ab": ["實", "實"]}, {}) is None          # AI 字是繁体：不管
    rl = {"conf": "high", "ab": ["粮", "粮"], "conf_ab": ["high", "high"]}
    assert "没有看图路" in (release_gate("粮", "粮", "粮", rl, {}) or "")
    assert release_gate("粮", "粮", "粮", {**rl, "prompt_ver": "vis-o1"}, {}) is None      # 刻形本就是简俗写：看图认
    rh = {"conf": "high", "ab": ["黄", "黄"], "conf_ab": ["high", "high"]}
    assert "含义相同的异体对" in (release_gate("黄", "黃", "黄", rh, {}) or "")            # 不在强简体清单；但黄／黃 是登记异体对：文意只能拦不能放（用户 12-23 19:28 PST，GUJI-869；CV0 12-24 六对不凭文意落字）


def test_ref_simplified_hold_folds_book_codepoints():
    """CV3／ZM 12-17：殿本书层 codepoints 删→刪，AI 字＝整理本 删、库首位 刪 经码位表同字 → 不拦。"""
    from guji_manager.charnorm import CharNorm
    from guji_manager.collect import release_gate
    r = {"conf": "high", "ab": ["删", "删"], "conf_ab": ["high", "high"]}
    _w = release_gate("删", "刪", "删", r, {}) or ""
    assert "参校本简体字" in _w or "异体对" in _w          # 两道都拦（GUJI-869 登记异体对只拦不放）
    assert release_gate("删", "刪", "删", r, {}, CharNorm({"删": "刪"}).same) is None
