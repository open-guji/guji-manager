"""已删的绕行环境变量（GM4 清开关 12-27）：设着就报错并指出新用法，不悄悄失效。"""
import pytest

from guji_manager.retired_env import reject


def test_reject_only_when_set(monkeypatch):
    monkeypatch.delenv("GUJI_X_RETIRED", raising=False)
    reject("GUJI_X_RETIRED", "新用法")                      # 没设：不动
    monkeypatch.setenv("GUJI_X_RETIRED", " ")
    reject("GUJI_X_RETIRED", "新用法")                      # 空白：当没设
    monkeypatch.setenv("GUJI_X_RETIRED", "1")
    with pytest.raises(SystemExit) as e:
        reject("GUJI_X_RETIRED", "命令行 --x")
    assert "GUJI_X_RETIRED" in str(e.value) and "--x" in str(e.value)


@pytest.mark.parametrize("name,call", [
    ("GUJI_SETTLE_SKIP_FILE", lambda: __import__("guji_manager.review.settle_sync", fromlist=["x"]).skip_items()),
])
def test_retired_vars_raise(monkeypatch, name, call):
    monkeypatch.setenv(name, "1")
    with pytest.raises(SystemExit) as e:
        call()
    assert name in str(e.value)
