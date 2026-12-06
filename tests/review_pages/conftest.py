"""出页命令行测试不带工作区：切分硬闸（seg_hardgate，#2014）在设了 GUJI_WORKSPACE 时才查，cv 仓 manager-suite 的环境里
设了它，夹具册 b 没有切分证据，四条 test_cli_build_* 就红（12-06 CV3 报）。闸本身的测试在 tests/test_seg_hardgate.py。"""
import pytest


@pytest.fixture(autouse=True)
def _no_workspace_env(monkeypatch):
    monkeypatch.delenv("GUJI_WORKSPACE", raising=False)
