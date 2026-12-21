"""`pending add` 新开卡并入 cands/1 的降级：前置条件缺／算出错都不拦开卡（CV3 12-21）。"""
from types import SimpleNamespace

from guji_manager import cli_pending


def test_no_book_or_nothing_added_is_noop():
    cli_pending._attach_cands_to_added(SimpleNamespace(book=None), None, [{"id": "x"}], None)
    cli_pending._attach_cands_to_added(SimpleNamespace(book="b"), None, [], None)


def test_prereq_missing_is_skipped(monkeypatch, capsys):
    from guji_manager import _cv
    monkeypatch.setattr(_cv, "cands_prereq_missing", lambda: "缺向量包", raising=False)
    cli_pending._attach_cands_to_added(SimpleNamespace(book="b"), None, [{"id": "x"}], None)
    assert "缺向量包" in capsys.readouterr().err


def test_error_does_not_raise(monkeypatch, capsys):
    from guji_manager import _cv
    monkeypatch.setattr(_cv, "cands_prereq_missing", lambda: None, raising=False)
    cli_pending._attach_cands_to_added(SimpleNamespace(book="b", pipeline=None), None, [{"id": "x"}], None)
    assert "没并入候选字" in capsys.readouterr().err
