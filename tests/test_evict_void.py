"""撤例作废：按单恢复被误停的刻例（GM2 12-25，CV0 13:11Z）。"""
import json

import pytest

from guji_manager.ops import evict_void as V

EV = [
    {"instance_id": "v2:a", "char": "曰", "reason": "误停", "at": "2026-12-25T01:00:00Z"},
    {"instance_id": "v2:b", "char": "無", "reason": "误停", "at": "2026-12-25T01:00:00Z"},
]
NOW = "2026-12-25T13:30:00Z"


def row(**k):
    r = {"ws": "W1", "instance_id": "v2:a", "orig_at": "2026-12-25T01:00:00Z", "why": "误停", "by": "KX"}
    r.update(k)
    return r


def test_plan_only_listed_rows_and_keeps_originals():
    adds = V.plan([row()], EV, "W1", now=NOW)
    assert [a["instance_id"] for a in adds] == ["v2:a"] and adds[0]["at"] == NOW and "restored" in adds[0]["reason"]
    # 单外的 v2:b 没有作废记录：闸里仍算撤着
    allrows = EV + adds
    got = V.voided_instances([(e["instance_id"], e["at"], e["reason"]) for e in allrows])
    assert got == {"v2:a"}


@pytest.mark.parametrize("field", ["why", "by", "orig_at", "instance_id", "ws"])
def test_missing_field_refuses_whole_batch(field):
    with pytest.raises(V.VoidSheetRefused):
        V.plan([row(), {**row(instance_id="v2:b"), field: ""}], EV, "W1", now=NOW)


def test_any_mismatch_refuses_whole_batch():
    with pytest.raises(V.VoidSheetRefused):
        V.plan([row(), row(instance_id="v2:b", orig_at="2026-12-24T00:00:00Z")], EV, "W1", now=NOW)   # 原撤例时间对不上
    with pytest.raises(V.VoidSheetRefused):
        V.plan([row(), row(instance_id="v2:zz")], EV, "W1", now=NOW)                                  # 没有这条撤例
    with pytest.raises(V.VoidSheetRefused):
        V.plan([row(), row()], EV, "W1", now=NOW)                                                      # 单上重复


def test_same_instance_other_book_not_mixed():
    """同刻例号不同书：单上 ws 与 --ws 不同整批拒；作废判定也只看传进来的这一书的撤例行。"""
    with pytest.raises(V.VoidSheetRefused):
        V.plan([row(ws="W2")], EV, "W1", now=NOW)
    w1 = EV + V.plan([row()], EV, "W1", now=NOW)
    w2 = [("v2:a", "2026-12-25T01:00:00Z", "误停")]                 # 另一本书里同号 v2:a 的撤例行，没作废
    assert V.voided_instances([(e["instance_id"], e["at"], e["reason"]) for e in w1]) == {"v2:a"}
    assert V.voided_instances(w2) == set()


def test_already_voided_or_not_latest_refused():
    done = EV + V.plan([row()], EV, "W1", now=NOW)
    with pytest.raises(V.VoidSheetRefused):
        V.plan([row()], done, "W1", now="2026-12-25T14:00:00Z")
    later = EV + [{"instance_id": "v2:a", "char": "曰", "reason": "又撤", "at": "2026-12-25T02:00:00Z"}]
    with pytest.raises(V.VoidSheetRefused):
        V.plan([row()], later, "W1", now=NOW)


def test_void_pointing_to_missing_original_not_exempt():
    fake = [("v2:a", "2026-12-25T13:00:00Z", V.make_reason("2026-01-01T00:00:00Z", "x", "y"))]
    assert V.voided_instances(fake) == set()


def test_apply_backup_readback_and_originals_untouched(tmp_path):
    p = tmp_path / "evictions.jsonl"
    p.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in EV), encoding="utf-8")
    before = p.read_text(encoding="utf-8")
    adds = V.plan([row()], V.read_evictions(p), "W1", now=NOW)
    res = V.apply(tmp_path, adds, tmp_path / "bak")
    assert res["written"] == 1 and open(res["backup"], encoding="utf-8").read() == before
    assert p.read_text(encoding="utf-8").startswith(before)
    assert len(V.read_evictions(p)) == 3


def test_cli_dry_run_writes_nothing(tmp_path, capsys):
    p = tmp_path / "evictions.jsonl"
    p.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in EV), encoding="utf-8")
    sheet = tmp_path / "s.tsv"
    sheet.write_text("ws\tinstance_id\torig_at\twhy\tby\nW1\tv2:a\t2026-12-25T01:00:00Z\t误停\tKX\n", encoding="utf-8")
    before = p.read_text(encoding="utf-8")
    assert V.main(["--store", str(tmp_path), "--ws", "W1", "--sheet", str(sheet)]) == 0
    assert p.read_text(encoding="utf-8") == before and "干跑" in capsys.readouterr().out
    bad = tmp_path / "b.tsv"
    bad.write_text("ws\tinstance_id\torig_at\twhy\tby\nW1\tv2:a\t2026-12-25T01:00:00Z\t\tKX\n", encoding="utf-8")
    assert V.main(["--store", str(tmp_path), "--ws", "W1", "--sheet", str(bad), "--apply"]) == 2
    assert p.read_text(encoding="utf-8") == before


def test_void_must_point_at_real_eviction_not_another_void_row():
    """作废记录指向另一条作废记录（链式／互指）不算：目标必须是真撤例行（GM2 12-25 复审）。"""
    from guji_manager.ops.evict_void import make_reason, voided_instances
    real = ("i1", "20261220000000", "wrong")
    v1 = ("i1", "20261222000000", make_reason("20261220000000", "x", "y"))
    assert voided_instances([real, v1]) == {"i1"}
    v2 = ("i1", "20261224000000", make_reason("20261222000000", "x", "y"))          # 指向 v1（作废记录）
    assert voided_instances([real, v1, v2]) == set()
    assert voided_instances([("i1", "20261224000000", make_reason("20261299000000", "x", "y"))]) == set()   # 指向不存在的行


def test_cli_writes_glyph_db_and_survives_reexport(tmp_path):
    """作废→（push 按 glyph.db 重导 store）→读回：作废记录仍在，闸仍认；jsonl 与 glyph.db 对账一致（GM2 12-25）。"""
    from guji_manager.ops import glyph_export as GE
    from open_guji_cv.clustering.glyph_db import GlyphDB
    out = tmp_path / "output"
    store = out / "glyph_store"
    store.mkdir(parents=True)
    db = GlyphDB(out / "glyph.db")
    db.conn.execute("INSERT INTO evictions (instance_id, char, reason, at) VALUES (?,?,?,?)",
                    ("v2:a", "曰", "误停", "2026-12-25T01:00:00Z"))
    db.conn.commit()
    GE.export_store(db, store)                         # 先导出一次，jsonl 与 db 一致
    sheet = tmp_path / "s.tsv"
    sheet.write_text("ws\tinstance_id\torig_at\twhy\tby\nW1\tv2:a\t2026-12-25T01:00:00Z\t误停\tKX\n", encoding="utf-8")
    db.conn.close()
    assert V.main(["--store", str(store), "--ws", "W1", "--sheet", str(sheet), "--apply"]) == 0
    assert V.reconcile(store, out / "glyph.db") == []
    db2 = GlyphDB(out / "glyph.db")                    # 模拟 push：按 glyph.db 重导 store（会冲掉只追加的 jsonl）
    GE.export_store(db2, store)
    rows = V.read_evictions(store / "evictions.jsonl")
    assert V.voided_instances([(e["instance_id"], e["at"], e["reason"]) for e in rows]) == {"v2:a"}
    assert V.reconcile(store, out / "glyph.db") == []
    # 反例：只写 jsonl（老做法）重导后就没了
    db2.conn.execute("DELETE FROM evictions WHERE reason LIKE 'restored%'")
    db2.conn.commit()
    GE.export_store(db2, store)
    rows = V.read_evictions(store / "evictions.jsonl")
    assert V.voided_instances([(e["instance_id"], e["at"], e["reason"]) for e in rows]) == set()
