"""文意＋字形通道（basis=glyph_wenyi，用户 12-23）：文意高把握、两次分开看图同字才放。"""
import pytest

from guji_manager import near_pairs
from guji_manager.ai_hold import jiazhu_ai_allowed
from guji_manager.release_write_guard import check_event, glyph_wenyi_problem

OK = {"v": "confirm", "level": "ai", "basis": "glyph_wenyi", "shape": "矢", "machine": "失", "ref": "失", "cand": "天失矢",
      "wenyi": {"char": "矢", "conf": "high"}, "vision_reads": [{"by": "a", "char": "矢"}, {"by": "b", "char": "矢"}],
      "ctx": {"L": "大射儀曰賓之弓", "R": "與中籌豐"}}


class _T:
    key = "73:64:8:16"
    book = "73"
    anchor = {"u": 10660}


class _E:
    target = _T

    def __init__(self, p):
        self.payload = p




@pytest.fixture(autouse=True)
def _variants(monkeypatch):
    monkeypatch.setattr(near_pairs, "registry_variant_pairs", lambda: frozenset({frozenset("户戸")}))


@pytest.fixture
def _canon(monkeypatch):
    from guji_manager import release_write_guard as g
    monkeypatch.setattr(g, "canon_release", lambda c, *a, **k: c)


def test_high_wenyi_passes_without_vision():
    assert glyph_wenyi_problem(OK) is None
    assert glyph_wenyi_problem({**OK, "vision_reads": []}) is None   # 看图不算依据：不要求看图


@pytest.mark.parametrize("change,word", [
    ({"vision_reads": [{"by": "a", "char": "矢"}, {"by": "b", "char": "失"}]}, "不一致"),
    ({"wenyi": {"char": "矢", "conf": "mid"}}, "高把握"),
    ({"wenyi": {"char": "失", "conf": "high"}}, "高把握"),
    ({"ctx": {"L": "□", "R": "與"}}, "上下文"),
])
def test_missing_evidence_blocks(change, word):
    assert word in glyph_wenyi_problem({**OK, **change})


def test_variant_pair_blocks():
    p = {**OK, "shape": "户", "machine": "戸", "ref": "", "wenyi": {"char": "户", "conf": "high"},
         "vision_reads": [{"by": "a", "char": "户"}, {"by": "b", "char": "户"}]}
    assert "异体" in glyph_wenyi_problem(p)


def test_guard_no_longer_skips_look_at_image_hold(_canon):
    hold = lambda *a: "须看图"  # noqa: E731
    assert "须看图" == check_event(_E(OK), norm=None, u_of=lambda k: 10660, hold=hold)
    assert "须看图" == check_event(_E({**OK, "basis": "other"}), norm=None, u_of=lambda k: 10660, hold=hold)
    assert "疑串格" in check_event(_E(OK), norm=None, u_of=lambda k: 1, hold=None)
    assert "候选" in check_event(_E({**OK, "cand": "天失"}), norm=None, u_of=lambda k: 10660, hold=None)


def test_half_cell_gate_closes_glyph_wenyi_channel():
    """12-27：夹注不再走 glyph_wenyi（看图不算依据）；只走 §25（整理本同字＋basis=wenyi_2lu 两路 high）。"""
    assert not jiazhu_ai_allowed("矢", OK)[0]
    assert not jiazhu_ai_allowed("矢", {**OK, "ref": "矢"})[0]


S25 = {**{k: v for k, v in OK.items() if k not in ("basis", "vision_reads", "wenyi")}, "ref": "矢", "basis": "wenyi_2lu",
       "routes": [{"char": "矢", "conf": "high", "model": "claude-sonnet-5-5"}, {"char": "矢", "conf": "high", "model": "claude-opus-5-6"}]}


def test_half_cell_gate_stops_flagged_cells():
    assert jiazhu_ai_allowed("矢", S25)[0]
    assert not jiazhu_ai_allowed("矢", {**S25, "hold_flag": "variant_tie"})[0]


def test_land_web_reads_evidence_from_extra():
    """from-events 落库后 _ev.p 只剩基本字段，证据在 extra 顶层：land-web 取的 pj 要能过夹注闸；别的 basis 仍只看 _ev.p。"""
    import json
    import re
    import sqlite3
    from pathlib import Path

    from guji_manager import land_web
    expr = re.search(r"(CASE WHEN json_extract\(extra, '\$\.basis'\).*? END) AS pj", Path(land_web.__file__).read_text(encoding="utf-8")).group(1)
    ev = {"_ev": {"p": {"v": "confirm", "shape": "矢", "level": "ai"}}}
    top = {k: v for k, v in S25.items() if k not in ("v", "shape", "level")}
    db = sqlite3.connect(":memory:")

    def pj(extra):
        return db.execute(f"SELECT {expr} FROM (SELECT ? AS extra)", [json.dumps(extra)]).fetchone()[0]
    assert jiazhu_ai_allowed("矢", pj({**top, **ev}))[0]
    # c78bf337 起：别的 basis 也把 extra 顶层证据并进 _ev.p（同名键以 _ev.p 为准）；_ev.p 的 level 不被顶层覆盖
    other = json.loads(pj({**top, **ev, "basis": "wenyi_mixed"}))
    assert other["ctx"] == top["ctx"] and other["level"] == "ai"


# ---- 12-27 GM4 复核：守住「只放不同义形近字、文意高把握」的前提，每种一个测试 ----
def test_variant_with_any_candidate_blocks():
    """同义异体要和所有候选逐一核，不只 machine／ref。"""
    p = {**OK, "shape": "户", "machine": "户", "ref": "户", "cand": "户戸天", "vision_reads": [], "wenyi": {"char": "户", "conf": "high"}}
    assert "异体" in glyph_wenyi_problem(p)


def test_registered_mixed_group_not_released_here(monkeypatch):
    from guji_manager import cand_gate
    monkeypatch.setattr(cand_gate, "mixed_groups", lambda book=None: [frozenset("己已巳")])
    p = {**OK, "shape": "己", "machine": "己", "ref": "己", "cand": "己已巳", "vision_reads": [], "wenyi": {"char": "己", "conf": "high"}}
    assert "混用字组" in glyph_wenyi_problem(p)
    assert glyph_wenyi_problem(OK) is None            # 别的字对不受影响


@pytest.mark.parametrize("change", [{"isname": True}, {"name": True}, {"wenyi": {"char": "矢", "conf": "high", "name": True}}])
def test_proper_name_not_released_here(change):
    assert "专名" in glyph_wenyi_problem({**OK, **change})


@pytest.mark.parametrize("change", [{"both_ok": True}, {"wenyi": {"char": "矢", "conf": "high", "both_ok": True}}])
def test_both_readings_ok_not_released_here(change):
    assert "两读皆通" in glyph_wenyi_problem({**OK, **change})


@pytest.mark.parametrize("routes", [
    [{"char": "矢", "conf": "high"}, {"char": "失", "conf": "high"}],
    [{"char": "矢", "conf": "high"}, {"char": "矢", "conf": "mid"}],
    [{"char": "矢", "conf": "high"}, {"char": "矢", "conf": "high", "both": True}],
])
def test_routes_disagree_not_released_here(routes):
    assert "不一致" in glyph_wenyi_problem({**OK, "routes": routes})


# ---- 12-27 文意类 basis 的证据守卫（wenyi_evidence_problem）：新事件缺一样不放 ----
from guji_manager.release_write_guard import wenyi_evidence_problem as _wep

_W2 = {"basis": "wenyi_2lu", "model": "claude-sonnet-5-5", "routes": [{"char": "矢", "conf": "high", "model": "claude-sonnet-5-5"}, {"char": "矢", "conf": "high", "model": "claude-opus-5-6"}]}
_WM = {"basis": "wenyi_majority", "model": "claude-sonnet-5-5", "votes": {"矢": 3}, "routes": [{"char": "矢", "conf": "high", "model": m} for m in ("claude-sonnet-5-5", "claude-opus-5-6", "claude-sonnet-5-5")]}


def test_wenyi_evidence_ok():
    assert _wep(_W2, "矢") is None and _wep(_WM, "矢") is None


@pytest.mark.parametrize("p,word", [
    ({**_W2, "model": "", "routes": [{"char": "矢", "conf": "high"}, {"char": "矢", "conf": "high"}]}, "model"),
    ({k: v for k, v in _W2.items() if k != "routes"}, "routes"),
    ({**_W2, "routes": _W2["routes"][:1]}, "不足 2"),
    ({**_W2, "routes": [{"char": "矢", "conf": "high"}, {"char": "失", "conf": "high"}]}, "不一致"),
    ({**_W2, "routes": [{"char": "矢", "conf": "mid"}, {"char": "矢", "conf": "high"}]}, "不一致"),
    ({**_W2, "routes": [{"char": "矢", "conf": "high"}, {"char": "矢", "conf": "high", "isname": True}]}, "不一致"),
    ({**_WM, "routes": _WM["routes"][:2]}, "不足 3"),
    ({**_WM, "votes": {"矢": 2, "失": 1}}, "多数票"),
    ({**_WM, "routes": [{"char": "矢", "conf": "low"}] * 3}, "不一致"),
    ({**_WM, "routes": [{**r, "conf": "mid"} for r in _WM["routes"]]}, "不一致"),       # 12-29：多数票也要全部高把握
    ({**_WM, "routes": [{"char": "矢", "conf": "high"}] * 3}, "同一个模型"),             # 12-29：只写顶层 model＝三路同一个模型
    ({"basis": "wenyi_mixed", "wenyi": {"char": "矢", "conf": "high"}}, "model"),
])
def test_wenyi_evidence_blocks(p, word):
    assert word in _wep(p, "矢")


def test_wenyi_label_only_event_refused_by_check_event(_canon):
    """改标签不算证据：只有 basis=wenyi_2lu、没有 routes／model 的事件，写入守卫不放；带齐的才放。"""
    base = {**OK, "basis": "wenyi_2lu", "vision_reads": [], "ref": "矢", "machine": "矢"}
    assert "缺字段" in (check_event(_E(base), norm=None, u_of=lambda k: 10660, hold=None) or "")
    good = {**base, **{k: v for k, v in _W2.items() if k != "basis"}}
    assert check_event(_E(good), norm=None, u_of=lambda k: 10660, hold=None) is None


def test_from_events_builds_cells_with_original_event_id():
    from guji_manager.wenyi_from_events import cells_from_events
    rows = [{"kind": "confirm", "u": 7, "value": "夭", "cell_key": "02:1:1:1", "ts": "t1", "seq": 1, "id": "evt_old",
             "extra": {"cand": "天夭", "machine": "天", "ref": "天"}}]
    cells, miss = cells_from_events("ws", {("2", 7), ("2", 8)}, rows_page=lambda ws, **k: (rows, 1, False))
    assert cells[0]["from_ev"] == "evt_old" and cells[0]["cand"] == "天夭" and len(miss) == 1


def test_from_events_skips_voided_original_event():
    """已作废（u_void）的原 AI 事件不当原事件；更早的未作废事件顶上，都作废就报找不到（GM4 12-27）。"""
    from guji_manager.wenyi_from_events import cells_from_events
    rows = [{"kind": "confirm", "u": 7, "value": "天", "cell_key": "02:1:1:1", "ts": "t1", "seq": 1, "id": "evt_a", "extra": {}},
            {"kind": "confirm", "u": 7, "value": "夭", "cell_key": "02:1:1:1", "ts": "t2", "seq": 2, "id": "evt_b", "extra": {}}]
    page = lambda ws, **k: (rows, 1, False)  # noqa: E731
    cells, miss = cells_from_events("ws", {("2", 7)}, rows_page=page, voided=frozenset({"evt_b"}))
    assert cells[0]["from_ev"] == "evt_a" and not miss
    cells, miss = cells_from_events("ws", {("2", 7)}, rows_page=page, voided=frozenset({"evt_a", "evt_b"}))
    assert not cells and len(miss) == 1
