from guji_manager import account_registry as R
from guji_manager import exceptions_reg as X
from guji_manager.ops import main_vs_booktext as M


def test_real_register_lints_clean():
    assert X.lint(today="2026-12-28")["error"] == []


def test_mechanism_rows_registered_and_page_rows_have_ext():
    mech = X.mechanisms()
    assert {"EX-001", "EX-002", "EX-003"} <= {r["键"] for r in mech}
    pages = [r for r in X.load() if r["粒度"] in ("页", "u")]
    assert pages and all(r["到期"] and r["到期后"] and r["批准出处"] for r in pages)


def test_expired_never_loosens():
    rows = [r for r in X.load() if r["键"] == "EX-001"]
    res = X.lint(rows, today="2027-02-01")
    assert any("已过期" in e and "续停" in e for e in res["error"])


def test_stop_type_cannot_loosen_and_max_days():
    r = dict(X.mechanisms()[0], 类型="停落", 到期后="关闭", 到期="2027-12-31")
    res = X.lint([r], today="2026-12-28")
    assert any("续停" in e for e in res["error"]) and any("上限" in e for e in res["error"])


def test_load_ignores_mechanism_rows_for_land_stop():
    pages, us = R.load(R.REGISTRY_F)
    assert pages and not any(isinstance(k[2], str) and k[2].startswith("EX") for k in pages | us)


def test_main_audit_reads_registry():
    assert "14" not in M.exceptions("988g44mdch")      # 三国志 14 12-28 已按页换进 ★main，例外行撤销
    assert M.exceptions("995ejelvk0") == {}


def test_ab_ok_closes_when_registration_expires(monkeypatch):
    """放行类例外到期，代码真的变严：EX-005 到期后夹注半格用户票先收着不落；没到期照落。"""
    from guji_manager import land_stop as LS
    ws = next(iter(LS.COVERED))
    monkeypatch.setattr(LS, "active", lambda: True)
    monkeypatch.setattr(X, "today", lambda: "2026-12-28")
    assert X.live("EX-005") and LS.ab_blocked(ws, "1:2:3a", None, None) is None
    monkeypatch.setattr(X, "today", lambda: "2027-02-01")
    assert not X.live("EX-005")
    assert "EX-005" in (LS.ab_blocked(ws, "1:2:3a", None, None) or "")
    assert X.live("EX-NOPE") is False


def test_live_unreadable_registry_closes(monkeypatch):
    from guji_manager import exceptions_reg as X

    def boom(*a, **k):
        raise OSError("registry gone")
    monkeypatch.setattr(X, "load", boom)
    assert X.live("EX-005") is False
