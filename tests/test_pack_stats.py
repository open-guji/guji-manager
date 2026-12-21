"""pack_stats：存包时算好人审率分子分母；pack_of 取某包标签的数；progress_sync 认得「存包时已算好的」。"""
import json

from guji_manager import pack_stats as PS
from guji_manager import progress_sync as SY


def mk(root, book, pages):
    d = root / book / "seed_admit"
    d.mkdir(parents=True)
    for i, chars in enumerate(pages):
        (d / f"p{i:03d}.json").write_text(json.dumps({"seed_admit": {"columns": [{"chars": [{"id": f"{i}:{j}", "admit": a} for j, a in enumerate(chars)]}]}}), encoding="utf-8")


def test_count(tmp_path):
    mk(tmp_path, "vol1", [[True, True, False], [False, True]])
    assert PS.count(tmp_path, "vol1") == {"cells": 5, "review": 2, "judged": 0, "pages": 2}
    assert PS.count(tmp_path, "nope") is None
    (tmp_path / "vol1" / "seed_admit" / "p009.json").write_text("{坏", encoding="utf-8")
    assert PS.count(tmp_path, "vol1") is None       # 有一页读不了，数不准就不写


def test_merged_keeps_recent():
    old = {f"r{i}": {"cells": 10, "review": 1, "at": f"2026-11-0{i}T00:00:00Z"} for i in range(1, 9)}
    d = PS.merged(old, "r9", {"cells": 1000, "review": 2}, "2026-11-09T00:00:00Z")
    assert len(d) == PS.KEEP and "r1" not in d and d["r9"]["rate"] == 0.002


def test_record_skips_partial_and_no_db(tmp_path, monkeypatch):
    mk(tmp_path, "vol1", [[True]])
    monkeypatch.delenv("NEON_DATABASE_URL", raising=False)
    monkeypatch.delenv("GUJI_DATA_PG_DSN", raising=False)
    assert PS.record("vol1", "x", tmp_path) is False
    monkeypatch.setenv("NEON_DATABASE_URL", "postgres://x")
    assert PS.record("vol1", "x", tmp_path, steps=["seed_admit"]) is False   # 只存了几步的包不算整册


def test_pack_of():
    ex = {"cv.packs": {"r7": {"cells": 100, "review": 2, "at": "t"}}, "cv.pack": {"label": "r5", "cells": 90, "review": 3}}
    assert PS.pack_of(ex, "r7")["review"] == 2
    assert PS.pack_of(ex, "r5")["review"] == 3 and PS.pack_of(ex, "r6") is None and PS.pack_of(None, "r7") is None


def test_find_stale_marks_from_packs():
    v = {"book": "b", "vol": "001", "ws": None,
         "extra": {"a31.main": {"label": "r7"}, "cv.pack": {"label": "r5"}, "cv.packs": {"r7": {"cells": 100, "review": 2}}}}
    st = SY.find_stale([v], {}, {})
    assert st["packs"][0]["from_packs"] is True
    v["extra"].pop("cv.packs")
    assert SY.find_stale([v], {}, {})["packs"][0]["from_packs"] is False


def test_is_pending_excluded_with_human_char():
    """排除名单上人已给字／判残／判非字的不算待审；没人给字的排除格仍算（11-09 用户定）。"""
    ex = lambda **ev: {"admit": False, "doubts": ["excluded"], "evidence": ev}
    assert PS.is_pending({"admit": True}) is False
    assert PS.is_pending({"admit": False, "doubts": ["库 unsure"]}) is True
    assert PS.is_pending(ex(excluded="human:seg_defect", human_char="學")) is False
    assert PS.is_pending(ex(excluded="gate:crop_defect", human_char="開")) is False
    assert PS.is_pending(ex(excluded="human:not_a_char")) is False
    assert PS.is_pending(ex(excluded="human:damaged", damaged=True)) is False
    assert PS.is_pending(ex(excluded="gate:crop_defect")) is True
    assert PS.is_pending(ex(excluded="human:seg_defect")) is False      # 人判切坏没给字：人看过，交切分线


def test_count_skips_human_ruled(tmp_path):
    """格上有人裁事件（网站投「切坏」不进排除名单）的不算待审。"""
    mk(tmp_path, "vol1", [[True, False, False]])
    assert PS.count(tmp_path, "vol1")["review"] == 2
    assert PS.count(tmp_path, "vol1", {"0:1"})["review"] == 1


def test_push_hook_defaults_to_record(monkeypatch):
    """datastore.packs 不 import pack_stats：存包后的钩子按名字晚绑定，缺省就是 pack_stats.record。"""
    from guji_manager.datastore import packs as PK
    calls = []
    monkeypatch.setattr(PS, "record", lambda *a: calls.append(a) or True)
    PK._after_push("vol01", "g1", "/r", None)
    assert calls == [("vol01", "g1", "/r", None)]
    monkeypatch.setattr(PK, "AFTER_PUSH", [lambda *a: calls.append(("x",) + a)])
    PK._after_push("vol01", "g2", "/r", ["seed_admit"])
    assert calls[-1] == ("x", "vol01", "g2", "/r", ["seed_admit"])


def test_partial_page_pack_not_written(tmp_path, monkeypatch):
    """12-20 巡检：局部页包（定字页数＜原图页数）不写看板，cells 只认全册口径。"""
    mk(tmp_path, "vol1", [[True, False]])
    (tmp_path / "vol1" / "_raw_index.json").write_text(json.dumps({"1.png": {}, "2.png": {}, "3.png": {}}), encoding="utf-8")
    assert PS.raw_pages(tmp_path, "vol1") == 3
    st = PS.count(tmp_path, "vol1")
    assert PS.partial(st, 3) and not PS.partial(st, 1) and not PS.partial(st, None)
    monkeypatch.setenv("GUJI_DATA_SQLITE", "x")
    monkeypatch.setattr(PS, "human_ruled_keys", lambda b, **k: set())
    called = []
    import guji_manager.online_lists as OL
    monkeypatch.setattr(OL, "board_ident", lambda *a, **k: called.append(1) or ("b", "01"))
    assert PS.record("vol1", "x", tmp_path) is False and not called


def test_board_ident_uses_volume_width(monkeypatch):
    """看板册号按全书册号位数（史記 01），不用 book-text 章号（001）。"""
    import guji_manager.online_lists as OL
    import guji_manager._cv as CV
    from types import SimpleNamespace
    monkeypatch.setattr(OL, "ident", lambda b, ws=None: ("abcdefghij", "001"))
    monkeypatch.setattr(CV, "volume_of", lambda b: SimpleNamespace(label="01"), raising=False)
    assert OL.board_ident("01") == ("abcdefghij", "01")
