from guji_manager.ops import open_blank_cards as B


def _r(vol, u, a="1:1:1"):
    return {"vol": vol, "u": u, "a": a, "ai": "曰", "note": ""}


def test_plan_skips_open_answered_and_nonblank():
    rows = [_r("03", 1), _r("03", 2), _r("03", 3), _r("03", 4), _r("03", 4), _r("03", 5)]
    items = {"3": [{"u": 1, "state": "open"}, {"u": 5, "state": "closed"}]}
    cur = {1: "□", 2: "□", 3: "□", 4: "字", 5: "□"}
    pl = B.plan(rows, items, {("3", 2)}, lambda v, u: cur.get(u), cap=10)
    assert [r["u"] for r in pl["open"]] == [3, 5]               # 1 已有开着的卡；2 有人答；4 书文已有字（及重复）；5 旧卡已关照开
    assert pl["skip"] == {"已有开着的卡": 1, "已有用户／人裁作答": 1, "书文现字已不是 □": 1, "清单里重复": 1}


def test_plan_cap_and_unreadable():
    rows = [_r("03", u) for u in range(1, 6)]
    pl = B.plan(rows, {"3": []}, set(), lambda v, u: "□", cap=2)
    assert len(pl["open"]) == 2 and pl["over_cap"] == 3
    pl = B.plan(rows[:1], {"3": []}, set(), lambda v, u: None)
    assert pl["open"] == [] and "书文读不到这格（不开）" in pl["skip"]


def test_plan_same_address_open_card_other_u_goes_to_mismatch():
    rows = [_r("03", 7, "2:2:2")]
    items = {"3": [{"u": 99, "cell": "2:2:2", "state": "open"}, {"u": 7, "cell": "2:2:2", "state": "closed"}]}
    pl = B.plan(rows, items, set(), lambda v, u: "□")
    assert pl["open"] == [] and pl["u_mismatch"] == [("3", 7, "2:2:2")]


def _fake_run(monkeypatch, tmp_path, nm, vol_arg, fail=False):
    """跑 run(apply)：册名只认 _pull_items 返回的 nm，pending/products/db 命令都用它；返回记下的命令。"""
    import json as _j
    import subprocess as _sp
    from guji_manager import ai_ow_cards as W, char_track, pending_doc
    from guji_manager.review import answers as A
    cmds = []
    home = tmp_path / "pend-home"
    d = home / "main" / "wsx" / "feedback" / "lists" / "pending" / "wsx"
    d.mkdir(parents=True)
    (d / f"{nm}.items.jsonl").write_text(_j.dumps({"id": "pi_1", "u": 9, "cell": "9:9:9", "state": "closed"}) + "\n", encoding="utf-8")
    monkeypatch.setattr(W, "_pull_items", lambda ws, wsd, home_, vol, names: (nm, [{"id": "pi_1", "u": 9, "cell": "9:9:9", "state": "closed"}]))
    monkeypatch.setattr(W, "manual_lock", lambda ws: False)
    monkeypatch.setattr(pending_doc, "vol_candidates", lambda ws, v: [nm])
    monkeypatch.setattr(A, "answers_by_u", lambda *a, **k: {})
    monkeypatch.setattr(char_track, "_http_query", lambda *a, **k: [[5, vol_arg]])
    monkeypatch.setattr(B, "_cur_char", lambda ws, v, u, bt=None: "□")

    def fake(cmd, **kw):
        cmds.append(cmd)
        return _sp.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(B.subprocess, "run", fake)

    class FakeGuji:
        def __init__(self, env):
            pass

        def __call__(self, argv):
            cmds.append(["guji", *argv])
            return (1, "boom") if fail else (0, "")

        def close(self):
            pass
    monkeypatch.setattr(B, "_Guji", FakeGuji)
    rows = [{"vol": vol_arg, "u": 5, "a": "1:1:1", "ai": "", "note": ""}]
    return B.run("wsx", rows, tmp_path, apply=True), cmds


def test_apply_uses_one_vol_name_for_all_commands(monkeypatch, tmp_path):
    for nm, arg in (("04", "04"), ("4", "04"), ("004", "4"), ("12", "012")):
        res, cmds = _fake_run(monkeypatch, tmp_path / nm, nm, arg)
        adds = [c for c in cmds if c[1:3] == ["pending", "add"] or c[:2] == ["guji", "pending"] and c[2] == "add"]
        assert adds and all(c[3] == nm for c in adds), (nm, adds)
        assert all(c[c.index("--chapter") + 1] == nm.zfill(3) for c in adds)


def test_apply_failure_exits(monkeypatch, tmp_path):
    import pytest
    with pytest.raises(SystemExit) as e:
        _fake_run(monkeypatch, tmp_path, "04", "04", fail=True)
    assert "开卡有" in str(e.value)


def _row(u, a, ai=""):
    return {"vol": "4", "u": u, "a": a, "ai": ai, "note": ""}


def test_add_cards_one_call_per_volume_and_bisects_rejected_cell(tmp_path):
    """一册一条命令（逐格说明与 AI 字走 --per-cell）；整批被拒对半分，只有被拒的那一格失败。"""
    import json
    calls = []

    def guji(argv):
        refs = argv[3:argv.index("-w")]
        calls.append(refs)
        return (1, "✗ 网站交不上：1:1:2") if "1:1:2" in refs else (0, "")
    rows = [_row(1, "1:1:1"), _row(2, "1:1:2"), _row(3, "1:1:3"), _row(4, "1:1:4", "曰")]
    got = B.add_cards(guji, "4", "wsx", tmp_path, rows)
    assert calls == [["1:1:1", "1:1:2", "1:1:3", "1:1:4"], ["1:1:1", "1:1:2"], ["1:1:1"], ["1:1:2"], ["1:1:3", "1:1:4"]]
    assert [(x["cell"], x["ok"]) for x in got] == [("1:1:1", True), ("1:1:2", False), ("1:1:3", True), ("1:1:4", True)]
    argv = B._add_argv("4", "wsx", tmp_path, rows)
    assert argv.count("--expect-u") == 4 and "--cand" not in argv
    per = json.loads(open(argv[argv.index("--per-cell") + 1], encoding="utf-8").read())
    assert per["1:1:4"]["cand"] == "曰" and "cand" not in per["1:1:1"] and "AI 也没有字" in per["1:1:1"]["note"]


def test_readback_one_query_per_batch(monkeypatch):
    from guji_manager import char_track
    sqls = []

    def q(sql, params=None):
        sqls.append(sql)
        return [[1, "04"], [2, "4"], [3, "5"]]
    monkeypatch.setattr(char_track, "_http_query", q)
    assert B.readback("wsx", [_row(1, "a"), _row(2, "b"), _row(3, "c")]) == [("4", 3)]     # u3 只在别册有卡
    assert len(sqls) == 1 and "u IN (1,2,3)" in sqls[0]


def test_guji_worker_runs_many_commands_in_one_process():
    import os
    g = B._Guji(dict(os.environ))
    try:
        code1, _ = g(["no-such-command"])
        pid = g._p.pid
        code2, text = g(["pending", "--help"])
        assert code1 != 0 and code2 == 0 and "add" in text and g._p.pid == pid
    finally:
        g.close()


def test_pull_items_new_volume_without_list_is_empty_and_gets_ledger(monkeypatch, tmp_path):
    """没有待审清单的全新册：pull 成功但文件不存在 → 空表，身份账照拉、books 照链（原来整册报失败）。"""
    import subprocess as _sp
    from guji_manager import ai_ow_cards as W
    cmds = []
    home, wsd = tmp_path / "home", tmp_path / "ws"

    def fake(cmd, **kw):
        cmds.append(cmd)
        if "books/16.yaml" in cmd:
            (home / "main" / "wsx" / "books").mkdir(parents=True, exist_ok=True)
            (home / "main" / "wsx" / "books" / "16.yaml").write_text("x", encoding="utf-8")
        return _sp.CompletedProcess(cmd, 0, '{"files": 0}', "")
    monkeypatch.setattr(W.subprocess, "run", fake)
    assert W._pull_items("wsx", wsd, home, "16", ["016", "16"]) == ("16", [])
    assert any("feedback/uid/16.jsonl" in c for c in cmds) and (wsd / "books").is_symlink()

    def broken(cmd, **kw):
        return _sp.CompletedProcess(cmd, 1, "", "HTTP 500")
    monkeypatch.setattr(W.subprocess, "run", broken)
    import pytest
    with pytest.raises(RuntimeError):
        W._pull_items("wsx", tmp_path / "ws2", tmp_path / "home2", "16", ["016"])
