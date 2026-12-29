"""局部改号表（A22 `格号旧到新.tsv`：只列动了的格）改键：表里没列的格不动，`?` 挤出的停放，改号互相交错不撞主键。"""
import sqlite3

import pytest

from guji_manager.ops import cell_rekey as ck

TSV = ("册\t页\t列\t旧格\tsub\t新格\n"
       "vol01\t3\t4\t1\t\t-1\n"
       "vol01\t3\t4\t2\t\t1\n"
       "vol01\t3\t4\t3\t\t2\n"
       "vol01\t3\t4\t21\t\t删\n"
       "vol01\t3\t5\t8\ta\t7\n"
       "vol01\t3\t5\t8\tb\t7\n"
       "vol01\t3\t4\t新增\t\t-2\n"
       "vol02\t9\t1\t1\t\t-1\n")


def _db(path):
    c = sqlite3.connect(path)
    c.executescript("""
    CREATE TABLE sources(source_id TEXT, pipeline_version TEXT);
    CREATE TABLE instances(instance_id TEXT PRIMARY KEY, source_id TEXT, label TEXT, page TEXT, col INT, idx INT,
                           bbox TEXT, updated_at TEXT);
    CREATE TABLE derived(instance_id TEXT);
    CREATE TABLE exemplars(instance_id TEXT, added_at TEXT);
    CREATE TABLE admissions(instance_id TEXT, provenance TEXT, evidence TEXT);
    CREATE TABLE cluster_members(instance_id TEXT);
    CREATE TABLE approx_labels(instance_id TEXT);
    CREATE TABLE pairs(inst_a TEXT, inst_b TEXT);
    CREATE TABLE evictions(instance_id TEXT, char TEXT, reason TEXT, at TEXT);
    """)
    rows = [("vol01:3:4:1", "甲"), ("v2:vol01:3:4:2", "乙"), ("vol01:3:4:3", "丙"), ("vol01:3:4:4", "丁"),  # 4 没列：不动
            ("vol01:3:4:21", "戊"), ("vol01:3:5:8a", "己"), ("vol01:3:5:8b", "庚"), ("vol03:3:4:1", "辛")]
    for iid, ch in rows:
        c.execute("INSERT INTO instances VALUES (?,?,?,?,?,?,?,?)", (iid, "s", ch, "3", 4, 1, "[1,2]", "t0"))
        c.execute("INSERT INTO admissions VALUES (?,?,?)", (iid, "human" if ch == "甲" else "align", None))
        c.execute("INSERT INTO exemplars VALUES (?,?)", (iid, "t0"))
    c.commit()
    c.close()


@pytest.fixture()
def table(tmp_path):
    p = tmp_path / "shift.tsv"
    p.write_text(TSV, encoding="utf-8")
    return p


def test_load_shift_table(table):
    assert ck.is_shift_table(table)
    cm = ck.load_shift_table(table, "vol01")
    assert cm.partial and cm.move["vol01:3:4:2"] == "vol01:3:4:1"
    assert cm.move["vol01:3:5:8a"] == "vol01:3:5:7a" and cm.move["vol01:3:5:8b"] == "vol01:3:5:7b"
    assert "vol01:3:4:21" in cm.deleted
    assert "vol01:3:4:-2" in cm.new_cells and "新增" not in " ".join(cm.move)
    assert cm.lookup("vol01:3:4:4") == ("keep", None)
    with pytest.raises(ValueError):
        ck.load_shift_table(table, "vol99")


def test_dry_run_leaves_unlisted(table, tmp_path):
    db = tmp_path / "g.db"
    _db(db)
    cm = ck.load_shift_table(table, "vol01")
    res = ck.rekey_glyph_db(db, cm, "r1", dry_run=True, note="raise-box-1076")
    acts = {r["old"]: (r["action"], r["new"]) for r in res["rows"]}
    assert "vol01:3:4:4" not in acts and "vol03:3:4:1" not in acts       # 没列的、别册的不碰
    assert acts["vol01:3:4:1"] == ("rekey", "vol01:3:4:-1")
    assert acts["v2:vol01:3:4:2"] == ("rekey", "v2:vol01:3:4:1")          # v2 前缀保留
    assert acts["vol01:3:4:21"][0] == "park" and ":" not in acts["vol01:3:4:21"][1].split("~", 1)[0][2:]
    assert res["summary"]["human"] == 1


def test_apply_interleaved_and_verify(table, tmp_path):
    db = tmp_path / "g.db"
    _db(db)
    cm = ck.load_shift_table(table, "vol01")
    ck.rekey_glyph_db(db, cm, "r1", note="raise-box-1076")
    c = sqlite3.connect(db)
    ids = {r[0]: r[1] for r in c.execute("SELECT instance_id,label FROM instances")}
    assert ids["vol01:3:4:-1"] == "甲" and ids["v2:vol01:3:4:1"] == "乙" and ids["vol01:3:4:2"] == "丙"
    assert ids["vol01:3:4:4"] == "丁" and ids["vol03:3:4:1"] == "辛"
    assert ids["vol01:3:5:7a"] == "己" and ids["vol01:3:5:7b"] == "庚"
    assert c.execute("SELECT idx FROM instances WHERE instance_id='vol01:3:4:-1'").fetchone()[0] == -1
    # 没动的实例：exemplars.added_at 不被碰（否则库指纹全变）
    assert c.execute("SELECT added_at FROM exemplars WHERE instance_id='vol01:3:4:4'").fetchone()[0] == "t0"
    assert c.execute("SELECT count(*) FROM evictions WHERE reason LIKE 'rekey:raise-box-1076:%'").fetchone()[0] == 6
    c.close()
    with pytest.raises(SystemExit):           # 同一册同一批次不能改两遍
        ck.rekey_glyph_db(db, cm, "r1", note="raise-box-1076")


def test_collision_with_unmoved_instance_refused(tmp_path):
    p = tmp_path / "t.tsv"
    p.write_text("册\t页\t列\t旧格\tsub\t新格\nvol01\t3\t4\t5\t\t4\n", encoding="utf-8")
    db = tmp_path / "g.db"
    _db(db)                                   # 库里已有没动的 vol01:3:4:4
    c = sqlite3.connect(db)
    c.execute("INSERT INTO instances VALUES ('vol01:3:4:5','s','壬','3',4,5,NULL,'t0')")
    c.commit()
    with pytest.raises(SystemExit):
        ck.plan_glyph_db(c, ck.load_shift_table(p, "vol01"), "r1")


def test_many_to_one_loads_but_refused_when_both_have_instances(tmp_path):
    p = tmp_path / "t.tsv"
    p.write_text("册\t页\t列\t旧格\tsub\t新格\t新sub\n"
                 "vol01\t3\t4\t7\t\t9\t\nvol01\t3\t4\t8\t\t9\t\nvol01\t3\t5\t8\t\t7\ta\n", encoding="utf-8")
    cm = ck.load_shift_table(p, "vol01")
    assert cm.move["vol01:3:5:8"] == "vol01:3:5:7a"                         # 新sub
    assert cm.many_to_one == {"vol01:3:4:9": ["vol01:3:4:7", "vol01:3:4:8"]}
    db = tmp_path / "g.db"
    _db(db)
    c = sqlite3.connect(db)
    for k in ("vol01:3:4:7", "vol01:3:4:8"):
        c.execute("INSERT INTO instances VALUES (?,?,?,?,?,?,?,?)", (k, "s", "壬", "3", 4, 7, None, "t0"))
    c.commit()
    with pytest.raises(SystemExit):
        ck.plan_glyph_db(c, cm, "r1")


def test_shift_table_col_change_new_cell_and_u_check(tmp_path):
    """新格写「列:格」：列号也改；改键前按 u 核是同一个字格，对不上整表拒（12-28 三国志 14 孤儿字形例子）。"""
    from guji_manager.uid.ledger import Ledger, make_line
    p = tmp_path / "t.tsv"
    p.write_text("册\t页\t列\t旧格\tsub\t新格\n14\t112\t5\t11\t\t6:11\n14\t125\t1\t3\t\t2:3\n", encoding="utf-8")
    cm = ck.load_shift_table(p, "14")
    assert cm.move == {"14:112:5:11": "14:112:6:11", "14:125:1:3": "14:125:2:3"}
    assert cm.col_changed == set(cm.move)
    led = Ledger("14", tmp_path, [make_line("14", 112, "s1", {"14:112:5:11": 26350}),
                                 make_line("14", 112, "s2", {"14:112:6:11": 26350}),
                                 make_line("14", 125, "s1", {"14:125:1:3": 28667}),
                                 make_line("14", 125, "s2", {"14:125:2:3": 99999})])
    probs = ck.check_same_u(cm, led)
    assert len(probs) == 1 and "125" in probs[0] and "不是同一个字格" in probs[0]
    assert ck.check_same_u(cm, None) and "读不到" in ck.check_same_u(cm, None)[0]


def test_page_offset_table_checks_u_and_box_per_cell_and_skips_bad_page(tmp_path):
    """按页列号偏移（册 页 列偏移）：每格核旧格最后 u＝新格现行 u 且框 IoU≥0.5；同页任一格对不上整页不写（点名），别的页照改。"""
    from guji_manager.uid.ledger import Ledger, make_line
    p = tmp_path / "off.tsv"
    p.write_text("册\\t页\\t列偏移\\n14\\t2\\t1\\n14\\t3\\t1\\n".replace("\\t", "\t").replace("\\n", "\n"), encoding="utf-8")
    assert ck.is_offset_table(p) and ck.load_offset_table(p, "14") == {2: 1, 3: 1}
    b = [10, 10, 20, 20]
    led = Ledger("14", tmp_path, [
        make_line("14", 2, "s1", {"14:2:1:1": 5, "14:2:1:2": 6}, boxes={"14:2:1:1": b, "14:2:1:2": b}),
        make_line("14", 2, "s2", {"14:2:2:1": 5, "14:2:2:2": 6}, boxes={"14:2:2:1": b, "14:2:2:2": b}),
        make_line("14", 3, "s1", {"14:3:1:1": 7, "14:3:1:2": 8}, boxes={"14:3:1:1": b, "14:3:1:2": b}),
        make_line("14", 3, "s2", {"14:3:2:1": 7, "14:3:2:2": 99}, boxes={"14:3:2:1": b, "14:3:2:2": b}),     # 第 2 格 u 对不上
    ])
    keys = ["14:2:1:1", "14:2:1:2", "14:3:1:1", "14:3:1:2", "14:9:1:1"]
    cm, bad = ck.build_offset_map("14", {2: 1, 3: 1}, keys, led)
    assert cm.move == {"14:2:1:1": "14:2:2:1", "14:2:1:2": "14:2:2:2"}            # 第 3 页整页不写
    assert list(bad) == [3] and "不是同一个字格" in bad[3][0]
    far = Ledger("14", tmp_path, [make_line("14", 2, "s1", {"14:2:1:1": 5}, boxes={"14:2:1:1": b}),
                                  make_line("14", 2, "s2", {"14:2:2:1": 5}, boxes={"14:2:2:1": [300, 300, 20, 20]})])
    assert "框对不上" in ck.build_offset_map("14", {2: 1}, ["14:2:1:1"], far)[1][2][0]
    assert ck.build_offset_map("14", {2: 1}, ["14:2:1:1"], None)[1][2][0].startswith("读不到")


def test_u_check_uses_full_history_so_advance_order_does_not_matter(tmp_path):
    """三国志 02:77：先标 main、账已 advance、再 rekey。旧格 2:77:5:15 在 advance 之后的行里被别的 u 占了（u16771），
    旧格当时的字是 u16793（新格 6:15 现行）；只取旧格最后一行的 u 会误报对不上。看全史：旧格用过的 u 里有新格现行 u 就是同一个字格。"""
    from guji_manager.uid.ledger import Ledger, make_line
    p = tmp_path / "t.tsv"
    p.write_text("册\t页\t列\t旧格\tsub\t新格\n14\t77\t5\t15\t\t6:15\n", encoding="utf-8")
    cm = ck.load_shift_table(p, "14")
    b = [10, 10, 20, 20]
    before = make_line("14", 77, "s1", {"14:77:5:15": 16793}, boxes={"14:77:5:15": b})
    after = make_line("14", 77, "s2", {"14:77:5:15": 16771, "14:77:6:15": 16793}, boxes={"14:77:5:15": [300, 300, 20, 20], "14:77:6:15": b})
    # 旧格先后被 u16793、u16771 两个 u 用过＝歧义（GM4 12-28 反例：实例属于哪个 u 键分不出，可能把一个字的刻例挂到另一个字上）：
    # 键改键核 u 单列、整表拒；页偏移工具整页不写，只有页清单点名（allow_pages）且框 IoU 过才写
    ambig = ck.check_same_u(cm, Ledger("14", tmp_path, [before, after]))
    assert len(ambig) == 1 and "歧义" in ambig[0]
    cm2, bad = ck.build_offset_map("14", {77: 1}, ["14:77:5:15"], Ledger("14", tmp_path, [before, after]))
    assert not cm2.move and "歧义" in bad[77][0]
    # 点名后还要实例自带框证明：没有实例框只列单子；框对目标 u 行 IoU≥0.5 且对现占用者 <0.5 才写
    cm3, bad3 = ck.build_offset_map("14", {77: 1}, ["14:77:5:15"], Ledger("14", tmp_path, [before, after]), allow_pages={77})
    assert not cm3.move and "无实例框" in bad3[77][0]
    ok = ck.build_offset_map("14", {77: 1}, ["14:77:5:15"], Ledger("14", tmp_path, [before, after]), allow_pages={77}, inst_boxes={"14:77:5:15": b})
    assert ok[0].move == {"14:77:5:15": "14:77:6:15"} and not ok[1]
    occupant = ck.build_offset_map("14", {77: 1}, ["14:77:5:15"], Ledger("14", tmp_path, [before, after]), allow_pages={77}, inst_boxes={"14:77:5:15": [300, 300, 20, 20]})
    assert not occupant[0].move and "框证明不过" in occupant[1][77][0]       # 实例框落在现占用者那格＝它属于占用者，不写
    far = make_line("14", 77, "s2", {"14:77:5:15": 16771, "14:77:6:15": 16793}, boxes={"14:77:6:15": [300, 300, 20, 20]})
    assert "框对不上" in ck.build_offset_map("14", {77: 1}, ["14:77:5:15"], Ledger("14", tmp_path, [before, far]), allow_pages={77}, inst_boxes={"14:77:5:15": b})[1][77][0]   # 点名了框也要对得上
    # 旧格只用过一个 u（没歧义）：先 advance 再 rekey、先 rekey 再 advance 结果一样，不用点名
    one = make_line("14", 77, "s2", {"14:77:6:15": 16793}, boxes={"14:77:6:15": b})
    assert ck.check_same_u(cm, Ledger("14", tmp_path, [before, one])) == []
    assert ck.build_offset_map("14", {77: 1}, ["14:77:5:15"], Ledger("14", tmp_path, [before, one]))[0].move == {"14:77:5:15": "14:77:6:15"}
    wrong = make_line("14", 77, "s2", {"14:77:5:15": 16771, "14:77:6:15": 99999}, boxes={"14:77:5:15": b, "14:77:6:15": b})
    assert "不是同一个字格" in ck.check_same_u(cm, Ledger("14", tmp_path, [before, wrong]))[0]  # 旧格从没用过新格的 u：照拒


def test_plan_by_admission_time_finds_u_then_current_cell(tmp_path):
    """按入库时间认 u（0.8.208）：入库时刻之前账里该格的 u＝实例的 u，改到这个 u 现在所在的格；没有入库前账行／u 已退役的列 unproven；格没动不改。"""
    from guji_manager.uid.ledger import Ledger, make_line
    l1 = make_line("14", 77, "s1", {"14:77:1:3": 10, "14:77:1:4": 11, "14:77:1:5": 12}); l1["ts"] = "2026-12-12T10:00:00Z"
    l2 = make_line("14", 77, "s2", {"14:77:2:4": 10, "14:77:1:4": 11, "14:77:9:9": 99}); l2["ts"] = "2026-12-28T10:00:00Z"
    led = Ledger("14", tmp_path, [l1, l2])
    adm = {"14:77:1:3": "2026-12-14T23:00:00+00:00", "14:77:1:4": "2026-12-14T23:00:00+00:00", "14:77:1:5": "2026-12-14T23:00:00+00:00",
           "14:77:1:6": "2026-12-14T23:00:00+00:00", "14:78:1:1": "2026-12-14T23:00:00+00:00"}
    cm, notes, unp = ck.plan_by_admission("14", {77}, adm, led)
    assert cm.move == {"14:77:1:3": "14:77:2:4"} and cm.col_changed == {"14:77:1:3"}      # 1:4 没动不改；78 页不在页清单
    assert {x["key"] for x in unp} == {"14:77:1:5", "14:77:1:6"}                          # 1:5 的 u12 已不在现行账；1:6 入库前账里没这格
    early = {"14:77:1:3": "2026-12-01T00:00:00+00:00"}
    assert ck.plan_by_admission("14", {77}, early, led)[2][0]["why"].startswith("入库时刻之前")


def test_plan_bbox_backfill_only_proven(tmp_path, monkeypatch):
    """旧实例补页图框：u 推得出、页图没换（框 IoU≥0.9）、产物读得到才给框；框变了／u 已退役／产物读不到都保持空并写原因。"""
    from guji_manager.uid.ledger import Ledger, make_line
    import guji_manager.cell_box_gate as cb
    b = [100, 100, 20, 20]
    l1 = make_line("14", 77, "s1", {"14:77:1:3": 10, "14:77:1:4": 11, "14:77:1:5": 12}, boxes={"14:77:1:3": b, "14:77:1:4": b, "14:77:1:5": b}); l1["ts"] = "2026-12-12T10:00:00Z"
    l2 = make_line("14", 77, "s2", {"14:77:2:4": 10, "14:77:1:4": 11}, boxes={"14:77:2:4": b, "14:77:1:4": [300, 300, 20, 20]}); l2["ts"] = "2026-12-28T10:00:00Z"
    led = Ledger("14", tmp_path, [l1, l2])
    monkeypatch.setattr(cb, "pack_box", lambda root, page, col, slot, sub="": [1.0, 2.0, 3.0, 4.0] if (col, slot) == (2, 4) else None)
    at = "2026-12-14T23:00:00+00:00"
    ok, unp = ck.plan_bbox_backfill("14", {77}, {"14:77:1:3": at, "14:77:1:4": at, "14:77:1:5": at}, led, tmp_path)
    assert [(x["key"], x["new"], x["bbox"]) for x in ok] == [("14:77:1:3", "14:77:2:4", [1.0, 2.0, 3.0, 4.0])]
    why = {x["key"]: x["why"] for x in unp}
    assert "页图换过" in why["14:77:1:4"] and "不在现行账" in why["14:77:1:5"]
