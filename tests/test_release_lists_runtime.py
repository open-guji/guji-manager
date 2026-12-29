"""放行批名单按 ai_hold_dir 取（读 dev 最新版），不只读版本自带那份（来信 #162）。"""
from guji_manager import ai_hold as AH
from guji_manager import ai_hold_dir as D


def _dev(tmp_path, monkeypatch, name, text):
    f = tmp_path / name
    f.write_text(text, encoding="utf-8")
    monkeypatch.setattr(D, "resolve", lambda p: f)


def test_recheck_batch_uses_runtime_copy(tmp_path, monkeypatch):
    _dev(tmp_path, monkeypatch, "b.txt", "b-on-dev\n")
    assert AH.recheck_batch_listed("b-on-dev~basis") and not AH.recheck_batch_listed("other")


def test_jiazhu_and_origin_use_runtime_copy(tmp_path, monkeypatch):
    _dev(tmp_path, monkeypatch, "o.txt", "from_dev\n")
    assert AH.recheck_origin_allowed("from_dev") and AH.jiazhu_batch_open("from_dev")


def test_unavailable_lists_mean_not_listed(monkeypatch):
    def boom(p):
        raise D.TablesUnavailable("读不到")
    monkeypatch.setattr(D, "resolve", boom)
    assert not AH.recheck_batch_listed("x") and not AH.jiazhu_batch_open("x") and not AH.recheck_origin_allowed("x")
