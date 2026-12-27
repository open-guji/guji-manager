"""对账：AI 级事件只有真写进书文且现字一致才算落定、才关卡（GUJI-886，GM2 12-27）。"""
from guji_manager.review import settle_sync as S


def _it(cell="1:1:1"):
    return {"id": "i1", "u": 7, "cell": cell, "state": "open", "_vol": "04", "doc": {}}


def _ev(lv, shape="允", **kw):
    return dict({"id": "e1", "u": 7, "key": "04:1:1:1", "ts": "2026-12-27T00:00:00Z", "v": "confirm", "lv": lv, "shape": shape}, **kw)


def _reader(cur):
    return lambda item: ({"c": cur, "u": 7} if cur is not None else None)


def _plan(ev, cur, same=None, check=True, stats=None):
    return S.plan([_it()], [ev], ai_text_of=_reader(cur), ai_same=same, ai_check=check, stats=stats)


def test_ai_event_held_when_text_keeps_old_char():
    st = {}
    assert _plan(_ev("ai"), "尤", stats=st) == []                    # 被挡下留现字：卡不关
    assert "i1" in st["ai_unlanded"]


def test_ai_event_unreadable_text_not_settled():
    assert _plan(_ev("ai"), None) == []
    assert S.plan([_it()], [_ev("ai")], ai_text_of=None, ai_check=True) == []


def test_ai_event_closes_when_landed_and_same():
    assert len(_plan(_ev("ai"), "允")) == 1                           # 已写进书文且一致
    assert len(_plan(_ev("ai", shape="戶"), "戸", same=lambda a, b: {a, b} == {"戶", "戸"})) == 1   # 码位归一后同字


def test_human_and_nod_unaffected():
    assert len(_plan(_ev("human"), "尤")) == 1                        # 人裁不看书文现字
    assert len(S.plan([_it()], [_ev("ai")], ai_check=False)) == 1     # 旧口径（纯函数默认）不变
