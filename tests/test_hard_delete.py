"""硬删人裁统一入口（CV0 12-25）：没有删单号和批准出处就拒删，删时记进作废记录，记录里不写会员号。"""
import pytest

from guji_manager import hard_delete as H
from guji_manager.decisions_client import DecisionsClient


def test_record_text_needs_ticket_and_approval():
    assert H.record_text("撤错落字", "GUJI-900", "用户卡 cmsg_x") == "撤错落字｜删单 GUJI-900｜批准 用户卡 cmsg_x"
    for t, a in ((None, "卡"), ("", "卡"), ("GUJI-900", None), ("GUJI-900", " "), ("ab", "卡卡卡")):
        with pytest.raises(H.HardDeleteRefused):
            H.record_text("原因原因", t, a)


def test_record_refuses_member_ids():
    for bad in ("member:abc123", "anon: 99", "会员号：12345"):
        with pytest.raises(H.HardDeleteRefused):
            H.record_text("原因原因", bad, "批准出处")
        with pytest.raises(H.HardDeleteRefused):
            H.record_text("原因原因", "GUJI-900", bad)


def _client(monkeypatch):
    c = DecisionsClient.__new__(DecisionsClient)
    sent = []
    monkeypatch.setattr(c, "_call", lambda method, path, **k: sent.append((path, k.get("body"))) or {"matched": 1, "deleted": 1})
    return c, sent


def test_void_real_delete_refused_without_ticket(monkeypatch):
    c, sent = _client(monkeypatch)
    with pytest.raises(H.HardDeleteRefused):
        c.void("ws1", ids=["e1"], dry_run=False, by="GM2", reason="撤错落字")
    with pytest.raises(H.HardDeleteRefused):
        c.void("ws1", ids=["e1"], dry_run=False, by="GM2", reason="撤错落字", ticket="GUJI-900")
    with pytest.raises(H.HardDeleteRefused):
        c.void("ws1", ids=["e1"], dry_run=False, reason="撤错落字", ticket="GUJI-900", approval="用户卡")
    assert sent == []                                   # 拒删时一个请求也没发


def test_void_dry_run_unchecked_and_real_delete_records(monkeypatch):
    c, sent = _client(monkeypatch)
    c.void("ws1", ids=["e1"], dry_run=True)
    assert sent[-1][1]["dry_run"] is True
    c.void("ws1", ids=["e1"], dry_run=False, by="GM2", reason="撤错落字", ticket="GUJI-900", approval="用户卡 cmsg_x")
    body = sent[-1][1]
    assert body["reason"] == "撤错落字｜删单 GUJI-900｜批准 用户卡 cmsg_x" and body["by"] == "GM2"


def test_ruling_void_apply_refused_without_ticket(monkeypatch):
    from guji_manager.datastore import ruling_void as RV
    with pytest.raises(SystemExit) as e:
        RV.main(["--ws", "ws1", "--u", "04:1", "--by", "GM2", "--reason", "撤错落字原因", "--apply"])
    assert "删单号" in str(e.value)


def test_every_real_void_call_passes_ticket_and_approval():
    """源码里所有 .void(…dry_run=False…) 调用都带 ticket= 和 approval=：新增硬删入口漏带会在这里红。"""
    import pathlib
    import re
    root = pathlib.Path(__file__).resolve().parent.parent / "guji_manager"
    bad = []
    for f in root.rglob("*.py"):
        if f.name in ("decisions_client.py",) or "_cv" in f.parts:
            continue
        s = f.read_text(encoding="utf-8")
        for m in re.finditer(r"\.void\((?:[^()]|\([^()]*\))*\)", s):
            call = m.group(0)
            if "dry_run=False" in call and not ("ticket=" in call and "approval=" in call):
                bad.append(f"{f.name}:{s[:m.start()].count(chr(10)) + 1}")
    assert not bad, bad


def test_pair_undo_ticket_has_no_voter_id():
    """整簇撤销删单号只放条目号，不放票行号（票行号里带投票人号）。"""
    from guji_manager import land_web as L
    from guji_manager.hard_delete import record_text
    ids = ["cr:i:988mhdsvsz:pi_abc123:ABCDEFGH~1798000000000"]
    tk = L.pair_undo_ticket(ids, {("1", 7): {"item": "pi_abc123"}})
    assert tk == "pair_undo:1:pi_abc123" and "ABCDEFGH" not in tk
    assert "ABCDEFGH" not in record_text("原因文字", tk, "批准出处文字")
    assert L.pair_undo_ticket(ids, {("1", 7): {"item": None, "anon": True}}).startswith("pair_undo:1:")


def test_gate_refuses_bare_ids_and_ballot_row_ids():
    """闸本身拒票行号（cr:…，里面带投票人号）和裸的长数字／长十六进制号；条目号、卡号、消息号不受影响。"""
    for bad in ("cr:i:pi_x:abcdef0123456789~2026-12-25", "revert:1:12345678901", "revert:1:0123456789abcdef0123"):
        with pytest.raises(H.HardDeleteRefused):
            H.record_text("原因原因", bad, "批准出处")
        with pytest.raises(H.HardDeleteRefused):
            H.record_text("原因原因", "GUJI-900", bad)
    H.record_text("原因原因", "pair_undo:3:pi_ab12cd", "用户卡 cmsg_01Nn4MTLbD2GEMPDfDbGczf1 GUJI-900")


def test_revert_void_args_never_carry_raw_ids():
    from guji_manager.land_web import revert_void_args
    ids = ["cr:i:pi_x:abcdef0123456789~2026-12-25", "evt_b"]
    t, a = revert_void_args([({"prov": "ai-batch-1"},)], ids)
    assert t.startswith("revert:2:h") and "cr:" not in t and "abcdef" not in t
    H.record_text("单格撤回", t, a)             # 自己拼的删单号、出处必须过闸


def test_hard_delete_gate_allows_event_ids_but_rejects_voter_ids():
    """事件号（evt_cf_／evt_rv_ + 20 位十六进制）是正常的删单号／出处，不能被「长十六进制号」规则误拒；匿名号、票行号、长数字仍拒。"""
    from guji_manager.hard_delete import HardDeleteRefused, record_text
    assert "evt_cf_4fea426412fa3e1960f2" in record_text("撤回落下现字的行", "revert:1:evt_cf_4fea426412fa3e1960f2", "单格撤回（出处 evt_rv_0123456789abcdef0123）")
    for bad in ("0123456789abcdef", "cr:i:w:pi_x:ABCDEFGH~1", "1798172912345", "x evt_cf_4fea426412fa3e1960f2 0123456789abcdef"):
        try:
            record_text("原因文字", bad, "批准出处文字")
            assert False, bad
        except HardDeleteRefused:
            pass


# 与 CV0 Worker 端（guji-workspace-data #337）共用的样例：两边以后同步改
SHARED_BAD = ["member:abc123", "anon: 99", "会员号：12345", "匿名号:x", "MEMBER:Q",
              "cr:i:988mhdsvsz:pi_abc123:ABCDEFGH~1798000000000", "票 CR:x", "投票 1798000000000",
              "号 010088dc0a1b2c3d4e5f", "ABCDEF0123456789ab"]
SHARED_GOOD = ["GUJI-900", "用户卡 cmsg_01LJQkRjHrVrqgzpNDYhZDwoVSJKRNBNHZT5iEBeKgBPNj", "pair_undo:1:pi_abc123",
               "pi_abc123", "pi_3f2a9c", "revert:3:e1", "整簇点选撤销规则（GM2 12-24）", "rev 3680714", "abcr:x",
               "12345678", "0abc1def2abc3de", "evt_cf_4fea426412fa3e1960f2", "evt_rv_0123456789abcdef0123"]


def test_shared_samples_with_worker():
    for s in SHARED_BAD:
        with pytest.raises(H.HardDeleteRefused):
            H.record_text("原因原因", s, "批准出处")
        with pytest.raises(H.HardDeleteRefused):
            H.record_text("原因原因", "GUJI-900", s)
        with pytest.raises(H.HardDeleteRefused):
            H.record_text(s + " 原因", "GUJI-900", "批准出处")
    for s in SHARED_GOOD:
        H.record_text("原因原因", s if len(s) >= 3 else s + "xx", "批准出处")
        H.record_text("原因原因", "GUJI-900", s)
