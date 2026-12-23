"""missing_columns（口径 E）：合成参校本与书文，缺一段 ≥12 字报一处；无参校本报 MISSING。"""
import json
import random

from guji_manager.ops import missing_columns as M


def _ref(n=600, seed=3):
    rnd = random.Random(seed)
    base = [chr(0x4e00 + i) for i in range(1500)]
    rnd.shuffle(base)
    return "".join(base[:n])


def _where(s):
    return [(i // 20 + 1, i % 20 + 1) for i in range(len(s))]


def test_clean_no_gap():
    R = _ref()
    gaps, na = M.scan_vol(R, _where(R), R)
    assert gaps == [] and na >= 5


def test_missing_column_found():
    R = _ref()
    s = R[:300] + R[320:]
    gaps, _ = M.scan_vol(s, _where(s), R)
    assert len(gaps) == 1 and gaps[0]["deficit"] == 20


def test_short_gap_ignored():
    R = _ref()
    s = R[:300] + R[308:]
    gaps, _ = M.scan_vol(s, _where(s), R)
    assert gaps == []


def test_few_anchors_is_missing():
    R = _ref(30)
    gaps, _ = M.scan_vol(R[:20], _where(R[:20]), R)
    assert gaps is None


def test_no_ref_reports_missing(tmp_path):
    rows, det = M.check_vol("wsX", "01", str(tmp_path), str(tmp_path), {}, "t")
    assert {r["quality"] for r in rows} == {"MISSING"} and len(rows) == 4 and rows[0]["value"] is None and det == []


def test_classify_tags():
    g = lambda d, p=(5, 3), n=(5, 9), ref="": dict(deficit=d, prev=p, next=n, ref=ref)
    assert M.classify(g(21), 1, 100)["cls"] == "整列"
    assert M.classify(g(45), 1, 100)["cls"] == "整列"
    assert M.classify(g(30, n=(7, 1)), 1, 100)["cls"] == "缺页"
    assert M.classify(g(200), 1, 100)["cls"] == "缺页"
    assert M.classify(g(15, ref="某某（注）"), 1, 100)["cls"] == "异文?"
    assert M.classify(g(30, p=(1, 2), n=(1, 9)), 1, 100)["cls"] == "卷次不同"
    assert M.classify(g(30), 1, 100)["cls"] == "其他"


def test_merge_keeps_both_sources():
    gaps = [dict(prev=(10, 5), next=(11, 2), cls="整列")]
    pack = [{"page": 123, "flags": ["C"]}, {"page": 11, "flags": ["A+B"]}]
    m = {x["page"]: x["sources"] for x in M.merge_sources(gaps, pack)}
    assert m[10] == ["E"] and m[11] == ["E", "A+B"] and m[123] == ["C"]
