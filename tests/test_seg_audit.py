"""首跑出口自检 seg audit（P0-G）：各扫描器的判据、零命中/没扫分开、一页没读到不算通过。"""
import json

import numpy as np
from PIL import Image

from guji_manager import seg_audit as SA

W = 400


def _cell(slot, y0, y1, x0=100, x1=200, kind="char", **kw):
    # quad_page 的 x 是翻转前（W−x）：框 [x0,x1] ↔ 存 W−x
    return {"slot": slot, "kind": kind, "order": slot,
            "quad_page": [[W - x0, y0], [W - x1, y0], [W - x1, y1], [W - x0, y1]], **kw}


def _col(n=10, h=100, top=50, col=1, **kw):
    return {"col": col, "ok": True, "cells": [_cell(i + 1, top + i * h, top + (i + 1) * h, **kw) for i in range(n)]}


def _ink(shape=(1400, W)):
    return np.zeros(shape, dtype=bool)


def test_tail_overrun_last_cell_and_tiers():
    cols = [_col()]
    ink = _ink()
    ink[1050:1090, 130:170] = True          # 末格框（到 y=1050）外紧邻 40px 连续墨：0.4×格高 → P0
    hits = SA.scan_tail_overrun("01", 5, cols, ink, W)
    assert [(h.scanner, h.tier, h.slot) for h in hits] == [("tail_overrun", SA.P0, "10")]
    ink[1050:1090] = False
    ink[1050:1070, 130:170] = True          # 20px＝0.2：只打旗
    hits = SA.scan_tail_overrun("01", 5, cols, ink, W)
    assert [h.tier for h in hits] == [SA.P1]
    ink[1050:1070] = False
    assert SA.scan_tail_overrun("01", 5, cols, ink, W) == []           # 零命中


def test_tail_overrun_stops_at_frame_band():
    ink = _ink()
    ink[1050:1100, 110:190] = True          # 整行满墨＝版框带，不是字墨
    assert SA.scan_tail_overrun("01", 5, [_col()], ink, W) == []


def test_all_cut_split_and_merged():
    cs = [_cell(i + 1, 50 + i * 100, 150 + i * 100) for i in range(10)]
    cs[3] = _cell(4, 350, 380)               # 太矮，邻格不矮：格 4 疑切开需邻格>1.4；这里邻格=1.0 → 不报
    ink = _ink()
    assert SA.scan_all_cut("01", 5, [{"col": 1, "ok": True, "cells": cs}], ink, W) == []
    cs = [_cell(i + 1, 50 + i * 100, 150 + i * 100) for i in range(10)]
    cs[2] = _cell(3, 250, 330)               # 0.8
    cs[3] = _cell(4, 330, 520)               # 1.9：高格
    cs[4] = _cell(5, 520, 620)
    cs[5] = _cell(6, 620, 640)               # 矮（0.2），邻格 5 是 1.0、邻格 7 是 1.0 → 不报
    ink = _ink()
    ink[340:370, 120:180] = True
    ink[470:510, 120:180] = True             # 高格内两段墨，间隔 100px
    hits = SA.scan_all_cut("01", 5, [{"col": 1, "ok": True, "cells": cs}], ink, W)
    assert any("疑并格" in h.note and h.slot == "4" for h in hits)


def test_wide_col():
    cols = [_col(col=i + 1, x0=20 + i * 40, x1=50 + i * 40) for i in range(5)] + [_col(col=6, x0=20, x1=140)]
    hits = SA.scan_wide_col("01", 5, cols)
    assert [(h.col, h.tier) for h in hits] == [(6, SA.P0)]
    assert SA.scan_wide_col("01", 5, cols[:3]) == []     # 少于 4 列不比


def test_seam_double_line():
    ink = np.zeros((2000, 600), dtype=bool)
    ink[60:75, :] = True                     # 粗框带
    ink[400:403, 40:560] = True              # 离粗框 >40px 的细通栏线
    hits = SA.scan_seam("01", 7, ink)
    assert [(h.scanner, h.slot) for h in hits] == [("seam", "top")]
    ink[400:403] = False
    assert SA.scan_seam("01", 7, ink) == []


def test_t3_r1_two_small_chars_next_to_jiazhu():
    ink = _ink()
    ink[420:470, 110:135] = True             # 大字格 [350,450]... 并排两簇
    ink[420:470, 165:190] = True
    big = _cell(5, 400, 500)
    col = {"col": 1, "cells": [_cell(4, 300, 400, kind="jiazhu_a"), big, _cell(6, 500, 600, kind="jiazhu_b")]}
    r = SA.t3_r1(ink, *SA.cell_box(big, W))
    assert r and r["ok"]
    hits = SA.scan_t3("01", 5, [col], ink, W)
    assert [(h.scanner, h.slot) for h in hits] == [("t3", "5")]
    col["cells"][0]["kind"] = col["cells"][2]["kind"] = "char"      # 不在夹注旁：不报
    assert SA.scan_t3("01", 5, [col], ink, W) == []


def _make_products(tmp_path, vol="09", pages=(7, 8), with_images=True, cols=None):
    prod = tmp_path / "products"
    imgs = tmp_path / "data_full"
    (imgs / vol).mkdir(parents=True)
    for p in pages:
        d = prod / vol / "row_segment"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"p{p:04d}.json").write_text(json.dumps({"cells": {"columns": cols if cols is not None else [_col()], "page": p}}), encoding="utf-8")
        d2 = prod / vol / "cell_shrink"
        d2.mkdir(parents=True, exist_ok=True)
        (d2 / f"p{p:04d}.json").write_text(json.dumps({"char_index": {"columns": []}}), encoding="utf-8")
        if with_images:
            Image.fromarray(np.full((1400, W), 255, dtype=np.uint8)).save(imgs / vol / f"{p}.png")
    return prod, imgs


def test_audit_zero_hits_vs_not_scanned(tmp_path):
    prod, imgs = _make_products(tmp_path)
    res = SA.audit(["09"], prod, tmp_path, images=imgs, scanners=("tail_overrun", "all_cut", "wide_col", "seam", "t3", "premain"), workdir=tmp_path)
    cov = res["coverage"]["09"]
    assert res["hits"] == [] and all(c["status"] == "ran" for c in cov.values())
    assert cov["tail_overrun"]["pages"] == 2 and cov["all_cut"]["pages"] == 2
    # 没有原图：要原图的扫描器写「没扫」而不是零命中
    prod2, _ = _make_products(tmp_path / "b", with_images=False)
    res2 = SA.audit(["09"], prod2, tmp_path / "b", scanners=("tail_overrun", "wide_col", "premain"), workdir=tmp_path)
    assert res2["coverage"]["09"]["tail_overrun"]["status"] == "skipped"
    assert res2["coverage"]["09"]["wide_col"]["status"] == "ran"


def test_audit_no_pages_read_is_skipped(tmp_path):
    res = SA.audit(["77"], tmp_path / "products", tmp_path, scanners=("wide_col", "premain"), workdir=tmp_path)
    assert all(c["status"] == "skipped" for c in res["coverage"]["77"].values())


def test_nonbody_page_without_columns_not_scanned(tmp_path):
    prod, imgs = _make_products(tmp_path, cols=[])
    res = SA.audit(["09"], prod, tmp_path, images=imgs, scanners=("seam", "wide_col"), workdir=tmp_path)
    assert res["hits"] == []
    assert res["coverage"]["09"]["seam"]["status"] == "skipped"     # 没有一页扫过 → 没扫，不是零命中


def test_cellq_rows_to_hits_and_counts():
    rows = [{"page": "3", "col": "2", "slot": "5", "sub": "a", "max": "0.995", "manual": "0", "foreign": "0.1", "trunc": "0.995", "merge": "0", "split": "0"},
            {"page": "3", "col": "2", "slot": "6", "sub": "", "max": "0.85", "manual": "0", "foreign": "0.85", "trunc": "0", "merge": "0", "split": "0"},
            {"page": "4", "col": "1", "slot": "1", "sub": "", "max": "0.9", "manual": "1", "foreign": "0", "trunc": "0", "merge": "0", "split": "0"},
            {"page": "4", "col": "1", "slot": "2", "sub": "", "max": "0.55", "manual": "0", "foreign": "0.55", "trunc": "0", "merge": "0", "split": "0"}]
    hs = SA.cq_hits("09", rows)
    assert [(h.slot, h.tier) for h in hs] == [("5a", SA.P0), ("6", SA.P1)]       # 人钉格不报；<0.8 不进命中
    assert SA.cq_counts(rows) == {"ge05": 3, "ge08": 2, "ge095": 1}


def test_run_cellq_without_cv_is_not_scanned(tmp_path):
    rows, why = SA.run_cellq("09", tmp_path, tmp_path, tmp_path / "x.tsv", None)
    assert rows is None and "cellq_scan" in why


def test_report_and_overlay(tmp_path):
    cols = [_col(), {**_col(col=2, x0=220, x1=320)}]
    prod, imgs = _make_products(tmp_path, cols=cols)
    ink_img = np.full((1400, W), 255, dtype=np.uint8)
    ink_img[1050:1090, 130:170] = 0
    Image.fromarray(ink_img).save(imgs / "09" / "7.png")
    res = SA.audit(["09"], prod, tmp_path, images=imgs, scanners=("tail_overrun", "wide_col"), workdir=tmp_path)
    assert any(h.tier == SA.P0 for h in res["hits"])
    out = tmp_path / "out"
    ov = SA.render_overlays(res, prod, imgs, out, limit=5)
    SA.write_outputs(res, ["09"], out, ov)
    rep = (out / "report.md").read_text(encoding="utf-8")
    assert "不建议标 main" in rep and "零命中" in rep and ov and (out / ov[0]).exists()
    assert json.loads((out / "summary.json").read_text(encoding="utf-8"))["n_p0"] >= 1
    assert (out / "hits.tsv").read_text(encoding="utf-8").startswith("册\t页")


def test_common3_counts_and_report():
    import json
    from guji_manager import seg_audit as SA
    rows = [
        {"列": "10:5:3", "各项": json.dumps({"CTALL": 2, "TALL": 1})},
        {"列": "10:6:1", "各项": json.dumps({"ALIGN": 1})},
        {"列": "10:7:2", "各项": json.dumps({"ALIGN_PAGE": 1})},
        {"列": "11:1:1", "各项": json.dumps({"SHORT": 1, "CTALL": 1})},
    ]
    c = SA.common3_counts(rows)
    assert c["all"] == {"字块过高": 2, "格高离群": 2, "对位串错": 1, "对位串错·提示": 1}
    assert c["by_vol"]["11"]["格高离群"] == 1 and c["total"] == 4
    assert "**合计**" in "\n".join(SA.render_common3(c))


def test_tail_overrun_speck_page_demoted_not_dropped():
    """钤印／污渍斑页：框外是一片小斑点而非字形 → P0 降 P1（仍报，不删）；真截字（大笔画块）仍 P0。"""
    cols = [_col(top=400)]
    ink = _ink((2200, W))
    ink[360:400, 130:170] = True                       # 首格上方 40px 连续墨（0.4×格高）
    real = SA.scan_tail_overrun("01", 5, cols, ink, W)
    assert [h.tier for h in real] == ["P0"]
    rng = np.random.default_rng(0)
    for _ in range(40):                                # 首格上方 150px 带里撒 40 个 2×2 小点
        y, x = rng.integers(250, 345), rng.integers(105, 195)
        ink[y:y + 2, x:x + 2] = True
    ink[360:400, 130:170] = True
    sp = SA.scan_tail_overrun("01", 5, cols, ink, W)
    assert [h.tier for h in sp] == ["P1"] and "斑点密度" in sp[0].note


def _final(boxes, col=1):
    return [{"col": col, "cells": [{"slot": i + 1, "sub": None, "empty": False, "box": b} for i, b in enumerate(boxes)]}]


def test_tail_overrun_measures_final_glyph_box():
    boxes = [(100, 50 + i * 100, 200, 140 + i * 100) for i in range(10)]
    ink = _ink()
    for x0, y0, x1, y1 in boxes:
        ink[y0 + 10:y1 - 10, 140:160] = True
    assert SA.scan_tail_overrun_final("01", 5, _final(boxes), ink) == []
    ink[1000:1085, 140:160] = True           # 末字（框到 y=1040）笔画伸出框下 45px＝0.5×框高 90
    ink[1095:1110, 110:150] = True           # 框外不相连的墨（下一段版框、污渍）不算
    hits = SA.scan_tail_overrun_final("01", 5, _final(boxes), ink)
    assert [(h.slot, h.score) for h in hits] == [("10", 0.5)]


def test_unboxed_char_reported_but_specks_not():
    boxes = [(150, 250 + i * 110, 250, 350 + i * 110) for i in range(8)]
    ink = _ink((1600, W))
    for x0, y0, x1, y1 in boxes:
        ink[y0 + 20:y0 + 30, x0 + 10:x1 - 10] = True
    assert SA.scan_unboxed("01", 5, _final(boxes), ink) == []
    for y in (140, 170, 200):                # 首字上方一个没框的抬头字（三横一竖）
        ink[y:y + 9, 170:230] = True
    ink[140:209, 196:205] = True
    hits = SA.scan_unboxed("01", 5, _final(boxes), ink)
    assert [(h.col, h.scanner, h.tier) for h in hits] == [(1, "unboxed", SA.P0)]
    ink[0:240] = False
    ink[140:220:6, 155:245:6] = True         # 麻点
    assert SA.scan_unboxed("01", 5, _final(boxes), ink) == []


def test_straddle_needs_three_columns():
    cols = [_col(col=i + 1, x0=20 + i * 90, x1=100 + i * 90) for i in range(4)]
    ink = _ink()
    for i in range(3):
        ink[:, 60 + i * 90:63 + i * 90] = True            # 三列框中间各穿一条通栏界栏
    assert [h.col for h in SA.scan_straddle("01", 5, cols, ink, W)] == [1, 2, 3]
    ink[:, 240:243] = False                               # 只剩两列：当个别情况，不报
    ink[ink.shape[0] // 2:, 240:243] = True               # 半截竖线（字的竖笔、印痕）不算界栏
    assert SA.scan_straddle("01", 5, cols, ink, W) == []
