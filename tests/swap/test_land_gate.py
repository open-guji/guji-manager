import json

from guji_manager import land_gate as lg


def _c(cells):
    pgs = {}
    for a, c in cells.items():
        pgs.setdefault(a.split(":")[0], {}).setdefault(a.split(":")[1], []).append({"a": a, "c": c})
    return {"pages": [{"page": int(p), "columns": [{"col": int(k), "cells": v} for k, v in cols.items()]} for p, cols in pgs.items()]}


def test_classify_legacy():
    assert lg.classify("正文字被删 3 格") == "lost_chars"
    assert lg.classify("整列被切没了 1 列") == "col_edge"
    assert lg.classify("换包量闸停换线：[新增格] 700") == "add_cells"
    assert lg.classify("人裁账不平 1 格") == "human_protect"
    assert lg.classify("别的什么") == "other"


def test_shadow_writes_and_never_raises(tmp_path):
    old = _c({f"1:1:{i}": "字" for i in range(1, 8)})
    new = _c({"1:1:1": "字", "1:1:2": "历"})
    rows = lg.land_gate("b", "swap", old, new, problems=["正文字被删 5 格：1:1:3「字」"], notes=["x"], out_dir=tmp_path,
                        strong=frozenset("历"), waivers={})
    gates = {r["gate"] for r in rows}
    assert {"lost_chars", "pack_vs_text", "other"} <= gates
    lines = [json.loads(x) for x in (tmp_path / "land_gate.jsonl").read_text(encoding="utf-8").splitlines()]
    assert lines[0]["mode"] == "shadow" and "multi_ruling_latest" in lines[0]["pending_checks"]
    assert lg.land_gate("b", "swap", None, None) == []         # 坏输入不抛


def test_pages_filter():
    old = _c({f"2:1:{i}": "字" for i in range(1, 8)} | {f"1:1:{i}": "字" for i in range(1, 8)})
    new = _c({"2:1:1": "字", "1:1:1": "字"})
    rows = lg.check_pack_vs_text(lg._cells(old), lg._cells(new), {2})
    assert [r["cells"] for r in rows] == [["页2"]]


def test_keep_list_parser(tmp_path):
    from guji_manager.keep_list import parse_keep_list
    f = tmp_path / "k.tsv"
    f.write_text("u\t格\t理由\tkeep_human\taction\t依据\n10\t1:1:1\t旧格式\n11\t\t人裁也保\tkeep_human\n"
                 "12\t\tx\t\tput_char:歳\tevt_1\n13\t\tx\t\tput_char:歳\n14\t\tx\t\tto_pending\n15\t\tx\t\tfoo\n", encoding="utf-8")
    rows, errs = parse_keep_list(f)
    assert [(r.u, r.action, r.keep_human) for r in rows] == [(10, "keep_cur", False), (11, "keep_cur", True), (12, "put_char", False),
                                                            (13, "keep_cur", False), (14, "to_pending", False), (15, "keep_cur", False)]
    assert rows[2].char == "歳" and len(errs) == 2


def test_real_to_blank_flags_manual_commit():
    old = _c({"1:1:1": "毌", "1:1:2": "字", "1:1:3": "□"})
    new = _c({"1:1:1": "□", "1:1:2": "字", "1:1:3": "□"})
    rows = lg.land_gate("b", "手工", old, new, strong=frozenset(), waivers={})
    assert [r["cells"] for r in rows if r["gate"] == "real_to_blank"] == [["1:1:1"]]


def test_evidence_parse_verify_and_waive(tmp_path):
    from guji_manager import evidence as ev
    img = tmp_path / "p.jpg"
    img.write_bytes(b"x")
    msg = f"标题\n\n依据: 图｜1:1:1｜{img}\n依据: 事件｜1:1:2｜evt_abc12345\n依据: 图｜1:1:3｜nofile.jpg\n依据: 乱写｜1:1:4｜x\n依据: 图｜1:1:5\n依据: 图｜1:1:6｜user_0123456789abcdefABC\n"
    es = [ev.verify(e, roots=[tmp_path], event_exists=lambda i: i == "evt_abc12345") for e in ev.parse(msg)]
    assert [e.ok for e in es] == [True, True, False, False, False, False]
    assert ev.covers(es, "1:1:1", ev.FOR_RELEASE_LOSS) and not ev.covers(es, "1:1:2", ev.FOR_RELEASE_LOSS)   # 事件不能放行少字
    assert ev.covers(es, "1:1:2", ev.FOR_PUT_CHAR) and not ev.covers(es, "1:1:1", ev.FOR_PUT_CHAR)
    old = _c({"1:1:1": "毌", "1:1:2": "字"})
    new = _c({"1:1:1": "□", "1:1:2": "□"})
    rows = lg.land_gate("b", "手工", old, new, strong=frozenset(), waivers={}, commit_message=f"x\n依据: 图｜1:1:1｜{img}")
    byc = {r["reason_code"]: r["cells"] for r in rows if r["gate"] == "real_to_blank"}
    assert byc == {"real_char_to_blank": ["1:1:2"], "real_char_to_blank_with_evidence": ["1:1:1"]}


def test_evidence_same_position():
    from guji_manager import evidence as ev
    new = _c({"1:1:1": "□", "1:1:2": "毌"})
    e = ev.verify(ev.parse("依据: 同位｜1:1:1｜1:1:2")[0], new_char=new, old_chars={"1:1:1": "毌"})
    assert e.ok and e.checked == "neighbor"
    e2 = ev.verify(ev.parse("依据: 同位｜1:1:1｜1:1:2")[0], new_char=new, old_chars={"1:1:1": "字"})
    assert not e2.ok


def test_event_check_against_decisions():
    from guji_manager import evidence as ev

    class DC:
        def __init__(self, rows):
            self.rows = rows
            self.calls = []

        def list_page(self, ws, **kw):
            self.calls.append(kw)
            return [r for r in self.rows if r["u"] == kw["u"]], None

    rows = [{"id": "evt_1abcdef", "u": 7, "value": "毌", "level": "human", "ts": "2026-12-01T00:00:00Z"},
            {"id": "evt_2abcdef", "u": 7, "value": "母", "level": "human", "ts": "2026-12-02T00:00:00Z"},
            {"id": "evt_3abcdef", "u": 7, "value": "毌", "level": "ai", "ts": "2026-12-03T00:00:00Z"}]
    dc = DC(rows)
    chk = ev.make_event_check("ws", "5", dc)
    new = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": "毌", "u": 7}]}]}]}
    e = ev.verify(ev.parse("依据: 事件｜1:1:1｜evt_1abcdef")[0], new_char=new, event_check=chk)
    assert not e.ok and "盖掉" in e.why                    # 后来被人裁「母」盖掉
    e = ev.verify(ev.parse("依据: 事件｜1:1:1｜evt_3abcdef")[0], new_char=new, event_check=chk)
    assert not e.ok and "不是用户级" in e.why
    e = ev.verify(ev.parse("依据: 事件｜1:1:1｜evt_9abcdef")[0], new_char=new, event_check=chk)
    assert not e.ok and "查不到" in e.why
    new2 = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": "母", "u": 7}]}]}]}
    e = ev.verify(ev.parse("依据: 事件｜1:1:1｜evt_2abcdef")[0], new_char=new2, event_check=chk)
    assert e.ok and e.checked == "exists"
    assert all(set(c) <= {"book", "u", "after"} for c in dc.calls)           # 只按 (ws, book, u) 查，走已有索引
    e = ev.verify(ev.parse("依据: 事件｜1:1:1｜evt_2abcdef")[0], new_char=new2)
    assert e.ok and e.checked == "format"                   # 没给回调：只核形状，单独标出
    bad = ev.verify(ev.parse("依据: 事件｜1:1:1｜evt_2abcdef")[0], new_char=new2, event_check=lambda *a: (_ for _ in ()).throw(OSError("db down")))
    assert not bad.ok and "查中心库失败" in bad.why         # 查不到库按没依据


def test_lazy_event_check_does_not_touch_db_without_event_evidence(monkeypatch):
    from guji_manager import evidence as ev
    called = []
    monkeypatch.setattr(ev, "make_event_check", lambda *a, **k: called.append(a) or (lambda *x: (True, "")))
    chk = ev.lazy_event_check("/nonexistent", "23")
    old = _c({"1:1:1": "毌"})
    new = _c({"1:1:1": "□"})
    rows = lg.land_gate("b", "swap", old, new, strong=frozenset(), waivers={}, commit_message="依据: 图｜1:1:1｜0123456789abcdef", event_check=chk)
    assert not called and any(r["reason_code"] == "real_char_to_blank_with_evidence" for r in rows)
    ck = [r for r in rows if r["reason_code"] == "evidence_checked"]
    assert ck and "图:format" in ck[0]["reason"]            # 只核形状的单独计数


def test_annotation_drop_is_recorded_not_blocking(tmp_path):
    from guji_manager.land_gate import check_annotation_drop, land_gate_annotation
    assert check_annotation_drop(100, 1)[0]["gate"] == "annotation_drop"
    assert check_annotation_drop(3766, 0)               # 文件没了
    assert not check_annotation_drop(100, 99)
    assert not check_annotation_drop(3, 0)              # 旧的太少不查
    assert not check_annotation_drop(100, None)         # 读不到产物不查
    rows = land_gate_annotation("03", "land-web", 100, 1, out_dir=tmp_path)
    assert rows and (tmp_path / "land_gate.jsonl").read_text(encoding="utf-8").count("annotation_drop") >= 1


def test_sample_retire_roundtrip_and_find(tmp_path):
    import json as _j
    from guji_manager.ops import sample_retire as R
    st = tmp_path / "gs"
    st.mkdir()
    ex = [{"char": "甲", "edition_tag": "w", "instance_id": f"v2:03:1:1:{i}", "role": "seed", "added_at": "t"} for i in (1, 2, 3)]
    (st / "exemplars.jsonl").write_text("".join(_j.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in ex), encoding="utf-8")
    (st / "glyphs.jsonl").write_text(_j.dumps({"char": "甲", "edition_tag": "w", "n_confirmed": 3}, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    adm = [{"instance_id": r["instance_id"], "char": "甲", "provenance": "human", "evidence": _j.dumps({"event": f"e{i}"}), "admitted_at": "t"} for i, r in enumerate(ex, 1)]
    (st / "admissions.jsonl").write_text("".join(_j.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in adm), encoding="utf-8")
    (st / "evictions.jsonl").write_text("", encoding="utf-8")
    import shutil
    bk = tmp_path / "bk"
    shutil.copytree(st, bk)
    iids = {"v2:03:1:1:1", "v2:03:1:1:2"}
    assert R.retire(st, iids, "b1", dry_run=True)["exemplars_hit"] == 2          # 演练不写
    assert len(_j.loads((st / "glyphs.jsonl").read_text(encoding="utf-8"))) and _j.loads((st / "glyphs.jsonl").read_text(encoding="utf-8"))["n_confirmed"] == 3
    R.retire(st, iids, "b1", date="20261223", dry_run=False)
    assert _j.loads((st / "glyphs.jsonl").read_text(encoding="utf-8"))["n_confirmed"] == 1
    assert R.verify(st, iids, "b1") == {"still_in_exemplars": [], "not_revoked": [], "no_audit": []}
    R.restore(st, iids, bk, "b1")
    for f in R.FILES:
        assert sorted((st / f).read_text(encoding="utf-8").splitlines()) == sorted((bk / f).read_text(encoding="utf-8").splitlines())
    rows = [(a["instance_id"], "甲", a["provenance"], a["evidence"]) for a in adm]
    r = R.find_samples(rows, {a["instance_id"] for a in adm}, {"v2:03:1:1:3"}, {"e1", "e3~u", "e3"})
    assert [x["iid"] for x in r["retire"]] == ["v2:03:1:1:1"] and r["already_out"] == 1


def test_find_samples_in_center_readmitted_after_evict_still_counts():
    """撤例之后又准入的（evict 再补回，如康熙 03 兹→茲）算在库：来源事件已撤时仍要退；只撤过没补回的不再退。"""
    from guji_manager.ops import sample_retire as R

    class Conn:
        def execute(self, sql, params=()):
            t = sql
            rows = {
                "FROM glyph_admissions WHERE ws=?": None,
            }
            class C:
                def __init__(s, r): s.r = r
                def fetchall(s): return s.r
            if "SELECT instance_id, char, provenance, evidence" in t:
                return C([("a", "茲", "human", '{"event": "e1"}'), ("b", "晉", "human", '{"event": "e2"}')])
            if "FROM glyph_exemplars" in t:
                return C([("a",), ("b",)])
            if "FROM glyph_evictions" in t:
                return C([("a", "2026-12-22T13:39:56+00:00", None), ("b", "2026-12-22T20:00:00+00:00", None)])
            if "SELECT instance_id, admitted_at" in t:
                return C([("a", "2026-12-22T13:39:56+00:00"), ("b", "2026-12-22T10:00:00+00:00")])
            raise AssertionError(t)
    r = R.find_samples_in_center(Conn(), "w", {"e1", "e2"})
    assert [x["iid"] for x in r["retire"]] == ["a"] and r["already_out"] == 1      # a 撤后同秒补回＝在库；b 撤在准入之后＝已撤


def test_event_check_switches_to_bulk_after_many_cells():
    """逐格 decision/list 查到第 21 个不同 u 起，改整册（human＋reader）拉一次、本机按 u 找；判定结果不变。"""
    from guji_manager import evidence as ev

    rows = [{"id": f"evt_{i:04d}abc", "u": i, "value": "甲", "level": "human", "ts": "2026-12-01T00:00:00Z", "seq": i} for i in range(1, 40)]

    class DC:
        def __init__(self):
            self.list_calls = 0
            self.row_calls = 0

        def list_page(self, ws, **kw):
            self.list_calls += 1
            return [r for r in rows if r["u"] == kw["u"]], None

        def rows_page(self, ws, since_seq=0, level=None, book=None, cache=False, **k):
            self.row_calls += 1
            return ([r for r in rows if r["level"] == level and r["seq"] > since_seq], rows[-1]["seq"], False)
    dc = DC()
    chk = ev.make_event_check("ws", "5", dc)
    for i in range(1, 40):
        ok, why = chk(f"evt_{i:04d}abc", i, "甲")
        assert ok, why
    assert dc.list_calls == ev.BULK_AFTER and dc.row_calls == 2          # 前 20 格逐个查，之后整册拉一次（human、reader 各一页）
    ok, why = chk("evt_0001abc", 1, "乙")
    assert not ok and "不是要写的字" in why
