from guji_manager import seg_verified as SV


HDR = "# 包标签=cv0.12.44-x\n# 核对人=晋书线\n# 日期=2026-12-28\n# 依据=人看图\n"
L = "cv0.12.44-x"


def P(t, label=L):
    return SV.parse(t, label)


def test_parse_ok_and_label_rules():
    t = HDR + "3:5 # 切分无误 列线在字缝\n4:2:7 # 切分无误\n6:1 # 看不清\n"
    cells, why, meta, kept, notes, rec = P(t)
    assert cells == {"3:5", "4:2:7"} and kept == ["6:1"] and meta["核对人"] == "晋书线" and not rec
    assert P(t, "cv0.12.45-y")[0] is None and "标签不符" in P(t, "cv0.12.45-y")[1]
    assert P("3:5 # 切分无误\n")[0] is None
    assert P(t, None)[0] is None


def test_each_header_required_and_basis_enum():
    for drop in ("# 核对人=晋书线\n", "# 日期=2026-12-28\n", "# 依据=人看图\n"):
        r = P(HDR.replace(drop, "") + "3:5 # 切分无误\n")
        assert r[0] is None and "缺" in r[1]
    r = P(HDR.replace("人看图", "凭感觉") + "3:5 # 切分无误\n")
    assert r[0] is None and "依据" in r[1]
    r = P(HDR.replace("2026-12-28", "昨天") + "3:5 # 切分无误\n")
    assert r[0] is None and "日期" in r[1]


def test_unknown_verdict_voids_whole_list_and_not_ok_does_not_deduct():
    r = P(HDR + "3:5 # 切分无误\n4:1 # 大概没错\n")
    assert r[0] is None and "不认识" in r[1]
    r = P(HDR + "3:5 # 切分有误 第三格切断\n4:1 # 待复核\n")
    assert r[0] == set() and r[3] == ["3:5", "4:1"]
    r = P(HDR + "3:5 #\n")
    assert r[0] is None and "没有结论" in r[1]
    r = P(HDR + "三:五 # 切分无误\n")
    assert r[0] is None and "格式错" in r[1]


def test_verdict_head_must_be_exact_and_caveat_blocks_deduction():
    r = P(HDR + "3:5 # 切分无误但确有切分错\n4:1 # 切分无误，列线在字缝\n5:1 # 切分无误 缺一格\n6:1 # 切分无误了\n")
    assert r[0] is None and "不认识" in r[1]               # 「切分无误了」首词不精确 → 不认识
    r = P(HDR + "3:5 # 切分无误 但第三格偏\n4:1 # 切分无误，列线在字缝\n5:1 # 切分无误 缺一格\n")
    assert r[0] == {"4:1"} and set(r[3]) == {"3:5", "5:1"}
    r = P(HDR + "3:5 # 切分无误但确有切分错\n")
    assert r[0] is None                                    # 「切分无误但…」首词不是精确的切分无误


def test_same_column_conflict_means_no_deduction():
    r = P(HDR + "3:5 # 切分无误\n3:5:2 # 切分有误\n4:1 # 切分无误\n")
    assert r[0] == {"4:1"} and any("同一列" in t for t in r[4])


def test_ai_basis_records_but_never_deducts():
    t = HDR.replace("人看图", "AI看图") + "3:5 # 切分无误\n4:1 # 切分无误\n"
    cells, why, meta, kept, notes, rec = P(t)
    assert cells == set() and rec == {"3:5", "4:1"} and meta["依据"] == "AI看图"


def test_load_missing_unreadable_and_valid(tmp_path):
    assert SV.load(tmp_path, "4", "L").cells is None and not SV.load(tmp_path, "4", "L").notes
    d = tmp_path / "seg-verified"
    d.mkdir()
    (d / "004.txt").write_text("# 包标签=L\n# 核对人=晋书线\n# 日期=2026-12-28\n# 依据=人看图\n3:5 # 切分无误\n", encoding="utf-8")
    r = SV.load(tmp_path, "4", "L")
    assert r.cells == {"3:5"} and r.source == "repo"
    r2 = SV.load(tmp_path, "4", "M")
    assert r2.cells is None and r2.notes and "标签不符" in r2.notes[0]
    (d / "004.txt").write_bytes(b"\xff\xfe\x00bad")
    r3 = SV.load(tmp_path, "4", "L")
    assert r3.cells is None and r3.notes


def test_book_cells_accepts_verified_override_signature():
    import inspect
    from guji_manager.review import reasons as RS
    assert "verified" in inspect.signature(RS.book_cells).parameters
    assert "verified" in inspect.signature(RS.reasons_for_pending).parameters


class R(str):
    value = property(lambda self: str(self))


def test_gate_reports_raw_and_removed_counts(monkeypatch, tmp_path):
    from types import SimpleNamespace as NS
    from guji_manager.launch import v01
    from guji_manager.review import reasons as RS
    ws = tmp_path / "ws"
    (ws / "seg-verified").mkdir(parents=True)
    (ws / "seg-verified" / "b.txt").write_text("# 包标签=L1\n# 核对人=晋书线\n# 日期=2026-12-28\n# 依据=人看图\n1:1 # 切分无误\n", encoding="utf-8")
    cells = {"1:1:1": NS(doubts=[], char="x", ref="y"), "2:1:1": NS(doubts=[], char="x", ref="y")}

    def reasons(doc, p, b, glyph_db=None, verified=None, seg_verified=None):
        ok = seg_verified or set()
        return {f"b:{k}": (R("seg_defect") if not any(k.startswith(v + ":") or k == v for v in ok) or k.startswith("2") else R("lib_missing"), "")
                for k in cells}
    monkeypatch.setattr(RS, "book_cells", lambda p, b, verified=None, seg_verified=None: cells)
    monkeypatch.setattr(RS, "reasons_for_pending", reasons)
    monkeypatch.setattr(v01, "lib_count_fn", lambda w, t: (None, tmp_path))
    monkeypatch.setattr("guji_manager.review.pending_reason.specs", lambda: {})
    s = v01.gate(tmp_path, "b", ws, "t", tmp_path / "out", label="L1")["summary"]
    assert s["seg_verified"]["seg_defect_raw"] == 2 and s["seg_verified"]["seg_defect"] == 1 and s["seg_verified"]["cols_removed"] == 1
    assert s["seg_verified"]["top20_cols_removed"] == ["1:1"] and s["seg_verified"]["ai_basis_cells_removed"] == 0
    s2 = v01.gate(tmp_path, "b", ws, "t", tmp_path / "out", label="OTHER")["summary"]
    assert s2["seg_verified"] is None and "标签不符" in s2["seg_verified_notes"][0]


def test_repo_list_only_affects_seg_defect_not_page_unaligned():
    """整页没对齐的页，书仓清单列全了也照样拦（清单只扣 seg_defect）。"""
    from guji_manager.review import reasons as RS
    ctx = RS.Context()
    ctx.page_weak["b:3"] += 99
    c = RS.Cell(id="b:3:1:1", char="x", ref="y", page_kind=None)
    c.seg_verified = True
    assert RS.RULES[RS.R.SEG_PAGE_UNALIGNED](c, ctx) is True
    c.doubts = ["seg_defect"]
    assert RS.RULES[RS.R.SEG_DEFECT](c, ctx) is False          # seg_defect 被清单扣掉
    assert RS.RULES[RS.R.EVICT_RECHECK](c, ctx) is False
    c.seg_verified = False
    assert RS.RULES[RS.R.SEG_DEFECT](c, ctx) is True
