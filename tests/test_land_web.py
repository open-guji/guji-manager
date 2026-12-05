"""guji land-web 快道的纯函数（GM4 12-05）。"""
from guji_manager import land_web as L

MEM = "KPMPK8HK"   # 会员号（校验位对）


def _v(**kw):
    v = {"item": "pi_1", "ver": 3, "choice": "char", "char": "天", "voter": MEM, "u": 19, "a": "2:2:8", "vol": "001", "ts": 1796435026127}
    v.update(kw)
    return v


def test_latest_votes_per_item():
    rows = [{"value": _v(ts=1, char="甲")}, {"value": _v(ts=3, char="丙")}, {"value": _v(ts=2, char="乙")},
            {"value": _v(item="pi_2", ts=1)}]
    got = {v["item"]: v["char"] for v in L.latest_votes(rows)}
    assert got == {"pi_1": "丙", "pi_2": "天"}


def test_classify():
    item = {"ver": 3, "state": "open", "u": 19}
    assert L.classify(_v(), "1", {"1"}, item, None) is None
    assert L.classify(_v(), "1", {"1"}, {**item, "state": "resolved"}, None) is None      # AI 等结案的照收（人裁高于 AI）
    assert "closed" in L.classify(_v(), "1", {"1"}, {**item, "state": "closed"}, None)
    assert "匿名" in L.classify(_v(voter="0123456789abcdef"), "1", {"1"}, item, None)
    assert L.classify(_v(voter="010088dcf43c462b"), "1", {"1"}, item, None) is None       # 用户本人确认的匿名号
    (e,) = L.event_rows([_v(_vol="1", voter="010088dcf43c462b")], "b", "r", "t")
    assert e["payload"]["by"] == "sheldon" and e["payload"]["level"] == "human"
    assert L.classify(_v(choice="cut"), "1", {"1"}, item, None) is None                  # 切分档带了字的也收（用户 12-05）
    assert "没有一个字" in L.classify(_v(choice="cut", char=""), "1", {"1"}, item, None)
    assert L.classify(_v(choice="unrec", char=""), "1", {"1"}, item, None).startswith("档 unrec")
    assert "身份账" in L.classify(_v(), "1", set(), item, None)
    assert "让位" in L.classify(_v(), "1", {"1"}, item, {"id": "e1", "ts": "2099-01-01T00:00:00Z", "shape": "地"})
    assert L.classify(_v(), "1", {"1"}, item, {"id": "e1", "ts": "2000-01-01T00:00:00Z", "shape": "地"}) is None
    assert "不一致" in L.classify(_v(), "1", {"1"}, {**item, "u": 20}, None)


def test_event_rows_u_only_anchor():
    v = _v(_vol="1", _overrides="evt_old")
    (e,) = L.event_rows([v], "H-web-x-lw-1", "sheldon", "2026-12-05T00:00:00Z")
    assert e["actor"] == "user" and e["kind"] == "confirm"
    assert e["target"] == {"anchor": {"u": 19}, "book": "1", "col": 2, "key": "1:2:2:8", "page": 2, "slot": 8,
                           "step": "char_decide", "unit": "cell"}
    p = e["payload"]
    assert (p["v"], p["shape"], p["level"], p["channel"], p["by"]) == ("confirm", "天", "human", "web_vote", f"member:{MEM}")
    assert p["overrides"] == "evt_old" and p["item"] == "pi_1"


def test_event_payload_matches_cellvotes():
    """快道的改字票 payload 主体与 cellvotes（web_votes.payload_of）同口径。"""
    from guji_manager.feedback.web_votes import payload_of
    (e,) = L.event_rows([_v(_vol="1")], "b", "r", "t")
    base = payload_of("char", "天")
    assert {k: e["payload"][k] for k in base} == base
    (e,) = L.event_rows([_v(_vol="1", choice="cut")], "b", "r", "t")
    assert (e["payload"]["v"], e["payload"]["quality"], e["payload"]["shape"]) == ("seg_defect", "truncated", "天")


def test_vol_stem():
    assert L.vol_stem(["01", "02", "10"], "002") == "02"
    assert L.vol_stem(["001", "002"], "2") == "002"
    assert L.vol_stem(["1"], "001") == "1"
    assert L.vol_stem(["01"], "vol03") is None


def test_event_rows_source_rev():
    (e,) = L.event_rows([_v(_vol="1")], "b", "r", "t", {"1": 2})
    assert e["target"]["anchor"] == {"u": 19, "source_rev": 2}
    (e,) = L.event_rows([_v(_vol="1")], "b", "r", "t", {"1": None})
    assert e["target"]["anchor"] == {"u": 19}
