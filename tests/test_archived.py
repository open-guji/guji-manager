"""整本归档的书，定时任务自动跳过（用户 12-30「让收票任务直到看到归档就不看了」）；登记撤了自动恢复。"""
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import collect_gate as G  # noqa: E402
import land_web_loop as L  # noqa: E402

from guji_manager.datastore import archived as A  # noqa: E402
from guji_manager.datastore import book_archive as ba  # noqa: E402

AT = "2026-12-31T00:20:00Z"
ARCH_DDL = "CREATE TABLE archived_book (ws TEXT, book TEXT, archived_at TEXT, archive_uri TEXT, manifest_sha TEXT, rows INTEGER, note TEXT, PRIMARY KEY (ws, book))"


def _db(ws="w1", book="b1"):
    con = sqlite3.connect(":memory:")
    con.execute(ARCH_DDL)
    con.execute("CREATE TABLE text_decision (ws TEXT, level TEXT, ts TEXT, ingested_at TEXT)")
    con.execute("CREATE TABLE web_inbox (kind TEXT, book TEXT, received_at TEXT)")
    con.execute("INSERT INTO archived_book (ws, book, archived_at) VALUES (?,?,?)", (ws, book, AT))
    return con


def test_load_keys_by_book_and_ws_and_fails_open():
    arch = A.load(_db())
    assert arch["w1"] is arch["b1"] and arch["b1"]["archived_at"] == AT
    assert A.load(sqlite3.connect(":memory:")) == {}          # 没有登记表：当没有归档书照跑


def test_new_tickets_count_only_after_archive(monkeypatch):
    from guji_manager.feedback import web_inbox as WI
    monkeypatch.setattr(WI, "fetch", lambda kind, book="", **kw: ([], 0))      # 接口这里没有改字意见，只数表里的
    con = _db()
    con.executemany("INSERT INTO text_decision VALUES (?,?,?,?)", [
        ("w1", "reader", "2026-12-30T00:00:00Z", "2026-12-30T00:00:01Z"),   # 归档前的不算
        ("w1", "reader", "2026-12-31T01:00:00Z", "2026-12-31T01:00:01Z"),
        ("w1", "reader", "2026-12-31T02:00:00Z", None),                     # 没有入库时间按票面时间
        ("w1", "human", "2026-12-31T02:00:00Z", None),                      # 不是读者票
        ("w2", "reader", "2026-12-31T02:00:00Z", None)])
    con.executemany("INSERT INTO web_inbox VALUES (?,?,?)", [
        ("cellreview", "b1", "2026-12-31T03:00:00.000Z"), ("charfix", "b1", "2026-12-07T00:00:00.000Z"),
        ("thread", "b1", "2026-12-31T03:00:00.000Z")])
    rec = A.load(con)["b1"]
    assert A.new_tickets(rec, con) == 3
    assert "归档后新网站票 3 张" in A.skip_reason(rec, 3)
    assert A.new_tickets(rec, sqlite3.connect(":memory:")) is None


def test_drop_alert_keeps_high_water():
    seen = {}
    assert A.drop_alert(seen, "b1", 3) == "" and seen == {"b1": 3}
    assert "从 3 张变成 1 张" in A.drop_alert(seen, "b1", 1)
    assert A.drop_alert(seen, "b1", 2) and seen == {"b1": 3}   # 回不到原数一直报
    assert A.drop_alert(seen, "b1", None) == "" and A.drop_alert(seen, "b1", 4) == "" and seen == {"b1": 4}


def test_collect_gate_skips_archived_even_when_bypassed(tmp_path, monkeypatch):
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setattr(G, "archived_why", lambda b: "已归档" if b == "b1" else "")
    monkeypatch.setattr(G, "max_seq", lambda b: (_ for _ in ()).throw(AssertionError("不该读票号")))
    G.main(["check", "b1"])
    G.main(["check", "b1", "--bypass"])
    G.main(["check", "b2", "--bypass"])
    assert out.read_text().splitlines() == ["skip=true", "skip=true", "skip=false"]


def test_land_web_skips_archived_and_resumes(monkeypatch, tmp_path, capsys):
    sp = tmp_path / "st.json"
    monkeypatch.setenv("LAND_WEB_STATE", str(sp))
    rec = {"ws": "a", "book": "a", "archived_at": AT}
    arch, count, ran = {"a": rec}, [3], []
    monkeypatch.setattr(L.archived, "load", lambda *x: dict(arch))
    monkeypatch.setattr(L.archived, "new_tickets", lambda r, c=None: count[0])
    monkeypatch.setattr(L, "cursors", lambda: {"a": 5, "b": 7})
    monkeypatch.setattr(L.vol_gate, "fetch_lock", lambda book="": ("状态：已解锁", ""))
    monkeypatch.setattr(L, "one", lambda b, s, t, x=None: (ran.append(b), {"book": b, "rc": 0})[1])
    monkeypatch.setattr(L, "sweep_after", lambda b, r, t=900: None)
    try:
        L.main(["--once"])
        assert ran == ["b"]
        assert "归档后新网站票 3 张" in capsys.readouterr().out
        assert json.loads(sp.read_text(encoding="utf-8"))["_archived"] == {"a": 3}
        monkeypatch.setattr(L, "cursors", lambda: {"b": 7})   # 归档书一张票都不剩、掉出书目：照样数、照样报
        count[0] = 0
        L.main(["--once"])
        assert "归档书新票减少 a" in capsys.readouterr().out
        monkeypatch.setattr(L, "cursors", lambda: {"a": 5, "b": 7})
        ran.clear()
        ran.append("b")
        count[0] = 1
        L.main(["--once", "--books", "a"])                  # 手动点名也不落
        out = capsys.readouterr().out
        assert ran == ["b"] and "归档书新票减少 a" in out
        assert L.gate("a")                                  # 控制台补落走 gate，同样挡
        arch.clear()                                        # 恢复：登记撤了，下一轮照常处理
        L.main(["--once"])
        assert ran == ["b", "a"]
    finally:
        L._ARCHIVED.clear()


def test_restore_removes_registry_row_only_when_verified(tmp_path):
    con = sqlite3.connect(":memory:")
    con.executescript((Path(ba.__file__).parent / "schema_d1.sql").read_text(encoding="utf-8"))
    con.execute("CREATE TABLE IF NOT EXISTS " + ARCH_DDL.split("TABLE ", 1)[1])
    con.execute("INSERT INTO workspaces (ws, dir, src_path, raw, rev) VALUES ('w1','w1','workspace.yaml','{}',1)")
    store = ba.DirStore(str(tmp_path))
    ba.export_book(con, "w1", store, "a")
    con.execute("INSERT INTO archived_book (ws, book, archived_at) VALUES ('w1','w1',?)", (AT,))
    con.execute("INSERT INTO archived_book (ws, book, archived_at) VALUES ('w2','w2',?)", (AT,))
    assert set(ba.restore_book(con, store, "a").values()) == {"ok"}
    assert [r[0] for r in con.execute("SELECT ws FROM archived_book")] == ["w2"]


def test_keep_live_drops_archived_books(monkeypatch, capsys):
    monkeypatch.setattr(A, "load", lambda conn=None: {"b1": {"ws": "b1", "book": "b1", "archived_at": AT}})
    assert A.keep_live(["a", "b1", "c"]) == ["a", "c"]
    assert "已归档，跳过：b1" in capsys.readouterr().err


def test_git_books_skipped_by_gates(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "git_books", lambda conn=None: {"g1"})
    assert G.git_why("g1") and not G.git_why("b2")
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setattr(G, "archived_why", lambda b: "")
    monkeypatch.setattr(G, "max_seq", lambda b: (_ for _ in ()).throw(AssertionError("不该读票号")))
    G.main(["check", "g1", "--bypass"])
    assert out.read_text().splitlines() == ["skip=true"]
    monkeypatch.setattr(L, "_GIT", {"g1"})
    assert L.gate("g1") and L.gate("g1") == A.GIT_SKIP_WHY


def test_new_tickets_charfix_counted_from_api_after_d1_move(monkeypatch):
    """01-01 Worker v0.2.14 把 web_inbox 的 charfix 搬走，表里空了，接口还读得到：数接口，与表里的取大的，不相加。"""
    from guji_manager.feedback import web_inbox as WI
    con = _db()
    rec = A.load(con)["b1"]
    t_after = 1798761600000 + 3_600_000      # 2026-12-31T01:00Z 之后
    rows = [{"key": "cf:b1:1", "ts": t_after, "value": {}}, {"key": "cf:b1:2", "ts": t_after, "value": {}},
            {"key": "cf:b1:3", "ts": 1, "value": {}},                                        # 归档前
            {"key": "cf:b1:4", "ts": t_after, "value": {"deleted": True}}]                   # 墓碑不算
    monkeypatch.setattr(WI, "fetch", lambda kind, book="", **kw: (rows, 0))
    assert A.new_tickets(rec, con) == 2
    con.executemany("INSERT INTO web_inbox VALUES (?,?,?)", [("charfix", "b1", "2026-12-31T03:00:00.000Z")] * 3)
    assert A.new_tickets(rec, con) == 3            # 表里 3 行、接口 2 条：取大，不是 5
    monkeypatch.setattr(WI, "fetch", lambda *a, **k: (_ for _ in ()).throw(SystemExit("down")))
    assert A.new_tickets(rec, con) is None         # 接口读不到：数不出来（不当 0，免得误报票减少）


def test_gate_git_book_prepares_repo_with_token(monkeypatch, tmp_path):
    """配了书仓令牌：git 书不再整本跳过，克隆书仓后把 GUJI_WORKSPACE 指它；下一本非 git 书的 gate 会清掉它。"""
    import os
    from guji_manager.datastore import gitmode
    monkeypatch.setattr(L, "_GIT", {"g1"})
    monkeypatch.setattr(L, "_ARCHIVED", {})
    monkeypatch.setenv("GUJI_WORKSPACE_TOKEN", "t")
    monkeypatch.setenv("GUJI_LAND_WEB_ROOT", str(tmp_path))
    import guji_manager.card_state as CS
    monkeypatch.setattr(CS, "_d1", lambda: object())
    monkeypatch.setattr(CS, "ws_of", lambda db, b: "w1")
    monkeypatch.setattr(CS, "q", lambda db, sql, params=(): [{"dir": "w1-book"}])
    monkeypatch.setattr(gitmode, "clone_or_pull", lambda d, repo: d)
    monkeypatch.setattr(gitmode, "check_push_access", lambda d: None)
    from guji_manager import cli_db
    called = []
    monkeypatch.setattr(cli_db, "git_prepare_workspace", lambda d: called.append(("prepare", d)) or {})
    monkeypatch.delenv("GUJI_WORKSPACE", raising=False)
    assert L.gate("g1") == ""
    assert [c[0] for c in called] == ["prepare"]
    assert os.environ["GUJI_WORKSPACE"] == str(tmp_path / "repos" / "w1-book")
    assert L.gate("other") == ""
    assert "GUJI_WORKSPACE" not in os.environ
    monkeypatch.setattr(gitmode, "check_push_access", lambda d: (_ for _ in ()).throw(gitmode.GitModeError("403")))
    assert "书仓准备失败" in L.gate("g1")
    assert "GUJI_WORKSPACE" not in os.environ


def test_git_books_knows_both_names():
    class C:
        def execute(self, *_a, **_k):
            class R:
                def fetchall(self_):
                    return [("git_ws:beixing-guben",), ("git_ws:988g1tl8u9",)]
            return R()
    from guji_manager.datastore import archived
    out = archived.git_books(C())
    assert {"beixing-guben", "988g7gsqhd", "988g1tl8u9"} <= out


def test_frozen_lender_reads_manifest_from_repo_when_owner_is_git_book(monkeypatch, tmp_path):
    """快照所在工作区已是书仓书：清单读它的书仓（纳兰词借殿本归档库、快照在全上古文）。"""
    import json
    import pytest
    from guji_manager.datastore import archived, gitmode, workcopy as wc
    calls = []
    monkeypatch.setattr(archived, "git_books", lambda conn=None: {"98y4ks162q"})
    owner, n, digest = wc.FROZEN_LENDERS[wc.WS_ALIAS.get("96mid1ogzk", "96mid1ogzk")]

    def fake_lender(ws, root, paths=()):
        calls.append((ws, paths))
        p = root / f"config/glyph-pack/g{n}/manifest.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"digest": "wrong", "items": []}), encoding="utf-8")
        return "abc"
    monkeypatch.setattr(gitmode, "lender_copy", fake_lender)
    monkeypatch.setattr(wc, "borrowed_root", lambda name, branch: tmp_path / "b" / name)
    with pytest.raises(SystemExit, match="清单对不上"):       # 清单读到了（走的是书仓），digest 不符才停
        wc.frozen_lender_copy(object(), "96mid1ogzk", "main", cache=object())
    assert calls and calls[0][0] == owner
