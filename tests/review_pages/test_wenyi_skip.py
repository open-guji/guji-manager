"""按文意判字组不上人工页（--skip-groups，读 cv groups.wenyi；缺省关、关着与改前一样）。"""
import pytest

from guji_manager.review_pages import wenyi
from guji_manager.review_pages.layering import BookParams, Cell, classify, to_row

REG = {"jys": ("己", "已", "巳"), "ry": ("日", "曰"), "wm": ("未", "末")}


@pytest.fixture
def reg(monkeypatch):
    monkeypatch.setattr(wenyi, "groups", lambda *a, **k: dict(REG))


def cell(ref, top=None, cov=.95):
    return Cell("29:165:3:8", ref, top or ref, cov, 4, [(top or ref, .97), ("x", .9)])


def test_off_is_unchanged():
    """缺省（skip 空）：己已巳日曰照旧进难认字，未末照常分层，没有 llm 层。"""
    bp, bp0 = BookParams(ref_trust="very_high", skip=wenyi.resolve("none")), BookParams(ref_trust="very_high")
    for ch in "一二三己已巳日曰未末剄":
        assert to_row(cell(ch), bp) == to_row(cell(ch), bp0)
    assert classify(cell("己"), bp) == ("hard", "context_char")


def test_skip_goes_llm(reg):
    bp = BookParams(ref_trust="very_high", skip=wenyi.resolve("wenyi"))
    for ch in "己已巳日曰未末":
        assert classify(cell(ch), bp) == ("llm", "wenyi")
    assert classify(cell("", top="曰"), bp) == ("llm", "wenyi")      # 没有参校本字看 5b 首位
    assert classify(cell("一"), bp) == ("hard", "context_char")      # 一二三 不在登记表里，照旧
    assert classify(cell("剄"), bp)[0] == "quick"


def test_resolve_subset_and_bad(reg):
    assert wenyi.resolve("jys,ry") == frozenset("己已巳日曰")
    with pytest.raises(SystemExit):
        wenyi.resolve("jys,zz")


def test_old_cv_no_reader(monkeypatch):
    """旧 cv 没有 groups.wenyi：当空表，什么都不跳。"""
    import sys
    from guji_manager import _cv
    monkeypatch.setitem(sys.modules, "open_guji_cv.manager_api", None)   # 旧 cv：没有门面，也没有该模块
    monkeypatch.setattr(_cv, "_FALLBACK", {**_cv._FALLBACK, "wenyi_groups": ("groups.no_such_mod", "groups")})
    assert wenyi.groups() == {}
    assert wenyi.resolve("wenyi") == frozenset()


def test_drop_items(reg):
    skip = wenyi.resolve("wenyi")
    np_items = [{"key": 1, "a": "未", "b": "末"}, {"key": 2, "a": "畫", "b": "書"}]
    assert [r["key"] for r in wenyi.drop_items("near_pair", np_items, skip)[0]] == [2]
    cp = [{"key": 1, "chars": ["日", "曰"]}, {"key": 2, "chars": ["全", "今"]}]
    assert wenyi.drop_items("codepoint", cp, skip) == ([cp[1]], 1)
    cc = [{"id": "a", "pre": "已"}, {"id": "b", "pre": "剄"}, {"id": "c", "pre": "剄", "ref_char": "巳"}]
    assert [r["id"] for r in wenyi.drop_items("char_card", cc, skip)[0]] == ["b"]
    assert wenyi.drop_items("char_card", cc, frozenset()) == (cc, 0)


def test_real_cv_registry():
    """装的 cv 有读口时，表里至少有 己已巳、日曰。"""
    g = wenyi.groups()
    if not g:
        pytest.skip("cv 早于 #2278，没有 wenyi_groups")
    assert set("己已巳日曰") <= {c for cs in g.values() for c in cs}


def test_default_is_on(reg):
    """缺省开（用户 11-30）：不给 --skip-groups 就跳登记表全部组；none 关。"""
    from guji_manager.review_pages.__main__ import main  # noqa: F401  —— CLI 可导入
    assert wenyi.resolve(None) == wenyi.resolve("wenyi") == frozenset("己已巳日曰未末")
    assert wenyi.resolve("none") == frozenset()


@pytest.fixture
def nh(reg, monkeypatch):
    from guji_manager import _cv
    monkeypatch.setattr(_cv, "wenyi_no_human_groups", lambda: frozenset({"jys"}), raising=False)


def test_no_human_ignores_skip_groups(nh):
    """jys（己已巳）拿不准也不出人工页：--skip-groups none 也分到 llm；日曰照 skip 走。"""
    assert wenyi.no_human() == frozenset("己已巳")
    bp = BookParams(ref_trust="very_high", skip=wenyi.resolve("none"), no_human=wenyi.no_human())
    assert classify(cell("已"), bp) == ("llm", "wenyi_no_human")
    assert classify(cell("曰"), bp)[0] != "llm"
    bp2 = BookParams(ref_trust="very_high", skip=wenyi.resolve("wenyi"), no_human=wenyi.no_human())
    assert classify(cell("巳"), bp2) == ("llm", "wenyi_no_human")
    assert classify(cell("曰"), bp2) == ("llm", "wenyi")


def test_build_drops_no_human(nh, tmp_path):
    from guji_manager.review_pages import build as B
    items = [{"key": "a", "a": "己", "b": "已", "ex_a": [], "ex_b": [], "cells": [{"id": "x", "img": ""}]},
             {"key": "b", "a": "日", "b": "曰", "ex_a": [], "ex_b": [], "cells": [{"id": "y", "img": ""}]}]
    st = B.build("near_pair", items, "測", tmp_path / "p.html")
    assert st["wenyi_no_human"] == 1
    assert "日" in (tmp_path / "p.html").read_text(encoding="utf-8")


def test_no_human_old_cv(reg, monkeypatch):
    from guji_manager import _cv
    monkeypatch.setattr(_cv, "_FALLBACK", {**_cv._FALLBACK, "wenyi_no_human_groups": ("groups.wenyi", "no_such")})
    import sys
    monkeypatch.setitem(sys.modules, "open_guji_cv.manager_api", None)
    assert wenyi.no_human() == frozenset()


def test_by_book_uses_wenyi_groups_for(monkeypatch):
    """12-04 混用字组 v2：给了书／系列且 cv 有 wenyi_groups_for 时按书取 human_page=false 的组（文渊阁多戍戌）；
    cv 早于 #2613 没这个读口时退回全书通用组。"""
    from guji_manager import _cv
    monkeypatch.setattr(_cv, "wenyi_groups", lambda: dict(REG), raising=False)

    def gf(book, series=None):
        out = {g: {"chars": list(cs), "human_page": False} for g, cs in REG.items()}
        if series == "wenyuange":
            out["wushu"] = {"chars": ["戍", "戌"], "human_page": False}
        out["x"] = {"chars": ["甲", "乙"], "human_page": True}
        return out
    monkeypatch.setattr(_cv, "wenyi_groups_for", gf, raising=False)
    assert wenyi.resolve("wenyi", "史記文渊阁", "wenyuange") == frozenset("己已巳日曰未末戍戌")
    assert wenyi.resolve("wenyi", "殿本") == frozenset("己已巳日曰未末")
    assert wenyi.resolve("wenyi") == frozenset("己已巳日曰未末")
    monkeypatch.delattr(_cv, "wenyi_groups_for")
    monkeypatch.setattr(_cv, "wenyi_groups_for", lambda *a, **k: (_ for _ in ()).throw(AttributeError("old cv")), raising=False)
    assert wenyi.resolve("wenyi", "史記文渊阁", "wenyuange") == frozenset("己已巳日曰未末")
