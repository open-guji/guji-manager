"""待审条目（一格一条）：reconcile、人工操作、导入、导出。"""
from guji_manager import waive as _waive
import json

from guji_manager.review import pending_items as P


def _store(tmp_path):
    return P.ItemStore.open(tmp_path, "96mid1ogzk", "004")


def _cells(*xs):
    return [{"cell": c, "review": "pending", "why": [w]} for c, w in xs]


def test_reconcile_only_touches_changed(tmp_path):
    s = _store(tmp_path)
    r = P.reconcile(s, _cells(("1:1:1", "lib_low"), ("1:1:2", "ref_conflict")), src="rev:004-r1",
                    fps={"1:1:1": "f1", "1:1:2": "f2"})
    assert len(r["开"]) == 2
    s.save()
    s = _store(tmp_path)
    ids = {x["cell"]: x["id"] for x in s.items.values()}
    # 第二轮：1:1:1 不变，1:1:2 原因变了，1:1:3 新出现
    r = P.reconcile(s, _cells(("1:1:1", "lib_low"), ("1:1:2", "lib_low"), ("1:1:3", "seg_defect")),
                    src="rev:004-r2", fps={"1:1:1": "f1", "1:1:2": "f2", "1:1:3": "f3"})
    assert r["不变"] == 1 and r["改"] == ["1:1:2"] and r["开"] == ["1:1:3"]
    assert s.items[ids["1:1:1"]]["ver"] == 1
    assert s.items[ids["1:1:2"]]["ver"] == 2
    # 第三轮：1:1:3 放行了 → 关
    r = P.reconcile(s, _cells(("1:1:1", "lib_low"), ("1:1:2", "lib_low")), src="rev:004-r3",
                    fps={"1:1:1": "f1", "1:1:2": "f2"}, has_basis=lambda r: True)
    assert r["关"] == ["1:1:3"]


def test_reconcile_moves_by_fingerprint_and_flags_image_change(tmp_path):
    s = _store(tmp_path)
    P.reconcile(s, _cells(("1:1:1", "a"), ("1:1:2", "b")), src="r1", fps={"1:1:1": "f1", "1:1:2": "f2"})
    id1 = next(x["id"] for x in s.items.values() if x["cell"] == "1:1:1")
    id2 = next(x["id"] for x in s.items.values() if x["cell"] == "1:1:2")
    # 重切：f1 那块图挪到 1:1:5；1:1:2 格号还在、图变了
    r = P.reconcile(s, _cells(("1:1:5", "a"), ("1:1:2", "b")), src="r2", fps={"1:1:5": "f1", "1:1:2": "g2"})
    assert s.items[id1]["cell"] == "1:1:5" and r["挪格"] == ["1:1:1→1:1:5"]
    assert s.items[id2]["fp"] == "g2" and s.items[id2]["fp_prev"] == "f2" and s.items[id2]["fp_changed"]
    assert r["图变"] == ["1:1:2"]


def test_withdrawn_stays_withdrawn(tmp_path):
    s = _store(tmp_path)
    P.reconcile(s, _cells(("2:3:4", "a")), src="r1")
    s.withdraw("2:3:4", by="sheldon", why="不用看")
    r = P.reconcile(s, _cells(("2:3:4", "b")), src="r2")
    it = s.find("2:3:4")[0]
    assert it["state"] == "withdrawn" and it["doc"]["why"] == ["b"]
    assert r["撤下仍判待审"] == ["2:3:4"]
    s.restore(it["id"], by="sheldon")
    assert s.find("2:3:4")[0]["state"] == "open"


def test_add_on_withdrawn_reopens_only_when_asked(tmp_path):
    s = _store(tmp_path)
    r0 = s.add("2:3:4", {"note": "a"}, by="x", src="t")
    s.withdraw(r0["id"], by="x", why="挂错")
    assert s.add("2:3:4", {"note": "b"}, by="m", src="t")["state"] == "withdrawn"     # 机器加格不翻人撤的
    r = s.add("2:3:4", {"note": "c"}, by="x", src="t", reopen=True)
    assert r["id"] == r0["id"] and r["state"] == "open" and r["op"] == "restore" and r["doc"]["note"] == "c"


def test_cli_add_reopens_withdrawn_with_hint(tmp_path, capsys):
    from guji_manager.commands import run
    base = ["--data", str(tmp_path), "--text-id", "tbk0000000", "--chapter", "004", "--by", "s"]
    run(["pending", "add", "vol04", "1:1:2", "--note", "a", "--recheck", "--recheck-intent", "ask_again", "--reason", "ref_gap", *base])
    run(["pending", "withdraw", "vol04", "1:1:2", "--why", "错", *base])
    capsys.readouterr()
    run(["pending", "add", "vol04", "1:1:2", "--note", "b", "--recheck", "--recheck-intent", "ask_again", *base])
    out = capsys.readouterr().out
    assert "已重开" in out
    run(["pending", "ls", "vol04", *base])
    assert "1:1:2" in capsys.readouterr().out


def test_note_add_resolve_and_export(tmp_path):
    s = _store(tmp_path)
    P.reconcile(s, _cells(("1:1:1", "a"), ("1:1:2", "b")), src="r1")
    s.note("1:1:1", "旧裁 山，新票 由", by="x")
    s.add("vol04:9:9:9", {"note": "撤库重审"}, by="x", src="script:evict")
    s.withdraw("1:1:2", by="x", why="重复")
    s.resolve("9:9:9", by="x", event="evt_1")
    s.save()
    s = _store(tmp_path)
    doc = P.export_sheet(s, {"rev": "004-r1", "cells": [{"cell": "old"}]})
    assert doc["rev"] == "004-r1"
    cells = {c["cell"]: c for c in doc["cells"]}
    assert set(cells) == {"1:1:1", "9:9:9"}
    assert cells["1:1:1"]["note"] == "旧裁 山，新票 由" and cells["1:1:1"]["id"].startswith("pi_")
    assert cells["9:9:9"]["review"] == "human"
    assert [w["cell"] for w in doc["withdrawn"]] == ["1:1:2"]
    assert doc["items"]["n"]["open"] == 1


def test_import_sheet_is_idempotent_and_maps_old_rev(tmp_path):
    s = _store(tmp_path)
    sheet = {"rev": "004-r13", "cells": _cells(("1:1:1", "a"), ("1:1:2", "b")),
             "withdrawn": [{"cell": "1:1:3", "why": ["c"], "withdrawn": {"by": "s", "why": "w"}}]}
    r = P.import_sheet(s, sheet, by="A31")
    assert len(r["开"]) == 2 and r["撤下"] == ["1:1:3"]
    s.save()
    s = _store(tmp_path)
    r = P.import_sheet(s, sheet, by="A31")
    assert r["不变"] == 2 and not r["开"] and not s.pending
    m = P.rev_cell_map(s, "004-r13")
    assert m["1:1:1"] == s.find("1:1:1")[0]["id"]


def test_log_is_append_only(tmp_path):
    s = _store(tmp_path)
    P.reconcile(s, _cells(("1:1:1", "a")), src="r1")
    s.save()
    s.note("1:1:1", "x", by="y")
    s.save()
    lines = s.path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(x)["ver"] for x in lines] == [1, 2]


def test_cli_import_withdraw_no_sheet_export(tmp_path, capsys):
    from guji_manager.commands import run
    sheet = P.sheet_path(tmp_path, "tbk0000000", "004")
    sheet.parent.mkdir(parents=True)
    sheet.write_text(json.dumps({"rev": "004-r2", "cells": _cells(("1:1:1", "a"), ("1:1:2", "b"))}), encoding="utf-8")
    base = ["--data", str(tmp_path), "--text-id", "tbk0000000", "--chapter", "004"]
    run(["pending", "import", "vol04", *base])
    run(["pending", "withdraw", "vol04", "1:1:2", "--why", "不用看", "--by", "sheldon", *base])
    # 整张单已撤（11-28）：改条目不再写回整张 pending.json，单文件保持导入时的样子
    assert [c["cell"] for c in json.loads(sheet.read_text(encoding="utf-8"))["cells"]] == ["1:1:1", "1:1:2"]
    run(["pending", "ls", "vol04", "--state", "all", *base])
    assert "withdrawn" in capsys.readouterr().out


def test_cellvotes_item_votes_map_to_current_cell(tmp_path, monkeypatch):
    import argparse
    from guji_manager import cli_cellvotes as CV
    monkeypatch.setenv("GUJI_FEEDBACK_DIR", str(tmp_path / "feedback"))
    s = P.ItemStore.open(tmp_path, "tbk0000000", "004")
    P.reconcile(s, _cells(("1:1:1", "a")), src="r1", fps={"1:1:1": "f1"})
    P.reconcile(s, _cells(("1:1:5", "a")), src="r2", fps={"1:1:5": "f1"})   # 重切后挪到 1:1:5
    s.save()
    iid = s.find("1:1:5")[0]["id"]
    snap = tmp_path / "feedback" / "lists" / "web" / "tbk0000000" / "items.jsonl"
    snap.parent.mkdir(parents=True)
    vote = {"v": 1, "book": "tbk0000000", "vol": "004", "a": "1:1:1", "rev": "004-r1", "item": iid, "ver": 1,
            "choice": "char", "char": "於", "voter": "aa", "ts": 1}
    other = {**vote, "item": "pi_ffffffffffff", "voter": "bb"}
    snap.write_text(json.dumps(vote) + "\n" + json.dumps(other) + "\n", encoding="utf-8")
    args = argparse.Namespace(items=True, from_kv=False, from_file=str(snap), site_book="tbk0000000", rev="004-r2")      # 离线读快照文件
    votes, where = CV._votes(args)
    assert [(v["a"], v["rev"]) for v in votes] == [("1:1:5", "004-r2")]
    assert "1 条找不到条目" in where


def test_resolved_not_reopened_when_image_unchanged(tmp_path):
    """r18 出单：刚落的人裁，图没变、机器又判待审（含锚点类）→ 保持已裁；复审格或图真变了才重开。"""
    s = P.ItemStore(tmp_path / "x" / "001.items.jsonl")
    P.reconcile(s, _cells(("1:1:1", "a"), ("1:1:2", "a"), ("1:1:3", "a"), ("1:1:4", "a")), src="r1",
                fps={"1:1:1": "f1", "1:1:2": "f2", "1:1:3": "f3", "1:1:4": ""})
    for c in ("1:1:1", "1:1:2", "1:1:3", "1:1:4"):
        s.resolve(c, by="web")
    cells = _cells(("1:1:1", "anchor_miss"), ("1:1:2", "b"), ("1:1:3", "b"), ("1:1:4", "b"))
    cells[1]["recheck"] = True
    r = P.reconcile(s, cells, src="r2", fps={"1:1:1": "f1", "1:1:2": "f2", "1:1:3": "g3", "1:1:4": "f4"})
    st = {x["cell"]: x["state"] for x in s.items.values()}
    assert st == {"1:1:1": "resolved", "1:1:2": "open", "1:1:3": "open", "1:1:4": "resolved"}
    assert sorted(r["保持已裁"]) == ["1:1:1", "1:1:4"] and sorted(r["重开"]) == ["1:1:2", "1:1:3"]
    assert all(x["doc"]["review"] == "human" for x in s.items.values() if x["state"] == "resolved")


def test_text_id_of_ws_认_workspace_yaml_的_id(tmp_path):
    from guji_manager.review import pending_items as P
    ws = tmp_path / "mai-jing"
    ws.mkdir()
    assert P.text_id_of_ws(ws) == ""                    # 没有 workspace.yaml、目录名首段不像书 id：推不出（不再写成 mai）
    (ws / "workspace.yaml").write_text("id: 99k3i35yww\n", encoding="utf-8")
    assert P.text_id_of_ws(ws) == "99k3i35yww"          # 目录名不带书 id 的工作区（脉经）
    ws2 = tmp_path / "995ejelvk0-quan-tang-wen"
    ws2.mkdir()
    assert P.text_id_of_ws(ws2) == "995ejelvk0"
    ws3 = tmp_path / "zm"                               # 殿本：workspace.yaml 的 id 是中心库工作区名，不是书 id（12-04）
    ws3.mkdir()
    (ws3 / "workspace.yaml").write_text("id: siku-zongmu\n", encoding="utf-8")
    assert P.text_id_of_ws(ws3) == ""
    (ws3 / "workspace.yaml").write_text("id: siku-zongmu\nbook_id: 96mid1ogzk\n", encoding="utf-8")
    assert P.text_id_of_ws(ws3) == "96mid1ogzk"


def test_find_by_u_ref(tmp_path):
    """重切后格号变了：withdraw／restore 等可用 u<号> 找条目（12-06 派单 2）。"""
    s = _store(tmp_path)
    P.reconcile(s, _cells(("1:1:1", "lib_low"), ("1:1:2", "lib_low")), src="rev:004-r1",
                fps={"1:1:1": "f1", "1:1:2": "f2"}, us={"1:1:1": 71, "1:1:2": 72})
    r = s.withdraw("u72", by="t", why="格号已平移")
    assert r["cell"] == "1:1:2" and r["state"] == "withdrawn"
    assert s.find("u999") == []



def test_cli_add_requires_reason(tmp_path):
    """GUJI-788：手挂待审单要带原因（--recheck 或 --reason），否则拒收；--allow-unknown 放行。"""
    import pytest
    from guji_manager.commands import run
    base = ["--data", str(tmp_path), "--text-id", "tbk0000000", "--chapter", "004", "--by", "s"]
    with pytest.raises(SystemExit) as e:
        run(["pending", "add", "vol04", "1:1:9", "--note", "x", *base])
    assert "原因" in str(e.value)
    with pytest.raises(SystemExit):
        run(["pending", "add", "vol04", "1:1:9", "--reason", "不存在", *base])
    run(["pending", "add", "vol04", "1:1:9", "--note", "x", "--reason", "ref_ocr_diff", *base])
    with pytest.raises(SystemExit) as e2:                    # 12-23：--allow-unknown 要带理由
        run(["pending", "add", "vol04", "1:1:8", "--note", "x", "--allow-unknown", *base])
    assert "unknown-why" in str(e2.value)
    run(["pending", "add", "vol04", "1:1:8", "--note", "x", "--allow-unknown", "--unknown-why", "测试：说不清", *base])


def test_reconcile_stamps_page_sha_top_level_without_rewriting(tmp_path):
    """出卡时的页状态戳 `page_sha`（2026-12-22）：新条目带、顶层和 doc 各一份（12-24 起）；已有条目单为补戳不重写；卡变了（挪格）才换戳。"""
    s = _store(tmp_path)
    P.reconcile(s, _cells(("1:1:1", "a"), ("1:1:2", "b")), src="r1", fps={"1:1:1": "f1", "1:1:2": "f2"})   # 老卡：没戳
    old = {x["cell"]: dict(x) for x in s.items.values()}
    assert all("page_sha" not in x for x in old.values())
    st = {"1:1:1": "S1+P", "1:1:2": "S1+P", "1:1:3": "S2@alt3+P"}
    r = P.reconcile(s, _cells(("1:1:1", "a"), ("1:1:2", "b"), ("1:1:3", "c")), src="r2",
                    fps={"1:1:1": "f1", "1:1:2": "f2", "1:1:3": "f3"}, stamps=st)
    assert r["开"] == ["1:1:3"] and r["不变"] == 2 and r["改"] == []          # 老卡没被重写
    by = {x["cell"]: x for x in s.items.values()}
    assert by["1:1:1"]["ver"] == 1 and "page_sha" not in by["1:1:1"]
    assert by["1:1:3"]["page_sha"] == "S2@alt3+P" and by["1:1:3"]["doc"]["page_sha"] == "S2@alt3+P"
    # 卡挪了格（同图 f1 → 1:1:7）：这次本来就要写，戳换成这次的
    r = P.reconcile(s, _cells(("1:1:7", "a"), ("1:1:2", "b"), ("1:1:3", "c")), src="r3",
                    fps={"1:1:7": "f1", "1:1:2": "f2", "1:1:3": "f3"}, stamps={**st, "1:1:7": "S3+P"})
    by = {x["cell"]: x for x in s.items.values()}
    assert by["1:1:7"]["page_sha"] == "S3+P" and by["1:1:7"]["ver"] == 2
    # 不给戳：什么都不写；导出单带出戳
    s2 = _store(tmp_path)
    P.reconcile(s2, _cells(("2:1:1", "a")), src="r1", fps={"2:1:1": "g"})
    assert "page_sha" not in next(x for x in s2.items.values() if x["cell"] == "2:1:1")
    cells = P.export_sheet(s)["cells"]
    assert {c["cell"]: c.get("page_sha") for c in cells}["1:1:3"] == "S2@alt3+P"


def test_merge_cands_refreshes_page_sha_only_for_same_cell(tmp_path):
    """现算候选时换戳（page_sha，2026-12-22）：旧卡没戳不补；有戳且 u 与现行账一致才换；确认不了的不刷、进「戳未刷」。"""
    from guji_manager.review.cands_merge import merge_cands
    s = _store(tmp_path)
    P.reconcile(s, _cells(("1:1:1", "a"), ("1:1:2", "b"), ("1:1:3", "c"), ("1:1:4", "d")), src="r1",
                fps={f"1:1:{i}": f"f{i}" for i in range(1, 5)},
                us={"1:1:1": 11, "1:1:2": 12, "1:1:3": 13, "1:1:4": 14},
                stamps={"1:1:1": "OLD", "1:1:2": "OLD", "1:1:3": "OLD"})       # 1:1:4 旧卡没戳
    new = {c: "NEW" for c in ("1:1:1", "1:1:2", "1:1:3", "1:1:4")}
    r = merge_cands(s, [], by="t", stamps=new, us_now={"1:1:1": 11, "1:1:2": 99, "1:1:4": 14})   # 1:1:2 u 变了；1:1:3 账里没这格
    by = {x["cell"]: x for x in s.items.values()}
    assert by["1:1:1"]["page_sha"] == "NEW" and r["戳刷新"] == 1
    assert by["1:1:2"]["page_sha"] == "OLD" and by["1:1:3"]["page_sha"] == "OLD"
    assert sorted(r["戳未刷"]) == ["1:1:2", "1:1:3"]            # 没追加候选的：只报、不动
    assert "page_sha" not in by["1:1:4"]                                          # 旧卡不补戳
    # 不给 stamps：行为与从前一样（返回里没有戳的键）
    assert "戳刷新" not in merge_cands(s, [], by="t")


def test_items_line_with_page_sha_survives_scan(tmp_path):
    """条目行带顶层 `page_sha` 进中心库扫描：整行原样在 raw 里（列只取声明过的几列），不丢不报错（没试写正式库／Worker）。"""
    from guji_manager.datastore.scope import scan_files
    line = json.dumps({"id": "pi_x", "ver": 1, "cell": "1:1:1", "state": "open", "op": "open", "by": "t", "at": "a",
                       "src": "pipeline", "fp": "f", "u": 7, "page_sha": "S@alt3+P", "doc": {"review": "pending"}},
                      ensure_ascii=False, sort_keys=True)
    files = {"workspace.yaml": b"id: tws\n", "feedback/lists/pending/B/001.items.jsonl": (line + "\n").encode()}
    res = scan_files([(k, (lambda v=v: v)) for k, v in files.items()], "W")
    rows = [r for r in res.rows if r.tbl == "pending_items"]
    assert len(rows) == 1 and json.loads(rows[0].raw)["page_sha"] == "S@alt3+P"
    assert rows[0].cols["cell"] == "1:1:1" and not res.problems


def test_merge_cands_clears_stamp_when_cands_appended_without_new_stamp(tmp_path):
    """本轮追加了候选、又给不出新戳（或对不上同一格）→ 清旧戳并列出；没追加候选的不清（GM2 12-22）。"""
    from guji_manager.review.cands_merge import merge_cands
    s = _store(tmp_path)
    P.reconcile(s, _cells(("1:1:1", "a"), ("1:1:2", "b"), ("1:1:3", "c")), src="r1",
                fps={f"1:1:{i}": f"f{i}" for i in (1, 2, 3)}, us={"1:1:1": 11, "1:1:2": 12, "1:1:3": 13},
                stamps={"1:1:1": "OLD", "1:1:2": "OLD", "1:1:3": "OLD"})
    cards = [{"id": f"B:1:1:{i}", "cands": {"v": 1, "by": "t", "top": "甲", "list": [["甲", 0.9]]}} for i in (1, 2, 3)]
    r = merge_cands(s, [c for c in cards if c["id"] != "B:1:1:3"], by="t", stamps={"1:1:1": "NEW"}, us_now={"1:1:1": 11, "1:1:2": 12})
    by = {x["cell"]: x for x in s.items.values()}
    assert by["1:1:1"]["page_sha"] == "NEW"                      # 追加候选＋新戳＋同一格：换
    assert by["1:1:2"]["page_sha"] is None and r["戳已清"] == ["1:1:2"]    # 追加候选、没给新戳：清
    assert by["1:1:3"]["page_sha"] == "OLD"                      # 没追加候选、没新戳：不动
    # 老调用（不给 stamps）：追加了候选的卡也清旧戳
    s2 = _store(tmp_path / "x")
    P.reconcile(s2, _cells(("1:1:1", "a")), src="r1", fps={"1:1:1": "f1"}, us={"1:1:1": 11}, stamps={"1:1:1": "OLD"})
    r2 = merge_cands(s2, [cards[0]], by="t")
    assert next(iter(s2.items.values()))["page_sha"] is None and r2["戳已清"] == ["1:1:1"]


def test_reconcile_doc_only_change_refreshes_or_clears_stamp(tmp_path):
    """只有 doc 变：条目有旧戳，给了新戳就换，给不出就清；没旧戳的不补；已裁不重开的不动（GM2 12-22）。"""
    s = _store(tmp_path)
    P.reconcile(s, _cells(("1:1:1", "a"), ("1:1:2", "b"), ("1:1:3", "c")), src="r1",
                fps={"1:1:1": "f1", "1:1:2": "f2", "1:1:3": "f3"}, stamps={"1:1:1": "OLD", "1:1:2": "OLD"})
    fps = {"1:1:1": "f1", "1:1:2": "f2", "1:1:3": "f3"}
    P.reconcile(s, _cells(("1:1:1", "A"), ("1:1:2", "B"), ("1:1:3", "C")), src="r2", fps=fps, stamps={"1:1:1": "NEW"})
    by = {x["cell"]: x for x in s.items.values()}
    assert by["1:1:1"]["page_sha"] == "NEW" and by["1:1:1"]["doc"]["why"] == ["A"]
    assert by["1:1:2"]["page_sha"] is None                       # 有旧戳、给不出新戳：清
    assert "page_sha" not in by["1:1:3"]                         # 原来没戳：不补


def test_put_fixes_cands_top(tmp_path):
    from guji_manager.review.cands_field import fix_top
    assert fix_top({"list": [{"c": "a"}, {"c": "b"}], "top": 0}) == ({"list": [{"c": "a"}, {"c": "b"}], "top": 2}, True)
    assert fix_top({"list": [1, 2, 3, 4]})[0]["top"] == 3
    assert fix_top({"list": [1, 2, 3, 4], "top": 2}) == ({"list": [1, 2, 3, 4], "top": 2}, False)
    assert fix_top({"list": [], "top": 0, "why": "none"})[1] is False
    assert fix_top(None) == (None, False)


def test_cli_add_recheck_requires_intent(tmp_path):
    import pytest

    from guji_manager.commands import run
    base = ["--data", str(tmp_path), "--text-id", "tbk0000000", "--chapter", "004", "--by", "s"]
    with pytest.raises(SystemExit):
        run(["pending", "add", "vol04", "1:1:2", "--note", "a", "--recheck", *base])


def test_cands_pull_source_helper_reports_failure(monkeypatch):
    from guji_manager.review import cands_attach as CA
    import guji_manager.cli_source as CS
    monkeypatch.setattr(CS, "cmd_pull", lambda a: (_ for _ in ()).throw(RuntimeError("no token")))
    msgs = []
    assert CA._pull_source("001", msgs.append) is False
    assert any("自动补取原图失败" in m for m in msgs)


def test_resolve_ai_level_marks_doc_and_human_resolve_does_not(tmp_path):
    s = _store(tmp_path)
    P.reconcile(s, _cells(("1:1:1", "lib_low"), ("1:1:2", "lib_low")), src="rev:r1", fps={"1:1:1": "a", "1:1:2": "b"})
    a, b = (x["id"] for x in sorted(s.items.values(), key=lambda r: r["cell"]))
    ra = s.resolve(a, by="t", event="evt_1", why="AI 放行（GUJI-878）", level="ai")
    rb = s.resolve(b, by="t", event="evt_2", why="人裁")
    assert ra["state"] == "resolved" and ra["doc"]["resolved_level"] == "ai" and ra["doc"]["review"] == "human"
    assert rb["state"] == "resolved" and "resolved_level" not in rb["doc"]


def test_open_card_never_keeps_review_human_after_reopen(tmp_path):
    s = _store(tmp_path)
    P.reconcile(s, _cells(("1:1:1", "lib_low")), src="rev:r1", fps={"1:1:1": "a"})
    cid = next(iter(s.items))
    r = s.resolve(cid, by="t", event="e1", why="AI 放行（GUJI-878）", level="ai")
    assert r["doc"]["review"] == "human" and r["doc"]["resolved_level"] == "ai"
    r2 = s.put(r, op="add:recheck", by="t", state="open", doc={**r["doc"], "recheck": True})
    assert r2["state"] == "open" and r2["doc"]["review"] == "pending" and "resolved_level" not in r2["doc"]


def test_cli_add_frames_added_cards_with_box_and_page_sha(tmp_path, monkeypatch, capsys):
    """手挂卡带页图框 box 与 page_sha（GM2 12-24）：按 u 取框；取不到的格不写；只加顶层字段，doc、卡号不变。"""
    import argparse
    from guji_manager import cli_pending as C, land
    s = P.ItemStore.open(tmp_path, "995ejelvk0", "004")
    a = s.add("3:1:2", {"note": "x"}, by="t", why="w", src="human:t", u=77, reopen=True)
    b = s.add("3:1:3", {"note": "y"}, by="t", why="w", src="human:t", u=78, reopen=True)
    valid_sha = "9" * 64 + "+" + "8" * 64
    box = {"space": "raw_page_px@top-right", "bbox": [1, 2, 3, 4], "wh": [100, 200], "cells_sha": valid_sha, "by": "u"}
    monkeypatch.setattr(land, "frames_of", lambda book, us: {P.norm_cell("3:1:2"): box})
    ns = argparse.Namespace(book="4")
    C._frame_added(ns, None, s, [a, b], {}, "t")
    ra, rb = s.items[a["id"]], s.items[b["id"]]
    assert ra["box"] == box and ra["page_sha"] == valid_sha and ra["id"] == a["id"] and ra["doc"]["note"] == "x"
    assert "box" not in rb and rb["u"] == 78
    assert "1/2" in capsys.readouterr().err
    _waive.test_off(monkeypatch, "GUJI_ITEM_BOX")
    C._frame_added(ns, None, s, [a], {}, "t")
    assert s.items[a["id"]]["ver"] == ra["ver"]


def test_reconcile_writes_page_sha_into_doc_only_for_new_or_stamped_cards(tmp_path):
    """doc.page_sha（Web 12-24）：新卡带；旧卡原来没有的不补；有的随新戳换；下一轮同戳不判「改」。"""
    s = _store(tmp_path)
    cells = _cells(("1:1:1", "lib_low"))
    r = P.reconcile(s, cells, src="rev:x", fps={"1:1:1": "f1"}, stamps={"1:1:1": "S1"})
    assert r["开"] == ["1:1:1"]
    card = next(iter(s.items.values()))
    assert card["page_sha"] == "S1" and card["doc"]["page_sha"] == "S1"
    r = P.reconcile(s, cells, src="rev:y", fps={"1:1:1": "f1"}, stamps={"1:1:1": "S1"})
    assert r["不变"] == 1 and not r["改"]
    r = P.reconcile(s, cells, src="rev:z", fps={"1:1:1": "f1"}, stamps={"1:1:1": "S2"})
    assert next(iter(s.items.values()))["doc"]["page_sha"] == "S2"
    # 旧卡没有 doc.page_sha：给戳也不补
    s2 = P.ItemStore.open(tmp_path / "o", "995ejelvk0", "004")
    P.reconcile(s2, cells, src="rev:a", fps={"1:1:1": "f1"})
    r = P.reconcile(s2, cells, src="rev:b", fps={"1:1:1": "f1"}, stamps={"1:1:1": "S1"})
    assert "page_sha" not in next(iter(s2.items.values()))["doc"] and r["不变"] == 1


def test_cli_pending_visible_lists_open_cards_site_cannot_read(tmp_path, monkeypatch, capsys):
    """pending visible：本机开着的卡网站读不到就逐张列出并返回 1（Web 12-24：同格有过落定决定的普通卡不显示）。"""
    import argparse
    from guji_manager import cli_pending as C, pending_doc
    s = P.ItemStore.open(tmp_path, "995ejelvk0", "004")
    a = s.add("3:1:2", {"note": "x"}, by="t", src="human:t", u=77, reopen=True)
    b = s.add("3:1:3", {"note": "y", "recheck": True}, by="t", src="human:t", u=78, reopen=True)
    s.save()
    monkeypatch.setattr(C, "_loc", lambda a_: (tmp_path, "995ejelvk0", "004", None))
    monkeypatch.setattr(pending_doc, "fetch_pending_doc_n", lambda t, n, **kw: {"found": True, "cells": [{"cell": "3:1:2"}]})
    ns = argparse.Namespace(action="visible", book="4", refs=[], dry_run=False, by=None, why=None, text_id=None, chapter=None, data=None,
                            workspace=None)
    rc = C.cmd_pending(ns)
    out = capsys.readouterr().out
    assert rc == 1 and "读不到 1 张" in out and "3:1:3" in out and "已标复审" in out


def test_has_ledger_falls_back_to_central(monkeypatch, tmp_path):
    """本机没拉账、中心库有账：has_ledger 为真（开无 u 的卡要拦）；连不上＝假（QTW 12-25）。"""
    from guji_manager.review import pending_items as PI
    from guji_manager import cell_ref
    monkeypatch.setattr(cell_ref, "_ledger", lambda *a, **k: None)
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    (tmp_path / ".central.json").write_text('{"ws":"995ejelvk0","branch":"main"}')

    class B:
        def __init__(self, rows=True, boom=False):
            self.rows, self.boom = rows, boom

        def read(self, sql, params):
            if self.boom:
                raise OSError("down")
            assert params[0] == "995ejelvk0" and "feedback/uid/049.jsonl" in params[1]
            return ["1"], ([[1]] if self.rows else [])
    import guji_manager.datastore.d1conn as D
    monkeypatch.setattr(D, "HttpBackend", lambda: B())
    PI._CENTRAL_LEDGER.clear()
    assert PI.has_ledger("049") is True
    monkeypatch.setattr(D, "HttpBackend", lambda: B(rows=False))
    PI._CENTRAL_LEDGER.clear()
    assert PI.has_ledger("049") is False
    monkeypatch.setattr(D, "HttpBackend", lambda: B(boom=True))
    PI._CENTRAL_LEDGER.clear()
    assert PI.has_ledger("049") is False
