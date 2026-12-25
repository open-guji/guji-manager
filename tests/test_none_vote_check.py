import json

from guji_manager.ops import none_vote_check as N


def v(choice, rej="", **k):
    return {"choice": choice, "rejected": rej, **k}


def test_classify():
    c = N.classify
    assert c(v("都不是", "熹"), "熹", False, False, True) == "漏挂"
    assert c(v("都不是", "熹"), "熹", True, False, True) == "已挂待审"
    assert c(v("都不是", "熹"), "熹", False, True, True) == "后来有人裁"
    assert c(v("都不是", "熹"), "熹", False, "?", True).startswith("时间不明")
    assert c(v("都不是", "熹"), "喜", False, False, True) == "书文已换字，没挂"
    assert c(v("都不是", "熹"), "□", False, False, True) == "书文空／□"
    assert c(v("看不清"), "丰", False, False, True) == "漏挂-看不清"
    assert c(v("看不清"), None, False, False, False) == "读不到书文／没有该 u"
    assert c(v("都不是本族字", "*现字"), "析", False, False, True) == "漏挂"
    assert c(v("都不是", ""), "字", False, False, True) == "漏挂"


def test_votes_from_events_and_tsv(tmp_path):
    ev = {"ts": "2026-12-25T01:00:00Z", "target": {"key": "05:25:6:10", "anchor": {"u": 3952}},
          "payload": {"v": "skip", "retract": True, "note": "二选一卡：都不是但没填字，放回待审", "label_origin": "x 在二选一卡点选（参校 熹／机器 喜）"}}
    ok = {"ts": "t", "target": {"key": "05:1:1:1", "anchor": {"u": 1}}, "payload": {"v": "confirm", "shape": "熹"}}
    f = tmp_path / "e.jsonl"
    f.write_text(json.dumps(ev, ensure_ascii=False) + "\n" + json.dumps(ok, ensure_ascii=False) + "\n")
    got = N.votes_from_events(str(f))
    assert len(got) == 1 and got[0]["rejected"] == "熹喜" and got[0]["choice"] == "都不是" and got[0]["cell"] == "25:6:10" and got[0]["vol"] == "05"
    t = tmp_path / "v.tsv"
    t.write_text("册:页:列:格\tu\t点选\t现字在本族\n022:110:6:5\t18651\t都不是本族字\t是\n038:145:6:10\t28649\t看不清\t是\n", encoding="utf-8")
    got = N.votes_from_tsv(str(t))
    assert got[0]["vol"] == "022" and got[0]["cell"] == "110:6:5" and got[0]["rejected"] == "*现字"


def test_check_flags_missing_card(monkeypatch):
    from guji_manager import land_web as LW
    monkeypatch.setattr(N, "_book_chars", lambda root, ws, vol: {7: ("1:1:1", "熹"), 8: ("1:1:2", "平")})
    monkeypatch.setattr(LW, "open_cards", lambda db, ws, us, cells=None: {("5", 8): {"t": "x", "id": "pi_1"}})
    monkeypatch.setattr(N, "_later_human", lambda db, ws, votes: {})
    votes = [{"vol": "05", "cell": "1:1:1", "u": 7, "choice": "都不是", "rejected": "熹", "ts": ""},
             {"vol": "05", "cell": "1:1:2", "u": 8, "choice": "都不是", "rejected": "平", "ts": ""}]
    rows = N.check("w", votes, "/x", db=object())
    assert [r[7] for r in rows] == ["漏挂", "已挂待审"]


def test_cluster_table_current_char_outside_family():
    assert N.classify(v("都不是本族字", "*已换"), "析", False, False, True) == "书文已换字，没挂"


def test_check_real_time_compare(monkeypatch):
    from guji_manager import land_web as LW
    monkeypatch.setattr(N, "_book_chars", lambda root, ws, vol: {7: ("1:1:1", "熹")})
    monkeypatch.setattr(LW, "open_cards", lambda db, ws, us, cells=None: {})
    monkeypatch.setattr(N, "_later_human", lambda db, ws, votes: {("5", 7): "2026-12-20T00:00:00Z"})
    base = {"vol": "05", "cell": "1:1:1", "u": 7, "choice": "都不是", "rejected": "熹"}
    assert N.check("w", [{**base, "ts": "2026-12-19T00:00:00Z"}], "/x", db=object())[0][7] == "后来有人裁"
    assert N.check("w", [{**base, "ts": "2026-12-21T00:00:00Z"}], "/x", db=object())[0][7] == "漏挂"
    assert N.check("w", [{**base, "ts": ""}], "/x", db=object())[0][7].startswith("时间不明")
