"""land-web --include-ai：老 AI 事件没有合法 basis_class 不落（与首发、换包同判断）。"""
from guji_manager.launch.v01 import is_unbacked_ai_char

def _row(pj, key="26:12:6:15"):
    return {"value": "已", "extra": pj, "cell_key": key}

def test_old_wenyi_majority_without_basis_class_is_unbacked():
    assert is_unbacked_ai_char(_row({"basis": "wenyi_majority"}), "已", 2224, set())

def test_valid_basis_class_is_backed():
    assert not is_unbacked_ai_char(_row({"basis": "wenyi_majority", "basis_class": "文意"}), "已", 2224, set())

def test_jiazhu_without_s25_is_unbacked():
    assert is_unbacked_ai_char(_row({"basis": "wenyi_2lu", "basis_class": "文意"}, key="26:12:6:15a"), "已", 2224, set())


def test_event_votes_exceptions_and_human_not_blocked(monkeypatch):
    """逐格登记的例外、书线自审登记的格、人裁，都不被「无依据」拦；已复核批里没 basis_class 的普通 AI 格被拦。"""
    from guji_manager import land_web as L
    import guji_manager.ai_hold as H
    rows = [{"id": "a1", "book": "24", "u": 1, "ts": "2026-12-23T11:00:00Z", "shape": "已", "k": "24:68:4:5", "level": "ai", "batch": "R-ok", "pj": {}},
            {"id": "a2", "book": "24", "u": 2, "ts": "2026-12-23T11:00:00Z", "shape": "千", "k": "24:68:4:6", "level": "ai", "batch": "R-ok", "pj": {}},
            {"id": "h1", "book": "24", "u": 3, "ts": "2026-12-23T11:00:00Z", "shape": "玉", "k": "24:68:4:7", "level": "human", "batch": "R-ok"}]
    monkeypatch.setattr(L, "q", lambda db, sql, params=(): rows)
    monkeypatch.setattr(H, "is_reviewed", lambda ws, b: True)
    monkeypatch.setattr(H, "CELL_RELEASE", lambda ws, vol, u, ch: u == 2)
    out = L.event_votes(None, "ws", ["R-ok"], include_ai=True)
    assert sorted(v["u"] for v in out) == [2, 3]
    assert L.event_votes.last_drops["AI事件无依据(无basis_class或夹注不过§25)"] == ["a1"]


def test_event_votes_carries_pj(monkeypatch):
    """--from-batch 的票要带事件载荷 pj（user_nod／ai_overwrite_hold／lib_top_info 靠它读依据）。"""
    from guji_manager import land_web as L
    import guji_manager.ai_hold as H
    pj = {"basis_class": "用户定口径", "ctx": {"L": "甲", "R": "乙"}}
    rows = [{"id": "h1", "book": "24", "u": 3, "ts": "2026-12-23T11:00:00Z", "shape": "玉", "k": "24:68:4:7", "level": "human", "batch": "R-ok", "pj": pj}]
    monkeypatch.setattr(L, "q", lambda db, sql, params=(): rows)
    monkeypatch.setattr(H, "is_reviewed", lambda ws, b: True)
    out = L.event_votes(None, "ws", ["R-ok"], include_ai=True)
    assert out[0]["pj"] == pj
