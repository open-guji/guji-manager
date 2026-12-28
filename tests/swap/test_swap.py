"""换单 driver 里不连网的部分：册号展开、分批、账本核对、状态读写。"""

import json

import pytest

from guji_manager import swap


def test_parse_books_expands_ranges_and_dedups():
    assert swap.parse_books("vol20-vol22,vol21,vol30") == ["vol20", "vol21", "vol22", "vol30"]
    assert swap.parse_books("20-22") == ["20", "21", "22"]      # 纯数字册名（全唐文、史記）也能写区间
    with pytest.raises(SystemExit):
        swap.parse_books("vol1-3")


def test_chunks():
    assert list(swap.chunks(list(range(7)), 3)) == [[0, 1, 2], [3, 4, 5], [6]]


def test_ledger_problem():
    ok = {"glyphs.jsonl": 3381, "exemplars.jsonl": 21928, "admissions.jsonl": 22002}
    assert swap.ledger_problem(ok, None) is None
    assert swap.ledger_problem(ok, dict(ok)) is None
    assert "空文件" in swap.ledger_problem({**ok, "glyphs.jsonl": 0}, ok)
    assert "降到" in swap.ledger_problem({**ok, "exemplars.jsonl": 100}, ok)      # 少了九成
    assert swap.ledger_problem({**ok, "exemplars.jsonl": 21000}, ok) is None      # 少一点不拦


def test_ledger_counts(tmp_path):
    store = tmp_path / "output" / "glyph_store"
    store.mkdir(parents=True)
    (store / "glyphs.jsonl").write_text("a\nb\n")
    got = swap.ledger_counts(tmp_path)
    assert got == {"glyphs.jsonl": 2, "exemplars.jsonl": 0, "admissions.jsonl": 0}


def test_state_roundtrip(tmp_path):
    p = tmp_path / "x" / "state.json"
    assert swap.load_state(p) == {"books": {}}
    swap.save_state(p, {"books": {"vol20": {"status": "verified"}}})
    assert json.loads(p.read_text())["books"]["vol20"]["status"] == "verified"


def test_resume_skips_issued_books(tmp_path, monkeypatch):
    """上次已换好单（done／publish-mismatch）的册，续跑时只补发布，不再进 land。"""
    import argparse
    ws = tmp_path
    sp = ws / "state.json"
    swap.save_state(sp, {"books": {"vol20": {"status": "done"}, "vol21": {"status": "publish-mismatch"},
                                   "vol22": {"status": "verified"}, "vol23": {"status": "need-A33"}}})
    monkeypatch.setattr(swap, "precheck", lambda ws, state, *a: None)
    monkeypatch.setattr(swap, "current_main", lambda ws, b: None)
    a = argparse.Namespace(workspace=str(ws), state=str(sp), text_id="tbk0000000", cv=str(ws), book_text=str(ws),
                           books="vol20-vol24", batch_size=6, dry_run=True)
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        swap.cmd_run(a)
    out = json.loads(buf.getvalue().strip().splitlines()[-1])
    assert out["publish_only"] == ["vol20", "vol21"]
    assert out["todo"] == ["vol23", "vol24"]


def test_data_problem(tmp_path):
    assert "待收字登记表" in swap.data_problem(tmp_path) and "语料" in swap.data_problem(tmp_path)
    (tmp_path / "config" / "pua").mkdir(parents=True)
    (tmp_path / "config" / "pua" / "glyph_pending_codes.json").write_text("[]")
    assert "待收字登记表" not in swap.data_problem(tmp_path)
    (tmp_path / "corpus" / "daizhige").mkdir(parents=True)
    (tmp_path / "corpus" / "daizhige" / "0001.jsonl").write_text("{}\n")
    assert swap.data_problem(tmp_path) is None


def test_parse_books_numeric_and_chapter():
    from guji_manager import swap as S
    assert S.parse_books("001-003,010") == ["001", "002", "003", "010"]
    assert S.parse_books("01-02") == ["01", "02"]
    assert S.parse_books("vol9-vol10") == ["vol09", "vol10"]
    assert S.chapter_of("vol07") == "007" and S.chapter_of("07") == "07" and S.chapter_of("045") == "045"   # 11-28：纯数字册名按名字位数（册号位数统一）


@pytest.mark.needs_disk
def test_precheck_nondianben_data_problem_not_fatal(tmp_path, monkeypatch, capsys):
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setenv("GUJI_ACTOR", "t")
    monkeypatch.setattr("guji_manager.datastore.workcopy.data_dir", lambda w: tmp_path / "dd")
    monkeypatch.setattr(swap, "ledger_counts", lambda dd: {})
    state = {"books": {}}
    swap.precheck(ws, state, "995ejelvk0")          # 全唐文：数据目录没有殿本的数据，不拦
    assert "非殿本，不拦" in capsys.readouterr().err
    try:
        swap.precheck(ws, state)                    # 殿本：照拦
        assert False
    except SystemExit as e:
        assert "待收字登记表" in str(e)


def test_new_main_voids_old_verdict(tmp_path, monkeypatch):
    """状态按册＋主包记：上次 verified 是基于旧 main 的，标了新 main 就重做（全唐文 11-20 d2）。"""
    import argparse, io, contextlib
    sp = tmp_path / "state.json"
    swap.save_state(sp, {"books": {"vol20": {"status": "verified", "main": "c1"},
                                   "vol21": {"status": "verified", "main": "d2"},
                                   "vol22": {"status": "verified"}}})
    monkeypatch.setattr(swap, "precheck", lambda ws, state, *a: None)
    monkeypatch.setattr(swap, "current_main", lambda ws, b: "d2")
    a = argparse.Namespace(workspace=str(tmp_path), state=str(sp), text_id="tbk0000000", cv=str(tmp_path),
                           book_text=str(tmp_path), books="vol20-vol22", batch_size=6, dry_run=True)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        swap.cmd_run(a)
    out = json.loads(buf.getvalue().strip().splitlines()[-1])
    assert out["todo"] == ["vol20"]          # 旧 main 的 verified 作废；同 main、没记 main 的照旧跳过


def test_auto_clean_only_removes_finished_books(tmp_path):
    from guji_manager.swap import auto_clean
    for b in ("vol01", "vol02"):
        d = tmp_path / "_packs" / "lbl" / b
        d.mkdir(parents=True)
        (d / "x").write_bytes(b"0" * 10)
    state = {"books": {"vol01": {"status": "verified"}, "vol02": {"status": "done"}}}
    auto_clean(tmp_path, state)
    assert not (tmp_path / "_packs" / "lbl" / "vol01").exists()
    assert (tmp_path / "_packs" / "lbl" / "vol02").exists()


def test_publish_failure_is_not_verified(tmp_path, monkeypatch):
    """11-24 全唐文 011：proofing-sync 失败却记 verified。发站不是 success 一律 publish-mismatch。"""
    import guji_manager.swap as S
    monkeypatch.setattr(S, "audit_books", lambda *a, **k: None)
    monkeypatch.setattr(S, "publish_batch", lambda books, text_id: "failure")
    import guji_manager.land as L
    monkeypatch.setattr(L, "verify_live", lambda *a, **k: True)          # 线上碰巧读得到也不算
    state = {"books": {"011": {"status": "done"}}}
    S.publish_and_verify(tmp_path, ["011"], "t", state, tmp_path / "s.json", sync=False)
    assert state["books"]["011"]["status"] == "publish-mismatch"
    monkeypatch.setattr(S, "publish_batch", lambda books, text_id: "success")
    S.publish_and_verify(tmp_path, ["011"], "t", state, tmp_path / "s.json", sync=False)
    assert state["books"]["011"]["status"] == "verified"


def test_land_chunk_verdicts(tmp_path, monkeypatch):
    """一批一次 guji land：有变＝verified（发站成功）、没变＝fresh、拒绝＝blocked；没有 main 包的册 blocked，取包失败 land-failed。"""
    import guji_manager.swap as S
    calls = []

    class R:
        def __init__(self, rc=0, out=""):
            self.returncode, self.stdout, self.stderr = rc, out, ""

    def fake(cmd, **k):
        calls.append(cmd)
        if "fetch" in cmd:
            return R(1) if "vol03" in cmd else R()
        return R(0, 'x\n{"changed": ["vol01"], "unchanged": ["vol02"], "blocked": {}}\n')

    monkeypatch.setattr(S.subprocess, "run", fake)
    res = S.land_chunk(tmp_path, ["vol01", "vol02", "vol03", "vol04"], "t", {"vol01": "a", "vol02": "b", "vol03": "c", "vol04": None},
                       str(tmp_path / "bt"), tmp_path / "l.log")
    assert {b: r["verdict"] for b, r in res.items()} == {"vol01": "verified", "vol02": "fresh", "vol03": "land-failed", "vol04": "blocked"}
    land = [c for c in calls if "land" in c][0]
    assert land[land.index("land") + 1] == "vol01,vol02" and "--apply" in land and "--text-apply" in land
    assert not any("auto_cycle" in " ".join(map(str, c)) or "republish" in " ".join(map(str, c)) for c in calls)


def test_land_chunk_publish_failure_and_blocked(tmp_path, monkeypatch):
    import guji_manager.swap as S

    class R:
        def __init__(self, rc=0, out=""):
            self.returncode, self.stdout, self.stderr = rc, out, ""

    def fake(cmd, **k):
        return R() if "fetch" in cmd else R(3, '{"changed": ["vol01"], "unchanged": [], "blocked": {"vol02": {"why": "挪格"}}}\n')

    monkeypatch.setattr(S.subprocess, "run", fake)
    res = S.land_chunk(tmp_path, ["vol01", "vol02"], "t", {"vol01": "a", "vol02": "b"}, "bt", tmp_path / "l.log", text_apply=False)
    assert res["vol01"]["verdict"] == "publish-mismatch" and res["vol02"]["verdict"] == "blocked"


def test_land_chunk_unchanged_but_text_left_is_not_fresh(tmp_path, monkeypatch):
    """条目已是新包（上次推完条目撞 StaleBase）、book-text 没跟上：记 text-pending，不记 fresh（GM4 12-03 030 b14）。"""
    import guji_manager.swap as S

    class R:
        def __init__(self, rc=0, out=""):
            self.returncode, self.stdout, self.stderr = rc, out, ""

    def fake(cmd, **k):
        return R() if "fetch" in cmd else R(0, '{"changed": [], "unchanged": ["030", "031"], "text_left": {"030": "guard-stop"}}\n')

    monkeypatch.setattr(S.subprocess, "run", fake)
    res = S.land_chunk(tmp_path, ["030", "031"], "t", {"030": "a", "031": "b"}, "bt", tmp_path / "l.log")
    assert res["030"]["verdict"] == "text-pending" and "guard-stop" in res["030"]["why"]
    assert res["031"]["verdict"] == "fresh"


def test_chapter_of_follows_book_yaml_width(tmp_path, monkeypatch):
    """册号位数统一后章号按册 yaml 的 volume_width 取：史記 vol17 → 17，不再补成三位 017（11-28）。"""
    (tmp_path / "books").mkdir()
    (tmp_path / "books" / "17.yaml").write_text("volume: 17\nvolume_width: 2\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_WORKSPACE", str(tmp_path))
    assert swap.chapter_of("vol17") == "17"
    assert swap.chapter_of("17") == "17"
    assert swap.chapter_of("vol01") == "001"      # 没有册 yaml：老规矩三位
    assert swap.chapter_of("1") == "1"            # 纯数字册名按名字位数
    assert swap.chapter_variants("17") == ["17", "017"] or "17" in swap.chapter_variants("17")
