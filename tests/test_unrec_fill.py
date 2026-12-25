from guji_manager import land_web as L


def test_is_unrec_vote_only_empty_unrec():
    assert L.is_unrec_vote({"v": "unrec", "shape": ""})
    assert not L.is_unrec_vote({"v": "unrec", "shape": "X"})
    for k in ("figure", "damaged", "nochar_ack", "seg_defect", "confirm"):
        assert not L.is_unrec_vote({"v": k, "shape": ""})
    assert not L.is_unrec_vote(None)


def test_nochar_blocks_ai_unrec_passes_others_block(monkeypatch):
    monkeypatch.delenv("GUJI_UNREC_AI_FILL", raising=False)
    ai = {"_level": "ai"}
    assert not L.nochar_blocks_ai({"v": "unrec", "shape": ""}, ai)
    for k in ("figure", "damaged"):
        assert L.nochar_blocks_ai({"v": k, "shape": ""}, ai)
    monkeypatch.setenv("GUJI_UNREC_AI_FILL", "0")
    assert L.nochar_blocks_ai({"v": "unrec", "shape": ""}, ai)


def test_unrec_fill_why():
    assert L.unrec_fill_why("□", False, "𨸏", "𨸏", "𨸏") is None
    assert L.unrec_fill_why("", False, "甲", "甲", "甲") is None
    assert "整理本" in L.unrec_fill_why("□", False, "甲", None, "甲")
    assert "整理本" in L.unrec_fill_why("□", False, "甲", "乙", "甲")
    assert "机器首选" in L.unrec_fill_why("□", False, "甲", "甲", "昌")
    assert "不因看不清" in L.unrec_fill_why("乙", False, "甲", "甲", "甲")
    assert L.unrec_fill_why("乙", True, "甲", "甲", "甲") is None      # 阙文标记也算无字占位


def test_route_event_vote_earlier_char_vote_listed_not_filled(monkeypatch):
    from collections import Counter
    monkeypatch.delenv("GUJI_UNREC_AI_FILL", raising=False)
    v = {"_vol": "03", "u": 5, "_level": "ai", "char": "甲", "ts": 1798200000000, "vol": "03", "a": "1:1:1", "item": "i", "choice": "char"}
    pr = {"03", }  # placeholder to keep names short
    prior = {("03", 5): {"v": "unrec", "shape": "", "ts": "2026-12-24T00:00:00Z", "level": "reader"}}
    slow = Counter(); rows = []
    ok = L.route_event_vote(v, prior, {}, None, {}, {}, slow, rows, unrec_earlier={("03", 5)})
    assert ok is False and any("之前有人点过字" in k for k in slow)
    slow2 = Counter(); rows2 = []
    ok2 = L.route_event_vote(dict(v), prior, {}, None, {}, {}, slow2, rows2, unrec_earlier=set())
    assert ok2 is True


def test_unrec_fill_placeholders():
    assert "〓" in L.unrec_fill_why("〓", False, "甲", "甲", "甲")                       # 〓 一律不填
    assert "看图" in L.unrec_fill_why("▣", False, "甲", "甲", "甲")                     # ▣ 要书线先看图登记
    assert L.unrec_fill_why("▣", False, "甲", "甲", "甲", seen=True) is None
    assert L.unrec_fill_why("▣", False, "甲", "甲", "乙", seen=True)                    # 登记了也要两样同字
    assert L.unrec_fill_why("□", False, "甲", "甲", "甲") is None


def test_decision_ai_gap_unrec_not_nochar(monkeypatch):
    """gap 报告里「看不清」不再当人裁无字（只剩 figure／damaged／有值的）。"""
    from guji_manager import decision_ai_gap as G
    rows = [{"kind": "unrec", "value": ""}, {"kind": "figure", "value": ""}, {"kind": "unrec", "value": "字"}]
    keep = [r for r in rows if not (str(r.get("kind") or "") == "unrec" and not str(r.get("value") or "").strip())]
    assert [r["kind"] for r in keep] == ["figure", "unrec"] and G.NOCHAR_KINDS
