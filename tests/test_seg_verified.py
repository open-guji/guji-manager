from guji_manager import seg_verified as SV


def test_parse_ok_and_label_rules():
    t = "# 包标签=cv0.12.44-x\n3:5 # 看图列线在字缝\n4:2:7 # 单格看过\n"
    assert SV.parse(t, "cv0.12.44-x") == ({"3:5", "4:2:7"}, "")
    c, why = SV.parse(t, "cv0.12.45-y")
    assert c is None and "标签不符" in why
    c, why = SV.parse("3:5 # x\n", "L")
    assert c is None and "首行" in why
    c, why = SV.parse(t, None)
    assert c is None and "没拿到" in why


def test_empty_conclusion_and_bad_line_invalidate_whole_list():
    c, why = SV.parse("# 包标签=L\n3:5 #\n", "L")
    assert c is None and "没有看图结论" in why
    c, why = SV.parse("# 包标签=L\n3:5 # ok\n三:五 # 乱\n", "L")
    assert c is None and "格式错" in why


def test_load_missing_unreadable_and_valid(tmp_path):
    assert SV.load(tmp_path, "4", "L").cells is None and not SV.load(tmp_path, "4", "L").notes
    d = tmp_path / "seg-verified"
    d.mkdir()
    (d / "004.txt").write_text("# 包标签=L\n3:5 # 看过\n", encoding="utf-8")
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
    (ws / "seg-verified" / "b.txt").write_text("# 包标签=L1\n1:1 # 看图切线在字缝\n", encoding="utf-8")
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
