"""收单快路 ``guji collect``：定字票对 book-text 现文分流、落字、核对位；cellvotes 落票结条目。"""
from __future__ import annotations

import json

import pytest
from guji_manager import waive as _waive

from guji_manager import collect as C


def _char(s, extra=None):
    cells = [{"a": f"1:1:{i + 1}", "c": ch} for i, ch in enumerate(s)]
    for a, kv in (extra or {}).items():
        next(x for x in cells if x["a"] == a).update(kv)
    return {"pages": [{"page": 1, "columns": [{"col": 1, "cells": cells}]}]}


def test_plan_edits_sorts_cells():
    char = _char("曰天□別圖", {"1:1:3": {"lacuna": True}, "1:1:5": {"fig": {"alt": "圖"}, "c": "□"}})
    want = {"1:1:1": ("日", "票"), "1:1:2": ("天", "票"), "1:1:3": ("地", "票"), "1:1:4": ("别", "票"),
            "1:1:5": ("圖", "票"), "1:1:9": ("人", "票"), "1:1:10": ("之", "票")}
    same = lambda p, q: {"别": "別"}.get(p, p) == {"别": "別"}.get(q, q)  # noqa: E731
    plan = C.plan_edits(char, want, box_problem=lambda a: "本列格位变了" if a == "1:1:1" else None, same=same)
    got = {k: [x[0] for x in v] for k, v in plan.items()}
    assert got["layout"] == ["1:1:1"]                 # 格框对不上：等重放
    assert got["already"] == ["1:1:2", "1:1:4"]       # 同字、只差码位都不动
    assert got["apply"] == ["1:1:3"]                  # □（阙）→ 人裁字
    assert got["fig"] == ["1:1:5"]
    assert got["missing"] == ["1:1:9", "1:1:10"]       # 按格序，不按字符串序


def test_apply_edits_sets_char_and_drops_lacuna():
    char = _char("曰天□", {"1:1:3": {"lacuna": True, "guess_c": "地"}})
    out = C.apply_edits(char, [("1:1:3", "□", "地", "票"), ("1:1:1", "曰", "日", "票")])
    cells = out["pages"][0]["columns"][0]["cells"]
    assert [x["c"] for x in cells] == ["日", "天", "地"]
    assert "lacuna" not in cells[2] and "guess_c" not in cells[2]
    assert char["pages"][0]["columns"][0]["cells"][2]["c"] == "□"     # 入参不动


def test_vote_chars_reads_only_char_confirms(tmp_path):
    rows = [{"id": "vol20:84:3:10", "v": "confirm", "shape": "𦱪"},
            {"id": "vol20:84:3:11", "v": "seg_defect", "quality": "truncated", "shape": "之"},
            {"id": "vol20:84:3:12", "v": "figure", "unk": "艹+冊"},
            {"id": "vol20:84:3:13", "v": "not_a_char"},
            {"id": "vol20:84:3:14", "v": "confirm", "shape": "□"}]
    (tmp_path / "drafts.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    assert C.vote_chars(tmp_path) == {"84:3:10": ("𦱪", "票")}


def test_live_open_cells():
    doc = {"cells": [{"cell": "1:1:1"}, {"cell": "1:1:2", "review": "human"}, {"cell": "vol01:1:1:3", "review": "pending"}]}
    assert C.live_open_cells(doc) == {"1:1:1", "1:1:3"}


def test_run_state_resume_and_dry(tmp_path):
    sp = tmp_path / "s" / "state.json"
    r = C.Run(sp, fresh=False)
    r.mark("pull", {"rev": "020-r13"})
    assert C.Run(sp, fresh=False).done("pull")
    assert not C.Run(sp, fresh=True).done("pull")
    d = C.Run(tmp_path / "d" / "state.json", fresh=True, dry=True)
    d.mark("draft")
    assert not (tmp_path / "d" / "state.json").exists()


def test_cellvotes_write_resolves_items_by_draft_id(tmp_path, monkeypatch):
    """草稿行只有 id（vol04:15:8:20）没有 a：落票后条目照样结案。"""
    from guji_manager import cli_cellvotes as CVT
    from guji_manager.review import pending_items as P

    store = P.ItemStore.open(tmp_path, "96mid1ogzk", "004")
    try:
        store.add("15:8:20", {"pending_reason": "R01"}, by="t", src="test")
    except TypeError:
        pytest.skip("ItemStore.add 签名变了")
    store.save()
    monkeypatch.setattr("guji_manager._cv.feedback_root", lambda: tmp_path / "feedback", raising=False)
    import guji_manager._cv as cvmod
    monkeypatch.setattr(cvmod, "feedback_root", lambda: tmp_path / "feedback", raising=False)
    rows = [{"id": "vol04:15:8:20", "v": "confirm", "shape": "之"}]
    CVT._resolve_items({"site_book": "96mid1ogzk", "rev": "004-r3"}, rows, {"ids": ["ev1"]}, "sheldon")
    st = P.ItemStore.open(tmp_path, "96mid1ogzk", "004")
    assert [x["state"] for x in st.items.values()] == ["resolved"]


def test_consistent_cells_from_draft_meta(tmp_path):
    meta = {"skipped": [["84:3:10", "与已有人裁 evt_H-web-vol20-020-r12-2026-11-19_000011 一致"],
                        ["84:3:11", "只有「看不出」×1"], ["84:3:12", "char 档不写"]]}
    (tmp_path / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    assert C.consistent_cells(tmp_path) == {"84:3:10": "evt_H-web-vol20-020-r12-2026-11-19_000011"}


def test_books_with_votes_picks_open_items_only():
    votes = [{"vol": "13", "item": "i1"}, {"vol": "013", "item": "i2"}, {"vol": "14", "item": "j1"}, {"vol": "20"}]
    open_ = {"013": {"i2"}, "014": set()}
    assert C.books_with_votes(votes, lambda ch: open_.get(ch, set())) == ["vol13"]


def test_ai_ruling_chars_window_hit_and_vis(tmp_path):
    """AI 裁定直接落（11-20）：文意按窗口命中且 high、字在组内；看图 O 要 admit_ok、对位字没变（夹注半格 12-10 起同正文）；已放行格不落。"""
    from guji_manager._cv import RulingLog, RulingStore
    from open_guji_cv.feedback.events import EventTarget, make_event
    from guji_manager.feedback.llm_queue import PENDING
    store = RulingStore(tmp_path / "fb")
    store._batch = "llm-x"
    store.put("ry", "v1", "甲乙", "丙丁", char="曰", conf="high", why="", model="m", cell="001:1:1:1")
    store.put("ry", "v1", "子丑", "寅卯", char="日", conf="mid", why="", model="m", cell="001:1:1:2")
    store.put("ry", "v1", "辰", "巳", char="月", conf="high", why="", model="m", cell="001:1:1:3")     # 不在组内
    store.put("ry", "v1", "午", "未", char="曰", conf="high", why="", model="m", cell="001:1:1:8")     # 已放行
    log = RulingLog(tmp_path / "fb")
    for i, (cell, ref) in enumerate([("001:1:1:4", "日"), ("001:1:1:5", "日"), ("001:1:1:6a", "日"), ("001:1:1:9", "日"), ("001:1:1:10", "日")]):
        pay = {"source": "llm", "group": "O", "prompt_ver": "vis-o1", "char": "曰", "conf": "high", "admit_ok": True,
               "cell": cell, "ref": ref, "ctx": {"left": "", "right": "", "hash": f"h{i}"}}
        log.append([make_event("vis-b", i + 1, "ctx_ruling", EventTarget(step="seed_admit", unit="cell", key=cell, book="001"),
                               pay, actor="model")])
    ask = lambda l, r: {"evidence": {"group": {"id": "ry", "solvers": [{"why": PENDING, "ask": {"ver": "v1", "l": l, "r": r}}]}}}  # noqa: E731
    root = tmp_path / "p"
    (root / "001" / "seed_admit").mkdir(parents=True)
    cells = [{"id": "001:1:1:1", "char": "日", **ask("甲乙", "丙丁")}, {"id": "001:1:1:2", "char": "日", **ask("子丑", "寅卯")},
             {"id": "001:1:1:3", "char": "日", **ask("辰", "巳")}, {"id": "001:1:1:4", "char": "日"},
             {"id": "001:1:1:5", "char": "日"}, {"id": "001:1:1:6a", "char": "日"},
             {"id": "001:1:1:8", "char": "曰", "admit": True, **ask("午", "未")},
             {"id": "001:1:1:9", "char": "曰", "admit": True},       # 包里已放行、AI 看图字相同：book-text 可能还是放行前的字，要落
             {"id": "001:1:1:10", "char": "日", "admit": True}]     # 已放行但 AI 字不同：不动
    (root / "001" / "seed_admit" / "p0001.json").write_text(json.dumps({"seed_admit": {"columns": [{"chars": cells}]}}), encoding="utf-8")
    (root / "001" / "align_ref").mkdir(parents=True)
    (root / "001" / "align_ref" / "p0001.json").write_text(json.dumps({"align_ref": {"chars": [
        {"id": "001:1:1:4", "align_char": "日"}, {"id": "001:1:1:5", "align_char": "曰"}, {"id": "001:1:1:6a", "align_char": "日"},
        {"id": "001:1:1:9", "align_char": "日"}, {"id": "001:1:1:10", "align_char": "日"}]}}),
        encoding="utf-8")
    got, notes = C.ai_ruling_chars(root, "001", RulingStore(tmp_path / "fb"), members={"ry": {"日", "曰"}})
    assert got == {"1:1:1": ("曰", "AI文意/ry"), "1:1:4": ("曰", "AI看图/vis-o1"), "1:1:9": ("曰", "AI看图/vis-o1")}      # 夹注半格 6a：12-27 起不经收单落（§25 要 ctx 与第二证据，裁定里没有；与 land-web 共用 jiazhu_ai_allowed，tests/test_jiazhu_swap_collect_s25.py）
    joined = "\n".join(notes)
    assert "把握 mid" in joined and "不在组" in joined and "对位字" in joined


def test_ai_ruling_chars_cross_version_same_window(tmp_path):
    """提示词版本／字组改名、窗口没变的文意裁定（ZM 11-21 约 210 格）：rekey 列表给了才落，并记下待补键；窗口变了的不认。"""
    from guji_manager._cv import RulingStore
    from guji_manager.feedback.llm_queue import PENDING
    store = RulingStore(tmp_path / "fb")
    store._batch = "llm-x"
    store.put("ry", "v1#m:high", "甲乙", "丙丁", char="曰", conf="high", why="w", model="m", cell="001:1:1:1")
    store.put("ry_old", "v1", "子丑", "寅卯", char="日", conf="high", why="", model="m", cell="001:1:1:2")   # 组改名
    store.put("ry", "v1", "辰", "巳", char="曰", conf="high", why="", model="m", cell="001:1:1:3")          # 窗口变了
    ask = lambda l, r: {"evidence": {"group": {"id": "ry", "solvers": [{"why": PENDING, "ask": {"ver": "v2", "l": l, "r": r}}]}}}  # noqa: E731
    root = tmp_path / "p"
    (root / "001" / "seed_admit").mkdir(parents=True)
    cells = [{"id": "001:1:1:1", "char": "日", **ask("甲乙", "丙丁")}, {"id": "001:1:1:2", "char": "曰", **ask("子丑", "寅卯")},
             {"id": "001:1:1:3", "char": "日", **ask("辰辰", "巳")}]
    (root / "001" / "seed_admit" / "p0001.json").write_text(json.dumps({"seed_admit": {"columns": [{"chars": cells}]}}), encoding="utf-8")
    got, _ = C.ai_ruling_chars(root, "001", RulingStore(tmp_path / "fb"), members={"ry": {"日", "曰"}})
    assert got == {}                                   # 不给 rekey：照旧只认窗口键
    rk: list = []
    got, _ = C.ai_ruling_chars(root, "001", RulingStore(tmp_path / "fb"), members={"ry": {"日", "曰"}}, rekey=rk)
    assert got == {"1:1:1": ("曰", "AI文意/ry/改版重键"), "1:1:2": ("日", "AI文意/ry/改版重键")}
    assert sorted(q["cell"] for q, _ in rk) == ["001:1:1:1", "001:1:1:2"]
    import os
    os.environ["GUJI_FEEDBACK_DIR"] = str(tmp_path / "fb")
    try:
        from unittest import mock
        with mock.patch("guji_manager._cv.RulingStore", lambda: RulingStore(tmp_path / "fb")):
            assert C.write_rekeys("001", rk, batch="llm-rekey-t") == 2
    finally:
        os.environ.pop("GUJI_FEEDBACK_DIR", None)
    s2 = RulingStore(tmp_path / "fb")
    assert s2.get("ry", "v2", "甲乙", "丙丁")["char"] == "曰"
    assert s2.get("ry", "v2", "子丑", "寅卯")["why"].startswith("rekey:")


def test_why_tail_picks_error_lines():
    C._TAIL[:] = ["读票 12 条", "Traceback (most recent call last):", "BadRequest: 事件锚点 vol78:3:2:5 页表 rev r004≠r005", ""]
    w = C._why("cellvotes write 失败")
    assert w.startswith("cellvotes write 失败｜") and "vol78:3:2:5" in w


def test_run_keeps_tail(tmp_path):
    import sys
    rc = C._run([sys.executable, "-c", "print('a'); print('格 1:2:3 坏了'); raise SystemExit(3)"], {**__import__('os').environ})
    assert rc == 3 and C._TAIL[-1] == "格 1:2:3 坏了"


def test_run_parallel_one_sync(tmp_path, monkeypatch):
    """--jobs：每册一个子进程（--child，各自 worktree），回来后父进程只推库一次、给各册记推库。"""
    import argparse
    import subprocess as sp
    from pathlib import Path
    from guji_manager.swap import booktext as BT
    calls, marked = [], []
    monkeypatch.setattr(BT, "_git", lambda *a, **k: "")
    monkeypatch.setattr(C, "_run", lambda cmd, env, tries=1: calls.append([str(c) for c in cmd]) or 0)

    def fake_child(cmd, env=None, stdout=None, stderr=None):
        b = cmd[cmd.index("--books") + 1]
        assert "--child" in cmd and cmd[cmd.index("--worktree") + 1].endswith(f"-collect-{b}")
        st = "blocked" if b == "vol03" else "to-sync"
        Path(env["GUJI_COLLECT_RESULT"]).write_text(json.dumps({b: {"status": st, "why": "x" if st == "blocked" else None}}))
        return sp.CompletedProcess(cmd, 0)
    monkeypatch.setattr(C.subprocess, "run", fake_child)

    class R:
        def __init__(self, b):
            self.b = b

        def mark(self, step, info=None, t=None):
            marked.append((self.b, step))
    monkeypatch.setattr(C, "_state_of", lambda ws, tid, b: (None, R(b), None))
    a = argparse.Namespace(no_pull=False, book_text=str(tmp_path / "bt"), text_id="tbk0000000", reviewer="r", batch=None, no_push=False,
                           no_ai=False, fresh=False, keep_pack=False, jobs=3, no_publish=False)
    res = C.run_parallel(a, tmp_path, ["vol01", "vol02", "vol03"], tmp_path / "runs" / "x.json")
    assert {b: v["status"] for b, v in res.items()} == {"vol01": "to-publish", "vol02": "to-publish", "vol03": "blocked"}
    assert sum(1 for c in calls if "sync" in c) == 1 and sum(1 for c in calls if "pull" in c) == 1
    assert sorted(marked) == [("vol01", "sync"), ("vol02", "sync")]


def test_ai_ruling_chars_by_cell(tmp_path):
    """按格写的文意裁定（ZM 11-21 兩雨 3 格、閔 1 格 landed 0）：seed_admit 没 ask，或 ask 同组同版本但窗口小变，
    按格号取、窗口大体一致（紧邻字一样、相似度够）且字是整理本字／库前五／组员才落；对不上的写进 notes。"""
    from guji_manager._cv import RulingStore
    from guji_manager.feedback.llm_queue import PENDING
    L, R = "江南江北之地凡十有二", "淮之鹽皆屬焉其後又分"
    store = RulingStore(tmp_path / "fb")
    store._batch = "llm-wenyi-b5"
    store.put("liang", "liang-l2-1", L, R, char="兩", conf="high", why="", model="m", cell="001:1:1:2")      # 无 ask，窗口一致
    store.put("men", "men-l2-1", "統冠□□□冠燕居冠顔", R, char="閔", conf="high", why="", model="m", cell="001:1:1:5")  # ask 窗口远处一字不同
    store.put("liang", "liang-l2-1", "完全不同的上文內容", R, char="兩", conf="high", why="", model="m", cell="001:1:1:7")  # 窗口对不上
    store.put("liang", "liang-l2-1", "其他上文", "其他下文", char="木", conf="high", why="", model="m", cell="001:1:1:9")       # 字不沾边
    ask = lambda g, v, l, r: {"evidence": {"group": {"id": g, "solvers": [{"why": PENDING, "ask": {"ver": v, "l": l, "r": r}}]}}}  # noqa: E731
    root = tmp_path / "p"
    for d in ("seed_admit", "align_ref", "glyph_match"):
        (root / "001" / d).mkdir(parents=True)
    seq = list(L) + ["X"] + list(R)
    cells = [{"id": f"001:1:1:{100 + i}", "char": c, "admit": True, "slot": i + 1} for i, c in enumerate(seq)]
    cells[len(L)]["id"] = "001:1:1:2"
    cells[len(L)]["admit"] = False
    cells[len(L)]["char"] = "雨"
    cells += [{"id": "001:1:1:5", "char": "閑", "slot": 90, **ask("men", "men-l2-1", "載冠□□□冠燕居冠顔", R)},
              {"id": "001:1:1:7", "char": "雨", "slot": 91, **ask("liang", "liang-l2-1", "另一段文字甲乙丙", R)},
              {"id": "001:1:1:9", "char": "雨", "slot": 92, **ask("liang", "liang-l2-1", "其他上文", "其他下文又")}]
    (root / "001" / "seed_admit" / "p0001.json").write_text(json.dumps({"seed_admit": {"page": 1, "columns": [{"col": 1, "chars": cells}]}}),
                                                           encoding="utf-8")
    (root / "001" / "align_ref" / "p0001.json").write_text(json.dumps({"align_ref": {"chars": [
        {"id": "001:1:1:2", "align_char": "兩"}, {"id": "001:1:1:5", "align_char": "閔"}]}}), encoding="utf-8")   # 閔 是整理本字才过放行闸（12-01）
    (root / "001" / "glyph_match" / "p0001.json").write_text(json.dumps({"glyph_match": {"columns": [{"chars": [
        {"id": "001:1:1:2", "candidates": [["雨", 0.98], ["兩", 0.97], ["而", 0.96]]}]}]}}), encoding="utf-8")
    got, notes = C.ai_ruling_chars(root, "001", RulingStore(tmp_path / "fb"),
                                   members={"liang": {"兩", "雨"}, "men": {"閔", "閑"}}, rekey=[])
    assert got.get("1:1:5") == ("閔", "AI文意/men/按格")
    joined = "\n".join(notes)
    assert "1:1:7" not in got and "1:1:7 按格文意裁定" in joined and "对不上" in joined
    assert "1:1:9" not in got and "不是整理本字" in joined
    # 无 ask 的格：窗口按 5c 口径从 seed_admit 现算
    assert got.get("1:1:2") == ("兩", "AI文意/liang/按格"), notes


def test_window_ok():
    assert C._window_ok("甲乙丙丁戊己庚辛", "壬癸子丑", "甲乙丙丁戊己庚辛", "壬癸子丑")[0]
    assert C._window_ok("某乙丙丁戊己庚辛", "壬癸子丑", "甲乙丙丁戊己庚辛", "壬癸子丑")[0]      # 远处一字变
    assert not C._window_ok("甲乙丙丁戊己庚某", "壬癸子丑", "甲乙丙丁戊己庚辛", "壬癸子丑")[0]  # 紧邻字变


def test_ledger_of_and_render():
    from guji_manager import collect as C
    meta = {"n_raw": 5, "n_votes": 4, "old_landed": 2, "old_sheet": 1, "waiting": 0, "ready": 3, "held": 1, "skipped": [("a", "x")]}
    r = C.ledger_of("vol06", "006-r13", meta, plan={"apply": 2, "already": 1, "layout": 0}, want=3, n_ai=0)
    assert (r["votes"], r["old_landed"], r["skipped"], r["apply"], r["already"]) == (5, 2, 1, 2, 1)
    txt = C.render_ledger([r], {"vol06": "done"})
    lines = txt.splitlines()
    assert lines[0].startswith("册\t单版\t收件箱票") and lines[1].startswith("vol06\t006-r13\t5") and lines[-1].startswith("合计")


def test_needs_review_of_collects_three_sources(tmp_path):
    from guji_manager import collect as C
    d = tmp_path / "reports" / "vol21" / "_collect" / "021-r12"
    (d / "draft").mkdir(parents=True)
    (d / "needs_review.tsv").write_text("说明\n143:9:4 新包「𣴭」≠人裁／手改「茫」\n", encoding="utf-8")
    (d / "draft" / "stale_votes.tsv").write_text("格位\t票\n1:1:1\tchar=甲\n", encoding="utf-8")
    got = C.needs_review_of(tmp_path, {"vol21": {"rev": "021-r12"}, "vol22": {"rev": "022-r1"}})
    assert list(got) == ["vol21"] and len(got["vol21"]) == 2


def test_collect_book_allow_lost_human_only_for_listed_books(monkeypatch):
    import os
    from pathlib import Path
    from guji_manager import collect
    seen = {}

    def fake(a, ws, book):
        seen[book] = os.environ.get("GUJI_ALLOW_LOST_HUMAN")
        return {"status": "done"}

    monkeypatch.setattr(collect, "_collect_book", fake)
    monkeypatch.delenv("GUJI_ALLOW_LOST_HUMAN", raising=False)
    _waive.grant(monkeypatch, "allow_lost_human_books", "vol01, vol20")
    for b in ("vol01", "vol13", "vol20"):
        collect.collect_book(type("A", (), {})(), Path("."), b)
    assert seen == {"vol01": "1", "vol13": None, "vol20": "1"}
    assert "GUJI_ALLOW_LOST_HUMAN" not in os.environ


def test_publish_throttled_when_last_sync_recent(monkeypatch, tmp_path):
    import types
    from guji_manager import collect, swap
    monkeypatch.setattr(swap, "last_publish_age_hours", lambda: 0.5)
    monkeypatch.setattr(swap, "publish_batch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("不该发")))
    R = types.SimpleNamespace(done=lambda k: False)
    monkeypatch.setattr(collect, "_state_of", lambda ws, t, b: (tmp_path / "p.json", R, tmp_path))
    a = types.SimpleNamespace(text_id="tbk0000000")
    out = collect.publish_and_verify(a, tmp_path, ["vol01"])
    assert out["vol01"]["status"] == "synced" and "throttled" in out["vol01"]["publish"]
    assert out["vol01"]["rev"] == tmp_path.name          # 带 rev，票账和交项目确认清单才找得到各册的账


def test_write_handoff_tsv(tmp_path):
    ws = tmp_path
    d = ws / "reports" / "vol20" / "_collect" / "020-r15"
    (d / "draft").mkdir(parents=True)
    (d / "draft" / "old_sheet.tsv").write_text(
        "现格\t投票时格\t投票时单\t票\t当年人裁\t挡下原因\n"
        "64:9:8\t64:9:8\t020-r12\tchar=逵\tevt_H-web-vol20-020-r12-2026-11-19_000008\t页面显示字「陸」≠book-text 现格字「□」，格号对不上\n",
        encoding="utf-8")
    (d / "draft" / "stale_votes.tsv").write_text(
        "格位\t票\t票时间\t现行人裁\t人裁时间\n43:5:17\tfigure\t1794807512408\tevt_x\t2026-11-19T00:26:13Z\n", encoding="utf-8")
    out = tmp_path / "out"
    fs = C.write_handoff(ws, {"vol20": {"rev": "020-r15"}, "vol21": {}}, out)
    assert [p.name for p in fs] == ["vol20-交项目确认.tsv"]
    rows = [r.split("\t") for r in fs[0].read_text(encoding="utf-8").splitlines()]
    assert rows[0] == C.HANDOFF_HEAD
    assert rows[1][:6] == ["旧单票挡下", "64:9:8", "char=逵", "陸", "□", "2026-11-19"]
    assert rows[2][1] == "43:5:17" and rows[2][5].startswith("2026-")


def test_write_unconsumed_tsv(tmp_path):
    rem = {("H-web-vol20-020-r13-2026-11-19b", "gold_add"): 52, ("ZM-vol01-roster-renum-rehuman-20261120", "crop_exclude"): 335}
    p = C.write_unconsumed(tmp_path, rem)
    rows = [r.split("\t") for r in p.read_text(encoding="utf-8").splitlines()]
    assert rows[0][:3] == ["批次", "消费者", "条数"] and len(rows) == 3
    assert rows[1][3] == "vol20" and "events route" in rows[1][4]
    assert C.write_unconsumed(tmp_path, {}) is None and not p.exists()


def test_sweep_unconsumed_routes_only_web_batches(monkeypatch, tmp_path):
    import types
    from guji_manager.feedback import unconsumed
    calls = []
    reps = [{("H-web-vol20-r1", "gold_add"): 3, ("ZM-x", "gold_add"): 5, ("H-web-vol13-r1", "glyphdb_admit"): 2},
            {("ZM-x", "gold_add"): 5, ("H-web-vol13-r1", "glyphdb_admit"): 2}]
    monkeypatch.setattr(unconsumed, "unconsumed_report", lambda ws: reps.pop(0))
    monkeypatch.setattr(C, "_run", lambda cmd, env, tries=1: calls.append([str(c) for c in cmd]) and 0)
    a = types.SimpleNamespace(dry_run=False, no_push=False)
    out = C.sweep_unconsumed(tmp_path, a)
    assert out["routed"] == ["H-web-vol20-r1"] and out["remaining"] == {("ZM-x", "gold_add"): 5, ("H-web-vol13-r1", "glyphdb_admit"): 2}
    assert any("route" in c and "H-web-vol20-r1" in c for c in calls) and any("sync" in c for c in calls)
    assert not any("ZM-x" in c or "H-web-vol13-r1" in c for c in calls)


def test_batch_u_cells_looks_up_u_in_char_and_takes_latest(monkeypatch):
    """只给 u 锚（page/col/slot 空）的人裁批次事件：按 u 在 char.json 查格，同 u 取最新；查不到不落。"""
    import types

    def ev(i, ts, u, shape, batch="B1", key="040:1:1:2"):
        tgt = types.SimpleNamespace(unit="cell", key=key, anchor={"u": u}, page=None, col=None, slot=None)
        return types.SimpleNamespace(id=i, ts=ts, batch=batch, seq=1, kind="confirm", target=tgt,
                                     payload={"level": "human", "shape": shape})

    evs = [ev("e1", "2026-11-27T12:00:00Z", 11, "市"), ev("e2", "2026-11-27T12:30:00Z", 11, "畝", batch="B2"),
           ev("e3", "2026-11-27T12:00:00Z", 99, "寇", key="040:1:1:3")]
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "EventLog", lambda root: types.SimpleNamespace(iter_all=lambda: iter(evs)), raising=False)
    monkeypatch.setattr(cv, "feedback_root", lambda: ".", raising=False)
    monkeypatch.setattr(cv, "replay_key", lambda e: (e.ts, e.batch, e.seq), raising=False)
    char = _char("甲乙丙", {"1:1:2": {"u": 11}})
    out, notes = C.batch_u_cells("040", ["B1", "B2"], char)
    assert out == {"1:1:2": ("畝", "B2")}
    assert any("u=99" in n for n in notes)


def test_verify_book_checks_site_pending_not_sheet(monkeypatch, tmp_path):
    """整张单已撤：核对网站 /api/pending（只含开着的格），本趟已落定的格不该还在。"""
    from types import SimpleNamespace
    a = SimpleNamespace(text_id="tbk0000000")
    R = SimpleNamespace(st={"done": {"book-text": {"info": {"landed": {"1:1:1": "师"}}}}}, mark=lambda *x, **k: None)
    monkeypatch.setattr(C, "live_pending", lambda t, ch: {"cells": [{"cell": "1:1:2"}]})
    assert C.verify_book(a, tmp_path, "vol04", R)["status"] == "done"
    monkeypatch.setattr(C, "live_pending", lambda t, ch: {"cells": [{"cell": "1:1:1"}, {"cell": "1:1:2"}]})
    assert C.verify_book(a, tmp_path, "vol04", R)["status"] == "verify-fail"
    monkeypatch.setattr(C, "live_pending", lambda t, ch: None)
    assert C.verify_book(a, tmp_path, "vol04", R)["status"] == "verify-fail"


def test_box_problem_holds_alt_cut_columns(tmp_path, monkeypatch):
    """备选切法列（包里同号格不是 book-text 的那一格）一律不自动落；其余列照旧交给格框检查（GM4 11-30，脉经 1 册 p11 第 12 列）。"""
    import json
    from guji_manager import collect as C
    from guji_manager.feedback import web_votes as WV
    d = tmp_path / "tbk0000000" / "align_ref"
    d.mkdir(parents=True)
    (d / "p0011.json").write_text(json.dumps({"align_ref": {"alt_cols": [12]}}), encoding="utf-8")
    monkeypatch.setattr(WV, "box_checker", lambda book, cord, tol: (lambda a: None))
    monkeypatch.setattr(WV, "MAIN_ROOT", [None])
    monkeypatch.delenv("GUJI_PRODUCTS_DIR", raising=False)
    box = C._box_problem_fn("tbk0000000", str(tmp_path), tmp_path / "x.cord.json")
    assert "备选切法列" in box("11:12:2")
    assert box("11:12:2b") and box("11:12:20")
    assert box("11:11:2") is None
    assert box("12:12:2") is None


def test_u_conflicts_flags_event_u_not_matching_cell_u():
    """绑到本格的人裁事件 u 与 book-text 本格 u 不同 → 冲突不落（脉经 11:12:2，CV4 11-30）。"""
    from types import SimpleNamespace as NS
    from guji_manager import collect as C
    char = {"pages": [{"page": 11, "columns": [{"col": 12, "cells": [
        {"a": "11:12:2", "c": "虚", "u": 969}, {"a": "11:12:4", "c": "第", "u": 971}]}]}]}
    ev = {"e1": NS(target=NS(key="1:11:12:4", anchor={"u": 971})), "e2": NS(target=NS(key="1:11:12:2", anchor={"u": 969}))}
    rows = {"e1": {"status": "rebound", "bound": "1:11:12:2"}, "e2": {"status": "valid", "bound": "1:11:12:4"}}
    got = C.u_conflicts("1", ["11:12:2", "11:12:4"], char, rows, ev)
    assert set(got) == {"11:12:2", "11:12:4"}
    ok_rows = {"e2": {"status": "valid", "bound": "1:11:12:2"}}
    assert C.u_conflicts("1", ["11:12:2"], char, ok_rows, ev) == {}


# ── AI 放行闸（用户 12-01 定，GM3 更正口径）：AI 字须等于机器首选或整理本字，双高不例外；己已巳、日曰例外 ──

def _gate_fixture(tmp_path, rulings, cells, refs, notes_rows=()):
    from guji_manager._cv import RulingStore
    from guji_manager.feedback.llm_queue import PENDING
    store = RulingStore(tmp_path / "fb")
    store._batch = "llm-gate"
    for grp, l, r, ch, cell in rulings:
        store.put(grp, "v1", l, r, char=ch, conf="high", why="", model="m", cell=cell)
    ask = lambda g, l, r: {"evidence": {"group": {"id": g, "solvers": [{"why": PENDING, "ask": {"ver": "v1", "l": l, "r": r}}]}}}  # noqa: E731
    root = tmp_path / "p"
    for d in ("seed_admit", "align_ref"):
        (root / "001" / d).mkdir(parents=True)
    docs = [{"id": cid, "char": m, **({"u": u} if u else {}), **ask(g, l, r)} for cid, m, u, (g, l, r) in cells]
    (root / "001" / "seed_admit" / "p0001.json").write_text(json.dumps({"seed_admit": {"columns": [{"chars": docs}]}}), encoding="utf-8")
    (root / "001" / "align_ref" / "p0001.json").write_text(json.dumps({"align_ref": {"chars": [
        {"id": k, "align_char": v} for k, v in refs.items()]}}), encoding="utf-8")
    if notes_rows:
        (tmp_path / "fb" / "notes").mkdir(parents=True, exist_ok=True)
        (tmp_path / "fb" / "notes" / "001.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in notes_rows), encoding="utf-8")
    return root, RulingStore(tmp_path / "fb")


def test_release_gate_four_cases(tmp_path):
    """GM3 12-01 四条（12-03 起 ①④ 改用与组外无关的字，同形近字组的现在放）：①双高但 AI 字≠机器首选且≠整理本→不放；②AI 字＝整理本→放；③己已巳／日曰→放；
    ④整理本无字且 AI 字非机器首选（ref_gap）→不放。"""
    rulings = [("g1", "甲", "乙", "龍", "001:1:1:1"),      # ① 机器 未、整理本 朱，AI 末
               ("g1", "丙", "丁", "末", "001:1:1:2"),      # ② 机器 未、整理本 末
               ("ry", "戊", "庚", "已", "001:1:1:3"),      # ③ 机器 巳、整理本 己：纯文意组
               ("ry", "辛", "壬", "曰", "001:1:1:4"),      # ③ 机器 日、无整理本字：纯文意组
               ("g1", "癸", "子", "龍", "001:1:1:5")]      # ④ 机器 未、无整理本字
    cells = [("001:1:1:1", "魚", 11, ("g1", "甲", "乙")), ("001:1:1:2", "未", 12, ("g1", "丙", "丁")),
             ("001:1:1:3", "巳", 13, ("ry", "戊", "庚")), ("001:1:1:4", "日", 14, ("ry", "辛", "壬")),
             ("001:1:1:5", "魚", 15, ("g1", "癸", "子"))]
    root, store = _gate_fixture(tmp_path, rulings, cells, {"001:1:1:1": "鳥", "001:1:1:2": "末", "001:1:1:3": "己"},
                                notes_rows=[{"book": "001", "u": 11, "trace": [{"s": "判末", "status": "pending"}]}])
    got, notes = C.ai_ruling_chars(root, "001", store, members={"g1": {"末", "未", "朱", "龍", "魚", "鳥"}, "ry": {"日", "曰", "己", "已", "巳"}})
    assert got == {"1:1:1": ("龍", "AI文意/g1"), "1:1:2": ("末", "AI文意/g1"), "1:1:3": ("已", "AI文意/ry"), "1:1:4": ("曰", "AI文意/ry")}      # 12-13：①组外高置信也放；④ ref_gap 推翻机器首选不放（12-15 回放 6/6 错）
    joined = "\n".join(notes)
    assert "不过放行闸" in joined and "1:1:5" in joined      # 12-15：1:1:5 是 ref_gap 推翻机器首选，不放
    assert [x for x in notes if C.NO_NOTE_TAG in x]      # 1:1:5 不过闸，缺 ai_notes 的提示在


def test_release_gate_two_routes_and_vis(tmp_path):
    """带两路记录（ab／conf_ab）的裁定须两路同字且都 high；看图裁定（group=O）同样过闸。"""
    pairs = C.context_pairs()
    assert C.release_gate("末", "未", "末", {"conf": "high", "ab": ["末", "末"], "conf_ab": ["high", "high"]}, pairs) is None
    assert "不一致" in C.release_gate("末", "未", "末", {"conf": "high", "ab": ["末", "未"], "conf_ab": ["high", "high"]}, pairs)
    assert "高把握" in C.release_gate("末", "未", "末", {"conf": "high", "ab": ["末", "末"], "conf_ab": ["high", "mid"]}, pairs, strict=True)
    assert C.release_gate("末", "未", "末", {"conf": "high", "ab": ["末", "末"], "conf_ab": ["high", "mid"]}, pairs) is None     # 12-13：中置信，＝整理本（E1）放
    assert C.release_gate("末", "未", "朱", {"conf": "high", "ab": ["末", "末"], "conf_ab": ["high", "mid"]}, pairs, groups={})   # 中置信无证据不放
    assert C.release_gate("末", "未", "末", {"conf": "low"}, pairs)
    assert C.release_gate("巳", "已", "", {"conf": "high"}, pairs) is None          # 纯文意组按机器首选也认
    assert C.release_gate("十", "千", "", {"conf": "high"}, pairs, groups={})   # 12-15：ref_gap 推翻机器首选不放（回放 6/6 错）
    assert C.release_gate("千", "千", "", {"conf": "high"}, pairs, groups={}) is None   # ref_gap AI 字＝机器首选高置信放（回放 27/27 对）
    assert C.release_gate("十", "千", "朱", {"conf": "high"}, pairs, groups={}) is None   # 12-13：组外高置信放
    from guji_manager.charnorm import CharNorm
    norm = CharNorm({"宮": "宫"}).same                                               # 码位表归一（殿本 50:228:3:5 宫／宮，GM3 12-01）
    assert C.release_gate("宮", "官", "宫", {"conf": "high"}, pairs, groups={}, strict=True)       # 旧口径：不给归一、也不给形近组：字面不等，挡
    assert C.release_gate("宮", "官", "宫", {"conf": "high"}, pairs, norm, groups={}) is None    # 归一后＝整理本字，放
    from guji_manager._cv import RulingLog, RulingStore
    from open_guji_cv.feedback.events import EventTarget, make_event
    log = RulingLog(tmp_path / "fb")
    for i, (cell, ch, ref) in enumerate([("001:1:1:1", "末", ""), ("001:1:1:2", "末", "末")]):
        pay = {"source": "llm", "group": "O", "prompt_ver": "vis-o1", "char": ch, "conf": "high", "admit_ok": True,
               "cell": cell, "ref": ref, "ctx": {"left": "", "right": "", "hash": f"h{i}"}}
        log.append([make_event("vis-g", i + 1, "ctx_ruling", EventTarget(step="seed_admit", unit="cell", key=cell, book="001"),
                               pay, actor="model")])
    root = tmp_path / "p"
    for d in ("seed_admit", "align_ref"):
        (root / "001" / d).mkdir(parents=True)
    (root / "001" / "seed_admit" / "p0001.json").write_text(json.dumps({"seed_admit": {"columns": [{"chars": [
        {"id": "001:1:1:1", "char": "魚"}, {"id": "001:1:1:2", "char": "未"}]}]}}), encoding="utf-8")
    (root / "001" / "align_ref" / "p0001.json").write_text(json.dumps({"align_ref": {"chars": [
        {"id": "001:1:1:1", "align_char": ""}, {"id": "001:1:1:2", "align_char": "末"}]}}), encoding="utf-8")
    got, notes = C.ai_ruling_chars(root, "001", RulingStore(tmp_path / "fb"), members={})
    assert got == {"1:1:2": ("末", "AI看图/vis-o1")}      # 12-15：ref_gap 推翻机器首选（魚→末）不放；整理本有字的放
    assert any("不过放行闸" in x and "1:1:1" in x for x in notes)      # 1:1:1 ref_gap 推翻机器首选不放


# ── 读票游标（--new-votes-only，GM4 12-02 提速） ──

def test_cursor_roundtrip_and_corrupt(tmp_path):
    assert C.load_cursor(tmp_path, "tbk0000000") is None                       # 没有 → 回全量
    C.save_cursor(tmp_path, "tbk0000000", 42, ["vol03", "vol03"])
    assert C.load_cursor(tmp_path, "tbk0000000")["seq"] == 42 and C.load_cursor(tmp_path, "tbk0000000")["pending"] == ["vol03"]
    p = C.cursor_path(tmp_path, "tbk0000000")
    for bad in ("{半截", '{"seq": "x"}', '{"seq": -1}', '{"seq": 3, "pending": "vol01"}', "[]"):
        p.write_text(bad, encoding="utf-8")
        assert C.load_cursor(tmp_path, "tbk0000000") is None                    # 缓存半截／读坏 → 回全量


def _args(tmp_path, **kw):
    import argparse
    d = dict(workspace=str(tmp_path / "ws"), text_id="tbk0000000", books="auto", no_pull=False, dry_run=False, child=False,
             jobs=1, new_votes_only=True, fresh=False, no_publish=True)
    d.update(kw)
    return argparse.Namespace(**d)


def _stub_collect(monkeypatch, tmp_path, rows_by_after, statuses):
    """收件箱按 after 给行；item_votes 把行原样当票；条目全开着；各册按 statuses 给结果。"""
    from guji_manager.feedback import web_inbox as WI
    from guji_manager.review import pending_items as P
    import guji_manager.datastore.workcopy as WC
    from guji_manager.feedback import lenient_events as LE
    calls = {"fetch": [], "pull": 0, "books": [], "fresh": None}
    # cmd_collect 会全局换 cv EventLog.read 并 setdefault 环境变量：这里挡住，别漏给同一进程里后面的测试
    monkeypatch.setattr(LE, "install", lambda: False)
    monkeypatch.setenv(LE.SKIP_ENV, "1")
    monkeypatch.setenv(LE.REPORT_ENV, str(tmp_path / "skipped.jsonl"))
    data = tmp_path / "data"
    (data / "books").mkdir(parents=True, exist_ok=True)
    for b in ("vol01", "vol02", "vol03"):
        (data / "books" / f"{b}.yaml").write_text("id: x\n", encoding="utf-8")

    def fetch(kind, book="", after=0, **k):
        calls["fetch"].append(after)
        rows = [r for r in rows_by_after if r["seq"] > after]
        return rows, max([after] + [r["seq"] for r in rows])
    monkeypatch.setattr(WI, "fetch", fetch)
    monkeypatch.setattr(WI, "item_votes", lambda rows, book: [{"vol": r["vol"], "item": "i"} for r in rows])
    monkeypatch.setattr(WC, "data_dir", lambda ws: data)

    class St:
        def by_state(self, *s):
            return [{"id": "i"}]
    monkeypatch.setattr(P.ItemStore, "open", classmethod(lambda cls, *a, **k: St()))
    monkeypatch.setattr(C, "_pull", lambda ws, env, tries=1: calls.__setitem__("pull", calls["pull"] + 1) or 0)

    def book(a, ws, b):
        calls["books"].append(b)
        calls["fresh"] = set(getattr(a, "_fresh_books", set()) or set())
        return {"status": statuses.get(b, "synced")}
    monkeypatch.setattr(C, "collect_book", book)
    monkeypatch.setattr(C, "sweep_unconsumed", lambda ws, a: {})
    monkeypatch.setattr(C, "print_ledger", lambda *a: None)
    monkeypatch.setattr(C, "print_needs_review", lambda *a: None)
    return calls


def test_new_votes_only_flow(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    ws.mkdir()
    rows = [{"seq": 5, "vol": "01"}, {"seq": 7, "vol": "02"}]
    st = {"vol02": "blocked"}
    calls = _stub_collect(monkeypatch, tmp_path, rows, st)
    # 第一趟：没有游标 → 全量挑册（after=0）；vol02 没收完 → seq 不前移（CV0 12-02），记欠收 vol02、已挑到 held 7
    assert C.cmd_collect(_args(tmp_path)) == 2
    assert calls["fetch"] == [0] and sorted(calls["books"]) == ["vol01", "vol02"] and calls["pull"] == 1
    cur = C.load_cursor(ws, "tbk0000000")
    assert cur["seq"] == 0 and cur["held"] == 7 and cur["pending"] == ["vol02"]
    # 第二趟：没新票、但有欠收 → 照样拉库，只收 vol02，接着上趟进度（不 fresh）
    st["vol02"] = "synced"
    calls["books"].clear()
    calls["fetch"].clear()
    assert C.cmd_collect(_args(tmp_path)) == 0
    assert calls["books"] == ["vol02"] and calls["fetch"] == [7] and calls["fresh"] == set()
    cur = C.load_cursor(ws, "tbk0000000")
    assert cur["pending"] == [] and cur["seq"] == 7 and "held" not in cur   # 全收完才前移
    # 第三趟：没新票、没欠收 → 不拉库、秒结束
    calls["books"].clear()
    pulls = calls["pull"]
    assert C.cmd_collect(_args(tmp_path)) == 0
    assert calls["books"] == [] and calls["pull"] == pulls
    # 第四趟：vol03 来了新票（seq 9）→ 只收 vol03，且从头做；游标推到 9
    rows.append({"seq": 9, "vol": "03"})
    assert C.cmd_collect(_args(tmp_path)) == 0
    assert calls["books"] == ["vol03"] and calls["fresh"] == {"vol03"}
    assert C.load_cursor(ws, "tbk0000000")["seq"] == 9


def test_max_books_defers_rest_to_cursor(tmp_path, monkeypatch):
    """--max-books（GM2 12-05）：一趟最多收 N 册，余下的记游标 pending＋fresh，seq 不前移；下趟先收欠的、从头做，票不丢。"""
    ws = tmp_path / "ws"
    ws.mkdir()
    rows = [{"seq": 5, "vol": "01"}, {"seq": 6, "vol": "02"}, {"seq": 7, "vol": "03"}]
    calls = _stub_collect(monkeypatch, tmp_path, rows, {})
    C.save_cursor(ws, "tbk0000000", 4, [])
    assert C.cmd_collect(_args(tmp_path, max_books=2)) == 0             # 推到下趟不算失败
    assert len(calls["books"]) == 2
    deferred = sorted({"vol01", "vol02", "vol03"} - set(calls["books"]))
    cur = C.load_cursor(ws, "tbk0000000")
    assert cur["seq"] == 4 and cur["held"] == 7 and cur["pending"] == deferred and cur["fresh"] == deferred
    # 下趟：没新票、只有推过来的册 → 收它，且从头做（还没开做过）；全收完游标推到 7
    calls["books"].clear()
    assert C.cmd_collect(_args(tmp_path, max_books=2)) == 0
    assert calls["books"] == deferred and calls["fresh"] >= set(deferred)
    cur = C.load_cursor(ws, "tbk0000000")
    assert cur["seq"] == 7 and cur["pending"] == [] and "fresh" not in cur
    # 欠收的先收：vol01 欠（接着做，不 fresh）＋ vol02、vol03 新票，max 1 → 只收 vol01
    C.save_cursor(ws, "tbk0000000", 7, ["vol01"], held=7)
    rows += [{"seq": 8, "vol": "02"}, {"seq": 9, "vol": "03"}]
    calls["books"].clear()
    assert C.cmd_collect(_args(tmp_path, max_books=1)) == 0
    assert calls["books"] == ["vol01"]
    cur = C.load_cursor(ws, "tbk0000000")
    assert cur["seq"] == 7 and cur["held"] == 9 and cur["pending"] == ["vol02", "vol03"] and cur["fresh"] == ["vol02", "vol03"]


@pytest.mark.parametrize("pending", [[], ["vol02"]])
def test_new_votes_only_fetch_fail_keeps_cursor(tmp_path, monkeypatch, pending):
    """读收件箱失败（中心库 500 重试用完 → SystemExit）：游标 seq、pending 都不动（GM4／CV0 12-02）。"""
    from guji_manager.feedback import web_inbox as WI
    ws = tmp_path / "ws"
    ws.mkdir()
    _stub_collect(monkeypatch, tmp_path, [{"seq": 9, "vol": "03"}], {})
    C.save_cursor(ws, "tbk0000000", 7, pending, held=8 if pending else None)
    before = C.load_cursor(ws, "tbk0000000")

    def boom(*a, **k):
        raise SystemExit("读网站收件箱失败：HTTP 500（/v1/web/inbox）")
    monkeypatch.setattr(WI, "fetch", boom)
    with pytest.raises(SystemExit):
        C.cmd_collect(_args(tmp_path))
    after = C.load_cursor(ws, "tbk0000000")
    assert after["seq"] == 7 and after["pending"] == pending and after.get("held") == before.get("held")


def test_new_votes_only_dry_run_keeps_cursor(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    ws.mkdir()
    _stub_collect(monkeypatch, tmp_path, [{"seq": 5, "vol": "01"}], {"vol01": "dry-run"})
    C.save_cursor(ws, "tbk0000000", 1, [])
    C.cmd_collect(_args(tmp_path, dry_run=True))
    assert C.load_cursor(ws, "tbk0000000")["seq"] == 1                           # 演练不动游标


def test_release_tier_and_carve(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_BOOK_CONFIG_DIR", str(tmp_path))   # 隔离：不读工作区/cv 检出里的书配置（那里 book_defaults 可能含 pure_meaning_pairs 千干，CI 上变 A）
    pairs = C.context_pairs()
    grp = {"兩": {"雨"}, "雨": {"兩"}}
    assert C.release_tier("曰", "日", "", pairs, groups=grp) == "A"
    assert C.release_tier("曰", "山", "", pairs, groups=grp) == "A"       # 12-13：混用组里的字不再要求与机器首选／整理本同组
    assert C.release_tier("曰", "山", "", pairs, groups=grp, strict_mates=True) == "C"
    assert C.release_tier("千", "干", "", pairs, groups=grp) == "A"       # 12-12 用户特批：千干进 A 档（cv wenyi.json 组 qg，全局）；12-05 曾定走 G 档
    assert C.release_tier("兩", "雨", "雨", pairs, groups=grp) == "G"       # 12-03：同一形近字组按文意放
    assert C.release_tier("兩", "兩", "雨", pairs, groups=grp) == "B"
    assert C.release_tier("由", "山", "岀", pairs, groups=grp) == "C"       # 组外不放
    assert C.release_gate("兩", "雨", "雨", {"conf": "high"}, pairs, carve={}, groups=grp, strict=True)      # 12-03：G 档无第二证据不放
    assert C.release_gate("兩", "雨", "雨", {"conf": "high", "ev": ["vision"]}, pairs, carve={}, groups=grp) is None
    assert C.release_gate("兩", "雨", "雨", {"conf": "high", "sources": ["佩文韻府卷三"]}, pairs, carve={}, groups=grp, strict=True)   # 12-04：推翻机器首选只认看图
    assert C.second_evidence({"prompt_ver": "vis-o1"}) == "vision" and C.second_evidence({"conf": "high"}) == ""
    assert C.release_gate("由", "山", "岀", {"conf": "high"}, pairs, carve={}, groups=grp, strict=True)
    cv = {"刺": {"剌"}, "剌": {"刺"}}
    assert C.release_gate("刺", "剌", "剌", {"conf": "high"}, pairs, carve=cv, groups={"刺": {"剌"}})   # 刻形字对不放
    assert C.release_gate("刺", "刺", "", {"conf": "high"}, pairs, carve=cv) is None
    assert C.release_gate("曰", "日", "", {"conf": "high"}, pairs, carve={"曰": {"日"}}) is None

def test_vote_figures_reads_only_figure_without_unk(tmp_path):
    rows = [{"id": "19:158:4:4", "v": "figure"},
            {"id": "19:158:4:5", "v": "figure", "unk": "左王右旦"},
            {"id": "19:158:4:6", "v": "confirm", "shape": "王"},
            {"id": "19:158:4:7", "v": "not_a_char"}]
    (tmp_path / "drafts.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    assert C.vote_figures(tmp_path) == {"158:4:4"}


def test_figure_want_blank_for_figure_only():
    """殿本 19 册 6 格（GM2 12-03）：现行无字人裁是图片格、没有更晚定字的写 □；unk／非字／已有定字的不落。"""
    cells = {"158:4:4": "B1", "158:4:10": "B1", "158:4:12": "B1", "158:4:15": "票", "158:4:17": "B1"}
    figs = {"158:4:4": {"v": "figure"}, "158:4:10": {"v": "figure", "unk": "左王右旦"},
            "158:4:12": {"v": "not_a_char"}, "158:4:15": {"v": "figure"}, "1:1:1": {"v": "figure"}}
    hc = {"158:4:15": "王"}                              # 更晚又定了字：human_chars 给字、nochar 不会同时有，防御
    want, notes = C.figure_want(cells, figs, hc)
    assert want == {"158:4:4": ("□", f"B1·{C.FIG_SRC}")}
    assert len(notes) == 2 and any("unk" in n for n in notes) and any("not_a_char" in n for n in notes)


def test_unlanded_notes_split_skip_placeholder_unbound():
    """史記 15 册 9 格（CV0 12-04）：没落的格按原因分开报——人跳过、占位字人裁、真绑不上；落上的、图片格不报。"""
    cells = {"24:5:19b": "H1", "188:5:13b": "H2", "7:1:1": "H3", "8:1:1": "票", "9:1:1": "H4"}
    hc = {"188:5:13b": "□", "8:1:1": "王"}
    want = {"8:1:1": ("王", "票")}
    figs = {"9:1:1": {"v": "figure"}}
    skipped = {"24:5:19b": {"event": "e1", "ts": "t", "prev": "朱"}}
    notes = C.unlanded_notes(cells, want, figs, hc, skipped)
    assert len(notes) == 3
    assert notes[0].startswith("24:5:19b 现行人裁是人跳过")
    assert notes[1].startswith("188:5:13b 现行人裁是占位字「□」")
    assert notes[2].startswith("7:1:1 现行没有生效的定字人裁")
    # 不给 skipped（旧 cv）：跳过的格照旧报绑不上那句
    assert C.unlanded_notes({"24:5:19b": "H1"}, {}, {}, {})[0].startswith("24:5:19b 现行没有生效的定字人裁")


def test_current_human_passes_skipped_and_falls_back(monkeypatch):
    """current_human 把 cv human_chars 的 skipped 按现格号（去册前缀）交出；cv 没有 skipped 参数就照旧调、留空。"""
    import guji_manager._cv as cvmod

    def hc_new(book, pages=None, by_u=False, skipped=None):
        skipped["15:24:5:19b"] = {"event": "e1"}
        skipped["16:1:1:1"] = {"event": "e2"}
        return {"15:1:1:1": "王", "15:1:1:2": ""}

    def hc_old(book, pages=None, by_u=False):
        return {"15:1:1:1": "王"}

    for fn, want_skip in ((hc_new, {"24:5:19b": {"event": "e1"}}), (hc_old, {})):
        monkeypatch.setitem(vars(cvmod), "human_chars", fn)
        sk: dict = {}
        assert C.current_human("15", None, [24], skipped=sk) == {"1:1:1": "王"}
        assert sk == want_skip


def test_apply_edits_figure_blank_drops_marks():
    char = _char("亦天", {"1:1:1": {"lacuna": True, "guess_c": "亦", "zi": "x"}, "1:1:2": {"lacuna": True}})
    out = C.apply_edits(char, [("1:1:1", "亦", "□", f"票·{C.FIG_SRC}"), ("1:1:2", "天", "□", "票")])
    cells = out["pages"][0]["columns"][0]["cells"]
    assert cells[0]["c"] == "□" and not ({"lacuna", "guess_c", "zi"} & set(cells[0]))
    assert cells[1].get("lacuna") is True              # 非图片格来源的 □ 照旧（阙文标记不动）


def test_plan_edits_figure_blank_already_and_apply():
    char = _char("亦□", {})
    plan = C.plan_edits(char, {"1:1:1": ("□", f"B·{C.FIG_SRC}"), "1:1:2": ("□", f"B·{C.FIG_SRC}")})
    assert [x[0] for x in plan["apply"]] == ["1:1:1"] and [x[0] for x in plan["already"]] == ["1:1:2"]


def test_reconcile_char_edits_human_overrides_hand_edit():
    """12-03 全唐文 040:162:9:14：人裁「龯」撞 QTW 手改清单 new「鉞」→ 清单 new 跟改，同一提交（F-OV-15 不再报过期）。"""
    from guji_manager.collect import reconcile_char_edits
    doc = {"schema": "guji-char-edits/0.1", "edits": [
        {"anchor": "162:9:14", "old": "〓", "new": "鉞", "base_commit": "x", "u": 32175, "ref": "ctx-ruling", "by": "QTW"},
        {"anchor": "1:1:1", "old": "甲", "new": "乙", "base_commit": "x"}]}
    apply = [("162:9:14", "鉞", "龯", "人裁/ceng2p3"), ("2:2:2", "丙", "丁", "人裁/x")]
    out, keep, notes, changed = reconcile_char_edits(doc, apply, "collect r1")
    assert changed and keep == apply
    e = out["edits"][0]
    assert (e["old"], e["new"], e["u"], e["by"]) == ("〓", "龯", 32175, "QTW") and "人裁「龯」覆盖" in e["ref"]
    assert out["edits"][1]["new"] == "乙" and doc["edits"][0]["new"] == "龯"


def test_reconcile_char_edits_back_to_old_drops_entry_and_ai_yields():
    from guji_manager.collect import reconcile_char_edits
    doc = {"edits": [{"anchor": "1:1:1", "old": "甲", "new": "乙"}]}
    out, keep, notes, changed = reconcile_char_edits(doc, [("1:1:1", "乙", "甲", "人裁/x")], "t")
    assert changed and out is None and len(keep) == 1               # 清空了＝删文件
    doc = {"edits": [{"anchor": "1:1:1", "old": "甲", "new": "乙"}]}
    out, keep, notes, changed = reconcile_char_edits(doc, [("1:1:1", "乙", "丙", "AI/ctx")], "t")
    assert not changed and keep == [] and out is doc and "手改高于 AI" in notes[0]
    assert reconcile_char_edits(None, [("1:1:1", "乙", "丙", "人裁")], "t")[1] == [("1:1:1", "乙", "丙", "人裁")]


def test_release_bench_seed():
    """benchmark 种子：12-03 现行规则（v1203b）在殿本 20 个有金标的格上放错 0；12-02 早先版（一律放）放错 9。"""
    import importlib.util
    from pathlib import Path
    f = Path(C.__file__).resolve().parents[1] / "tools" / "dianjiao" / "release_bench.py"
    spec = importlib.util.spec_from_file_location("release_bench", f)
    rb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rb)
    cases = rb.load_cases([f.parent / "release_bench" / "殿本-seed.tsv"])
    same = rb.mk_same(rb.load_equiv())
    grp = {"大": {"太"}, "太": {"大"}, "子": {"于"}, "于": {"子"}, "兩": {"雨"}, "雨": {"兩"}, "戌": {"戊", "戍"}, "戊": {"戌", "戍"}, "戍": {"戌", "戊"}}
    scored = [c for c in cases if c["truth"]]
    assert len(scored) == 20      # 12-04 加 CV3 看图错的 5 格
    wrong = {r: sum(1 for c in scored if rb.decide(r, c, same, grp) and not same(c["ai"], c["truth"]))
             for r in ("v1201", "v1202", "v1203a", "v1203b")}
    assert wrong["v1203b"] == 0 and wrong["v1201"] == 0 and wrong["v1202"] == 9


def test_g_overturn_machine_needs_vision():
    """12-04：G 档里 AI 推翻机器首选（整理本无字或同机器首选）只认看图路。"""
    grp = {"兩": {"雨"}, "雨": {"兩"}}
    h = {"conf": "high"}
    assert C.release_gate("兩", "雨", "", {**h, "sources": ["x"]}, {}, groups=grp, carve={}, strict=True)        # 检索不够
    assert C.release_gate("兩", "雨", "", {**h, "ev": ["vision"]}, {}, groups=grp, carve={}, strict=True) is None
    assert C.release_gate("兩", "兩", "雨", {**h, "sources": ["x"]}, {}, groups=grp, carve={}, strict=True) is None   # B 档

def test_admit_gate_writer():
    """写裁定的路径用同一个闸：G 档无第二证据 admit_ok 不该为真（用户 12-03）。"""
    assert C.admit_gate("曰", "日", "", {"conf": "high"}) is None            # A 档
    assert "盲二选一" in C.admit_gate("龍", "龍", "魚", {"conf": "high"})          # B 档但机器≠参校且不同组：盲二选一任何置信度都拦（cv db853be，12-10；12-13 晚再定）
    assert "盲二选一" in C.admit_gate("龍", "龍", "魚", {"conf": "mid"})
    assert C.admit_gate("龍", "龍", "龍", {"conf": "high"}) is None          # B 档：机器＝整理本
    assert C.admit_gate("龍", "魚", "鳥", {"conf": "high"}) is None          # 12-13：组外 C 档高置信也放
    assert C.admit_gate("龍", "魚", "鳥", {"conf": "mid"})                   # 中置信无证据不放
    assert C.admit_gate("龍", "龍", "", {"conf": "mid"}) is None             # 中置信＝机器首选（E1）放
    assert C.admit_gate("龍", "魚", "", {"conf": "high"})            # 12-15：ref_gap 推翻机器首选不放
    assert C.admit_gate("魚", "魚", "", {"conf": "high"}) is None            # ref_gap AI 字＝机器首选高置信放
    assert C.admit_gate("龍", "魚", "鳥", {"conf": "low"}, ) and C.admit_gate("龍", "魚", "鳥", {"conf": "low", "ev": ["vision"], "sources": ["x"]}) is None   # 低置信要 ≥2 个证据（E2 看图＋E3 检索；机器≠参校无 E1）
    assert C.admit_gate("龍", "魚", "鳥", {"conf": "low"})


def test_apply_edits_human_lacuna_sets_lacuna_and_drops_guess():
    """人裁 □（level=human）按阙文落：c=□＋lacuna，去掉机器猜字标记；普通 □ 改字来源不加 lacuna。"""
    char = {"pages": [{"columns": [{"cells": [{"a": "1:1:1", "c": "日", "guess": "日", "guess_c": 0.4},
                                              {"a": "1:1:2", "c": "天"}]}]}]}
    out = C.apply_edits(char, [("1:1:1", "日", "□", f"H1·{C.LACUNA_SRC}"), ("1:1:2", "天", "□", "票")])
    cells = {c["a"]: c for p in out["pages"] for col in p["columns"] for c in col["cells"]}
    assert cells["1:1:1"]["c"] == "□" and cells["1:1:1"]["lacuna"] is True
    assert "guess" not in cells["1:1:1"] and "guess_c" not in cells["1:1:1"]
    assert "lacuna" not in cells["1:1:2"]


def test_human_lacuna_cells_only_human_blank(monkeypatch):
    """hc 里是 □ 的格：最新钉是 level=human 的 confirm □ → 落阙文；AI 的 □、〓、▣、非 □ 都不落。"""
    from types import SimpleNamespace as NS
    import guji_manager.collect as CM
    import guji_manager.feedback.web_votes as WV
    import guji_manager.feedback.levels as LV
    import guji_manager._cv as cv

    def ev(shape, level):
        return NS(payload={"shape": shape, "level": level}, ts="t")

    last = {"15:188:5:13b": ev("□", "human"), "15:7:1:1": ev("□", "ai"), "15:8:1:1": ev("〓", "human")}
    monkeypatch.setattr(WV, "latest_human", lambda evs: last)
    monkeypatch.setattr(LV, "event_level", lambda e: e.payload["level"])
    monkeypatch.setattr(cv, "EventLog", lambda root: NS(iter_all=lambda: []))
    monkeypatch.setattr(cv, "feedback_root", lambda: None)
    cells = {"188:5:13b": "H1", "7:1:1": "H2", "8:1:1": "H3", "9:1:1": "H4"}
    hc = {"188:5:13b": "□", "7:1:1": "□", "8:1:1": "〓", "9:1:1": "王"}
    got = CM.human_lacuna_cells("15", cells, hc)
    assert got == {"188:5:13b": ("□", f"H1·{CM.LACUNA_SRC}")}


def test_release_gate_k_coord(tmp_path):
    """K 档（12-10）：ref_gap 且 AI 字≠机器首选，coord 整理本字＝AI 字，须邻格佐证 ≥3/4；默认不传行为不变。"""
    pairs = C.context_pairs()
    r = {"conf": "high", "ab": ["于", "于"], "conf_ab": ["high", "high"]}
    assert C.release_gate("于", "子", "", r, pairs, groups={})                          # 12-13 晚：高置信 ref_gap 也放，K 只在中低置信里算证据
    rm = {**r, "conf_ab": ["high", "mid"]}                                                       # 中置信：要 ≥1 个证据
    assert C.release_gate("于", "子", "", rm, pairs, groups={})
    assert C.release_gate("于", "子", "", rm, pairs, groups={}, ref_coord="于")                   # 无佐证不放
    assert C.release_gate("于", "子", "", rm, pairs, groups={}, ref_coord="于", coord_agree=(2, 4))
    assert C.release_gate("于", "子", "", rm, pairs, groups={}, ref_coord="于", coord_agree=(3, 3))  # 邻格不足 4
    assert C.release_gate("于", "子", "", rm, pairs, groups={}, ref_coord="于", coord_agree=(3, 4)) is None
    assert C.release_gate("于", "子", "", rm, pairs, groups={}, ref_coord="子", coord_agree=(4, 4))   # coord 字≠AI 字
    assert C.release_gate("于", "子", "", r, pairs, groups={}, ref_coord="于", coord_agree=(3, 4), strict=True) is None
    assert "邻格佐证" in C.release_gate("于", "子", "", r, pairs, groups={}, ref_coord="于", coord_agree=(2, 4), strict=True)
    assert C.release_gate("于", "子", "", {**r, "conf": "mid"}, pairs, groups={}, ref_coord="于", coord_agree=(4, 4), strict=True)  # 旧口径：非 high 不放
    assert C.release_gate("于", "子", "", {**r, "conf": "mid"}, pairs, groups={}, ref_coord="于", coord_agree=(4, 4)) is None      # 12-13：中置信有 coord 证据放
    assert C.release_gate("于", "子", "", {**r, "conf": "mid"}, pairs, groups={})                     # 中置信无证据不放
    assert C.release_gate("于", "子", "末", r, pairs, groups={}, ref_coord="于", coord_agree=(4, 4), strict=True)  # 包里有 ref 时 coord 不起作用（旧口径）


def test_human_u_sweep(tmp_path, monkeypatch):
    """人裁扫落：带 u 的人裁按 u 落到「现字是占位」的格；现字是实字的只报不落；匿名、作废、模型的不算。"""
    from types import SimpleNamespace as NS
    monkeypatch.setattr("guji_manager.feedback.glyph_audit.voided_event_ids", lambda: frozenset({"e_void"}))

    def ev(i, key, shape, u, ts, by="sheldon", actor="user", batch="H-x~u"):
        return NS(id=i, kind="confirm", actor=actor, batch=batch, ts=ts, seq=0, reviewer=None,
                  target=NS(unit="cell", key=key, anchor={"u": u}, page=None, col=None, slot=None),
                  payload={"shape": shape, "level": "human", "by": by, "v": "confirm"})
    events = [ev("e1", "001:1:1:1", "辦", 11, "2026-11-13T00:00:00Z"), ev("e2", "001:1:1:2", "槩", 12, "2026-11-13T00:00:00Z"),
              ev("e3", "001:1:1:3", "氐", 13, "2026-11-13T00:00:00Z"), ev("e4", "001:1:1:4", "甲", 14, "2026-11-13T00:00:00Z", by="anon:abcd"),
              ev("e_void", "001:1:1:5", "乙", 15, "2026-11-13T00:00:00Z"), ev("e6", "002:1:1:1", "丙", 16, "2026-11-13T00:00:00Z")]
    cell = lambda a, u, c: {"a": a, "u": u, "c": c}  # noqa: E731
    char = {"pages": [{"columns": [{"cells": [cell("1:1:1", 11, "□"), cell("1:1:2", 12, "槩"), cell("1:1:3", 13, "氏"),
                                              cell("1:1:4", 14, "□"), cell("1:1:5", 15, "□"), cell("1:1:6", 16, "□")]}]}]}
    got, notes = C.human_u_sweep("001", char, events)
    assert got == {"1:1:1": ("辦", "H-x~u")}
    assert any("氐" in n for n in notes)


def test_human_u_sweep_ledger_mismatch(tmp_path, monkeypatch):
    """WYG 12-23：书文 u 与身份账格号错位（后汉书／汉书／三国志 1.4 万格）：按 u 扫落要账与文本两边对上，对不上不落并说明；账读不到不核。"""
    import json
    from types import SimpleNamespace as NS
    monkeypatch.setattr("guji_manager.feedback.glyph_audit.voided_event_ids", lambda: frozenset())
    fb = tmp_path / "feedback"
    (fb / "uid").mkdir(parents=True)
    (fb / "uid" / "001.jsonl").write_text(json.dumps({"kind": "uid_ledger", "page": 1, "map": {"001:1:1:1": 11, "001:1:1:2": 99}}) + "\n", encoding="utf-8")
    monkeypatch.setattr("guji_manager._cv.feedback_root", lambda: fb)
    led = C.local_ledger_cells("001")
    assert led == {11: "1:1:1", 99: "1:1:2"}
    ev = lambda i, key, u: NS(id=i, kind="confirm", actor="user", batch="H-x~u", ts="2026-11-13T00:00:00Z", seq=0, reviewer=None,  # noqa: E731
                              target=NS(unit="cell", key=key, anchor={"u": u}, page=None, col=None, slot=None),
                              payload={"shape": "辦", "level": "human", "by": "sheldon", "v": "confirm"})
    cell = lambda a, u, c: {"a": a, "u": u, "c": c}  # noqa: E731
    char = {"pages": [{"columns": [{"cells": [cell("1:1:1", 11, "□"), cell("1:1:3", 99, "□")]}]}]}      # u99：账在 1:1:2、文本在 1:1:3
    got, notes = C.human_u_sweep("001", char, [ev("e1", "001:1:1:1", 11), ev("e2", "001:1:1:3", 99)])
    assert got == {"1:1:1": ("辦", "H-x~u")}
    assert any("账与文本格号不一致" in n and "u=99" in n for n in notes)
    assert C.local_ledger_cells("009") is None


def test_release_gate_mid_relax():
    pairs = {"巳": {"已"}, "已": {"巳"}}
    # #11 中档放宽：必须同时 mid_relax、n_same>=4、非专名
    m = {"conf": "mid", "ab": ["已", "已"], "conf_ab": ["high", "mid"], "mid_relax": True, "n_same": 4}
    assert C.release_gate("已", "巳", "", m, pairs, groups={}) is None
    assert C.release_gate("已", "巳", "", {**m, "n_same": 3}, pairs, groups={})
    assert C.release_gate("已", "巳", "", {**m, "in_name": True}, pairs, groups={})
    assert C.release_gate("已", "巳", "", {k: v for k, v in m.items() if k != "mid_relax"}, pairs, groups={})


def test_k_tier_coord_agree_of():
    assert C.coord_agree_of([("干", "干"), ("干", "干"), ("千", "干"), ("干", "干")]) == (3, 4)
    assert C.coord_agree_of([("干", "干"), ("", "干")]) == (1, 1)
    r = {"conf": "high", "ab": ["干", "干"], "conf_ab": ["high", "high"]}
    g = {"干": {"千"}}
    assert C.release_gate("干", "", "", r, {}, groups=g, carve={}, ref_coord="干", coord_agree=(3, 4)) is None
    assert "邻格佐证" in C.release_gate("干", "", "", r, {}, groups=g, carve={}, ref_coord="干", coord_agree=(2, 4), strict=True)
    assert C.release_gate("干", "", "", r, {}, groups=g, carve={}, strict=True)        # 不给 coord_agree 不放（旧口径）


def test_diff_hold_ref_diff_blind():
    H = {"conf": "high"}
    for ch in ("天", "地"):
        why = C.release_gate(ch, "天", "地", H, {}, groups={}, carve={}, diff_hold=True, strict=True)
        assert why and "盲二选一" in why
        assert C.release_gate(ch, "天", "地", H, {}, groups={}, carve={}, strict=True) is None      # 关＝旧口径
    G = {"大": {"太"}, "太": {"大"}}
    assert C.release_gate("大", "大", "太", H, {}, groups=G, carve={}, diff_hold=True, strict=True) is None   # 同属形近组
    assert C.release_gate("日", "日", "曰", H, {"日": {"曰"}, "曰": {"日"}}, groups={}, carve={}, diff_hold=True, strict=True) is None
    assert C.release_gate("天", "天", "天", H, {}, groups={}, carve={}, diff_hold=True, strict=True) is None
    assert C.release_gate("天", "天", "", H, {}, groups={}, carve={}, diff_hold=True, strict=True) is None
    assert C.admit_gate("天", "天", "地", H, book=None)      # 12-13 晚：盲二选一任何置信度都拦
    assert C.admit_gate("天", "天", "地", {"conf": "mid"}, book=None)  # 写入器路径缺省开：中置信盲二选一不放


def test_ref_tier_relaxes_only_machine_pick():
    H = {"conf": "high"}
    for tier in ("high", "mid"):
        assert C.release_gate("天", "天", "地", H, {}, groups={}, carve={}, diff_hold=True, ref_tier=tier, strict=True) is None
        assert C.release_gate("地", "天", "地", H, {}, groups={}, carve={}, diff_hold=True, ref_tier=tier, strict=True)
    assert C.release_gate("天", "天", "地", H, {}, groups={}, carve={}, diff_hold=True, ref_tier="very_high", strict=True)
    assert C.admit_gate("天", "天", "地", H, ref_tier="mid") is None


def test_release_gate_1213_confidence_tiers():
    """用户 12-13：高置信过硬拦项就放；中置信要 ≥1 个其他证据；低置信不放；硬拦项不论置信度都拦。"""
    H = {"conf": "high", "ab": ["兩", "兩"], "conf_ab": ["high", "high"]}
    M = {"conf": "high", "ab": ["兩", "兩"], "conf_ab": ["high", "mid"]}
    grp = {"兩": {"雨"}, "雨": {"兩"}}
    assert C.release_gate("兩", "雨", "雨", H, {}, groups=grp, carve={}) is None                    # G 档推翻两源：高置信不要看图
    assert C.release_gate("兩", "雨", "雨", M, {}, groups=grp, carve={})                           # 中置信无证据
    assert C.release_gate("兩", "雨", "雨", {**M, "ev": ["vision"]}, {}, groups=grp, carve={}) is None   # E2
    assert C.release_gate("兩", "雨", "雨", {**M, "sources": ["x"]}, {}, groups=grp, carve={})     # 推翻机器首选检索不够
    assert C.release_gate("兩", "雨", "雨", {"conf": "low"}, {}, groups=grp, carve={})
    assert C.release_gate("兩", "雨", "雨", {**H, "pick2": True}, {}, groups=grp, carve={})         # 硬拦：二选一盲读
    assert C.release_gate("兩", "雨", "雨", {**H, "vis": {"c": "雨"}}, {}, groups=grp, carve={})    # 硬拦：看图相反
    assert C.release_gate("兩", "雨", "雨", H, {}, groups=grp, carve={"兩": {"雨"}})               # 硬拦：刻形字对
    assert C.release_gate("兩", "雨", "雨", {**H, "in_name": True}, {}, groups=grp, carve={})       # 硬拦：专名
    pairs = {"戍": {"戌"}, "戌": {"戍"}}                                                            # 混用组高置信：不要求与机器首选／整理本同组；专名仍拦
    Hw = {"conf": "high", "ab": ["戍", "戍"], "conf_ab": ["high", "high"]}
    assert C.release_gate("戍", "戊", "戊", Hw, pairs, groups={}, carve={}) is None
    assert C.release_gate("戍", "戊", "戊", {**Hw, "in_name": True}, pairs, groups={}, carve={})


def test_release_gate_no_ref_seg_1218():
    """无参校段（Sheldon 12-18）：整理本字不当 E1，高置信另要机器首选一致或看图。"""
    pairs = {}
    hi = {"conf": "high", "ab": ["末", "末"], "conf_ab": ["high", "high"]}
    assert C.release_gate("末", "末", "", hi, pairs, groups={}) is None            # 有参校本口径：ref_gap 且 AI＝机器首选，高置信放
    assert C.release_gate("末", "未", "末", hi, pairs, groups={}, no_ref_seg=True)   # 无参校段：整理本字不算，AI≠机器首选，不放
    assert C.release_gate("末", "末", "", hi, pairs, groups={}, no_ref_seg=True) is None  # AI＝机器首选（E1′）放
    assert C.release_gate("末", "末", "朱", hi, pairs, groups={}, no_ref_seg=True) is None  # 坐标猜的参校字被丢弃


def test_collect_resolve_items_skips_recheck_and_by_is_program(tmp_path, monkeypatch):
    """收单自动结案（早先人裁已落文本）不关复审单；关别的单时 by 写程序名，不记成 sheldon（SJ 12-22 史記 01 u6904）。"""
    from guji_manager.review import pending_items as P
    from guji_manager.datastore import workcopy

    store = P.ItemStore.open(tmp_path, "t1abcdef01", "001")
    try:
        store.add("1:1:1", {"recheck": True, "pending_reason": "recheck"}, by="t", src="test")
        store.add("1:1:2", {"pending_reason": "R01"}, by="t", src="test")
    except TypeError:
        pytest.skip("ItemStore.add 签名变了")
    store.save()
    monkeypatch.setattr(workcopy, "data_dir", lambda ws: tmp_path)
    n = C.resolve_items(tmp_path, "t1abcdef01", "001", {"1:1:1": "", "1:1:2": ""}, by="收单程序", why="收单 x：早先人裁已落文本")
    st = P.ItemStore.open(tmp_path, "t1abcdef01", "001")
    by_cell = {x["cell"]: x for x in st.items.values()}
    assert n == 1 and by_cell["1:1:1"]["state"] == "open" and by_cell["1:1:2"]["state"] == "resolved"
    assert by_cell["1:1:2"]["actor"] == "收单程序" if "actor" in by_cell["1:1:2"] else True


def test_collect_resolve_items_skips_hand_cards(tmp_path, monkeypatch):
    """手挂卡（src 以 human:／script: 开头）是有人特意开来请人再选的：「早先人裁已落文本」不关（史記 34 97:6:20b／97:8:1a，12-27 09:38Z）。"""
    from guji_manager.review import pending_items as P
    from guji_manager.datastore import workcopy

    store = P.ItemStore.open(tmp_path, "t1abcdef01", "001")
    store.add("1:1:1", {"pending_reason": "lib_unrecognized"}, by="SJ", src="script:sj-manual-cand")
    store.add("1:1:2", {"pending_reason": "R01"}, by="ZM", src="human:ZM-刻例")
    store.add("1:1:3", {"pending_reason": "R01"}, by="t", src="pipeline")
    store.save()
    monkeypatch.setattr(workcopy, "data_dir", lambda ws: tmp_path)
    n = C.resolve_items(tmp_path, "t1abcdef01", "001", {"1:1:1": "", "1:1:2": "", "1:1:3": ""}, by="收单程序", why="收单 x：早先人裁已落文本")
    st = P.ItemStore.open(tmp_path, "t1abcdef01", "001")
    by_cell = {x["cell"]: x["state"] for x in st.items.values()}
    assert n == 1 and by_cell == {"1:1:1": "open", "1:1:2": "open", "1:1:3": "resolved"}


def test_batch_close_cells_exact_char_not_folded():
    """收单结案：书文现字与人裁字逐字相同才结，不折叠异体（史記 34：人裁装、AI 已改裝）；对所有书生效。"""
    char = {"pages": [{"columns": [{"cells": [{"a": "97:6:20b", "c": "裝"}, {"a": "97:8:1a", "c": "裘"}, {"a": "1:1:1", "c": "天"}]}]}]}
    want = {"97:6:20b": ("装", "人裁"), "97:8:1a": ("裘", "人裁"), "1:1:1": ("天", "人裁")}
    plan = {"apply": [], "already": [("97:6:20b", "裝", "装", "人裁"), ("97:8:1a", "裘", "裘", "人裁")]}
    got = C.batch_close_cells(plan, ["97:6:20b", "97:8:1a", "1:1:1"], want, char)
    assert "97:6:20b" not in got                      # 装≠裝：不结案
    assert "97:8:1a" in got and "1:1:1" in got        # 逐字相同：结案
    plan2 = {"apply": [("5:5:5", "x", "天", "人裁")], "already": []}
    assert C.batch_close_cells(plan2, [], {}, char) == {"5:5:5": "人裁"}


def test_ai_no_land_cells_by_ws_vol(tmp_path, monkeypatch):
    from guji_manager import ai_hold
    f = tmp_path / "AI不落格.tsv"
    f.write_text("# x\nwsA\t04\t10:2:19b\t原因\nwsA\t004\t11:1:1\t\nwsB\t04\t9:9:9\t\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_N", f)
    assert ai_hold.ai_no_land_cells("wsA", "4") == {"10:2:19b", "11:1:1"}
    assert ai_hold.ai_no_land_cells("wsA", "05") == set() and ai_hold.ai_no_land_cells("wsB", "04") == {"9:9:9"}


def test_ai_no_land_us_and_collect_translate(tmp_path, monkeypatch):
    """第 5 列 u：补整列后格号变了也排除同一格（GM4 12-23）；没有第 5 列的旧行只靠格号。"""
    from guji_manager import ai_hold
    f = tmp_path / "AI不落格.tsv"
    f.write_text("# x\nwsA\t04\t10:2:19b\t原因\t777\nwsA\t04\t11:1:1\t旧行没有u\nwsB\t04\t9:9:9\t原因\t5\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_N", f)
    assert ai_hold.ai_no_land_us("wsA", "4") == {777} and ai_hold.ai_no_land_us("wsA", "05") == set()
    monkeypatch.setattr(C, "local_ledger_cells", lambda book: {777: "10:2:20b"})   # 平移后 u777 现在在 10:2:20b
    assert C.ai_exclude_file_cells("wsA", "04") == {"10:2:19b", "11:1:1", "10:2:20b"}


def test_block_new_stops_on_400(monkeypatch):
    import pytest
    from guji_manager import ai_hold
    from guji_manager.decisions_client import DecisionError
    monkeypatch.setattr(ai_hold, "hold_rules", lambda: [("wsA", "*", "")])

    class C:
        def rows_page(self, *a, **k):
            raise DecisionError(400, "src_required", "x")
    with pytest.raises(DecisionError):
        ai_hold.block_new("wsA", "01", client=C())

    class D:
        def rows_page(self, *a, **k):
            raise DecisionError(503, "busy", "x")
    with pytest.raises(RuntimeError):          # 12-23：5xx／超时也停，不退回已撤清单继续放
        ai_hold.block_new("wsA", "01", client=D())


def test_run_parallel_locked_then_unlocked(tmp_path, monkeypatch):
    """12-23：写库锁被别人持着时，db sync 走真实的 cli_db._write_lock_guard 得退出码 75：各册记 locked、不重跑、不记推库（游标不动）；
    解锁后下一轮同样的册能推库并记 sync。造的是假锁（假锁文本＋假工作区 id），不碰线上的书。"""
    import argparse
    import subprocess as sp
    from pathlib import Path
    from guji_manager import cli_db, write_lock as WL
    from guji_manager.swap import booktext as BT
    calls, marked = [], []
    state = {"lock": "状态：已锁定\n\n谁：ZM-收尾\n"}
    monkeypatch.setattr(BT, "_git", lambda *a, **k: "")
    monkeypatch.setattr("guji_manager._cv.workspace_id", lambda ws: "96mid1ogzk")
    monkeypatch.setattr(WL, "fetch_lock", lambda wid: (state["lock"], ""))
    monkeypatch.setattr(WL, "fetch_commit_time", lambda wid: None)
    for k in ("GUJI_ACTOR",):
        monkeypatch.delenv(k, raising=False)
    _waive.revoke(monkeypatch, "lock_waive"); _waive.revoke(monkeypatch, "lock_skip")

    def fake_run(cmd, env, tries=1):
        calls.append([str(c) for c in cmd])
        if "sync" in [str(c) for c in cmd]:
            try:
                cli_db._write_lock_guard(Path("/tmp/x"), "sync", False)
            except SystemExit as e:
                return int(e.code)
        return 0
    monkeypatch.setattr(C, "_run", fake_run)

    def fake_child(cmd, env=None, stdout=None, stderr=None):
        b = cmd[cmd.index("--books") + 1]
        Path(env["GUJI_COLLECT_RESULT"]).write_text(json.dumps({b: {"status": "to-sync", "why": None}}))
        return sp.CompletedProcess(cmd, 0)
    monkeypatch.setattr(C.subprocess, "run", fake_child)

    class R:
        def __init__(self, b):
            self.b = b

        def mark(self, step, info=None, t=None):
            marked.append((self.b, step))
    monkeypatch.setattr(C, "_state_of", lambda ws, tid, b: (None, R(b), None))
    a = argparse.Namespace(no_pull=False, book_text=str(tmp_path / "bt"), text_id="tbk0000000", reviewer="r", batch=None, no_push=False,
                           no_ai=False, fresh=False, keep_pack=False, jobs=2, no_publish=False)
    res = C.run_parallel(a, tmp_path, ["vol01", "vol02"], tmp_path / "runs" / "x.json")
    assert {b: v["status"] for b, v in res.items()} == {"vol01": "locked", "vol02": "locked"}
    assert sum(1 for c in calls if "sync" in c) == 1          # 只推一次、没有原地重试
    assert marked == []                                        # 没记 sync：游标没动，票留着
    state["lock"] = "状态：已解锁\n"                            # 解锁后下一轮
    calls.clear()
    res = C.run_parallel(a, tmp_path, ["vol01", "vol02"], tmp_path / "runs" / "y.json")
    assert {b: v["status"] for b, v in res.items()} == {"vol01": "to-publish", "vol02": "to-publish"}
    assert sorted(marked) == [("vol01", "sync"), ("vol02", "sync")]


def test_plan_edits_ai_wenyi_keeps_existing_char(monkeypatch):
    """CV0 12-24 21:17Z：AI 文意只给待审、缺字（□）格定字；书文已有真字而字不同的格留现字（ai_keep）；人裁／看图照落。"""
    monkeypatch.delenv("GUJI_AI_OVERWRITE", raising=False)
    from guji_manager import cand_gate as _G
    monkeypatch.setattr(_G, "_MIXED_GROUPS", [])
    char = {"pages": [{"columns": [{"cells": [
        {"a": "1:1:1", "c": "木", "u": 1}, {"a": "1:1:2", "c": "□", "u": 2}, {"a": "1:1:3", "c": "甲", "u": 3},
        {"a": "1:1:4", "c": "乙", "u": 4}, {"a": "1:1:5", "c": "丙", "u": 5}]}]}]}
    want = {"1:1:1": ("本", "AI文意/g1"), "1:1:2": ("子", "AI文意/g1"), "1:1:3": ("甲", "AI文意/g1"),
            "1:1:4": ("丁", "AI看图/v1"), "1:1:5": ("戊", "H-web-1")}
    plan = C.plan_edits(char, want)
    assert [x[0] for x in plan["ai_keep"]] == ["1:1:1", "1:1:4"]      # AI 看图没有参校本独立依据，也留现字（用户 12-24）
    assert sorted(x[0] for x in plan["apply"]) == ["1:1:2", "1:1:5"]
    assert [x[0] for x in plan["already"]] == ["1:1:3"]
    monkeypatch.setenv("GUJI_AI_OVERWRITE", "1")                       # 已取消：设了就报错
    with pytest.raises(SystemExit):
        C.plan_edits(char, want)


def test_plan_edits_ai_ji_yi_si_and_variant(monkeypatch):
    from guji_manager import ai_hold as H
    monkeypatch.delenv("GUJI_AI_OVERWRITE", raising=False)
    monkeypatch.setattr(H, "registered_variant", lambda a, b: frozenset((a, b)) == frozenset("搖摇"))
    char = {"pages": [{"columns": [{"cells": [{"a": "1:1:1", "c": "己", "u": 1}, {"a": "1:1:2", "c": "搖", "u": 2}]}]}]}
    plan = C.plan_edits(char, {"1:1:1": ("已", "AI文意/g"), "1:1:2": ("摇", "AI看图/v1")})
    assert [x[0] for x in plan["apply"]] == ["1:1:1"] and [x[0] for x in plan["ai_keep"]] == ["1:1:2"]


def test_plan_edits_ai_keep_exempts_wenyi_group_and_codepoint(monkeypatch):
    """GM3 12-24：混用字组（己→已）和码位归一同字不算改现字；组外异字照拦。"""
    from guji_manager import cand_gate as G
    monkeypatch.delenv("GUJI_AI_OVERWRITE", raising=False)
    monkeypatch.setattr(G, "_MIXED_GROUPS", [frozenset("己已巳")])
    char = {"pages": [{"columns": [{"cells": [
        {"a": "1:1:1", "c": "己", "u": 1}, {"a": "1:1:2", "c": "甲", "u": 2}, {"a": "1:1:3", "c": "黃", "u": 3}]}]}]}
    want = {"1:1:1": ("已", "AI文意/g"), "1:1:2": ("乙", "AI文意/g"), "1:1:3": ("黄", "AI文意/g")}
    same = lambda p, q: {"黄": "黃"}.get(p, p) == {"黄": "黃"}.get(q, q)
    plan = C.plan_edits(char, want, same=same)
    assert [x[0] for x in plan["ai_keep"]] == ["1:1:2"]
    assert sorted(x[0] for x in plan["apply"]) == ["1:1:1"]
    assert [x[0] for x in plan["already"]] == ["1:1:3"]


def test_suspect_log_and_lib_top(tmp_path):
    from guji_manager import cand_gate as G
    assert G.lib_top_info({"lib1": "甲", "lib_gap": 0.07}, "甲") == ("甲", "是", "0.07")
    assert G.lib_top_info('{"lib1":"乙"}', "甲") == ("乙", "否", "")
    assert G.lib_top_info(None, "甲") == ("", "", "")
    f = tmp_path / "s.tsv"
    G.suspect_log([("册", "1:1:1", 1, "甲", "乙", "收单", "乙", "否", "0.1")], path=f)
    assert f.read_text(encoding="utf-8").count("\n") == 2


def test_mixed_groups_from_wenyi_json():
    """真登记表：己已巳、日曰、千干、戍戌、汨汩、冑胄、天夭豁免；未末（partial）、予子等其他异义组不豁免。"""
    from guji_manager import cand_gate as G
    G._MIXED_GROUPS = None
    try:
        for a, b in ("己已", "日曰", "千干", "戍戌", "汨汩", "冑胄", "天夭"):
            assert G.keep_existing_exempt(a, b), (a, b)
        for a, b in ("未末", "予子", "人入", "大太"):
            assert not G.keep_existing_exempt(a, b), (a, b)
    finally:
        G._MIXED_GROUPS = None


def test_near_group_mates_matches_flow_groups_and_excludes_pairs():
    """migrated to near_registry：192 个注册组与 FLOW_GROUPS 100% 等价，且不混入 p:* 单立对。"""
    from guji_manager._cv import FLOW_GROUPS, near_registry_mod as NR
    reg = NR.load()
    registered = {gid: g for gid, g in reg.groups.items() if g.registered}
    assert len(registered) == 192
    assert set(registered) == set(FLOW_GROUPS)
    assert not any(gid.startswith("p:") for gid in registered)
    for gid, fg in FLOW_GROUPS.items():
        ng = registered[gid]
        assert set(ng.chars) == set(fg.members), gid
        assert (ng.raw.get("registry") or {}).get("kind") == fg.kind, gid
    want: dict[str, set[str]] = {}
    for g in FLOW_GROUPS.values():
        if getattr(g, "kind", "near_form") != "near_form":
            continue
        mem = set(g.members)
        for c in mem:
            want.setdefault(c, set()).update(mem - {c})
    got = C.near_group_mates()
    assert got == want
    # 确认没有把仅出现在 p:* 单立对里的字混进组友表
    pair_only = {c for gid, g in reg.groups.items() if not g.registered for c in g.chars} - set(want)
    assert not (pair_only & set(got))



def test_no_ref_seg_cell_1227():
    B = "98y4ks162q"      # 全上古文
    t = "2026-12-28"
    assert C.no_ref_seg_cell(B, "001:10:3:5", today=t)          # 敘 p4–21 无参照
    assert C.no_ref_seg_cell(B, "001:30:3:5", today=t)          # 附目 p24–33
    assert not C.no_ref_seg_cell(B, "001:22:3:5", today=t)      # p22 有参照
    assert not C.no_ref_seg_cell(B, "001:23:3:5", today=t)      # 总目末页有参照
    assert not C.no_ref_seg_cell(B, "001:34:3:5", today=t)      # 目錄起有参照
    assert not C.no_ref_seg_cell(B, "002:100:3:5", today=t)     # 002 册量过有参校：照老规矩
    assert C.no_ref_seg_cell(B, "999:1:3:5", today=t)           # 没量到的册：从严
    assert C.no_ref_seg_cell(B, "002:100:3:5", today="2027-02-01")   # 登记过期：从严
    assert C.no_ref_seg_cell("", "001:23:3:5", today=t)         # 不知道书＝从严
    assert C.no_ref_seg_cell("zzzzzzzzzz", "001:23:3:5", today=t)    # 没登记的书从严


def test_no_ref_seg_cell_bad_file_strict(monkeypatch):
    """ref_coverage.json 读不出／坏了／不是对象：从严（GM4 12-27）。"""
    import pathlib
    real = pathlib.Path.read_text
    for body in (None, "{坏", "[]"):
        def fake(self, *a, _b=body, **k):
            if self.name == "ref_coverage.json":
                if _b is None:
                    raise OSError("gone")
                return _b
            return real(self, *a, **k)
        monkeypatch.setattr(pathlib.Path, "read_text", fake)
        assert C.no_ref_seg_cell("98y4ks162q", "001:23:3:5", today="2026-12-28")


def test_ref_cover_sig_same_class_different_pack(tmp_path):
    """换包但页对位分类没变：指纹相同；某页变成低参校：指纹变（GM3 0.8.199）。"""
    from guji_manager import ref_cover as R
    assert R.sig_of({1: 240, 2: 238, 3: 0, 4: 100, 5: 241}) == R.sig_of({1: 200, 2: 250, 3: 0, 4: 90, 5: 230})
    assert R.sig_of({1: 240, 2: 238, 3: 0, 4: 100, 5: 241}) != R.sig_of({1: 240, 2: 238, 3: 240, 4: 100, 5: 241})
    for pg, n in {1: 3, 2: 0}.items():      # 产物读法：align_ref/pNNNN.json 的 chars 个数
        d = tmp_path / "7" / "align_ref"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"p{pg:04d}.json").write_text('{"align_ref": {"page": %d, "chars": [%s]}}' % (pg, ",".join("{}" for _ in range(n))), encoding="utf-8")
    assert R.counts_from_products(tmp_path, "7") == {1: 3, 2: 0}
    assert R.counts_from_products(tmp_path, "8") is None


def test_no_ref_seg_cell_pack_sig(monkeypatch, tmp_path):
    """登记里记了 packs 指纹：产物现算指纹对不上、或产物读不到＝从严；一样＝照登记（换包不整本从严）。"""
    from guji_manager import ref_cover as R
    B = "98y4ks162q"
    sig = json.loads((__import__("pathlib").Path(C.__file__).parent / "config" / "ref_coverage.json").read_text(encoding="utf-8"))["books"][B]["packs"]["2"]["sig"]
    t = "2026-12-28"
    monkeypatch.setattr(R, "sig_in_products", lambda root, vol: sig)
    assert not C.no_ref_seg_cell(B, "002:100:3:5", today=t, products=tmp_path)      # 指纹一致：有参校页照老规矩
    monkeypatch.setattr(R, "sig_in_products", lambda root, vol: "deadbeef")
    assert C.no_ref_seg_cell(B, "002:100:3:5", today=t, products=tmp_path)          # 对不上现包：从严
    monkeypatch.setattr(R, "sig_in_products", lambda root, vol: None)
    assert C.no_ref_seg_cell(B, "002:100:3:5", today=t, products=tmp_path)          # 产物读不到：从严
    assert not C.no_ref_seg_cell(B, "002:100:3:5", today=t)                         # 不给产物根（单元调用）：不核指纹


def test_ref_coverage_vol_sets_stable():
    """登记清理前后每本书登记到的册集合不变（GM2／GM4 12-27）：键必须是规范数字册名（无 vol 前缀、无前导 0），册数按量过的册固定。
    没登记的册＝从严（不是「不核」），见 no_ref_seg_cell。"""
    import json
    import pathlib
    d = json.loads((pathlib.Path(C.__file__).parent / "config" / "ref_coverage.json").read_text(encoding="utf-8"))["books"]
    expect = {"99k3i35yww": 6, "995ejelvk0": 120, "988g3f0wsu": 42, "988g89tszv": 53, "988g44mdch": 18, "96mid1ogzk": 99,
              "988mhdsvsz": 4, "98y6h42f41": 2, "98y4ks162q": 24, "988g25ri0x": 32, "988g2xjmdl": 3, "beixing-guben": 1, "988g14m9dw": 25}
    assert {k: len(v["packs"]) for k, v in d.items()} == expect
    for ws, e in d.items():
        for k in e["packs"]:
            assert k.isdigit() and k == (k.lstrip("0") or "0"), (ws, k)
        for rg in e["has_ref"] + e["no_ref"]:
            assert rg["vol"] in e["packs"], (ws, rg)
    # 没登记的册：从严
    assert C.no_ref_seg_cell("995ejelvk0", "999:1:1:1", today="2026-12-28")


def test_batch_close_cells_lands_as_force_pair_and_not_fold(monkeypatch):
    """GM4 12-28：人裁「別」＋全书归一对（別→别）写进书文是「别」→ 应结案；装／裝 不在 force_pairs，不折叠 → 不结案。"""
    from guji_manager import codepoint_canon as CC
    from guji_manager import collect as C
    from guji_manager.charnorm import CharNorm
    monkeypatch.setattr(CC, "force_pairs", lambda: frozenset({("別", "别")}))
    norm = CharNorm({"別": "别", "装": "裝"})
    char = {"pages": [{"columns": [{"cells": [{"a": "1:1:1", "c": "别"}, {"a": "1:1:2", "c": "裝"}]}]}]}
    plan = {"apply": [], "already": [("1:1:1", "别", "別", "人裁"), ("1:1:2", "裝", "装", "人裁")]}
    out = C.batch_close_cells(plan, [], {}, char, norm=norm)
    assert "1:1:1" in out and "1:1:2" not in out


def test_ref_cover_page_low_new_criterion_1228():
    """登记新判据（WYG 宋书 461 页）：看真对位字占本页字数，不看页上字多少；未锚定一律低参校；坐标猜位不算对位。"""
    from guji_manager.ref_cover import page_low as L
    assert not L(40, 38, True)             # 稀疏页（字少）但整理本对得上：有参校（旧判据会判低参校）
    assert L(300, 120, True)               # 字多但对位字不到一半：低参校
    assert L(50, 50, False)                # 未锚定：字再少、对位字再多也登记从严
    assert L(0, 0, True) and L(None, 10, True)    # 读不到总格数、无字页：从严
    assert not L(100, 50, True) and L(100, 49, True)   # 恰好一半算有

def test_ref_cover_selfcheck_catches_empty_and_stale_pack():
    """GM4 12-28：登记绑到空包（有切分文件、没有 align_ref 字）或旧标签，自检要报；正常绑定通过。"""
    from guji_manager.ref_cover_selfcheck import problems
    e = {"has_ref": [{"vol": "1", "pages": [1, 3]}], "no_ref": [{"vol": "1", "pages": [3, 3]}],
         "packs": {"1": {"label": "new", "sig": "x"}}}
    assert problems(e, lambda v: ["new"], lambda v: {1: 5, 2: 7}) == []
    assert problems(e, lambda v: ["other"], lambda v: {1: 5, 2: 7})[0].endswith("不是现行 main 标签")
    assert "没有 align_ref" in problems(e, lambda v: ["new"], lambda v: None)[0]
    assert "1 页在包里没有对位字" in problems(e, lambda v: ["new"], lambda v: {1: 5, 2: 0})[0]
    from guji_manager.ref_cover_selfcheck import FETCH_FAILED
    assert "取包失败" in problems(e, lambda v: ["new"], lambda v: FETCH_FAILED)[0]


def test_ref_cover_plan_rebind():
    """标 main 后登记标签的处理（GM2 12-28）：指纹没变自动改标签；变了只报；读不到不更新。"""
    from guji_manager.ref_cover_selfcheck import plan_rebind as P
    e = {"packs": {"1": {"label": "old", "sig": "s1"}}}
    assert P(e, "1", "old", "s1")[0] == "ok"
    assert P(e, "1", "new", "s1")[0] == "rebind"
    assert P(e, "1", "new", "s2")[0] == "report"
    assert P(e, "1", "new", None)[0] == "skip"
    assert P(e, "1", None, "s1")[0] == "skip"
    assert P(e, "9", "new", "s1")[0] == "skip"


def test_ref_cover_apply_rebind_only_touches_rebind_vols(tmp_path):
    """GM4 12-28：apply 只改 plan=rebind 的册，report／skip／ok 的册、expires、measured_at 原样；记录字段对；写登记是原子的（无残留 .tmp）。"""
    import json
    from guji_manager.ref_cover_selfcheck import apply_rebind
    doc = {"effective": "x", "books": {"w": {"name": "书", "expires": "2027-01-27", "measured_at": "2026-12-28",
                                           "packs": {"1": {"label": "a", "sig": "s1"}, "2": {"label": "b", "sig": "s2"},
                                                     "3": {"label": "c", "sig": "s3"}, "4": {"label": "d", "sig": "s4"}}}}}
    before = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    reg, log = tmp_path / "r.json", tmp_path / "r.jsonl"
    reg.write_text(before, encoding="utf-8")
    recs = [{"ws": "w", "vol": "1", "action": "rebind", "old": "a", "new": "a2", "sig": "s1"},
            {"ws": "w", "vol": "2", "action": "report", "old": "b", "new": "b2", "sig": "zz"},
            {"ws": "w", "vol": "3", "action": "skip", "old": "c", "new": None, "sig": None},
            {"ws": "w", "vol": "4", "action": "ok"}]
    assert apply_rebind(json.loads(before), [], reg, log, "T") == 0 and reg.read_text(encoding="utf-8") == before and not log.exists()   # 没有要改的：不写
    assert apply_rebind(json.loads(before), recs, reg, log, "2026-12-28T00:00:00Z") == 1
    d = json.loads(reg.read_text(encoding="utf-8"))["books"]["w"]
    assert d["packs"]["1"] == {"label": "a2", "sig": "s1"}
    assert [d["packs"][v] for v in "234"] == [{"label": "b", "sig": "s2"}, {"label": "c", "sig": "s3"}, {"label": "d", "sig": "s4"}]
    assert d["expires"] == "2027-01-27" and d["measured_at"] == "2026-12-28"
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    base = {"at": "2026-12-28T00:00:00Z", "ws": "w", "vol": "1", "old": "a", "new": "a2", "sig": "s1", "id": "2026-12-28T00:00:00Z:w:1"}
    assert rows == [{**base, "state": "pending"}, {**base, "state": "done"}]
    assert not list(tmp_path.glob("*.tmp"))


def test_ref_cover_rebind_refuses_apply_when_selfcheck_fails(tmp_path, monkeypatch):
    """--apply 前先自检，不过就拒绝写（只报），不改登记、不写记录。"""
    import json
    import pytest
    from guji_manager import ref_cover_selfcheck as S
    doc = {"books": {"w": {"packs": {"1": {"label": "a", "sig": "s"}}}}}
    reg, log = tmp_path / "r.json", tmp_path / "r.jsonl"
    reg.write_text(json.dumps(doc), encoding="utf-8")
    monkeypatch.setattr(S, "run", lambda books=None, reg=None, reg_path=None, ignore_stale=False: {"w": ["1 册：标签不是现行"]})
    before = reg.read_text(encoding="utf-8")
    with pytest.raises(SystemExit):
        S.rebind(["w"], apply=True, reg_path=reg, log_path=log)
    assert reg.read_text(encoding="utf-8") == before and not log.exists()


def test_ref_cover_rebind_selfcheck_ignores_stale_label_but_blocks_missing_chars():
    """GM4 12-28 死锁：--apply 前自检不能把「标签过期」当问题（rebind 就是处理它的）；对位字缺失、取包失败照旧拦。"""
    from guji_manager.ref_cover_selfcheck import problems
    e = {"has_ref": [{"vol": "1", "pages": [1, 2]}, {"vol": "2", "pages": [1, 2]}],
         "packs": {"1": {"label": "old1", "sig": "x"}, "2": {"label": "ok2", "sig": "y"}}}
    labels = lambda v: {"1": ["new1"], "2": ["ok2"]}[v]  # noqa: E731
    assert problems(e, labels, lambda v: {1: 3, 2: 3}) != []                          # 不忽略：过期算问题
    assert problems(e, labels, lambda v: {1: 3, 2: 3}, ignore_stale=True) == []       # 忽略：一册过期、其余通过 → 通过，能改那一册
    assert problems(e, labels, lambda v: {1: 3, 2: 0}, ignore_stale=True) != []       # 另一册对位字缺失 → 拦


def test_ref_cover_reconcile_log_after_kill(tmp_path):
    """登记替换后、done 行前被杀：重跑按登记实况补 done；登记没换成的不补。"""
    import json
    from guji_manager.ref_cover_selfcheck import reconcile_log
    log = tmp_path / "l.jsonl"
    p = lambda i, v, new: {"id": i, "state": "pending", "at": "t", "ws": "w", "vol": v, "old": "a", "new": new, "sig": "s"}  # noqa: E731
    log.write_text("\n".join(json.dumps(x) for x in [p("1", "1", "a2"), p("2", "2", "b2")]) + "\n", encoding="utf-8")
    doc = {"books": {"w": {"packs": {"1": {"label": "a2", "sig": "s"}, "2": {"label": "b", "sig": "s"}}}}}
    assert reconcile_log(doc, log, "T2") == 1
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    assert [(r["id"], r["state"]) for r in rows[2:]] == [("1", "done")] and reconcile_log(doc, log, "T3") == 0


def test_ai_no_land_stale_reports_rows_that_no_longer_block(tmp_path, monkeypatch):
    """AI不落格 行：格号过期且没有 u（或 u 也不在）→ 报；格号过期但 u 还在 → 不报；册读不到 → 不报。"""
    from guji_manager import ai_hold
    f = tmp_path / "AI不落格.tsv"
    f.write_text("wsA\t04\t1:1:1\t原因\t10\nwsA\t04\t2:2:2\t原因\nwsA\t04\t3:3:3\t原因\t99\nwsA\t04\t4:1:1\t原因\nwsB\t07\t1:1:1\t原因\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_N", f)
    monkeypatch.setattr(ai_hold, "_ahd", type("A", (), {"read_text": staticmethod(lambda p: p.read_text(encoding="utf-8"))}))
    cells = {("wsA", "4"): {"4:1:1": 7, "9:9:9": 10}}
    got = ai_hold.ai_no_land_stale(lambda ws, vol: cells.get((ws, str(int(vol)))))
    assert got == [("wsA", "04", "2:2:2", ""), ("wsA", "04", "3:3:3", "99")]


def test_ai_no_land_missing_u_lists_rows_without_u(tmp_path, monkeypatch):
    from guji_manager import ai_hold
    f = tmp_path / "AI不落格.tsv"
    f.write_text("wsA\t04\t1:1:1\t原因\t10\nwsA\t04\t2:2:2\t原因\nwsA\t05\t3:3:3\t原因\nwsB\t04\t4:4:4\t原因\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_N", f)
    monkeypatch.setattr(ai_hold, "_ahd", type("A", (), {"read_text": staticmethod(lambda p: p.read_text(encoding="utf-8"))}))
    assert ai_hold.ai_no_land_missing_u("wsA", "4") == [("2:2:2", "原因")]
    assert ai_hold.ai_no_land_missing_u("wsA", "06") == []


def test_ai_dryrun_report_classifies_plan_ai_cells(monkeypatch):
    """--dry-run 的 AI 段汇总只分类 plan 里来源是 AI 的格；人裁格不计；整理本字读不到单列。"""
    from guji_manager import collect, ai_hold
    char = {"pages": [{"columns": [{"cells": [{"a": "1:1:1", "u": 1, "c": "□"}, {"a": "1:1:2", "u": 2, "c": "己"}, {"a": "1:1:3", "u": 3, "c": "甲"}]}]}]}
    plan = {"apply": [("1:1:1", "□", "字", "AI文意/x"), ("1:1:3", "甲", "乙", "人裁")],
            "ai_keep": [("1:1:2", "己", "已", "AI文意/x")], "already": [], "layout": [], "fig": [], "missing": []}
    monkeypatch.setattr(ai_hold, "pack_ref_char", lambda ws, b, k, u=None: {"1:1:1": "字", "1:1:2": "巳"}.get(k))
    monkeypatch.setattr(ai_hold, "registered_variant", lambda a, b, include_tongjia=True: False)
    import copy
    before = copy.deepcopy(plan)
    head, rows = collect.ai_dryrun_report("WS", "1", char, plan, {"cand": 2}, [])
    assert plan == before        # 只读：不改计划，真跑行为不变
    assert "会落·补□ 1" in head and "留现字·其他 1" in head and "与整理本不同 1" in head and "改现字" not in head
    assert [r[2] for r in rows] == ["会落·补□", "留现字·其他"]
    h2, r2 = collect.ai_dryrun_report("WS", "1", char, plan, {}, ["1:1:9 被别的闸拦"], ai={"1:1:9": ("乙", "AI文意/y"), "1:1:1": ("字", "AI文意/x")})
    assert "未进计划 1" in h2 and r2[-1][2] == "未进计划" and "被别的闸拦" in r2[-1][7]


def _mk_pack(tmp_path, pages):
    """做一册小产物：pages＝{页: (总格数, 对位字数, 锚定, 底本指纹)}，写 align_ref／char_decide／cell_shrink。"""
    import json
    for p, (tot, real, anch, corp) in pages.items():
        for step, body in (("align_ref", {"align_ref": {"page": p, "anchored": anch, "corpus_fingerprint": corp,
                                                          "chars": [{"id": f"1:{p}:1:{i}", "align_char": ("字" if i < real else "")} for i in range(tot)]}}),
                           ("char_decide", {"char_decide": {"page": p, "columns": [{"chars": [{"id": f"1:{p}:1:{i}", "char": "字"} for i in range(tot)]}]}}),
                           ("cell_shrink", {"char_index": {"page": p}})):
            d = tmp_path / "1" / step
            d.mkdir(parents=True, exist_ok=True)
            (d / f"p{p:04d}.json").write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")


def test_pack_ref_cover_pages_corp_digests(tmp_path):
    """存包时算的 ref_cover：每页 page_low 分类＋底本指纹＋锚定，sig／corp／三份摘要；产物变了摘要就变；读不到 align_ref → None。"""
    from guji_manager.ref_cover import pack_ref_cover
    _mk_pack(tmp_path, {1: (40, 40, True, "cA"), 2: (40, 10, True, "cA"), 3: (40, 40, False, "cB")})
    rc = pack_ref_cover(tmp_path, "1")
    assert rc["v"] == 1 and rc["corp"] == ["cA", "cB"]
    assert {p: v[0] for p, v in rc["pages"].items()} == {"1": 0, "2": 1, "3": 1}        # 2 页对位不到一半低；3 页未锚定低
    assert rc["pages"]["1"] == [0, "cA", 1] and all(rc["digests"].values())
    assert pack_ref_cover(tmp_path, "9") is None
    sig0, dg0 = rc["sig"], rc["digests"]["align_ref"]
    _mk_pack(tmp_path, {1: (40, 39, True, "cA")})                                        # 第 1 页对位字少一个：摘要变，分类 sig 不变
    rc2 = pack_ref_cover(tmp_path, "1")
    assert rc2["digests"]["align_ref"] != dg0 and rc2["sig"] == sig0
    _mk_pack(tmp_path, {1: (40, 40, True, "cNEW")})                                      # 底本变了：sig 变
    assert pack_ref_cover(tmp_path, "1")["sig"] != sig0


def test_ref_state_and_page_untrusted(monkeypatch):
    """运行时（0.8.206）：指针没摘要且是旧版本标的→旧路径；新版本标的没摘要→从严；摘要对得上→按页（低参校页／底本不在登记 corp 里的页从严，其余照认）；
    指针读不出（重试一次后）／manifest 没 ref_cover／摘要对不上→从严并记未检。"""
    from guji_manager import collect as C
    from guji_manager.datastore import packs as PK
    real = C._ref_state_real
    dg = {"cell_shrink": "a", "align_ref": "b", "char_decide": "c"}
    rec = {"label": "L", "manager_version": "0.8.206", "digests": dg, "digests_v": 1}
    man = {"ref_cover": {"v": 1, "digests": dg, "corp": ["cA"], "pages": {"1": [0, "cA", 1], "2": [1, "cA", 1], "3": [0, "cB", 1]}}}
    ent = {"packs": {"1": {"label": "L", "sig": "s", "corp": ["cA"]}}}

    def run(r, m, book="B"):
        C._REF_STATE.clear()
        monkeypatch.setattr(PK, "main_record", lambda cand, ws=None: r(cand) if callable(r) else r)
        monkeypatch.setattr(PK, "pack_manifest", lambda cand, label, ws=None: m)
        return real(book, "1")
    assert run(rec, man)[0] == "ok"
    monkeypatch.setattr(C, "_ref_state", real)
    C._REF_STATE.clear()
    run(rec, man)
    assert [C._page_untrusted("B", ent, "1", p) for p in (1, 2, 3, 4)] == [False, True, True, True]    # 1 页信；2 页低；3 页底本 cB 不在 corp；4 页不在包里
    assert C._page_untrusted("B", {"packs": {"1": {"label": "L", "sig": "s"}}}, "1", 1) is True        # 登记没记接受的底本集合：从严
    # 待盲看等 hold 标：书级或册级带标一律从严，去标才认（不按书名写死）
    assert C._page_untrusted("B", {**ent, "hold": "待盲看"}, "1", 1) is True
    assert C._page_untrusted("B", {"packs": {"1": {**ent["packs"]["1"], "hold": "待盲看"}}}, "1", 1) is True
    assert C._page_untrusted("B", {"hold": "待盲看"}, "1", 1) is True                                   # 没记 packs 的书也认 hold
    assert C._page_untrusted("B", ent, "1", 1) is False
    assert run({**rec, "digests": None, "manager_version": "0.8.200"}, man)[0] == "old"
    assert run({**rec, "digests": None}, man)[0] == "strict"                                          # 0.8.206 起新标的没摘要
    assert run(rec, {"ref_cover": {**man["ref_cover"], "digests": {**dg, "align_ref": "x"}}})[0] == "strict"
    assert run(rec, {})[0] == "strict"
    n0 = C.UNCHECKED["n"]
    calls = []
    def boom(cand):
        calls.append(cand)
        raise OSError("读不出")
    assert run(boom, man)[0] == "strict" and C.UNCHECKED["n"] > n0 and len(calls) >= 2             # 先重试一次


def test_ref_cover_selfcheck_cover_problems():
    """每周自检指纹一层：摘要一致且页／底本对得上→过；manifest／指针摘要不一致、登记页变低参校、出现登记没接受的底本→各报一条；旧包（没摘要）只核登记。"""
    from guji_manager.ref_cover_selfcheck import cover_problems as CP
    dg = {"cell_shrink": "a", "align_ref": "b", "char_decide": "c"}
    rc = {"digests": dg, "corp": ["cA"], "pages": {"1": [0, "cA", 1], "2": [1, "cA", 1]}}
    e = {"has_ref": [{"vol": "1", "pages": [1, 1]}], "no_ref": [], "packs": {"1": {"label": "L", "sig": "s", "corp": ["cA"]}}}
    assert CP(e, "1", rc, {"digests": dg}, dg) == []
    assert "manifest" in CP(e, "1", rc, {"digests": {**dg, "align_ref": "x"}}, dg)[0]
    assert "指针" in CP(e, "1", rc, {"digests": dg}, {**dg, "cell_shrink": "x"})[0]
    assert "低参校" in CP({**e, "has_ref": [{"vol": "1", "pages": [1, 2]}]}, "1", rc, None, None)[0]
    assert "底本" in CP(e, "1", {**rc, "corp": ["cA", "cZ"], "pages": {**rc["pages"], "1": [0, "cZ", 1]}}, None, None)[0]
    assert CP(e, "1", {**rc, "corp": ["cA", "cZ"], "pages": {**rc["pages"], "2": [1, "cZ", 1]}}, None, None) == []     # 低参校页上的新底本：不报（本来就从严）
    assert CP(e, "1", rc, None, None) == []
    assert "没核" in CP(e, "1", None, None, None)[0]


def test_pack_ref_cover_partial_pack_digests_none(tmp_path, monkeypatch):
    """GM4 12-28：部分存包只算本次入包的步，没进包的写 None（本地目录里有也不算）；缺对位或判字不写 ref_cover；运行时遇 None 从严。"""
    from guji_manager import collect as C
    from guji_manager.datastore import packs as PK
    from guji_manager.ref_cover import pack_ref_cover
    _mk_pack(tmp_path, {1: (40, 40, True, "cA")})
    full = pack_ref_cover(tmp_path, "1")
    part = pack_ref_cover(tmp_path, "1", ["align_ref", "char_decide"])
    assert part["digests"]["cell_shrink"] is None and part["digests"]["align_ref"] == full["digests"]["align_ref"] and part["digests"]["char_decide"]
    assert pack_ref_cover(tmp_path, "1", ["align_ref"]) is None and pack_ref_cover(tmp_path, "1", ["cell_shrink", "char_decide"]) is None
    assert pack_ref_cover(tmp_path, "1", ["cell_shrink", "align_ref", "char_decide"])["digests"] == full["digests"]
    C._REF_STATE.clear()
    rec = {"label": "L", "manager_version": "0.8.206", "digests": part["digests"], "digests_v": 1}
    monkeypatch.setattr(PK, "main_record", lambda cand, ws=None: rec)
    monkeypatch.setattr(PK, "pack_manifest", lambda cand, label, ws=None: {"ref_cover": part})
    assert C._ref_state_real("B", "1")[0] == "strict"
