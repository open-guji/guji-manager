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
    assert r == {"checked": False, "why": "无参校本", "hits": [], "suppressed": {}, "anchors": 0}
    R = _ref(30)
    r = M.check_head(R, [(1, 1)] * len(R), R)
    assert not r["checked"] and "锚点" in r["why"]


def _where20(t):
    return [(i // 20 + 1, 1) for i in range(len(t))]


def test_head_gap_kind_and_lead_blank_suppressed():
    R = _ref(1200)
    s = R[:600] + R[601:]               # 书文缺 R[600]，缺口后第一格是新列首
    r = M.check_head(s, _where20(s), R)
    assert [(h["kind"], h["ref"]) for h in r["hits"]] == [("缺字", R[600])] and r["suppressed"] == {}
    # 该列 lead_blank≥2（新条目低两格起书）且参校只多 1 字：不报，只记个数
    nxt = tuple(r["hits"][0]["next"])
    r = M.check_head(s, _where20(s), R, {nxt: 2})
    assert r["hits"] == [] and r["suppressed"] == {"列首留空": 1}
    # lead_blank=1（只空一格）不排除
    assert len(M.check_head(s, _where20(s), R, {nxt: 1})["hits"]) == 1
    # 参校多出 3 字（注文列「在職三」类）即使列首留空也报
    s3 = R[:600] + R[603:]
    nxt3 = tuple(M.check_head(s3, _where20(s3), R)["hits"][0]["next"])
    assert len(M.check_head(s3, _where20(s3), R, {nxt3: 2})["hits"]) == 1


def test_head_suspect_merged_cut_reported_separately():
    """殿本 94:3:8「御定」：书文只有一格「崇」，参校是两字「御定」——疑漏切，和缺字分开写。"""
    R = _ref(1200)
    s = R[:600] + "崇" + R[602:]      # R[600:602] 两字被一个字顶了
    r = M.check_head(s, _where20(s), R)
    assert [(h["kind"], h["ref"], h["text"]) for h in r["hits"]] == [("疑漏切", R[600:602], "崇")]
    # □ 是阙文占位，不算疑漏切
    s = R[:600] + "□" + R[602:]
    assert M.check_head(s, _where20(s), R)["hits"] == []


def test_head_recurring_variant_suppressed():
    """固定异文（同一条 ≥2 字的参校多出字串在一册里命中 ≥3 次）不是漏字：不写死词表，按重复次数排除。"""
    R = _ref(2400)
    s, cuts = R, [600, 1003, 1406]   # 书文里删掉前面的 3 字后，三处都落在第 600／1000／1400 字（列首）
    # 让三处参校多出的字串相同：把参校里这三处都改成同一个 3 字串
    R2 = R
    for c in cuts:
        R2 = R2[:c] + "舊本題" + R2[c + 3:]
    s = R2
    for c in reversed(cuts):
        s = s[:c] + s[c + 3:]           # 书文都没有这 3 字
    r = M.check_head(s, _where20(s), R2)
    assert r["hits"] == [] and r["suppressed"] == {"固定异文": 3}


def test_head_allow_and_single_char_recurrence():
    R = _ref(2400)
    s = R[:600] + R[601:]
    h = M.check_head(s, _where20(s), R)["hits"][0]
    r = M.check_head(s, _where20(s), R, allow={tuple(h["next"]): "看图核过"})
    assert r["hits"] == [] and r["suppressed"] == {"已核放行": 1}
    assert M.head_allow("96mid1ogzk", "24") == M.head_allow("96mid1ogzk", "024") and (51, 1) in M.head_allow("96mid1ogzk", "24")
    assert M.head_allow("96mid1ogzk", "25") == {}
    # 同一个单字（如「本」）一册里命中 ≥5 次＝固定异文；4 次仍报
    def make(n):
        ref, t = R, R
        cuts = [600 + 203 * k for k in range(n)]
        for c in cuts:
            ref = ref[:c] + "本" + ref[c + 1:]
        txt = ref
        for c in reversed(cuts):
            txt = txt[:c] + txt[c + 1:]
        return txt, ref
    # 删除一字使后面整体前移：用显式 where 标缺口后第一格为列首
    txt, ref = make(5)
    heads = {600 + 203 * k - k for k in range(5)}
    where = [(i + 1, 1) if i in heads else (0, 0) for i in range(len(txt))]
    # 逐位列号：缺口后第一格 (i+1, 1)，其余同列 (0, 0)；前一格 (0, 0) ≠ 缺口后第一格
    r = M.check_head(txt, where, ref)
    assert r["hits"] == [] and r["suppressed"] == {"固定异文": 5}
    txt4, ref4 = make(4)
    where4 = [(i + 1, 1) if i in {600 + 203 * k - k for k in range(4)} else (0, 0) for i in range(len(txt4))]
    assert len(M.check_head(txt4, where4, ref4)["hits"]) == 4
