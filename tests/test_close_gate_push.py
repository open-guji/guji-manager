"""推库前的关单闸预检（datastore/close_gate.py）。"""
import json
from datetime import datetime, timezone

from guji_manager.datastore import close_gate as G
from guji_manager.datastore import importer as I
from guji_manager.datastore.scope import Row, fingerprint

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
PATH = "feedback/lists/pending/w/01.items.jsonl"


def _row(line, **d):
    d = {"id": "pi_1", "state": "resolved", "op": "resolve", "by": "settle-sync", "why": "对账：同册该格已有落定裁定（evt_x）",
         "at": "2026-12-29T07:00:00Z", "cell": "1:1:1", **d}
    return Row(tbl="pending_items", src_path=PATH, src_line=line, raw=json.dumps(d, ensure_ascii=False), cols={}, key=(PATH, line))


def _closing(rows, changed=None, known=frozenset()):
    return G.closing_rows(rows, rows if changed is None else changed, set(known), now=NOW)


def test_only_open_to_closed_counts():
    opened = _row(1, state="open", op="add")
    assert len(_closing([opened, _row(2)], [_row(2)])) == 1
    assert len(_closing([_row(2)])) == 1                                        # 开卡行整理掉了也算
    assert not _closing([_row(1), _row(2, op="resolve")], [_row(2)])            # 上一版已经关着
    assert not _closing([_row(1, op="note")])                                   # 只改备注
    assert not _closing([_row(1, at="2026-12-01T00:00:00Z")])                   # 两天前的历史行
    assert not _closing([_row(1)], known={fingerprint(_row(1))})                # 整理挪行：内容库里已有


def test_rules_and_mode(monkeypatch):
    lists = {G.SIGNERS: ["settle-sync", "KX"], G.PREFIXES: ["对账：同册该格已有落定裁定（"], G.MODE: ["enforce"]}
    rows = _closing([_row(1, id="a"), _row(2, id="b", by="tmp-script"), _row(3, id="c", why="对账：同册该格已有已落地裁定（x）"),
                     _row(4, id="d", by="KX", why="本人快审页确认"), _row(5, id="e", by="", op="close", state="closed", why="pipeline")])
    assert [r["id"] for r in G.judge(rows, lists)] == ["b", "c", "e"]
    monkeypatch.setattr(G, "bundled", lambda: {**lists, G.MODE: ["warn"]})
    monkeypatch.setattr(G, "latest", lambda: lists)                             # 核出问题才取 dev 最新：档位以它为准
    bad, mode = G.check(rows)
    assert len(bad) == 3 and mode == "enforce"
    monkeypatch.setattr(G, "latest", lambda: {**lists, G.SIGNERS: ["settle-sync", "KX", "tmp-script", ""], G.PREFIXES: ["对账："]})
    assert G.check(rows) == ([], "enforce")                                     # 新登记的署名不用等发版


def test_no_problem_no_network(monkeypatch):
    monkeypatch.setattr(G, "latest", lambda: (_ for _ in ()).throw(AssertionError("不该联网")))
    assert G.check(_closing([_row(1)])) == ([], "warn")


def test_bundled_lists_readable():
    b = G.bundled()
    assert "settle-sync" in b[G.SIGNERS] and b[G.PREFIXES] and b[G.MODE] == ["warn"]


def test_pending_items_never_bulk():
    plan = I.Plan(inserts=[_row(i) for i in range(I.BULK_MIN_ROWS)])
    assert I._is_bulk(plan, "events") and not I._is_bulk(plan, "pending_items")
