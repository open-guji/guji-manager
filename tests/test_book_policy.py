"""书性质表→规则表→行为（GM3 12-27，计划 P2）。回放口径：等价改写前后，放行与拦截的书名单 0 差异。"""
import json
from guji_manager import book_policy as P

HS, HHS, SGZ, MJ = "988g89tszv", "988g25ri0x", "988g44mdch", "99k3i35yww"
DB, QSG = "96mid1ogzk", "98y4ks162q"


def test_replay_matches_old_config_lists():
    # 下列集合是改写前 ref_coord_tier.json / auto_land_hold.json / land_stop.COVERED_BOOKS 的原值
    assert set(P.books_where("ref.release_only_same")) == {SGZ, HHS, HS}
    assert set(P.books_where("coord.relaxed")) == {HHS, HS}
    assert set(P.books_where("ref_diff.off_for_diff_meaning")) == {DB}
    assert set(P.books_where("land_stop.covered")) == {HS, HHS, SGZ, MJ}
    assert P.books_where("ai.overwrite_wenyi") == []
    # 换包暂停 12-27 起由账校准登记表（机制=auto_land_hold）给出，经 online_lists.auto_land_held 读，行为与迁移前一致
    from guji_manager import online_lists as OL
    assert OL.auto_land_held(HHS) == "后汉书：换包暂停" and OL.auto_land_held(HS) == "汉书：换包暂停" and OL.auto_land_held(SGZ) == "三国志：换包暂停"
    assert OL.auto_land_held(DB) is None
    assert P.behavior(QSG)["land.auto_hold"] == "全上古文：GUJI-862 不推 book-text、不上网站"
    assert P.behavior("zzz") == P.DEFAULTS            # 未登记＝全缺省＝最严
    assert P.names()["脉经"] == MJ and len(P.names()) == 11


def test_lint_clean_on_shipped_tables():
    assert P.lint(today="2026-12-27")["error"] == []


def test_lint_flags_expired_missing_source_and_unknown_key():
    books = {"x": {"name": "甲", "traits": {"swap.state": {"value": "换包暂停", "source": "s", "date": "2026-01-01", "expires": "2026-02-01"},
                                          "ref.source": {"value": "v"}}}}
    rules = [{"id": "r", "when": {"swap.state": "换包暂停"}, "then": {"nope": True}, "source": "s", "since": "2026-01-01"}]
    errs = " ".join(P.lint(books, rules, today="2026-03-01")["error"])
    assert "已过期" in errs and "缺 source" in errs and "不在 DEFAULTS" in errs


def test_lint_flags_duplicate_rules_and_names():
    r = {"id": "a", "when": {"k": "v"}, "then": {"coord.relaxed": True}, "source": "s", "since": "d"}
    errs = " ".join(P.lint({"x": {"name": "甲"}, "y": {"name": "甲"}}, [r, dict(r, id="b")])["error"])
    assert "书名重复" in errs and "规则重复" in errs


def test_explain_by_name_and_unknown():
    e = P.explain("汉书")
    assert e["id"] == HS and e["why"]["coord.relaxed"] == ["R-coord-relax"]
    try:
        P.explain("没这本")
        assert False
    except KeyError:
        pass


def test_lint_unknown_key_and_exception_needs_expiry(monkeypatch):
    monkeypatch.setitem(P.KEY_CLASS, "tmp.state", "exception")
    tv = {"value": "v", "source": "s", "date": "2026-12-27"}
    books = {"x": {"name": "甲", "traits": {"glyph.db": dict(tv), "tmp.state": dict(tv)}}}
    errs = " ".join(P.lint(books, [], today="2026-12-27")["error"])
    assert "glyph.db 性质键没在 KEY_CLASS" in errs and "tmp.state 是例外类" in errs


def test_ref_gap_overturn_and_guard_exempt_migrated():
    from guji_manager import collect
    from guji_manager.review import reasons
    assert P.books_where("ref_gap.overturn_ok") == ["988g3f0wsu"]
    assert collect.ref_gap_overturn_hold_for("988g3f0wsu") is False and collect.ref_gap_overturn_hold_for("史記") is False
    assert collect.ref_gap_overturn_hold_for("995ejelvk0") is True and collect.ref_gap_overturn_hold_for(None) is True
    assert reasons.guard_exempt_groups("988g89tszv") == ()      # CV0 12-25 令：三史豁免全关


def _ow_book(verified):
    tr = {"ai.overwrite_wenyi": {"value": "允许", "source": "t", "date": "2026-12-27"}}
    if verified is not None:
        tr["ai.overwrite_verified"] = {"value": verified, "source": "t", "date": "2026-12-27", "measured_at": "2026-12-27"}
    books = {"b1": {"name": "试书", "traits": tr}}
    return books, P.load()[1]


def test_lint_overwrite_needs_100_cells_zero_errors():
    for bad in (None, {"n": 99, "errors": 0}, {"n": 200, "errors": 1}, {"n": "200", "errors": 0}):
        books, rules = _ow_book(bad)
        assert any("ai.overwrite_wenyi" in e and "核对" in e for e in P.lint(books, rules)["error"]), bad
    for ok in ({"n": 100, "errors": 0}, {"exception": "康熙：用户 12-25 00:55 PST（KX 转述）"}):
        books, rules = _ow_book(ok)
        assert not any("核对" in e for e in P.lint(books, rules)["error"]), ok
