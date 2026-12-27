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


def _due(by):
    job = {"id": 7, "kind": "rerun", "book": "5", "status": "failed", "error": "退出码 1", "submitted_by": by,
           "warns": [], "batch": None}
    return [{"by": by, "batch": None, "jobs": [job], "done": False, "total": 1, "counts": {"failed": 1}}]


def test_unknown_submitter_falls_back_to_gm2(monkeypatch):
    """提交名不在花名册（MJ-rerun、uid-audit）：转给兜底收件人，正文写明原名，不静默跳过。"""
    monkeypatch.setattr(notify, "_token", lambda: "t")
    monkeypatch.setattr(notify, "_disabled", False)
    sent, undone = [], []

    def send(to, text):
        sent.append((to, text))
        return "gone" if to == "MJ-rerun" else "ok"
    monkeypatch.setattr(notify, "_send", send)
    db = lambda fn, *a, **k: _due("MJ-rerun") if fn is notify.S.notify_due else undone.append(a)   # noqa: E731
    n = notify.notify_submitters(db, say=lambda m: None)
    assert n == 1 and [t for t, _ in sent] == ["MJ-rerun", "GM2"]
    assert "MJ-rerun" in sent[1][1] and "不在中转站花名册" in sent[1][1] and "#7" in sent[1][1]
    assert undone == []                       # 已发出，不退回认领，不重发


def test_fallback_failure_is_retried_and_no_self_loop(monkeypatch):
    monkeypatch.setattr(notify, "_token", lambda: "t")
    monkeypatch.setattr(notify, "_disabled", False)
    undone = []
    monkeypatch.setattr(notify, "_send", lambda to, text: "gone" if to == "X-y" else "retry")
    db = lambda fn, *a, **k: _due("X-y") if fn is notify.S.notify_due else undone.append(a)   # noqa: E731
    assert notify.notify_submitters(db, say=lambda m: None) == 0
    assert undone                              # 兜底发送失败：退回认领，下次再试
    undone.clear()
    monkeypatch.setattr(notify, "_send", lambda to, text: "gone")
    db = lambda fn, *a, **k: _due("GM2") if fn is notify.S.notify_due else undone.append(a)   # noqa: E731
    assert notify.notify_submitters(db, say=lambda m: None) == 0 and not undone   # 提交人就是兜底本人：不转自己
