"""人裁晚于该页定字产物且没体现在包里（ops/stale_human）：该拦的拦、字相同的只提示、没记时间按内容比、存包不拦标 main 拦。"""
from guji_manager import waive as _waive
import json

from guji_manager.ops import pack_pages as PG
from guji_manager.ops import stale_human as SH

T0 = 1_800_000_000.0           # 产物时间（秒）


def _pack(tmp_path, pages):
    """pages：{页: (产物时间或 None, [(格号, 字, 放行)])}"""
    d = tmp_path / "bk" / "char_decide"
    d.mkdir(parents=True)
    mf = []
    for pg, (ts, cells) in pages.items():
        cols = {}
        for key, ch, adm in cells:
            col = int(key.split(":")[2])
            cols.setdefault(col, []).append({"id": key, "char": ch, "admit": adm, "provenance": "human" if adm else None, "slot": int(key.split(":")[3]), "sub": None})
        (d / f"p{pg:04d}.json").write_text(json.dumps({"seed_admit": {"columns": [{"col": c, "chars": v} for c, v in cols.items()]}}), encoding="utf-8")
        if ts is not None:
            mf.append({"key": f"p{pg:04d}", "ts": ts, "status": "ok"})
    (d / "_manifest.jsonl").write_text("".join(json.dumps(r) + "\n" for r in mf), encoding="utf-8")
    return tmp_path


def _ev(key, val, off, level="human"):
    import datetime
    t = datetime.datetime.fromtimestamp(T0 + off, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"level": level, "unit": "cell", "kind": "confirm", "cell_key": key, "value": val, "ts": t, "batch": "B"}


def test_late_human_not_reflected_blocks_same_char_only_noted(tmp_path):
    root = _pack(tmp_path, {107: (T0, [("001:107:2:17", "𡨥", False)]), 154: (T0, [("001:154:8:23", "算", True)]),
                            9: (T0, [("001:9:1:1", "甲", True)])})
    rows = [_ev("001:107:2:17", "寇", 3600), _ev("001:154:8:23", "算", 3600), _ev("001:9:1:1", "乙", -3600)]    # 9 页的人裁早于产物：不拦
    r = SH.scan(root, "bk", rows)
    assert r["pages"] == [107] and r["same"] == 1 and r["blocked"][0]["pack"] == "𡨥"
    assert "107" in SH.summary(r)


def test_not_admitted_same_char_still_blocks_and_later_override_wins(tmp_path):
    root = _pack(tmp_path, {5: (T0, [("001:5:1:1", "寇", False)])})
    assert SH.scan(root, "bk", [_ev("001:5:1:1", "寇", 3600)])["pages"] == [5]               # 字同但没放行：不算体现
    rows = [_ev("001:5:1:1", "壯", 3600), _ev("001:5:1:1", "寇", 7200)]                       # 同格取最新一条
    assert SH.latest_human(rows)["001:5:1:1"]["value"] == "寇"
    assert SH.scan(root, "bk", [_ev("001:5:1:1", "寇", 3600, level="ai")])["pages"] == []    # 非用户人裁不管


def test_no_manifest_ts_compares_by_content(tmp_path):
    root = _pack(tmp_path, {7: (None, [("001:7:1:1", "甲", True), ("001:7:1:2", "乙", True)])})
    r = SH.scan(root, "bk", [_ev("001:7:1:1", "甲", -999999), _ev("001:7:1:2", "丙", -999999)])
    assert r["pages"] == [7] and r["same"] == 1 and r["no_ts_pages"] == [7]


def test_check_records_but_push_not_blocked_promote_blocked(tmp_path):
    root = _pack(tmp_path, {107: (T0, [("001:107:2:17", "𡨥", False)])})
    pc = PG.check(root, "bk", ws="w", human_rows=[_ev("001:107:2:17", "寇", 3600)], blank={})
    assert pc["stale_human"]["pages"] == [107]
    assert not [b for b in PG.blocks(pc, for_push=True) if "人裁晚于" in b]
    assert [b for b in PG.blocks(pc) if "人裁晚于" in b and "--from char_decide" in b]
    ok = PG.blocks(pc, {107}, "看过图，人裁另行落")                                          # 写明理由可放行
    assert not [b for b in ok if "人裁晚于" in b]


def test_submit_note_without_snapshot_says_unchecked():
    from guji_manager.jobs import submit_light as SL
    n = SL.stale_human_note({"pages": "107,160"}, {"page_check": {"stale_human": {"pages": [107]}}}, [])
    assert n and "没查" in n[0]                                        # 旧包没快照：明说没查
    assert SL.stale_human_note({"pages": "all"}, {"page_check": {}}, []) == []


def _stored(tmp_path):
    """底包先存：107 页没放行（机器字 𡨥），154 页人裁放行；存包时还没有任何人裁。"""
    root = _pack(tmp_path, {107: (T0, [("001:107:2:17", "𡨥", False)]), 154: (T0, [("001:154:8:23", "算", True)])})
    pc = PG.check(root, "bk", ws="w", human_rows=[], blank={})
    return pc


def test_late_human_after_push_is_caught_live_by_submit_promote_swap(tmp_path, monkeypatch):
    """存包那刻没有人裁；之后写一条不同字的人裁：交部分页单要提醒，标 main 要拦，换包／落库（main_block）要停；人裁字相同的不拦。"""
    from guji_manager.datastore import packs as P
    from guji_manager.jobs import submit_light as SL
    pc = _stored(tmp_path)
    assert pc["stale_human"]["pages"] == [] and pc["snapshot"]["decide_ts"] and "001:154:8:23" in pc["snapshot"]["human_cells"]
    later = [_ev("001:107:2:17", "寇", 7200), _ev("001:154:8:23", "算", 7200)]      # 107：不同字；154：同字且包里是 human
    monkeypatch.setattr(SH, "central_rows", lambda ws, book: later)
    monkeypatch.setattr(P, "_ws_name", lambda: "ws")
    assert SH.live(pc, later)["pages"] == [107]
    # 交部分页单（没选 107）：提醒
    notes = SL.stale_human_note({"pages": "154", "book": "bk"}, {"page_check": pc}, None)
    assert notes and "107" in notes[0]
    assert SL.stale_human_note({"pages": "107", "book": "bk"}, {"page_check": pc}, None) == []
    # 标 main：拦
    man = {"cv_version": "0.12.17", "page_check": pc}
    monkeypatch.setattr(P, "_client", lambda: object())
    monkeypatch.setattr(P, "_call", lambda *a, **k: json.dumps(man).encode())
    monkeypatch.setattr(P, "_bucket", lambda s: "exp")
    monkeypatch.setattr(P, "_ws_name", lambda: "ws")
    import pytest
    with pytest.raises(ValueError, match="存包后又有用户人裁没体现"):
        P.promote("bk", "lbl")
    # 换包／落库前：停
    monkeypatch.setattr(P, "main_label", lambda b: "lbl")
    monkeypatch.setattr(P, "pack_manifest", lambda b, l, *a, **k: man)
    _waive.revoke(monkeypatch, "allow_stale_human")
    from guji_manager.replay_main import stale_main_block
    with pytest.raises(SystemExit):
        stale_main_block(["bk"], "swap run")
    _waive.grant(monkeypatch, "allow_stale_human")
    stale_main_block(["bk"], "swap run")


def test_unchecked_is_stated_not_passed(tmp_path):
    pc = _stored(tmp_path)
    assert SH.live(pc, None)["status"] == "unchecked"                         # 没读到决定表
    assert SH.live({"failed": {}}, [])["status"] == "unchecked"               # 旧包没快照
    assert SH.live(pc, [])["status"] == "ok"


def test_local_rows_merges_volume_spellings(tmp_path, monkeypatch):
    """补记行落在 001.jsonl、包里册名是 01：两个文件都要读，键首段统一（12-23 殿本 01:88:6:6b 误报）。"""
    import json
    from guji_manager.ops import stale_human as SH
    import guji_manager.decisions_sync as DS
    d = tmp_path / "feedback" / "decisions"
    d.mkdir(parents=True)
    (d / "01.jsonl").write_text(json.dumps({"cell_key": "01:88:6:6b", "value": "總", "ts": "2026-12-05T06:54:07Z"}) + "\n")
    (d / "001.jsonl").write_text(json.dumps({"cell_key": "001:88:6:6b", "value": "務", "ts": "2026-12-22T02:05:21Z"}) + "\n")
    monkeypatch.setattr(DS, "_dirs", lambda *a, **k: (d, d / "pending"))
    rows = SH.local_rows("ws", "01")
    assert {r["value"] for r in rows} == {"總", "務"} and {r["cell_key"] for r in rows} == {"01:88:6:6b"}
    assert SH.local_rows("ws", "02") is None


def test_central_rows_reads_all_volume_spellings(monkeypatch):
    """换包／标 main 前读中心库：01 与 001 两种册名写法都取，晚到的补记「務」不能漏。"""
    from guji_manager.ops import stale_human as SH
    import guji_manager.decisions_client as DC
    data = {"01": [{"id": "a", "cell_key": "01:88:6:6b", "value": "總"}],
            "001": [{"id": "b", "cell_key": "001:88:6:6b", "value": "務"}]}

    class C:
        def rows_page(self, ws, since_seq=0, level=None, book=None, **k):
            return list(data.get(book, [])), 0, False
    monkeypatch.setattr(DC, "DecisionsClient", C)
    rows = SH.central_rows("w", "01")
    assert {r["value"] for r in rows} == {"總", "務"} and {r["cell_key"] for r in rows} == {"01:88:6:6b"}


def test_central_rows_counts_confirmed_reader_ballots(monkeypatch):
    """网站票先记 reader 级，land-web 核过置 confirmed=1 才算人裁（Web 12-24）：central_rows 要读到，且不读未确认的。"""
    from guji_manager import decisions_client
    from guji_manager.ops import stale_human

    data = {"human": [{"id": "h1", "cell_key": "01:1:1:1"}],
            "reader": [{"id": "r1", "level": "reader", "confirmed": 1, "cell_key": "01:1:1:2", "by": "member:x"},
                       {"id": "r2", "level": "reader", "confirmed": 0, "cell_key": "01:1:1:3", "by": "member:x"}]}

    class Fake:
        def rows_page(self, ws, since_seq=0, level=None, book=None, **kw):
            return (data[level] if book == "01" else []), 0, False

    monkeypatch.setattr(decisions_client, "DecisionsClient", Fake)
    ids = {r["id"] for r in stale_human.central_rows("w", "01") or []}
    assert ids == {"h1", "r1"}
