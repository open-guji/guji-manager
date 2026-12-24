"""待审条目历史压缩与合并（12-24）。"""
from __future__ import annotations

import json

from guji_manager.datastore.workcopy import _merge_items
from guji_manager.review.pending_items import compact_data, compact_lines


def L(i, ver, state="open", at=None, **doc):
    return json.dumps({"id": i, "ver": ver, "state": state, "at": at or f"2026-12-0{ver}T00:00:00Z", "doc": doc}, ensure_ascii=False)


def test_compact_keeps_latest_only():
    lines = [L("a", 1), L("b", 1), L("a", 2), L("a", 3, "closed")]
    assert compact_lines(lines) == [L("b", 1), L("a", 3, "closed")]


def test_compact_keeps_recheck_discussed_and_char_track_rows():
    lines = [L("r", 1), L("r", 2, recheck=True), L("r", 3, "closed"),
             L("d", 1), L("d", 2),
             L("t", 1, pending_reason="ref_gap", lib_top=[{"c": "日"}]), L("t", 2, pending_reason="ref_gap", lib_top=[{"c": "曰"}]),
             L("t", 3, "closed")]
    assert compact_lines(lines, {"d"}) == [lines[0], lines[1], lines[2], lines[3], lines[4], lines[6], lines[7]]


def test_compact_data_dry_run_then_apply(tmp_path):
    f = tmp_path / "feedback" / "lists" / "pending" / "abc" / "001.items.jsonl"
    f.parent.mkdir(parents=True)
    body = "".join(x + "\n" for x in [L("a", 1, ctx="甲\u2028乙"), L("a", 2)])
    f.write_text(body, encoding="utf-8")
    rep = compact_data(tmp_path)
    assert (rep["rows_before"], rep["rows_after"]) == (2, 1) and f.read_text(encoding="utf-8") == body
    compact_data(tmp_path, apply=True)
    assert f.read_text(encoding="utf-8") == L("a", 2) + "\n"


def _b(*lines):
    return "".join(x + "\n" for x in lines).encode("utf-8")


def test_merge_drops_stale_history_after_remote_compaction():
    base = [L("a", 1), L("b", 1), L("a", 2), L("b", 2)]
    local = _b(*base, L("b", 3))                      # 本地没拉过压缩，又追加了一版
    remote = _b(L("a", 2), L("b", 2))                 # 库里压缩过
    assert _merge_items(local, remote) == _b(L("a", 2), L("b", 2), L("b", 3))


def test_merge_keeps_concurrent_appends():
    base = L("a", 1)
    mine = L("a", 2, at="2026-12-05T00:00:00Z")
    theirs = L("a", 2, "closed", at="2026-12-04T00:00:00Z")
    assert _merge_items(_b(base, mine), _b(base, theirs)) == _b(base, theirs, mine)


def test_merge_keeps_new_items_and_unreadable_lines():
    assert _merge_items(_b(L("x", 1), "not json"), _b(L("a", 1))) == _b(L("a", 1), L("x", 1), "not json")


def test_merge_items_stale_local_copy_does_not_regress_resolved_cards():
    """GM2 12-24 模拟（康熙04/汉书26）：库里压缩后每卡一行最新；本地旧副本含旧版本。
    老追加合并会把 resolved 退回 open；这里本地更晚的编辑与本地新卡须保留。"""
    remote = ("\n".join([L("a", 3, "resolved"), L("b", 2, "closed")]) + "\n").encode()
    local = ("\n".join([L("a", 1), L("b", 1), L("b", 2, "closed", at="2026-12-01T00:00:00Z"),
                        L("c", 1), L("a", 4, "open", at="2026-12-30T00:00:00Z")]) + "\n").encode()
    rows = {}
    for ln in _merge_items(local, remote).decode().splitlines():
        r = json.loads(ln); rows[r["id"]] = r
    assert rows["b"]["state"] == "closed"
    assert rows["c"]["state"] == "open"
    assert rows["a"]["ver"] == 4
    remote2 = ("\n".join([L("a", 3, "resolved")]) + "\n").encode()
    local2 = ("\n".join([L("a", 1), L("a", 2)]) + "\n").encode()
    last = [json.loads(x) for x in _merge_items(local2, remote2).decode().splitlines()][-1]
    assert last["state"] == "resolved"


def test_cli_all_is_not_a_volume_name(tmp_path, capsys):
    """入口按 ``args.book`` 查 books/<册>.yaml：``all`` 要解析成空，compact 才跑得起来。"""
    import argparse

    from guji_manager import cli_pending

    ap = argparse.ArgumentParser()
    cli_pending.add_parser(ap.add_subparsers())
    a = ap.parse_args(["pending", "compact", "all", "--data", str(tmp_path)])
    assert a.book == ""
    assert cli_pending.cmd_pending(a) == 0
    assert "条目文件 0 个" in capsys.readouterr().out
