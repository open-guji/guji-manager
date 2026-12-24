"""待审条目格号校验闸（ZM 12-03 要、GM2 做）：开着的待审条目带的 u 要在身份账里、且格号现指这个 u。

复现 12-02 殿本 38:66 那次：land 带着没入账的切分开了待审（u 超 u_max、或格号与 u 错一格）→ 推库、land --apply 都拒。
没带 u 的条目（殿本无 u 四格，挂 bbox）、非 open 的条目、没账的册不拦；库里已有的旧行不翻旧账。
"""
from __future__ import annotations

import json

import pytest
from _helpers.git import commit, git as _git

from guji_manager.datastore import pending_u_gate as G

BOOK = "96mid1ogzk"
ITEMS = f"feedback/lists/pending/{BOOK}/38.items.jsonl"
UID = "feedback/uid/38.jsonl"


def _j(d) -> str:
    return json.dumps(d, ensure_ascii=False, sort_keys=True)


def _ledger(umap: dict[str, int], page: int = 66, lid: str = "uid-38-p0066-a") -> dict:
    return {"id": lid, "kind": "uid_ledger", "v": 1, "ts": "2026-12-01T00:00:00Z", "src": "advance",
            "book": "38", "page": page, "target": {"book": "38"}, "cells_sha": "s",
            "map": {f"38:{k}": v for k, v in umap.items()}}


MAP = {"66:4:1": 10024, "66:4:5": 10028, "66:5:5": 10037, "66:5:9a": 10041, "66:5:6": 10038}


def _item(iid, cell, u=None, state="open", src="pipeline", ver=1, at="2026-12-02T02:43:00Z"):
    d = {"id": iid, "cell": cell, "state": state, "src": src, "ver": ver, "op": "add", "by": "x", "at": at, "doc": {}}
    if u is not None:
        d["u"] = u
    return d


# ── 判法 ──

def test_audit_kinds_and_exemptions():
    lines = [_ledger(MAP)]
    bad = G.audit([
        _item("a", "66:4:5", 10028),                     # 对
        _item("b", "66:4:1", 40963),                     # 账里没有（超 u_max）
        _item("c", "66:5:6", 10037),                     # 错一格：账里 10037 在 5:5
        _item("d", "66:5:-1"),                           # 无 u 四格：挂 bbox、不带 u → 不拦
        _item("e", "66:5:6b"),
        _item("f", "66:4:1", 40966, state="withdrawn"),  # 撤下的不拦
    ], lines, where="38")
    assert [(b["kind"], b["cell"], b["u"]) for b in bad] == [
        ("u_not_in_ledger", "66:4:1", 40963), ("key_u_mismatch", "66:5:6", 10037)]
    assert bad[1]["ledger_u"] == 10038
    msg = G.message(bad)
    assert "u 不在账 1" in msg and "错位 1" in msg and G.ALLOW_ENV in msg and "withdraw" in msg


def test_audit_uses_last_line_of_page_and_retired_is_mismatch():
    old = _ledger({"66:4:5": 10028}, lid="l1")
    new = _ledger({"66:4:5": 10050}, lid="l2")
    new["lineage"] = [{"u": 10028, "gone": True}, {"u": 10050, "new": True}]
    bad = G.audit([_item("a", "66:4:5", 10028), _item("b", "66:4:5", 10050)], [old, new])
    assert [(b["kind"], b["u"]) for b in bad] == [("key_u_mismatch", 10028)]


def test_ledger_rel_for_names():
    rels = {"feedback/uid/01.jsonl", "feedback/uid/vol38.jsonl", "feedback/uid/7.jsonl"}
    assert G.ledger_rel_for("38", rels) == "feedback/uid/vol38.jsonl"
    assert G.ledger_rel_for("1", rels) == "feedback/uid/01.jsonl"
    assert G.ledger_rel_for("007", rels) == "feedback/uid/7.jsonl"
    assert G.ledger_rel_for("99", rels) is None


def test_bare_strips_vol_prefix_keys():
    lines = [{**_ledger({}), "map": {"vol38:66:4:5": 10028}}]
    assert G.audit([_item("a", "66:4:5", 10028)], lines) == []


# ── 推库（import_scans） ──

def _commit(repo, files: dict[str, str], msg: str) -> str:
    return commit(repo, {f"W/{rel}": text for rel, text in files.items()}, msg)    # 工作区在仓里的 W/ 下


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "ws-repo"
    r.mkdir()
    _git(r, "init", "-q")
    (r / "W").mkdir()
    (r / "W" / "workspace.yaml").write_text("id: tws\n", encoding="utf-8")
    return r


@pytest.fixture
def conn():
    from guji_manager.datastore.d1conn import Conn, SqliteBackend
    c = Conn(SqliteBackend())
    try:
        yield c
    finally:
        c.close()


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv(G.ALLOW_ENV, raising=False)


def _lines(*items) -> str:
    return "".join(_j(d) + "\n" for d in items)


GOOD = [_item("pi_a", "66:4:5", 10028), _item("pi_n", "66:5:-1")]
BAD = [_item("pi_x", "66:4:1", 40963), _item("pi_y", "66:5:6", 10037)]


def test_push_refuses_new_bad_items_and_reports_in_dry_run(repo, conn, monkeypatch):
    from guji_manager.datastore.importer import PendingUidRefused, import_commit
    c1 = _commit(repo, {UID: _lines(_ledger(MAP)), ITEMS: _lines(*GOOD)}, "c1")
    assert import_commit(conn, repo, c1).pending_u is None
    c2 = _commit(repo, {ITEMS: _lines(*GOOD, *BAD)}, "c2")
    dry = import_commit(conn, repo, c2, dry_run=True)
    assert [b["kind"] for b in dry.pending_u] == ["u_not_in_ledger", "key_u_mismatch"]
    with pytest.raises(PendingUidRefused) as ei:
        import_commit(conn, repo, c2)
    assert "66:4:1 u40963" in str(ei.value)
    n = conn.execute("SELECT count(*) FROM pending_items").fetchall()[0][0]
    assert n == 2                                                   # 库不动
    # 撤下这两条（追加 withdrawn 版）：最后一版不是 open → 照推
    c3 = _commit(repo, {ITEMS: _lines(*GOOD, *BAD, *[{**d, "state": "withdrawn", "ver": 2, "op": "withdraw"} for d in BAD])}, "c3")
    assert import_commit(conn, repo, c3).pending_u is None
    # 应急放行
    c4 = _commit(repo, {ITEMS: _lines(*GOOD, *BAD, *[{**d, "state": "withdrawn", "ver": 2} for d in BAD],
                                      _item("pi_z", "66:4:1", 40999))}, "c4")
    monkeypatch.setenv(G.ALLOW_ENV, "1")
    assert import_commit(conn, repo, c4).pending_u[0]["u"] == 40999


def test_push_only_items_checks_against_central_ledger(repo, conn):
    """只推条目文件（land 的 db sync --only）：本机账多出的没推的行不算，按库里的账核（12-02 那次就是本机账有、库里没有）。"""
    from guji_manager.datastore.importer import PendingUidRefused, import_commit, import_scans, scan_commit
    c1 = _commit(repo, {UID: _lines(_ledger(MAP)), ITEMS: _lines(*GOOD)}, "c1")
    import_commit(conn, repo, c1)
    trial = _ledger({"66:4:1": 40963}, lid="uid-38-p0066-trial")               # 本机单页试跑入的账，没推
    c2 = _commit(repo, {UID: _lines(_ledger(MAP), trial), ITEMS: _lines(*GOOD, BAD[0])}, "c2")
    with pytest.raises(PendingUidRefused):
        import_scans(conn, scan_commit(repo, c2), label="only", only_paths={ITEMS})
    # 账和条目一起推：推完库里就有这一行，过（推账本身的对错归 uid 自己的闸）
    import_scans(conn, scan_commit(repo, c2), label="both", only_paths={ITEMS, UID})


def test_old_bad_rows_in_central_not_rechecked(repo, conn, monkeypatch):
    from guji_manager.datastore.importer import import_commit
    c1 = _commit(repo, {UID: _lines(_ledger(MAP)), ITEMS: _lines(*GOOD, BAD[0])}, "c1")
    monkeypatch.setenv(G.ALLOW_ENV, "1")
    import_commit(conn, repo, c1)
    monkeypatch.delenv(G.ALLOW_ENV)
    c2 = _commit(repo, {ITEMS: _lines(*GOOD, BAD[0], _item("pi_b", "66:5:5", 10037))}, "c2")
    assert import_commit(conn, repo, c2).pending_u is None


def test_book_without_ledger_not_checked(repo, conn):
    from guji_manager.datastore.importer import import_commit
    c1 = _commit(repo, {ITEMS: _lines(_item("pi_a", "66:4:5", 123))}, "c1")
    assert import_commit(conn, repo, c1).pending_u is None


# ── land --apply ──

def test_land_uid_gate_local_fallback(tmp_path):
    from guji_manager import land
    from guji_manager.review import pending_items as P
    data = tmp_path / "data"
    (data / "feedback" / "uid").mkdir(parents=True)
    (data / UID).write_text(_lines(_ledger(MAP)), encoding="utf-8")
    st = P.ItemStore.open(data, BOOK, "38")
    st.pending += [*GOOD, *BAD]
    bad = land.uid_gate(data, BOOK, "38", st, central=False)
    assert [(b["kind"], b["cell"]) for b in bad] == [("u_not_in_ledger", "66:4:1"), ("key_u_mismatch", "66:5:6")]
    st.pending = list(GOOD)
    assert land.uid_gate(data, BOOK, "38", st, central=False) == []


def test_land_uid_gate_prefers_central(tmp_path, monkeypatch):
    """连得上中心库就按库里的账核：本机账里有（试跑入账）、库里没有 → 拦。"""
    from guji_manager import land
    from guji_manager.datastore import connect as C
    from guji_manager.datastore.d1conn import Conn, SqliteBackend
    from guji_manager.datastore.importer import import_commit
    from guji_manager.review import pending_items as P
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "W").mkdir()
    (repo / "W" / "workspace.yaml").write_text("id: tws\n", encoding="utf-8")
    db = tmp_path / "c.sqlite"
    c = Conn(SqliteBackend(str(db)))
    import_commit(c, repo, _commit(repo, {UID: _lines(_ledger(MAP))}, "c1"))
    c.close()
    monkeypatch.setattr(C, "connect", lambda *a, **k: Conn(SqliteBackend(str(db), schema=False)))
    data = tmp_path / "data"
    (data / "feedback" / "uid").mkdir(parents=True)
    (data / UID).write_text(_lines(_ledger(MAP), _ledger({"66:4:1": 40963}, lid="trial")), encoding="utf-8")
    (data / ".central-state.json").write_text(json.dumps({"ws": "tws", "rev": 1}), encoding="utf-8")
    st = P.ItemStore.open(data, BOOK, "38")
    st.pending += [BAD[0]]
    assert land.uid_gate(data, BOOK, "38", st, central=False) == []        # 本机账：看不出
    bad = land.uid_gate(data, BOOK, "38", st)
    assert [b["kind"] for b in bad] == ["u_not_in_ledger"]


def test_compacted_file_with_old_bad_rows_not_refused(repo, conn, monkeypatch):
    """整理（compact）把存量行重排、行号全变：u／格号／状态没变的错卡不算本次改动，不整册拒（12-24 WYG）。"""
    from guji_manager.datastore.importer import import_commit
    c1 = _commit(repo, {UID: _lines(_ledger(MAP)), ITEMS: _lines(BAD[0], *GOOD, BAD[1])}, "c1")
    monkeypatch.setenv(G.ALLOW_ENV, "1")
    import_commit(conn, repo, c1)
    monkeypatch.delenv(G.ALLOW_ENV)
    c2 = _commit(repo, {ITEMS: _lines(*GOOD, BAD[1], BAD[0])}, "c2")
    assert import_commit(conn, repo, c2).pending_u is None
