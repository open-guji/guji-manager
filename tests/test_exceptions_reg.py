from guji_manager import exceptions_reg as X
from guji_manager.ops import main_vs_booktext as M


def test_real_register_lints_clean():
    assert X.lint(today="2026-12-28")["error"] == []


def test_expired_is_error_and_never_loosens():
    rows = [r for r in X.load() if r["编号"] == "EX-001"]
    res = X.lint(rows, today="2027-02-01")
    assert any("已过期" in e and "续停" in e for e in res["error"])


def test_missing_direction_and_max_days():
    r = dict(X.load()[0], 到期后="放开", 到期="2027-12-31")
    res = X.lint([r], today="2026-12-28")
    assert any("更严" in e for e in res["error"]) and any("上限" in e for e in res["error"])


def test_main_audit_only_reads_its_rows():
    assert "14" in M.exceptions("988g44mdch")
    assert M.exceptions("995ejelvk0") == {}
