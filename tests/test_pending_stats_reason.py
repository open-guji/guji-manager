"""pending-stats 按待审原因 pending_reason 统计：缺字段记 unknown，报告有「零」节，cells.tsv 带该列。"""
import json

from guji_manager import pending_stats


def test_reason_counts_and_report(tmp_path):
    d = tmp_path / "lists"
    d.mkdir()
    doc = {"rev": "r1", "cells": [
        {"cell": "1:1:1", "pending_reason": "hard_pair", "why": []},
        {"cell": "1:1:2", "pending_reason": "hard_pair", "why": []},
        {"cell": "1:1:3", "why": []},
    ]}
    (d / "020.pending.json").write_text(json.dumps(doc), encoding="utf-8")
    out = tmp_path / "out"
    pending_stats._group_of = lambda ch: None
    assert pending_stats.main(["--from-dir", str(d), "--out", str(out)]) == 0
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert s["by_reason"] == {"hard_pair": 2, "unknown": 1}
    rep = (out / "report.md").read_text(encoding="utf-8")
    assert "零、按待审原因" in rep and "`hard_pair`" in rep and "`unknown`" in rep
    head = (out / "cells.tsv").read_text(encoding="utf-8").splitlines()[0].split("\t")
    assert head[:3] == ["vol", "cell", "u"] and "pending_reason" in head and "reason_kind" in head      # P01 清单 #5／#6：带 u 与细分型


def test_src_selfcheck_counted(tmp_path):
    d = tmp_path / "lists"
    d.mkdir()
    doc = {"rev": "r1", "cells": [
        {"cell": "1:1:1", "pending_reason": "seg_defect", "src": "seg_selfcheck", "why": []},
        {"cell": "1:1:2", "pending_reason": "seg_defect", "why": []},
        {"cell": "1:1:3", "pending_reason": "seg_defect", "pending_reason_detail": "同字对照自检：clipped", "why": []},
    ]}
    (d / "020.pending.json").write_text(json.dumps(doc), encoding="utf-8")
    out = tmp_path / "out"
    pending_stats._group_of = lambda ch: None
    assert pending_stats.main(["--from-dir", str(d), "--out", str(out)]) == 0
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert s["by_src"] == {"seg_selfcheck": 2}
    assert "同字对照自检（seg_selfcheck） 2" in (out / "report.md").read_text(encoding="utf-8")


def test_cut_quality_detail_counted_by_head(tmp_path):
    d = tmp_path / "lists"
    d.mkdir()
    doc = {"rev": "r1", "cells": [
        {"cell": "1:1:1", "pending_reason": "seg_defect", "pending_reason_detail": "cut_quality:foreign", "why": []},
        {"cell": "1:1:2", "pending_reason": "seg_defect", "pending_reason_detail": "cut_quality:foreign", "why": []},
        {"cell": "1:1:3", "pending_reason": "seg_defect", "pending_reason_detail": "cut_quality:merge", "why": []},
        {"cell": "1:1:4", "pending_reason": "seg_defect", "pending_reason_detail": "bleed", "why": []},
    ]}
    (d / "020.pending.json").write_text(json.dumps(doc), encoding="utf-8")
    out = tmp_path / "out"
    pending_stats._group_of = lambda ch: None
    assert pending_stats.main(["--from-dir", str(d), "--out", str(out)]) == 0
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert s["by_src"] == {"cut_quality:foreign": 2, "cut_quality:merge": 1}
    assert s["by_reason"]["seg_defect"] == 4


def test_seg_kind_of_accepts_cut_quality_prefix():
    from guji_manager.review.reasons import Cell, seg_kind_of
    assert seg_kind_of(Cell(id="b:1:1:1", evidence={"seg_kind": "cut_quality:merge"})) == "cut_quality:merge"
    assert seg_kind_of(Cell(id="b:1:1:1", evidence={"seg_kind": "cut_quality_x"})) != "cut_quality_x"


def test_seg_defect_net_excludes_residue(tmp_path):
    """T32：seg_defect 先扣 evict_review 残留和机器字＝参校字（成因 H）的格，再算切分工作量。"""
    d = tmp_path / "lists"
    d.mkdir()
    cells = [
        {"cell": "1:1:1", "pending_reason": "seg_defect", "pending_reason_detail": "evict_review", "why": []},
        {"cell": "1:1:2", "pending_reason": "seg_defect", "pending_reason_detail": "bleed", "cause": "H", "why": []},
        {"cell": "1:1:3", "pending_reason": "seg_defect", "pending_reason_detail": "merged", "why": []},
        {"cell": "1:1:4", "pending_reason": "hard_pair", "cause": "H", "why": []},
        {"cell": "1:1:5", "pending_reason": "seg_defect", "pending_reason_detail": "x", "cause": "G", "why": []},
    ]
    (d / "020.pending.json").write_text(json.dumps({"rev": "r1", "cells": cells}), encoding="utf-8")
    out = tmp_path / "out"
    pending_stats._group_of = lambda ch: None
    assert pending_stats.main(["--from-dir", str(d), "--out", str(out)]) == 0
    s = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert (s["seg_defect_gross"], s["seg_defect_net"]) == (4, 1)
    assert s["seg_defect_resid"] == {"evict_review": 1, "ref_agree": 1, "ref_replace": 1}
    assert "净 **1** 格" in (out / "report.md").read_text(encoding="utf-8")
