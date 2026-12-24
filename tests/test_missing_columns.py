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
    assert {r["quality"] for r in rows} == {"MISSING"} and len(rows) == 5 and rows[0]["value"] is None and det == []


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


# ---- 口径 F：列首小缺口（GUJI-885 第二部分，CV2 12-24）----
def test_head_gap_requires_next_cell_to_start_column():
    R = _ref(1200)
    cut = 600
    s = R[:cut] + R[cut + 1:]           # 书文缺 R[600]
    # 缺口后第一格 (s[600]) 是新一列的第一格 → 报
    where = [(i // 20 + 1, 1) for i in range(len(s))]        # 每 20 字换一列（页 i//20+1，列 1 只是占位，列变＝页变）
    # 让 s[600] 与 s[599] 不同列：600 % 20 == 0 恰是列边界
    r = M.check_head(s, where, R)
    assert r["checked"] and [h["ref"] for h in r["hits"]] == [R[cut]]
    # 缺口落在列中间（next 与 prev 同列）→ 不报
    cut2 = 610
    s2 = R[:cut2] + R[cut2 + 1:]
    r2 = M.check_head(s2, [(i // 20 + 1, 1) for i in range(len(s2))], R)
    assert r2["checked"] and r2["hits"] == []


def test_head_gap_max_three_chars_and_context():
    R = _ref(1200)
    where = lambda t: [(i // 20 + 1, 1) for i in range(len(t))]
    s = R[:600] + R[604:]               # 缺 4 字：F 不管（E 要 ≥12 也不管）
    assert M.check_head(s, where(s), R)["hits"] == []
    s = R[:600] + R[603:]               # 缺 3 字：报
    assert len(M.check_head(s, where(s), R)["hits"]) == 1
    s = R[:600] + R[601:603] + R[604:]
    assert M.check_head(s, where(s), R)["hits"] == []


def test_head_gap_unchecked_not_zero():
    """没有参校本（或锚点不足）要显示未核，不能显示 0 命中。"""
    r = M.check_head("甲乙丙丁" * 5, [(1, 1)] * 20, None)
    assert r == {"checked": False, "why": "无参校本", "hits": [], "anchors": 0}
    R = _ref(30)
    r = M.check_head(R, [(1, 1)] * len(R), R)
    assert not r["checked"] and "锚点" in r["why"]
