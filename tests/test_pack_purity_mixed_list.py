"""混版整册包（GUJI-868）：页单只放宽单里的页，名单外照拦；换包时名单外页必须与旧书文一样。"""
import pytest

from guji_manager.ops import pack_purity as PP
from guji_manager.swap.booktext import mixed_outside_changes

TSV = "书\t册\t页\t依据\n三国志\t01\t33\ta\n三国志\t01\t87\tb\n三国志\t14\t27\tc\n汉书\t12\t4\td\n"


def _f(tmp_path, text=TSV):
    p = tmp_path / "页单.tsv"
    p.write_text(text, encoding="utf-8")
    return p


def test_load_page_list_filters_book_and_vol(tmp_path):
    r = PP.load_page_list(_f(tmp_path), "三国志", "1")          # 册号两种写法按数值认
    assert r["pages"] == [33, 87] and r["file"] == "页单.tsv" and len(r["sha256"]) == 64
    assert PP.load_page_list(_f(tmp_path), "汉书", "12")["pages"] == [4]
    assert PP.load_page_list(_f(tmp_path), None, "14")["pages"] == [27]
    assert PP.load_page_list(_f(tmp_path), "后汉书", "01")["pages"] == []


def test_load_page_list_hash_follows_content(tmp_path):
    a = PP.load_page_list(_f(tmp_path), "三国志", "01")["sha256"]
    b = PP.load_page_list(_f(tmp_path, TSV + "三国志\t01\t99\te\n"), "三国志", "01")["sha256"]
    assert a != b


def test_load_page_list_rejects_bad_header(tmp_path):
    with pytest.raises(ValueError):
        PP.load_page_list(_f(tmp_path, "册\t页\n01\t3\n"))


def test_code_mixed_pages_and_split():
    st = {"steps": {"char_decide": {"pages": {
        "p0033": {"status": "stale", "reason": "代码或版本变了：x"},
        "p0034": {"status": "stale", "reason": "代码或版本变了：x"},
        "p0035": {"status": "stale", "reason": "参数变了"},
        "p0036": {"status": "stale", "reason": "代码或版本变了：x", "upstream_stale": True},
        "p0087": {"status": "fresh"}}}}}
    mp = PP.code_mixed_pages(st)
    assert mp == {"char_decide": [33, 34]}
    outside, inside = PP.split_by_list(mp, {33, 87})
    assert outside == {"char_decide": 1} and inside == {"char_decide": [33]}      # 34 不在单里：仍算混版本
    outside, inside = PP.split_by_list(mp, {33, 34})
    assert outside == {} and inside == {"char_decide": [33, 34]}


def test_mixed_outside_changes_only_flags_pages_outside_list():
    rows = [
        {"old": "33:1:1", "new": "33:1:1", "oc": "甲", "nc": "乙", "kind": "同格", "note": "按u；改字"},   # 单内：允许
        {"old": "34:1:1", "new": "34:1:1", "oc": "甲", "nc": "甲", "kind": "同格", "note": ""},         # 单外但不变
        {"old": "34:2:3", "new": "34:2:3", "oc": "甲", "nc": "乙", "kind": "同格", "note": "按u；改字"},  # 单外改字：拦
        {"old": "", "new": "40:1:2", "oc": "", "nc": "丙", "kind": "新增", "note": ""},                  # 单外新增：拦
        {"old": "41:1:1", "new": "41:1:2", "oc": "丁", "nc": "丁", "kind": "改号", "note": ""},          # 单外改号：拦
    ]
    bad = mixed_outside_changes(rows, {33})
    assert len(bad) == 3 and not any(b.startswith("33:") for b in bad)
    assert mixed_outside_changes(rows, {33, 34, 40, 41}) == []
