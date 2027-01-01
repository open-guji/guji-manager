"""结构化 AI 裁定（如 3a 文意裁定）免登已复核批.tsv 自动认领单元测试。"""
from guji_manager import ai_hold as H
from guji_manager import land_web as L


def _wenyi_row(**kw):
    base = {
        "id": "cr:sj:jys25:02:47831",
        "book": "02",
        "u": 47831,
        "ts": "2026-12-31T11:26:52Z",
        "shape": "己",
        "k": "02:191:1:2",
        "level": "ai",
        "batch": "R-sj-jys-fix-20261231",
        "pj": {
            "basis": "wenyi",
            "basis_class": "文意",
            "basis_note": "「武丁懼，祖己曰……祖己乃訓王曰」商贤臣祖己",
        },
    }
    base.update(kw)
    return base


def test_structured_wenyi_row_passes_without_reviewed_list(monkeypatch):
    monkeypatch.setattr(H, "is_reviewed", lambda ws, b: False)
    monkeypatch.setattr(H, "held", lambda *a, **kw: None)
    ok, why = H.ai_auto_landable("988g3f0wsu", _wenyi_row())
    assert ok is True and why == "structured:文意"

    monkeypatch.setattr(L, "q", lambda db, sql, params=(): [_wenyi_row()])
    out = L.event_votes(None, "988g3f0wsu", ["R-sj-jys-fix-20261231"], include_ai=True)
    assert [v["u"] for v in out] == [47831]


def test_denylisted_legacy_batch_still_blocked_even_with_basis_class(monkeypatch):
    monkeypatch.setattr(H, "is_reviewed", lambda ws, b: False)
    monkeypatch.setattr(H, "held", lambda ws, b, *a, **kw: "旧错批" if b == "r68-ctx2same~u" else None)
    r = _wenyi_row(id="bad1", batch="r68-ctx2same~u")
    ok, why = H.ai_auto_landable("988g3f0wsu", r)
    assert ok is False and "黑名单" in why

    monkeypatch.setattr(L, "q", lambda db, sql, params=(): [r])
    out = L.event_votes(None, "988g3f0wsu", ["r68-ctx2same~u"], include_ai=True)
    assert out == []
    assert L.event_votes.last_drops["暂不落AI批次"] == ["bad1"]


def test_unbacked_row_still_requires_reviewed_batch(monkeypatch):
    monkeypatch.setattr(H, "is_reviewed", lambda ws, b: False)
    monkeypatch.setattr(H, "held", lambda *a, **kw: None)
    r = _wenyi_row(id="old1", pj={})
    ok, why = H.ai_auto_landable("988g3f0wsu", r)
    assert ok is False and "basis_class" in why

    monkeypatch.setattr(L, "q", lambda db, sql, params=(): [r])
    out = L.event_votes(None, "988g3f0wsu", ["R-sj-jys-fix-20261231"], include_ai=True)
    assert out == []
    assert L.event_votes.last_drops["AI批次未列入已复核批"] == ["old1"]


def test_wenyi_without_quote_rejected(monkeypatch):
    monkeypatch.setattr(H, "held", lambda *a, **kw: None)
    r = _wenyi_row(pj={"basis_class": "文意", "basis_note": "商贤臣祖己"})
    ok, why = H.ai_auto_landable("988g3f0wsu", r)
    assert ok is False and "引句" in why


def test_user_rule_requires_source(monkeypatch):
    monkeypatch.setattr(H, "held", lambda *a, **kw: None)
    ok_bad, _ = H.ai_auto_landable("ws", _wenyi_row(pj={"basis_class": "用户定口径", "basis_note": "  "}))
    ok_good, why = H.ai_auto_landable("ws", _wenyi_row(pj={"basis_class": "用户定口径", "basis_note": "cmsg_1234567890"}))
    assert ok_bad is False
    assert ok_good is True and why == "structured:用户定口径"


def test_jiazhu_without_ctx_still_blocked(monkeypatch):
    monkeypatch.setattr(H, "held", lambda *a, **kw: None)
    monkeypatch.setattr(H, "jiazhu_ai_mode", lambda: "conditional")
    r = _wenyi_row(k="08:108:2:8b", book="08", u=19199, shape="已")
    ok, why = H.ai_auto_landable("988g3f0wsu", r)
    assert ok is False and "上下文" in why


def test_event_votes_keeps_human_row_and_supports_ev_nested_basis(monkeypatch):
    monkeypatch.setattr(H, "is_reviewed", lambda ws, b: False)
    monkeypatch.setattr(H, "held", lambda *a, **kw: None)
    nested = _wenyi_row(
        id="n1",
        u=10,
        pj={
            "_ev": {
                "p": {
                    "basis_class": "文意",
                    "basis_note": "「楚怒，以隨背己，伐隨」反身代词",
                }
            }
        },
    )
    human = {"id": "h1", "book": "02", "u": 11, "ts": "2026-12-31T11:27:00Z", "shape": "己", "k": "02:77:8:13b", "level": "human", "batch": "H-web"}
    monkeypatch.setattr(L, "q", lambda db, sql, params=(): [nested, human])
    out = L.event_votes(None, "988g3f0wsu", ["R-sj-jys-fix-20261231", "H-web"], include_ai=True)
    assert sorted(v["u"] for v in out) == [10, 11]
