"""progress-sync 每册待审数与最后变更时间：有 pending_vol_at＋pending_live 时读两张小表，与旧口径（扫视图 pending_current）逐册一致（12-21）。"""
import random
import sqlite3
from importlib.resources import files

from guji_manager.progress_sync import vol_pending


def _db():
    db = sqlite3.connect(":memory:")
    db.executescript(files("guji_manager.datastore").joinpath("schema_d1.sql").read_text(encoding="utf-8"))
    db.execute("PRAGMA foreign_keys=OFF")
    return db


def test_vol_pending_small_tables_match_view():
    db = _db()
    rnd, line = random.Random(20261221), {}
    for i in range(3000):
        ws, b, v = rnd.choice(["w1", "w2"]), rnd.choice(["b1", "b2"]), rnd.choice(["001", "01", "002"])
        p = f"{b}/{v}.items.jsonl"
        line[(ws, p)] = line.get((ws, p), 0) + 1
        db.execute("INSERT INTO pending_items (ws, src_path, src_line, item_id, book, vol, cell, state, at, recheck, raw, rev) "
                   "VALUES (?,?,?,?,?,?,'c',?,?,0,'{}',1)",
                   (ws, p, line[(ws, p)], f"pi_{rnd.randint(1, 200)}", b, v,
                    rnd.choice(["open", "closed", "resolved", "withdrawn"]), f"t{i:05d}"))
    # 全关的一册：open 0、时间仍在
    db.execute("INSERT INTO pending_items (ws, src_path, src_line, item_id, book, vol, cell, state, at, recheck, raw, rev) "
               "VALUES ('w1', 'b3/001.items.jsonl', 1, 'pi_z', 'b3', '001', 'c', 'closed', 't99999', 0, '{}', 1)")
    new = sorted(tuple(r) for r in vol_pending(db))
    assert ("b3", "001", 0, "t99999") in new
    db.execute("DROP TABLE pending_vol_at")      # 旧库：退回视图
    assert sorted(tuple(r) for r in vol_pending(db)) == new


def test_find_stale_board_pending_without_live_rows():
    """看板写着待审数而条目表没有这册任何行（旧口径残留）→ 也要补成 0，不能因 live 缺失就跳过。"""
    from guji_manager import progress_sync as SY
    v = {"book": "b", "vol": "20", "pending_review": 5920, "pending_at": None, "extra": {}}
    other = {("b", "19"): {"open": 3, "at": "t1"}}              # 这部书别的册在条目表里有行＝这部书的条目表读到了
    st = SY.find_stale([v], other, {})
    assert st["lists"] and st["lists"][0]["open"] == 0 and st["lists"][0]["board"] == 5920
    v0 = {**v, "pending_review": 0}
    assert not SY.find_stale([v0], other, {})["lists"]
    # 整部书条目表都没行（可能还没同步）：不补 0，不把真有待审的册清成 0（GM2 复核 12-22）
    assert not SY.find_stale([v], {}, {})["lists"]
    assert not SY.find_stale([v], {("other", "01"): {"open": 1, "at": "t"}}, {})["lists"]
