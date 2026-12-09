"""任务库跑完通知：正文格式、无令牌静默、取消单不打扰（不连库、不发网络）。"""
from guji_manager.jobs import notify as N


def _j(i, status, error=None, book="vol01"):
    return {"id": i, "kind": "rerun", "book": book, "status": status, "error": error}


def test_message_summarizes_batch():
    t = N.message([_j(1, "succeeded"), _j(2, "failed", "run：boom\nmore"), _j(3, "blocked", "依赖 #2 没成功")])
    assert "3 条单已全部结束" in t and "1 成功" in t and "2 未成" in t
    assert "#2 vol01 ✗：run：boom" in t and "more" not in t
    assert "guji_jobs retry" in t


def test_message_all_cancelled_is_silent():
    assert N.message([_j(1, "cancelled")]) is None


def test_send_without_token_is_gone(monkeypatch, tmp_path):
    monkeypatch.delenv("CLAUDE_RELAY_TOKEN", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert N._send("A30", "x") == "gone"


def test_missing_column_disables_quietly(monkeypatch):
    monkeypatch.setattr(N, "_disabled", False)
    monkeypatch.setattr(N, "_token", lambda: "t")      # 没令牌的机器不认领（v0.7.120），这里要走到库那一步
    calls = []

    def db(fn, *a, **k):
        calls.append(1)
        raise RuntimeError('column "notified_at" does not exist')

    msgs = []
    assert N.notify_submitters(db, msgs.append) == 0
    assert N.notify_submitters(db, msgs.append) == 0
    assert len(calls) == 1 and len(msgs) == 1       # 第二次不再碰库


def test_message_carries_warns_of_succeeded_jobs():
    ok = {**_j(1, "succeeded"), "warns": ["finish：失败，退回排队重试：环境（瞬时）：prep：db-pull 500",
                                       "uid：字格身份账补入账失败（不挡本单）：push_failed"]}
    bad = {**_j(2, "failed", "run：boom"), "warns": ["finish：失败：run：boom"]}
    t = N.message([ok, bad])
    assert "⚠ finish：失败，退回排队重试" in t and "⚠ uid：字格身份账补入账失败" in t
    assert t.count("boom") == 1                     # 失败单的 finish 提醒就是 error，不重复
    assert "成功的单也看一眼" in t
    many = {**_j(3, "succeeded"), "warns": [f"reap：w{i} 失联" for i in range(5)]}
    t = N.message([many])
    assert "共 5 条提醒" in t and "w0 失联" not in t and "w4 失联" in t
