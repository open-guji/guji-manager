"""12-25：事件载荷 ctx 是字符串时，u_migrate／release_write_guard／land 不崩（殿本 AI 批有这种事件）。"""
import inspect

from guji_manager import land, release_write_guard, u_migrate


def test_no_bare_ctx_get_on_payload():
    for mod in (u_migrate, release_write_guard):
        src = inspect.getsource(mod)
        assert 'p.get("ctx") or {}' not in src, mod.__name__
    assert '(nd.get("ctx") or {})' not in inspect.getsource(land)
