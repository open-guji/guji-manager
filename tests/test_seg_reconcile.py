import json

from guji_manager import seg_reconcile as sr


def _it(cell, reason, cause=""):
    return {"cell": cell, "doc": {"pending_reason": reason, "pending_reason_cause": cause}}


def _row(col, disp, flags="{}"):
    return {"列": col, "处置": disp, "各项": flags}


def test_three_way_split():
    items = [_it("5:1:3", "seg_defect", "G"),        # 盲区：seg check 无记录
             _it("5:2:4", "seg_defect"),             # 有记录且结构，不算盲区
             _it("6:1:1", "ref_ocr_diff")]           # 别的原因压着
    rows = [_row("9:5:2", "需钉子"), _row("9:6:1", "需钉子"), _row("9:7:1", "需钉子"), _row("9:8:1", "公用清格")]
    # 页5 列2 要有结构记录才不算盲区；页7 列1 无任何待审＝放行漏
    rows.append(_row("9:5:2", "需钉子"))
    r = sr.reconcile("9", items, rows)
    assert r["blind"] == [(5, 1)]
    assert r["leaked"] == [(7, 1)]
    assert r["masked"] == [(6, 1)]


def test_blind_when_seg_check_says_alignment_only():
    r = sr.reconcile("9", [_it("2:3:1", "seg_col_unaligned")], [_row("9:2:3", "对位（○）")])
    assert r["blind"] == [(2, 3)]


def test_run_writes_tables(tmp_path):
    (tmp_path / "列清单.tsv").write_text("列\t类\t处置\t结构分\t装饰分\t各项\t例格\n9:1:1\t结构\t需钉子\t1\t0\t{}\t\n", encoding="utf-8")
    pj = tmp_path / "p.json"
    pj.write_text("提示行\n" + json.dumps([_it("3:1:1", "seg_defect")]), encoding="utf-8")
    txt = sr.run("9", pj, tmp_path)
    assert "盲区" in txt and (tmp_path / "对账-盲区.tsv").read_text(encoding="utf-8").count("\n") == 2
    assert (tmp_path / "对账-放行漏.tsv").exists()
