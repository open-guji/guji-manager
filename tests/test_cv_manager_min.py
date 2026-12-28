"""交单按单子钉的 cv 版本抬 manager_min（jobs/cv_manager_min.py）：读 cv 的 data_cutovers 表；读不到退回兜底并警告。"""
import io

import pytest

from guji_manager.jobs import cv_manager_min as M


@pytest.fixture(autouse=True)
def _no_git(monkeypatch):
    monkeypatch.setattr(M, "_cv_tag", lambda ref, commit: ref if M.cv_tuple(ref) else None)


def _table(monkeypatch, rows=(("0.10.68", "0.7.152"), ("0.12.13", "0.8.80"))):
    def f(tag):
        t = tuple(int(x) for x in str(tag).lstrip("v").split("."))
        best = None
        for since, need in rows:
            if t >= tuple(int(x) for x in since.split(".")) and (best is None or M.version_n(need) > M.version_n(best)):
                best = need
        return best
    monkeypatch.setattr(M, "_table_min", f)


def test_raise_for_cv_uses_cv_table(monkeypatch):
    _table(monkeypatch)
    log = io.StringIO()
    raw = {"cv_ref": "v0.12.14", "cv": "a" * 40, "manager_min": "0.8.57"}
    assert M.raise_for_cv(raw, log=log) == "0.8.80" and raw["manager_min"] == "0.8.80" and "data_cutovers" in log.getvalue()
    raw = {"cv_ref": "v0.12.14", "cv": "a" * 40}                              # 没写 manager_min：也抬
    assert M.raise_for_cv(raw, log=io.StringIO()) == "0.8.80" and raw["manager_min"] == "0.8.80"
    raw = {"cv_ref": "v0.12.14", "cv": "a" * 40, "manager_min": "0.8.81"}   # 已经更高：不降
    assert M.raise_for_cv(raw, log=io.StringIO()) is None and raw["manager_min"] == "0.8.81"
    raw = {"cv_ref": "v0.12.12", "cv": "a" * 40, "manager_min": "0.8.57"}   # 0.12.12 只要 0.7.152，单子已够高
    assert M.raise_for_cv(raw, log=io.StringIO()) is None and raw["manager_min"] == "0.8.57"
    raw = {"cv_ref": "v0.10.5", "cv": "a" * 40}                               # 表里没有要求
    assert M.raise_for_cv(raw, log=io.StringIO()) is None and "manager_min" not in raw
    raw = {"cv_ref": "dev", "cv": "b" * 40}                                   # 解不出版本：放过
    assert M.raise_for_cv(raw, log=io.StringIO()) is None and "manager_min" not in raw


def test_old_cv_without_table_falls_back_with_warning(monkeypatch):
    def boom(tag):
        raise AttributeError("data_cutovers_min_manager")
    monkeypatch.setattr(M, "_table_min", boom)
    log = io.StringIO()
    raw = {"cv_ref": "v0.12.14", "cv": "a" * 40, "manager_min": "0.8.57"}
    assert M.raise_for_cv(raw, log=log) == "0.8.80"                           # 兜底仍然抬，不静默放过
    assert "读不到 data_cutovers 登记表" in log.getvalue()
    raw = {"cv_ref": "v0.11.30", "cv": "a" * 40, "manager_min": "0.8.57"}
    assert M.raise_for_cv(raw, log=io.StringIO()) is None                     # 兜底表里 0.10.68 行只要 0.7.152


def test_real_cv_table_if_installed():
    """装的 cv 带 data_cutovers（≥ CV0 762b7b4f）时，真表读出来 0.12.13→0.8.80。"""
    from guji_manager import _cv
    try:
        f = _cv.data_cutovers_min_manager
        got = f("0.12.13")
    except (AttributeError, ImportError):
        pytest.skip("装的 cv 还没有 data_cutovers")
    assert got == "0.8.80"


def test_decisions_pull_old_cv_skips(monkeypatch, capsys):
    """钉的 cv 太旧（缺 decision_rows）：STRICT 下也不当拉库失败，跳过并给人话。"""
    from guji_manager import cli_db, decisions_sync

    def boom(*a, **k):
        raise ModuleNotFoundError("No module named 'open_guji_cv.core.decision_rows'")
    monkeypatch.setattr(decisions_sync, "pull", boom)
    monkeypatch.setenv("_GUJI_DECISIONS_STRICT", "1")
    from pathlib import Path
    r = cli_db._decisions_pull(Path("."), "main")
    assert r.get("skipped") and "cv 太旧，读不到单字人裁" in capsys.readouterr().err
