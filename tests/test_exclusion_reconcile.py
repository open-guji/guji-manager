# -*- coding: utf-8 -*-
"""排除名单与人裁对账（ops/exclusion_reconcile）：同格最新人裁为准，按 u 匹配（GM4 12-21，史記 04:10:2:18a 等三格）。"""
from __future__ import annotations

import json

from guji_manager.ops import exclusion_reconcile as X


def D(id_, kind, value="", ts="2026-12-01T00:00:00Z", level="human", by="sheldon", u=1853, book="04",
      key="04:10:2:18a", actor="user", **kw):
    return {"id": id_, "book": book, "u": u, "cell_key": key, "kind": kind, "value": value, "level": level,
            "confirmed": 1, "submitted_by": by, "batch": kw.get("batch", "b"), "ts": ts,
            "extra": {"_ev": {"actor": actor, "target": {"key": key}}}}


def R(src="fig1", iid="04:10:2:18a", reason="figure", origin="human"):
    return {"instance_id": iid, "origin": origin, "reason": reason, "source_event": src, "date": "2026-11-16"}


def test_later_human_char_retires_by_u():
    rows = [R()]
    decs = [D("fig1", "figure", ts="2026-11-16T04:00:00Z"), D("c1", "confirm", "垣", ts="2026-12-21T21:00:00Z", by="SJ")]
    pl = X.plan(rows, decs)
    assert [p["winner"]["id"] for p in pl["retire"]] == ["c1"] and pl["retire"][0]["by"] == "u"


def test_later_figure_beats_earlier_char_keeps_exclusion():
    """figure → 字 → 再 figure：最新是 figure，名单行留着（较新的图片格压过较早的字裁）。"""
    rows = [R()]
    decs = [D("fig1", "figure", ts="2026-11-16T04:00:00Z"), D("c1", "confirm", "垣", ts="2026-12-01T00:00:00Z"),
            D("fig2", "figure", ts="2026-12-02T00:00:00Z")]
    pl = X.plan(rows, decs)
    assert not pl["retire"] and [p["winner"]["id"] for p in pl["keep"]] == ["fig2"]


def test_older_char_does_not_retire():
    decs = [D("c0", "confirm", "垣", ts="2026-11-01T00:00:00Z"), D("fig1", "figure", ts="2026-11-16T04:00:00Z")]
    assert not X.plan([R()], decs)["retire"]


def test_ai_and_machine_do_not_count():
    decs = [D("fig1", "figure", ts="2026-11-16T04:00:00Z"),
            D("ai", "confirm", "垣", ts="2026-12-01T00:00:00Z", level="ai", by="model", actor="model"),
            D("mis", "confirm", "垣", ts="2026-12-02T00:00:00Z", level="human", by="model", actor="model"),   # 误写 level=human 的模型行
            D("anon", "confirm", "垣", ts="2026-12-03T00:00:00Z", by="anon:SJ-ref2-1130")]
    pl = X.plan([R()], decs)
    assert not pl["retire"] and not pl["review"]


def test_owner_anon_and_confirmed_reader_count():
    decs = [D("fig1", "figure", ts="2026-11-16T04:00:00Z"),
            D("own", "confirm", "垣", ts="2026-12-03T00:00:00Z", by="anon:sheldon")]
    assert len(X.plan([R()], decs)["retire"]) == 1
    rd = D("rd", "confirm", "垣", ts="2026-12-03T00:00:00Z", level="reader", by="member1")
    assert len(X.plan([R()], [D("fig1", "figure", ts="2026-11-16T04:00:00Z"), rd])["retire"]) == 1
    rd["confirmed"] = 0
    assert not X.plan([R()], [D("fig1", "figure", ts="2026-11-16T04:00:00Z"), rd])["retire"]


def test_placeholder_shape_does_not_retire():
    decs = [D("fig1", "figure", ts="2026-11-16T04:00:00Z")] + [
        D(f"p{i}", "confirm", s, ts=f"2026-12-0{i + 1}T00:00:00Z") for i, s in enumerate(["□", "〓", "▣", "○"])]
    assert not X.plan([R()], decs)["retire"]


def test_u_identity_not_cell_key():
    """重切后格号换了主人：别册同号 u、同格号别的 u 的字裁都不能撤这一行。"""
    decs = [D("fig1", "figure", ts="2026-11-16T04:00:00Z"),
            D("other_u", "confirm", "垣", ts="2026-12-21T00:00:00Z", u=999, key="04:10:2:18a"),     # 同格号、别的 u
            D("other_book", "confirm", "垣", ts="2026-12-21T00:00:00Z", book="05", key="05:3:1:1")]  # 别册同 u
    assert not X.plan([R()], decs)["retire"]


def test_key_only_goes_to_review_unless_by_key():
    d_fig = D("fig1", "figure", ts="2026-11-16T04:00:00Z", u=None)
    d_chr = D("c1", "confirm", "垣", ts="2026-12-21T00:00:00Z", u=None)
    pl = X.plan([R()], [d_fig, d_chr])
    assert not pl["retire"] and len(pl["review"]) == 1
    assert len(X.plan([R()], [d_fig, d_chr], by_key=True)["retire"]) == 1


def test_non_human_or_unliftable_rows_ignored():
    decs = [D("fig1", "figure", ts="2026-11-16T04:00:00Z"), D("c1", "confirm", "垣", ts="2026-12-21T00:00:00Z")]
    pl = X.plan([R(origin="gate"), R(reason="crop_defect")], decs)
    assert not (pl["retire"] or pl["keep"] or pl["skipped"])


def test_missing_row_reported_only_with_add():
    decs = [D("fig9", "unrec", ts="2026-12-01T00:00:00Z", u=77, key="04:9:1:1")]
    assert not X.plan([], decs)["missing"]
    assert [p["winner"]["id"] for p in X.plan([], decs, add=True)["missing"]] == ["fig9"]


def test_apply_moves_row_to_retired_and_is_idempotent(tmp_path):
    ex = tmp_path / "crop_exclusions.jsonl"
    keep = {"instance_id": "04:1:1:1", "origin": "human", "reason": "figure", "source_event": "zzz"}
    ex.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in (R(), keep)), encoding="utf-8")
    decs = [D("fig1", "figure", ts="2026-11-16T04:00:00Z"), D("c1", "confirm", "垣", ts="2026-12-21T21:00:00Z")]
    pl = X.plan(X.read_rows(ex), decs)
    assert X.apply(pl, ex, today="2026-12-21") == {"retired": 1}
    assert [r["instance_id"] for r in X.read_rows(ex)] == ["04:1:1:1"]
    ret = X.read_rows(tmp_path / "crop_exclusions_retired.jsonl")
    assert ret[0]["retired_by"] == "reconcile:latest_human" and ret[0]["retired_event"] == "c1" and ret[0]["source_event"] == "fig1"
    assert not X.plan(X.read_rows(ex), decs)["retire"]          # 再跑一遍：名单里已没有那行


def test_sync_hint_is_dry_run_only(tmp_path, monkeypatch):
    from guji_manager import cli_db
    from guji_manager.ops import exclusion_reconcile as XR
    ex = tmp_path / "crop_exclusions.jsonl"
    ex.write_text(json.dumps(R()) + "\n", encoding="utf-8")
    before = ex.read_text(encoding="utf-8")
    monkeypatch.setattr("guji_manager._cv.exclusions_path", lambda: ex, raising=False)
    monkeypatch.setattr("guji_manager._cv.workspace_id", lambda d: "ws1", raising=False)
    monkeypatch.setattr(XR, "run", lambda ws, p, **k: {"plan": {"retire": [1, 2]}})
    msg = cli_db._exclusion_hint(tmp_path)
    assert "2 格" in msg and "guji decision exclusions ws1" in msg and ex.read_text(encoding="utf-8") == before
    monkeypatch.setattr(XR, "run", lambda ws, p, **k: {"plan": {"retire": []}})
    assert cli_db._exclusion_hint(tmp_path) == ""
    monkeypatch.setattr(XR, "run", lambda ws, p, **k: 1 / 0)
    assert cli_db._exclusion_hint(tmp_path) == ""


def test_source_not_in_table_falls_back_to_same_day_negative_decision():
    """来源事件是读者票转的 evt_H-web-…、不在决定表里：按格号＋同一天的不是字类决定认来源（全唐文 001:80:6:3）。"""
    rows = [R(src="evt_H-web-gone", iid="001:80:6:3")]
    rows[0]["date"] = "2026-11-18"
    reader = D("cr:1", "unrec", ts="2026-11-18T06:40:27Z", level="reader", by="anon:010088dcf43c462b", u=5669, book="001", key="001:80:6:3")
    reader["confirmed"] = 0
    old = D("c0", "confirm", "偁", ts="2026-11-28T04:40:56Z", by="旧人裁", u=5669, book="001", key="001:80:6:3")
    pl = X.plan(rows, [reader, old])
    assert [p["winner"]["id"] for p in pl["retire"]] == ["c0"] and pl["retire"][0]["src_fallback"] is True
    # 日期对不上（不是这一格当时的来源）：不猜
    rows[0]["date"] = "2026-11-19"
    assert not X.plan(rows, [reader, old])["retire"]
    # 没有更新的人裁：保留
    rows[0]["date"] = "2026-11-18"
    assert not X.plan(rows, [reader])["retire"]
