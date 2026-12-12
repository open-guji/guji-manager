import datetime as dt

import pytest

from guji_manager import write_window as W


@pytest.fixture(autouse=True)
def _window_on(monkeypatch):
    monkeypatch.setenv("GUJI_WRITE_WINDOW", "1")    # 固定窗口缺省关；本文件测的是开着时的判法


def test_default_off(monkeypatch):
    monkeypatch.delenv("GUJI_WRITE_WINDOW", raising=False)
    W.check("siku-zongmu", what="x", now=_t(17))      # 缺省不拦
    assert not W.in_window(50, W.QTW)


def _t(m):
    return dt.datetime(2026, 12, 6, 10, m, tzinfo=dt.timezone.utc)


def test_dianben_window_refuses_and_force_logs(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_WRITE_WINDOW_LOG", str(tmp_path / "log"))
    with pytest.raises(SystemExit):
        W.check("siku-zongmu", what="x", now=_t(17))
    W.check("siku-zongmu", what="x", now=_t(30))                    # 窗口外放行
    W.check("siku-zongmu", what="x", force=True, now=_t(48))        # 越过：记日志
    assert "越过殿本写库窗口" in (tmp_path / "log").read_text(encoding="utf-8")


def test_qtw_window_spans_hour_and_other_books_unaffected():
    for m in (46, 59, 0, 5):
        with pytest.raises(SystemExit):
            W.check("995ejelvk0", what="x", now=_t(m))
    W.check("995ejelvk0", what="x", now=_t(20))
    W.check("988g3f0wsu", what="x", now=_t(17))                     # 其他书没有窗口
