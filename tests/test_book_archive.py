"""整本归档（12-30）：导出→读回核对→删→恢复，行数与哈希一致；归档被改坏要拒恢复；两本书互不牵连。"""
import json
import sqlite3
from pathlib import Path

import pytest

from guji_manager.datastore import book_archive as ba

SCHEMA = Path(ba.__file__).parent / "schema_d1.sql"


def _db():
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    for ws in ("w1", "w2"):
        con.execute("INSERT INTO workspaces (ws, dir, src_path, raw, rev) VALUES (?,?,?,?,1)", (ws, ws, "workspace.yaml", "{}"))
        for i in range(3):
            con.execute("INSERT INTO pending_items (ws, src_path, src_line, item_id, book, vol, cell, state, raw, rev, at) VALUES (?,?,?,?,?,?,?,?,?,1,?)",
                        (ws, f"feedback/lists/pending/b/01.items.jsonl", i + 1, f"pi{i}", "b", "01", f"1:2:{i}", "open", '{"u":%d}' % i, "2026-12-01T00:00:00Z"))
        con.execute("INSERT INTO glyph_sources (ws, source_id, edition_tag, created_at, src_path, src_line, raw, rev) VALUES (?,?,?,?,?,?,?,1)", (ws, "s", "e", "t", "p", 1, "{}"))
        con.execute("INSERT INTO glyph_instances (ws, instance_id, source_id, page, col, idx, ink_ratio, width, updated_at, src_path, src_line, raw, rev) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1)",
                    (ws, "g1", "s", "1", 1, 1, 0.5, 121.0, "t", "p", 1, "{}"))
        for t, k in (("web_inbox", "reader"), ("discuss_reply", None)):
            pass
    con.executescript("""CREATE TABLE IF NOT EXISTS web_inbox (kind TEXT NOT NULL, key TEXT NOT NULL, book TEXT NOT NULL DEFAULT '', value TEXT NOT NULL, ts INTEGER NOT NULL, seq INTEGER NOT NULL, PRIMARY KEY (kind, key));""")
    con.executemany("INSERT INTO web_inbox (kind, key, book, value, ts, seq) VALUES ('thread', ?, ?, '{}', 1, ?)", [("k1", "b", 1), ("k2", "b", 2), ("k3", "other", 3)])
    con.commit()
    return con


def _n(con, t, ws):
    return con.execute(f'SELECT count(*) FROM "{t}" WHERE ws=?', [ws]).fetchone()[0]


def test_round_trip(tmp_path):
    con, store = _db(), ba.DirStore(str(tmp_path))
    man = ba.export_book(con, "w1", store, "a/w1", books=["b"])
    assert man["web_inbox"]["rows"] == 2
    assert man["pending_items"]["rows"] == 3 and man["glyph_instances"]["rows"] == 1
    assert "pending_live" not in man and "changes" not in man
    assert set(ba.verify_archive(store, "a/w1").values()) == {"ok"}
    ba.delete_book(con, "w1", ["b"], keep_feedback=False)
    assert con.execute("select count(*) from web_inbox").fetchone()[0] == 1      # 别的书的回帖不动
    assert _n(con, "pending_items", "w1") == 0 and _n(con, "pending_live", "w1") == 0
    assert _n(con, "pending_items", "w2") == 3 and _n(con, "pending_live", "w2") == 3   # 别的书不动
    res = ba.restore_book(con, store, "a/w1")
    assert set(res.values()) == {"ok"}, res
    assert _n(con, "pending_items", "w1") == 3 and _n(con, "pending_live", "w1") == 3     # 派生表自动重建
    assert set(ba.restore_book(con, store, "a/w1").values()) == {"ok"}                     # 可重复跑


def test_tampered_archive_refused(tmp_path):
    con, store = _db(), ba.DirStore(str(tmp_path))
    ba.export_book(con, "w1", store, "a/w1")
    p = tmp_path / "a/w1/pending_items.jsonl.gz"
    p.write_bytes(p.read_bytes()[:-8] + b"\0" * 8)
    assert ba.verify_archive(store, "a/w1")["pending_items"] != "ok"
    with pytest.raises(Exception):
        ba.restore_book(con, store, "a/w1")


def test_keep_feedback(tmp_path):
    """有读者意见／讨论的条目和读者回帖留下，其余删；恢复后与归档一致。"""
    con, store = _db(), ba.DirStore(str(tmp_path))
    td = ("INSERT INTO text_decision (ws, id, book, unit, kind, value, item, level, submitted_by, ts) VALUES ('w1',?,'b','cell','confirm','己',?,?,'t','2026-12-01T00:00:00Z')")
    con.execute(td, ("d1", "pi0", "reader"))     # 读者票 → 留条目 pi0
    con.execute(td, ("d2", "pi1", "human"))      # 人裁 → 删
    con.execute(td, ("d3", None, "reader"))      # 读者票无条目 → 留
    con.execute("UPDATE web_inbox SET key = 'tv:b:x:item~pi_0123456789ab:m' WHERE key = 'k1'")
    con.commit()
    ba.export_book(con, "w1", store, "a", books=["b"])
    n = ba.delete_book(con, "w1", ["b"])
    left = lambda t: con.execute(f"select count(*) from {t} where ws='w1'").fetchone()[0]
    assert left("pending_items") == 1 and left("text_decision") == 2 and left("workspaces") == 1 and left("glyph_instances") == 0
    assert con.execute("select count(*) from web_inbox where book='b'").fetchone()[0] == 2
    assert con.execute("select count(*) from pending_live where ws='w1'").fetchone()[0] == 1
    assert set(ba.restore_book(con, store, "a").values()) == {"ok"}


def test_backup_to_repo(tmp_path):
    """导出后备份进书仓：文件、manifest、README 在 archive/central-db-<日期>/，哈希核对，提交一次。"""
    import subprocess
    con, exp, repo = _db(), tmp_path / "exp", tmp_path / "repo"
    ba.export_book(con, "w1", ba.DirStore(str(exp)), "", books=["b"])
    repo.mkdir()
    for a in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"], ["commit", "-q", "--allow-empty", "-m", "init"]):
        subprocess.run(["git", "-C", str(repo), *a], check=True)
    r = ba.backup_to_repo(str(exp), str(repo), date="20261231")
    d = repo / "archive" / "central-db-20261231"
    assert r["commit"] and not r["pushed"] and (d / "pending_items.jsonl.gz").exists() and (d / "README.md").exists()
    assert "glyph_instances" not in json.loads((d / "manifest.json").read_text())
    assert ba.backup_to_repo(str(exp), str(repo), date="20261231")["commit"] is None   # 重复跑不再提交


def test_borrowers_of_reads_glyph_lib_borrow():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE workspaces (ws TEXT, raw TEXT)")
    y = "id: {w}\nglyph_lib:\n  borrow:\n    - {{from: 995ejelvk0, scope: human}}\n    - {{from: {b}, scope: human}}\n"
    con.executemany("INSERT INTO workspaces VALUES (?, ?)", [
        ("98y4ks162q", y.format(w="98y4ks162q", b="96mid1ogzk")),
        ("988g3f0wsu", "id: 988g3f0wsu\nglyph_lib:\n  borrow:\n    - 96mid1ogzk\n"),        # 裸字符串写法
        ("988g25ri0x", y.format(w="988g25ri0x", b="glyphlib-wyg-v1")),
        ("96mid1ogzk", y.format(w="96mid1ogzk", b="x")),                                 # 自己不算
        ("988g6pbuo3", "id: 988g6pbuo3\nglyph_lib:\n  borrow:\n    - {from: siku-zongmu, scope: human+auto}\n"),   # 旧名
        ("bad", "glyph_lib: [unclosed"),
    ])
    got = ba.borrowers_of(con, "96mid1ogzk")
    assert sorted(x["ws"] for x in got) == ["988g3f0wsu", "988g6pbuo3", "98y4ks162q"]
    assert {x["ws"]: x["scope"] for x in got} == {"988g3f0wsu": "all", "98y4ks162q": "human", "988g6pbuo3": "human+auto"}
    assert ba.borrowers_of(con, "nobody") == []


def test_keep_items_reads_feedback_after_web_inbox_move():
    """01-01 Worker v0.2.14：tv 表态搬到 feedback（原键在 extra.key）；web_inbox 里没有了，含 item~pi_ 的条目照样要留。"""
    con = _db()
    con.execute("DELETE FROM web_inbox WHERE kind = 'thread'")
    con.execute("CREATE TABLE feedback (id TEXT PRIMARY KEY, subtype TEXT, extra TEXT)")
    con.executemany("INSERT INTO feedback VALUES (?,?,?)", [
        ("f1", "fix:target", '{"key": "tv:b:53:item~pi_1426faff3c18:KPMPK8HK", "value": {}}'),
        ("f2", "fix:char", '{"key": "cf:b:01:1.5.3:30:5:1:abc", "value": {}}'),            # 不是条目票
        ("f3", "bug", '{"key": "tv:b:53:item~pi_ffffffffffff:x"}')])                        # 不是 fix:*
    assert ba.keep_items(con, "w1", ["b"]) == {"pi_1426faff3c18"}


def test_keep_items_real_connection_shapes(monkeypatch):
    """真库连接把 feedback.extra 读回 dict（CV0 复核）；tm 回帖的 discuss_reply.ref_id 是 item~pi_…，也要留。"""
    con = _db()
    con.execute("DELETE FROM web_inbox WHERE kind = 'thread'")
    con.execute("CREATE TABLE feedback (id TEXT PRIMARY KEY, subtype TEXT, extra TEXT)")
    con.execute("INSERT INTO feedback VALUES ('f1','fix:target','{\"key\": \"tv:b:53:item~pi_1426faff3c18:K\"}')")
    con.execute("CREATE TABLE IF NOT EXISTS discuss_reply (book TEXT, ref_kind TEXT, ref_id TEXT)")
    con.executemany("INSERT INTO discuss_reply VALUES ('b','span',?)", [("item~pi_aaaaaaaaaaaa",), ("char~1:2:3~~",), ("pi_bbbbbbbbbbbb",)])
    real_q = ba._q

    def q_dict(c, sql, args=()):
        rows = real_q(c, sql, args)
        if "FROM feedback" in sql:
            import json
            return [(json.loads(r[0]),) for r in rows]      # 模拟真连接：JSON 列读回 dict
        return rows
    monkeypatch.setattr(ba, "_q", q_dict)
    assert ba.keep_items(con, "w1", ["b"]) == {"pi_1426faff3c18", "pi_aaaaaaaaaaaa", "pi_bbbbbbbbbbbb"}


class _ByName:
    """像 D1 Worker 那样按列名收成字典再还原的连接：同名列只剩一个。"""
    def __init__(self, con):
        self.con = con

    def execute(self, sql, args=()):
        cur = self.con.execute(sql, args)
        names = [d[0] for d in cur.description or []]
        rows = [tuple({k: v for k, v in zip(names, r)}.values()) for r in cur.fetchall()]

        class C:
            fetchall = staticmethod(lambda: rows)
        return C


def _void(con, n=3):
    con.execute("CREATE TABLE decision_void_log (seq INTEGER PRIMARY KEY AUTOINCREMENT, ws TEXT, id TEXT, row_json TEXT, void_by TEXT,"     # 表由 Worker 建
                " reason TEXT, void_batch TEXT, at TEXT, restored_at TEXT)")
    con.executemany("INSERT INTO decision_void_log (ws, id, row_json, void_by, reason, void_batch, at) VALUES ('w1', ?, '{}', 'x', 'r', 'b', 't')",
                    [(f"e{i}",) for i in range(n)])


def test_integer_pk_column_survives_by_name_rows(tmp_path):
    """有 INTEGER PRIMARY KEY 的表：裸 rowid 与那一列同名，按名收行会少一格（12-31 殿本 decision_void_log 少了 seq）。"""
    con, store = _db(), ba.DirStore(str(tmp_path))
    _void(con)
    man = ba.export_book(_ByName(con), "w1", store, "a/w1", books=["b"])
    _, lines = ba._read_gz(store, "a/w1/decision_void_log.jsonl.gz")
    assert len(json.loads(lines[0])) == len(man["decision_void_log"]["cols"])


def test_old_archive_missing_pk_restores_once(tmp_path, monkeypatch):
    con, store = _db(), ba.DirStore(str(tmp_path))
    _void(con)
    real = ba._cols
    monkeypatch.setattr(ba, "_cols", lambda c, t: [x for x in real(c, t) if not (t == "decision_void_log" and x == "seq")])
    ba.export_book(con, "w1", store, "a/w1", books=["b"])
    monkeypatch.undo()
    f = tmp_path / "a/w1/manifest.json"                               # 旧归档：行里少一列、manifest 照写全列
    man = json.loads(f.read_text())
    man["decision_void_log"]["cols"] = real(con, "decision_void_log")
    f.write_text(json.dumps(man))
    con.execute("DELETE FROM decision_void_log")
    for _ in range(2):                                                # 重复跑不重复插
        assert set(ba.restore_book(con, store, "a/w1").values()) == {"ok"}
        assert [r[0] for r in con.execute("SELECT id FROM decision_void_log ORDER BY seq")] == ["e0", "e1", "e2"]
    con.execute("DELETE FROM decision_void_log WHERE id = 'e1'")
    with pytest.raises(ValueError, match="不恢复"):
        ba.restore_book(con, store, "a/w1")
