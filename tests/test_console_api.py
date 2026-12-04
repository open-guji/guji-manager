"""控制台门面（拆分 P6）：表里每个名字都取得到。cv 那份转发 `open_guji_cv.console_api` 已于 2026-12-04 退役（guji-console 早已改 import 本包）。"""
import guji_manager.console_api as facade


def test_every_export_resolves():
    bad = []
    for name in facade.__all__:
        if name == "register_all":
            continue
        try:
            getattr(facade, name)
        except Exception as e:  # noqa: BLE001
            bad.append(f"{name}: {type(e).__name__}: {e}")
    assert not bad, "\n".join(bad)

