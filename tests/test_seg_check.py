"""guji seg check 的汇总（seg_check.aggregate／parse_skip／recall）：只用自造的筛查行。"""
from __future__ import annotations

import json

from guji_manager import seg_check as sc


def test_parse_skip_and_book_keys():
    sk = sc.parse_skip("01:39-41,01:54,04:124")
    assert sk == {"01": {39, 40, 41, 54}, "04": {124}}
    assert sc._skip_for("vol01", sk) == {39, 40, 41, 54} and sc._skip_for("01", sk) == {39, 40, 41, 54}
    assert sc._skip_for("4", sk) == {124}


def test_aggregate_dispositions():
    rows = {
        "pin_slots": [("b", 5, 1, "", "钉子有产物无 3；产物有钉子无 -")],
        "layout_slots": [("b", 5, 2, "", "异数：…")],
        "orphan": [("b", 5, 3, 0.8, "mid 墨 900px bbox [0, 1, 2, 3]")],
        "cell_flags": [("b", 5, 4, "FOR", "7 fr 0.1"), ("b", 5, 6, "JZW", "3a")],
        "edge_ink": [], "edge_frame_only": [],
    }
    causes = {(5, 7): [("2", "A3", True)], (5, 8): [("4", "A1", False)]}
    out = {r["列"]: r["处置"] for r in sc.aggregate("b", rows, {(5, 1), (5, 6), (5, 9)}, causes, skip=set())}
    assert out == {"b:5:1": "格号不符", "b:5:2": "版式不符", "b:5:3": "需钉子", "b:5:4": "公用清格",
                   "b:5:6": "已钉·复核", "b:5:7": "对位（○）", "b:5:8": "原因码·看图", "b:5:9": "已钉"}
    out = {r["列"]: r["处置"] for r in sc.aggregate("b", rows, set(), {}, skip={5})}
    assert out["b:5:3"] == "点名跳过" and out["b:5:2"] == "点名跳过"
    assert {r["处置"] for r in sc.aggregate("b", rows, set(), {}, skip=set(), head_pages=5)} == {"卷首页", "格号不符"}  # 格号不符照样先报


def test_recall_only_counts_fixes_after_products(tmp_path):
    d = tmp_path / "b" / "row_segment"
    d.mkdir(parents=True)
    (d / "_manifest.jsonl").write_text(
        json.dumps({"key": "p0005", "ts": 1_800_000_000}) + "\n", encoding="utf-8")
    ruler = [{"book": "b", "page": 5, "col": 3, "ts": "2027-12-01T00:00:00Z"},       # 产物之后修的：量
             {"book": "b", "page": 5, "col": 4, "ts": "2027-12-01T00:00:00Z"},
             {"book": "b", "page": 5, "col": 9, "ts": "2020-01-01T00:00:00Z"}]       # 产物之前修的：不量
    rows = {"orphan": [("b", 5, 3, 0.8, "mid")], "edge_ink": []}
    rc = sc.recall(ruler, rows, tmp_path, ["b"], None, {})
    assert rc["n"] == 2 and rc["already_fixed"] == 1 and rc["any"] == 1 and rc["missed"] == ["b:5:4"]


def test_recall_manual_cells_by_pin_stale(tmp_path):
    ruler = [{"book": "b", "page": 5, "col": 3, "source": "manual-cells", "ts": "2020-01-01T00:00:00Z"},
             {"book": "b", "page": 5, "col": 4, "source": "manual-cells", "ts": "2030-01-01T00:00:00Z"}]
    rows = {"pin_stale": [("b", 5, 3, "", "")], "orphan": [("b", 5, 3, 0.8, "mid")]}
    rc = sc.recall(ruler, rows, tmp_path, ["b"], None, {})
    assert rc["n"] == 1 and rc["any"] == 1 and rc["already_fixed"] == 1
    agg = {r["列"]: r["处置"] for r in sc.aggregate("b", rows, set(), {}, skip=set())}
    assert agg["b:5:3"] == "钉子未生效"


def test_geo_ref_ok_is_hint_not_structural():
    """cv geo_ref_ok（格高离群但参校字证实）降成提示列：列出来供抽看，不算结构、不进闸；同列另有结构 flag 照报需钉子。"""
    rows = {"geo_ref_ok": [("b", 5, 1, "cell_size", "6×0.2"), ("b", 5, 2, "half_width", "3a×0.69")],
            "cell_size": [("b", 5, 2, "short", "8×0.3")]}
    out = {r["列"]: (r["类"], r["处置"]) for r in sc.aggregate("b", rows, set(), {}, skip=set())}
    assert out == {"b:5:1": ("提示", "格高·参校证实"), "b:5:2": ("结构", "需钉子")}


def test_align_drift_is_structural_even_with_ref_gap_codes():
    """cv align_drift（R017 对位串错）算结构「需钉子」；列里带 A6／A9 也照报（劈出来那格整理本本来就没字）。"""
    rows = {"align_drift": [("b", 5, 1, "split,unsettled", "bnObOOb"), ("b", 5, 2, "run", "OObbbOO")]}
    causes = {(5, 2): [("3", "A6", False)]}
    out = {r["列"]: r["处置"] for r in sc.aggregate("b", rows, set(), causes, skip=set())}
    assert out["b:5:1"] == "需钉子" and out["b:5:2"] == "需钉子"


def test_align_drift_whole_page_is_hint():
    """同页报出 ≥3 列（cv 在 value 加 page）是整页的事（透印、版式），降成提示，不进闸。"""
    rows = {"align_drift": [("b", 7, 1, "pair,page", "ObbbOO"), ("b", 7, 2, "run,page", "OBbBBO")]}
    out = {r["列"]: (r["类"], r["处置"], r["结构分"]) for r in sc.aggregate("b", rows, set(), {}, skip=set())}
    assert out == {"b:7:1": ("提示", "对位串错·整页", 0), "b:7:2": ("提示", "对位串错·整页", 0)}


def test_inner_gap_is_structural_and_pinned_review():
    """cv inner_gap（字内落缝，史記 R002）算结构「需钉子」；钉子列上报出记「已钉·复核」（切分线旧钉子也落进过字内白缝）。"""
    rows = {"inner_gap": [("b", 5, 1, "1|2", "缝 0px，+34px 处有 17px 宽缝，格态 b/b"),
                          ("b", 6, 7, "3|4", "缝 1px，-41px 处有 12px 宽缝，格态 b/b")]}
    out = {r["列"]: (r["类"], r["处置"], r["例格"]) for r in sc.aggregate("b", rows, {(6, 7)}, {}, skip=set())}
    assert out["b:5:1"] == ("结构", "需钉子", "字内落缝 1|2 缝 0px，+34px 处有 17px 宽缝")
    assert out["b:6:7"][:2] == ("结构", "已钉·复核")


def test_cell_size_is_structural():
    rows = {"cell_size": [("b", 5, 2, "tall", "18×1.88")]}
    assert [r["处置"] for r in sc.aggregate("b", rows, set(), {}, skip=set())] == ["需钉子"]


def test_defect_and_uniform_rows():
    rows = {"seg_defect": [("b", 3, 1, "clipped", "21 同字墨高 0.77"), ("b", 3, 2, "frame_residue", "1 同字… 重"),
                           ("b", 3, 3, "bleed", "5 edge_blob")],
            "page_pitch": [("b", 4, 1, 0.85, " 本页格高 100px")],
            "half_width": [("b", 4, 2, 1, "6ab 差0.6 本册半格宽 50px")]}
    agg = {r["列"]: r["处置"] for r in sc.aggregate("b", rows, set(), {}, skip=set())}
    assert agg == {"b:3:1": "单旗CLIP·看图", "b:3:2": "带框线·看图", "b:3:3": "公用清格", "b:4:1": "需钉子", "b:4:2": "需钉子"}


def test_cut_through_is_structural():
    rows = {"cut_through": [("b", 27, 6, "中", "8|9 切割量 747px，挪 +31px 可降到 0px，裁判 0.91→0.99 分歧 653→112px")]}
    (r,) = sc.aggregate("b", rows, set(), {}, skip=set())
    assert (r["列"], r["处置"], r["结构分"]) == ("b:27:6", "需钉子", 2)
    assert r["例格"].startswith("劈字中 8|9 切割量 747px")


def test_cut_through_weak_is_hint():
    """cv 弱档（挪不到 1/3 格高，多是上下字笔画相触）只当提示，不算结构。"""
    rows = {"cut_through": [("b", 27, 6, "弱", "8|9 切割量 400px，挪 +20px 可降到 0px")]}
    (r,) = sc.aggregate("b", rows, set(), {}, skip=set())
    assert (r["类"], r["处置"], r["结构分"]) == ("提示", "劈字弱·笔画相触", 0)


def test_block_tall_book_hint():
    """史記写本 BLOCK 只当提示（书级口径）；同列另有劈字等结构旗照样需钉子；殿本缺省不变。"""
    rows = {"block_tall": [("b", 5, 1, 1.5, "3 字块高 180px 格高 120px"), ("b", 5, 2, 1.4, "4 …")],
            "cut_through": [("b", 5, 2, "中", "4|5 切割量 600px")]}
    out = {r["列"]: (r["类"], r["处置"]) for r in sc.aggregate("b", rows, set(), {}, skip=set(), hint_flags=("BLOCK",))}
    assert out == {"b:5:1": ("提示", "书级提示"), "b:5:2": ("结构", "需钉子")}
    out = {r["列"]: r["处置"] for r in sc.aggregate("b", rows, set(), {}, skip=set())}
    assert out == {"b:5:1": "需钉子", "b:5:2": "需钉子"}


def test_book_hint_flags_config(tmp_path):
    """认书读 workspace.yaml 的 id；写了 seg_check.hint_flags 以它为准。"""
    (tmp_path / "workspace.yaml").write_text("id: 988g3f0wsu\n", encoding="utf-8")
    assert sc.book_hint_flags(tmp_path) == ("BLOCK",)
    (tmp_path / "workspace.yaml").write_text("id: 988g3f0wsu\nseg_check:\n  hint_flags: []\n", encoding="utf-8")
    assert sc.book_hint_flags(tmp_path) == ()
    (tmp_path / "workspace.yaml").write_text("id: 96mid1ogzk\n", encoding="utf-8")
    assert sc.book_hint_flags(tmp_path) == () and sc.book_hint_flags(None) == ()


def test_job_text_puts_counts_last():
    rep = "\n".join(["# 切分核查 016", "", "- 处置计数（按列）：需钉子 1", "- 逐格 flags：CLIP 1", "",
                     "## 钉子未生效／格号不符／版式不符／需钉子／已钉复核／原因码看图", "", "- 016:66:9 需钉子：22CLIP",
                     "", "## ○对位（不归切分，交对位／参校）", "", "- 016:1:2：x", "- 016:3:4：y", "",
                     "结论：有 1 列要处理（钉子未生效、格号不符、版式不符或需钉子）", ""])
    out = sc.job_text(rep).splitlines()
    assert out[0] == "- 016:66:9 需钉子：22CLIP"
    assert "- ○对位（不归切分）2 列，明细见 report.md" in out
    assert out[-3:] == ["- 处置计数（按列）：需钉子 1", "- 逐格 flags：CLIP 1",
                        "结论：有 1 列要处理（钉子未生效、格号不符、版式不符或需钉子）"]


def test_block_tall_is_structural_even_with_lv():
    # 殿本 vol06 147:3:3：格线对、字块连上长竖线；旧版只有 Lv 判「公用清格」，现在字块过高要进「需钉子」
    rows = {"cell_flags": [("b", 147, 3, "Lv", "3 fr 0.000 foreign 0 cut 10")],
            "block_tall": [("b", 147, 3, 3.34, "3 字块高 427px 格高 128px boundary_ink")]}
    (r,) = sc.aggregate("b", rows, set(), {}, skip=set())
    assert (r["列"], r["处置"], r["结构分"]) == ("b:147:3", "需钉子", 3)
    assert r["例格"].startswith("字块过高×3.34")


def test_col_geometry_page_coords():
    """格几何用整页坐标：格框取 quad_page、字框取 bbox_page；夹注 a/b 分开记（seg gate R020）。"""
    from types import SimpleNamespace as NS

    from guji_manager import seg_check as sc
    def q(y0, y1):
        return [[10, y0], [0, y0], [0, y1], [10, y1]]
    rs = {"cells": {"columns": [{"col": 2, "cells": [
        {"slot": 2, "sub": None, "quad_page": q(300.4, 500)}, {"slot": 1, "sub": None, "quad_page": q(100, 300.4)},
        {"slot": 3, "sub": "a", "quad_page": q(500, 700)}, {"slot": 3, "sub": "b", "quad_page": q(500, 700)}]}]}}
    ci = NS(columns=[NS(col=2, chars=[NS(slot=1, sub=None, bbox_page=[1.2, 110, 9, 290]),
                                      NS(slot=2, sub=None, bbox_page=None)])])
    assert sc.col_geometry(rs, ci) == {2: "1:0,100,10,300;2:0,300,10,500;3a:0,500,10,700;3b:0,500,10,700#1:1,110,9,290"}


def test_align_pair_on_noref_page_is_hint():
    """册配置声明没有逐列参校（reference_profile text／none）的页，只有 pair 的对位串错是放行少凑够门槛，降成提示；
    split／run 照算结构（全唐文 11-17 b1 闸 039:78:1）。"""
    rows = {"align_drift": [("b", 78, 1, "pair", "NnNnnnNNNnNN"), ("b", 78, 2, "split", "bnOO"),
                            ("b", 79, 1, "pair", "NnNnnnNNNnNN")]}
    out = {r["列"]: (r["类"], r["处置"], r["结构分"]) for r in sc.aggregate("b", rows, set(), {}, skip=set(), noref_pages={78})}
    assert out["b:78:1"] == ("提示", "对位串错·无逐列参校", 0)
    assert out["b:78:2"][1] == "需钉子" and out["b:79:1"][1] == "需钉子"


def test_ink_loss_is_cv_disposition():
    """清界行抹笔（erased）、字框外丢墨（bbox_drop）→「cv丢笔」，排在需钉子前；同列另有漏切块也归 cv丢笔（单字成列「制」，全唐文 R038）。"""
    rows = {"erased": [("b", 121, 1, 1128, "bbox [262, 1214, 281, 1304]")],
            "bbox_drop": [("b", 33, 7, "5", "墨 2716px bbox [215, 851, 258, 1034]")],
            "orphan": [("b", 33, 7, 0.49, "mid 墨 2739px bbox [215, 851, 258, 1039]")]}
    out = sc.aggregate("b", rows, set(), {}, skip=set())
    got = {r["列"]: (r["类"], r["处置"]) for r in out}
    assert got == {"b:121:1": ("结构", "cv丢笔"), "b:33:7": ("结构", "cv丢笔")}
    from guji_manager.seg_gate import STRUCT_ACTS
    assert "cv丢笔" in STRUCT_ACTS


def test_override_pins(tmp_path, monkeypatch):
    """page_map_overrides 里带 cuts／slots 的行算钉子（drop、只改 pitch 的不算；别册的不算）。"""
    f = tmp_path / "ov.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in [
        {"vol": "039", "page": 78, "col": 1, "slots": [1, 2], "cuts": [1, 200, 400], "col_h": 450},
        {"vol": "039", "page": 18, "col": 9, "cuts": [1, 300], "col_h": 310},
        {"vol": "039", "page": 5, "col": 2, "slots": [2, 3]},
        {"vol": "039", "page": 6, "col": 1, "pitch": "free"},
        {"vol": "039", "page": 7, "col": 1, "drop": True},
        {"vol": "040", "page": 78, "col": 1, "slots": [1]},
    ]) + "\n\n", encoding="utf-8")

    class B:
        params = {"row_segment": {"page_map_overrides": "ov.jsonl"}}
    monkeypatch.setattr(sc, "_book_of", lambda b: B)
    import guji_manager._cv as cvm
    monkeypatch.setattr(cvm, "corpus_path", lambda rel: tmp_path / rel, raising=False)
    assert sc.override_pins("039") == {(78, 1), (18, 9), (5, 2)}
    B.params = {}
    assert sc.override_pins("039") == set()


def test_pinned_column_with_struct_is_review_not_need_pin():
    """钉子列（含覆盖行钉子）上有结构旗记「已钉·复核」，不进闸的「需钉子」。"""
    rows = {"align_drift": [("b", 78, 1, "pair", "NnNnnn")]}
    (r,) = sc.aggregate("b", rows, {(78, 1)}, {}, skip=set())
    assert r["处置"] == "已钉·复核"


def test_dp_fail_cols_and_hint(tmp_path):
    d = tmp_path / "1" / "row_segment"
    d.mkdir(parents=True)
    cols = [{"col": 1, "error": None}, {"col": 2, "error": "弹性 DP 无解"}, {"col": 3, "error": "未过交接闸: x"}]
    (d / "p0113.json").write_text(json.dumps({"cells": {"columns": cols}}), encoding="utf-8")
    (d / "p0009.json").write_text(json.dumps({"cells": {"columns": [{"col": 1}]}}), encoding="utf-8")
    got = sc.dp_fail_cols(tmp_path, "1")
    assert got == [(113, 2)]
    assert sc.dp_fail_cols(tmp_path, "1", {9}) == []
    assert sc.dp_fail_cols(tmp_path, "2") == []
    assert "blank_column_grid: true" in sc.dp_fail_hint("1", got, False)[0]
    assert sc.dp_fail_hint("1", got, True) == [] and sc.dp_fail_hint("1", [], False) == []


def test_char_tall_counts_as_structure():
    """premain TALL 并进 seg check：字块格高离群记 CTALL，算结构（权重同 TALL），已钉列记「已钉·复核」。"""
    rows = {"char_tall": [("b", 5, 1, "tall", "格4 高249＝1.71×中位 146"), ("b", 5, 2, "tall", "格3 高300＝1.7×中位 176")]}
    out = {r["列"]: (r["处置"], r["结构分"]) for r in sc.aggregate("b", rows, {(5, 2)}, {}, skip=set())}
    assert out == {"b:5:1": ("需钉子", 3), "b:5:2": ("已钉·复核", 3)}


def test_clip_end_low_only_demotes_when_switched_on():
    """末格 CLIP 且边线压墨 0：缺省仍按结构报；clip_end_low 开了降成提示。边线有墨的、列首的不动。"""
    rows = {
        "seg_defect": [("b", 5, 1, "clipped", "21 同字墨高 0.78 宽 0.98（参照 16 个） 边线压墨 0.00 端末"),
                       ("b", 5, 2, "clipped", "21 同字墨高 0.70 宽 0.98（参照 16 个） 边线压墨 0.35 端末"),
                       ("b", 5, 3, "clipped", "1 同字墨高 0.78 宽 0.98（参照 16 个） 边线压墨 0.00 端首")],
        "edge_ink": [], "edge_frame_only": [],
    }
    off = {r["列"]: r["处置"] for r in sc.aggregate("b", rows, set(), {}, skip=set(), clip_only_look=False)}
    assert off == {"b:5:1": "需钉子", "b:5:2": "需钉子", "b:5:3": "需钉子"}
    on = {r["列"]: r["处置"] for r in sc.aggregate("b", rows, set(), {}, skip=set(), clip_end_low=True, clip_only_look=False)}
    assert on == {"b:5:1": "末格切笔·边线无墨", "b:5:2": "需钉子", "b:5:3": "需钉子"}


def test_defect_rows_end_tag_only_when_clip_end_low_on(monkeypatch, tmp_path):
    """clip_end_low 关着：传给 seg_defect 的选项不带 clip_end_tag（特征文字逐字不变）；开着才带。"""
    from guji_manager import seg_check as sc
    from guji_manager.review import seg_defect as sd
    import guji_manager._cv as cv
    seen = []
    monkeypatch.setattr(sd, "book_flags", lambda b, store, cache, opts, pages=None: (seen.append(dict(opts)) or ([], {})))
    monkeypatch.setattr(sd, "_pages_of", lambda store, b: [1])
    monkeypatch.setattr(sd, "book_id_of", lambda ws: "")
    monkeypatch.setattr(cv, "ProductStore", lambda p: None)
    monkeypatch.setattr(cv, "ImageCache", lambda p: None)
    monkeypatch.setattr(cv, "products_root", lambda: tmp_path)
    monkeypatch.setattr(cv, "cache_root", lambda: tmp_path)
    for on in (False, True):
        monkeypatch.setattr(sc, "book_config", lambda ws, on=on: {"clip_end_low": True} if on else {})
        sc.defect_rows(["b"], None, {}, tmp_path)
    assert "clip_end_tag" not in seen[0] and seen[1].get("clip_end_tag") is True


def test_jz_geo_rows_narrow_pair_and_flat_cell(tmp_path):
    """夹注半格宽异常 JZN、夹注并成正文格 JZFLAT：只读 row_segment／cell_shrink／char_decide，不要列图（全唐文 12-10）。"""
    import json
    from guji_manager import seg_check
    b = tmp_path / "068"
    for d in ("row_segment", "cell_shrink", "char_decide"):
        (b / d).mkdir(parents=True)

    def cell(slot, sub, x0, x1):
        return {"slot": slot, "sub": sub, "kind": "jiazhu_" + sub, "x0": x0, "x1": x1, "y0": 0, "y1": 100}
    (b / "row_segment" / "p0032.json").write_text(json.dumps({"cells": {"columns": [
        {"col": 4, "cells": [cell(20, "a", 260, 352), cell(20, "b", 6, 260), cell(21, "a", 190, 352), cell(21, "b", 6, 190)]}]}}))
    (b / "cell_shrink" / "p0032.json").write_text(json.dumps({"char_index": {"columns": [{"col": 4, "chars": [
        {"slot": 5, "sub": None, "cell_type": "char", "bbox_col": [10, 0, 330, 170]},
        {"slot": 6, "sub": None, "cell_type": "char", "bbox_col": [10, 0, 330, 170]},
        {"slot": 7, "sub": None, "cell_type": "char", "bbox_col": [10, 0, 120, 170]}]}]}}))
    (b / "char_decide" / "p0032.json").write_text(json.dumps({"char_decide": {"columns": [{"col": 4, "chars": [
        {"slot": 5, "sub": None, "char": "翔", "admit": False},
        {"slot": 6, "sub": None, "char": "王", "admit": False},
        {"slot": 7, "sub": None, "char": "好", "admit": False}]}]}}))
    rows = seg_check.jz_geo_rows(["068"], None, tmp_path)
    assert [(r[1], r[2], r[3], r[4].split()[0]) for r in rows] == [(32, 4, "JZN", "20"), (32, 4, "JZFLAT", "5")]


def test_jz_geo_rows_ref_confirmed_pair_is_hint_only(tmp_path):
    """窄字挨宽字（十｜漢）：两半参校字都在字形前 3 名 → 不报 JZN、记进 ref_ok；一半对不上（缝切进字里）→ 照报（三史 12-29）；
    邻格对不上不算在这一格头上（2027-01-01）。"""
    import json
    from guji_manager import seg_check
    b = tmp_path / "06"
    for d in ("row_segment", "cell_shrink", "char_decide", "align_ref", "glyph_match"):
        (b / d).mkdir(parents=True)

    def cell(slot, sub, x0, x1):
        return {"slot": slot, "sub": sub, "kind": "jiazhu_" + sub, "x0": x0, "x1": x1, "y0": 0, "y1": 100}

    def col(n, flags=()):
        return {"col": n, "flags": list(flags), "cells": [cell(5, "a", 70, 200), cell(5, "b", 0, 70)]}
    (b / "row_segment" / "p0003.json").write_text(json.dumps({"cells": {"columns": [
        col(1), col(2), col(3), col(4, ["layout_shift-1：x"])]}}))
    (b / "cell_shrink" / "p0003.json").write_text(json.dumps({"char_index": {"columns": []}}))
    (b / "char_decide" / "p0003.json").write_text(json.dumps({"char_decide": {"columns": []}}))

    def cid(c, s):
        return f"06:3:{c}:{s}"
    ref = {(c, s): r for c in (1, 2, 3, 4) for s, r in (("5a", "漢"), ("5b", "十"), ("6a", "過"))}
    seen = {**ref, (2, "5b"): "千", (3, "6a"): "遇"}            # 2 列 b 半对不上；3 列下邻格有反证
    (b / "align_ref" / "p0003.json").write_text(json.dumps({"align_ref": {"coord": [
        {"id": cid(c, s), "ref_char": r} for (c, s), r in ref.items()]}}))
    (b / "glyph_match" / "p0003.json").write_text(json.dumps({"glyph_match": {"columns": [
        {"col": c, "chars": [{"id": cid(c, s), "slot": int(s[0]), "sub": s[1], "candidates": [[seen[(c, s)], 0.9]]}
                             for s in ("5a", "5b", "6a")]} for c in (1, 2, 3, 4)]}}))
    ok = []
    rows = seg_check.jz_geo_rows(["06"], None, tmp_path, ref_ok=ok)
    assert [(r[2], r[3]) for r in rows] == [(2, "JZN"), (4, "JZN")]
    assert ok == [("06", 3, 1, "JZN", "5ab×0.54"), ("06", 3, 3, "JZN", "5ab×0.54")]
    got = seg_check.aggregate("06", {"geo_ref_ok": ok}, set(), {}, set())
    assert [(r["列"], r["处置"]) for r in got] == [("06:3:1", "格高·参校证实"), ("06:3:3", "格高·参校证实")]


def test_jz_geo_rows_flat_single_char_is_hint_only(tmp_path):
    """宽扁但看得出是一个字的不报 JZFLAT、记进 ref_ok（三史 01-01：印章红点撑宽的单字）：定下的字就是整理本字，或字形库首位够像；
    两个小字并出来的怪字两样都没有 → 照报（三國志 13:84:2:15 的「駰」0.912）。"""
    import json
    from guji_manager import seg_check
    b = tmp_path / "13"
    for d in ("row_segment", "cell_shrink", "char_decide", "align_ref", "glyph_match"):
        (b / d).mkdir(parents=True)
    ids = {s: f"13:84:2:{s}" for s in (5, 6, 7)}
    (b / "row_segment" / "p0084.json").write_text(json.dumps({"cells": {"columns": [{"col": 2, "cells": []}]}}))
    (b / "cell_shrink" / "p0084.json").write_text(json.dumps({"char_index": {"columns": [{"col": 2, "chars": [
        {"id": i, "slot": s, "sub": None, "cell_type": "char", "bbox_col": [5, 0, 205, 110]} for s, i in ids.items()]}]}}))
    (b / "char_decide" / "p0084.json").write_text(json.dumps({"char_decide": {"columns": [{"col": 2, "chars": [
        {"slot": 5, "sub": None, "char": "字", "admit": False}, {"slot": 6, "sub": None, "char": "孤", "admit": False},
        {"slot": 7, "sub": None, "char": "駰", "admit": False}]}]}}))
    (b / "align_ref" / "p0084.json").write_text(json.dumps({"align_ref": {"coord": [{"id": ids[5], "ref_char": "字"}]}}))
    (b / "glyph_match" / "p0084.json").write_text(json.dumps({"glyph_match": {"columns": [{"col": 2, "chars": [
        {"id": ids[5], "candidates": [["宗", 0.88]]}, {"id": ids[6], "candidates": [["孤", 0.97]]},
        {"id": ids[7], "candidates": [["駰", 0.912]]}]}]}}))
    ok = []
    rows = seg_check.jz_geo_rows(["13"], None, tmp_path, ref_ok=ok)
    assert [(r[3], r[4].split()[0]) for r in rows] == [("JZFLAT", "7")]
    assert ok == [("13", 84, 2, "JZFLAT", "5×1.82"), ("13", 84, 2, "JZFLAT", "6×1.82")]


def test_jz_geo_rows_skips_cover_tpl_column(tmp_path):
    """卷首题列（cv cover_tpl_dp 一字一格）：字块被印章噪点连宽不是夹注并格，JZFLAT 不查；同页非题列照查（汉书38:2:2、40:2:1，P1）。"""
    import json
    from guji_manager import seg_check
    b = tmp_path / "038"
    for d in ("row_segment", "cell_shrink", "char_decide"):
        (b / d).mkdir(parents=True)
    (b / "row_segment" / "p0002.json").write_text(json.dumps({"cells": {"columns": [
        {"col": 2, "flags": ["roster", "cover_tpl"], "cells": []}, {"col": 3, "flags": ["roster"], "cells": []}]}}))
    chars = [{"slot": 5, "sub": None, "cell_type": "char", "bbox_col": [10, 0, 330, 170]}]
    (b / "cell_shrink" / "p0002.json").write_text(json.dumps({"char_index": {"columns": [
        {"col": 2, "chars": chars}, {"col": 3, "chars": chars}]}}))
    adm = {"slot": 5, "sub": None, "char": "翔", "admit": False}
    (b / "char_decide" / "p0002.json").write_text(json.dumps({"char_decide": {"columns": [
        {"col": 2, "chars": [adm]}, {"col": 3, "chars": [adm]}]}}))
    rows = seg_check.jz_geo_rows(["038"], None, tmp_path)
    assert [(r[1], r[2], r[3]) for r in rows] == [(2, 3, "JZFLAT")]



def test_jz_geo_rows_falls_back_to_seed_admit(tmp_path):
    """旧包（殿本 cv 0.7.x）没有 char_decide，放行与否读 seed_admit：整格装两个夹注字的宽扁格照样报 JZFLAT（殿本 21:225:1:2，12-28）。"""
    import json
    from guji_manager import seg_check
    b = tmp_path / "21"
    for d in ("row_segment", "cell_shrink", "seed_admit"):
        (b / d).mkdir(parents=True)
    (b / "row_segment" / "p0225.json").write_text(json.dumps({"cells": {"columns": [{"col": 1, "cells": []}]}}))
    (b / "cell_shrink" / "p0225.json").write_text(json.dumps({"char_index": {"columns": [{"col": 1, "chars": [
        {"slot": 2, "sub": None, "cell_type": "char", "bbox_col": [7, 134, 197, 237]},
        {"slot": 3, "sub": None, "cell_type": "char", "bbox_col": [41, 240, 167, 360]}]}]}}))
    (b / "seed_admit" / "p0225.json").write_text(json.dumps({"seed_admit": {"columns": [{"col": 1, "chars": [
        {"slot": 2, "sub": None, "char": "晚", "admit": False},
        {"slot": 3, "sub": None, "char": "皆", "admit": True}]}]}}))
    rows = seg_check.jz_geo_rows(["21"], None, tmp_path)
    assert [(r[1], r[2], r[3], r[4].split()[0]) for r in rows] == [(225, 1, "JZFLAT", "2")]


def test_frame_flags_not_cosmetic():
    """列端带框线 Fend／同字对照 FRAME 不再当装饰（CV2 12-10，全唐文 054）。"""
    rows = {"cell_flags": [("b", 5, 1, "FOR", "x"), ("b", 5, 2, "Fend", "y"), ("b", 5, 3, "FOR,Fend", "z")],
            "seg_defect": [("b", 5, 4, "frame_residue", "7 带框 重")], "edge_ink": [], "edge_frame_only": []}
    out = {r["列"]: r["处置"] for r in sc.aggregate("b", rows, set(), {}, skip=set())}
    assert out == {"b:5:1": "公用清格", "b:5:2": "带框线·看图", "b:5:3": "带框线·看图", "b:5:4": "带框线·看图"}
    assert "带框线·看图" in sc.LOOK


def test_defect_rows_failure_is_collected_and_run_refuses(monkeypatch, tmp_path):
    """同字对照切坏检测没跑成（缺 torch 等）：记进 incomplete，run() 缺省报错（待办 #11），--allow-incomplete 才越过。"""
    import pytest
    from guji_manager import seg_check as sc
    from guji_manager.review import seg_defect as sd
    import guji_manager._cv as cv

    def boom(*a, **k):
        raise ModuleNotFoundError("No module named 'torch'")
    monkeypatch.setattr(sd, "book_flags", boom)
    monkeypatch.setattr(sd, "_pages_of", lambda store, b: [1])
    monkeypatch.setattr(sd, "book_id_of", lambda ws: "")
    for n in ("ProductStore", "ImageCache"):
        monkeypatch.setattr(cv, n, lambda p: None, raising=False)
    monkeypatch.setattr(cv, "products_root", lambda: tmp_path, raising=False)
    monkeypatch.setattr(cv, "cache_root", lambda: tmp_path, raising=False)
    inc: list = []
    assert sc.defect_rows(["b"], None, {}, tmp_path, inc) == [] and "torch" in inc[0]
    monkeypatch.setattr(cv, "screen_seg_book", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(cv, "write_seg_screen_report", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(cv, "resolved_manual_cells", lambda b: [], raising=False)
    monkeypatch.setattr(sc, "override_pins", lambda b: set())
    monkeypatch.setattr(sc, "noref_pages", lambda b, p: set())
    with pytest.raises(SystemExit) as e:
        sc.run(["b"], tmp_path / "o", defect=True, cell_checks=False, ws=tmp_path)
    assert "没跑成" in str(e.value) and "--allow-incomplete" in str(e.value)


def test_run_refuses_when_cut_through_off(monkeypatch, tmp_path):
    """cv 回报 cut_through_off（没 torch／权重不跑劈字检查）：run() 缺省报错。"""
    import pytest
    from guji_manager import seg_check as sc
    import guji_manager._cv as cv

    def fake_screen(b, pages, a, rows, counts, cell_checks=True):
        counts[b] = {"cut_through_off": 1}
    monkeypatch.setattr(cv, "screen_seg_book", fake_screen, raising=False)
    monkeypatch.setattr(cv, "write_seg_screen_report", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(cv, "resolved_manual_cells", lambda b: [], raising=False)
    monkeypatch.setattr(cv, "products_root", lambda: tmp_path, raising=False)
    monkeypatch.setattr(sc, "override_pins", lambda b: set())
    monkeypatch.setattr(sc, "noref_pages", lambda b, p: set())
    monkeypatch.setattr(sc, "char_tall_rows", lambda *a, **k: [])
    monkeypatch.setattr(sc, "jz_geo_rows", lambda *a, **k: [])
    with pytest.raises(SystemExit) as e:
        sc.run(["b"], tmp_path / "o", defect=False, ws=tmp_path)
    assert "cut_through" in str(e.value)


def test_mark_nonbody_and_page_suspects():
    from guji_manager import seg_check as sc
    rows = [{"列": "32:120:1", "处置": "需钉子"}, {"列": "32:120:2", "处置": "版式不符"}, {"列": "32:120:3", "处置": "需钉子"},
            {"列": "32:121:1", "处置": "需钉子"}, {"列": "32:5:1", "处置": "公用清格"}, {"列": "32:120:4", "处置": "公用清格"}]
    sus = sc.page_suspects(rows)
    assert sus == [("32", 120, 3, ["1", "2", "3"])]       # 同页 3 列结构类才算整页型
    assert sc.mark_nonbody(rows, {("32", 120)}) == 4      # 含 120 页只有装饰旗（Lh 等）的公用清格列
    assert [r["处置"] for r in rows[:3]] == [sc.NONBODY_ACT] * 3 and rows[0]["原处置"] == "需钉子"
    assert rows[5]["处置"] == sc.NONBODY_ACT and rows[5]["原处置"] == "公用清格"
    assert rows[3]["处置"] == "需钉子" and rows[4]["处置"] == "公用清格"
    assert sc.page_suspects(rows) == []                    # 非正文页不再算结构列


def test_clip_only_column_is_downgraded_to_look():
    """只带 CLIP 的列降成「单旗CLIP·看图」（汉书35 人核 7/7 好）；CLIP＋任何几何类旗仍是需钉子；关了开关回到需钉子。"""
    rows = {"seg_defect": [("b", 6, 1, "clipped", "21 同字墨高 0.77"),
                           ("b", 6, 2, "clipped", "21 同字墨高 0.77"), ("b", 6, 2, "merged", "3 同字墨高 1.6")]}
    on = {r["列"]: r["处置"] for r in sc.aggregate("b", rows, set(), {}, skip=set())}
    assert on == {"b:6:1": "单旗CLIP·看图", "b:6:2": "需钉子"}
    off = {r["列"]: r["处置"] for r in sc.aggregate("b", rows, set(), {}, skip=set(), clip_only_look=False)}
    assert off == {"b:6:1": "需钉子", "b:6:2": "需钉子"}


def test_affected_pages_clip_geom():
    import json as _j
    rows = [
        {"列": "b:5:1", "处置": "需钉子", "各项": _j.dumps({"CLIP": 1, "PITCH": 1})},
        {"列": "b:6:2", "处置": "单旗CLIP·看图", "各项": _j.dumps({"CLIP": 1, "FOR": 1})},      # 单旗：不算
        {"列": "b:7:3", "处置": "需钉子", "各项": _j.dumps({"HALF": 1})},                      # 无 CLIP：不算
        {"列": "b:8:1", "处置": "需钉子", "各项": _j.dumps({"CLIP": 1, "TALL": 1})},
        {"列": "b:9:1", "处置": "需钉子", "各项": _j.dumps({"CLIP": 1, "TALL": 1})},
        {"列": "b:10:1", "处置": "需钉子", "各项": _j.dumps({"CLIP": 1, "CUT": 1})},
        {"列": "b:11:1", "处置": "卷首页", "各项": _j.dumps({"CLIP": 1, "TALL": 1})},            # 卷首页排除
    ]
    found = sc.affected_pages(rows)
    assert found == {"clip_geom": {"b": {5, 8, 9, 10}}}
    lines = [_j.loads(x) for x in sc.affected_jsonl_lines(found)]
    assert lines == [{"book": "b", "step": "seg_check", "pages": [5, "8-10"], "set": {"detector": "clip_geom"},
                      "why": "clip_geom 检测器 seg check"}]


def test_col_scores_reads_cut_gate_pages(tmp_path):
    d = tmp_path / "b" / "cut_gate"
    d.mkdir(parents=True)
    (d / "p0003.json").write_text(json.dumps({"row_segment_gate_manifest": {"columns": [
        {"col": 1, "col_score": 0.62}, {"col": 2}, {"col": 3, "col_score": 0.995}]}}), encoding="utf-8")
    (d / "p0004.json").write_text(json.dumps({"row_segment_gate_manifest": {"columns": [{"col": 1, "col_score": 0.9}]}}), encoding="utf-8")
    assert sc.col_scores(tmp_path, "b") == {(3, 1): 0.62, (3, 3): 0.995, (4, 1): 0.9}
    assert sc.col_scores(tmp_path, "b", {4}) == {(4, 1): 0.9}
    assert sc.col_scores(tmp_path, "nope") == {}


def test_tiers_and_ranked_order():
    assert sc.tier_of("需钉子", None) == "A" and sc.tier_of("公用清格", 0.35) == "A"
    assert sc.tier_of("带框线·看图", 0.02) == "B" and sc.tier_of("公用清格", 0.12) == "B"
    assert sc.tier_of("公用清格", 0.02) == "C" and sc.tier_of("已钉", None) == "C"
    assert sc.tier_of("非正文页（不处理）", 0.9) == "−" and sc.tier_of("卷首页", 0.9) == "−"
    rows = [{"列": "b:1:1", "类": "结构", "处置": "公用清格", "结构分": 0, "装饰分": 1, "各项": "{}", "例格": ""},
            {"列": "b:1:2", "类": "结构", "处置": "带框线·看图", "结构分": 0, "装饰分": 1, "各项": "{}", "例格": ""},
            {"列": "b:1:3", "类": "结构", "处置": "需钉子", "结构分": 3, "装饰分": 0, "各项": "{}", "例格": ""},
            {"列": "b:1:4", "类": "结构", "处置": "公用清格", "结构分": 0, "装饰分": 1, "各项": "{}", "例格": ""}]
    scores = {"b:1:1": 0.88, "b:1:2": 0.97, "b:1:3": 0.99, "b:1:4": 0.99, "b:1:5": 0.70, "b:1:6": 0.95, "b:1:7": 0.60}
    out = sc.apply_tiers([dict(r) for r in rows], scores, score_look=0.10, no_add={"b:1:7"})
    assert [(r["列"], r["档"]) for r in out] == [("b:1:3", "A"), ("b:1:5", "A"), ("b:1:1", "B"), ("b:1:2", "B"), ("b:1:4", "C")]
    assert next(r for r in out if r["列"] == "b:1:5")["处置"] == "分数·看图"
    assert next(r for r in out if r["列"] == "b:1:3")["切对概率"] == "0.990"
    # 不开 score_look：只加字段不补行
    assert len(sc.apply_tiers([dict(r) for r in rows], scores)) == 4


def test_char_tall_exempts_ref_confirmed_cells(tmp_path, monkeypatch):
    """高字挨着扁字（萬｜一）：参校字证实、邻格无反证 → 不报 CTALL、记进 ref_ok；没证实的（太守并一格）照报；不给 ref_ok 照旧全报。"""
    from guji_manager import seg_premain
    hits = [("06", 5, 1, "TALL", "格4 高 177＝1.69×中位 105"), ("06", 5, 2, "TALL", "格13 高 210＝1.81×中位 116"),
            ("06", 5, 3, "INK_BLANK", "x")]
    monkeypatch.setattr(seg_premain, "run", lambda *a, **k: hits)
    monkeypatch.setattr(sc, "_ref_conf", lambda *a: {(1, 3, ""): True, (1, 4, ""): True, (2, 13, ""): False})
    ok: list = []
    assert [r[:4] for r in sc.char_tall_rows(["06"], None, tmp_path, ref_ok=ok)] == [("06", 5, 2, "tall")]
    assert [r[:4] for r in ok] == [("06", 5, 1, "CTALL")]
    assert len(sc.char_tall_rows(["06"], None, tmp_path)) == 2


def test_tail_frame_is_structural():
    """末格只框住版框线、整理本说有字：少分了一格，算结构（三史 12-29）。"""
    out = sc.aggregate("b", {"tail_frame": [("b", 5, 1, 21, "末格只有版框线")]}, set(), {}, skip=set())
    assert (out[0]["处置"], out[0]["结构分"]) == ("需钉子", 5) and "末格框线少一格 21" in str(out[0])


def test_char_tall_exempts_box_that_ate_neighbour_head(tmp_path, monkeypatch):
    """默认字块多吃了下一字的头、窄切候选对得上参校字 → 不报；候选只盖住半格（两字并一格）、格本身就高、候选不像 → 照报。"""
    import json

    from guji_manager import seg_premain
    def put(step, key, val):
        d = tmp_path / "06" / step
        d.mkdir(parents=True)
        (d / "p0005.json").write_text(json.dumps({key: val}), encoding="utf-8")
    # 列 → (格高, 候选块高, 候选字, 相似度)
    cols = {1: (140, 125, "常", .98), 2: (150, 90, "常", .99), 3: (170, 150, "常", .99), 4: (140, 125, "黨", .98), 5: (140, 125, "常", .93)}
    put("row_segment", "cells", {"columns": [{"col": c, "cells": [{"slot": 4, "sub": None, "y0": 0, "y1": h}]} for c, (h, *_r) in cols.items()]})
    put("cell_shrink", "char_index", {"columns": [{"col": c, "chars": [{"slot": 4, "sub": None, "cand_variants": [
        {"cand_idx": 0, "bbox_col": [0, 0, 90, 185]}, {"cand_idx": 1, "bbox_col": [0, 0, 90, vh]}]}]} for c, (_h, vh, *_r) in cols.items()]})
    put("glyph_match", "glyph_match", {"columns": [{"col": c, "chars": [{"id": f"06:5:{c}:4", "slot": 4, "candidates": [["黨", .94]], "cand_variants": [
        {"cand_idx": 0, "candidates": [["黨", .94]]}, {"cand_idx": 1, "candidates": [[ch, cov]]}]}]} for c, (_h, _v, ch, cov) in cols.items()]})
    put("align_ref", "align_ref", {"coord": [{"id": f"06:5:{c}:4", "ref_char": "常"} for c in cols]})
    monkeypatch.setattr(seg_premain, "run", lambda *a, **k: [("06", 5, c, "TALL", "格4 高 185＝1.85×中位 100") for c in cols])
    ok: list = []
    assert [r[2] for r in sc.char_tall_rows(["06"], None, tmp_path, ref_ok=ok)] == [2, 3, 4, 5]
    assert [(r[2], r[3]) for r in ok] == [(1, "CTALL")]
