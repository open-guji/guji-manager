# -*- coding: utf-8 -*-
"""出待审页前切分硬闸（seg_hardgate）：夹具＝最小的 seg check 列清单＋证据，覆盖脉经册2 教训的每一项。"""
import json

import pytest

from guji_manager import seg_hardgate as H


def _seg_check(tmp_path, rows):
    d = tmp_path / "sc"
    d.mkdir()
    (d / "列清单.tsv").write_text("列\t类\t处置\t结构分\t装饰分\t各项\t例格\n" + "".join(
        f"{c}\t结构\t{act}\t1\t0\t\t\n" for c, act in rows), encoding="utf-8")
    return d


GOOD = dict(pack="main-0.10.33", col_exact=0.97, pinned_exact=1.0, seg_open=0, zoom=1.0, zoom_note="p17 col3-6 逐格 1 倍原图")


def test_good_evidence_passes():
    assert H.judge(GOOD) == []


@pytest.mark.parametrize("k,v,frag", [
    ("col_exact", 0.94, "col_exact"), ("col_exact", None, "缺未钉列"),
    ("pinned_exact", 0.98, "不许稀释"), ("pinned_exact", None, "缺钉列"),
    ("seg_open", 3, "3 列需看图"), ("seg_open", None, "没跑 seg check"),
    ("zoom", 0.42, "低倍只能定位"), ("zoom", None, "缺放大复核"), ("zoom_note", "", "缺放大复核"), ("pack", "", "最终产物包"),
])
def test_each_item_blocks(k, v, frag):
    bad = H.judge(dict(GOOD, **{k: v}))
    assert any(frag in b for b in bad), bad


def test_no_evidence_blocks():
    assert "没有切分硬闸证据" in H.judge(None)[0]


def test_record_counts_open_cols_and_allow(tmp_path):
    sc = _seg_check(tmp_path, [("1:5:2", "需钉子"), ("1:5:3", "公用清格"), ("1:6:1", "格号不符")])
    ev = H.record(tmp_path, "1", pack="p", col_exact=0.99, pinned_exact=1.0, seg_check_dir=sc, allow={("1", "6", "*")},
                  zoom=1.0, zoom_note="x")
    assert ev["seg_open"] == 1 and ev["seg_open_cols"] == ["1:5:2 需钉子"]
    ok, lines = H.check(tmp_path, "1")
    assert not ok and lines[0].startswith("读了：") and "1 列需看图" in lines[1]


def test_check_reads_what_it_says(tmp_path):
    ok, lines = H.check(tmp_path, "9")
    assert not ok and "seg-hardgate/9.json（不存在）" in lines[0]


def test_enforce_scope_and_skip(tmp_path):
    msgs = []
    H.enforce("char_card", "9", None, say=msgs.append)            # 没工作区：不查只提示
    assert msgs and "未查切分硬闸" in msgs[0]
    H.enforce("col_check", "9", tmp_path)                          # 不挡的页型
    with pytest.raises(SystemExit) as e:
        H.enforce("char_card", "9", tmp_path)
    assert "切分硬闸没过" in str(e.value) and "读了：" in str(e.value)
    H.enforce("char_grid", "9", tmp_path, skip_reason="试读页，非正式", say=msgs.append)
    assert "试读页，非正式" in (tmp_path / "seg-hardgate" / "skipped.log").read_text(encoding="utf-8")
    (tmp_path / "seg-hardgate" / "9.json").write_text(json.dumps(GOOD), encoding="utf-8")
    H.enforce("char_card", "9", tmp_path)                          # 证据齐：放行


def test_build_cli_refuses_without_evidence(tmp_path, monkeypatch):
    from guji_manager.review_pages.__main__ import main
    items = tmp_path / "i.jsonl"
    items.write_text(json.dumps(dict(id="1:1:1:1", pre="以", ctx="上【以】文", note="n")) + "\n", encoding="utf-8")
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setenv("GUJI_WORKSPACE", str(ws))
    with pytest.raises(SystemExit):
        main(["build", "char_card", "--items", str(items), "--book", "1", "--out", str(tmp_path / "p.html")])
    assert not (tmp_path / "p.html").exists()
    main(["build", "char_card", "--items", str(items), "--book", "1", "--out", str(tmp_path / "p.html"), "--skip-seg-gate", "测试"])
    assert (tmp_path / "p.html").exists()


# ---- P0-E（WYG 12-21）：检测函数口径证据 ----
DET = dict(method="detectors", pack="main-0.11.29", cq={"scanned_cells": 20000, "min": 0.3, "hits_ge_0_5": 40},
           detectors=[{"name": "tail_overrun", "scanned": 1800, "hits": 5, "handled": 5}], open_hits=0, look_note="命中 5 列看过，3 列已钉、2 列是破损页")


def _ws_with_cq(tmp_path, vol="26"):
    d = tmp_path / "seg-hardgate" / "cq"
    d.mkdir(parents=True)
    (d / f"{vol}.tsv").write_text("page\tcol\tslot\tsub\tforeign\ttrunc\tmerge\tsplit\tmax\tmanual\n", encoding="utf-8")
    return tmp_path


def test_detector_evidence_passes_with_cq_file(tmp_path):
    ws = _ws_with_cq(tmp_path)
    assert H.judge(DET, ws, "26") == []


@pytest.mark.parametrize("k,v,frag", [
    ("pack", "", "最终产物包"), ("open_hits", 2, "2 处命中未处置"), ("open_hits", None, "缺 open_hits"),
    ("look_note", " ", "look_note"), ("detectors", [], "检测函数清单"),
    ("detectors", [{"name": "seam", "scanned": 0, "hits": 0, "handled": 0}], "没扫"),
    ("cq", {"scanned_cells": 0}, "缺 cut-gate 全册扫描"), ("cq", {"scanned_cells": 9, "min": 0.8}, "漏掉"),
])
def test_detector_evidence_blocks(tmp_path, k, v, frag):
    ws = _ws_with_cq(tmp_path)
    assert any(frag in b for b in H.judge(dict(DET, **{k: v}), ws, "26"))


def test_detector_evidence_needs_real_cq_file(tmp_path):
    assert any("seg-hardgate/cq/26.tsv" in b for b in H.judge(DET, tmp_path, "26"))


def test_record_detectors_roundtrip_and_check(tmp_path):
    ws = _ws_with_cq(tmp_path, "08")
    H.record_detectors(ws, "08", pack="p", cq_scanned_cells=100, cq_hits=3,
                       detectors=[{"name": "edge", "scanned": 5, "hits": 0, "handled": 0}], look_note="零命中", by="t")
    ok, lines = H.check(ws, "08")
    assert ok, lines
    # 出页前硬闸：检测函数证据也放行；没证据照旧拒
    H.enforce("char_card", "08", ws)
    import pytest as _p
    with _p.raises(SystemExit):
        H.enforce("char_card", "09", ws)


def _audit(tmp_path, p0=(), pages_filter="", cq_status="ran", tail_why=""):
    d = tmp_path / "au"
    d.mkdir(exist_ok=True)
    cov = {k: {"status": "ran", "pages": 3, "of": 3} for k in H.AUDIT_REQUIRED}
    cov["cellq"]["status"] = cq_status
    if tail_why:
        cov["tail_overrun"]["why"] = tail_why
    (d / "summary.json").write_text(json.dumps({"vols": ["9"], "coverage": {"9": cov}, "totals": {"9": 100},
                                                "cq": {"9": {"ge05": 2}}, "pages_filter": pages_filter}), encoding="utf-8")
    (d / "hits.tsv").write_text("册\t页\t列\t格\t扫描器\t分档\t分\t说明\n" + "".join(
        f"9\t{p}\t{c}\t1\t{s}\tP0\t1.0\tx\n" for p, c, s in p0), encoding="utf-8")
    (d / "cellq-9.tsv").write_text("page\tcol\tslot\tsub\tP-SEG\tP-MISS\n", encoding="utf-8")
    return d


def test_from_audit_zero_p0_passes(tmp_path):
    H.record_from_audit(tmp_path, "9", _audit(tmp_path), pack="p")
    ok, lines = H.check(tmp_path, "9")
    assert ok, lines


def test_from_audit_open_p0_blocks_until_allowed(tmp_path):
    au = _audit(tmp_path, p0=[(2, 3, "unboxed")])
    ev = H.record_from_audit(tmp_path, "9", au, pack="p")
    assert ev["open_cols"] == ["9:2:3"] and not H.check(tmp_path, "9")[0]
    H.record_from_audit(tmp_path, "9", au, pack="p", allow={("9", "2", "3")})
    assert any("look_note" in x for x in H.check(tmp_path, "9")[1])          # 放行过命中要写看了什么
    H.record_from_audit(tmp_path, "9", au, pack="p", allow={("9", "2", "3")}, look_note="p2 col3 看图：污渍")
    assert H.check(tmp_path, "9")[0]


@pytest.mark.parametrize("kw", [{"cq_status": "skipped"}, {"tail_why": "2 页缺原图"}])
def test_from_audit_partial_scan_blocks(tmp_path, kw):
    H.record_from_audit(tmp_path, "9", _audit(tmp_path, **kw), pack="p")
    assert not H.check(tmp_path, "9")[0]


def test_from_audit_rejects_page_subset(tmp_path):
    with pytest.raises(SystemExit, match="整册"):
        H.record_from_audit(tmp_path, "9", _audit(tmp_path, pages_filter="1-2"), pack="p")
