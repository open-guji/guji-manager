from guji_manager import waive as _waive
import pytest
"""换包落 book-text（格号变动按格级对照表）：对照表、逐块图判字、专名两端对上的伸长、守卫。"""
import json

from guji_manager.swap import booktext as bt


def _char(cols):
    """cols: {列号: "字串"}，都在第 1 页；□ 照写。"""
    return {"pages": [{"page": 1, "columns": [
        {"col": k, "cells": [{"a": f"1:{k}:{i + 1}", "c": ch} for i, ch in enumerate(s)]} for k, s in cols.items()]}]}


def _cord(cols, shift=None):
    """每格 10×10 竖排；shift={列: 从第几格（1 起）起往下挪一格}，模拟中间插进一格。"""
    cells = []
    for k, s in cols.items():
        for i, _ in enumerate(s):
            cells.append({"a": f"1:{k}:{i + 1}", "box": [100 - 10 * k, 10 * i, 10, 10]})
    return {"pages": [{"page": 1, "cells": cells}]}


def test_cell_table_insert_shifts_numbers():
    old_c, new_c = _char({1: "論語子集"}), _char({1: "論語孟子集"})
    old_d = {"pages": [{"page": 1, "cells": [{"a": f"1:1:{i + 1}", "box": [90, y, 10, 10]} for i, y in enumerate((0, 10, 30, 40))]}]}
    new_d = _cord({1: "論語孟子集"})
    rows = bt.cell_table(old_c, old_d, new_c, new_d)
    kinds = {(r["old"], r["new"]): r["kind"] for r in rows}
    assert kinds[("1:1:3", "1:1:4")] == "改号"           # 子：格号挪了，块图同一块
    assert kinds[("", "1:1:3")] == "新增"                # 孟：新增格
    assert bt.table_counts(rows)["对上但改字"] == 0


def _legacy_merge(*a, **k):
    """12-22 前的口径（机器改字默认放行）：keep_text=False，只给 resolve 层行为的老测试用。"""
    k.setdefault("keep_text", False)
    k.setdefault("backed_u", {})
    k.setdefault("held_ruling", {})
    return bt.merge_chars(*a, **k)


def test_merge_keeps_current_when_new_blank_or_pending_and_reverts_dup():
    old_c = _char({1: "行苞在康煕中"})
    new_c = _char({1: "□苞在康康中"})
    rows = bt.cell_table(old_c, _cord({1: "行苞在康煕中"}), new_c, _cord({1: "□苞在康康中"}))
    rep = _legacy_merge(old_c, new_c, rows, pending={"1:1:2"})
    got = "".join(x["c"] for x in new_c["pages"][0]["columns"][0]["cells"])
    assert got == "行苞在康煕中"                          # □ 不覆盖现字；改出相邻重复字回退
    assert rep["return_to_blank"] and rep["machine_flaw"]


def test_merge_adopts_machine_change_and_new_admit():
    old_c, new_c = _char({1: "□東巡"}), _char({1: "山東撫"})
    rows = bt.cell_table(old_c, _cord({1: "□東巡"}), new_c, _cord({1: "山東撫"}))
    rep = _legacy_merge(old_c, new_c, rows)
    assert "".join(x["c"] for x in new_c["pages"][0]["columns"][0]["cells"]) == "山東撫"
    assert rep["new_admit"] and rep["machine_change"]


def test_grow_span_when_cell_inserted_inside_entity():
    new_c = _char({1: "論語孟子集"})
    rows = [dict(old="1:1:1", new="1:1:1", kind="同格"), dict(old="1:1:2", new="1:1:2", kind="同格"),
            dict(old="1:1:3", new="1:1:4", kind="改号"), dict(old="", new="1:1:3", kind="新增")]
    ent = {"entities": [{"id": "e1", "type": "work", "text": "語子", "anchor": {"start": "1:1:2", "end": "1:1:3"},
                         "span": {"start_offset": 1, "end_offset": 3}, "target": {"status": "new_candidate"}}]}
    rep = [("entity", "e1", "1:1:2～1:1:3", "1:1:2～1:1:4", "語子", "ANCHOR_MISS｜新格不连续或长度变了（語孟子）")]
    out = bt._grow_spans(ent, new_c, rows, rep)
    e = ent["entities"][0]
    assert out and e["text"] == "語孟子" and e["anchor"] == {"start": "1:1:2", "end": "1:1:4"}
    assert e["span"] == {"start_offset": 1, "end_offset": 4}


def test_guard_flags_lost_link_and_punct_change():
    e0 = {"entities": [{"id": "e1", "type": "people", "text": "方苞", "target": {"entity_id": "x", "status": "matched"}}]}
    e1 = {"entities": [{"id": "e1", "type": "people", "text": "方苞", "target": {"status": "new_candidate"}}]}
    p0 = {"punctuations": [{"mark": "，", "kind": "point", "source": "claude:A33", "pos": "after"}]}
    p1 = {"punctuations": []}
    assert bt.guard(p0, p0, e0, e0) == []
    probs = bt.guard(p0, p1, e0, e1)
    assert any("挂法" in x for x in probs) and any("标点" in x for x in probs)


def test_guard_punct_source_by_effective_value():
    """v0.2→v0.3（source 提到文件头）不算标点变了；缺省产出方真变了才报。"""
    p2 = {"punctuations": [{"mark": "，", "kind": "point", "source": "glm:x", "pos": "after"}]}
    p3 = {"default_source": "glm:x", "punctuations": [{"mark": "，", "kind": "point", "pos": "after"}]}
    assert bt.guard(p2, p3, None, None) == []
    assert any("标点" in x for x in bt.guard(p2, {**p3, "default_source": "human:y"}, None, None))


def test_structure_changed():
    assert bt.structure_changed(_char({1: "ab"}), _char({1: "abc"}))
    assert not bt.structure_changed(_char({1: "ab"}), _char({1: "xy"}))


def test_break_follows_heading_over_added_cells():
    new_c = _char({1: "甲乙丙丁戊"})
    rows = [dict(old="1:1:1", new="1:1:1", kind="同格"), dict(old="", new="1:1:2", kind="新增"),
            dict(old="", new="1:1:3", kind="新增"), dict(old="1:1:2", new="1:1:4", kind="改号"),
            dict(old="1:1:3", new="1:1:5", kind="改号")]
    p = {"punctuations": [{"anchor": "1:1:1", "kind": "break", "pos": "after", "pre_char": "甲", "char_offset": 0},
                          {"anchor": "1:1:4", "kind": "heading", "pos": "before", "char_offset": 3}]}
    out = bt._breaks_follow_headings(p, new_c, rows)
    b = p["punctuations"][0]
    assert out == [("1:1:1", "1:1:3")] and b["anchor"] == "1:1:3" and b["pre_char"] == "丙" and b["char_offset"] == 2


def test_break_closing_a_heading_stays_when_body_is_added():
    """页尾「##标题」＋断段，下一页整页补回（032:68，12-25）：断段是标题结束，不能挪到下一个标题前（否则标题吞掉整段正文）。"""
    new_c = _char({1: "甲乙标题", 2: "正文一二", 3: "丁"})
    rows = [dict(old="1:1:1", new="1:1:1", kind="同格"), dict(old="1:1:2", new="1:1:2", kind="同格"),
            dict(old="1:1:3", new="1:1:3", kind="同格"), dict(old="1:1:4", new="1:1:4", kind="同格")]
    rows += [dict(old="", new=f"1:2:{k}", kind="新增") for k in range(1, 5)]
    rows += [dict(old="1:3:1", new="1:3:1", kind="同格")]
    p = {"punctuations": [{"anchor": "1:1:2", "kind": "heading", "pos": "before"},
                          {"anchor": "1:1:4", "kind": "break", "pos": "after", "pre_char": "题"},
                          {"anchor": "1:3:1", "kind": "heading", "pos": "before"}]}
    out = bt._breaks_follow_headings(p, new_c, rows)
    assert out == [] and p["punctuations"][1]["anchor"] == "1:1:4"


def test_protected_cells_and_ledger():
    old_c = _char({1: "刪行苞"})
    human = {"1:1:1": "删", "1:1:2": "行"}            # 1:1:1 原先就不同（异体），1:1:2 有效
    edits = [{"anchor": "1:1:3", "old": "芭", "new": "苞"}]
    prot, pre = bt.protected_cells(old_c, human, edits)
    assert prot == {"1:1:2": "行", "1:1:3": "苞"} and pre == [("1:1:1", "人裁", "删", "刪")]
    rows = [dict(old="1:1:1", new="1:1:1", kind="同格"), dict(old="1:1:2", new="", kind="删"),
            dict(old="1:1:3", new="1:1:2", kind="改号")]
    new_c = _char({1: "刪苞"})
    pn, probs = bt.human_ledger(rows, prot, new_c)
    assert pn == {"1:1:2": "苞"} and len(probs) == 1 and "1:1:2" in probs[0]   # 有人裁的格被删：报


def test_ledger_same_key_when_old_cord_had_no_box():
    new_c = _char({1: "甲乙丙"})
    # 1:1:2 旧 cord 无框，对照表旧侧没有；新包有同键格 → 同键认
    rows = [dict(old="1:1:1", new="1:1:1", kind="同格"), dict(old="", new="1:1:2", kind="新增"),
            dict(old="1:1:3", new="1:1:3", kind="同格")]
    pn, probs = bt.human_ledger(rows, {"1:1:2": "乙"}, new_c)
    assert pn == {"1:1:2": "乙"} and probs == []
    # 新包没有该键 → 仍报
    pn, probs = bt.human_ledger(rows, {"1:1:9": "乙"}, new_c)
    assert pn == {} and len(probs) == 1
    # 同键已被别的旧格认走（格号平移）→ 不按同键认，仍报
    rows2 = [dict(old="1:1:1", new="1:1:2", kind="改号"), dict(old="1:1:3", new="1:1:3", kind="同格")]
    pn, probs = bt.human_ledger(rows2, {"1:1:2": "乙"}, new_c)
    assert pn == {} and len(probs) == 1
    # 旧格在对照表且「删」→ 仍报
    rows3 = [dict(old="1:1:2", new="", kind="删")]
    pn, probs = bt.human_ledger(rows3, {"1:1:2": "乙"}, new_c)
    assert pn == {} and len(probs) == 1


def test_merge_keeps_human_and_flags_conflict():
    old_c, new_c = _char({1: "方苞在"}), _char({1: "方芭在"})
    rows = bt.cell_table(old_c, _cord({1: "方苞在"}), new_c, _cord({1: "方芭在"}))
    rep = bt.merge_chars(old_c, new_c, rows, protected={"1:1:2": "苞"}, backed_u={}, held_ruling={})
    assert "".join(x["c"] for x in new_c["pages"][0]["columns"][0]["cells"]) == "方苞在"
    assert rep["protected_conflict"] == [("1:1:2", "苞", "芭", "苞")]
    assert bt.ledger_check(new_c, {"1:1:2": "苞"}) == []


def test_require_human_stops_1x_when_events_missing(tmp_path, monkeypatch):
    _waive.grant(monkeypatch, "swap_no_ai_hold_reason", "test：没给 ws_id")
    import json
    import subprocess
    repo = tmp_path / "bt"
    vdir = repo / "Book" / "default"
    vdir.mkdir(parents=True)
    (repo / "scripts").mkdir()
    (repo / "scripts" / "original_version.py").write_text(
        "import json\ndef dump_json(p, d):\n    open(p, 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False))\n",
        encoding="utf-8")
    c = _char({1: "方苞"})
    d = _cord({1: "方苞"})
    for t, x in (("char", c), ("cord", d), ("punct", {"punctuations": []}), ("entity", {"entities": []})):
        (vdir / f"001.{t}.json").write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=a@b", "-c", "user.name=t", "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=a@b", "-c", "user.name=t", "commit", "-qm", "x"], check=True)
    monkeypatch.setattr(bt, "load_human", lambda book: None)
    calls = {}

    class _RA:
        def load_cells(self, p):
            return p

    def _run(ra, ch, nc, p, e, cells):
        calls["n"] = calls.get("n", 0) + 1
        return {"punct": p, "entity": e, "report": [], "moved": 0, "left": 0}
    from guji_manager.closeout import remap_lib
    monkeypatch.setattr(remap_lib, "load_ra", lambda repo: _RA())
    monkeypatch.setattr(remap_lib, "run", _run)
    r0 = bt.remap_in_repo(repo, vdir, "001", out_dir=tmp_path / "o")
    assert r0["ok"] and r0["notes"]
    r1 = bt.remap_in_repo(repo, vdir, "001", out_dir=tmp_path / "o", require_human=True)
    assert not r1["ok"] and any("1.x" in x for x in r1["problems"])


def test_guard_other_fields_count_and_shortened():
    old_c = _char({1: "梁國治在"})
    e0 = {"entities": [{"id": "e1", "type": "people", "text": "梁國治", "anchor": {"start": "1:1:1", "end": "1:1:3"},
                        "group": "g1", "decomposition": [{"text": "梁"}], "target": {"entity_id": "x", "status": "matched"}}]}
    short = {"entities": [{**e0["entities"][0], "text": "國治"}]}
    assert any("切短" in p for p in bt.guard(None, None, e0, short, old_c, []))
    rows = [dict(old="1:1:1", new="", kind="删")]
    assert bt.guard(None, None, e0, short, old_c, rows) == []          # 少的那格是被删的：放行
    nodec = {"entities": [{k: v for k, v in e0["entities"][0].items() if k != "decomposition"}]}
    assert any("字段" in p for p in bt.guard(None, None, e0, nodec))
    dup = {"entities": e0["entities"] * 2}
    assert any("条数" in p for p in bt.guard(None, None, e0, dup))

def test_rekey_gate_orphan_and_ok(tmp_path):
    import sqlite3
    from guji_manager.swap.booktext import rekey_gate
    db = tmp_path / "g.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE instances(instance_id TEXT, source_id TEXT, label TEXT)")
    c.executemany("INSERT INTO instances VALUES(?,?,?)", [("v2:vol04:1:1:1", "s", "甲"), ("v2:vol04:1:1:2", "s", "乙"), ("v2:vol05:1:1:1", "s", "丙")])
    c.commit(); c.close()
    rows = [dict(old="1:1:1", new="1:1:1", kind="同格", oc="", nc="", iou=1, note=""),
            dict(old="1:1:2", new="", kind="删", oc="", nc="", iou=0, note="")]
    g = rekey_gate(db, rows, 4)
    assert not g["ok"] and g["orphan"] == ["v2:vol04:1:1:2"] and g["n_inst"] == 2
    rows[1] = dict(old="1:1:2", new="1:1:2", kind="同格", oc="", nc="", iou=1, note="")
    assert rekey_gate(db, rows, 4)["ok"]


def test_rekey_gate_retired_u_not_orphan(tmp_path):
    """身份账已作废（u_retired gone／into）的旧格：重切删格，库键留原样读时换现格——只计数不拦（W1）。"""
    import sqlite3
    from guji_manager.swap.booktext import rekey_gate, retired_keys
    db = tmp_path / "g.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE instances(instance_id TEXT, source_id TEXT, label TEXT)")
    c.executemany("INSERT INTO instances VALUES(?,?,?)", [("v2:vol04:1:1:2", "s", "乙"), ("v2:vol04:1:1:3", "s", "丙")])
    c.commit(); c.close()
    cell = lambda a, u: {"a": a, "c": "x", "u": u}
    old = {"pages": [{"columns": [{"cells": [cell("1:1:1", 1), cell("1:1:2", 2), cell("1:1:3", 3)]}]}]}
    new = {"pages": [{"columns": [{"cells": [cell("1:1:1", 1)]}]}], "u_retired": [{"u": 2, "gone": True}, {"u": 3, "into": 1}]}
    assert retired_keys(old, new) == {"1:1:2", "1:1:3"}
    rows = [dict(old="1:1:1", new="1:1:1", kind="同格"), dict(old="1:1:2", new="", kind="删"), dict(old="1:1:3", new="", kind="删")]
    g = rekey_gate(db, rows, 4, retired=retired_keys(old, new))
    assert g["ok"] and g["retired"] == 2 and g["orphan"] == []
    new["u_retired"] = [{"u": 2, "gone": True}]                      # 3 没作废却不在新包：照旧拦
    g = rekey_gate(db, rows, 4, retired=retired_keys(old, new))
    assert not g["ok"] and g["orphan"] == ["v2:vol04:1:1:3"] and g["retired"] == 1


def test_finish_redirect_and_unanchored(tmp_path):
    from guji_manager.swap import finish as F
    t1 = [{"旧格": "vol01:1:1:1", "新格": "vol01:1:1:2", "类别": "改号"}, {"旧格": "vol01:1:1:2", "新格": "", "类别": "删"},
          {"旧格": "vol01:1:1:3", "新格": "vol01:1:1:3", "类别": "同格"}]
    t2 = [{"旧格": "vol01:1:1:2", "新格": "vol01:1:1:5", "类别": "改号"}]
    red = F.redirect_map([t1, t2])
    assert red["vol01:1:1:1"] == "vol01:1:1:5" and red["vol01:1:1:2"] == "vol01:1:1:5" and "vol01:1:1:3" not in red
    rows = [dict(old="1:1:1", new="1:1:2", kind="改号"), dict(old="1:1:2", new="", kind="删"), dict(old="1:1:3", new="1:1:3", kind="同格")]
    lines, gone = F.unanchored_human(rows, {"1:1:1": "甲", "1:1:2": "乙", "1:1:3": "丙", "9:9:9": "丁"}, 1)
    assert len(lines) == 1 and lines[0].startswith("vol01:1:1:2\t") and lines[0].endswith("\t甲")
    assert gone == [("1:1:2", "乙"), ("9:9:9", "丁")]
    rep = F.finish(tmp_path, "vol01", rows, {"1:1:1": "甲"}, run="abc")
    assert rep["recheck"]["n"] == 1 and (tmp_path / "reports/_swap/metrics.jsonl").exists()

def test_copy_cord_plain_and_via_cv(tmp_path, monkeypatch):
    src = tmp_path / "001.cord.json"
    src.write_text('{"pages": []}', encoding="utf-8")
    assert bt._copy_cord(src, tmp_path / "a.json", None) is None and (tmp_path / "a.json").read_text(encoding="utf-8") == '{"pages": []}'
    from guji_manager.swap import cord_site
    def boom(s, d):
        raise SystemExit("页表对不上")
    monkeypatch.setattr(cord_site, "copy_cord_for_site", boom)
    cv = tmp_path / "cv"        # 只当「要换坐标」的开关用
    why = bt._copy_cord(src, tmp_path / "b.json", cv)
    assert why and "页表对不上" in why and not (tmp_path / "b.json").exists()


def test_drop_stored_table_keeps_earlier_tables(tmp_path):
    rev = tmp_path / "lineage" / "revisions"
    rev.mkdir(parents=True)
    old, new = rev / "vol01-aaa.tsv", rev / "vol01-bbb.tsv"
    old.write_text("x"), new.write_text("y")
    bt.drop_stored_table(new)
    assert old.exists() and not new.exists()
    bt.drop_stored_table(old)                 # 最后一张删完：空目录一并收掉
    assert not (tmp_path / "lineage").exists()


def test_sync_headings_keeps_unreadable_chapters(tmp_path):
    """只检出本章时，别章的 headings 不能被 sync_headings 删光（殿本 vol03 #437）。"""
    import json
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "original_version.py").write_text(
        "import json, os\n"
        "def sync_headings(d):\n"
        "    p = os.path.join(d, 'index.json'); x = json.load(open(p))\n"
        "    for c in x['chapters']:\n"
        "        if os.path.isfile(os.path.join(d, c['file'] + '.char.json')): c['headings'] = [{'label': 'new'}]\n"
        "        else: c.pop('headings', None)\n"
        "    json.dump(x, open(p, 'w'))\n", encoding="utf-8")
    v = tmp_path / "Book" / "default"
    v.mkdir(parents=True)
    old = [{"level": 1, "label": "旧", "anchor": "1:1:1"}]
    (v / "index.json").write_text(json.dumps({"chapters": [{"n": 1, "file": "001", "headings": old},
                                                           {"n": 3, "file": "003", "headings": old}]}), encoding="utf-8")
    for t in ("char", "punct"):
        (v / f"003.{t}.json").write_text("{}", encoding="utf-8")
    bt.sync_headings_keep_unreadable(tmp_path, v)
    ch = json.loads((v / "index.json").read_text(encoding="utf-8"))["chapters"]
    assert ch[0]["headings"] == old                       # 001 文件不在：原样保留
    assert ch[1]["headings"] == [{"label": "new"}]        # 003 在盘上：照常重算


def test_merge_keeps_current_codepoint_when_only_norm_differs():
    """只差码位归一的格文本留现行字（同 0.x 出单）；人裁写的是另一码位也留现行（ZM 11-18 vol01 1.x 26 格改反）。"""
    from guji_manager.charnorm import CharNorm
    same = CharNorm({"宮": "宫", "步": "歩"}).same
    old_c, new_c = _char({1: "宫歩東"}), _char({1: "宮步東"})
    rows = bt.cell_table(old_c, _cord({1: "宫歩東"}), new_c, _cord({1: "宮步東"}))
    bt.merge_chars(old_c, new_c, rows, protected={"1:1:2": "步"}, same=same, backed_u={}, held_ruling={})
    assert "".join(x["c"] for x in new_c["pages"][0]["columns"][0]["cells"]) == "宫歩東"


def test_codepoints_of_reads_data_dir(tmp_path):
    from guji_manager.charnorm import codepoints_of
    (tmp_path / "config").mkdir()
    (tmp_path / "books").mkdir()
    (tmp_path / "config" / "codepoints.yaml").write_text("codepoints:\n  宮: 宫\n  别: 別\n", encoding="utf-8")
    (tmp_path / "books" / "vol01.yaml").write_text("codepoints:\n  别: 另\n", encoding="utf-8")
    assert codepoints_of(tmp_path, "vol01") == {"宮": "宫", "别": "另"}
    assert codepoints_of(tmp_path / "nope") == {}


@pytest.fixture(autouse=True)
def _auto_u(request, monkeypatch):
    """旧测试的格／卡都没写 u：给「双方都没有 u」的格配同一个 u，让它们照旧测各自的规则；新规则（卡 u＝格 u）有专门的测试自己写 u。"""
    if "equal_u" in request.node.name or "machine_glyph" in request.node.name:
        return
    orig = bt.fill_pending_blanks

    def wrapped(new_char, pending, *a, **k):
        if isinstance(pending, dict):
            cells = {x["a"]: x for pg in new_char["pages"] for col in pg["columns"] for x in col["cells"]}
            for i, (key, e) in enumerate(pending.items()):
                x = cells.get(key)
                if x is not None and isinstance(e, dict) and x.get("u") is None:
                    if e.get("u") is None:
                        e["u"] = 1000 + i
                    x["u"] = e["u"]
        return orig(new_char, pending, *a, **k)
    monkeypatch.setattr(bt, "fill_pending_blanks", wrapped)


def test_fill_pending_blanks_writes_first_choice_not_lacuna():
    """待审格换完还是 □（现行、新包都没字）：写首选字、去 lacuna；人裁保护格、图片格、没候选的不动（sheldon 11-18）。"""
    new_c = _char({1: "□□□□"})
    cells = new_c["pages"][0]["columns"][0]["cells"]
    cells[0]["lacuna"] = True
    cells[2]["fig"] = ""
    pending = {"1:1:1": {"cell": "1:1:1", "lib_top": [{"c": "日", "s": 0.98}, {"c": "曰", "s": 0.94}]},
               "1:1:2": {"cell": "1:1:2", "lib_top": [{"c": "注"}]},
               "1:1:3": {"cell": "1:1:3", "lib_top": [{"c": "圖"}]},
               "1:1:4": {"cell": "1:1:4"}}
    out = bt.fill_pending_blanks(new_c, pending, protected={"1:1:2": "□"})
    assert out == [("1:1:1", None, "□", "日")]
    assert {k: v for k, v in cells[0].items() if k != "u"} == {"a": "1:1:1", "c": "日"}
    assert cells[1]["c"] == "□" and cells[2]["c"] == "□" and cells[3]["c"] == "□"
    assert bt.fill_pending_blanks(_char({1: "□"}), {"1:1:1"}) == []       # 只给格号集合：取不到首选字，不动


def test_fill_pending_blanks_ref_only_stays_blank():
    """12-22（MJ 脉经换包填字）：首选字只有整理本对位／上下文、字形库／相似字里没有它＝没有图像证据：留 □ 挂待审，记进 kept。"""
    new_c = _char({1: "□□□□□"})
    pending = {"1:1:1": {"ref": {"c": "故"}},                                         # 只有整理本：留
               "1:1:2": {"ref": {"c": "遲"}, "lib_top": [{"c": "遲"}]},                # 图像侧也支持：写
               "1:1:3": {"refc": "委", "alt": [{"c": "如"}]},                          # 整理本是别的字：不写（首选取整理本）
               "1:1:4": {"ctx": {"c": "之"}},                                          # 只有上下文：留
               "1:1:5": {"stale": {"c": "歳"}, "ref": {"c": "歲"}}}                    # 旧人裁字：写
    kept: list = []
    out = bt.fill_pending_blanks(new_c, pending, kept=kept)
    assert sorted(o[0] for o in out) == ["1:1:2"]            # 12-25：旧人裁字（stale）也不填，只认字形库首位
    assert sorted(k[0] for k in kept) == ["1:1:1", "1:1:3", "1:1:4", "1:1:5"]


def test_merge_fig_cell_and_placeholder_take_new_blank():
    """以图代字格（带 fig）照新包 □，人裁字也不回填；旧文本是占位 〓、新包落 □ 的照新包（ZM 11-19 vol20）。"""
    old_c, new_c = _char({1: "甲〓乙〓丙"}), _char({1: "甲□乙□丙"})
    new_c["pages"][0]["columns"][0]["cells"][1]["fig"] = {"alt": "篆字"}
    rows = bt.cell_table(old_c, _cord({1: "甲〓乙〓丙"}), new_c, _cord({1: "甲□乙□丙"}))
    rep = bt.merge_chars(old_c, new_c, rows, protected={"1:1:2": "𦱪"}, backed_u={}, held_ruling={})
    assert "".join(x["c"] for x in new_c["pages"][0]["columns"][0]["cells"]) == "甲□乙□丙"
    assert [r[0] for r in rep["fig_blank"]] == ["1:1:2"] and [r[0] for r in rep["placeholder_to_blank"]] == ["1:1:4"]
    assert bt.blanked_cells(rep) == {"1:1:2", "1:1:4"}
    # 旧字是真字、新包 □（不是图片格）：照旧留现字（RETURN_TO_BLANK）
    old2, new2 = _char({1: "甲乙"}), _char({1: "甲□"})
    bt.merge_chars(old2, new2, bt.cell_table(old2, _cord({1: "甲乙"}), new2, _cord({1: "甲□"})), backed_u={}, held_ruling={})
    assert new2["pages"][0]["columns"][0]["cells"][1]["c"] == "乙"


def test_sync_check_chars_punct_and_entity():
    old_c, new_c = _char({1: "甲〓乙丙"}), _char({1: "甲□乙丙"})
    rows = bt.cell_table(old_c, _cord({1: "甲〓乙丙"}), new_c, _cord({1: "甲□乙丙"}))
    slots = [(x["a"], x["c"]) for x in old_c["pages"][0]["columns"][0]["cells"]]
    punct = {"punctuations": [{"anchor": "1:1:2", "pre_char": "〓", "mark": "，"},
                              {"anchor": "1:1:3", "pre_char": "乙", "mark": "。"}]}
    entity = {"entities": [{"id": "e1", "anchor": {"start": "1:1:1", "end": "1:1:3"}, "text": "甲〓乙"},
                           {"id": "e2", "anchor": {"start": "1:1:3", "end": "1:1:4"}, "text": "乙丙"}]}
    n = bt.sync_check_chars(slots, new_c, rows, {"1:1:2"}, punct, entity)
    assert (n["punct"], n["entity"]) == (1, 1) and n["review"] == []
    assert punct["punctuations"][0]["pre_char"] == "□" and punct["punctuations"][1]["pre_char"] == "乙"
    assert entity["entities"][0]["text"] == "甲□乙" and entity["entities"][1]["text"] == "乙丙"


def test_sync_check_chars_heading_multi_and_review():
    old_c, new_c = _char({1: "甲〓乙丙"}), _char({1: "甲□乙丙"})
    rows = bt.cell_table(old_c, _cord({1: "甲〓乙丙"}), new_c, _cord({1: "甲□乙丙"}))
    slots = [(x["a"], x["c"]) for x in old_c["pages"][0]["columns"][0]["cells"]]
    punct = {"punctuations": [{"anchor": "1:1:2", "mark": "###"}]}            # 标题符没有 pre_char，不补
    tgt = {"status": "matched_multi", "targets": [{"entity_id": "x", "canonical_name": "X", "part": "甲"},
                                                  {"entity_id": "y", "canonical_name": "Y", "part": "〓"}]}
    entity = {"entities": [{"id": "e1", "anchor": {"start": "1:1:1", "end": "1:1:2"}, "text": "甲〓", "target": tgt}]}
    n = bt.sync_check_chars(slots, new_c, rows, {"1:1:2"}, punct, entity)
    assert punct["punctuations"][0] == {"anchor": "1:1:2", "mark": "###"}
    e = entity["entities"][0]
    assert e["text"] == "甲□" and [x["part"] for x in e["target"]["targets"]] == ["甲", "□"]
    assert e["target"]["status"] == "matched_multi" and e["anchor"] == {"start": "1:1:1", "end": "1:1:2"}
    assert n["review"] == [("e1", "甲□")]                                   # 尾字成 □、□ 占一半：待复核


def test_unk_blank_cell_counts_as_blanked():
    old_c, new_c = _char({1: "甲〓"}), _char({1: "甲□"})
    new_c["pages"][0]["columns"][0]["cells"][1]["unk"] = "木"
    rep = bt.merge_chars(old_c, new_c, bt.cell_table(old_c, _cord({1: "甲〓"}), new_c, _cord({1: "甲□"})), backed_u={}, held_ruling={})
    assert "placeholder_to_blank" not in rep and bt.blanked_cells(rep) == {"1:1:2"}


def test_declare_fig_file(tmp_path):
    (tmp_path / "index.json").write_text('{"chapters": [{"n": 20, "file": "020.md", "norm_file": "020.norm.json"}]}', encoding="utf-8")
    assert not bt.declare_fig_file(tmp_path, "020")                  # 没有 fig.json 不动
    (tmp_path / "020.fig.json").write_text("{}", encoding="utf-8")
    assert bt.declare_fig_file(tmp_path, "020")
    assert '"fig_file": "020.fig.json"' in (tmp_path / "index.json").read_text(encoding="utf-8")
    assert not bt.declare_fig_file(tmp_path, "020")                  # 已有不重复加


def _uchar(cells, **top):
    return {"u_max": max((c.get("u", 0) for c in cells), default=0), **top,
            "pages": [{"page": 1, "columns": [{"col": 1, "cells": cells}]}]}


def test_u_handoff_blocks_new_package_without_u():
    old = _uchar([{"a": "1:1:1", "u": 1, "c": "欽"}, {"a": "1:1:2", "u": 2, "c": "定"}])
    new = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": "欽"}, {"a": "1:1:2", "c": "定"}]}]}]}
    why, gone = bt.u_handoff(old, new)
    assert why and "没带字格永久编号 u" in why and gone == []
    # 旧版也没 u（未迁册）：不拦
    assert bt.u_handoff({"pages": new["pages"]}, new) == (None, [])


def test_u_handoff_retires_unexported_old_u():
    old = _uchar([{"a": "1:1:1", "u": 1, "c": "欽"}, {"a": "1:1:2", "u": 2, "c": "定"}, {"a": "1:1:3", "u": 3, "c": "四"}],
                 u_retired=[{"u": 9, "gone": True}], u_max=9)
    new = _uchar([{"a": "1:1:1", "u": 1, "c": "欽"}, {"a": "1:1:2", "u": 3, "c": "四"}])
    why, gone = bt.u_handoff(old, new)
    assert why is None and gone == [2]
    assert new["u_retired"] == [{"u": 2, "gone": True}, {"u": 9, "gone": True}]
    assert new["u_max"] == 9
    rows = bt.cell_table_by_u(old, new)
    assert [r["kind"] for r in rows] == ["同格", "删", "改号"]


def test_u_handoff_keeps_old_retired_record():
    """作废记录只增不改（全唐文 118，12-21 GM4）：book-text 已登记 gone 的 u，新包写成 into 时以旧记录为准。"""
    old = _uchar([{"a": "1:1:1", "u": 1, "c": "欽"}], u_retired=[{"u": 7, "gone": True}], u_max=7)
    new = _uchar([{"a": "1:1:1", "u": 1, "c": "欽"}], u_retired=[{"u": 7, "into": 1}], u_max=7)
    why, gone = bt.u_handoff(old, new)
    assert why is None and gone == []
    assert new["u_retired"] == [{"u": 7, "gone": True}]


def test_fill_pending_blanks_never_writes_placeholders():
    new_c = _char({1: "□□"})
    pending = {"1:1:1": {"lib_top": [{"c": "〓"}], "alt": [{"c": "▣"}]},
               "1:1:2": {"lib_top": [{"c": "▣"}], "alt": [{"c": "纏"}]}}
    out = bt.fill_pending_blanks(new_c, pending)
    assert out == []            # 12-25：只认 lib_top 首位；〓▣ 不算，相似字 alt 也不填


def _seat_cord(cols, seats):
    """_cord 再加空位记号：seats={列: [格序号(1 起)…]}，记号框与该格框重合（包把这块位置钉成空位又切出了格）。"""
    d = _cord(cols)
    d["pages"][0]["marks"] = [{"kind": "blank", "col": k, "slot": i, "box": [100 - 10 * k, 10 * (i - 1), 10, 10]}
                              for k, v in seats.items() for i in v]
    return d


def test_blank_seat_cells_only_cells_on_blank_marks():
    d = _seat_cord({1: "□□□申", 2: "甲乙"}, {1: [1, 2, 3]})
    d["pages"][0]["marks"].append({"kind": "seal", "col": 2, "box": [80, 0, 10, 10]})
    assert bt.blank_seat_cells(d) == {"1:1:1", "1:1:2", "1:1:3"}
    assert bt.blank_seat_cells(_cord({1: "甲"})) == set() and bt.blank_seat_cells(None) == set()


def test_merge_blank_seat_returns_to_blank_but_not_lacuna_or_human():
    """全唐文 030 92:2:1–3（12-03）：包钉成空位的格，现行文本是先前按参照首选字填的「隧前小」；待审撤了、无人裁 → 回 □。
    真阙文（不在空位上）、人裁保护、还开着待审的照旧。"""
    old_c = _char({1: "隧前小申嚴"})
    new_c = _char({1: "□□□申□"})
    new_c["pages"][0]["columns"][0]["cells"][4]["lacuna"] = True
    cord = _cord({1: "隧前小申嚴"})
    seats = bt.blank_seat_cells(_seat_cord({1: "□□□申□"}, {1: [1, 2, 3]}))
    rows = bt.cell_table(old_c, cord, new_c, _cord({1: "□□□申□"}))
    rep = bt.merge_chars(old_c, new_c, rows, protected={"1:1:2": "前"}, blank_seats=seats, backed_u={}, held_ruling={})
    got = "".join(x["c"] for x in new_c["pages"][0]["columns"][0]["cells"])
    assert got == "□前□申嚴"
    assert [r[0] for r in rep["blank_seat"]] == ["1:1:1", "1:1:3"]
    assert [r[0] for r in rep["return_to_blank"]] == ["1:1:5"]          # 真阙文仍保留现字、进复审
    assert {"1:1:1", "1:1:3"} <= bt.blanked_cells(rep)                  # 标点 pre_char／专名 text 要跟改
    new2 = _char({1: "□□□申□"})
    rep2 = bt.merge_chars(old_c, new2, rows, pending={"1:1:1"}, blank_seats=seats, backed_u={}, held_ruling={})
    assert new2["pages"][0]["columns"][0]["cells"][0]["c"] == "隧"     # 待审还开着：不动
    assert [r[0] for r in rep2["blank_seat"]] == ["1:1:2", "1:1:3"]
    new3 = _char({1: "□□□申□"})
    rep3 = bt.merge_chars(old_c, new3, rows, backed_u={}, held_ruling={})                            # 不给空位：旧行为，逐格 return_to_blank
    assert "".join(x["c"] for x in new3["pages"][0]["columns"][0]["cells"]) == "隧前小申嚴" and "blank_seat" not in rep3


def test_fill_pending_blanks_skips_context_blank_and_blank_seats():
    """疑问码含 context_blank_cell（CV 看格里空白）或包钉成空位的格：参照首选字不写进文本（12-03 隧前小）。"""
    new_c = _char({1: "□□□□"})
    cells = new_c["pages"][0]["columns"][0]["cells"]
    pending = {"1:1:1": {"cell": "1:1:1", "why": ["ref_lacuna", "context_blank_cell"], "refc": "隧"},
               "1:1:2": {"cell": "1:1:2", "why": "库里没有这个字,context_blank_cell", "refc": "前"},
               "1:1:3": {"cell": "1:1:3", "refc": "小"},
               "1:1:4": {"cell": "1:1:4", "refc": "申", "lib_top": [{"c": "申"}]}}      # 12-22：整理本字要有字形库／相似字佐证才写
    out = bt.fill_pending_blanks(new_c, pending, blank_seats={"1:1:3"})
    assert out == [("1:1:4", None, "□", "申")]
    assert [x["c"] for x in cells] == ["□", "□", "□", "申"]


def test_drop_manual_blank_then_table_deletes_old_char():
    """人工钉空位上导出了字格（cv #2565 前 roster 路径，全唐文 040:86:9:1 版框认成「卜」）：去掉后旧文本该格按对照表删。"""
    old_c, new_c = _char({1: "大唐", 9: "卜"}), _char({1: "大唐", 9: "□"})
    new_c["pages"][0]["columns"][1]["lead_blank"] = 1
    new_d = _cord({1: "大唐", 9: "□"})
    out = bt.drop_manual_blank(new_c, new_d, {"1:9:1"})
    assert out == [("1:9:1", "□")]
    col9 = new_c["pages"][0]["columns"][1]
    assert col9 == {"col": 9, "cells": [], "kind": "blank"}
    assert [c["a"] for c in new_d["pages"][0]["cells"]] == ["1:1:1", "1:1:2"]
    rows = bt.cell_table(old_c, _cord({1: "大唐", 9: "卜"}), new_c, new_d)
    assert ("1:9:1", "") in {(r["old"], r["new"]) for r in rows if r["kind"] == "删"}
    assert bt.drop_manual_blank(new_c, new_d, set()) == []
    fig = _char({9: "□"})
    fig["pages"][0]["columns"][0]["cells"][0]["fig"] = "f1"
    assert bt.drop_manual_blank(fig, None, {"1:9:1"}) == []           # 以图代字格不动


def test_manual_blank_cells_reads_row_segment(tmp_path, monkeypatch):
    import json
    from guji_manager import _cv
    rs = {"cells": {"columns": [
        {"col": 9, "cells": [{"kind": "blank", "flags": ["manual"], "slot": 1, "sub": None}]},
        {"col": 8, "cells": [{"kind": "blank", "flags": [], "slot": 1, "sub": None},
                              {"kind": "char", "flags": ["manual"], "slot": 2, "sub": None}]}]}}
    f = tmp_path / "p0086.json"
    f.write_text(json.dumps(rs), encoding="utf-8")

    class _S:
        def path(self, book, step, key):
            assert step == "row_segment"
            return f if key.endswith("86") else tmp_path / "nope.json"
    monkeypatch.setattr(_cv, "ProductStore", _S)
    assert bt.manual_blank_cells("040", [86, 87]) == {"86:9:1"}


def test_manual_blank_cells_none_when_no_products(tmp_path, monkeypatch):
    from guji_manager import _cv

    class _S:
        def path(self, book, step, key):
            return tmp_path / "nope.json"
    monkeypatch.setattr(_cv, "ProductStore", _S)
    assert bt.manual_blank_cells("040", [86]) is None          # 一页都读不到：停，不当没有
    assert bt.manual_blank_cells("040", []) == set()


def _pages_char(n, u0=1):
    pages, u = [], u0
    for pg in range(1, n + 1):
        pages.append({"page": pg, "columns": [{"col": 1, "cells": [{"a": f"{pg}:1:1", "u": u, "c": "之"}]}]})
        u += 1
    return {"u_max": u - 1, "pages": pages}


def test_u_handoff_blocks_whole_pages_missing(monkeypatch):
    """史記 15 册（12-05）：导出只出 7/247 页，落文本把其余页的旧 u 全补记 gone——整页缺 ≥3 页拦下。
    v0.8.81（GM4 12-22，后汉书 32 的 110:8）：现行该页有真字、换包后这页没有真字，1 页也拦；放行要 GUJI_SWAP_PAGE_WAIVE=<理由>。"""
    _waive.revoke(monkeypatch, "allow_page_drop")
    _waive.revoke(monkeypatch, "swap_page_waive")
    old = _pages_char(10)
    new = {"u_max": 10, "pages": old["pages"][:5]}
    why, gone = bt.u_handoff(old, json.loads(json.dumps(new)))
    assert why and "5 页正文没有真字" in why and gone == []
    assert bt.dropped_pages(old, new) == [6, 7, 8, 9, 10]
    assert bt.dropped_pages(old, new, {6, 7, 8}) == [9, 10]      # text_skip_pages 不算
    # 缺 1–2 页：现行有真字也拦（不设 N），原先只提示
    new2 = {"u_max": 10, "pages": old["pages"][:8]}
    why, gone = bt.u_handoff(old, new2)
    assert why and "2 页正文没有真字" in why and gone == []
    # 缺 1–2 页：现行页上只有占位格（没有真字）也拦（12-22 总管令：旧页有格、新包 0 格就拦）
    old_ph = {"u_max": 3, "pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": "一", "u": 1}]}]},
                                    {"page": 2, "columns": [{"col": 1, "cells": [{"a": "2:1:1", "c": "□", "u": 2}]}]}]}
    new_ph = {"u_max": 3, "pages": [old_ph["pages"][0], {"page": 2, "columns": []}]}
    _waive.revoke(monkeypatch, "swap_page_waive")
    why, gone = bt.u_handoff(old_ph, json.loads(json.dumps(new_ph)))
    assert why and "新包整页 0 格" in why and gone == []
    # 写明理由的单独放行口：放行后回到旧口径（缺 1–2 页只提示、补记 gone；≥3 页另按 GUJI_ALLOW_PAGE_DROP）
    _waive.grant(monkeypatch, "swap_page_waive", "表格页整页删，已看图")
    why, gone = bt.u_handoff(old_ph, json.loads(json.dumps(new_ph)))
    assert why is None and gone == [2]
    why, gone = bt.u_handoff(old, json.loads(json.dumps(new2)))
    assert why is None and gone == [9, 10]
    why, gone = bt.u_handoff(old, json.loads(json.dumps(new)))
    assert why and "整页缺 5 页" in why
    _waive.grant(monkeypatch, "allow_page_drop", "1")
    why, gone = bt.u_handoff(old, json.loads(json.dumps(new)))
    assert why is None and gone == [6, 7, 8, 9, 10]


def test_emptied_real_pages_catches_empty_page_with_one_real_char():
    """后汉书 32：110:8 题名列「書卷一百二十考」被新包切成空页——页在、没有格；只有 1 个真字也拦；□ 不算真字。"""
    old = {"pages": [{"page": 110, "columns": [{"col": 8, "cells": [{"a": "110:8:1", "c": "書"}, {"a": "110:8:2", "c": "□"}]}]},
                     {"page": 111, "columns": [{"col": 1, "cells": [{"a": "111:1:1", "c": "□"}]}]}]}
    new = {"pages": [{"page": 110, "columns": []}, {"page": 111, "columns": []}]}
    assert bt.emptied_real_pages(old, new) == {110: [("110:8:1", "書")]}        # 111 页只有 □：不算
    assert bt.emptied_real_pages(old, new, {110}) == {}                           # text_skip_pages 本就不出正文
    assert bt.emptied_real_pages(old, old) == {}


def test_human_already_in_text_not_ledger_problem(tmp_path, monkeypatch):
    _waive.grant(monkeypatch, "swap_no_ai_hold_reason", "test：没给 ws_id")
    """人裁晚于包：新包还是机器旧字，book-text 现行已是人裁字——落字＝人裁＝现行，不算账不平（SJ 史記 15 册 6 格，12-05）。"""
    import subprocess
    repo = tmp_path / "bt"
    vdir = repo / "Book" / "default"
    vdir.mkdir(parents=True)
    (repo / "scripts").mkdir()
    (repo / "scripts" / "original_version.py").write_text(
        "import json\ndef dump_json(p, d):\n    open(p, 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False))\n",
        encoding="utf-8")
    for t, x in (("char", _char({1: "方苞"})), ("cord", _cord({1: "方苞"})), ("punct", {"punctuations": []}), ("entity", {"entities": []})):
        (vdir / f"001.{t}.json").write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=a@b", "-c", "user.name=t", "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=a@b", "-c", "user.name=t", "commit", "-qm", "x"], check=True)
    (vdir / "001.char.json").write_text(json.dumps(_char({1: "方芭"}), ensure_ascii=False), encoding="utf-8")   # 新包：机器旧字
    (vdir / "001.cord.json").write_text(json.dumps(_cord({1: "方芭"}), ensure_ascii=False), encoding="utf-8")

    class _RA:
        def load_cells(self, p):
            return p
    from guji_manager.closeout import remap_lib
    monkeypatch.setattr(remap_lib, "load_ra", lambda repo: _RA())
    monkeypatch.setattr(remap_lib, "run", lambda ra, ch, nc, p, e, cells: {"punct": p, "entity": e, "report": [], "moved": 0, "left": 0})
    r = bt.remap_in_repo(repo, vdir, "001", out_dir=tmp_path / "o", human={"1:1:2": "苞"})
    assert r["ok"], r["problems"]
    assert any("人裁已在文本里 1 格" in n for n in r["notes"])
    assert "苞" in (vdir / "001.char.json").read_text(encoding="utf-8")
    # 现行文本不是人裁字（人裁没进 protected）时不受影响；人裁与现行不同的冲突照旧拦——由 protected_cells 只收现行＝人裁的格保证


def test_resolve_provenance_needs_marker(monkeypatch):
    monkeypatch.delenv("GUJI_PROVENANCE", raising=False)
    assert bt.resolve_provenance(None, "换包", None) is None
    assert bt.resolve_provenance("随便写点", "换包") is None            # 显式值没有标记不算
    assert bt.resolve_provenance("GUJI-1234", None) == "GUJI-1234"
    assert bt.resolve_provenance(None, "说明里带 evt_abc123") == "evt_abc123"
    monkeypatch.setenv("GUJI_PROVENANCE", "GUJI-99")
    assert bt.resolve_provenance(None, "换包") == "GUJI-99"


def test_stamp_records_adds_marker_only_where_missing():
    rec = ["版本记录: 995ejelvk0/038 | 文本 | 0.1.0→0.1.1 | 换包", "版本记录: 995ejelvk0/038 | 标点 | 0.1.0→0.1.1 | GUJI-5"]
    out = bt.stamp_records(rec, "GUJI-1234")
    assert out[0].endswith("| GUJI-1234") and out[1] == rec[1]
    assert bt.stamp_records(rec, None) == rec
    # 与 book-text check_cell_provenance 的判法一致：该章一行带书/章 + 标记
    assert all(bt.PROVENANCE_RE.search(x) for x in out)


def test_do_book_swap_refuses_without_provenance(tmp_path, monkeypatch):
    monkeypatch.delenv("GUJI_PROVENANCE", raising=False)
    wt = tmp_path / "wt"
    wt.mkdir()
    (wt / "x").write_text("x")
    import subprocess
    subprocess.run(["git", "init", "-q", str(wt)], check=True)
    subprocess.run(["git", "-C", str(wt), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "i"], check=True)
    r = bt.do_book(wt, tmp_path, "vol38", "995ejelvk0", tmp_path / "exp", note="换包", push=False, pending={}, out_dir=tmp_path / "o")
    assert r["status"] == "blocked" and "出处" in r["why"]


def test_ledger_human_char_follows_shifted_box():
    """SJ 史記 30:2:7:10「十」：重切后旧框（删）的字落在邻格改号来的新格上，人裁跟字走，不算账不平。"""
    new_c = _char({1: "第十六"})
    rows = [dict(old="1:1:1", new="1:1:1", kind="同格", oc="第", nc="第"),
            dict(old="1:1:2", new="", kind="删", oc="十", nc=""),
            dict(old="1:1:3", new="1:1:2", kind="改号", oc="六", nc="十"),
            dict(old="", new="1:1:3", kind="新增", oc="", nc="六")]
    pn, probs = bt.human_ledger(rows, {"1:1:2": "十"}, new_c)
    assert pn == {"1:1:2": "十"} and probs == []
    # 邻格新字不是人裁字：仍报
    rows[2]["nc"] = "七"
    pn, probs = bt.human_ledger(rows, {"1:1:2": "十"}, new_c)
    assert pn == {} and len(probs) == 1


def test_ledger_human_char_follows_readded_cell_other_column():
    rows = [{"old": "142:3:15a", "new": None, "kind": "删", "nc": None},
            {"old": None, "new": "142:5:15", "kind": "新增", "nc": "說"}]
    out, probs = bt.human_ledger(rows, {"142:3:15a": "說"}, {"pages": []})
    assert out == {"142:5:15": "說"} and not probs


def test_lost_chars_blocks_unfound_and_allows_merged():
    nc = {"pages": [{"columns": [{"cells": [{"a": "5:2:3", "c": "乙"}]}]}]}
    rows = [{"old": "5:2:4", "new": None, "kind": "删", "oc": "乙", "nc": None},
            {"old": "5:2:9", "new": None, "kind": "删", "oc": "甲", "nc": None},
            {"old": "5:2:5", "new": None, "kind": "删", "oc": "□", "nc": None}]
    assert bt.lost_chars(rows, nc) == ["5:2:9「甲」"]           # 零星一格：v0.8.79 起列尾缺格也拦（判不出整理本在不在）
    hard, soft = bt.lost_chars(rows, nc, split=True)
    assert hard == ["5:2:9「甲」"] and not soft
    col = [{"old": f"5:2:{i}", "new": None, "kind": "删", "oc": "甲", "nc": None} for i in (9, 10, 11, 12)]
    assert len(bt.lost_chars(col, nc)) == 4                    # 同列 3 格且整页净少 ≥3：拦
    nc2 = {"pages": [{"columns": [{"cells": [{"a": f"5:3:{i}", "c": "丁"} for i in range(1, 6)]}]}]}
    assert bt.lost_chars(col, nc2) == []                       # 整页格数持平（旧列被重读成别的字）：放行


def test_lost_chars_blocks_single_stroke_replaced_by_duplicate_neighbor():
    """12-22 后汉书 01:168:7「各一等」→「各等等」：「一」格被删、同位新增复制邻字的格；零星也要硬拦。"""
    nc = {"pages": [{"columns": [{"cells": [{"a": "168:7:6", "c": "各"}, {"a": "168:7:7", "c": "等"}, {"a": "168:7:8", "c": "等"}]}]}]}
    rows = [{"old": "168:7:7", "new": None, "kind": "删", "oc": "一", "nc": None},
            {"old": None, "new": "168:7:8", "kind": "新增", "oc": None, "nc": "等"}]
    hard, soft = bt.lost_chars(rows, nc, split=True)
    assert hard == ["168:7:7「一」"] and not soft
    # 没有同位复制邻字的新增：仍是零星放行
    rows2 = [rows[0]]
    hard2, soft2 = bt.lost_chars(rows2, nc, split=True)
    assert soft2 == ["168:7:7「一」"] and not hard2


def test_lost_chars_exempts_retired_fake_a_by_ledger_why():
    """左行单行列：旧包每个 slot 都有假 a（读成怪字），新包只有 b；对照表按 u 出表，豁免读账 why 而不是 char 列旗。"""
    from guji_manager.formats import guji_char_cord as cc
    def pj(with_a):
        cells = []
        for i in range(1, 7):
            if with_a:
                cells.append({"id": f"a{i}", "a": f"7:2:{i}a", "o": 2 * i, "c": "丶", "box": [10, 10 * i, 9, 9], "lane": "jz_r"})
            cells.append({"id": f"b{i}", "a": f"7:2:{i}b", "o": 2 * i + 1, "c": "乙", "box": [10, 10 * i, 9, 9], "lane": "jz_l"})
        n = len(cells)
        return {"pages": [{"page": 7, "cells": cells, "regions": [], "columns": [
            {"id": "c2", "n": 2, "kind": "body", "box": [800, 0, 90, 900], "raised": 0, "lead_blank": 0,
             "runs": [{"lane": "jz_r", "o": [2, 2 * 7]}, {"lane": "jz_l", "o": [2, 2 * 7]}] if with_a else []}]}]}
    old_c = _old = None
    keys = [f"7:2:{i}{s}" for i in range(1, 7) for s in "ab"]
    old_u = {k: 10 + j for j, k in enumerate(keys)}
    new_u = {k: u for k, u in old_u.items() if k.endswith("b")}
    ret = [{"u": u, "gone": True} for k, u in old_u.items() if k.endswith("a")]
    old_char = {"pages": [{"page": 7, "columns": [{"col": 2, "cells": [{"a": k, "c": "丶" if k.endswith("a") else "乙", "u": u} for k, u in old_u.items()]}]}]}
    new_char = {"pages": [{"page": 7, "columns": [{"col": 2, "cells": [{"a": k, "c": "乙", "u": u} for k, u in new_u.items()]}]}], "u_retired": ret}
    rows = bt.cell_table_by_u(old_char, new_char)
    dels = [r for r in rows if r["kind"] == "删"]
    assert len(dels) == 6 and all(r["u"] in {x["u"] for x in ret} for r in dels)
    assert len(bt.lost_chars(rows, new_char)) == 6                        # 账里没 why：照旧拦
    ex = {x["u"] for x in ret}
    assert bt.lost_chars(rows, new_char, exempt_us=ex) == []
    assert bt.lost_chars(rows, new_char, split=True, exempt_us=ex) == ([], [])
    assert bt.lost_chars(rows, new_char, exempt_us=set(list(ex)[:2]))     # 只豁免部分：剩下的照拦


def test_lost_chars_whole_column_blocks_even_if_page_count_equal():
    nc = {"pages": [{"columns": [{"cells": [{"a": f"5:3:{i}", "c": "丁"} for i in range(1, 30)]}]}]}
    rows = [{"old": f"5:2:{i}", "new": None, "kind": "删", "oc": "甲", "nc": None} for i in range(1, 10)]
    assert len(bt.lost_chars(rows, nc)) == 9


def test_follow_u_punct_moves_anchor_to_u_cell_with_same_char():
    nc = {"pages": [{"page": 15, "columns": [{"cells": [{"a": "15:1:17", "c": "公", "u": 3489}, {"a": "15:1:18a", "c": "北", "u": 3490}]}]}]}
    pj = {"punctuations": [{"anchor": "15:1:18a", "pre_char": "公", "u": 3489, "pos": "after", "mark": "，", "kind": "point"},
                           {"anchor": "15:1:18a", "pre_char": "北", "u": 3490, "pos": "after", "mark": "。", "kind": "point"}]}
    out = bt.follow_u_punct(pj, nc)
    assert out == [(0, "15:1:18a", "15:1:17", "公")] and pj["punctuations"][1]["anchor"] == "15:1:18a"


def test_drop_punct_on_emptied_pages():
    nc = {"pages": [{"page": 116, "columns": []}, {"page": 5, "columns": [{"cells": [{"a": "5:1:1", "c": "甲", "u": 1}]}]}]}
    pj = {"punctuations": [{"anchor": "116:1:13", "pre_char": "□", "u": 9}, {"anchor": "5:1:1", "pre_char": "甲", "u": 1}]}
    assert bt.drop_punct_on_emptied_pages(pj, nc) == [(0, "116:1:13", "□")] and len(pj["punctuations"]) == 1


def test_ledger_human_char_follows_readded_cell_same_column_adjacent_row():
    rows = [{"old": "2:4:2", "new": None, "kind": "删", "nc": None},
            {"old": None, "new": "2:4:1", "kind": "新增", "nc": "唐"}]
    out, probs = bt.human_ledger(rows, {"2:4:2": "唐"}, {"pages": []})
    assert out == {"2:4:1": "唐"} and not probs


def test_refresh_entity_placeholders():
    nc = {"pages": [{"page": 1, "columns": [{"cells": [{"a": f"1:1:{i}", "c": c} for i, c in enumerate("宜春芥苑", 1)]}]}]}
    ej = {"entities": [{"id": "e1", "text": "宜□□苑", "anchor": {"start": "1:1:1", "end": "1:1:4"}}]}
    assert bt.refresh_entity_placeholders(ej, nc) == [("e1", "宜□□苑", "宜春芥苑")] and ej["entities"][0]["text"] == "宜春芥苑"
    ej2 = {"entities": [{"id": "e2", "text": "宜X□苑", "anchor": {"start": "1:1:1", "end": "1:1:4"}}]}
    assert bt.refresh_entity_placeholders(ej2, nc) == []


def test_emptied_columns():
    def ch(cols):
        return {"pages": [{"page": 3, "columns": [{"cells": [{"a": f"3:{c}:{i}", "c": x} for i, x in enumerate(cs, 1)]} for c, cs in cols.items()]}]}
    old = ch({1: "一二三四五六", 8: "後漢書卷十"})
    assert bt.emptied_columns(old, ch({1: "一二三四五六"})) == ["3:8（旧 5 格含 5 字）"]
    assert bt.emptied_columns(old, ch({1: "一二三四五六", 8: "後漢書卷十"})) == []
    assert bt.emptied_columns(ch({1: "一二三", 8: "□□□□□"}), ch({1: "一二三"})) == []


def test_lost_chars_exempt_from_real_uid_advance_ledger_line():
    """GM2 的 uid advance（旗标段内假 a 先退役、记 why）写出的账行 → Ledger.retired_why → 换包拦截豁免，两边对得上。"""
    from guji_manager.uid import enter_page
    from guji_manager.uid.ledger import Ledger, make_line
    from guji_manager.uid.match import Cell
    from guji_manager.uid.source import PageCut, parse_left_solo
    led = Ledger.__new__(Ledger)
    led.book, led.lines, led.root, led.path = "b", [], None, None
    prev = {f"b:5:3:{i}{s}": 10 * i + j for i in range(9, 13) for j, s in enumerate("ab")}
    led.lines.append(make_line("b", 5, "s0", prev, boxes={k: [n * 60, 0, 50, 50] for n, k in enumerate(prev)},
                               chars={k: "丶" if k.endswith("a") else "乙" for k in prev}, lineage=[], via={}, src="t"))
    led.page = lambda pg: led.lines[-1]
    new = [Cell(f"b:5:3:{i}b", ((2 * n + 1) * 60, 0, (2 * n + 1) * 60 + 50, 50), "乙") for n, i in enumerate(range(9, 13))]
    cut = PageCut(5, "s1", new, {c.id: [0, 0, 1, 1] for c in new}, left_solo={3: parse_left_solo(["jiazhu_left_solo:9-12"])})
    ctr = iter(range(100, 200))
    led.lines.append(enter_page(led, cut, lambda: next(ctr), src="t"))
    ex = {u for u, w in led.retired_why().items() if w == "jiazhu_left_solo"}
    fake = {u for k, u in prev.items() if k.endswith("a")}
    assert ex == fake
    old_char = {"pages": [{"columns": [{"cells": [{"a": k[2:], "c": "丶" if k.endswith("a") else "乙", "u": u} for k, u in prev.items()]}]}]}
    new_char = {"pages": [{"columns": [{"cells": [{"a": c.id[2:], "c": "乙", "u": led.lines[-1]["map"][c.id]} for c in new]}]}],
                "u_retired": list(led.retired().values())}
    rows = bt.cell_table_by_u(old_char, new_char)
    assert len(bt.lost_chars(rows, new_char, split=True)[0]) == 4              # 没豁免：同列 4 个假 a、页净少 4＝硬拦
    assert bt.lost_chars(rows, new_char, split=True, exempt_us=ex) == ([], [])


def test_follow_u_punct_char_shifted_one_row():
    nc = {"pages": [{"page": 1, "columns": [{"cells": [{"a": "1:7:2a", "c": "爾", "u": 5}, {"a": "1:7:3a", "c": "雅", "u": 6}]}]}]}
    pj = {"punctuations": [{"mark": "《", "kind": "point", "pos": "before", "pre_char": "爾", "anchor": "1:7:3a", "u": 4}]}
    assert bt.follow_u_punct(pj, nc) == [(0, "1:7:3a", "1:7:2a", "爾")] and pj["punctuations"][0]["anchor"] == "1:7:2a"


def test_merge_canon_new_pack_chars_by_book_codepoints():
    """换包落地统一用字（GM3/GM4 12-22）：新增格／new_admit 的新包原字按本书码位表归一；人裁、现行字、表外字不动。"""
    from guji_manager.charnorm import CharNorm
    norm = CharNorm({"戶": "戸", "侶": "侣", "陰": "隂"})
    # 新增格（旧无）：新包 戶→戸
    old_c, new_c = _char({1: "甲"}), _char({1: "甲戶"})
    rows = bt.cell_table(old_c, _cord({1: "甲"}), new_c, _cord({1: "甲戶"}))
    bt.merge_chars(old_c, new_c, rows, norm=norm, backed_u={}, held_ruling={})
    assert "".join(x["c"] for x in new_c["pages"][0]["columns"][0]["cells"]) == "甲戸"
    # new_admit（旧 □）＋表外字不动
    old_c, new_c = _char({1: "□□"}), _char({1: "侶東"})
    rows = bt.cell_table(old_c, _cord({1: "□□"}), new_c, _cord({1: "侶東"}))
    rep = bt.merge_chars(old_c, new_c, rows, norm=norm, backed_u={}, held_ruling={})
    assert "".join(x["c"] for x in new_c["pages"][0]["columns"][0]["cells"]) == "侣東"
    assert rep["canon_new"]
    # 人裁保护格：人裁 戶 不被改
    old_c, new_c = _char({1: "戶"}), _char({1: "戶"})
    rows = bt.cell_table(old_c, _cord({1: "戶"}), new_c, _cord({1: "戶"}))
    bt.merge_chars(old_c, new_c, rows, protected={"1:1:1": "戶"}, norm=norm, backed_u={}, held_ruling={})
    assert new_c["pages"][0]["columns"][0]["cells"][0]["c"] == "戶"
    # 旧 戸、新包 戶、无人裁：仍是 戸（归一同字，不改）
    old_c, new_c = _char({1: "戸"}), _char({1: "戶"})
    rows = bt.cell_table(old_c, _cord({1: "戸"}), new_c, _cord({1: "戶"}))
    bt.merge_chars(old_c, new_c, rows, same=norm.same, norm=norm, backed_u={}, held_ruling={})
    assert new_c["pages"][0]["columns"][0]["cells"][0]["c"] == "戸"


def test_canon_new_then_entity_text_follows():
    """跨格专名「宜□」：新包给 戶、本书表 戶→戸，落字 戸；专名 text 经 refresh_entity_placeholders 跟成「宜戸」，不是「宜戶」（GM4 审核 12-22）。"""
    from guji_manager.charnorm import CharNorm
    norm = CharNorm({"戶": "戸"})
    old_c, new_c = _char({1: "宜□"}), _char({1: "宜戶"})
    rows = bt.cell_table(old_c, _cord({1: "宜□"}), new_c, _cord({1: "宜戶"}))
    bt.merge_chars(old_c, new_c, rows, norm=norm, backed_u={}, held_ruling={})
    ent = {"entities": [{"id": "e1", "text": "宜□", "anchor": {"start": "1:1:1", "end": "1:1:2"},
                         "target": {"targets": [{"part": "宜"}, {"part": "□"}]}}]}
    out = bt.refresh_entity_placeholders(ent, new_c)
    assert out == [("e1", "宜□", "宜戸")]
    assert ent["entities"][0]["text"] == "宜戸" and [t["part"] for t in ent["entities"][0]["target"]["targets"]] == ["宜", "戸"]


def _qtw_norm():
    from guji_manager.charnorm import CharNorm
    return CharNorm({"候": "𠋫", "迥": "𮞉", "迴": "𮞉", "戶": "戸", "侶": "侣", "鎮": "鎭", "鄕": "鄉", "賔": "賓", "嵗": "歲", "陰": "隂", "疏": "䟽", "冑": "胄"})


def _swap_cells(txt_new, protected=None, norm=None):
    old_c, new_c = _char({1: "□" * len(txt_new)}), _char({1: txt_new})
    rows = bt.cell_table(old_c, _cord({1: "□" * len(txt_new)}), new_c, _cord({1: txt_new}))
    bt.merge_chars(old_c, new_c, rows, protected=protected, norm=_qtw_norm() if norm is None else norm, backed_u={}, held_ruling={})
    return "".join(x["c"] for x in new_c["pages"][0]["columns"][0]["cells"])


def test_swap_canon_real_cv_qtw():
    """真 cv 配置（不打桩）：候 不变（暂不归一清单）；迥／迴→𮞉；戶→戸；侶→侣；人裁不动。"""
    pytest.importorskip("open_guji_cv.groups.registry")
    assert _swap_cells("候迥迴戶侶") == "候𮞉𮞉戸侣"
    assert _swap_cells("迥戶", protected={"1:1:1": "迥", "1:1:2": "戶"}) == "迥戶"


def test_swap_canon_yin_book_table_first():
    """书码位表优先于拆判字组豁免的 7 对（GM3 12-22，tools/dianjiao/canon_hold/书码位优先于拆判豁免.tsv）：换包落地照码位表归一；人裁不动。"""
    pytest.importorskip("open_guji_cv.groups.registry")
    for a, b in "鎮鎭 鄕鄉 賔賓 嵗歲 陰隂 疏䟽 冑胄".split():
        assert _swap_cells(a) == b, (a, b)
        assert _swap_cells(a, protected={"1:1:1": a}) == a, a


def test_swap_canon_without_cv_raises(monkeypatch):
    """读不到 cv：merge_chars 抛 CanonUnavailable，不吞、不写字。"""
    import builtins
    from guji_manager.codepoint_canon import CanonUnavailable
    real = builtins.__import__

    def fake(name, globals=None, locals=None, fromlist=(), level=0):
        if name.startswith("open_guji_cv") or (level == 1 and name == "_cv"):
            raise ImportError("no cv")
        return real(name, globals, locals, fromlist, level)
    monkeypatch.setattr(builtins, "__import__", fake)
    with pytest.raises(CanonUnavailable):
        _swap_cells("戶")


def test_swap_canon_book_without_mapping_untouched():
    """史記等码位表没有这些映射的书：canon 不触发，字原样（含 嵗、陰）。"""
    from guji_manager.charnorm import CharNorm
    assert _swap_cells("嵗陰候戶", norm=CharNorm({"別": "別"})) == "嵗陰候戶"
    assert _swap_cells("嵗陰", norm=CharNorm({})) == "嵗陰"


def test_merge_ai_hold_keeps_landed_ai_char_against_older_pack():
    """史記 42 u2874：AI 裁定「淨」已落，12-21 换包用比裁定更早的包（净）改回去。ai_hold 命中时现字保持；人裁仍最高；无裁定照旧采纳。"""
    old_c, new_c = _char({1: "清淨"}), _char({1: "清净"})
    rows = bt.cell_table(old_c, _cord({1: "清淨"}), new_c, _cord({1: "清净"}))
    rep = bt.merge_chars(old_c, new_c, rows, ai_hold={"1:1:2": "淨"}, backed_u={}, held_ruling={})
    assert new_c["pages"][0]["columns"][0]["cells"][1]["c"] == "淨" and rep["ai_hold"]
    old_c, new_c = _char({1: "清淨"}), _char({1: "清净"})
    bt.merge_chars(old_c, new_c, rows, keep_text=False, backed_u={}, held_ruling={})                  # 旧口径：没有裁定机器改字放行
    assert new_c["pages"][0]["columns"][0]["cells"][1]["c"] == "净"
    old_c, new_c = _char({1: "清淨"}), _char({1: "清净"})
    bt.merge_chars(old_c, new_c, rows, backed_u={}, held_ruling={})                                   # 12-22 起全书：无裁定的实字不改
    assert new_c["pages"][0]["columns"][0]["cells"][1]["c"] == "淨"
    old_c, new_c = _char({1: "清淨"}), _char({1: "清净"})
    bt.merge_chars(old_c, new_c, rows, protected={"1:1:2": "净"}, ai_hold={"1:1:2": "淨"}, backed_u={}, held_ruling={})   # 人裁（保护格）最高
    assert new_c["pages"][0]["columns"][0]["cells"][1]["c"] == "净"


def test_merge_keep_text_kangxi_rules():
    """康熙（keep_text，总管 12-22）：书文有字不改、除非有生效逐格裁定且包字＝裁定字；书文 □ 无裁定留 □、有裁定落裁定字；
    人裁保护格照旧；待审格同样；规整改字（間→閒）、包字不同都保书文。"""
    def run(old, new, **kw):
        old_c, new_c = _char({1: old}), _char({1: new})
        rows = bt.cell_table(old_c, _cord({1: old}), new_c, _cord({1: new}))
        kw.setdefault("backed_u", {})
        kw.setdefault("held_ruling", {}); rep = bt.merge_chars(old_c, new_c, rows, keep_text=True, strict_blank=kw.pop("strict_blank", True), **kw)
        return [c["c"] for c in new_c["pages"][0]["columns"][0]["cells"]], rep
    assert run("清間", "清閒")[0] == ["清", "間"]                                          # 规整改字：保书文
    out, rep = run("清間", "清閒")
    assert rep["keep_text"]
    assert run("清間", "清閒", ai_hold={"1:1:2": "閒"})[0] == ["清", "閒"]                 # 有生效裁定、包字＝裁定：落
    assert run("清間", "清閒", ai_hold={"1:1:2": "閑"})[0] == ["清", "間"]                 # 包字≠裁定：保书文
    assert run("清□", "清下")[0] == ["清", "□"]                                            # 书文 □、无裁定：留 □
    assert run("清□", "清下", ai_hold={"1:1:2": "上"})[0] == ["清", "上"]                  # 书文 □、有裁定：落裁定字
    assert run("清□", "清□", ai_hold={"1:1:2": "上"})[0] == ["清", "上"]                   # 包字 □ 也落（人裁／确认在先）
    assert run("清戸", "清尸", pending={"1:1:2"})[0] == ["清", "戸"]                        # 04:122:6:14b：待审候选「尸」不落
    assert run("清□", "清尸", pending={"1:1:2"})[0] == ["清", "□"]                         # 待审、书文 □：留 □
    assert run("清戸", "清户", protected={"1:1:2": "戸"})[0] == ["清", "戸"]               # 人裁保护格：人裁赢
    old_c, new_c = _char({1: "清間"}), _char({1: "清閒"})
    rows = bt.cell_table(old_c, _cord({1: "清間"}), new_c, _cord({1: "清閒"}))
    bt.merge_chars(old_c, new_c, rows, keep_text=False, backed_u={}, held_ruling={})                                  # 旧口径才放行机器改字
    assert new_c["pages"][0]["columns"][0]["cells"][1]["c"] == "閒"
    # 非康熙（strict_blank=False）：实字照样不改；书文 □ 的填法不变（包字照落）
    out, _r = run("清間", "清閒", strict_blank=False)
    assert out == ["清", "間"]
    assert run("清□", "清下", strict_blank=False)[0] == ["清", "下"]


def test_merge_chars_signature_keep_text_default_true():
    import inspect
    pr = inspect.signature(bt.merge_chars).parameters
    assert pr["keep_text"].default is True and pr["strict_blank"].default is False


def test_merge_block_new_keeps_current_for_retracted_ai_char():
    """GM2 12-22：已撤放行的旧字（或暂不落批次的 AI 字）不许从新包写回；人裁保护格照收；不在名单的字照旧采纳。"""
    def cells(c):
        return c["pages"][0]["columns"][0]["cells"]
    old_c, new_c = _char({1: "清淨"}), _char({1: "清净"})
    for cl in cells(new_c):
        cl["u"] = 5 if cl["a"].endswith("2") else 4
    rows = bt.cell_table(old_c, _cord({1: "清淨"}), new_c, _cord({1: "清净"}))
    rep = _legacy_merge(old_c, new_c, rows, block_new={5: frozenset({"净"})})
    assert cells(new_c)[1]["c"] == "淨" and rep["ai_held"]
    old_c, new_c = _char({1: "清淨"}), _char({1: "清净"})
    for cl in cells(new_c):
        cl["u"] = 5 if cl["a"].endswith("2") else 4
    _legacy_merge(old_c, new_c, rows, protected={"1:1:2": "净"}, block_new={5: frozenset({"净"})})
    assert cells(new_c)[1]["c"] == "净"
    old_c, new_c = _char({1: "清淨"}), _char({1: "清净"})
    _legacy_merge(old_c, new_c, rows, block_new={9: frozenset({"净"})})
    assert cells(new_c)[1]["c"] == "净"


def test_ai_hold_retracted_file():
    from guji_manager.ai_hold import retracted
    r = retracted("995ejelvk0", "63")
    assert 14633 in r and "已" in r[14633]
    assert 22271 not in retracted("995ejelvk0", "091")   # 3 格改正的不在撤放行名单
    assert retracted("99k3i35yww", "063") == {}


def test_load_ai_hold_latest_ai_and_skips_human_covered():
    class FakeDC:
        def rows_page(self, ws, since_seq=0, level=None, book=None, limit=0):
            rows = {"ai": [{"kind": "confirm", "unit": "cell", "u": 7, "value": "甲", "ts": "1"},
                           {"kind": "confirm", "unit": "cell", "u": 7, "value": "乙", "ts": "2"},
                           {"kind": "confirm", "unit": "cell", "u": 8, "value": "丙", "ts": "1"}],
                    "human": [{"kind": "confirm", "unit": "cell", "u": 8, "value": "丁", "ts": "3"}], "reader": []}[level]
            return rows, 0, False
    old_c = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": "x", "u": 7}, {"a": "1:1:2", "c": "y", "u": 8}]}]}]}
    assert bt.load_ai_hold("ws", "42", old_c, client=FakeDC()) == {"1:1:1": "乙", "1:1:2": "丁"}   # 人裁也进 hold（级别最高，用来护已落字）
    class Boom:
        def rows_page(self, *a, **k): raise OSError("x")
    assert bt.load_ai_hold("ws", "42", old_c, client=Boom()) is None


def test_load_ai_hold_reader_beats_ai_but_not_human():
    """B 项（12-22）：读者票（确认与否）级别高于 AI、低于人裁；册段 03／003 都读，按 u 认。"""
    class FakeDC:
        def rows_page(self, ws, since_seq=0, level=None, book=None, limit=0):
            if book == "042":
                return [], 0, False
            rows = {"ai": [{"kind": "confirm", "unit": "cell", "u": 7, "value": "乙", "ts": "9"},
                           {"kind": "confirm", "unit": "cell", "u": 9, "value": "戊", "ts": "1"}],
                    "reader": [{"kind": "confirm", "unit": "cell", "u": 7, "value": "甲", "ts": "1", "confirmed": True},
                               {"kind": "confirm", "unit": "cell", "u": 8, "value": "丙", "ts": "1", "confirmed": False},
                               {"kind": "seg_defect", "unit": "cell", "u": 9, "value": "", "ts": "5"}],
                    "human": [{"kind": "confirm", "unit": "cell", "u": 8, "value": "丁", "ts": "3"}]}[level]
            return rows, 0, False
    old_c = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [
        {"a": "1:1:1", "c": "x", "u": 7}, {"a": "1:1:2", "c": "y", "u": 8}, {"a": "1:1:3", "c": "z", "u": 9}]}]}]}
    assert bt.load_ai_hold("ws", "42", old_c, client=FakeDC()) == {"1:1:1": "甲", "1:1:2": "丁", "1:1:3": "戊"}


def test_load_ai_hold_reports_rows_without_u():
    class FakeDC:
        def rows_page(self, ws, since_seq=0, level=None, book=None, limit=0):
            if level == "human" and book == "03":
                return [{"kind": "confirm", "unit": "cell", "u": None, "value": "歳", "cell_key": "03:25:5:22a"},
                        {"kind": "confirm", "unit": "cell", "u": 7, "value": "甲", "cell_key": "03:1:1:1"}], 0, False
            return [], 0, False
    old_c = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": "x", "u": 7}]}]}]}
    rep: dict = {}
    assert bt.load_ai_hold("ws", "03", old_c, client=FakeDC(), report=rep) == {"1:1:1": "甲"}
    assert rep["no_u"] == [("human", "03:25:5:22a", "歳")]


def test_load_ai_hold_source_tiers_model_human_is_ai_level():
    """来源三档（12-22）：模型写成 human 的批次按 AI 级；用户本人的 figure（非字）裁定盖过模型的字，保 □（史記 04 u1862/u1870）；
    读者票不被模型写的 human 盖过；来源不明（local-dev）仍按人裁。"""
    class FakeDC:
        def rows_page(self, ws, since_seq=0, level=None, book=None, limit=0):
            if book != "04":
                return [], 0, False
            rows = {"human": [
                {"kind": "figure", "unit": "cell", "u": 1862, "value": "", "submitted_by": "Sheldon", "batch": "H-v01-sj-1116", "ts": "1"},
                {"kind": "confirm", "unit": "cell", "u": 1862, "value": "垣", "submitted_by": "model", "batch": "r74-v01", "ts": "2"},
                {"kind": "confirm", "unit": "cell", "u": 7, "value": "乙", "submitted_by": "anon:SJ-wiki-1130", "batch": "SJ-wiki", "ts": "9"},
                {"kind": "confirm", "unit": "cell", "u": 8, "value": "丙", "submitted_by": "local-dev@127.0.0.1", "batch": "vol03-all-decide", "ts": "1"}],
                "reader": [{"kind": "confirm", "unit": "cell", "u": 7, "value": "甲", "submitted_by": "member:X", "batch": "web-ballot", "ts": "1"}],
                "ai": []}[level]
            return rows, 0, False
    old_c = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [
        {"a": "1:1:1", "c": "□", "u": 1862}, {"a": "1:1:2", "c": "x", "u": 7}, {"a": "1:1:3", "c": "y", "u": 8}]}]}]}
    assert bt.load_ai_hold("ws", "04", old_c, client=FakeDC()) == {"1:1:2": "甲", "1:1:3": "丙"}


def test_kangxi_03_protected_cases_from_kx():
    """KX 康熙 03 保护清单：读者票會＋AI 钉㑹（书文會，包㑹）保會；读者票𧋍包蜥保𧋍；用户裁 figure、书文有字（盟，包亞）保书文；
    书文 □ 的 figure 保 □；人裁歳（book 写成书 ID）包歳落歳。"""
    class FakeDC:
        def rows_page(self, ws, since_seq=0, level=None, book=None, limit=0):
            R = {"reader": [{"kind": "confirm", "unit": "cell", "u": 1, "value": "會", "submitted_by": "member:X", "ts": "1"},
                            {"kind": "confirm", "unit": "cell", "u": 3, "value": "𧋍", "submitted_by": "member:X", "ts": "1"}],
                 "ai": [{"kind": "confirm", "unit": "cell", "u": 1, "value": "㑹", "submitted_by": "claude", "ts": "9"}],
                 "human": [{"kind": "figure", "unit": "cell", "u": 2, "value": "", "submitted_by": "Sheldon", "ts": "5"},
                           {"kind": "figure", "unit": "cell", "u": 5, "value": "", "submitted_by": "Sheldon", "ts": "5"},
                           {"kind": "confirm", "unit": "cell", "u": 4, "value": "歳", "submitted_by": "user", "ts": "5", "cell_key": "03:1:1:4"}]}
            return (R[level] if book == "03" else []), 0, False
    old_c = _char({1: "會盟𧋍歲□"})
    new_c = _char({1: "㑹亞蜥歳下"})
    for i, cl in enumerate(old_c["pages"][0]["columns"][0]["cells"], 1):
        cl["u"] = i
    for i, cl in enumerate(new_c["pages"][0]["columns"][0]["cells"], 1):
        cl["u"] = i
    hold = bt.load_ai_hold("ws", "03", old_c, client=FakeDC())
    rows = bt.cell_table(old_c, _cord({1: "會盟𧋍歲□"}), new_c, _cord({1: "㑹亞蜥歳下"}))
    bt.merge_chars(old_c, new_c, rows, ai_hold=hold, strict_blank=True, backed_u={}, held_ruling={})
    assert [c["c"] for c in new_c["pages"][0]["columns"][0]["cells"]] == ["會", "盟", "𧋍", "歳", "□"]


def test_merge_ai_evidence_whitelist_source_vision_only():
    """总管 12-22：level=ai 只有 source=vision 才算换字依据；source=llm 文意放行（批 R-988mhdsvsz-3a-0304-1221）、缺失来源一律不算。
    康熙 04 的 138:8:22b、112:3:23a、115:1:15b 等格是文意放行认错字，必须保书文（112:2:23a 原也在此列，KX 12-22 看图终判「文」，见下一条测试）。"""
    names = {1: "112:2:23a", 2: "138:8:22b", 3: "112:3:23a", 4: "115:1:15b", 5: "9:1:1"}

    class FakeDC:
        def rows_page(self, ws, since_seq=0, level=None, book=None, limit=0):
            if level == "ai" and book == "04":
                rows = [dict(kind="confirm", unit="cell", u=i, value="X", batch="R-988mhdsvsz-3a-0304-1221", source="llm",
                             submitted_by="AI文意多数放行", ts="1", id=f"l{i}") for i in (1, 2, 3, 4)]
                rows.append(dict(kind="confirm", unit="cell", u=5, value="閒", batch="kx-men-xian-1222", source="vision", ts="1", id="v5"))
                rows.append(dict(kind="confirm", unit="cell", u=6, value="Y", batch="b", ts="1", id="n6"))      # 缺 source：不算
                return rows, 0, False
            return [], 0, False
    old_c = _char({1: "間間間間間間"})
    for i, cl in enumerate(old_c["pages"][0]["columns"][0]["cells"], 1):
        cl["u"] = i
    rep: dict = {}
    hold = bt.load_ai_hold("ws", "04", old_c, client=FakeDC(), report=rep)
    cells = [a for a, _x in bt._chars(old_c)]
    assert rep["auto"] == {cells[i] for i in (0, 1, 2, 3, 5)}          # 四格文意放行＋缺来源：不算依据
    assert cells[4] not in rep["auto"] and hold[cells[4]] == "閒"        # source=vision：算


def test_swap_change_gate_adds_counted_separately():
    old_c = _char({1: "清"}); new_c = _char({1: "清"})
    rows = [dict(old="", new=f"1:2:{i}", oc="", nc="字", kind="新增", iou=0.0, note="") for i in range(1, 700)]
    g = bt.swap_change_gate(rows, old_c, new_c, None, True)
    assert g["stats"]["total"] == 0 and g["stats"]["added"] == 699
    assert any(t.startswith("[新增格]") for t in g["stops"]) and not any("总改动" in t for t in g["stops"])


def test_load_ai_hold_wrong_book_human_beats_reader():
    """康熙 03:25:5:22a：读者票「歲」、用户人裁「歳」（人裁的 book 误写成书 ID）：按键首段认册，人裁赢；别册的错 book 行不收。"""
    class FakeDC:
        def rows_page(self, ws, since_seq=0, level=None, book=None, limit=0):
            if level == "reader" and book == "003":
                return [{"kind": "confirm", "unit": "cell", "u": 5238, "value": "歲", "ts": "1", "confirmed": True, "cell_key": "003:25:5:22a"}], 0, False
            if level == "human" and book == "ws":
                return [{"kind": "confirm", "unit": "cell", "u": 5238, "value": "歳", "ts": "2", "cell_key": "03:25:5:22a", "book": "ws"},
                        {"kind": "confirm", "unit": "cell", "u": 5239, "value": "乗", "ts": "2", "cell_key": "04:1:1:1", "book": "ws"}], 0, False
            return [], 0, False
    old_c = {"pages": [{"page": 25, "columns": [{"col": 5, "cells": [{"a": "25:5:22a", "c": "歲", "u": 5238}, {"a": "25:5:23", "c": "x", "u": 5239}]}]}]}
    assert bt.load_ai_hold("ws", "03", old_c, client=FakeDC()) == {"25:5:22a": "歳"}


def _mini_repo(tmp_path, monkeypatch):
    import subprocess
    repo = tmp_path / "bt"
    vdir = repo / "Book" / "default"
    vdir.mkdir(parents=True)
    (repo / "scripts").mkdir()
    (repo / "scripts" / "original_version.py").write_text(
        "import json\ndef dump_json(p, d):\n    open(p, 'w', encoding='utf-8').write(json.dumps(d, ensure_ascii=False))\n", encoding="utf-8")
    for t, x in (("char", _char({1: "清淨"})), ("cord", _cord({1: "清淨"})), ("punct", {"punctuations": []}), ("entity", {"entities": []})):
        (vdir / f"001.{t}.json").write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
    g = ["git", "-C", str(repo), "-c", "user.email=a@b", "-c", "user.name=t"]
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-qm", "x"], check=True)
    (vdir / "001.char.json").write_text(json.dumps(_char({1: "清净"}), ensure_ascii=False), encoding="utf-8")
    (vdir / "001.cord.json").write_text(json.dumps(_cord({1: "清净"}), ensure_ascii=False), encoding="utf-8")

    class _RA:
        def load_cells(self, p):
            return p
    from guji_manager.closeout import remap_lib
    monkeypatch.setattr(remap_lib, "load_ra", lambda repo: _RA())
    monkeypatch.setattr(remap_lib, "run", lambda ra, ch, nc, p, e, cells: {"punct": p, "entity": e, "report": [], "moved": 0, "left": 0})
    return repo, vdir


def test_swap_stops_when_ai_rulings_unreadable(tmp_path, monkeypatch):
    """AI 级裁定读不到：该册不换（problems 拦下、文本不写）；写了理由才强行换并留痕。"""
    repo, vdir = _mini_repo(tmp_path, monkeypatch)
    monkeypatch.setattr(bt, "load_ai_hold", lambda *a, **k: None)
    _waive.revoke(monkeypatch, "swap_no_ai_hold_reason")
    r = bt.remap_in_repo(repo, vdir, "001", out_dir=tmp_path / "o", human={}, ws_id="ws")
    assert not r["ok"] and any("AI 级定字裁定读不到" in p for p in r["problems"])
    _waive.grant(monkeypatch, "swap_no_ai_hold_reason", "中心库维护，已核无 AI 裁定")
    r = bt.remap_in_repo(repo, vdir, "001", out_dir=tmp_path / "o", human={}, ws_id="ws")
    assert r["ok"] and any("按理由强行换包" in n for n in r["notes"])


def test_lost_chars_blocks_when_reference_text_aligns_with_deleted_char():
    """v0.8.78：被删旧格的字正是新包相邻格的整理本对位字、而那格读成了别的字：零星也硬拦（CV2 A 类：后汉书列首「一」）。"""
    def nc(ref):
        return {"pages": [{"columns": [{"cells": [
            {"a": "5:1:1", "c": "各", "ref": {"c": "各"}}, {"a": "5:1:2", "c": "等", "ref": {"c": ref}},
            {"a": "5:1:3", "c": "三", "ref": {"c": "三"}}]}]}]}
    rows = [{"old": "5:1:2", "new": None, "kind": "删", "oc": "一", "nc": None}]
    hard, soft = bt.lost_chars(rows, nc("一"), split=True)
    assert hard == ["5:1:2「一」"] and not soft
    # 整理本在这一位不是「一」（表格线噪点、旧列重切）：不误拦，仍是零星放行
    hard2, soft2 = bt.lost_chars(rows, nc("等"), split=True)
    assert soft2 == ["5:1:2「一」"] and not hard2
    # 导出里没有整理本字：旧口径不变
    nc3 = {"pages": [{"columns": [{"cells": [{"a": "5:1:1", "c": "各"}, {"a": "5:1:2", "c": "等"}]}]}]}
    hard3, soft3 = bt.lost_chars(rows, nc3, split=True)
    assert soft3 == ["5:1:2「一」"] and not hard3


def test_pack_ref_chars_unreadable_is_empty(tmp_path):
    assert bt.pack_ref_chars(tmp_path / "export", tmp_path, "b") == {}


def test_lost_chars_blocks_column_hole_but_not_tail_or_half():
    """v0.8.79：旧包整格被删、新包这一列在这个行号没有格而后面还有格＝整理本有字没切出格（列首「一」被削、列中缺格）：零星也硬拦；
    列尾缺格（后面没有格）判不出整理本在不在，也拦（权宜，等 align_ref 的每列整理本字数）；夹注半格不算。"""
    nc = {"pages": [{"columns": [{"cells": [{"a": "187:1:2", "c": "術"}, {"a": "187:1:3", "c": "以"}]},
                                 {"cells": [{"a": "187:2:1", "c": "天"}, {"a": "187:2:3", "c": "地"}]}]}]}
    def rows(old):
        return [{"old": old, "new": None, "kind": "删", "oc": "一", "nc": None}]
    assert bt.lost_chars(rows("187:1:1"), nc, split=True)[0] == ["187:1:1「一」"]       # 列首缺格
    assert bt.lost_chars(rows("187:2:2"), nc, split=True)[0] == ["187:2:2「一」"]       # 列中缺格
    assert bt.lost_chars(rows("187:2:4"), nc, split=True)[0] == ["187:2:4「一」"]       # 列尾缺格：判不出整理本在不在，也拦（权宜）
    assert bt.lost_chars(rows("187:1:1a"), nc, split=True)[0] == []                    # 夹注半格不算


def test_emptied_columns_flags_whole_column_gone():
    old = {"pages": [{"page": 3, "columns": [{"col": 1, "cells": [{"a": f"3:1:{i}", "c": c} for i, c in enumerate("天地玄黃宇宙洪荒", 1)]},
                                              {"col": 2, "cells": [{"a": f"3:2:{i}", "c": c} for i, c in enumerate("日月盈昃辰宿列張", 1)]}]}]}
    new = {"pages": [{"page": 3, "columns": [{"col": 1, "cells": [{"a": f"3:1:{i}", "c": c} for i, c in enumerate("天地玄黃宇宙洪荒", 1)]}]}]}
    assert bt.emptied_columns(old, new)


def test_lost_chars_col_ref_len_narrows_only_when_count_and_text_match():
    """CV4 col_ref_len 收窄：n 为整数、新包该列格数≥n、且每格读字＝整理本字才放行；格数够但有格读成别的字（真丢一字、别处多切一格）仍拦；null／没键仍拦。"""
    def nc(texts):
        return {"pages": [{"columns": [{"cells": [{"a": f"9:1:{i}", "c": c} for i, c in texts]}]}]}
    rows = [{"old": "9:1:1", "new": None, "kind": "删", "oc": "一", "nc": None}]
    new = nc([(2, "術"), (3, "以")])           # 列首缺格（第 1 格没了）
    ref = {"9:1:2": "術", "9:1:3": "以"}
    assert bt.lost_chars(rows, new, split=True, ref_chars=ref)[0] == ["9:1:1「一」"]                                     # 没字段：拦
    ok = {"9:1": {"n": 2}}
    assert bt.lost_chars(rows, new, split=True, ref_chars=ref, col_ref_len=ok) == ([], ["9:1:1「一」"])               # 够数且字对得上：放行（降到零星）
    assert bt.lost_chars(rows, new, split=True, ref_chars=ref, col_ref_len={"9:1": {"n": None}})[0] == ["9:1:1「一」"]   # null：拦
    assert bt.lost_chars(rows, new, split=True, ref_chars=ref, col_ref_len={"9:1": {"n": 3}})[0] == ["9:1:1「一」"]      # 格数＜n：拦
    bad = nc([(2, "術"), (3, "術")])           # 格数够 n，但第 3 格读成了别的字（复制邻字）：仍拦
    assert bt.lost_chars(rows, bad, split=True, ref_chars=ref, col_ref_len=ok)[0] == ["9:1:1「一」"]


def test_lost_chars_col_ref_len_col_empty_never_releases():
    """CV4 12-22：整列一格都没有的列也写 col_ref_len（src="col_empty"，整理本空列 n=null）。col_empty、n≤0、新格数 0 都不得用来收窄放行
    （空列上「每格都对得上字」是空条件恒真）：n>0、n=null、n=0 三种 col_empty 都仍拦；整列 0 格另由 emptied_columns 拦。"""
    def nc(texts):
        return {"pages": [{"columns": [{"cells": [{"a": f"9:1:{i}", "c": c} for i, c in texts]}]}]}
    rows = [{"old": "9:1:1", "new": None, "kind": "删", "oc": "一", "nc": None}]
    new = nc([(2, "術"), (3, "以")])
    ref = {"9:1:2": "術", "9:1:3": "以"}
    assert bt.lost_chars(rows, new, split=True, ref_chars=ref, col_ref_len={"9:1": {"n": 2}}) == ([], ["9:1:1「一」"])       # 对照：普通键仍放行
    for e in ({"n": 2, "src": "col_empty"}, {"n": None, "src": "col_empty"}, {"n": 0, "src": "col_empty"}, {"n": 0}):
        assert bt.lost_chars(rows, new, split=True, ref_chars=ref, col_ref_len={"9:1": e})[0] == ["9:1:1「一」"], e


def test_lost_chars_col_ref_len_does_not_release_a_class_columns():
    """后汉书 01:168:7「各一等」→「各等等」：现包 n＝格数（35、21），只看格数会放行真丢字；带 col_ref_len 后仍须硬拦（固定用例，总管 12-22）。"""
    new = {"pages": [{"columns": [{"cells": [{"a": "168:7:1", "c": "各"}, {"a": "168:7:3", "c": "等"}, {"a": "168:7:4", "c": "等"}]}]}]}
    ref = {"168:7:1": "各", "168:7:3": "一", "168:7:4": "等"}      # 整理本「各一等」，第 3 格读成了「等」
    rows = [{"old": "168:7:2", "new": None, "kind": "删", "oc": "一", "nc": None},
            {"old": None, "new": "168:7:4", "kind": "新增", "oc": None, "nc": "等"}]
    crl = {"168:7": {"n": 3}}                                         # n＝新包格数，只看格数会放
    assert bt.lost_chars(rows, new, split=True, ref_chars=ref, col_ref_len=crl)[0] == ["168:7:2「一」"]
    assert bt.lost_chars(rows, new, split=True, ref_chars={}, col_ref_len=crl)[0] == ["168:7:2「一」"]   # 没整理本字可比：不放


def _gate_chars(pairs, page=1):
    return {"pages": [{"page": page, "columns": [{"col": 1, "cells": [{"a": f"{page}:1:{i}", "c": c} for i, c in enumerate(pairs, 1)]}]}]}


def test_swap_change_gate_review_stop_pair_and_single_stroke():
    old_s = "".join(chr(0x4e00 + i) for i in range(60))
    new_s = "".join(chr(0x5e00 + i) for i in range(60))
    old, new = _gate_chars(old_s), _gate_chars(new_s)
    rows = [{"old": f"1:1:{i}", "new": f"1:1:{i}", "kind": "同格"} for i in range(1, 61)]
    g = bt.swap_change_gate(rows, old, new, None, True)
    assert g["stats"]["changed"] == 60 and g["stops"] and not g["problems"][:0]
    g2 = bt.swap_change_gate(rows[:12], old, new, None, True)                 # 12 格字变：人看，不停
    assert g2["stats"]["changed"] == 12 and g2["problems"] and not g2["stops"]
    g3 = bt.swap_change_gate(rows[:12], old, new, None, False)                # 未出版：只记量
    assert g3["stats"]["changed"] == 12 and not g3["problems"] and not g3["stops"]
    prot = {f"1:1:{i}" for i in range(1, 13)}
    g4 = bt.swap_change_gate(rows[:12], old, new, prot, True)                 # 人裁格不算字变
    assert g4["stats"]["changed"] == 0
    # 同一字对占 30% 以上（字变字≥10）
    old2 = _gate_chars("愼" * 4 + "".join(chr(0x4e00 + i) for i in range(8)))
    new2 = _gate_chars("慎" * 4 + "".join(chr(0x5e00 + i) for i in range(8)))
    rows2 = [{"old": f"1:1:{i}", "new": f"1:1:{i}", "kind": "同格"} for i in range(1, 13)]
    assert any("码位归一" in t for t in bt.swap_change_gate(rows2, old2, new2, None, True)["problems"])
    # 删单画字≥3 要人看；新包没有这一页（表格页整页删）不计
    dels = [{"old": f"1:2:{i}", "new": None, "kind": "删", "oc": "一", "nc": None} for i in (1, 2, 3)]
    assert any("删单画字" in t for t in bt.swap_change_gate(dels, old, new, None, True)["problems"])
    page9 = [{"old": f"9:1:{i}", "new": None, "kind": "删", "oc": "一", "nc": None} for i in (1, 2, 3)]
    assert not bt.swap_change_gate(page9, old, new, None, True)["problems"]
    # 人裁格被改>0 即拦
    assert any("人裁" in t for t in bt.swap_change_gate([], old, new, None, True, human_touched=1)["human"])


def test_write_swap_record(tmp_path):
    f = bt.write_swap_record(tmp_path, "tid", "01", "abc123", {"changed": 1, "deleted": 2, "human_touched": 0, "single_stroke_deleted": 0,
                                                              "published": True, "added": 3, "total": 6, "blank_to_char": 0})
    rec = json.loads(open(f, encoding="utf-8").read().splitlines()[-1])
    assert rec["schema"] == "booktext.swap_diff/1" and rec["commit"] == "abc123" and rec["changed"] == 1 and rec["published"] is True
    assert bt.write_swap_record(None, "t", "01", "x", {}) is None


def test_swap_change_gate_human_and_pair_apply_to_unpublished_and_review_list():
    old = _gate_chars("愼" * 4 + "".join(chr(0x4e00 + i) for i in range(8)))
    new = _gate_chars("慎" * 4 + "".join(chr(0x5e00 + i) for i in range(8)))
    rows = [{"old": f"1:1:{i}", "new": f"1:1:{i}", "kind": "同格"} for i in range(1, 13)]
    g = bt.swap_change_gate(rows, old, new, None, False, human_touched=2, human_cells=["1:1:3", "1:1:4"])
    assert g["human"] and "1:1:3" in g["human"][0]                      # 人裁格被改：未出版册也拦（单独放行口）
    assert any("码位归一" in t for t in g["problems"])                  # 码位归一报警：未出版册也报
    assert g["notes"] and not g["stops"]                                # 未出版册字变字≥10：只列清单


def test_orphan_cells_lists_all_16_hs12_real_char_deletes():
    """汉书 12 干跑：书文有字的删格共 16 格（含单画字「一」、邻格有同字的），一格不删，全进孤儿格清单；□ 格不进。"""
    cells = [('12:5:19b', '一'), ('12:5:20b', '隂'), ('12:5:21b', '氣'), ('12:7:10b', '夷'), ('20:8:3', '一'), ('20:8:5', '一'), ('20:8:7', '之'), ('20:8:8', '一'), ('22:8:11', '一'), ('22:8:21', '一'), ('2:4:20', '一'), ('30:8:19b', '四'), ('36:8:1b', '百'), ('4:6:6b', '一'), ('4:7:21a', '一'), ('4:8:8', '三')]
    rows = [dict(old=a, new="", oc=c, nc="", kind="删", u=i) for i, (a, c) in enumerate(cells)]
    rows += [dict(old="12:5:16b", new="", oc="□", nc="", kind="删", u=999)]
    got = bt.orphan_cells(rows)
    assert len(got) == 16 and all(f"{a}「{c}」" in got for a, c in cells) and not any("□" in g for g in got)


def test_later_human_char_beats_earlier_figure_ruling():
    """殿本 20:76 四格：11-18 ZM 批判 figure，11-19 人裁批写了字——同级取最新 ts，字裁定盖过较早的 figure，不被「figure 保书文」挡住；
    反过来较晚的 figure 仍盖过较早的字。"""
    class FakeDC:
        def __init__(self, fig_ts, char_ts):
            self.fig_ts, self.char_ts = fig_ts, char_ts

        def rows_page(self, ws, since_seq=0, level=None, book=None, limit=0):
            if level == "human" and book == "20":
                return [dict(kind="figure", unit="cell", u=1, value=None, batch="H-fig", ts=self.fig_ts, id="f1"),
                        dict(kind="confirm", unit="cell", u=1, value="𧬘", batch="H-web-vol20-020-r12-2026-11-19", ts=self.char_ts, id="c1")], 0, False
            return [], 0, False
    old_c = _char({1: "□"})
    old_c["pages"][0]["columns"][0]["cells"][0]["u"] = 1
    cell = next(a for a, _x in bt._chars(old_c))
    assert bt.load_ai_hold("ws", "20", old_c, client=FakeDC("2026-11-18", "2026-11-19")).get(cell) == "𧬘"
    assert cell not in bt.load_ai_hold("ws", "20", old_c, client=FakeDC("2026-11-20", "2026-11-19"))


def test_swap_change_gate_backed_changes_listed_apart_and_unbacked_zero_stops():
    """总管 12-22（康熙 04）：有依据（人裁／读者票／vision）的字变字单列、不进 ≥50 停换线；无依据应为 0，康熙 1 格就停。"""
    n = 100
    old_c = _char({1: "間" * n}); new_c = _char({1: "閒" * n})
    rows = bt.cell_table(old_c, _cord({1: "間" * n}), new_c, _cord({1: "閒" * n}))
    olds = [r["old"] for r in rows if r.get("old")]
    g = bt.swap_change_gate(rows, old_c, new_c, None, True, backed={a: "閒" for a in olds}, zero_unbacked=True)
    assert g["stats"]["backed_changed"] == 100 and g["stats"]["changed"] == 0 and not g["stops"] and g["need_signoff"]
    assert all(x[-1] == "有依据" for x in g["listing"])
    g2 = bt.swap_change_gate(rows, old_c, new_c, None, True, backed={a: "閒" for a in olds[:99]}, zero_unbacked=True)
    assert g2["stats"]["changed"] == 1 and any("无依据" in t for t in g2["stops"])
    g3 = bt.swap_change_gate(rows, old_c, new_c, None, True)
    assert g3["stats"]["changed"] == 100 and any("≥50" in t for t in g3["stops"])


def test_kangxi_04_112_2_23a_final_wen_by_vision_lands_over_book_text_zhang():
    """KX 12-22 终判：04:112:2:23a 在八角书名框里是「說文」的「文」，上午判「丈」是被框线带偏；撤回「丈」，「文」在批 kx-wen-1222（source=vision）。
    书文现为「丈」，换包应改成「文」；同册文意放行（source=llm）的别的格仍不算依据。"""
    class FakeDC:
        def rows_page(self, ws, since_seq=0, level=None, book=None, limit=0):
            if level == "ai" and book == "04":
                return [dict(kind="confirm", unit="cell", u=1, value="文", batch="kx-wen-1222", source="vision", ts="2", id="w1"),
                        dict(kind="confirm", unit="cell", u=2, value="X", batch="R-988mhdsvsz-3a-0304-1221", source="llm", ts="2", id="l2")], 0, False
            return [], 0, False
    old_c = _char({1: "丈丈"})
    for i, cl in enumerate(old_c["pages"][0]["columns"][0]["cells"], 1):
        cl["u"] = i
    rep: dict = {}
    hold = bt.load_ai_hold("ws", "04", old_c, client=FakeDC(), report=rep)
    cells = [a for a, _x in bt._chars(old_c)]
    assert hold[cells[0]] == "文" and cells[0] not in rep["auto"]       # 有依据：算
    assert cells[1] in rep["auto"]                                       # 文意放行：不算


def test_ai_confirm_keyed_by_new_pack_address_still_counts():
    """裁定行的格键常是新包号（KX 按新包页写的 51:5:16a），u 才是真源；格键与旧格号对不上不得让裁定失效（-c e49fd893 误加的校验已撤）。"""
    class FakeDC:
        def rows_page(self, ws, since_seq=0, level=None, book=None, limit=0):
            if level == "ai" and book == "03":
                return [dict(kind="confirm", unit="cell", u=2, value="三", batch="kx-A2", source="vision",
                             cell_key="03:1:1:1", ts="1", id="x")], 0, False
            return [], 0, False
    old_c = _char({1: "□□"})
    for i, cl in enumerate(old_c["pages"][0]["columns"][0]["cells"], 1):
        cl["u"] = i
    rep: dict = {}
    hold = bt.load_ai_hold("ws", "03", old_c, client=FakeDC(), report=rep)
    cells = [a for a, _x in bt._chars(old_c)]
    assert hold[cells[1]] == "三" and cells[1] not in rep["auto"]


def test_delete_allow_parses_cell_and_reason(monkeypatch):
    _waive.grant(monkeypatch, "swap_delete_ok", "18:8:23a=KX 看图确认;bad=;x")
    assert bt.delete_allow() == {"18:8:23a": "KX 看图确认"}
    assert bt._drop_allowed(["18:8:23a「丁」", "1:1:1「人」"], bt.delete_allow()) == ["1:1:1「人」"]


def test_keep_list_parse_and_levels(tmp_path, monkeypatch):
    old_c = _char({1: "之正"})
    for i, cl in enumerate(old_c["pages"][0]["columns"][0]["cells"], 1):
        cl["u"] = 100 + i
    f = tmp_path / "keep.tsv"
    f.write_text("u\t新格键\t理由\n# c\n102\t1:1:2\t夹注半格仅 AI\nx\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_SWAP_KEEP_LIST", str(f))
    cells = [a for a, _x in bt._chars(old_c)]
    kl, us = bt.load_keep_list(old_c)
    assert kl == {cells[1]: "夹注半格仅 AI"} and us == {102}


def test_keep_list_keep_human_column(tmp_path, monkeypatch):
    old_c = _char({1: "之正"})
    for i, cl in enumerate(old_c["pages"][0]["columns"][0]["cells"], 1):
        cl["u"] = 100 + i
    f = tmp_path / "keep.tsv"
    f.write_text("u\t新格键\t理由\tkeep_human\n101\t\t甲\n102\t\t乙\tkeep_human\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_SWAP_KEEP_LIST", str(f))
    cells = [a for a, _x in bt._chars(old_c)]
    kl, us, kh = bt.load_keep_list(old_c, with_human=True)
    assert set(kl) == set(cells) and kh == {cells[1]}


def test_merge_user_nonchar_ruling_blocks_pack_char_on_blank():
    """用户（人裁／读者票）最新裁定「不是字」的格：书文 □、包放行成字，包字不落（所有书，不只康熙）。"""
    old_c, new_c = _char({1: "□東巡"}), _char({1: "山東撫"})
    rows = bt.cell_table(old_c, _cord({1: "□東巡"}), new_c, _cord({1: "山東撫"}))
    nc = {bt._chars(old_c)[0][0]}
    rep = bt.merge_chars(old_c, new_c, rows, keep_text=False, nonchar=nc, backed_u={}, held_ruling={})
    assert "".join(x["c"] for x in new_c["pages"][0]["columns"][0]["cells"]) == "□東撫"
    assert rep["nonchar_keep"]


def test_graft_kept_pages_keeps_old_page_rest_swapped():
    old = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": "甲", "u": 1}]}]},
                     {"page": 2, "columns": [{"col": 1, "cells": [{"a": "2:1:1", "c": "目", "u": 2}]}]}]}
    new = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": "乙", "u": 1}]}]}]}
    kept = bt.emptied_real_pages(old, new)
    assert bt.graft_kept_pages(old, new, kept) == [2]
    cs = {a: x["c"] for a, x in bt._chars(new)}
    assert cs == {"1:1:1": "乙", "2:1:1": "目"}                    # 第 2 页保旧，第 1 页照换
    assert bt.emptied_real_pages(old, new) == {}
    old2 = {"pages": [{"page": 3, "columns": [{"col": 1, "cells": [{"a": "3:1:1", "c": "□", "u": 3}]}]}]}
    assert bt.emptied_real_pages(old2, {"pages": []}) == {}          # 正常空白页（只有占位格）不进这条


def test_keep_actions_put_char_and_to_pending(tmp_path, monkeypatch):
    old_c = _char({1: "之正書"})
    for i, cl in enumerate(old_c["pages"][0]["columns"][0]["cells"], 1):
        cl["u"] = 100 + i
    f = tmp_path / "k.tsv"
    f.write_text("u\t新格键\t理由\tkeep_human\taction\t依据\n"
                 "101\t\t保\t\tkeep_cur\t\n"
                 "102\t\t落止\t\tput_char:止\tevt_x1\n"
                 "103\t\t缺依据\t\tput_char:書\t\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_SWAP_KEEP_LIST", str(f))
    cells = [a for a, _x in bt._chars(old_c)]
    put, pend = bt.keep_actions(old_c)
    assert put == {cells[1]: ("止", "evt_x1", False)} and not pend       # 缺依据的 put_char 退回 keep_cur
    kl, us = bt.load_keep_list(old_c)
    assert set(kl) == {cells[0], cells[2]} and cells[1] not in kl          # 有效 put_char 不算「保留」


def test_swap_protect_level_shadow_thresholds(tmp_path):
    """GUJI-804：<100 只警告，≥100 才是挡 daily-merge 的候选；现在只记不挡。"""
    assert bt.swap_protect_level(0, 0) == ("ok", 0)
    assert bt.swap_protect_level(3, 2) == ("warn", 5)
    assert bt.swap_protect_level(99, 0) == ("warn", 99)
    assert bt.swap_protect_level(60, 40) == ("block_candidate", 100)
    assert bt.swap_protect_level(None, None) == ("ok", 0)
    f = bt.write_swap_record(tmp_path, "tid", "01", "abc", {"changed": 0, "deleted": 0, "human_touched": 120, "single_stroke_deleted": 0,
                                                              "published": True, "added": 0, "total": 0, "blank_to_char": 0})
    import json as _j
    rec = _j.loads(open(f, encoding="utf-8").read().splitlines()[-1])
    assert rec["protect"] == "block_candidate" and rec["protect_n"] == 120

def _with_u(char, us):
    for pg in char["pages"]:
        for col in pg["columns"]:
            for x in col["cells"]:
                x["u"] = us[x["a"]]
    return char


def test_drop_new_cells(tmp_path):
    """保留清单 drop_new：新包新增的假格不加进书文；按 u 找格、新格键要对得上、命中 0 格报错、人裁格和已有格不许 drop。"""
    old_c = _with_u(_char({1: "大唐"}), {"1:1:1": 1, "1:1:2": 2})
    new_c = _with_u(_char({1: "大唐□"}), {"1:1:1": 1, "1:1:2": 2, "1:1:3": 9})
    new_d = _cord({1: "大唐□"})
    old_d = _cord({1: "大唐"})
    rows = bt.cell_table(old_c, old_d, new_c, new_d)
    assert {(r["new"], r["kind"]) for r in rows if r["new"] == "1:1:3"} == {("1:1:3", "新增")}
    kl = tmp_path / "kl.tsv"
    kl.write_text("u\t新格键\t理由\tkeep_human\taction\t依据\n9\t1:1:3\t书名框上边线假格\t\tdrop_new\t\n", encoding="utf-8")
    out, errs = bt.drop_new_cells(new_c, new_d, rows, {}, str(kl))
    assert out == [("1:1:3", "书名框上边线假格")] and errs == []
    assert [x["a"] for x in new_c["pages"][0]["columns"][0]["cells"]] == ["1:1:1", "1:1:2"]
    assert [c["a"] for c in new_d["pages"][0]["cells"]] == ["1:1:1", "1:1:2"]
    assert not [r for r in rows if r["new"] == "1:1:3"]
    # 命中 0 格（写错 u）
    kl.write_text("u\t新格键\t理由\tkeep_human\taction\t依据\n77\t1:1:3\t理由\t\tdrop_new\t\n", encoding="utf-8")
    out, errs = bt.drop_new_cells(new_c, new_d, rows, {}, str(kl))
    assert out == [] and "命中 0 格" in errs[0]
    # 格键对不上、已有格、人裁格都拒绝
    new2 = _with_u(_char({1: "大唐□"}), {"1:1:1": 1, "1:1:2": 2, "1:1:3": 9})
    d2 = _cord({1: "大唐□"})
    rows2 = bt.cell_table(old_c, old_d, new2, d2)
    kl.write_text("u\t新格键\t理由\tkeep_human\taction\t依据\n9\t1:1:4\t理由\t\tdrop_new\t\n", encoding="utf-8")
    assert "不一致" in bt.drop_new_cells(new2, d2, rows2, {}, str(kl))[1][0]
    kl.write_text("u\t新格键\t理由\tkeep_human\taction\t依据\n2\t1:1:2\t理由\t\tdrop_new\t\n", encoding="utf-8")
    assert "已有这格" in bt.drop_new_cells(new2, d2, rows2, {}, str(kl))[1][0]
    kl.write_text("u\t新格键\t理由\tkeep_human\taction\t依据\n9\t1:1:3\t理由\t\tdrop_new\t\n", encoding="utf-8")
    assert "人裁" in bt.drop_new_cells(new2, d2, rows2, {"1:1:3": "字"}, str(kl))[1][0]
    assert [x["a"] for x in new2["pages"][0]["columns"][0]["cells"]][-1] == "1:1:3"


def test_reconcile_char_cord(tmp_path):
    import json
    ch = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": "甲", "u": 1}, {"a": "1:1:2", "c": "乙", "u": 2}]}]}]}
    cd = {"pages": [{"page": 1, "cells": [{"a": "1:1:1", "box": [0, 0, 1, 1]}, {"a": "1:1:2", "box": [0, 0, 1, 1]}, {"a": "1:1:3", "box": [0, 0, 1, 1]}]}]}
    (tmp_path / "001.char.json").write_text(json.dumps(ch), encoding="utf-8")
    (tmp_path / "001.cord.json").write_text(json.dumps(cd), encoding="utf-8")
    gone, errs = bt.reconcile_char_cord(tmp_path, "001", ["1:1:3"])
    assert gone == ["1:1:3"] and errs == []
    assert [c["a"] for c in json.loads((tmp_path / "001.cord.json").read_text())["pages"][0]["cells"]] == ["1:1:1", "1:1:2"]
    (tmp_path / "001.cord.json").write_text(json.dumps(cd), encoding="utf-8")
    gone, errs = bt.reconcile_char_cord(tmp_path, "001", [])
    assert gone == [] and errs and "1:1:3" in errs[0]


def test_private_ids_in(tmp_path):
    (tmp_path / "001.annotation.json").write_text('{"annotations":[{"source":"human:member:ABCD1234"},{"source":"human:web"}]}', encoding="utf-8")
    (tmp_path / "001.char.json").write_text('{"x":"anon:0123456789abcdef"}', encoding="utf-8")
    (tmp_path / "001.cord.json").write_text('{"x":"ok"}', encoding="utf-8")
    assert bt.private_ids_in(tmp_path, "001") == [("001.annotation.json", 1), ("001.char.json", 1)]
    assert bt.private_ids_in(tmp_path, "002") == []


def test_fill_pending_blanks_recheck_stays_blank():
    """换包填字全检标过 recheck（原填字不对、待复审，脉经 3 月旁吕被填胎/脂）：首选字不写，留 □ 挂待审；land --text 与 swap 同路。"""
    new_c = _char({1: "□□"})
    pending = {"1:1:1": {"cell": "1:1:1", "lib_top": [{"c": "胎", "s": 0.95}], "recheck": True, "pending_reason": "recheck"},
               "1:1:2": {"cell": "1:1:2", "lib_top": [{"c": "日", "s": 0.98}]}}
    kept: list = []
    out = bt.fill_pending_blanks(new_c, pending, kept=kept)
    assert out == [("1:1:2", None, "□", "日")]
    assert new_c["pages"][0]["columns"][0]["cells"][0]["c"] == "□"
    assert kept == [("1:1:1", "胎", "recheck")]


def test_merge_chars_recheck_open_keeps_book_over_older_ruling():
    """recheck 复审卡开着、逐格裁定比开卡早：保书文，不按旧裁定落（全唐文 004:190:2:5 已／巳）；没 recheck 的照裁定落。"""
    def run(hold):
        old = _char({1: "已甲"}); new = _char({1: "巳乙"})
        rows = [{"old": "1:1:1", "new": "1:1:1", "kind": "同格"}, {"old": "1:1:2", "new": "1:1:2", "kind": "同格"}]
        rep = bt.merge_chars(old, new, rows, {"1:1:1"}, {}, None, frozenset(), None, {"1:1:1": "巳"}, None, True, False,
                             frozenset(), frozenset(), hold, backed_u={}, held_ruling={})
        return new["pages"][0]["columns"][0]["cells"][0]["c"], rep
    c, rep = run(frozenset())
    assert c == "巳" and "ruling_land" in rep                   # 没 recheck：包字＝裁定字，照落
    c, rep = run(frozenset({"1:1:1"}))
    assert c == "已" and rep["recheck_keep"] == [("1:1:1", "已", "巳", "已")]


def test_merge_chars_dup_matched_stays_blank_even_if_pending():
    """包字与邻格同字（dup_matched）的格，书文 □：保 □，待审与否都一样；报告里的落字＝现字，不再列成要落的字（脉经3 47:8:6 □／翕）。"""
    for pend in (set(), {"1:1:2"}):
        old = _char({1: "甲□乙"}); new = _char({1: "甲甲乙"})
        rows = [{"old": f"1:1:{i}", "new": f"1:1:{i}", "kind": "同格"} for i in (1, 2, 3)]
        rep = bt.merge_chars(old, new, rows, pend, {}, None, frozenset(), None, None, None, True, False, backed_u={}, held_ruling={})
        assert new["pages"][0]["columns"][0]["cells"][1]["c"] == "□"
        assert rep["dup_matched"] == [("1:1:2", "□", "甲", "□")]


def _mc_char(cells, retired=None):
    """cells: [(格号 'p:c:n', 字, u)]；retired: u_retired 列表。"""
    pages: dict = {}
    for a, c, u in cells:
        p, col, _ = a.split(":")[:3]
        pages.setdefault(int(p), {}).setdefault(int(col), []).append({"a": a, "c": c, "u": u})
    return {"pages": [{"page": p, "columns": [{"col": k, "cells": v} for k, v in cols.items()]} for p, cols in pages.items()],
            "u_retired": retired or []}


def test_merge_cells_lists_merged_and_blocks_half_survivor():
    """GM2 12-24（脉经 4 册 57:1:15b 矢＋目→知）：账里 into 的并格单列；保留格现字是整字＝merged（要图证），还是半边字＝half（照拦）。"""
    old = _mc_char([("57:1:14", "故", 1), ("57:1:15a", "目", 2), ("57:1:15b", "矢", 3), ("57:1:16", "汗", 4)])
    pack = _mc_char([("57:1:14", "故", 1), ("57:1:15", "知", 2), ("57:1:16", "汗", 4)], [{"u": 3, "into": 2}])
    rows = bt.cell_table_by_u(old, pack)
    mc = bt.merge_cells(rows, pack)
    assert [(m["cell"], m["target"], m["target_c"], m["status"]) for m in mc] == [("57:1:15b", "57:1:15", "知", "merged")]
    kept = _mc_char([("57:1:14", "故", 1), ("57:1:15", "目", 2), ("57:1:16", "汗", 4)], [{"u": 3, "into": 2}])   # 书文有字保书文，还是半边
    assert bt.merge_cells(rows, kept)[0]["status"] == "half"
    blank = _mc_char([("57:1:14", "故", 1), ("57:1:15", "□", 2), ("57:1:16", "汗", 4)], [{"u": 3, "into": 2}])
    assert bt.merge_cells(rows, blank)[0]["status"] == "half"


def test_merge_cells_pack_char_same_as_old_is_merged_and_second_book_instance():
    """另一本书的实例（脉经 5：46:1:3 謂并回 46:1:2 者，保留格字没变＝包字）：不算半边；没有 into 的删不进并格清单。"""
    old = _mc_char([("46:1:2", "者", 10), ("46:1:3", "謂", 11), ("46:1:4", "之", 12)])
    pack = _mc_char([("46:1:2", "者", 10), ("46:1:4", "之", 12)], [{"u": 11, "into": 10}])
    mc = bt.merge_cells(bt.cell_table_by_u(old, pack), pack)
    assert len(mc) == 1 and mc[0]["cell"] == "46:1:3" and mc[0]["status"] == "merged"
    gone = _mc_char([("46:1:2", "者", 10), ("46:1:4", "之", 12)], [{"u": 11, "gone": True}])
    assert bt.merge_cells(bt.cell_table_by_u(old, gone), gone) == []


def test_merge_allow_parses_env(monkeypatch):
    _waive.grant(monkeypatch, "swap_merge_ok", "57:1:15b=原图一字「知」;67:7:19=;bad")
    assert bt.merge_allow() == {"57:1:15b": "原图一字「知」"}


def test_merge_nonuser_ruling_does_not_change_real_char():
    """CV0 12-24 换包保字：书文有实字、包字不同，依据是读者票／AI／会员（nonuser）就不改，保现字；用户本人裁定照旧；
    书文 □ 时 nonuser 裁定仍可落字；nonuser=None（GUJI_SWAP_USER_ONLY=0）是旧行为。"""
    def run(old, new, **kw):
        old_c, new_c = _char({1: old}), _char({1: new})
        rows = bt.cell_table(old_c, _cord({1: old}), new_c, _cord({1: new}))
        kw.setdefault("backed_u", {})
        kw.setdefault("held_ruling", {}); rep = bt.merge_chars(old_c, new_c, rows, keep_text=True, strict_blank=True, **kw)
        return [c["c"] for c in new_c["pages"][0]["columns"][0]["cells"]], rep
    out, rep = run("清間", "清閒", ai_hold={"1:1:2": "閒"}, nonuser={"1:1:2"})
    assert out == ["清", "間"] and rep["ruling_not_user"] and rep["keep_text"]            # AI／读者／会员依据：保现字
    assert run("清間", "清閒", ai_hold={"1:1:2": "閒"}, nonuser=set())[0] == ["清", "閒"]   # 用户本人裁定：照包字落
    assert run("清間", "清閒", ai_hold={"1:1:2": "閒"}, nonuser=None)[0] == ["清", "閒"]    # 关掉：旧行为
    assert run("清□", "清上", ai_hold={"1:1:2": "上"}, nonuser={"1:1:2"})[0] == ["清", "上"]  # 书文 □：仍可落裁定字


def test_load_fix_list_and_merge_fix_ok(tmp_path):
    """书线已确认错字清单：逐格（书／册／u／现字／新字／依据）、不收通配；现字、新字对得上才放行改字。"""
    old_c = _char({1: "清間"})
    for i, c_ in enumerate(old_c["pages"][0]["columns"][0]["cells"], 1):
        c_["u"] = 100 + i
    u2 = old_c["pages"][0]["columns"][0]["cells"][1]["u"]
    f = tmp_path / "fix.tsv"
    f.write_text(f"书\t册\tu\t现字\t新字\t依据\n脉经\t1\t{u2}\t間\t閒\t看图确认\n", encoding="utf-8")
    ok, notes, errs = bt.load_fix_list(str(f), "1", 1, old_c)
    assert ok == {"1:1:2": ("間", "閒")} and not errs
    new_c = _char({1: "清閒"})
    rows = bt.cell_table(old_c, _cord({1: "清間"}), new_c, _cord({1: "清閒"}))
    rep = bt.merge_chars(old_c, new_c, rows, keep_text=True, strict_blank=True, fix_ok=ok, backed_u={}, held_ruling={})
    assert new_c["pages"][0]["columns"][0]["cells"][1]["c"] == "閒" and rep["fix_list"]
    new2 = _char({1: "清閒"})
    bt.merge_chars(old_c, new2, rows, keep_text=True, strict_blank=True, fix_ok={"1:1:2": ("間", "閑")}, backed_u={}, held_ruling={})   # 新字对不上：不放行
    assert new2["pages"][0]["columns"][0]["cells"][1]["c"] == "間"
    g = tmp_path / "bad.tsv"
    g.write_text(f"书\t册\tu\t现字\t新字\t依据\n脉经\t1\t{u2}\t*\t閒\t看图\n脉经\t1\t{u2}\t間\t閒\t\n", encoding="utf-8")
    assert len(bt.load_fix_list(str(g), "1", 1, old_c)[2]) == 2                                         # 通配、依据空：错误


def test_swap_no_ai_hold_bypass_refused_on_executor(tmp_path, monkeypatch):
    """CV0 12-24：执行机（GUJI_JOB_ID）上读不到裁定不许用理由强行换，照拦。"""
    repo, vdir = _mini_repo(tmp_path, monkeypatch)
    monkeypatch.setattr(bt, "load_ai_hold", lambda *a, **k: None)
    _waive.grant(monkeypatch, "swap_no_ai_hold_reason", "想强行换")
    monkeypatch.setenv("GUJI_JOB_ID", "123")
    r = bt.remap_in_repo(repo, vdir, "001", out_dir=tmp_path / "o", human={}, ws_id="ws")
    assert not r["ok"] and any("AI 级定字裁定读不到" in p for p in r["problems"])


def test_mixed_keep_outside_pages_unchanged():
    """混版整册包：页单外的页换回旧书文（整页字节级一样，含 u），页单内照新包；新包多出的名单外页不加。"""
    import copy
    from guji_manager.swap.booktext import mixed_keep_outside

    def pg(n, c, u):
        return {"page": n, "columns": [{"col": 1, "cells": [{"a": f"{n}:1:1", "c": c, "u": u}]}]}
    old = {"pages": [pg(1, "甲", 1), pg(2, "乙", 2), pg(3, "丙", 3)], "u_max": 3}
    new = {"pages": [pg(1, "子", 11), pg(2, "丑", 12), pg(4, "戊", 14)], "u_max": 14}
    ocord = {"pages": [{"page": 1, "cells": [{"a": "1:1:1", "box": [0, 0, 1, 1]}]}, {"page": 2, "cells": [{"a": "2:1:1", "box": [0, 0, 1, 1]}]}]}
    ncord = {"pages": [{"page": 1, "cells": [{"a": "1:1:1", "box": [5, 5, 6, 6]}]}, {"page": 2, "cells": [{"a": "2:1:1", "box": [7, 7, 8, 8]}]}]}
    old0, new0 = copy.deepcopy(old), copy.deepcopy(new)
    n = mixed_keep_outside(old, ocord, new, ncord, {1})
    assert old == old0                                           # 旧的不被改
    assert new["pages"][0] == new0["pages"][0]                   # 页单内（第 1 页）照新包
    assert [x["page"] for x in new["pages"]] == [1, 2, 3]        # 第 2 页换回旧、第 3 页（旧有新没有）保留、第 4 页（新多出、名单外）不加
    assert new["pages"][1] == old0["pages"][1] and new["pages"][2] == old0["pages"][2]
    assert ncord["pages"][1] == ocord["pages"][1] and ncord["pages"][0]["cells"][0]["box"] == [5, 5, 6, 6]
    assert n == 2                                                # 第 2 页有差异、第 4 页多出


def test_new_blank_cells(tmp_path):
    """保留清单 new_blank：新增格留着、包字不落写 □；格键要对得上、命中 0 格报错、已有格和人裁格不改；不算「保留」行。"""
    old_c = _with_u(_char({1: "大唐"}), {"1:1:1": 1, "1:1:2": 2})
    old_d = _cord({1: "大唐"})
    new_c = _with_u(_char({1: "大唐含"}), {"1:1:1": 1, "1:1:2": 2, "1:1:3": 9})
    new_d = _cord({1: "大唐含"})
    rows = bt.cell_table(old_c, old_d, new_c, new_d)
    kl = tmp_path / "kl.tsv"
    H = "u\t新格键\t理由\tkeep_human\taction\t依据\n"
    kl.write_text(H + "9\t1:1:3\tCV4 看图疑错\t\tnew_blank\t\n", encoding="utf-8")
    out, errs = bt.blank_new_cells(new_c, rows, {}, str(kl))
    assert out == [("1:1:3", "含", "CV4 看图疑错")] and errs == []
    assert [x["c"] for x in new_c["pages"][0]["columns"][0]["cells"]] == ["大", "唐", "□"]
    assert [r["nc"] for r in rows if r["new"] == "1:1:3"] == ["□"]
    assert bt.load_keep_list(old_c, str(kl))[0] == {}          # 不当「保留」行
    kl.write_text(H + "77\t1:1:3\t理由\t\tnew_blank\t\n", encoding="utf-8")
    assert "命中 0 格" in bt.blank_new_cells(new_c, rows, {}, str(kl))[1][0]
    n2 = _with_u(_char({1: "大唐含"}), {"1:1:1": 1, "1:1:2": 2, "1:1:3": 9})
    r2 = bt.cell_table(old_c, old_d, n2, _cord({1: "大唐含"}))
    kl.write_text(H + "9\t1:1:4\t理由\t\tnew_blank\t\n", encoding="utf-8")
    assert "不一致" in bt.blank_new_cells(n2, r2, {}, str(kl))[1][0]
    kl.write_text(H + "2\t1:1:2\t理由\t\tnew_blank\t\n", encoding="utf-8")
    assert "已有这格" in bt.blank_new_cells(n2, r2, {}, str(kl))[1][0]
    kl.write_text(H + "9\t1:1:3\t理由\t\tnew_blank\t\n", encoding="utf-8")
    assert "人裁" in bt.blank_new_cells(n2, r2, {"1:1:3": "字"}, str(kl))[1][0]


def test_fill_pending_blanks_skips_u_mismatch():
    """待审卡按格号挂、但卡上的 u 与新包该格 u 不是同一个（换包改了格号）：不把首选字写进别的格（三国志 14 126:4:1，GM2 12-24）。"""
    new_c = _with_u(_char({1: "□□"}), {"1:1:1": 5, "1:1:2": 6})
    for _, x in bt._chars(new_c):
        x["c"] = "□"
    item = {"u": 99, "doc": {"lib_top": [{"c": "甲", "s": 0.99}], "alt": [{"c": "甲", "s": 0.99}]}, "id": "pi_x"}
    kept: list = []
    out = bt.fill_pending_blanks(new_c, {"1:1:1": dict(item, u=99), "1:1:2": dict(item, u=6)}, kept=kept)
    chars = {a: x["c"] for a, x in bt._chars(new_c)}
    assert chars["1:1:1"] == "□" and any("u 与新格 u 不符" in str(k) for k in kept)


def test_replay_dianben_collation_fixes_not_reverted_by_swap():
    """真实错例回放（12-24 ZM 根治核查）：殿本参校改字（11-15 直接改 char.json、没有裁定行）被后来的换包／精校一轮改回旧字——
    王→主、春→舂、川→用、木→本、曰→臼、其→共、光→先、目→昌、又→艾（各取现字＝参校改后的字、新包字＝被冲回的旧字）。
    现在换包必须保书文（没有用户本人的逐格裁定），并出 keep_text 清单。"""
    pairs = [("主", "王"), ("舂", "春"), ("用", "川"), ("本", "木"), ("臼", "曰"), ("共", "其"), ("先", "光"), ("昌", "目"), ("艾", "又")]
    cur, pack = "".join(p[0] for p in pairs), "".join(p[1] for p in pairs)
    old_c, new_c = _char({1: cur}), _char({1: pack})
    rows = bt.cell_table(old_c, _cord({1: cur}), new_c, _cord({1: pack}))
    rep = bt.merge_chars(old_c, new_c, rows, backed_u={}, held_ruling={})                      # 缺省参数＝线上用的口径（keep_text=True）
    assert [c["c"] for c in new_c["pages"][0]["columns"][0]["cells"]] == list(cur)
    assert len(rep["keep_text"]) == len(pairs)


def test_merge_chars_blank_not_filled_by_unbacked_ai_char():
    """书文 □、新包字就是没依据的 AI 字（该 u 最新 AI 事件无 basis_class）：保 □、单列 ai_unbacked；有依据的／有字的格不受影响（GM2 12-25，CV0／GM3 首发口子在换包路上的同款）。"""
    old = _char({1: "甲□□乙"})
    new = _char({1: "甲丙丁乙"})
    for k, c in enumerate(new["pages"][0]["columns"][0]["cells"], 1):
        c["u"] = 100 + k
    rows = [{"old": f"1:1:{i}", "new": f"1:1:{i}", "kind": "同格"} for i in (1, 2, 3, 4)]
    rep = bt.merge_chars(old, new, rows, set(), {}, None, frozenset(), None, None, None, True, False,
                         frozenset(), frozenset(), frozenset(), None, None, {102: "丙"}, backed_u={}, held_ruling={})      # 只有 u102 的 AI 字没依据
    cells = new["pages"][0]["columns"][0]["cells"]
    assert [c["c"] for c in cells] == ["甲", "□", "丁", "乙"]
    assert rep["ai_unbacked"] == [("1:1:2", "□", "丙", "□")]


def test_pack_dir_of_honors_products_env_and_ws(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    (ws / "products" / "14" / "char_decide").mkdir(parents=True)
    (ws / "products" / "14" / "char_decide" / "p1.json").write_text("{}")      # decide_pages 看页文件，空目录不算有包
    monkeypatch.delenv("GUJI_PRODUCTS_DIR", raising=False)
    assert bt.pack_dir_of(ws, "14") == ws / "products" / "14"
    other = tmp_path / "packs"
    (other / "014" / "char_decide").mkdir(parents=True)
    (other / "014" / "char_decide" / "p1.json").write_text("{}")
    monkeypatch.setenv("GUJI_PRODUCTS_DIR", str(other))
    assert bt.pack_dir_of(ws, "014") == other / "014"          # 设了 GUJI_PRODUCTS_DIR 的机器上不再漏看
    assert bt.pack_dir_of(tmp_path / "none", "99") is None


def test_hold_all_pack_fills_keeps_old_or_blank_and_skips_protected():
    new = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [
        {"a": "1:1:1", "c": "甲"}, {"a": "1:1:2", "c": "乙"}, {"a": "1:1:3", "c": "丙"}, {"a": "1:1:4", "c": "□"}]}]}]}
    old = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [
        {"a": "1:1:1", "c": "甲"}, {"a": "1:1:2", "c": "□"}, {"a": "1:1:3", "c": "子"}]}]}]}
    rows = [{"old": "1:1:1", "new": "1:1:1"}, {"old": "1:1:2", "new": "1:1:2"}, {"old": "1:1:3", "new": "1:1:3"}]
    out = bt.hold_all_pack_fills(new, rows, old, {"1:1:3": "丙"})
    got = {x["a"]: x["c"] for p in new["pages"] for c in p["columns"] for x in c["cells"]}
    assert got["1:1:1"] == "甲" and got["1:1:3"] == "丙"          # 同字不动、有人裁手改的不动
    assert got["1:1:2"] == bt.BLANK                                # 旧 □、包字不放
    assert [a for a, _o, _c in out] == ["1:1:2"]


def test_unread_ok_needs_reason(monkeypatch):
    _waive.revoke(monkeypatch, "swap_gate_unread_ok")
    assert bt.unread_ok() == ""
    _waive.grant(monkeypatch, "swap_gate_unread_ok", "  ")
    assert bt.unread_ok() == ""
    _waive.grant(monkeypatch, "swap_gate_unread_ok", "本机没包，已人核")
    assert bt.unread_ok() == "本机没包，已人核"


def test_pending_empty_note_warns_only_when_no_items():
    assert bt.pending_empty_note({}) and "0 条" in bt.pending_empty_note({})
    assert bt.pending_empty_note(frozenset()) is not None
    assert bt.pending_empty_note({"1:1:1": {"u": 1}}) is None


def test_fill_pending_blanks_skips_seg_cards(monkeypatch):
    """切分类待审卡是对旧切框出的：换包后不写它的首选字（三国志 14 6:2:1 普／洗）；开关放行。"""
    pend = {"1:1:1": {"cell": "1:1:1", "pending_reason": "seg_defect", "lib_top": [{"c": "普", "s": 0.7}]}}
    kept = []
    nc = _char({1: "□"})
    assert bt.fill_pending_blanks(nc, pend, kept=kept) == []
    assert nc["pages"][0]["columns"][0]["cells"][0]["c"] == "□" and kept[0][2] == "seg_card_stale"
    monkeypatch.setenv("GUJI_SWAP_FILL_TOP_DIFF", "1")
    nc2 = _char({1: "□"})
    assert bt.fill_pending_blanks(nc2, pend)[0][3] == "普"


def test_fill_pending_blanks_skips_when_pack_top_differs(monkeypatch):
    """首选字与新包该格首位不一致不写（CV0 12-25，三国志 14 6:2:1 普／洗）；一致、异体登记对照写；开关放行。"""
    pend = {"1:1:1": {"cell": "1:1:1", "lib_top": [{"c": "普"}]}, "1:1:2": {"cell": "1:1:2", "lib_top": [{"c": "別"}]},
            "1:1:3": {"cell": "1:1:3", "lib_top": [{"c": "日"}]}}
    nc = _char({1: "□□□"}); kept = []
    out = bt.fill_pending_blanks(nc, pend, kept=kept, tops={"1:1:1": "洗", "1:1:2": "别", "1:1:3": "日"},
                                 same=lambda a, b: {a, b} == {"別", "别"} or a == b)
    assert [o[0] for o in out] == ["1:1:2", "1:1:3"] and kept[0][2].startswith("pack_top_differs")
    monkeypatch.setenv("GUJI_SWAP_FILL_TOP_DIFF", "1")
    assert bt.fill_pending_blanks(_char({1: "□"}), {"1:1:1": pend["1:1:1"]}, tops={"1:1:1": "洗"})[0][3] == "普"


def test_merge_shift_hold_keeps_blank_and_keeps_circle():
    """圈号错位疑格：书文 □ 的不拿包字「宋」填；书文已是「○」的走保书文，都不被改成宋。"""
    old_c, new_c = _char({1: "□○甲"}), _char({1: "宋宋甲"})
    rows = bt.cell_table(old_c, _cord({1: "□○甲"}), new_c, _cord({1: "宋宋甲"}))
    rep = bt.merge_chars(old_c, new_c, rows, shift_hold={"1:1:1", "1:1:2"}, backed_u={}, held_ruling={})
    assert "".join(x["c"] for x in new_c["pages"][0]["columns"][0]["cells"]) == "□○甲"
    assert rep["shift_suspect"] and rep["keep_text"]


def test_fill_pending_blanks_machine_glyph_only_rules():
    """12-25 CV0／A20：只认字形库首位；人裁/裁定过（ruled）、卡曾关闭/撤回、带 stale 的格不填；detail 出清单。"""
    new_c = _char({1: "□□□□□"})
    for i, c in enumerate(new_c["pages"][0]["columns"][0]["cells"]):
        c["u"] = 100 + i
    pending = {"1:1:1": {"lib_top": [{"c": "日"}], "item_id": "pi_a", "u": 100},
               "1:1:2": {"lib_top": [{"c": "月"}], "u": 101},
               "1:1:3": {"lib_top": [{"c": "星"}], "_ever_closed": True, "u": 102},
               "1:1:4": {"alt": [{"c": "雲"}], "u": 103},
               "1:1:5": {"ref": {"c": "雨"}, "lib_top": [{"c": "雪"}], "u": 104}}
    kept: list = []
    detail: list = []
    out = bt.fill_pending_blanks(new_c, pending, kept=kept, ruled={"1:1:2"}, detail=detail)
    assert {o[0]: o[3] for o in out} == {"1:1:1": "日", "1:1:5": "雪"}      # 整理本≠字形库首位时取字形库首位
    assert {d["格"]: d["卡号"] for d in detail}["1:1:1"] == "pi_a"
    assert {k[0] for k in kept} >= {"1:1:2", "1:1:3", "1:1:4"}


def test_fill_pending_blanks_requires_equal_u():
    new_c = _char({1: "□□□"})
    cs = new_c["pages"][0]["columns"][0]["cells"]
    cs[0]["u"] = 10; cs[1]["u"] = 11   # 第三格没有 u
    pending = {"1:1:1": {"lib_top": [{"c": "日"}], "u": 10},      # u 相等：填
               "1:1:2": {"lib_top": [{"c": "月"}], "u": 99},      # u 不等：不填
               "1:1:3": {"lib_top": [{"c": "星"}], "u": 12}}      # 书文格缺 u：不填
    kept: list = []
    out = bt.fill_pending_blanks(new_c, pending, kept=kept)
    assert [o[0] for o in out] == ["1:1:1"] and {k[0] for k in kept} == {"1:1:2", "1:1:3"}


def test_merge_jiazhu_blank_needs_basis_all_books():
    """GM3 12-28（普查 2099 格）：给了 backed_u 的书，夹注半格 □ 只在 u 有依据（人裁保护格／有依据的逐格裁定）时才填；
    没依据留 □、记 blank_no_basis；正文格 □ 的填法不变；backed_u 是必传参数（不传报错）。"""
    def run(old, new, **kw):
        mk = lambda s: {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": a, "c": ch, "u": i + 1}
                                                                                for i, (a, ch) in enumerate(zip(["1:1:1", "1:1:2a", "1:1:3b"], s))]}]}]}
        old_c, new_c = mk(old), mk(new)
        rows = [{"old": a, "new": a} for a in ["1:1:1", "1:1:2a", "1:1:3b"]]
        kw.setdefault("backed_u", {})
        kw.setdefault("held_ruling", {}); rep = bt.merge_chars(old_c, new_c, rows, **kw)
        return [c["c"] for c in new_c["pages"][0]["columns"][0]["cells"]], rep
    out, rep = run("□□□", "上下中", backed_u={}, held_ruling={})
    assert out == ["上", "□", "□"] and len(rep["blank_no_basis"]) == 2          # 没卡的□由 GM2 的「换包后□必有卡」接着查开卡
    with pytest.raises(TypeError):                                                   # backed_u 必传（GM4 12-28）：没有「不给＝不启用」，新入口漏传直接报错
        bt.merge_chars({"pages": []}, {"pages": []}, [])
    assert run("□□□", "上下中", backed_u={2: "下"})[0] == ["上", "下", "□"]        # 有依据的逐格裁定：落
    assert run("□□□", "上下中", backed_u={2: "禾"})[0] == ["上", "禾", "□"]        # 包字≠裁定字：落裁定字
    assert run("□□□", "上下中", backed_u={}, protected={"1:1:3b": "中"})[0] == ["上", "□", "中"]   # 人裁保护格：走 resolve 落人裁
    # 裁定字是没依据的 AI 字（unbacked_ai）：当没依据，留 □（GM4 12-28）
    assert run("□□□", "上下中", backed_u={2: "禾"}, unbacked_ai={2: "禾"})[0] == ["上", "□", "□"]
    assert run("□□□", "上下中", backed_u={2: "禾"}, unbacked_ai={2: "木"})[0] == ["上", "禾", "□"]
    # 康熙 strict_blank：同一条规则（范围＝所有格），依据取 ai_hold；没依据的 AI 字留 □
    assert run("□□□", "上下中", strict_blank=True, ai_hold={"1:1:2a": "下"}, hold_auto={"1:1:2a"})[0] == ["□", "下", "□"]
    assert run("□□□", "上下中", strict_blank=True, ai_hold={"1:1:2a": "禾"}, unbacked_ai={2: "禾"})[0] == ["□", "□", "□"]


def test_merge_blank_stop_held_not_filled_reason_reported():
    """停落名单上的格（脉经2 27:10:8b／9b）：书文 □ 换包不填，即使有人裁字＝包字；报告 stop_held_blank 写明原因，不记成 blank_no_basis；其它格照常。"""
    def run(old, new, **kw):
        mk = lambda s: {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": a, "c": ch, "u": i + 1}
                                                                                for i, (a, ch) in enumerate(zip(["1:1:1", "1:1:2b"], s))]}]}]}
        old_c, new_c = mk(old), mk(new)
        rows = [{"old": a, "new": a} for a in ["1:1:1", "1:1:2b"]]
        kw.setdefault("held_ruling", {}); rep = bt.merge_chars(old_c, new_c, rows, backed_u=kw.pop("backed_u", {}), **kw)
        return [c["c"] for c in new_c["pages"][0]["columns"][0]["cells"]], rep
    out, rep = run("□□", "胱脉", held_ruling={"1:1:2b": "脉"}, backed_u={2: "脉"})
    assert out[1] == "□" and not rep.get("blank_no_basis", [None])[1:] and "一致" in rep["stop_held_blank"][0][3] and "不一致" not in rep["stop_held_blank"][0][3]
    out, rep = run("□□", "胱脉", held_ruling={"1:1:2b": "胱"})
    assert out[1] == "□" and "不一致" in rep["stop_held_blank"][0][3]
    out, rep = run("□□", "胱脉", held_ruling={"1:1:2b": ""})
    assert out[1] == "□" and rep["stop_held_blank"][0][3] == "□"
    assert run("□□", "胱脉", protected={"1:1:2b": "脉"})[0][1] == "脉"        # 不在停落名单的人裁保护格照常


def test_load_ai_hold_stop_held_val_only_human(monkeypatch):
    """停落名单上的格：只有人裁（level=human）的裁定字进 stop_held_val；AI 级裁定即使＝包字也不进（总管 12-28）。"""
    from guji_manager import land_stop as ls

    class DC:
        def rows_page(self, ws, since_seq=0, level=None, book=None, limit=0):
            R = {"human": [{"kind": "confirm", "unit": "cell", "u": 1, "value": "胱", "submitted_by": "member:X", "ts": "5"}],
                 "ai": [{"kind": "confirm", "unit": "cell", "u": 2, "value": "脉", "submitted_by": "model", "ts": "5", "source": "llm"}],
                 "reader": []}
            return (R.get(level, []) if book == "02" else []), 0, False
    monkeypatch.setattr(ls, "active", lambda: True)
    monkeypatch.setattr(ls, "BOOKS", {"脉经": "99k3i35yww"})
    monkeypatch.setattr(ls, "load", lambda: (set(), {1, 2}, None))
    monkeypatch.setattr(ls, "check", lambda ws, vol, page, u: "在停落名单" if u in (1, 2, 3) else None)
    old = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1b", "c": "□", "u": 1}, {"a": "1:1:2b", "c": "□", "u": 2},
                                                                    {"a": "1:1:3", "c": "□", "u": 3}, {"a": "1:1:4", "c": "□", "u": 4}]}]}]}
    rep = {}
    bt.load_ai_hold("99k3i35yww", "02", old, client=DC(), report=rep)
    # 全部停落格（含 u3：没有任何裁定事件也算，直接按名单查，GM4 12-28）；人裁字只给人裁的；不在名单的 u4 不进
    assert rep.get("stop_held_val") == {"1:1:1b": "胱", "1:1:2b": "", "1:1:3": ""}



def test_merge_zhengwen_stop_held_blank_kept_non_strict():
    """GM4 12-28：非康熙（非 strict_blank）的正文停落格书文 □ 也留 □、进 stop_held_blank；不在停落名单的正文格照旧填；漏传 held_ruling 报错。"""
    mk = lambda s: {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": a, "c": ch, "u": i + 1}
                                                                            for i, (a, ch) in enumerate(zip(["1:1:1", "1:1:2"], s))]}]}]}
    old, new = mk("□□"), mk("甲乙")
    rows = [{"old": a, "new": a} for a in ["1:1:1", "1:1:2"]]
    rep = bt.merge_chars(old, new, rows, backed_u={}, held_ruling={"1:1:2": ""})
    assert [c["c"] for c in new["pages"][0]["columns"][0]["cells"]] == ["甲", "□"] and len(rep["stop_held_blank"]) == 1
    import pytest
    with pytest.raises(TypeError):
        bt.merge_chars(mk("□□"), mk("甲乙"), rows, backed_u={})


def test_fill_pending_blanks_jiazhu_half_cell_not_filled_without_basis():
    """GM3 12-28 总管令查漏口：夹注半格 □ 没有依据不填，待审首选字（字形库首位）不是依据；正文格照旧写。"""
    new_c = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [
        {"a": "1:1:1", "c": "□", "u": 11}, {"a": "1:1:2a", "c": "□", "u": 12}, {"a": "1:1:2b", "c": "□", "u": 13}]}]}]}
    pending = {a: {"cell": a, "u": u, "lib_top": [{"c": "日", "s": 0.98}]} for a, u in (("1:1:1", 11), ("1:1:2a", 12), ("1:1:2b", 13))}
    kept: list = []
    out = bt.fill_pending_blanks(new_c, pending, kept=kept)
    cells = new_c["pages"][0]["columns"][0]["cells"]
    assert [o[0] for o in out] == ["1:1:1"] and cells[0]["c"] == "日" and cells[1]["c"] == "□" and cells[2]["c"] == "□"
    assert {k[0] for k in kept} >= {"1:1:2a", "1:1:2b"}


def test_user_own_row_registry_and_internal_writers_old():
    """GM3＋GM4 12-28：本人判定对着登记名单，不认识的写法不当本人；内部写入者只在 human 级算。"""
    from guji_manager.owner_ids import member_codes
    own = "member:" + sorted(member_codes())[0]
    assert bt._is_user_own_row({"level": "reader", "submitted_by": own})          # 本人票记成读者级也算
    assert not bt._is_user_own_row({"level": "human", "submitted_by": "member:ZZZZZZZZ"})   # 别的会员记成 human 也不算
    assert not bt._is_user_own_row({"level": "reader", "submitted_by": "anon:0123456789abcdef"})
    assert bt._is_user_own_row({"level": "human", "submitted_by": "sheldon"})
    assert bt._is_user_own_row({"level": "human", "submitted_by": "local-dev@host"})
    assert not bt._is_user_own_row({"level": "human", "submitted_by": "someone-else"})   # 认不出的写法不当本人
    assert bt._is_user_own_row({"level": "human", "submitted_by": ""})


def test_nonchar_kinds_split():
    assert "skip" not in bt.NONCHAR_KEEP_KINDS
    assert set(bt.NONCHAR_UNREC_KINDS) == {"figure", "fig", "unrec"}
    assert {"not_a_char", "nochar", "damaged"} <= set(bt.NONCHAR_HOLD_KINDS) and not set(bt.NONCHAR_HOLD_KINDS) & set(bt.NONCHAR_UNREC_KINDS)


def test_nonchar_not_kept_when_latest_user_decision_is_a_char():
    """GM4 12-28 反例：用户先点「无字」、后又点了字（最新是字）：保护不能套，该格不进 report["nonchar"]；反过来最新是无字的才保。"""
    class FakeDC:
        def rows_page(self, ws, since_seq=0, level=None, book=None, limit=0):
            if book != "042" or level != "human":
                return [], 0, False
            return [{"kind": "nochar", "unit": "cell", "u": 7, "value": "", "ts": "1", "submitted_by": "sheldon"},
                    {"kind": "confirm", "unit": "cell", "u": 7, "value": "甲", "ts": "5", "submitted_by": "sheldon"},     # u7：后来点了字
                    {"kind": "confirm", "unit": "cell", "u": 8, "value": "乙", "ts": "1", "submitted_by": "sheldon"},
                    {"kind": "nochar", "unit": "cell", "u": 8, "value": "", "ts": "5", "submitted_by": "sheldon"}], 0, False   # u8：最新是无字
    old_c = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": "□", "u": 7}, {"a": "1:1:2", "c": "□", "u": 8}]}]}]}
    rep: dict = {}
    bt.load_ai_hold("ws", "42", old_c, client=FakeDC(), report=rep)
    assert rep["nonchar"] == {"1:1:2"}


def test_nonchar_cells_without_card(monkeypatch):
    """保住 □ 的格：按 u 有开着的卡算有；u 为空的卡按格址认；都没有的单列。"""
    import guji_manager.card_state as cs
    monkeypatch.setattr(cs, "open_cards", lambda db, ws, us, cells=None: {("42", 7): {"id": "pi_a"}, ("42", cs._cell_norm("1:1:3")): {"id": "pi_c"}})
    old_c = {"pages": [{"page": 1, "columns": [{"col": 1, "cells": [{"a": "1:1:1", "c": "□", "u": 7}, {"a": "1:1:2", "c": "□", "u": 8}, {"a": "1:1:3", "c": "□", "u": None}]}]}]}
    assert bt.nonchar_cells_without_card("ws", 42, old_c, ["1:1:1", "1:1:2", "1:1:3"], db=object()) == ["1:1:2"]


def test_pair_hold_keeps_current_char_unless_human_protected():
    """QTW 12-29：分形待点选不换。现字是旧字、新包字在名单里、没有人裁保护 → 保现字；有人裁保护照收；别的字照旧采纳。"""
    def cells(c):
        return c["pages"][0]["columns"][0]["cells"]
    old_c, new_c = _char({1: "清淨"}), _char({1: "清净"})
    rows = bt.cell_table(old_c, _cord({1: "清淨"}), new_c, _cord({1: "清净"}))
    rep = _legacy_merge(old_c, new_c, rows, pair_hold={"淨": frozenset({"净"})})
    assert cells(new_c)[1]["c"] == "淨" and rep["pair_held"]
    old_c, new_c = _char({1: "清淨"}), _char({1: "清净"})
    _legacy_merge(old_c, new_c, rows, protected={"1:1:2": "净"}, pair_hold={"淨": frozenset({"净"})})
    assert cells(new_c)[1]["c"] == "净"
    old_c, new_c = _char({1: "清淨"}), _char({1: "清净"})
    rep = _legacy_merge(old_c, new_c, rows, pair_hold={"淨": frozenset({"凈"})})   # 新字不在名单：照旧
    assert cells(new_c)[1]["c"] == "净" and not rep.get("pair_held")
    old_c, new_c = _char({1: "清淨"}), _char({1: "清净"})
    rep = _legacy_merge(old_c, new_c, rows)                                        # 没有名单：行为不变
    assert cells(new_c)[1]["c"] == "净"


def test_pair_holds_file():
    from guji_manager.ai_hold import pair_holds
    r = pair_holds("995ejelvk0", "061")
    assert r["𬽠"] == frozenset({"變", "𠮓"}) and r["劒"] == frozenset({"劍", "劔"})
    assert pair_holds("99k3i35yww", "061") == {}
