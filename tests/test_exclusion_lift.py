"""排除失效名单（cv 重放、换包护真字）：现算内容、写出格式与 cv 读口对得上。"""
import json
from datetime import datetime, timezone
from types import SimpleNamespace as NS

from guji_manager.feedback import exclusion_lift as L
from tests.test_figure_cells_guard import _patch, _row


def test_build_lift_lists_skipped_cells_with_u_and_why(monkeypatch, tmp_path):
    k1, k2 = "022:146:5:12", "022:146:5:13"
    ex = tmp_path / "crop_exclusions.jsonl"
    ex.write_text("x\n", encoding="utf-8")
    _patch(monkeypatch, {k1: _row(unk="无法识别"), k2: _row(unk="无法识别")},
           [NS(kind="confirm", payload={"v": "figure", "unk": "无法识别"}, target=NS(key=k1, anchor={"u": 77}), ts="1", id="a", level="human", actor="user", seq=1)])
    doc = L.build_lift(ex, books=["022"], text_reader=lambda b: ((lambda k, u=None: "䴬"), None),
                       now=datetime(2026, 12, 28, 16, 0, tzinfo=timezone.utc))
    assert doc["schema"] == 1 and doc["made_at"] == "2026-12-28T16:00:00Z" and len(doc["exclusions_sha256"]) == 64
    by = {c["id"]: c for c in doc["cells"]}
    assert by[k1] == {"id": k1, "u": 77, "why": "text_char"}
    assert by[k2]["u"] is None                                  # 老事件没带 u：cv 对不上、照旧排除，summary 单列
    assert "没有 u" in L.summary(doc)


def test_unreadable_text_is_lifted_too(monkeypatch, tmp_path):
    k = "022:146:5:12"
    ex = tmp_path / "e.jsonl"
    ex.write_text("x\n", encoding="utf-8")
    _patch(monkeypatch, {k: _row(unk="无法识别")}, [])

    def bad(key, u=None):
        raise OSError("读不到")
    doc = L.build_lift(ex, books=["022"], text_reader=lambda b: (bad, OSError("读不到")))
    assert [c["why"] for c in doc["cells"]] == ["unreadable"]   # 宁停不改：读不出也放开，保留包里原字


def test_write_roundtrip(tmp_path):
    ex = tmp_path / "crop_exclusions.jsonl"
    ex.write_text("x\n", encoding="utf-8")
    doc = {"schema": 1, "made_at": "2026-12-28T16:00:00Z", "exclusions_sha256": "a" * 64, "cells": []}
    p = L.write_lift(doc, ex)
    assert p.name == "exclusion_lift.json" and json.loads(p.read_text(encoding="utf-8")) == doc


def test_missing_exclusion_file_refuses(tmp_path):
    import pytest
    with pytest.raises(RuntimeError):
        L.build_lift(tmp_path / "nope.jsonl", books=["022"], text_reader=lambda b: ((lambda k, u=None: ""), None))


def test_unreadable_event_log_stops_instead_of_empty(monkeypatch, tmp_path):
    import pytest
    from guji_manager.feedback import figures as F
    import guji_manager._cv as cv
    ex = tmp_path / "e.jsonl"
    ex.write_text("x\n", encoding="utf-8")
    _patch(monkeypatch, {"022:1:1:1": _row(unk="无法识别")}, [])

    def boom(log):
        raise FileNotFoundError("events")
    monkeypatch.setattr(cv, "iter_events_readonly", boom, raising=False)
    with pytest.raises(F.FigureLogUnreadable):
        F.figure_cells("022", text_char_of=lambda k, u=None: "䴬")
    _patch(monkeypatch, {}, [])                      # 这册名单里没有图片格行：确实没有事件的新书照常
    monkeypatch.setattr(cv, "iter_events_readonly", boom, raising=False)
    assert F.figure_cells("022") == {}


def test_no_prev_char_refused_when_book_text_exists(monkeypatch):
    import pytest
    from guji_manager.feedback import figures as F
    monkeypatch.setattr("guji_manager.uid.booktext.load_raw", lambda b, *a, **k: ({"pages": []}, None, "p"))
    with pytest.raises(SystemExit):
        F.book_text_reader("022", no_prev_char=True)
    monkeypatch.setattr("guji_manager.uid.booktext.load_raw", lambda b, *a, **k: None)
    tc, err = F.book_text_reader("022", no_prev_char=True)          # 首次出册才可用
    assert err is None and tc("022:1:1:1") == ""


def test_non_figure_rows_on_real_text_are_lifted(monkeypatch, tmp_path):
    """后汉书 142 格版心列（规则行 not_text）、damaged／crop_defect／not_a_char 人裁行：书文现为真字就放开，不静默变 □（总管 12-28）。"""
    ex = tmp_path / "e.jsonl"
    ex.write_text("x\n", encoding="utf-8")
    rows = {"01:119:1:1": {"reason": "not_text", "origin": "rule", "evidence": ["not_text"]},
            "01:119:1:2": {"reason": "not_text", "origin": "rule", "evidence": ["not_text"]},
            "01:5:1:1": {"reason": "damaged", "origin": "human", "evidence": ["damaged"]},
            "01:6:1:1": {"reason": "crop_defect", "origin": "pipeline-suspect", "evidence": []}}
    _patch(monkeypatch, rows, [])
    tc = lambda k, u=None: ""
    tc.chars, tc.u_by_a = {"119:1:1": "欽", "119:1:2": "□", "5:1:1": "内", "6:1:1": "字"}, {"119:1:1": 6251, "5:1:1": 9}
    doc = L.build_lift(ex, books=["01"], text_reader=lambda b: (tc, None))
    by = {c["id"]: c for c in doc["cells"]}
    assert by["01:119:1:1"] == {"id": "01:119:1:1", "u": 6251, "why": "text_char_other"}
    assert by["01:5:1:1"]["why"] == "text_char_other"
    assert "01:119:1:2" not in by and "01:6:1:1" not in by      # 书文是 □ 的、重放不排除的来源（pipeline-suspect）不放


def test_blank_ok_table_wins_over_lift(monkeypatch, tmp_path):
    """允许变空表（swap_blank_ok，用户逐格看过图点名，如脉经 1 u9853）优先：书文有真字也不放开，照旧排除，清单单列。"""
    ex = tmp_path / "e.jsonl"
    ex.write_text("x\n", encoding="utf-8")
    rows = {"01:5:1:1": {"reason": "not_a_char", "origin": "human", "evidence": ["not_text"]},
            "01:5:1:2": {"reason": "damaged", "origin": "human", "evidence": ["damaged"]}}
    _patch(monkeypatch, rows, [])
    tc = lambda k, u=None: ""
    tc.chars, tc.u_by_a = {"5:1:1": "頭", "5:1:2": "内"}, {"5:1:1": 9853, "5:1:2": 9}
    doc = L.build_lift(ex, books=["01"], text_reader=lambda b: (tc, None), blank_ok={9853: "用户逐格看图判无字"})
    assert [c["id"] for c in doc["cells"]] == ["01:5:1:2"] and doc["allowed_blank"] == ["01:5:1:1"]
    assert "允许变空表" in L.summary(doc)


def test_pipeline_gate_rows_lifted_and_pua_described_protected(monkeypatch, tmp_path):
    """三国志 pipeline 来源 365 格版心等：不按来源挑；用户写了部件描述但书文是私用区组字的认不出也护住；老事件没 u 用书文现 u 补。"""
    ex = tmp_path / "e.jsonl"
    ex.write_text("x\n", encoding="utf-8")
    rows = {"13:99:1:1": {"reason": "not_text", "origin": "pipeline", "evidence": ["not_text"]},
            "13:99:1:2": {"reason": "crop_defect", "origin": "gate", "evidence": []},
            "13:99:1:3": {"reason": "crop_defect", "origin": "pipeline-suspect", "evidence": []},
            "13:77:9:15": {"reason": "figure", "origin": "human", "evidence": ["figure", "unk=左王右旦"]}}
    _patch(monkeypatch, rows, [NS(kind="confirm", payload={"v": "figure", "unk": "左王右旦"}, target=NS(key="13:77:9:15", anchor={}), ts="1", id="a", level="human", actor="user", seq=1)])
    pua = chr(0x10C000)
    tc = lambda k, u=None: pua
    tc.chars, tc.u_by_a = {"99:1:1": "欽", "99:1:2": "定", "99:1:3": "四", "77:9:15": pua}, {"99:1:1": 1, "99:1:2": 2, "77:9:15": 12862}
    doc = L.build_lift(ex, books=["13"], text_reader=lambda b: (tc, None), blank_ok={})
    by = {c["id"]: c for c in doc["cells"]}
    assert set(by) == {"13:99:1:1", "13:99:1:2", "13:77:9:15"}          # pipeline-suspect 重放不排除，不在内
    assert by["13:77:9:15"] == {"id": "13:77:9:15", "u": 12862, "why": "pua_char"}


def test_real_char_uses_shared_judgement(monkeypatch, tmp_path):
    """是不是真字统一用 real_char：私用区造字、○ 阙文记号算真字，□〓▣ 和空白才是占位。"""
    ex = tmp_path / "e.jsonl"
    ex.write_text("x\n", encoding="utf-8")
    rows = {f"01:5:1:{i}": {"reason": "not_text", "origin": "rule", "evidence": ["not_text"]} for i in range(1, 6)}
    _patch(monkeypatch, rows, [])
    tc = lambda k, u=None: ""
    tc.chars = {"5:1:1": chr(0x10C000), "5:1:2": "○", "5:1:3": "□", "5:1:4": "〓", "5:1:5": " "}
    tc.u_by_a = {}
    doc = L.build_lift(ex, books=["01"], text_reader=lambda b: (tc, None), blank_ok={})
    assert sorted(c["id"] for c in doc["cells"]) == ["01:5:1:1", "01:5:1:2"]


def test_blank_ok_is_per_volume_not_leaking_to_other_volumes(monkeypatch, tmp_path):
    """允许表按册：01 册 u9853 在表里，02 册同号 u9853 不在表里——02 册的格要照放开，且 01 册先放开的格不被 02 册的表误删。"""
    import guji_manager.feedback.exclusion_lift as M
    ex = tmp_path / "e.jsonl"
    ex.write_text("x\n", encoding="utf-8")
    rows = {"01:5:1:1": {"reason": "not_text", "origin": "rule", "evidence": []}, "02:5:1:1": {"reason": "not_text", "origin": "rule", "evidence": []}}
    _patch(monkeypatch, rows, [])
    tcs = {}
    for v in ("01", "02"):
        t = (lambda k, u=None: "")
        t.chars, t.u_by_a = {"5:1:1": "頭"}, {"5:1:1": 9853}
        tcs[v] = t
    monkeypatch.setattr(M, "_allowed_blank", lambda ids, vol: {9853: "x"} if str(vol).lstrip("0") == "2" else {})
    doc = L.build_lift(ex, books=["01", "02"], text_reader=lambda b: (tcs[b], None))
    assert [c["id"] for c in doc["cells"]] == ["01:5:1:1"] and doc["allowed_blank"] == ["02:5:1:1"]


def test_pua_described_cell_without_event_u_uses_book_text_u(monkeypatch, tmp_path):
    """全唐文 007 u12862：用户写了部件描述、老事件没 u；书文是私用区组字——按格号取书文现 u 后读到字，要护住。"""
    ex = tmp_path / "e.jsonl"
    ex.write_text("x\n", encoding="utf-8")
    rows = {"07:77:9:15": {"reason": "figure", "origin": "human", "evidence": ["figure", "unk=左王右旦"]}}
    _patch(monkeypatch, rows, [NS(kind="confirm", payload={"v": "figure", "unk": "左王右旦"}, target=NS(key="07:77:9:15", anchor={}), ts="1", id="a", level="human", actor="user", seq=1)])
    pua = chr(0x10C000)
    by_u = {12862: pua}
    tc = lambda k, u=None: by_u.get(u)               # 书有身份账：只按 u 找，没 u 读不出（与 book_text_reader 同）
    tc.chars, tc.u_by_a = {"77:9:15": pua}, {"77:9:15": 12862}
    doc = L.build_lift(ex, books=["07"], text_reader=lambda b: (tc, None), blank_ok={})
    assert doc["cells"] == [{"id": "07:77:9:15", "u": 12862, "why": "pua_char"}]


def test_unreadable_book_text_stops_when_non_figure_rows_exist(monkeypatch, tmp_path):
    """书文读不出（缺账／缺工作区配置）而名单有人裁／规则行：停下，不当放出 0 格（殿本，GM4 12-28）。"""
    import pytest
    ex = tmp_path / "e.jsonl"
    ex.write_text("x\n", encoding="utf-8")
    _patch(monkeypatch, {"01:5:1:1": {"reason": "crop_defect", "origin": "human", "evidence": []}}, [])
    tc = lambda k, u=None: ""
    with pytest.raises(RuntimeError, match="读不到书文现字"):
        L.build_lift(ex, books=["01"], text_reader=lambda b: (tc, FileNotFoundError("workspace.yaml")), blank_ok={})
    # 只有图片格行的册：照旧走「读不出也放开、保留包里原字」，不停
    _patch(monkeypatch, {"01:5:1:1": _row(unk="无法识别")}, [])
    def bad(k, u=None):
        raise FileNotFoundError("x")
    doc = L.build_lift(ex, books=["01"], text_reader=lambda b: (bad, FileNotFoundError("x")), blank_ok={})
    assert [c["why"] for c in doc["cells"]] == ["unreadable"]
