"""`guji pending add` 普通卡不许开在「同格有过落定决定」的格上（12-27，0.8.198）：
网站读口把这种普通卡藏起，开着却没人看得到（史記 4、脉经 1 张只有旧 AI 裁定）。
- 只有 AI 级旧落定：自动标复审（ask_again），网站才显示；
- 已有人／用户本人答过：拦下，要 --recheck --recheck-intent ask_again --reopen-reason；
- 已标复审的不再查（原有 _prior_answers 管）；读库出错只提示不挡。"""
from __future__ import annotations

import argparse
import json

import pytest

from guji_manager import cli_pending, u_stamp
from guji_manager.review import pending_items as P

B = "38"


@pytest.fixture(autouse=True)
def _no_db(monkeypatch):
    monkeypatch.setattr(cli_pending, "_human_for_reopen", lambda *a, **k: {})
    monkeypatch.setattr(cli_pending, "_prior_answers", lambda *a, **k: {})
    monkeypatch.setattr(u_stamp, "_cell_ref", lambda: (lambda cid: {f"{B}:126:1:10a": 18975}[cid]))


def _args(tmp_path, *extra):
    sub = argparse.ArgumentParser().add_subparsers()
    cli_pending.add_parser(sub)
    return sub.choices["pending"].parse_args(["add", B, "126:1:10a", "--data", str(tmp_path), "--text-id", "tbk0000000",
                                              "--chapter", "038", "--by", "t", "--reason", "ref_ocr_diff", *extra])


def _rows(tmp_path):
    f = P.items_path(tmp_path, "tbk0000000", "038")
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]


def test_plain_card_on_ai_settled_cell_gets_recheck(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli_pending, "_plain_add_settled", lambda a, ws, us: ({}, {18975}))
    assert cli_pending.cmd_pending(_args(tmp_path)) == 0
    doc = _rows(tmp_path)[-1]["doc"]
    assert doc["recheck"] is True and doc["recheck_intent"] == "ask_again"
    assert "自动标复审" in capsys.readouterr().err


def test_plain_card_without_settled_untouched(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_pending, "_plain_add_settled", lambda a, ws, us: ({}, set()))
    assert cli_pending.cmd_pending(_args(tmp_path)) == 0
    assert not _rows(tmp_path)[-1]["doc"].get("recheck")


def test_plain_card_on_answered_cell_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_pending, "_plain_add_settled", lambda a, ws, us: ({18975: {"kind": "confirm", "value": "字", "ts": "x"}}, set()))
    with pytest.raises(SystemExit, match="已有人答过"):
        cli_pending.cmd_pending(_args(tmp_path))
    assert not P.items_path(tmp_path, "tbk0000000", "038").exists()


def test_recheck_card_not_checked(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("已标复审的不该走这条查询")
    monkeypatch.setattr(cli_pending, "_plain_add_settled", boom)
    assert cli_pending.cmd_pending(_args(tmp_path, "--recheck", "--recheck-intent", "ask_again")) == 0


def test_helper_db_error_does_not_block(monkeypatch, capsys):
    from types import SimpleNamespace
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "central_marker", lambda ws: (_ for _ in ()).throw(RuntimeError("连不上")))
    a = SimpleNamespace(book=B, refs=["126:1:10a"])
    assert cli_pending._plain_add_settled(a, "/x", {P.norm_cell("126:1:10a"): 18975}) == ({}, set())
    assert "没检查" in capsys.readouterr().err


def test_held_message_distinguishes_listed_and_unread():
    m = cli_pending._held_message(["2:1:4：在停落名单-u.tsv（册02 u42130）"])
    assert "在停落名单里" in m and "不要去撤名单行" not in m
    m = cli_pending._held_message(["2:1:4：取不到 manager dev 最新停落名单（gh api 失败：403），不许当空名单，这本书这次不落"])
    assert "没读到" in m and "不要去撤名单行" in m and "在停落名单里" not in m
    m = cli_pending._held_message(["a：在停落名单-页.tsv", "b：取不到 manager dev 最新停落名单（x），不许当空名单"])
    assert "在停落名单里" in m and "没读到" in m


def test_blank_resolve_block(monkeypatch):
    """书文仍是 □ 且没人确认缺字 → 拦关卡；有人选了认不出／图 → 放；书文读不到 → 不拦。"""
    import types
    from guji_manager import cli_pending as C
    a = types.SimpleNamespace(book_text=None, book="04")
    its = [{"id": "pi_1", "cell": "1:2:3", "u": 11}, {"id": "pi_2", "cell": "1:2:4", "u": 12}, {"id": "pi_3", "cell": "1:2:5", "u": 13}]
    monkeypatch.setattr(C, "_blank_cells_in_book_text", lambda *x: frozenset({"1:2:3", "1:2:4"}))
    import guji_manager.review.answers as A
    monkeypatch.setattr(A, "answers_by_u", lambda ws, book, us, run: {12: {"owner": {"kind": "unrec", "ts": "1"}, "human": None}})
    import guji_manager._cv as CV
    monkeypatch.setattr(CV, "central_marker", lambda ws: {"ws": "wsX"})
    out = C._blank_resolve_block(a, "/tmp/w", "wsX", "04", its)
    assert out == ["1:2:3（pi_1）"]                      # u12 有人选认不出 → 放；u13 书文不是 □ → 不查
    monkeypatch.setattr(C, "_blank_cells_in_book_text", lambda *x: None)
    assert C._blank_resolve_block(a, "/tmp/w", "wsX", "04", its) == []
