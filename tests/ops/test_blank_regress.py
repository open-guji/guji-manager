from guji_manager.ops import blank_regress as B


def _doc(cells):
    return {"pages": [{"page": 1, "columns": [{"cells": [{"u": u, "c": c, "a": f"1:1:{u}"} for u, c in cells]}]}]}


def test_regressed_only_char_to_blank_same_u():
    old = _doc([(1, "恭"), (2, "□"), (3, "甲"), (4, "乙")])
    new = _doc([(1, "□"), (2, "□"), (3, "甲"), (5, "□")])
    assert [r["u"] for r in B.regressed(old, new)] == [1]            # 2 本来就是 □，4 被删，5 是新增


def test_no_card_filters_open_cards_and_nochar():
    found = {"31": [{"u": 1, "a": "a", "page": 1, "old": "恭"}, {"u": 2, "a": "b", "page": 1, "old": "甲"}, {"u": 3, "a": "c", "page": 1, "old": "乙"}]}
    rows = B.no_card("w", found, cards_fn=lambda us: {("31", 1)}, nochar_fn=lambda names: {("31", 2)})
    assert [r["u"] for r in rows] == [3]


def test_gate_blocks_and_waive(monkeypatch, tmp_path):
    from guji_manager import waive as W
    from guji_manager.ops import blank_regress as B
    rows = [{"u": 5, "a": "1:1:1:1", "page": 1, "old": "甲"}]
    monkeypatch.setattr(B, "find", lambda ws, o, n, r: {"01": rows})
    monkeypatch.setattr(B, "no_card", lambda ws, f: [{"册": "01", **rows[0]}])
    monkeypatch.setattr(W, "reason", lambda g: "")
    why, got = B.gate(tmp_path, "ws", "a", "b", tmp_path / "x.tsv")
    assert why and "blank_regress_waive" in why and len(got) == 1 and (tmp_path / "x.tsv").exists()
    monkeypatch.setattr(W, "reason", lambda g: "已核 GUJI-1")
    assert B.gate(tmp_path, "ws", "a", "b")[0] is None


def test_gate_unreadable_db_is_not_pass(monkeypatch, tmp_path):
    from guji_manager import waive as W
    from guji_manager.ops import blank_regress as B
    monkeypatch.setattr(B, "find", lambda ws, o, n, r: {"01": [{"u": 1}]})
    def boom(ws, f): raise RuntimeError("db")
    monkeypatch.setattr(B, "no_card", boom)
    monkeypatch.setattr(W, "reason", lambda g: "")
    assert B.gate(tmp_path, "ws", "a", "b")[0]


def _mk_repo(tmp_path):
    import json, subprocess
    def g(*a): return subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *a], capture_output=True, text=True, check=True).stdout
    g("init", "-q")
    def put(vol, c):
        d = tmp_path / "Book/a/b/c/ws1/default"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{vol}.char.json").write_text(json.dumps({"pages": [{"page": 1, "columns": [{"cells": [{"u": 7, "a": "1:1:1", "c": c}]}]}]}), encoding="utf-8")
    return g, put


def test_guard_commit_blocks_resets_then_passes_after_cards(monkeypatch, tmp_path):
    from guji_manager import waive as W
    from guji_manager.ops import blank_regress as B
    g, put = _mk_repo(tmp_path)
    put("01", "甲"); put("02", "乙"); g("add", "-A"); g("commit", "-qm", "base")
    base = g("rev-parse", "HEAD").strip()
    monkeypatch.setattr(W, "reason", lambda gate: "")
    cards = set()
    monkeypatch.setattr(B, "no_card", lambda ws, f: [{"册": v, **r} for v, rs in f.items() for r in rs if (v, r["u"]) not in cards])
    # 册 01 退成 □ 无卡：被拦、本地提交退回
    put("01", "□"); g("add", "-A"); g("commit", "-qm", "revert01")
    why = B.guard_commit(tmp_path, base, tmp_path)
    assert why and g("rev-parse", "HEAD").strip() == base and (tmp_path / "blank_no_card.tsv").exists()
    # 册 02 是别的册：不受影响，照落
    put("02", "丙"); g("add", "-A"); g("commit", "-qm", "ok02")
    assert B.guard_commit(tmp_path, base, tmp_path) is None
    base2 = g("rev-parse", "HEAD").strip()
    # 书线开完卡后重跑 01，不用放行就通过
    cards.add(("01", 7))
    put("01", "□"); g("add", "-A"); g("commit", "-qm", "revert01-again")
    assert B.guard_commit(tmp_path, base2, tmp_path) is None
