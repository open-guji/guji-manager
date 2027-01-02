# -*- coding: utf-8 -*-
"""开书体检自动页型探测（ops/page_kinds_detect）：分类护栏、册内平滑、并进册 yaml。"""
import numpy as np
import pytest

pytest.importorskip("open_guji_cv.detectors.special_page")

from guji_manager.ops import page_kinds_detect as PKD  # noqa: E402


def _feat(**kw):
    f = {"hl": 0, "n_cols": 9, "n_filled": 9, "n_full": 8, "mean_end": 0.95, "ink": 0.1}
    f.update(kw)
    return f


GATE_SHORT = {"reject": ["column_count：探出 4 列（版式应为 9）"], "n_cols": 4, "expected_cols": 9}


def test_table_needs_columns_guard():
    assert PKD.page_class(_feat(hl=6), None)[0] == "table"
    # 书衣粗外框被当长横线，但只有 2 列（晋书册 01 p1／p99）
    assert PKD.page_class(_feat(hl=11, n_cols=2, n_filled=2, n_full=2, mean_end=1.0), None)[0] == "body"


def test_toc_and_body():
    toc = _feat(n_full=0, mean_end=0.5)
    assert PKD.page_class(toc, None) == ("toc", "9 列都有墨、墨到底的列 0、墨尾均值 0.50")
    assert PKD.page_class(_feat(), None)[0] == "body"
    assert PKD.page_class(_feat(n_cols=2, n_filled=2, n_full=0, mean_end=0.4), None)[0] == "body"   # 列数护栏


def test_short_roster_page():
    # 校官职名页：没几列、版框探不出（feat 可为 None）、页上有字、页闸按列数拒收
    assert PKD.page_class(None, GATE_SHORT, ink=0.018)[0] == "short"
    assert PKD.page_class(None, GATE_SHORT, ink=0.001)[0] == "body"          # 空白页不算
    g8 = {"reject": ["column_count：探出 8 列（版式应为 9）"], "n_cols": 8, "expected_cols": 9}
    assert PKD.page_class(None, g8, ink=0.05)[0] == "body"                    # 8/9 列的正文／空栏页（晋书册 01 p8、p148）
    assert PKD.page_class(None, {"reject": [], "n_cols": 4, "expected_cols": 9}, ink=0.05)[0] == "body"   # 没被拒收


def test_smooth_fills_small_gaps_only():
    cl = {p: "body" for p in range(1, 30)}
    for p in list(range(5, 12)) + [14, 15]:
        cl[p] = "toc"
    cl[20] = "table"
    got = PKD.smooth(cl, gap=2)
    assert got["toc"]["pages"] == list(range(5, 16))
    assert got["toc"]["filled"] == [12, 13]
    assert got["table"]["pages"] == [20] and got["table"]["isolated"] == [20]
    # 洞大于 gap 不补
    cl2 = {p: ("toc" if p in (1, 2, 6, 7) else "body") for p in range(1, 10)}
    assert PKD.smooth(cl2, gap=2)["toc"]["pages"] == [1, 2, 6, 7]
    assert PKD.smooth(cl2, gap=3)["toc"]["pages"] == [1, 2, 3, 4, 5, 6, 7]


def test_smooth_respects_declared_pages():
    cl = {p: "body" for p in range(1, 12)}
    for p in (3, 4, 8, 9):
        cl[p] = "toc"
    # 夹在中间的 5 页被点名成 cover：不补、点名页本身也不重复建议
    got = PKD.smooth(cl, gap=3, skip={4, 5})
    assert got["toc"]["pages"] == [3, 8, 9]


def test_suggest_disagree_and_named_untouched():
    rows = {p: {"class": "body", "why": ""} for p in range(1, 21)}
    for p in range(10, 16):
        rows[p]["class"] = "toc"
    rows[2]["class"] = "short"
    res = PKD.suggest({"rows": rows, "missing": [], "declared": {"roster": [2, 3], "table": [18], "body": [12]}})
    assert res["page_kinds"] == {"roster": ["10-11", "13-15"]}     # 12 点名 body：不并进建议、也不当洞补
    kinds = {(d["page"], d["declared"], d["detected"]) for d in res["disagree"]}
    assert kinds == {(3, "roster", "body"), (18, "table", "body"), (12, "body", "roster")}


YAML = """# 册
id: "01"
page_kinds:
  cover: [1]
  roster: ["3-5", 9]   # 点名
params: {}
"""


def test_merge_into_yaml_adds_only():
    new, added = PKD.merge_into_yaml(YAML, {"roster": [4, 6, 7, 8], "table": [20, 21]})
    assert added == {"roster": [6, 7, 8], "table": [20, 21]}       # 4 已点名，不重复
    assert "# 点名" in new and "cover: [1]" in new
    from ruamel.yaml import YAML as Y
    d = Y().load(new)
    assert [str(x) for x in d["page_kinds"]["roster"]] == ["3-5", "9", "6-8"]
    assert list(d["page_kinds"]["table"]) == ["20-21"]
    # 没有新页：不改
    assert PKD.merge_into_yaml(YAML, {"roster": [3, 4]}) == (None, {})


def test_merge_into_yaml_creates_page_layout():
    """没写过页型的册：装的 cv 认 page_layout 就写新写法（2027-01-02）；已有旧 page_kinds 的册照旧写旧写法。"""
    new, added = PKD.merge_into_yaml('id: "02"\nparams: {}\n', {"roster": [2, 3, 4]})
    assert added == {"roster": [2, 3, 4]} and "page_layout" in new and "2-4: roster" in new
    old, added = PKD.merge_into_yaml('id: "02"\npage_kinds:\n  cover: [1]\n', {"roster": [2, 3, 4]})
    assert "page_kinds" in old and '"2-4"' in old and "page_layout" not in old


def test_fmt_ranges():
    assert PKD.fmt_ranges([1, 2, 3, 7, 9, 10]) == ["1-3", 7, "9-10"]


def test_weak_toc_joins_only_next_to_strong():
    cl = {p: "body" for p in range(1, 21)}
    for p in (5, 6, 7):
        cl[p] = "toc"
    for p in (8, 9, 12):               # 8、9 紧挨强段并入；12 隔着 10、11 两页正文（gap=2 会补洞，但 12 本身是弱页也算夹在洞里）
        cl[p] = "toc_weak"
    cl[16] = "toc_weak"                # 孤立的弱页：不并入
    got = PKD.smooth(cl, gap=1)
    assert got["toc"]["extended"] == [8, 9]
    assert 16 not in got["toc"]["pages"] and 12 not in got["toc"]["pages"]


def test_weak_page_class():
    f = _feat(n_full=3, mean_end=0.8)
    assert PKD.page_class(f, None)[0] == "toc_weak"
    assert PKD.page_class(_feat(n_full=6, mean_end=0.9), None)[0] == "body"


def test_table_gap_wider_than_toc_gap():
    cl = {p: "body" for p in range(1, 20)}
    for p in (3, 4, 9, 10):
        cl[p] = "table"
    for p in (13, 14, 18, 19):
        cl[p] = "toc"
    got = PKD.smooth(cl, gap=2, table_gap=4)
    assert got["table"]["pages"] == list(range(3, 11))        # 隔 4 页：补
    assert got["toc"]["pages"] == [13, 14, 18, 19]            # 隔 3 页 > gap 2：不补


def test_confident_excludes_weak_filled_isolated():
    rows = {p: {"class": "body", "why": ""} for p in range(1, 40)}
    for p in range(5, 10):
        rows[p]["class"] = "toc"
    rows[10]["class"] = "toc_weak"       # 延伸页：低信心
    rows[20]["class"] = "toc"            # 孤页
    rows[30]["class"] = "short"
    res = PKD.suggest({"rows": rows, "missing": [], "declared": {}})
    assert res["confident_pages"] == {"roster": [5, 6, 7, 8, 9]}
    assert 10 in res["new_pages"]["roster"] and 20 in res["new_pages"]["roster"]


def test_zhiming_class_when_cv_has_it(monkeypatch):
    sp = PKD._special()
    monkeypatch.setattr(sp, "classify_zhiming", lambda f: bool(f and f.get("gap", 0) >= 0.3), raising=False)
    f = _feat(gap=0.5, n_full=8)
    assert PKD.page_class(f, None)[0] == "zhiming"
    assert PKD.page_class(_feat(gap=0.5, hl=6), None)[0] == "table"          # 先 table
    res = PKD.suggest({"rows": {p: {"class": "zhiming" if 3 <= p <= 5 else "body", "why": ""} for p in range(1, 9)},
                       "missing": [], "declared": {}})
    assert res["page_kinds"] == {"roster": ["3-5"]} and res["confident_pages"] == {}   # 职名页建议 roster，但不自动写


GATE_SPREAD = {"reject": [], "n_cols": 8, "expected_cols": 8,
               "flags": ["page_size_odd：双叶横拼(1×2)，本页 2556×2692，册中位 1786×2696（宽1.43×/高1.00×）"]}


def test_spread_page_is_cover_suggestion():
    """册中间的双叶横拼页（汉书 32 p120：书名页＋校官职名页）物理尺寸判据，建议 cover（GUJI-792 第2项）。"""
    assert PKD.page_class(_feat(), GATE_SPREAD)[0] == "spread"
    assert PKD.page_class(_feat(), {"flags": ["page_size_odd：宽高比异常"]})[0] == "body"      # 不是双叶的页尺寸异常不算
    rows = {1: {"class": "body"}, 120: {"class": "spread"}, 121: {"class": "body"}}
    sug = PKD.suggest({"rows": rows, "missing": [], "declared": {}})
    assert sug["page_kinds"] == {"cover": [120]}
    assert sug["confident_pages"] == {"cover": [120]}
    named = PKD.suggest({"rows": rows, "missing": [], "declared": {"cover": [120]}})     # 已点名的不重复建议
    assert named["page_kinds"] == {}


@pytest.mark.skipif(not hasattr(PKD._special(), "classify_juanti"),
                    reason="cv 版本不够：special_page 没有 classify_juanti／classify_guanxian（需 cv ≥ 含 d455251 的版）")
def test_juanti_and_guanxian_classes():
    """卷题页（版框齐只 1–2 列有字）、官衔页（双叶拼＋书名框＋短列）：GM2 12-24，GUJI-872。"""
    sparse = {"n_cols": 8, "fills": [0.3] + [0.0] * 7, "n_text": 1, "n_blank": 7, "fill_sum": 0.3}
    assert PKD.page_class(None, None, 0.02, sparse)[0] == "juanti"
    dense = {"n_cols": 8, "fills": [0.6] * 8, "n_text": 8, "n_blank": 0, "fill_sum": 4.8}
    assert PKD.page_class(None, None, 0.2, dense)[0] == "body"
    gx = {"wh": 0.99, "n_lines": 2, "frame_x": (2100.0, 2550.0), "short_cols": 5, "cols": []}
    spread_gate = {"flags": ["page_size_odd：双叶横拼(1×2)"]}
    assert PKD.page_class(None, spread_gate, 0.03, None, gx)[0] == "guanxian"        # 先于 spread（封面）
    assert PKD.page_class(None, spread_gate, 0.03, None, dict(gx, frame_x=None))[0] == "spread"
    res = PKD.suggest({"rows": {1: {"class": "guanxian", "why": ""}, 5: {"class": "juanti", "why": ""}, 9: {"class": "body", "why": ""}},
                       "missing": [], "declared": {}})
    assert res["page_kinds"]["guanxian"] == [1] and res["page_kinds"]["juanti"] == [5]
    assert res["confident_pages"].get("guanxian") == [1] and "juanti" not in res["confident_pages"]


def test_merge_params_into_yaml_adds_only_new_pages():
    text = "id: '05'\nparams:\n  border_detect:\n    vline_overrides:\n      9: [1, 2]\n"
    new, n = PKD.merge_params_into_yaml(text, {"border_detect": {"vline_overrides": {9: [7], 1: [10, 20]},
                                                                 "col_kind_pages": {1: {1: "body"}}}})
    assert n == 2 and "9:" in new and "[7]" not in new          # 已写过的页不动
    assert PKD.merge_params_into_yaml(new, {"border_detect": {"vline_overrides": {1: [0]}}})[0] is None


def test_remove_pages_and_roster_with_guanxian():
    text = "id: '05'\npage_kinds:\n  cover: [1, '3-5']\n"
    new, gone = PKD.remove_pages_from_kind(text, "cover", [1, 4])
    assert gone == [1, 4]
    import yaml
    from guji_manager._cv import _expand_pages
    assert sorted(_expand_pages(yaml.safe_load(new)["page_kinds"]["cover"])) == [3, 5]
    text2 = "id: '05'\npage_kinds:\n  guanxian: [1]\n"
    n2, added = PKD.merge_into_yaml(text2, {"roster": [1]})          # 职名页分支可与官衔页同页
    assert added == {"roster": [1]}
    n3, added3 = PKD.merge_into_yaml(text2, {"table": [1]})          # 其余页型一页一种
    assert added3 == {}


def test_yaml_cv_pin_guard(tmp_path):
    from guji_manager.cli_pagekinds_detect import _yaml_cv_pin, NEED_CV
    f = tmp_path / "05.yaml"
    f.write_text('id: 05\ncv_version: "0.11.23"   # x\n', encoding="utf-8")
    assert _yaml_cv_pin(f) == (0, 11, 23) and _yaml_cv_pin(f) < NEED_CV
    f.write_text('cv_version: "0.12.33"\n', encoding="utf-8")
    assert _yaml_cv_pin(f) >= NEED_CV
    assert _yaml_cv_pin(tmp_path / "none.yaml") is None


def test_write_page_layout_when_book_uses_it():
    from guji_manager.ops.page_kinds_detect import merge_into_yaml, merge_params_into_yaml, remove_pages_from_kind
    import yaml
    text = "id: v1\n# 说明\npage_layout:\n  pages:\n    \"1\": cover\n"
    t2, added = merge_into_yaml(text, {"roster": [3, 4, 5], "cover": [1]})
    assert added == {"roster": [3, 4, 5]} and "# 说明" in t2
    assert yaml.safe_load(t2)["page_layout"]["pages"]["3-5"] == "roster"
    t3, n = merge_params_into_yaml(t2, {"border_detect": {"vline_overrides": {3: [1, 2]}, "col_kind_pages": {3: {1: "body"}},
                                                         "expected_cols_pages": {3: 7}},
                                        "column_gate": {"expected_cols_pages": {3: 7}}})
    d = yaml.safe_load(t3)
    assert d["params"] == {"border_detect": {"vline_overrides": {3: [1, 2]}}}
    assert d["page_layout"]["pages"]["3"] == {"cols": 7, "columns": {"1": "body"}}
    t4, gone = remove_pages_from_kind(t3, "roster", [4])
    assert gone == [4] and "4" not in str(list(yaml.safe_load(t4)["page_layout"]["pages"]))
