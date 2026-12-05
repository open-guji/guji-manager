"""A 档表按 cv 混用字组登记表派生（混用字组 v3 第 5.1 节）：加本书 mixed 组、减本书 partial 组；千干不在缺省表。"""
from guji_manager import _cv
from guji_manager import collect as C


def _fake(book=None, series=None, **kw):
    g = {"jys": {"chars": ["己", "已", "巳"], "wenyi_kind": "mixed"},
         "ry": {"chars": ["日", "曰"], "wenyi_kind": "partial" if book == "全唐文" else "mixed"},
         "wm": {"chars": ["未", "末"], "wenyi_kind": "partial"}}
    if series == "wenyuange":
        g["wushu"] = {"chars": ["戍", "戌"], "wenyi_kind": "mixed"}
    return g


def test_derive(monkeypatch):
    monkeypatch.setattr(_cv, "wenyi_groups_for", _fake, raising=False)
    m = C.context_pairs("995ejelvk0")                       # 全唐文：日曰 partial → 减掉
    assert "已" in m["己"] and "曰" not in m.get("日", set())
    assert "戌" not in m.get("戍", set())
    m = C.context_pairs("988g3f0wsu")                       # 史記：日曰 mixed
    assert "曰" in m["日"]
    m = C.context_pairs(None, "wenyuange")                  # 文渊阁系列：加戍戌
    assert "戌" in m["戍"] and "曰" in m["日"]
    assert "干" not in m.get("千", set()) and "末" not in m.get("未", set())


def test_no_cv_falls_back(monkeypatch):
    def boom(*a, **k):
        raise ImportError
    monkeypatch.setattr(_cv, "wenyi_groups_for", boom, raising=False)
    m = C.context_pairs("995ejelvk0")
    assert "曰" in m["日"] and "巳" in m["已"] and "干" not in m.get("千", set())
