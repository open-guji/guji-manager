"""推账闸：新增的 src=advance 账行不是 main 包入的就拦（脉经 5 册 12-24）。"""
import json

from guji_manager.datastore import uid_push_gate as G
from guji_manager.datastore.scope import Row


def _row(i, src="advance", label=None, page=46, book="5"):
    d = {"id": f"uid-{book}-p{page}-{i}", "kind": "uid_ledger", "src": src, "book": book, "page": page, "map": {}}
    if label:
        d["label"] = label
    return Row("uid_ledger", ("feedback/uid/5.jsonl", d["id"]), {}, json.dumps(d), "feedback/uid/5.jsonl", i)


def _go(rows, main="ee788", new=None):
    keys = {r.key for r in rows} if new is None else {rows[i].key for i in new}
    return G.check_push("ws", rows, keys, main_of=lambda b: main)


def test_advance_without_label_blocked():
    """MJ 本机重算后自动 advance（不带标签）被推库：拦。"""
    bad = _go([_row(1)])
    assert len(bad) == 1 and "没记" in bad[0]["why"]


def test_non_main_label_blocked_main_label_passes():
    bad = _go([_row(1, label="b43")])
    assert bad and "不是现行 main" in bad[0]["why"]
    assert _go([_row(1, label="ee788")]) == []     # 正常换包／续账：包已标 main，行里带 main 标签


def test_other_src_and_old_rows_not_checked():
    rows = [_row(1, src="promote"), _row(2, src="init"), _row(3, src="compact"), _row(4, src="rehome"), _row(5, src="alt-view"), _row(6)]
    assert _go(rows, new=[0, 1, 2, 3, 4]) == []
    assert len(_go(rows, new=[5])) == 1            # 第 6 行才是新增的 advance；旧行不追


def test_waiver_needs_why_and_only_named_pages(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    rows = [_row(1, page=46), _row(2, page=47)]
    monkeypatch.setenv("GUJI_UID_PUSH_UNMAIN_OK", "5:46")
    assert len(_go(rows)) == 2                     # 没理由：不放行
    monkeypatch.setenv("GUJI_UID_PUSH_UNMAIN_WHY", "核过")
    assert [b["page"] for b in _go(rows)] == [47]  # 只放点名页
    monkeypatch.setenv("GUJI_UID_PUSH_UNMAIN_OK", "5:*")
    assert _go(rows) == []


def test_main_unreadable_or_absent_does_not_block():
    def boom(b):
        raise RuntimeError("net")
    assert G.check_push("ws", [_row(1)], {_row(1).key}, main_of=boom) == []
    assert _go([_row(1)], main=None) == []         # 这册还没有 main 包：无从核
    assert "拒推" in G.message(_go([_row(1)]))
