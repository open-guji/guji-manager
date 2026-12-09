"""没有中转站令牌的执行方不认领通知：认领会把单标成已通知却发不出去，别的机器就再也不发了（12-09 EXE2 通知测试）。"""
from __future__ import annotations

from guji_manager.jobs import notify


def test_no_token_worker_does_not_claim(monkeypatch):
    monkeypatch.setattr(notify, "_token", lambda: None)
    monkeypatch.setattr(notify, "_disabled", False)
    called = []
    n = notify.notify_submitters(lambda *a, **k: called.append(a), say=lambda m: None)
    assert n == 0 and called == []           # 连库都没碰，更没认领


def test_token_worker_claims_and_sends(monkeypatch):
    monkeypatch.setattr(notify, "_token", lambda: "t")
    monkeypatch.setattr(notify, "_disabled", False)
    sent = []
    monkeypatch.setattr(notify, "_send", lambda to, text: sent.append((to, text)) or "ok")
    job = {"id": 1, "kind": "command", "book": None, "status": "failed", "error": "退出码 2", "submitted_by": "EXE2",
           "warns": [], "batch": "b1"}
    due = [{"by": "EXE2", "batch": "b1", "jobs": [job], "done": False, "total": 3, "counts": {"failed": 1}}]
    n = notify.notify_submitters(lambda fn, *a, **k: due, say=lambda m: None)
    assert n == 1 and sent and sent[0][0] == "EXE2" and "未成" in sent[0][1]
