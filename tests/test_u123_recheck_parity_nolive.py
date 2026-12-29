"""U1（recheck 与 pending_reason 拆分 + recheck_origin + 回填）、U2 方案 B（复审 AI 放行名单 + 双闸 + pending-parity 三列）、U3（NO_LIVE_CELL 检测与安全撤下）单元测试。"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

import pytest

from guji_manager import ai_hold
from guji_manager import cli_parity as parity
from guji_manager import jiazhu_batch_list as jbl
from guji_manager.review import backfill_recheck_origin as bf
from guji_manager.review import pending_items as P
from guji_manager.review import settle_sync as S


def _store(tmp_path: Path, tid: str = "tbk0000000", vol: str = "004") -> P.ItemStore:
    (tmp_path / "feedback" / "lists" / "pending" / tid).mkdir(parents=True, exist_ok=True)
    return P.ItemStore.open(tmp_path, tid, vol)


class _Conn:
    def __init__(self, rows, retracts=()):
        self.rows = rows
        self.retracts = list(retracts)
        self._cur = rows

    def execute(self, sql, params):
        self._cur = self.retracts if "retract" in sql else self.rows
        return self

    def fetchall(self):
        return self._cur


# ==================== U1 ====================


def test_u1_recheck_preserves_pending_reason_and_sets_origin(tmp_path):
    P.set_answer_source(lambda data, tid, ch, us: {})
    st = _store(tmp_path)
    orig = st.add("1:1:1", {"pending_reason": "ref_ocr_diff"}, by="pipe", src="pipeline", u=10)
    assert orig["doc"]["pending_reason"] == "ref_ocr_diff"

    # 重开并误传 pending_reason="recheck"：原 pending_reason 不被覆写，recheck_origin 从 reopen_reason 推断
    reopened = st.add(
        "1:1:1",
        {"recheck": True, "pending_reason": "recheck", "recheck_intent": "ask_again", "reopen_reason": "12-10 盲读撤回重审"},
        by="human",
        src="human:test",
        u=10,
    )
    assert reopened["doc"]["pending_reason"] == "ref_ocr_diff"
    assert reopened["doc"]["recheck"] is True
    assert reopened["doc"]["recheck_origin"] == "blind_retracted"

    # 直接 put 传 pending_reason="recheck" 同样保留上一版原因
    edited = st.put(
        reopened,
        op="edit",
        by="script",
        doc={**reopened["doc"], "pending_reason": "recheck", "recheck_origin": "legacy_custom_origin_01"},
    )
    assert edited["doc"]["pending_reason"] == "ref_ocr_diff"
    assert edited["doc"]["recheck_origin"] == "legacy_custom_origin_01"  # 合法自定义旧词条可追溯、不崩溃


def test_u1_infer_recheck_origin_taxonomy_and_spoof_guard(tmp_path):
    assert set(P.RECHECK_ORIGIN_TAXONOMY) == {
        "blind_retracted",
        "human_unsure",
        "replace_align_veto",
        "group_flow_abstain",
        "ai_low_conf",
        "evidence_missing",
        "special_ask",
        "image_changed",
        "u_migrate_voided",
        "owner_conflict",
        "legacy_bad_human_tag",
        "anon_vote_conflict",
        "codepoint_norm",
        "first_blank",
    }
    assert P.infer_recheck_origin({"recheck": True, "reopen_reason": "cl-1208 人点存疑"}) == "human_unsure"
    assert P.infer_recheck_origin({"recheck": True, "note": "replace_align 否决"}) == "replace_align_veto"
    assert P.infer_recheck_origin({"recheck": True, "note": "group_flow_abstain 异议"}) == "group_flow_abstain"
    assert P.infer_recheck_origin({"recheck": True, "note": "AI 低把握"}) == "ai_low_conf"
    assert P.infer_recheck_origin({"recheck": True, "note": "补依据"}) == "evidence_missing"
    assert P.infer_recheck_origin({"recheck": True, "note": "剌/刺 专项"}) == "special_ask"
    assert P.infer_recheck_origin({"recheck": True}, prev_doc={"pending_reason": "hard_pair"}) == "hard_pair"

    # 伪造的 reopen_cause 被剥离，不会写进 recheck_origin
    P.set_answer_source(lambda data, tid, ch, us: {})
    st = _store(tmp_path)
    r = st.add("2:1:1", {"recheck": True, "reopen_cause": "image_changed"}, by="t", src="human:t", u=1)
    assert "reopen_cause" not in r["doc"]
    assert "recheck_origin" not in r["doc"]

    # 内部 _cause=image_changed 合法写入并同步为 recheck_origin
    r2 = st.add("2:1:2", {"recheck": True}, by="t", src="pipeline", u=2, _cause="image_changed")
    assert r2["doc"]["reopen_cause"] == "image_changed"
    assert r2["doc"]["recheck_origin"] == "image_changed"


def test_u1_cli_pending_add_recheck_keeps_reason_and_validates_origin(tmp_path):
    from guji_manager.commands import run

    P.set_answer_source(lambda data, tid, ch, us: {})
    base = ["--data", str(tmp_path), "--text-id", "tbk0000000", "--chapter", "004", "--by", "s"]
    run(["pending", "add", "vol04", "1:1:1", "--reason", "hard_pair", *base])
    run([
        "pending", "add", "vol04", "1:1:1",
        "--recheck", "--recheck-intent", "ask_again",
        "--recheck-origin", "human_unsure",
        "--note", "复看", *base,
    ])
    st = P.ItemStore.open(tmp_path, "tbk0000000", "004")
    item = st.find("1:1:1")[0]
    assert item["doc"]["recheck"] is True
    assert item["doc"]["pending_reason"] == "hard_pair"
    assert item["doc"]["recheck_origin"] == "human_unsure"

    with pytest.raises(SystemExit, match="recheck-origin"):
        run([
            "pending", "add", "vol04", "1:1:2",
            "--recheck", "--recheck-intent", "ask_again",
            "--recheck-origin", "BAD TOKEN!", *base,
        ])


def test_u1_backfill_recheck_origin_dry_run_and_apply(tmp_path):
    p = tmp_path / "feedback" / "lists" / "pending" / "tbk0000000" / "004.items.jsonl"
    p.parent.mkdir(parents=True)
    rows = [
        {"id": "pi_1", "ver": 1, "cell": "1:1:1", "u": 1, "state": "open", "op": "open", "by": "p", "at": "2026-12-01T00:00:00Z", "src": "pipeline", "doc": {"pending_reason": "ref_ocr_diff"}},
        {"id": "pi_1", "ver": 2, "cell": "1:1:1", "u": 1, "state": "open", "op": "add", "by": "s", "at": "2026-12-10T00:00:00Z", "src": "script:x", "doc": {"recheck": True, "pending_reason": "recheck", "reopen_reason": "盲读撤回"}},
        {"id": "pi_2", "ver": 1, "cell": "1:1:2", "u": 2, "state": "open", "op": "open", "by": "s", "at": "2026-12-10T00:00:00Z", "src": "script:x", "doc": {"recheck": True, "pending_reason": "recheck"}},
    ]
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    dry = bf.backfill(tmp_path, apply=False)
    assert dry["scanned"] == 2 and dry["planned"] == 1 and dry["applied"] == 0
    assert dry["origin_counts"] == {"blind_retracted": 1, "unresolved": 1}
    assert len(p.read_text(encoding="utf-8").splitlines()) == 3  # 干跑未改盘

    app = bf.backfill(tmp_path, apply=True)
    assert app["applied"] == 1
    st = P.ItemStore(p)
    assert st.items["pi_1"]["doc"]["pending_reason"] == "ref_ocr_diff"
    assert st.items["pi_1"]["doc"]["recheck_origin"] == "blind_retracted"
    assert st.items["pi_1"]["ver"] == 3
    assert st.items["pi_2"]["doc"]["pending_reason"] == "recheck"  # 无历史可恢复，不瞎猜、不崩溃

    # 幂等
    again = bf.backfill(tmp_path, apply=True)
    assert again["planned"] == 0 and again["applied"] == 0


# ==================== U2 Option B ====================


def test_u2b_default_truth_source_files_exist_and_are_conservative():
    assert jbl.RECHECK_BATCH_LIST_FILE.name == "复审AI放行批.txt"
    assert jbl.RECHECK_ORIGIN_LIST_FILE.name == "复审AI放行原因.txt"
    assert jbl.RECHECK_BATCH_LIST_FILE.is_file()
    assert jbl.RECHECK_ORIGIN_LIST_FILE.is_file()
    # 批名单是人点名放行的清单（12-29 起已有生效行，按批登记）；这里只核每行是合法批名，不再要求为空
    for ln in jbl.RECHECK_BATCH_LIST_FILE.read_text(encoding="utf-8").splitlines():
        if ln.strip() and not ln.strip().startswith("#"):
            assert " " not in ln.strip(), ln
    # 原因名单默认保守为空：无任何未注释生效行（4 类先默认关，用户未答前）
    assert not any(
        ln.strip() and not ln.strip().startswith("#")
        for ln in jbl.RECHECK_ORIGIN_LIST_FILE.read_text(encoding="utf-8").splitlines()
    )


def test_u2b_allowlist_loaders_shard_and_token_validation(monkeypatch, tmp_path):
    bf_file = tmp_path / "batches.txt"
    bf_file.write_text("# 注释\nR-qtw-r13-compress-1228\n  \n", encoding="utf-8")
    of_file = tmp_path / "origins.txt"
    of_file.write_text("# 注释\nblind_retracted\nINVALID TOKEN\nspecial_ask\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_RB", bf_file)
    monkeypatch.setattr(ai_hold, "_RO", of_file)

    assert ai_hold.recheck_batch_listed("R-qtw-r13-compress-1228")
    assert ai_hold.recheck_batch_listed("R-qtw-r13-compress-1228~2")
    assert not ai_hold.recheck_batch_listed("R-qtw-r13-compress-1228-extra")
    assert not ai_hold.recheck_batch_listed("")
    assert not ai_hold.recheck_batch_listed(None)

    assert ai_hold.recheck_origin_allowed("blind_retracted")
    assert ai_hold.recheck_origin_allowed("special_ask")
    assert not ai_hold.recheck_origin_allowed("INVALID TOKEN")
    assert not ai_hold.recheck_origin_allowed("human_unsure")
    assert not ai_hold.recheck_origin_allowed("")

    # 文件不存在 → 安全关闭（False）
    monkeypatch.setattr(ai_hold, "_RB", tmp_path / "missing_b.txt")
    monkeypatch.setattr(ai_hold, "_RO", tmp_path / "missing_o.txt")
    assert not ai_hold.recheck_batch_listed("R-qtw-r13-compress-1228")
    assert not ai_hold.recheck_origin_allowed("blind_retracted")


def test_u2b_settle_plan_option_b_and_human_not_masked(monkeypatch, tmp_path):
    bf_file = tmp_path / "b.txt"
    bf_file.write_text("R-ok-batch\n", encoding="utf-8")
    of_file = tmp_path / "o.txt"
    of_file.write_text("evidence_missing\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_RB", bf_file)
    monkeypatch.setattr(ai_hold, "_RO", of_file)

    def _item(iid, u, cell, origin=None):
        doc = {"recheck": True}
        if origin:
            doc["recheck_origin"] = origin
        return {"id": iid, "u": u, "cell": cell, "state": "open", "at": "2026-12-20T00:00:00Z", "_vol": "046", "src": "pipeline", "doc": doc}

    def _ai(eid, u, cell, ts, batch):
        return {"id": eid, "u": u, "key": f"46:{cell}", "ts": ts, "lv": "ai", "v": "confirm", "shape": "甲", "batch": batch}

    # 1) 未在名单 -> 保持开着
    st = {}
    assert S.plan([_item("a", 1, "1:1:1", "blind_retracted")], [_ai("e1", 1, "1:1:1", "2026-12-25T00:00:00Z", "R-other")], stats=st) == []
    assert st["recheck_ai_held"] == 1

    # 2) 批名命中（含 ~shard 后缀）且 ts > since -> 放行
    out_b = S.plan([_item("b", 2, "1:1:2", "blind_retracted")], [_ai("e2", 2, "1:1:2", "2026-12-25T00:00:00Z", "R-ok-batch~3")])
    assert [x["event"]["id"] for x in out_b] == ["e2"]

    # 3) recheck_origin 命中且 ts > since -> 放行
    out_o = S.plan([_item("c", 3, "1:1:3", "evidence_missing")], [_ai("e3", 3, "1:1:3", "2026-12-25T00:00:00Z", "R-other")])
    assert [x["event"]["id"] for x in out_o] == ["e3"]

    # 4) 批名命中但 ts <= recheck_since -> 仍拦截
    st4 = {}
    assert S.plan([_item("d", 4, "1:1:4", "evidence_missing")], [_ai("e4", 4, "1:1:4", "2026-12-20T00:00:00Z", "R-ok-batch")], stats=st4) == []
    assert st4["recheck_kept"] == 1

    # 5) 较晚但未放行的 AI 事件不得遮蔽同格较早的人裁（仍晚于 since）
    ev_h = {"id": "eh", "u": 5, "key": "46:1:1:5", "ts": "2026-12-24T00:00:00Z", "lv": "human", "v": "confirm", "shape": "甲", "batch": "H-1"}
    ev_ai_late = _ai("ea", 5, "1:1:5", "2026-12-26T00:00:00Z", "R-unlisted")
    out_h = S.plan([_item("e", 5, "1:1:5", "blind_retracted")], [ev_h, ev_ai_late])
    assert [x["event"]["id"] for x in out_h] == ["eh"]


def test_u2b_ab_subcell_dual_gate(monkeypatch, tmp_path):
    """a/b 夹注半格在复审 AI 放行批里，但不在夹注放行批里（且夹注暂停=on）→ load_events 必须仍拦截！"""
    pause = tmp_path / "pause.txt"
    pause.write_text("on\n", encoding="utf-8")
    jz_allow = tmp_path / "jz_allow.txt"
    jz_allow.write_text("", encoding="utf-8")
    rc_allow = tmp_path / "rc_allow.txt"
    rc_allow.write_text("R-dual-test\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_J", pause)
    monkeypatch.setattr(ai_hold, "_JB", jz_allow)
    monkeypatch.setattr(ai_hold, "_RB", rc_allow)

    rows = [
        ("ai_ab", 1, "2026-12-25T00:00:00Z", "confirm", "model", "R-dual-test~1", "ai", "46:1:1:4a", "cell", "confirm", None, "ai"),
        ("ai_plain", 2, "2026-12-25T00:00:00Z", "confirm", "model", "R-dual-test~1", "ai", "46:1:1:5", "cell", "confirm", None, "ai"),
    ]
    assert {e["id"] for e in S.load_events(_Conn(rows), "ws", [1, 2])} == {"ai_plain"}

    # 把批次同时加入夹注放行批（且通过 jiazhu_batch_cell_ok）才双闸皆过
    jz_allow.write_text("R-dual-test\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "jiazhu_batch_cell_ok", lambda ch, p, batch=None: (True, "ok"))
    monkeypatch.setattr(ai_hold, "is_reviewed", lambda ws, b: False)
    assert {e["id"] for e in S.load_events(_Conn(rows), "ws", [1, 2])} == {"ai_ab", "ai_plain"}


def test_u2b_cli_parity_three_column_breakdown(monkeypatch, tmp_path, capsys):
    pause = tmp_path / "pause.txt"
    pause.write_text("on\n", encoding="utf-8")
    jz_allow = tmp_path / "jz.txt"
    jz_allow.write_text("", encoding="utf-8")
    rc_allow = tmp_path / "rc.txt"
    rc_allow.write_text("R-rc-ok\n", encoding="utf-8")
    rc_orig = tmp_path / "rc_orig.txt"
    rc_orig.write_text("", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_J", pause)
    monkeypatch.setattr(ai_hold, "_JB", jz_allow)
    monkeypatch.setattr(ai_hold, "_RB", rc_allow)
    monkeypatch.setattr(ai_hold, "_RO", rc_orig)

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE pending_live (ws TEXT, book TEXT, vol TEXT, cell TEXT, u INT, state TEXT, recheck INT, recheck_since TEXT, at TEXT, raw TEXT)")
    conn.execute("CREATE TABLE text_decision (ws TEXT, u INT, cell_key TEXT, unit TEXT, confirmed INT, level TEXT, ts TEXT, batch TEXT)")
    conn.executemany(
        "INSERT INTO pending_live VALUES (?,?,?,?,?,?,?,?,?,?)",
        [
            # 1: recheck=1 + AI unlisted -> ai_decided_hidden_by_recheck
            ("ws1", "tbk0000001", "01", "1:1:1", 1, "open", 1, "2026-12-20T00:00:00Z", "2026-12-20T00:00:00Z", json.dumps({"doc": {"recheck": True, "recheck_origin": "blind_retracted"}})),
            # 2: non-recheck a/b + AI paused -> ai_decided_hidden_by_jiazhu_hold
            ("ws1", "tbk0000001", "01", "1:1:2a", 2, "open", 0, None, "2026-12-20T00:00:00Z", json.dumps({"doc": {}})),
            # 3: recheck=1 a/b + AI in R-rc-ok but NOT in jz -> ai_decided_hidden_by_jiazhu_hold
            ("ws1", "tbk0000001", "01", "1:1:3b", 3, "open", 1, "2026-12-20T00:00:00Z", "2026-12-20T00:00:00Z", json.dumps({"doc": {"recheck": True}})),
            # 4: plain open without decision
            ("ws1", "tbk0000001", "01", "1:1:4", 4, "open", 0, None, "2026-12-20T00:00:00Z", json.dumps({"doc": {}})),
            # 5: recheck=1 + AI + human -> human already settled, not counted in AI hidden
            ("ws1", "tbk0000001", "01", "1:1:5", 5, "open", 1, "2026-12-20T00:00:00Z", "2026-12-20T00:00:00Z", json.dumps({"doc": {"recheck": True}})),
        ],
    )
    conn.executemany(
        "INSERT INTO text_decision VALUES (?,?,?,?,?,?,?,?)",
        [
            ("ws1", 1, "1:1:1:1", "cell", 1, "ai", "2026-12-25T00:00:00Z", "R-unlisted"),
            ("ws1", 2, "1:1:1:2a", "cell", 1, "ai", "2026-12-25T00:00:00Z", "R-unlisted"),
            ("ws1", 3, "1:1:1:3b", "cell", 1, "ai", "2026-12-25T00:00:00Z", "R-rc-ok"),
            ("ws1", 5, "1:1:1:5", "cell", 1, "ai", "2026-12-25T00:00:00Z", "R-unlisted"),
            ("ws1", 5, "1:1:1:5", "cell", 1, "human", "2026-12-25T01:00:00Z", "H-1"),
        ],
    )
    bm = parity.db_parity_breakdown(conn, ["tbk0000001"])
    assert bm == {
        ("tbk0000001", "1"): {
            "open_total": 5,
            "ai_decided_hidden_by_recheck": 1,
            "ai_decided_hidden_by_jiazhu_hold": 2,
        }
    }

    monkeypatch.setattr("guji_manager.datastore.connect.connect", lambda: conn)
    monkeypatch.setattr("guji_manager.dbconfig.apply_env", lambda: None)
    monkeypatch.setattr(parity, "site_counts", lambda site, books, skipped=None: {("tbk0000001", "1"): 2})
    rc = parity.cmd_pending_parity(argparse.Namespace(site="https://x", books="tbk0000001", json=True))
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["db_open"] == 5
    assert payload["open_total"] == 5
    assert payload["ai_decided_hidden_by_recheck"] == 1
    assert payload["ai_decided_hidden_by_jiazhu_hold"] == 2
    assert payload["breakdown"][0]["open_total"] == 5


# ==================== U3 ====================


def _write_char_json(bt_root: Path, tid: str, vol: str, cells: list[str], pack_sha: str | None = None) -> Path:
    f = bt_root / "Book" / tid[-3] / tid[-2] / tid[-1] / tid / "default" / f"{vol}.char.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    doc = {"pages": [{"columns": [{"cells": [{"a": c, "c": "甲"} for c in cells]}]}]}
    if pack_sha:
        doc["pack_sha256"] = pack_sha
    f.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return f


def test_u3_no_live_cell_report_withdraw_and_missing_vol_guard(monkeypatch, tmp_path):
    monkeypatch.setattr(S, "_pack_gate_why", lambda *a, **k: None)
    tid = "tbk0000000"
    bt = tmp_path / "bt"
    ws = tmp_path / "ws"
    _write_char_json(bt, tid, "004", ["1:1:1", "1:1:2"], pack_sha="sha_pack_123")

    st = _store(ws, tid, "004")
    a = st.add("1:1:1", {"pending_reason": "hard_pair"}, by="t", src="pipeline", u=1)
    dead = st.add("1:1:9", {"pending_reason": "hard_pair"}, by="t", src="pipeline", u=9)
    split_ph = st.add("1:2:1", {"pending_reason": "seg_defect", "pending_split": True}, by="t", src="pipeline", u=10)
    st.save()

    # 1) Dry-run report (--report-no-live-cell)：只报不撤
    rep = S.sync_workspace(_Conn([]), "ws", ws, apply=False, report_no_live_cell=True, book_text_root=bt)
    assert rep["no_live_cell"]["found"] == 1
    assert rep["no_live_cell"]["withdrawn"] == 0
    assert [x["id"] for x in rep["no_live_cell"]["reports"][0]["no_live_cell"]] == [dead["id"]]
    assert P.ItemStore.open(ws, tid, "004").items[dead["id"]]["state"] == "open"
    assert P.ItemStore.open(ws, tid, "004").items[split_ph["id"]]["state"] == "open"

    # 2) Withdraw (--withdraw-no-live-cell)：撤下死格，保留活格与 pending_split 占位，写入 audit 字段
    wd = S.sync_workspace(_Conn([]), "ws", ws, apply=False, withdraw_no_live_cell=True, book_text_root=bt)
    assert wd["no_live_cell"]["found"] == 1
    assert wd["no_live_cell"]["withdrawn"] == 1
    s2 = P.ItemStore.open(ws, tid, "004")
    assert s2.items[dead["id"]]["state"] == "withdrawn"
    assert s2.items[dead["id"]]["withdraw_reason"] == "no_live_cell"
    assert s2.items[dead["id"]]["pack_sha"] == "sha_pack_123"
    assert s2.items[a["id"]]["state"] == "open"
    assert s2.items[split_ph["id"]]["state"] == "open"

    # 3) Missing / empty vol 安全守卫：绝不撤卡
    ws_miss = tmp_path / "ws_miss"
    st_m = _store(ws_miss, tid, "099")
    m_item = st_m.add("1:1:1", {"pending_reason": "hard_pair"}, by="t", src="pipeline", u=1)
    st_m.save()
    miss_rep = S.sync_workspace(_Conn([]), "ws", ws_miss, apply=False, withdraw_no_live_cell=True, book_text_root=bt)
    assert miss_rep["no_live_cell"]["skipped_vols"] == ["099"]
    assert miss_rep["no_live_cell"]["withdrawn"] == 0
    assert P.ItemStore.open(ws_miss, tid, "099").items[m_item["id"]]["state"] == "open"

    # 空 cells 集合同样跳过
    _write_char_json(bt, tid, "098", [])
    live, sha = S.load_live_cell_index(bt, tid, "098")
    assert live is None and sha is None


def test_u3_stale_cell_addr_not_withdrawn_real_qtw_case(monkeypatch, tmp_path):
    """U13 实测护栏：QTW 067:158:1:13 (u=31109) 仍在 live book-text 158:1:13a (六)，
    必须归类为 stale_cell_addr（附 live_cell/live_u），绝不计入 no_live_cell 误撤！"""
    monkeypatch.setattr(S, "_pack_gate_why", lambda *a, **k: None)
    tid = "tbk0000067"
    bt = tmp_path / "bt"
    ws = tmp_path / "ws"
    f = bt / "Book" / tid[-3] / tid[-2] / tid[-1] / tid / "default" / "067.char.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "pack_sha256": "sha_qtw_067",
        "pages": [{
            "columns": [{
                "cells": [
                    {"a": "158:1:13a", "c": "六", "u": 31109},
                    {"a": "158:1:14", "c": "甲", "u": 31110},
                ]
            }]
        }],
    }
    f.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    st = _store(ws, tid, "067")
    stale_item = st.add("158:1:13", {"pending_reason": "hard_pair"}, by="t", src="pipeline", u=31109)
    relocated = st.add("158:9:9", {"pending_reason": "hard_pair"}, by="t", src="pipeline", u=31110)
    truly_dead = st.add("158:9:99", {"pending_reason": "hard_pair"}, by="t", src="pipeline", u=99999)
    st.save()

    rep = S.sync_workspace(_Conn([]), "qtw", ws, apply=False, withdraw_no_live_cell=True, book_text_root=bt)
    nlc = rep["no_live_cell"]
    assert nlc["found"] == 1
    assert nlc["withdrawn"] == 1
    stale_by_id = {x["id"]: x for x in nlc["stale_cell_addr"]}
    assert set(stale_by_id) == {stale_item["id"], relocated["id"]}

    assert stale_by_id[stale_item["id"]]["live_cell"] == "158:1:13a"
    assert stale_by_id[stale_item["id"]]["live_u"] == 31109
    assert stale_by_id[stale_item["id"]]["match_kind"] == "u+suffix"

    assert stale_by_id[relocated["id"]]["live_cell"] == "158:1:14"
    assert stale_by_id[relocated["id"]]["live_u"] == 31110
    assert stale_by_id[relocated["id"]]["match_kind"] == "u"

    # 仅按后缀匹配（无 u 的旧卡）也归为 stale_cell_addr，不误撤
    det_suffix = S.detect_no_live_cells(
        [{"id": "pi_suf", "cell": "158:1:13", "u": None, "state": "open", "doc": {}}],
        {"158:1:13a", "158:1:14"},
        vol="067",
        pack_sha="sha_qtw_067",
        live_u_to_cell={31109: "158:1:13a", 31110: "158:1:14"},
        live_cell_to_u={"158:1:13a": 31109, "158:1:14": 31110},
    )
    assert det_suffix["no_live_cell"] == []
    assert det_suffix["stale_cell_addr"][0]["live_cell"] == "158:1:13a"
    assert det_suffix["stale_cell_addr"][0]["live_u"] == 31109
    assert det_suffix["stale_cell_addr"][0]["match_kind"] == "suffix"

    s_after = P.ItemStore.open(ws, tid, "067")
    assert s_after.items[stale_item["id"]]["state"] == "open"
    assert s_after.items[relocated["id"]]["state"] == "open"
    assert s_after.items[truly_dead["id"]]["state"] == "withdrawn"
    assert s_after.items[truly_dead["id"]]["withdraw_reason"] == "no_live_cell"
    assert s_after.items[truly_dead["id"]]["pack_sha"] == "sha_qtw_067"



def test_u1_preserve_pending_reason_forbids_recheck_without_prev_doc():
    from guji_manager.review.pending_items import preserve_pending_reason

    got = preserve_pending_reason({"pending_reason": "recheck", "note": "人工拿不准"}, prev_doc=None)
    assert got["pending_reason"] == "unknown"
    assert got["recheck"] is True
    assert got["recheck_origin"] == "human_unsure"

    got2 = preserve_pending_reason(
        {"pending_reason": "recheck", "recheck": True},
        prev_doc={"pending_reason": "hard_pair"},
    )
    assert got2["pending_reason"] == "hard_pair"
    assert got2["recheck"] is True

    # Non-recheck untouched
    got3 = preserve_pending_reason({"pending_reason": "ref_gap"}, prev_doc=None)
    assert got3 == {"pending_reason": "ref_gap"}


def test_u1_itemstore_put_scrubs_recheck_reason_even_without_flag(tmp_path):
    from guji_manager.review.pending_items import ItemStore

    st = ItemStore(tmp_path / "001.items.jsonl", text_id="t1", chapter="001")
    rec = st.put(
        None,
        op="open",
        by="tester",
        id="pi_rc_only",
        cell="1:1:1",
        state="open",
        doc={"pending_reason": "recheck", "note": "人工拿不准"},
    )
    assert rec["doc"]["pending_reason"] == "unknown"
    assert rec["doc"]["recheck"] is True
    assert rec["doc"]["recheck_origin"] == "human_unsure"





def test_u1_cli_pending_rejects_reason_recheck(tmp_path):
    from guji_manager.commands import run

    P.set_answer_source(lambda data, tid, ch, us: {})
    base = ["--data", str(tmp_path), "--text-id", "tbk0000000", "--chapter", "004", "--by", "s"]
    with pytest.raises(SystemExit, match="已废弃"):
        run(["pending", "add", "vol04", "1:1:1", "--reason", "recheck", *base])


def test_u1_sheet_audit_flags_recheck_as_reason():
    from guji_manager.review.sheet_audit import audit_sheet

    doc = {"cells": [
        {"cell": "1:1:1", "pending_reason": "recheck", "recheck": True, "note": "旧单"},
        {"cell": "1:1:2", "pending_reason": "hard_pair", "recheck": True, "recheck_origin": "special_ask", "note": "新单"},
    ]}
    codes = [(f.code, f.cell) for f in audit_sheet(doc)]
    assert ("recheck_as_reason", "1:1:1") in codes
    assert ("recheck_as_reason", "1:1:2") not in codes
