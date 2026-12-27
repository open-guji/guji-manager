"""执行方任务程序不再顺带跑待审对账（GM2 12-27）：对账只在 GM4 收单侧跑，设了环境变量也不起作用。"""
import importlib


def test_runner_has_no_pending_settle(monkeypatch):
    monkeypatch.setenv("GUJI_PENDING_SETTLE_S", "60")
    import guji_manager.jobs.runner as R
    R = importlib.reload(R)
    assert not hasattr(R, "_maybe_pending_settle")
    assert not hasattr(R, "PENDING_SETTLE_S")
