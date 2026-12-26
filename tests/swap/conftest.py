

import pytest as _pytest_norm


@_pytest_norm.fixture(autouse=True)
def _no_norm_reason(request, monkeypatch):
    """多数测试没有码位表：默认给理由放行；专测「缺码位表拒换」的用 @pytest.mark.needs_norm 关掉。"""
    if "needs_norm" not in request.keywords:
        monkeypatch.setenv("GUJI_SWAP_NO_NORM_REASON", "test")


import pytest


@pytest.fixture(autouse=True)
def _pending_empty_ok(monkeypatch):
    """换包「待审条目 0 条就拦」（pending_empty_problem）对旧测试放行；专测它的用例自己 delenv。"""
    monkeypatch.setenv("GUJI_SWAP_PENDING_EMPTY_OK", "测试")
