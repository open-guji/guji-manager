"""整列漏切自检 col_leak（汉书 13:24/26/32、14:141 型：整列没切、字没进文本，原检查全绿）。"""
from __future__ import annotations

import json

import numpy as np

from guji_manager import col_leak as CL

H, W, NC, CW = 600, 1000, 8, 100        # 8 列，每列宽 100，从 x=100 起（规范空间，列 1 在左）
X0 = 100


def _text_canvas(text_cols: set[int], frac=0.16, seed=0):
    """规范空间灰度：有字列（列号∈text_cols）里撒 16% 暗点（同真实正文列墨占比），其余白；每列左右各画一条细界行。"""
    a = np.full((H, W), 255, np.uint8)
    rng = np.random.default_rng(seed)
    for c in range(1, NC + 1):
        x0 = X0 + (c - 1) * CW
        a[10:H - 10, x0:x0 + 1] = 0
        if c in text_cols:
            blk = a[30:H - 30, x0 + 15:x0 + CW - 15]
            blk[rng.random(blk.shape) < frac] = 0
    a[10:H - 10, X0 + NC * CW:X0 + NC * CW + 1] = 0
    return a


def _pack(tmp_path, chars: dict[int, int], errors: dict[int, str] | None = None, kinds: dict[int, tuple] | None = None,
          seals=None, page_type="body", page=1, name="v"):
    errors, kinds = errors or {}, kinds or {}
    d = tmp_path / name
    for s in ("char_decide", "column_warp", "column_geometry", "border_detect_gate", "seal_detect"):
        (d / s).mkdir(parents=True, exist_ok=True)
    f = f"p{page:04d}.json"
    cols = [{"col": c, "ok": c not in errors, "error": errors.get(c), "chars": [{"id": f"1:{page}:{c}:{i}"} for i in range(chars.get(c, 0))]}
            for c in range(1, NC + 1)]
    (d / "char_decide" / f).write_text(json.dumps({"char_decide": {"columns": cols, "page": page}}), encoding="utf-8")
    wins = [{"col": c, "top_y": 20.0, "bottom_y": float(H - 20),
             "left_line": {"x_at_top": float(X0 + (c - 1) * CW), "slope": 0.0},
             "right_line": {"x_at_top": float(X0 + c * CW), "slope": 0.0}} for c in range(1, NC + 1)]
    (d / "column_warp" / f).write_text(json.dumps({"column_windows": {"columns": wins}}), encoding="utf-8")
    geo = [{"col": c, "col_kind": kinds.get(c, ("body", "layout"))[0], "col_kind_src": kinds.get(c, ("body", "layout"))[1]} for c in range(1, NC + 1)]
    (d / "column_geometry" / f).write_text(json.dumps({"column_geometry": {"columns": geo}}), encoding="utf-8")
    (d / "border_detect_gate" / f).write_text(json.dumps({"border_detect_gate_manifest": {"page_type": page_type}}), encoding="utf-8")
    (d / "seal_detect" / f).write_text(json.dumps({"seals": {"seals": [{"bbox": b, "kind": "seal"} for b in (seals or [])]}}), encoding="utf-8")
    return d


def _img(canvas):
    return lambda p: canvas[:, ::-1]        # 原图是规范空间的左右镜像


def test_split_columns_lost_text_are_reported_both_ways(tmp_path):
    """13:24 型：相邻两列被 col_kind_route 判 split、整列 0 格，而原图有字、右侧（列号小）正文列照常。"""
    split = ("split", "cut")
    d = _pack(tmp_path, {1: 20, 2: 20, 3: 0, 4: 0, 5: 20, 6: 20, 7: 20, 8: 20},
              {3: "未过交接闸: non_body_column：假竖线劈列", 4: "未过交接闸: non_body_column：假竖线劈列"}, {3: split, 4: split})
    # 注意：列号大＝更靠左（古籍右→左）；「左侧正文列」＝列号更大的正文列数
    r = CL.check_pack(d, _img(_text_canvas({1, 2, 3, 4, 5, 6, 7, 8})))
    assert [(x["页"], x["列"], x["原因"]) for x in r["uncovered_cols"]] == [(1, 3, "split"), (1, 4, "split")]
    assert [x["列"] for x in r["interior_zero_cols"]] == [3, 4]
    assert r["interior_zero_cols"][0]["左侧正文列"] == 4


def test_real_blank_column_is_not_reported(tmp_path):
    """真空白列（0 格、没墨）不报：页尾留白最常见。"""
    d = _pack(tmp_path, {c: 20 for c in range(1, 6)})
    r = CL.check_pack(d, _img(_text_canvas({1, 2, 3, 4, 5})))
    assert r["uncovered_cols"] == [] and r["interior_zero_cols"] == []


def test_seal_over_blank_column_is_masked(tmp_path):
    """印章压在空列上：印掩膜后不算有墨（汉书每册末页的乾隆御览之宝）。"""
    canvas = _text_canvas({1, 2, 3, 6, 7, 8})
    blob = canvas[40:300, X0 + 3 * CW + 5:X0 + 5 * CW - 5]
    blob[np.random.default_rng(3).random(blob.shape) < 0.5] = 0        # 列 4、5 被大印压成 50% 暗点
    base = {1: 20, 2: 20, 3: 20, 6: 20, 7: 20, 8: 20}
    seal = [[X0 + 3 * CW, 40, X0 + 5 * CW, 300]]
    assert CL.check_pack(_pack(tmp_path / "a", base, seals=seal), _img(canvas))["uncovered_cols"] == []
    assert [x["列"] for x in CL.check_pack(_pack(tmp_path / "b", base), _img(canvas))["uncovered_cols"]] == [4, 5]      # 不扣印就误报


def test_layout_banxin_exempt_but_cut_banxin_is_not(tmp_path):
    """第一步（layout）判的版心不报；切字兜底判的版心列有墨 0 格要报（粗笔画正文被兜底误判成版心）。"""
    canvas = _text_canvas(set(range(1, 9)))
    chars = {c: 20 for c in range(1, 9)}
    chars[4] = 0
    err = {4: "未过交接闸: non_body_column：Step1 判定本列位是版心"}
    assert CL.check_pack(_pack(tmp_path / "a", chars, err, {4: ("banxin", "layout")}), _img(canvas))["uncovered_cols"] == []
    r = CL.check_pack(_pack(tmp_path / "b", chars, {4: "未过交接闸: non_body_column：第一步没判出类型，切字兜底判定本列位是版心"}, {4: ("banxin", "cut")}), _img(canvas))
    assert [x["原因"] for x in r["uncovered_cols"]] == ["banxin_by_cut"] and len(r["banxin_by_cut"]) == 1


def test_declared_nonbody_and_non_body_page_type_skipped(tmp_path):
    canvas = _text_canvas(set(range(1, 9)))
    chars = {c: 0 for c in range(1, 9)}
    d = _pack(tmp_path / "a", chars, {c: "未过交接闸: 页级未过 L1" for c in range(1, 9)})
    assert len(CL.check_pack(d, _img(canvas))["uncovered_cols"]) == 8                    # 14:141 型：整页 0 格有正文
    assert CL.check_pack(d, _img(canvas), {"1": "table"})["uncovered_cols"] == []        # 册配置声明表页：不判
    d2 = _pack(tmp_path / "b", chars, {c: "未过交接闸: 页级未过 L1" for c in range(1, 9)}, page_type="cover")
    assert CL.check_pack(d2, _img(canvas))["uncovered_cols"] == []                       # 闸页型 cover：不判


def test_blank_page_with_thick_frame_is_quiet(tmp_path):
    """空白页只有粗版框：整页无正文列可比，用更高的绝对线，不报（汉书 01:3）。"""
    canvas = _text_canvas(set())
    canvas[10:H - 10, X0 + 7 * CW + 5:X0 + 7 * CW + 20] = 0         # 末列窗口擦到一条粗边
    d = _pack(tmp_path, {c: 0 for c in range(1, 9)}, {c: "未过交接闸: 页级未过 L1" for c in range(1, 9)})
    assert CL.check_pack(d, _img(canvas))["uncovered_cols"] == []


def test_missing_image_falls_back_to_topology_only(tmp_path):
    d = _pack(tmp_path, {1: 20, 2: 0, 3: 20, 4: 20}, {2: "弹性 DP 无解"})
    r = CL.check_pack(d, lambda p: None)
    assert r["uncovered_cols"] == [] and r["ink_pages"] == 0
    assert [x["原因"] for x in r["interior_zero_cols"]] == ["dp_fail"]


def test_metric_lines_missing_is_null_not_zero(tmp_path):
    d = _pack(tmp_path, {1: 20, 2: 0, 3: 20}, {2: "弹性 DP 无解"})
    lines = CL.metric_lines("bk", "01", CL.check_pack(d, lambda p: None), "2026-12-22T00:00:00Z")
    by = {x["tag"].rsplit(".", 1)[1]: x for x in lines}
    assert by["UNCOVERED_INK_COLS"]["value"] is None and by["UNCOVERED_INK_COLS"]["quality"] == "MISSING"   # 没原图：算不出，不写 0
    assert "INTERIOR_ZERO_COLS" not in by and by["UNCOVERED_INK_PAGES6"]["quality"] == "MISSING"
    assert by["EDGE_STRIP_PAGES"]["window"] == "vol" and by["EDGE_STRIP_PAGES"]["unit"] == "pages"


def test_short_column_of_two_chars_is_caught_by_densest_segment(tmp_path):
    """18:86 第 4 列「飛也」型：只有两三个字的短列，全列墨占比被稀释到 0.02，看最浓一段才分得出；真空列仍不报。"""
    canvas = _text_canvas({1, 2, 3, 5, 6, 7, 8})
    blk = canvas[30:130, X0 + 3 * CW + 15:X0 + 4 * CW - 15]            # 列 4 只在上端 100 行有字（占列高 1/6）
    blk[np.random.default_rng(5).random(blk.shape) < 0.16] = 0
    chars = {c: 20 for c in (1, 2, 3, 5, 6, 7, 8)}
    r = CL.check_pack(_pack(tmp_path, chars, {4: "弹性 DP 无解"}), _img(canvas))
    assert [(x["列"], x["原因"]) for x in r["uncovered_cols"]] == [(4, "dp_fail")] and r["uncovered_cols"][0]["最浓段"] >= 0.07
    # 同样的页，列 4 真空：不报
    r2 = CL.check_pack(_pack(tmp_path / "b", chars, {4: "弹性 DP 无解"}), _img(_text_canvas({1, 2, 3, 5, 6, 7, 8})))
    assert r2["uncovered_cols"] == []


def test_close_check_item_2f_warns_only_by_default(tmp_path, monkeypatch):
    """close-check 2f：缺省只告警（status pass、detail 带 ⚠），mode＝block 才 fail；读不到原图 skip（不当没问题）。"""
    from types import SimpleNamespace as NS
    from guji_manager import page_leak as PL
    from guji_manager import round_check as RC
    from guji_manager.ops import close_check as CC
    _pack(tmp_path / "root", {c: 20 for c in range(1, 9)} | {3: 0}, {3: "未过交接闸: non_body_column：假竖线劈列"}, {3: ("split", "cut")}, name="bk")
    monkeypatch.setattr(RC, "nonbody_pages", lambda b: ({}, "x"))
    monkeypatch.setattr(RC, "_book_yaml", lambda b: None)
    monkeypatch.setattr(PL, "raw_image_fn", lambda ws, y: _img(_text_canvas(set(range(1, 9)))))
    store = NS(root=tmp_path / "root")
    it = CC._col_leak("bk", [1], store, tmp_path)
    assert it["status"] == "pass" and "⚠只告警：1 列" in it["detail"] and it["data"]["uncovered_cols"][0]["原因"] == "split"
    monkeypatch.setattr(CL, "load_thresholds", lambda p=None: {**json.loads(CL.THRESHOLD_FILE.read_text(encoding="utf-8")),
                                                               "uncovered": {**json.loads(CL.THRESHOLD_FILE.read_text(encoding="utf-8"))["uncovered"], "mode": "block"}})
    assert CC._col_leak("bk", [1], store, tmp_path)["status"] == "fail"
    monkeypatch.setattr(PL, "raw_image_fn", lambda ws, y: (lambda p: None))
    assert CC._col_leak("bk", [1], store, tmp_path)["status"] == "skip"


def _strip_canvas(text_cols: set[int], right_strip=True, frac=0.16, seed=1):
    a = _text_canvas(text_cols)
    if right_strip:                                  # 规范空间最右侧（原图左缘）外 5–95 像素有半列字
        rng = np.random.default_rng(seed)
        blk = a[30:H - 30, X0 + NC * CW + 10:X0 + NC * CW + 90]
        blk[rng.random(blk.shape) < frac] = 0
    return a


def test_edge_strip_half_column_beyond_outermost_line_is_reported(tmp_path):
    """三国志 07:105 型：一侧最外列空（外框边距当成整列），另一侧最外线之外有被页图裁掉半边的真字列，没列没格。"""
    d = _pack(tmp_path, {1: 0, **{c: 20 for c in range(2, 9)}})
    r = CL.check_pack(d, _img(_strip_canvas({2, 3, 4, 5, 6, 7, 8})))
    assert [(x["页"], x["缘"]) for x in r["edge_strip_pages"]] == [(1, "左")]
    assert r["edge_strip_pages"][0]["对侧空列"] == 1
    assert r["edge_strip_pages"][0]["墨比"] >= 0.7
    assert r["uncovered_cols"] == []                  # 空列本身是白的（外框边距），不是 0 格有墨列


def test_edge_strip_quiet_when_no_text_or_opposite_not_blank_or_banxin(tmp_path):
    chars = {1: 0, **{c: 20 for c in range(2, 9)}}
    # ① 条带里没字
    d = _pack(tmp_path, chars, name="a")
    assert CL.check_pack(d, _img(_strip_canvas({2, 3, 4, 5, 6, 7, 8}, right_strip=False)))["edge_strip_pages"] == []
    # ② 对侧最外列有字（相邻叶漏进来的字不报）
    d = _pack(tmp_path, {c: 20 for c in range(1, 9)}, name="b")
    assert CL.check_pack(d, _img(_strip_canvas(set(range(1, 9)))))["edge_strip_pages"] == []
    # ③ 条带侧最外列是版心：外面是邻叶的字
    d = _pack(tmp_path, chars, kinds={8: ("banxin", "layout")}, name="c")
    assert CL.check_pack(d, _img(_strip_canvas({2, 3, 4, 5, 6, 7, 8})))["edge_strip_pages"] == []


def test_edge_strip_metric_line(tmp_path):
    d = _pack(tmp_path, {1: 0, **{c: 20 for c in range(2, 9)}})
    r = CL.check_pack(d, _img(_strip_canvas({2, 3, 4, 5, 6, 7, 8})))
    ln = {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines("B", "01", r, "2026-12-22T00:00:00Z")}
    assert ln["EDGE_STRIP_PAGES"]["value"] == 1 and ln["EDGE_STRIP_PAGES"]["detail"]["pages"] == ["1左"]


def test_banxin_merged_is_true_miss_pure_banxin_and_neighbor_leaf_are_not(tmp_path):
    """三国志 13:105：切字兜底判版心，「版心并进了这一列」＝正文被并进版心窗口丢了（真漏）；纯版心列与版心外侧相邻半叶的字不算。"""
    banxin = ("banxin", "cut")
    pure = "未过交接闸: non_body_column：…列宽 130px 是本页中位 194px 的 0.67 倍、列图里有鱼尾，这一列是版心"
    merged = "未过交接闸: non_body_column：…列宽 323px 是本页中位 198px 的 1.63 倍、列图里有鱼尾，版心并进了这一列"
    cv = _text_canvas({1, 2, 3, 4, 5, 6, 7, 8})          # 8 列都有墨
    d = _pack(tmp_path, {c: 20 for c in range(1, 8)}, {8: merged}, {8: banxin}, name="m")
    r = CL.check_pack(d, _img(cv))
    assert [(x["列"], x["原因"]) for x in r["uncovered_cols"]] == [(8, "banxin_merged")]
    ln = {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines("B", "01", r, "2026-12-22T00:00:00Z")}
    assert ln["UNCOVERED_INK_COLS"]["value"] == 1 and ln["UNCOVERED_INK_COLS_MARGIN"]["value"] == 0
    d = _pack(tmp_path, {c: 20 for c in range(1, 8)}, {8: pure}, {8: banxin}, name="p")
    r = CL.check_pack(d, _img(cv))
    assert [(x["列"], x["原因"]) for x in r["uncovered_cols"]] == [(8, "banxin_by_cut")]
    # 最外列（col 1）0 格、内侧邻列（col 2）是版心：版心外侧是邻叶的字
    d = _pack(tmp_path, {c: 20 for c in range(3, 9)}, {1: "未过交接闸: x"}, {2: ("banxin", "layout")}, name="n")
    r = CL.check_pack(d, _img(cv))
    assert [(x["列"], x["原因"]) for x in r["uncovered_cols"]] == [(1, "neighbor_leaf")]
    ln = {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines("B", "01", r, "2026-12-22T00:00:00Z")}
    assert ln["UNCOVERED_INK_COLS"]["value"] == 0 and ln["UNCOVERED_INK_COLS_MARGIN"]["value"] == 1


def test_counts_for_summary_match_metric_口径(tmp_path):
    d = _pack(tmp_path, {1: 0, **{c: 20 for c in range(2, 9)}})
    r = CL.check_pack(d, _img(_strip_canvas({2, 3, 4, 5, 6, 7, 8})))
    c = CL.counts(r)
    assert c["EDGE_STRIP_PAGES"] == 1 and c["UNCOVERED_INK_COLS"] == 0 and c["mode"] == "warn"
    d = _pack(tmp_path, {c: 20 for c in range(1, 9)}, name="noimg")
    c = CL.counts(CL.check_pack(d, lambda p: None))
    assert c["UNCOVERED_INK_COLS"] is None and c["UNCOVERED_INK_COLS_MARGIN"] is None        # 没图：图像侧 null，不写 0
    assert CL.counts({"checked_pages": 0}) is None


def test_blank_page_with_short_text_column_is_reported(tmp_path):
    """闸判 blank 的页：只有一两个字的短列（三国志 10:11「辨耶」、后汉书 16:55「上」）单独报，不进正文列指标；纯空页（含界行）不报。"""
    canvas = _text_canvas(set())
    blob = canvas[60:60 + 90, X0 + 15:X0 + CW - 15]          # 列 1 顶部 90px（≈0.9 列宽）一小段字
    blob[np.random.default_rng(5).random(blob.shape) < 0.16] = 0
    r = CL.check_pack(_pack(tmp_path / "a", {}, page_type="blank"), _img(canvas))
    assert [x["列"] for x in r["blank_page_ink"]] == [[1]]
    assert r["blank_pages"] == 1 and r["uncovered_cols"] == [] and r["checked_pages"] == 0
    r2 = CL.check_pack(_pack(tmp_path / "b", {}, page_type="blank"), _img(_text_canvas(set())))
    assert r2["blank_page_ink"] == [] and r2["blank_pages"] == 1


def test_metric_pages6_and_window(tmp_path):
    """同页 ≥6 个被报正文列 → UNCOVERED_INK_PAGES6；window＝pack:<标签>。"""
    d = _pack(tmp_path, {1: 20, 2: 0, 3: 0, 4: 0, 5: 0, 6: 0, 7: 0, 8: 20},
              {c: "弹性 DP 无解" for c in range(2, 8)})
    r = CL.check_pack(d, _img(_text_canvas(set(range(1, 9)))))
    ln = {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines("B", "01", r, "2026-12-22T00:00:00Z", pack_label="main")}
    assert ln["UNCOVERED_INK_COLS"]["value"] == 6 and ln["UNCOVERED_INK_PAGES6"]["value"] == 1
    assert ln["UNCOVERED_INK_PAGES6"]["window"] == "pack:main" and ln["UNCOVERED_INK_PAGES6"]["detail"]["pages"] == [1]
    assert ln["BLANK_PAGE_INK_PAGES"]["value"] == 0


def test_edge_wide_text_experimental(tmp_path):
    """layout 判 edge 的 0 格列：窗宽≥1.5 倍正文列且墨不比正文少（三国志 10:165:1 型）→ 记 edge_wide_text；窄的真页缘框不记。"""
    canvas = _text_canvas(set(range(1, 9)))
    d = _pack(tmp_path / "w", {c: 20 for c in range(2, 9)}, {1: "未过交接闸: non_body_column：Step1 判"}, {1: ("edge", "layout")})
    f = d / "column_warp" / "p0001.json"
    j = json.loads(f.read_text())
    j["column_windows"]["columns"][0]["right_line"]["x_at_top"] = float(X0 + int(2.1 * CW))
    f.write_text(json.dumps(j))
    r = CL.check_pack(d, _img(canvas))
    assert [(x["页"], x["列"]) for x in r["edge_wide_text"]] == [(1, 1)] and r["uncovered_cols"] == []
    ln = {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines("B", "01", r, "2026-12-22T00:00:00Z", pack_label="main")}
    assert ln["UNCOVERED_EDGE_COLS"]["value"] == 1 and ln["UNCOVERED_EDGE_COLS"]["detail"]["cols"] == ["1:1"] and ln["UNCOVERED_INK_COLS"]["value"] == 0
    d2 = _pack(tmp_path / "n", {c: 20 for c in range(2, 9)}, {1: "x"}, {1: ("edge", "layout")})
    r2 = CL.check_pack(d2, _img(canvas))
    assert r2["edge_wide_text"] == []


def _bd(d, rev, flag=True, page_json=True):
    (d / "border_detect").mkdir(exist_ok=True)
    (d / "border_detect" / "_manifest.jsonl").write_text(json.dumps({"key": "p0001", "code_rev": rev, "status": "ok"}) + "\n")
    f = "col_wide_unsplit：列窗宽 405px 是本页中位 202px 的 2.0 倍，疑漏界行并窗"
    (d / "border_detect" / "p0001.json").write_text(json.dumps({"border_detect": {"line_index": {"lines": [{"col": 1, "flags": [f] if flag else []}, {"col": 2, "flags": []}]}}}))


def test_wide_unsplit_flag_and_metric(tmp_path):
    """cv 的 border_detect 页旗 col_wide_unsplit（body 列窗宽>1.8 倍中位）：带旗的 cv 出的页才算，命中→value=命中页数；旧包（code_rev 早于旗）→ MISSING／null，不报 0；gate 非 body 的页不记。"""
    new = _pack(tmp_path / "a", {c: 20 for c in range(1, 9)})
    _bd(new, "29e47169")
    r = CL.check_pack(new, lambda p: None)
    assert r["col_wide_unsplit"] == [{"页": 1, "列": 1, "倍数": 2.0}] and r["wide_flag_pages"] == 1
    ln = {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines("B", "01", r, "2026-12-22T00:00:00Z", pack_label="main")}
    w = ln["COL_WIDE_UNSPLIT_PAGES"]
    assert w["value"] == 1 and w["unit"] == "pages" and w["window"] == "pack:main" and w["detail"]["pages"] == ["1:1×2.0"] and w["quality"] == "UNCERTAIN"
    old = _pack(tmp_path / "b", {c: 20 for c in range(1, 9)})
    _bd(old, "64c0b9fc", flag=False)
    r2 = CL.check_pack(old, lambda p: None)
    w2 = {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines("B", "01", r2, "2026-12-22T00:00:00Z")}["COL_WIDE_UNSPLIT_PAGES"]
    assert r2["col_wide_unsplit"] == [] and w2["value"] is None and w2["quality"] == "MISSING"        # 旧包没旗，不能报 0
    nomf = _pack(tmp_path / "c", {c: 20 for c in range(1, 9)})
    w3 = {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines("B", "01", CL.check_pack(nomf, lambda p: None), "2026-12-22T00:00:00Z")}["COL_WIDE_UNSPLIT_PAGES"]
    assert w3["value"] is None and w3["quality"] == "MISSING"
    cover = _pack(tmp_path / "d", {c: 20 for c in range(1, 9)}, page_type="cover")
    _bd(cover, "29e47169")
    assert CL.check_pack(cover, lambda p: None)["col_wide_unsplit"] == []


def _strip_page(banxin_col=None, with_text=True):
    """原图方向的 1000×1400 页：竖线 x=200..800 每 100 一条（9 条），左缘条带 x<186 里竖排 18 个 60×40 字块。"""
    a = np.full((1400, 1000), 255, np.uint8)
    if with_text:
        for i in range(18):
            y = 160 + i * 65
            a[y:y + 40, 90:150] = 0
    bd = {"borders": {"width": 1000, "height": 1400, "verticals": [{"x_at_top": 1000 - 1 - x} for x in range(200, 900, 100)]}}
    geom = {c: {"col_kind": "body", "band_width": 100} for c in range(1, 9)}
    if banxin_col:
        geom[banxin_col]["col_kind"] = "banxin"
    return bd, a, geom


def test_outer_strip_sides_and_negative():
    """最外线外条带有整条字：版心在对侧（列号最小＝页右）→ 左缘「对侧」；版心同侧（列号最大＝页左）→「同侧」（邻叶不算漏）；判不出→「待看」；没字不报。"""
    thr = CL.load_thresholds()
    bd, a, geom = _strip_page(banxin_col=1)
    r = CL.outer_strip(bd, a, geom, thr)
    assert [(x["缘"], x["侧"]) for x in r] == [("L", "对侧")]
    bd, a, geom = _strip_page(banxin_col=8)
    assert [(x["缘"], x["侧"]) for x in CL.outer_strip(bd, a, geom, thr)] == [("L", "同侧")]
    bd, a, geom = _strip_page()
    assert [(x["缘"], x["侧"]) for x in CL.outer_strip(bd, a, geom, thr)] == [("L", "待看")]
    bd, a, geom = _strip_page(with_text=False)
    assert CL.outer_strip(bd, a, geom, thr) == []
    assert CL.outer_strip(None, a, geom, thr) is None


def test_outer_strip_metric_counts_and_missing(tmp_path):
    """OUTER_STRIP_PAGES：value＝对侧＋待看的页数（不含同侧）；对侧／待看分开计数；没算过（没图／没 opencv）＝MISSING。"""
    res = {"checked_pages": 30, "ink_pages": 30, "uncovered_cols": [], "interior_zero_cols": [], "zero_cell_ink_pages": [], "banxin_by_cut": [],
           "outer_strip_checked": 30,
           "outer_strip_pages": [{"页": 5, "缘": "L", "侧": "对侧"}, {"页": 7, "缘": "R", "侧": "待看"}, {"页": 9, "缘": "L", "侧": "同侧"}, {"页": 7, "缘": "L", "侧": "待看"}]}
    ln = {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines("B", "01", res, "2026-12-22T00:00:00Z", pack_label="main")}
    o = ln["OUTER_STRIP_PAGES"]
    assert o["value"] == 2 and o["unit"] == "pages" and o["window"] == "pack:main" and o["quality"] == "GOOD"
    assert o["detail"]["对侧"] == ["5L"] and o["detail"]["待看"] == ["7L", "7R"] and o["detail"]["同侧_n"] == 1
    miss = {**res, "outer_strip_checked": 0, "outer_strip_pages": []}
    m = {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines("B", "01", miss, "2026-12-22T00:00:00Z")}["OUTER_STRIP_PAGES"]
    assert m["value"] is None and m["quality"] == "MISSING"


def _set_admits(d, col, n_admit, n=21, page=1):
    f = d / "char_decide" / f"p{page:04d}.json"
    j = json.loads(f.read_text(encoding="utf-8"))
    for c in j["char_decide"]["columns"]:
        if c["col"] == col:
            c["chars"] = [{"id": f"1:{page}:{col}:{i}", "char": "字", "admit": i < n_admit} for i in range(n)]
    f.write_text(json.dumps(j), encoding="utf-8")


def test_banxin_decl_text_warns_when_declared_banxin_col_has_admitted_chars(tmp_path):
    """CV0 12-22 col_kind_pages 保险第 2 条：判成版心（layout／点名）的列里还有 ≥5 个放行字 → 告警；4 个不报；切字兜底判的版心不算点名。"""
    kinds = {1: ("banxin", "layout")}
    d = _pack(tmp_path / "a", {c: 20 for c in range(1, 9)}, kinds=kinds)
    _set_admits(d, 1, 5)
    r = CL.check_pack(d, lambda p: None)
    assert [(x["页"], x["列"], x["已放行字数"]) for x in r["banxin_decl_text"]] == [(1, 1, 5)]
    assert CL.counts(r)["BANXIN_DECL_TEXT_COLS"] == 1
    d2 = _pack(tmp_path / "b", {c: 20 for c in range(1, 9)}, kinds=kinds)
    _set_admits(d2, 1, 4)                                  # 三国志 17 页点名列最大 4（08:63、14:84）：不报
    assert CL.check_pack(d2, lambda p: None)["banxin_decl_text"] == []
    d3 = _pack(tmp_path / "c", {c: 20 for c in range(1, 9)}, kinds={1: ("banxin", "cut")})
    _set_admits(d3, 1, 21)                                 # src=cut（切字兜底）不是点名，归 banxin_by_cut 那条路
    assert CL.check_pack(d3, lambda p: None)["banxin_decl_text"] == []


def test_banxin_decl_text_metric_line_needs_no_image(tmp_path):
    kinds = {1: ("banxin", "layout")}
    d = _pack(tmp_path, {c: 20 for c in range(1, 9)}, kinds=kinds)
    _set_admits(d, 1, 6)
    r = CL.check_pack(d, lambda p: None)
    ln = [x for x in CL.metric_lines("b", "v", r, "2026-12-22T00:00:00Z") if x["tag"].endswith("BANXIN_DECL_TEXT_COLS")][0]
    assert ln["value"] == 1 and ln["quality"] != "MISSING" and ln["detail"]["cols"] == ["1:1(6)"]


def test_seg_defect_runs_flags_split_char_cluster():
    """多切簇：列内多数放行，连续两格未放行且带 seg_defect → 报；全放行／没缺陷疑点／短列不报。"""
    thr = CL.load_thresholds()
    ok = lambda s: {"slot": s, "admit": True, "doubts": []}
    bad = lambda s, d=(): {"slot": s, "admit": False, "doubts": list(d)}
    chars = [ok(i) for i in range(1, 15)] + [bad(15, ["上下文 margin 不足"]), bad(16, ["ctx_garble_shape", "seg_defect"]), bad(17)] + [ok(i) for i in range(18, 22)]
    hit = CL.seg_defect_runs([{"col": 8, "chars": chars}], thr)
    assert hit == [{"列": 8, "串长": 3, "缺陷槽": [16]}]
    assert CL.seg_defect_runs([{"col": 8, "chars": [ok(i) for i in range(1, 20)]}], thr) == []
    nodef = [ok(i) for i in range(1, 15)] + [bad(15), bad(16)]
    assert CL.seg_defect_runs([{"col": 8, "chars": nodef}], thr) == []
    assert CL.seg_defect_runs([{"col": 8, "chars": [ok(1), bad(2, ["seg_defect"]), bad(3)]}], thr) == []


def test_seg_defect_runs_ignores_head_run():
    """列头的连续未放行（空头格）不报。"""
    thr = CL.load_thresholds()
    ok = lambda s: {"slot": s, "admit": True, "doubts": []}
    bad = lambda s, d=(): {"slot": s, "admit": False, "doubts": list(d)}
    chars = [bad(1), bad(2, ["seg_defect"])] + [ok(i) for i in range(3, 14)]
    assert CL.seg_defect_runs([{"col": 2, "chars": chars}], thr) == []


def _ink_page(with_text=True, tail=False, frame=True):
    """原图方向 1000×1400：竖线 x=200..800（7 条，最左线 x=200），左线外 x=100 有版框竖线、条带 x 120–180 里竖排 18 个字块。"""
    a = np.full((1400, 1000), 255, np.uint8)
    if frame:
        a[100:1300, 98:104] = 0
    if with_text:
        for i in range(18):
            y = 160 + i * 65
            a[y + 16:y + 24, 125:175] = 0          # 十字形「字」（填充率<0.5，不会被当成鱼尾黑块）
            a[y:y + 40, 146:154] = 0
    if tail:
        a[600:660, 120:180] = 0
    bd = {"borders": {"width": 1000, "height": 1400, "verticals": [{"x_at_top": 1000 - 1 - x, "slope": 0.0} for x in range(800, 100, -100)]}}
    wins = {c: {"border_top_y": 100, "border_bottom_y": 1300} for c in range(1, 8)}
    return bd, wins, a


def test_outer_ink_tiers():
    """网格外整列墨（CV0 判据）：条带有字＋版框线→A；条内有鱼尾黑块→B（版心疑似）；无字→None；缺图／缺窗→None 不抛。"""
    thr = CL.load_thresholds()
    bd, wins, a = _ink_page()
    r = CL.outer_ink(bd, wins, a, thr)
    assert r["档"] == "A" and r["L"]["rows"] >= 10 and r["L"]["frame"] is not None and r["R"]["rows"] == 0
    bd, wins, a = _ink_page(tail=True)
    assert CL.outer_ink(bd, wins, a, thr)["档"] == "B"
    bd, wins, a = _ink_page(with_text=False)
    assert CL.outer_ink(bd, wins, a, thr)["档"] is None
    assert CL.outer_ink(bd, wins, None, thr) is None and CL.outer_ink(bd, {}, a, thr) is None and CL.outer_ink(None, wins, a, thr) is None


def test_outer_ink_tier_rule_and_metric():
    """档规则：frame≥0.95 且 rows≥1＝A；有鱼尾＝B；无框 3≤rows<18 无鱼尾＝C；指标 OUTER_INK_PAGES 值＝A 页数，B／C 分开计，没算＝MISSING，只告警。"""
    t = CL.outer_ink_tier
    z = {"tail": 0, "rows": 0, "w": 1, "frame": None}
    assert t({"L": {**z, "rows": 1, "frame": 1.0}, "R": z}) == "A"
    assert t({"L": {**z, "rows": 1, "frame": 1.0, "tail": 0.4}, "R": z}) == "B"
    assert t({"L": z, "R": {**z, "rows": 5}}) == "C"
    assert t({"L": {**z, "rows": 2}, "R": z}) is None
    assert t({"L": {**z, "rows": 5, "frame": 0.8}, "R": z}) is None
    res = {"checked_pages": 30, "ink_pages": 30, "uncovered_cols": [], "interior_zero_cols": [], "zero_cell_ink_pages": [], "banxin_by_cut": [],
           "outer_ink_checked": 30,
           "outer_ink_pages": [{"页": 5, "档": "A", "缘": "L"}, {"页": 9, "档": "B", "缘": "R"}, {"页": 11, "档": "C", "缘": "R"}, {"页": 7, "档": "A", "缘": "R"}]}
    ln = {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines("B", "01", res, "2026-12-23T00:00:00Z", pack_label="main")}
    o = ln["OUTER_INK_PAGES"]
    assert o["value"] == 2 and o["quality"] == "GOOD" and o["detail"]["A"] == ["5L", "7R"] and o["detail"]["B_n"] == 1 and o["detail"]["C_n"] == 1
    assert CL.counts(res)["OUTER_INK_PAGES"] == 2
    miss = {**res, "outer_ink_checked": 0, "outer_ink_pages": []}
    m = {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines("B", "01", miss, "2026-12-23T00:00:00Z")}["OUTER_INK_PAGES"]
    assert m["value"] is None and m["quality"] == "MISSING"


def test_banxin_text_page_title_leaf_with_only_declared_banxin_column(tmp_path):
    """题名叶：整页没有正文列，只有第 8 列有字，被 col_kind_pages 钉成版心（汉书 27:43、32:228 型）→ 版心豁免盖住，原先没人报。
    现在整页无正文列而「版心」列窗有正文量级的墨：记 banxin_text_pages 并计入 ZERO_CELL_INK_PAGES；
    有正文列的页、真空白的版心列、非版心列都不受影响。"""
    ban = ("banxin", "layout")
    d = _pack(tmp_path, {}, {8: "未过交接闸: non_body_column：Step1 判定本列位是banxin，非正文"}, {8: ban})
    r = CL.check_pack(d, _img(_text_canvas({8})))
    assert [(x["页"], x["列"], x["原因"]) for x in r["banxin_text_pages"]] == [(1, 8, "banxin_text_page")]
    assert r["zero_cell_ink_pages"] == [1] and r["uncovered_cols"] == []
    d2 = _pack(tmp_path, {}, {8: "未过交接闸: non_body_column：banxin"}, {8: ban}, name="blank")
    r2 = CL.check_pack(d2, _img(_text_canvas(set())))
    assert r2["banxin_text_pages"] == [] and r2["zero_cell_ink_pages"] == []                 # 真空白版心列不报
    d3 = _pack(tmp_path, {1: 20, 2: 20}, {8: "未过交接闸: non_body_column：banxin"}, {8: ban}, name="body")
    r3 = CL.check_pack(d3, _img(_text_canvas({1, 2, 8})))
    assert r3["banxin_text_pages"] == []                                                      # 有正文列的页不用这条（版心列的字归 banxin_decl／边外字）


# ── 超宽窗只读提示（CV1 判据：某窗宽 > 1.3 倍中位窗宽，12-24）────────────────────────────────

def _bd_widths(widths):
    x, lines = 0, []
    for i, w in enumerate(widths, 1):
        lines.append({"col": i, "x0": x, "x1": x + w})
        x += w
    return {"line_index": {"lines": lines}}


def test_wide_window_flags_merged_two_columns_and_skips_banxin():
    thr = CL.load_thresholds()
    bd = _bd_widths([240, 424, 240, 240, 240, 240, 240])                      # 007:52 型：第 2 窗 424 ≈ 1.77 倍
    hit = CL.wide_window_cols(bd, {}, thr)
    assert [h["列"] for h in hit] == [2] and hit[0]["宽"] == 424 and hit[0]["倍数"] > 1.7
    ex = CL.wide_window_cols(bd, {2: {"col_kind": "banxin", "col_kind_src": "layout"}}, thr)      # 版心窗不算
    assert ex == []
    assert CL.wide_window_cols(_bd_widths([240] * 7), {}, thr) == []            # 全等宽不报
    assert CL.wide_window_cols(_bd_widths([240, 500, 240]), {}, thr) == []     # 窗数 <6 不看
    assert CL.wide_window_cols(None, {}, thr) is None                    # 没 border_detect＝算不出，不是 0


def test_wide_window_metric_skips_han_and_shiji_books_and_missing_is_null():
    res = {"checked_pages": 30, "ink_pages": 0, "uncovered_cols": [], "interior_zero_cols": [], "zero_cell_ink_pages": [], "banxin_by_cut": [],
           "wide_window_pages": [{"页": 5, "列": 2, "宽": 424, "中位": 240, "倍数": 1.77}], "wide_window_checked": 30}
    tags = lambda b: {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines(b, "01", res, "2026-12-24T00:00:00Z")}
    assert tags("98y4ks162q")["WIDE_WINDOW_PAGES"]["value"] == 1
    assert "WIDE_WINDOW_PAGES" not in tags("988g89tszv") and "WIDE_WINDOW_PAGES" not in tags("988g3f0wsu")      # 汉书、史記不报
    res2 = {**res, "wide_window_checked": 0}
    m = tags("98y4ks162q")
    m2 = {x["tag"].rsplit(".", 1)[1]: x for x in CL.metric_lines("98y4ks162q", "01", res2, "2026-12-24T00:00:00Z")}
    assert m2["WIDE_WINDOW_PAGES"]["value"] is None and m2["WIDE_WINDOW_PAGES"]["quality"] == "MISSING"


def _rs_doc(lump_h=300, jz=True):
    """合成 row_segment：一列 content_x [0,100]、周期 100；前 6 格夹注半格对，末格整宽单格 y 700..700+lump_h。"""
    cells = []
    for i in range(6 if jz else 0):
        y0, y1 = 100 * i, 100 * (i + 1)
        for sub, kind in (("a", "jiazhu_a"), ("b", "jiazhu_b")):
            cells.append({"slot": i + 1, "sub": sub, "kind": kind, "y0": y0, "y1": y1, "x0": 0, "x1": 50, "quad_page": [[80, y0], [20, y0], [20, y1], [80, y1]]})
    cells.append({"slot": 7, "sub": None, "kind": "char", "y0": 700, "y1": 700 + lump_h, "x0": 0, "x1": 100,
                  "quad_page": [[80, 700], [20, 700], [20, 700 + lump_h], [80, 700 + lump_h]]})
    return {"cells": {"period": 100.0, "columns": [{"col": 2, "content_x": [0, 100], "cells": cells}]}}


def _page(rows_y, bar_y=None, W=400, H=1200):
    import numpy as np
    g = np.full((H, W), 255, np.uint8)
    for y in rows_y:                                 # 每行字：占格宽约 1/3 的墨块（quad x 20..80 ↔ 图 x W-1-80..W-1-20）
        g[y:y + 40, W - 1 - 60:W - 1 - 40] = 0
    if bar_y is not None:                            # 下框黑条：整宽
        g[bar_y:bar_y + 60, :] = 0
    return g


def test_jiazhu_lump_cells_hits_multirow_cell():
    __import__("pytest").importorskip("cv2")
    r = CL.jiazhu_lump_cells(_rs_doc(300), _page([720, 820, 920]), {})
    assert r and r[0]["列"] == 2 and r[0]["格"] == 7 and r[0]["墨行"] == 3 and r[0]["类"] == "整宽" and r[0]["高比"] == 3.0


def test_jiazhu_lump_cells_single_char_on_bar_not_hit():
    """压在下框黑条上的单字高格：黑条不算行，只 1 行字 → 不报；矮格（<1.5 倍周期）、没夹注格的列不看；没原图返回 None。"""
    __import__("pytest").importorskip("cv2")
    assert CL.jiazhu_lump_cells(_rs_doc(300), _page([720], bar_y=850), {}) == []
    assert CL.jiazhu_lump_cells(_rs_doc(120), _page([720, 820]), {}) == []
    assert CL.jiazhu_lump_cells(_rs_doc(300, jz=False), _page([720, 820, 920]), {}) == []
    assert CL.jiazhu_lump_cells(_rs_doc(300), None, {}) is None
    assert CL.jiazhu_lump_cells(None, _page([720]), {}) is None


def test_metric_jiazhu_lump_cells_line():
    base = {"checked_pages": 30, "ink_pages": 30, "uncovered_cols": [], "interior_zero_cols": [], "zero_cell_ink_pages": [], "banxin_by_cut": []}
    ln = [x for x in CL.metric_lines("988x", "01", {**base, "jiazhu_lump_checked": 30, "jiazhu_lump_cells": [{"页": 5, "列": 2, "格": 7, "子": None, "类": "整宽", "高比": 2.4, "墨行": 3}]}, "t")
          if x["tag"].endswith("CUT.JIAZHU_LUMP_CELLS")][0]
    assert ln["value"] == 1 and ln["quality"] == "GOOD" and ln["detail"]["cells"] == ["5:2:7×2.4/3行"]
    ln = [x for x in CL.metric_lines("988x", "01", {**base, "jiazhu_lump_checked": 0}, "t") if x["tag"].endswith("CUT.JIAZHU_LUMP_CELLS")][0]
    assert ln["value"] is None and ln["quality"] == "MISSING"           # 没读到原图：不写 0


def test_close_check_item_2f_lists_jiazhu_lump_cells(tmp_path, monkeypatch):
    """close-check 2f：夹注一格盖多行要在 detail 里列出页:列:格（书线出包时一眼看到），--json 的 data 有全量；只告警，status 仍 pass（CV2 12-24，SGW 问）。"""
    from types import SimpleNamespace as NS
    from guji_manager import page_leak as PL
    from guji_manager import round_check as RC
    from guji_manager.ops import close_check as CC
    monkeypatch.setattr(RC, "nonbody_pages", lambda b: ({}, "x"))
    monkeypatch.setattr(RC, "_book_yaml", lambda b: None)
    monkeypatch.setattr(PL, "raw_image_fn", lambda ws, y: (lambda p: None))
    res = {"checked_pages": 30, "ink_pages": 30, "uncovered_cols": [], "interior_zero_cols": [], "edge_strip_pages": [], "outer_strip_pages": [], "mode": "warn",
           "jiazhu_lump_cells": [{"页": 150, "列": 2, "格": 25, "子": None, "类": "整宽", "高比": 2.41, "墨行": 3}, {"页": 17, "列": 9, "格": 8, "子": "a", "类": "半格", "高比": 1.6, "墨行": 2}]}
    monkeypatch.setattr(CL, "check_pack", lambda *a, **k: res)
    it = CC._col_leak("bk", [1], NS(root=tmp_path), tmp_path)
    assert it["status"] == "pass" and "夹注一格盖多行 2 格" in it["detail"] and "150:2:25×2.41/3" in it["detail"] and "17:9:8a×1.6/2" in it["detail"]
    assert len(it["data"]["jiazhu_lump_cells"]) == 2


def _band_fixture(uncovered=True, W=800, H=1200):
    """6 条线（距右缘 100..700，窗宽 100）；列 1–5 有字有格，列 6（距右 600–700）有字、``uncovered`` 时没格。"""
    import numpy as np
    g = np.full((H, W), 255, np.uint8)
    cols, lines = [], []
    for k in range(1, 7):
        d0, d1 = 100 * k, 100 * (k + 1)
        lines.append({"col": k, "x0": d0 - 100 + 100, "x1": d1, "y0": 50, "y1": 1150})
        cx = W - 1 - (d0 + d1) // 2
        cells = []
        for y in range(100, 1100, 60):
            g[y:y + 40, cx - 10:cx + 10] = 0
            if k < 6 or not uncovered:
                cells.append({"kind": "char", "quad_page": [[d0 + 20, y - 5], [d1 - 20, y - 5], [d1 - 20, y + 45], [d0 + 20, y + 45]]})
        cols.append({"col": k, "cells": cells})
    return {"cells": {"columns": cols}}, {"line_index": {"lines": lines}}, g


def test_uncovered_ink_bands_hits_column_without_cells():
    __import__("pytest").importorskip("cv2")
    __import__("pytest").importorskip("PIL")
    rs, bd, g = _band_fixture(True)
    T = {"ink_band": {"min_w_pitch": 0.15}}      # 合成字只有 0.2 列距宽
    r = CL.uncovered_ink_bands(rs, bd, g, T)
    assert len(r) == 1 and r[0]["strong"] and r[0]["档"] == "A" and 600 <= (800 - 1 - r[0]["x1"]) + 0 <= 700 + 40
    rs, bd, g = _band_fixture(False)
    assert CL.uncovered_ink_bands(rs, bd, g, T) == []
    assert CL.uncovered_ink_bands(rs, bd, None, T) is None
    assert CL.uncovered_ink_bands(None, bd, g, T) is None


def test_line_overlap_pairs_flags_near_duplicate_lines():
    mk = lambda k, a, b: {"col": k, "x0": a, "x1": b, "y0": 0, "y1": 100}
    lines = [mk(i, 100 * i, 100 * i + 90) for i in range(1, 8)]
    assert CL.line_overlap_pairs({"line_index": {"lines": lines}}, {}) == []
    lines[3] = mk(4, 100 * 3 + 10, 100 * 3 + 100)            # 与第 3 条中心距 10 → 重合
    r = CL.line_overlap_pairs({"line_index": {"lines": lines}}, {})
    assert r and r[0]["列"] == [3, 4]
    assert CL.line_overlap_pairs({"line_index": {"lines": lines[:3]}}, {}) is None
    assert CL.line_overlap_pairs(None, {}) is None
