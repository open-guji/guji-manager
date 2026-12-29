"""hooks.startup 也注册排除失效名单现算入口（子进程不加载 commands 插件，CV0 12-28 真重放①）。"""
from guji_manager import hooks


def test_startup_registers_exclusion_lift_provider(monkeypatch):
    got = []
    import guji_manager._cv as C
    monkeypatch.setitem(C.__dict__, "register_exclusion_lift_provider", lambda f: got.append(f))
    monkeypatch.setattr(hooks.prep, "install_derived_fetcher", lambda: None)
    hooks.startup("step")
    from guji_manager.cli_exclusion_lift import _provider
    assert got and got[0] is _provider
