

import pytest as _pytest_norm


@_pytest_norm.fixture(autouse=True)
def _no_norm_reason(request, monkeypatch):
    """多数测试没有码位表：默认给理由放行；专测「缺码位表拒换」的用 @pytest.mark.needs_norm 关掉。"""
    if "needs_norm" not in request.keywords:
        monkeypatch.setenv("GUJI_SWAP_NO_NORM_REASON", "test")
