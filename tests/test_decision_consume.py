"""consumed：land-web 落完标、sweep 补标、audit 兜底核对（12-13）。"""
from guji_manager import decision_consume as DC
from guji_manager import land_web as LW


def _v(i, vol="003", choice="char", changed=False, **kw):
    return {"item": f"pi_{i}", "ver": 1, "_vol": vol, "choice": choice, "char": "曹", "voter": f"fake01H{i}", "_changed": changed, **kw}


def test_ballot_confirms_only_ballot_votes_grouped_by_ws():
    r = [_v(1, _td={"ws": "w1", "id": "a~1"}), _v(2), _v(3, _td={"ws": "w2", "id": "b~1"}), _v(4, _td={"ws": "w1", "id": "c~1"}, voter="")]
    assert LW.ballot_confirms(r) == {"w1": [{"id": "a~1", "by": "fake01H1"}], "w2": [{"id": "b~1", "by": "fake01H3"}]}


def test_consume_plan_marks_only_what_really_landed():
    a, b, c, d, e = (_v(1, changed=True), _v(2, changed=True), _v(3, changed=False), _v(4, choice="unrec"), _v(5, choice="figure", changed=True))
    ids = {id(x): ("w", f"id{n}") for n, x in enumerate((a, b, c, d, e), 1)}
    landed = {"003": {"status": "pushed"}, "004": {"status": "pr-opened"}}
    b["_vol"] = "004"                                  # 1.x 册 PR 还没合：不标
    e["_vol"] = "004"                                  # figure 改文本，同样要等推成
    got = LW.consume_plan([a, b, c, d, e], ids, landed, {"003": "0.9.1", "004": "1.0.2"}, "T1")
    assert got == {("w", "0.9.1"): ["id1", "id3"], ("w", "no-text"): ["id4"]}


def test_cell_matches():
    same = lambda x, y: x == y or {x, y} == {"别", "別"}                       # noqa: E731
    assert DC.cell_matches({"c": "曹"}, {"kind": "confirm", "value": "曹"})
    assert DC.cell_matches({"c": "別"}, {"kind": "confirm", "value": "别"}, same)
    assert not DC.cell_matches({"c": "即"}, {"kind": "confirm", "value": "曹"})
    assert not DC.cell_matches({"c": "曹", "lacuna": True}, {"kind": "confirm", "value": "曹"})      # 阙文格还没落
    assert DC.cell_matches({"c": "□", "lacuna": True}, {"kind": "confirm", "value": "□"})
    assert not DC.cell_matches({"c": "□"}, {"kind": "confirm", "value": "□"})
    assert DC.cell_matches({"c": "x", "fig": "f1"}, {"kind": "figure", "value": ""})


CELLS = {("003", 1): {"c": "曹"}, ("003", 2): {"c": "即"}, ("003", 4): {"c": "國"}}


def lookup(vol, u):
    return CELLS.get((vol, u))


def test_judge_marks_landed_superseded_and_no_text_and_keeps_the_rest():
    rows = [
        {"id": "r1", "book": "003", "u": 1, "kind": "confirm", "value": "曹"},          # 已一致 → 标
        {"id": "r2", "book": "003", "u": 2, "kind": "confirm", "value": "曹"},          # book-text 还是别的字 → 等落
        {"id": "r3", "book": "003", "u": 3, "kind": "confirm", "value": "甲"},          # u 不在文本 → 等
        {"id": "r4", "book": "003", "u": 4, "kind": "confirm", "value": "旧"},          # 后来有更新的人裁 → superseded
        {"id": "r5", "book": "003", "u": 5, "kind": "unrec", "value": ""},              # 不改文本
        {"id": "r6", "book": "003", "u": None, "kind": "confirm", "value": "字"},       # 没 u → 等
    ]
    mark, wait = DC.judge(rows, {("003", 4): "r_new", ("003", 1): "r1"}, lookup, lambda v: None)
    assert mark == {"@": ["r1"], DC.SUPERSEDED: ["r4"], DC.NO_TEXT: ["r5"]}
    assert wait == {"r2": "book-text 里还不是这个字", "r3": "u 不在 book-text 现文本", "r6": "没有 u"}


def test_audit_rows_reports_only_current_winner_mismatches():
    rows = [
        {"id": "ok", "book": "003", "u": 1, "kind": "confirm", "value": "曹", "consumedVer": "T:003@1"},
        {"id": "bad", "book": "003", "u": 2, "kind": "confirm", "value": "曹", "consumedVer": "T:003@1"},       # 文本是「即」
        {"id": "old", "book": "003", "u": 4, "kind": "confirm", "value": "旧", "consumedVer": "T:003@1"},       # 已被更新人裁盖掉
        {"id": "sup", "book": "003", "u": 2, "kind": "confirm", "value": "曹", "consumedVer": DC.SUPERSEDED},   # 标的是 superseded，不核
        {"id": "gone", "book": "003", "u": 9, "kind": "confirm", "value": "曹", "consumedVer": "T:003@1"},
        {"id": "nt", "book": "003", "u": 2, "kind": "unrec", "value": "", "consumedVer": DC.NO_TEXT},
    ]
    bad = DC.audit_rows(rows, {("003", 4): "r_new", ("003", 2): "bad", ("003", 9): "gone"}, lookup, lambda v: None)
    assert [(b["id"], b["why"]) for b in bad] == [("bad", "book-text 里不是这个字"), ("gone", "u 不在 book-text 现文本")]


def test_vol_rows_merges_zero_padded_book_spellings():
    from guji_manager import decision_consume as DC

    class FakeDC:
        def iter(self, ws, book=None, **kw):
            return iter({"03": [{"id": "a", "book": "03"}], "3": [{"id": "b", "book": "3"}]}.get(book, []))

    import guji_manager.land_web as LW
    orig = LW.q
    LW.q = lambda db, sql, params=(): [{"book": "03"}, {"book": "3"}]
    DC._BOOKS.clear()
    try:
        rows = DC.vol_rows(None, FakeDC(), "ws", ["1", "2", "3"], "3", confirmed=True)
    finally:
        LW.q = orig
    assert sorted((r["id"], r["book"]) for r in rows) == [("a", "3"), ("b", "3")]


def test_vol_rows_maps_book_field_that_is_ws_id_by_cell_key_prefix():
    """全唐文有 268 行 book 字段是书 ID（events 原样），册要认 cell_key 的册段。"""
    from guji_manager import decision_consume as DC

    class FakeDC:
        _all = [{"id": "a", "book": "WS", "cellKey": "011:1:9:4"}, {"id": "b", "book": "WS", "cellKey": "012:1:1:1"}]

        def iter(self, ws, book=None, **kw):
            return iter(self._all if book == "WS" else [])

    import guji_manager.land_web as LW
    orig = LW.q
    LW.q = lambda db, sql, params=(): [{"book": "WS"}]
    DC._BOOKS.clear()
    try:
        rows = DC.vol_rows(None, FakeDC(), "WS", ["011", "012"], "011", confirmed=True)
    finally:
        LW.q = orig
    assert [(r["id"], r["book"]) for r in rows] == [("a", "011")]


def test_ws_books_uses_skip_scan_once_per_process():
    """book 列表用跳读 CTE（不扫整个工作区），同一库同一工作区只查一次。"""
    from guji_manager import decision_consume as DC
    import guji_manager.land_web as LW
    calls = []
    orig = LW.q
    LW.q = lambda db, sql, params=(): (calls.append((sql, list(params))), [{"book": "001"}, {"book": "002"}])[1]
    DC._BOOKS.clear()
    try:
        db = object()
        assert DC.ws_books(db, "w") == ["001", "002"]
        assert DC.ws_books(db, "w") == ["001", "002"]
    finally:
        LW.q = orig
        DC._BOOKS.clear()
    assert len(calls) == 1 and "RECURSIVE" in calls[0][0] and "DISTINCT" not in calls[0][0] and calls[0][1] == ["w", "w"]


def test_orphan_superseded_flags_stale_marks():
    """12-17 脉經 實×2：标了 superseded，这格现行人裁却是自己（赢家后来没了），字没人落。"""
    rows = [
        {"id": "a", "book": "02", "u": 1, "kind": "confirm", "value": "實", "consumedVer": DC.SUPERSEDED},   # 现行就是自己 → 过时
        {"id": "b", "book": "02", "u": 2, "kind": "confirm", "value": "實", "consumedVer": DC.SUPERSEDED},   # 真有更新人裁 → 正常
        {"id": "c", "book": "02", "u": 3, "kind": "confirm", "value": "實", "consumedVer": DC.SUPERSEDED},   # 这格没有现行人裁 → 过时
        {"id": "d", "book": "02", "u": 4, "kind": "confirm", "value": "實", "consumedVer": "0.1.1"},         # 不是 superseded
    ]
    bad = DC.orphan_superseded(rows, {("02", 1): "a", ("02", 2): "b2", ("02", 4): "d"})
    assert [b["id"] for b in bad] == ["a", "c"]


def test_to_land_rows_includes_zero_padded_book_spellings():
    class FakeDC:
        def to_land(self, ws, book):
            return {"02": [{"id": "a", "book": "02"}], "2": [{"id": "b", "book": "2"}]}.get(book, [])

    import guji_manager.land_web as LW
    orig = LW.q
    LW.q = lambda db, sql, params=(): [{"book": "02"}, {"book": "2"}]
    DC._BOOKS.clear()
    try:
        rows = DC.to_land_rows(None, FakeDC(), "ws", ["1", "2", "3"], "2")
    finally:
        LW.q = orig
    assert sorted((r["id"], r["book"]) for r in rows) == [("a", "2"), ("b", "2")]


def test_cellvotes_write_drops_cross_batch_duplicates():
    from guji_manager.decision_consume import drop_already_written
    existing = [{"cellKey": "2:29:2:13a", "kind": "seg_defect", "value": "死", "source": "web_vote"},
                {"cellKey": "2:30:1:1", "kind": "seg_defect", "value": "死", "source": "console"}]
    rows = [{"id": "vol02:29:2:13a", "v": "seg_defect", "shape": "死"},      # 已有 → 丢
            {"id": "02:29:2:13a", "v": "seg_defect", "shape": "生"},         # 字不同 → 留
            {"id": "02:30:1:1", "v": "seg_defect", "shape": "死"},           # 来源不是网站票 → 留
            {"id": "02:29:2:13a", "v": "confirm", "shape": "死"}]            # confirm 不在此列 → 留
    kept, dropped = drop_already_written("02", rows, existing)
    assert dropped == ["vol02:29:2:13a"] and len(kept) == 3


def test_drop_unchanged_confirms_keeps_flip_back():
    row = lambda i, c: {"id": f"vol01:11:12:2{i}", "v": "confirm", "level": "human", "shape": c}   # noqa: E731
    ex = [{"kind": "confirm", "level": "human", "cellKey": "1:11:12:20", "value": "虚", "ts": "2026-11-30"},
          {"kind": "confirm", "level": "human", "cellKey": "1:11:12:21", "value": "甲", "ts": "2026-11-30"},
          {"kind": "confirm", "level": "human", "cellKey": "1:11:12:21", "value": "乙", "ts": "2026-12-01"}]
    kept, dup = DC.drop_unchanged_confirms([row(0, "虚"), row(1, "甲")], ex)
    assert [r["id"] for r in kept] == ["vol01:11:12:21"] and dup == ["vol01:11:12:20"]   # 甲→乙 后再投甲：照写


def test_figure_placeholders_count_as_matching():
    """票值空的 figure（认不出／破损）：书文写 □、▣、〓 都算一致，不再报「book-text 里还不是这个字」（GM2 12-26 殿本 37／61／98）。"""
    row = {"id": "r1", "kind": "figure", "value": "", "book": "37", "u": 5321}
    for ph in ("□", "▣", "〓"):
        assert DC.cell_matches({"c": ph}, row)
    assert not DC.cell_matches({"c": "隱"}, row)
    assert DC.cell_matches({"c": "x", "fig": {}}, row)


def test_tied_copies_do_not_supersede_each_other():
    """12-27 GM3：同 ts 同字的并列副本互不算取代；原先换一次赢家就把赢家本身标成 superseded。"""
    rows = [{"id": i, "book": "003", "u": 1, "kind": "confirm", "value": "曹"} for i in ("x", "x~q", "x~q~r")]
    w = DC.Winners({("003", 1): "x~q~r"})
    w.ties = {("003", 1): ["x", "x~q"]}
    mark, wait = DC.judge(rows, w, lookup, lambda v: None)
    assert mark == {"@": ["x", "x~q", "x~q~r"]} and not wait          # 都已一致，无人被标 superseded
    # 真有更新的别条人裁仍然取代
    mark2, _ = DC.judge(rows, {("003", 1): "z"}, lookup, lambda v: None)
    assert mark2 == {DC.SUPERSEDED: ["x", "x~q", "x~q~r"]}
    # 旧账里被并列副本标过 superseded 的，算过时标记（audit --reset 重判）
    old = [{**r, "consumedVer": DC.SUPERSEDED} for r in rows]
    assert [b["id"] for b in DC.orphan_superseded(old, w)] == ["x", "x~q", "x~q~r"]


def test_orphan_scan_reports_resets_and_skips_unreadable_vols(monkeypatch):
    """12-28：孤儿 superseded 按册数；--reset 只撤读得全的册；读不全的册报 missing、不撤。"""
    class Bk:
        names = ["02", "03"]
    rows = {"02": [{"id": "a", "book": "02", "u": 1, "kind": "confirm", "value": "實", "level": "human", "consumedVer": DC.SUPERSEDED},
                   {"id": "b", "book": "02", "u": 2, "kind": "confirm", "value": "實", "level": "human", "consumedVer": DC.SUPERSEDED}]}
    def vr(db, dc, ws, names, vol, **kw):
        if vol == "03":
            raise RuntimeError("读决定行中断")
        return rows[vol]
    monkeypatch.setattr(DC, "vol_rows", vr)
    monkeypatch.setattr(DC, "_winners", lambda db, ws, r, names: DC.Winners({("02", 1): "a", ("02", 2): "b2"}))
    from guji_manager import land_web as LW
    monkeypatch.setattr(LW, "_d1", lambda: None)
    monkeypatch.setattr(LW, "ws_of", lambda db, t: "wsX")
    class Cl:
        def __init__(self): self.reset = []
        def reset_consumed(self, ws, ids): self.reset += ids; return len(ids)
    c = Cl()
    out = DC.orphan_scan("t", reset=True, book=Bk(), client=c)
    assert out["orphans"] == 1 and out["ids"] == ["a"] and c.reset == ["a"] and out["reset"] == 1
    assert list(out["missing"]) == ["03"]
    c2 = Cl()
    assert DC.orphan_scan("t", reset=False, book=Bk(), client=c2)["reset"] == 0 and c2.reset == []


def test_orphan_superseded_tie_copies_ok_when_one_copy_carries_it():
    """并列副本里还有一条没被标掉（承载这条决定）→ 其余副本标 superseded 不算孤儿；全被标掉才算。"""
    w = DC.Winners({("02", 1): "x~q~r"})
    w.ties = {("02", 1): ["x", "x~q"]}
    mk = lambda i, v: {"id": i, "book": "02", "u": 1, "kind": "confirm", "value": "實", "consumedVer": v}
    ok = [mk("x", DC.SUPERSEDED), mk("x~q", DC.SUPERSEDED), mk("x~q~r", "0.1.3")]
    assert DC.orphan_superseded(ok, w) == []
    allbad = [mk("x", DC.SUPERSEDED), mk("x~q", DC.SUPERSEDED), mk("x~q~r", DC.SUPERSEDED)]
    assert [b["id"] for b in DC.orphan_superseded(allbad, w)] == ["x", "x~q", "x~q~r"]


def test_required_norm_missing_table_stops_not_literal(tmp_path):
    """12-28：中心库登记了码位表而本机缺 → NormMissing，不退字面比；没登记（书本来没配）→ 空表字面比。"""
    import json as _j
    import pytest
    from guji_manager.charnorm import NormMissing, required_norm, NORM_MARKER
    d = tmp_path / "data"
    (d / "config").mkdir(parents=True)
    (d / NORM_MARKER).write_text(_j.dumps({"expected": ["config/codepoints.yaml"]}), encoding="utf-8")
    with pytest.raises(NormMissing):
        required_norm(d, "01")
    (d / "config" / "codepoints.yaml").write_text("codepoints:\n  刪: 删\n", encoding="utf-8")
    assert required_norm(d, "01").same("刪", "删")
    (d / NORM_MARKER).write_text(_j.dumps({"expected": []}), encoding="utf-8")
    (d / "config" / "codepoints.yaml").unlink()
    n = required_norm(d, "01")                       # 书本来就没配表：空表，逐字面比是对的
    assert n.same("甲", "甲") and not n.same("刪", "删")


def test_sweep_skips_vol_when_norm_missing(monkeypatch):
    from guji_manager.charnorm import NormMissing
    from guji_manager import land_web as LW
    monkeypatch.setattr(LW, "_d1", lambda: None)
    monkeypatch.setattr(LW, "ws_of", lambda db, t: "wsX")

    class Bk:
        names = ["02"]
        norm_missing = {}
        def text_version(self, v): return "0.1"
        def same(self, v): raise NormMissing("缺 config/codepoints.yaml")
        def lookup(self, v, u): return {"c": "删"}
    monkeypatch.setattr(DC, "to_land_rows", lambda *a, **k: [{"id": "a", "book": "02", "u": 1, "kind": "confirm", "value": "刪", "level": "human"}])
    out = DC.sweep("t", book=Bk(), client=object())
    assert "02" in out["norm_missing"] and not out["marked"]


def test_cell_matches_uses_effective_value_for_mixed_group():
    # 混用字组：刻形「巳」文意「已」，书文落「已」——按 value 字面比会一直等落（12-28 殿本抽到 120 行）
    row = {"kind": "confirm", "value": "巳", "extra": {"reading": "已"}}
    assert DC.cell_matches({"c": "已"}, row)
    assert not DC.cell_matches({"c": "巳"}, row)
    # 非混用字组的 reading 不取：书文跟 value（殿本 卽／即 68 格）
    row2 = {"kind": "confirm", "value": "卽", "extra": {"reading": "即"}}
    assert DC.cell_matches({"c": "卽"}, row2) and not DC.cell_matches({"c": "即"}, row2)
    # 没有 extra 的老行照旧
    assert DC.cell_matches({"c": "曹"}, {"kind": "confirm", "value": "曹"})


def test_judge_does_not_supersede_by_a_superseded_winner():
    w = DC.Winners()
    w.ties = {}
    w.superseded = {"r_new"}                               # 赢家自己已被标 superseded
    w[("003", 4)] = "r_new"
    rows = [{"id": "r4", "book": "003", "u": 4, "kind": "confirm", "value": "國"}]
    mark, wait = DC.judge(rows, w, lookup, lambda v: None)
    assert DC.SUPERSEDED not in mark and mark == {"@": ["r4"]}          # 书文已是「國」→ 按字标已落，不标 superseded
    # 书文不是这条的字：单列「赢家自己已标 superseded」，不报成漏落
    rows2 = [{"id": "r4b", "book": "003", "u": 4, "kind": "confirm", "value": "旧"}]
    mark2, wait2 = DC.judge(rows2, w, lookup, lambda v: None)
    assert mark2 == {} and wait2 == {"r4b": DC.WINNER_DEAD}
    # 赢家是活的时仍标 superseded
    w.superseded = set()
    mark, _ = DC.judge(rows, w, lookup, lambda v: None)
    assert mark == {DC.SUPERSEDED: ["r4"]}


def test_legacy_apply_requires_ticket(capsys, monkeypatch):
    """consumed-sweep --legacy --apply 没带 --ticket 就拒（12-13/14 整批标 superseded 的教训），带了才往下走；演练不要 ticket。"""
    import argparse
    from guji_manager import cli_decision as CD
    sub = argparse.ArgumentParser().add_subparsers()
    CD.add_parser(sub)
    top = argparse.ArgumentParser()
    CD.add_parser(top.add_subparsers())
    called = []

    class FakeDC:
        @staticmethod
        def sweep(*a, **k):
            called.append(k)
            return {"ok": 1}
    monkeypatch.setattr(DC, "sweep", FakeDC.sweep)
    monkeypatch.setattr(CD, "DecisionsClient", lambda **k: object())
    a = top.parse_args(["decision", "consumed-sweep", "ws1", "--legacy", "--apply"])
    assert CD.cmd_decision(a) == 2 and not called
    a = top.parse_args(["decision", "consumed-sweep", "ws1", "--legacy", "--apply", "--ticket", "GUJI-1"])
    assert CD.cmd_decision(a) == 0 and called
    called.clear()
    a = top.parse_args(["decision", "consumed-sweep", "ws1", "--legacy"])      # 演练
    assert CD.cmd_decision(a) == 0 and called


def test_same_report_caches_norm_missing_per_vol():
    """归一表缺的册，same_report 只试一次（不能每格都重建骨架：12-28 夜跑落地缺口 2400s 超时）。"""
    from guji_manager import decision_consume as DC
    from guji_manager.charnorm import NormMissing
    b = DC.Book.__new__(DC.Book)
    b._same, b._same_rep, b.norm_missing = {}, {}, {}
    n = [0]

    def boom(vol):
        n[0] += 1
        raise NormMissing("缺")
    b.same = boom
    f1 = b.same_report("01"); f2 = b.same_report("01")
    assert n[0] == 1 and f1 is f2 and f1("甲", "甲") and not f1("甲", "乙") and "01" in b.norm_missing


def test_guji_bin_prefers_sibling_of_python(tmp_path, monkeypatch):
    import sys
    from guji_manager import land_web as LW
    monkeypatch.delenv("GUJI_BIN", raising=False)
    (tmp_path / "guji").write_text("")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python"))
    assert LW._guji_bin() == str(tmp_path / "guji")
    monkeypatch.setenv("GUJI_BIN", "/x/guji")
    assert LW._guji_bin() == "/x/guji"
