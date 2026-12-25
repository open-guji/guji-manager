"""第五步 `guji output …`：参数解析与转交（cv 原 Step9 搬来，11-23）。"""
from __future__ import annotations

import argparse

import pytest

from guji_manager import cli_output, steps


def _parse(argv):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command")
    cli_output.add_parser(sub)
    cli_output.add_collation_parser(sub)
    return ap.parse_args(argv)


def test_output_step_lists_both_commands():
    assert steps.STEP_OF["export"] == "output"
    assert steps.STEP_OF["collation-report"] == "output"


def test_collation_report_passes_options_through():
    a = _parse(["collation-report", "--book", "vol01", "--pages", "4-6"])
    assert a.rest == ["--book", "vol01", "--pages", "4-6"]


def test_wikisource_forwards_own_args(monkeypatch):
    got = {}
    import guji_manager.output.wikisource_export as ws
    monkeypatch.setattr(ws, "main", lambda argv: got.setdefault("argv", argv) and 0)
    a = _parse(["export", "--pages", "3-5", "wikisource", "bxgb", "-w", "/ws"])
    with pytest.raises(SystemExit):
        cli_output.cmd_export(a)
    assert got["argv"] == ["bxgb", "-w", "/ws", "--pages", "3-5"]


def test_reflow_does_not_touch_products(monkeypatch):
    got = {}
    import guji_manager.output.reflow as rf
    monkeypatch.setattr(rf, "main", lambda argv: got.setdefault("argv", argv) and 0)
    monkeypatch.setattr(cli_output, "_export_pages", lambda *a: pytest.fail("reflow 不该读产物"))
    a = _parse(["export", "reflow", "a.md", "--out", "o.md"])
    with pytest.raises(SystemExit):
        cli_output.cmd_export(a)
    assert got["argv"] == ["a.md", "--out", "o.md"]


def test_tex_forwards_to_generator(monkeypatch, tmp_path):
    """`export tex <版本目录>`：不读产物，--chapter/--mode 原样交给生成器，--out 变 -o，--pages 照传。"""
    import sys
    import types
    import guji_manager.output.tex_export as tx
    fake_cv = types.ModuleType("guji_manager._cv")          # tex 不碰 cv，测试里也不依赖装了 open_guji_cv
    fake_cv.reports_root = lambda: tmp_path
    monkeypatch.setitem(sys.modules, "guji_manager._cv", fake_cv)
    (tmp_path / "index.json").write_text("{}")
    util = tmp_path / "src"
    (util / "book_text_util").mkdir(parents=True)
    calls = {}
    monkeypatch.setattr(tx.subprocess, "call", lambda cmd, env=None: calls.update(cmd=cmd, env=env) or 0)
    monkeypatch.setattr(cli_output, "_export_pages", lambda *a: pytest.fail("tex 不该读产物"))
    a = argparse.Namespace(action="tex", book=str(tmp_path), out="o", pages="1-3",
                           rest=["--chapter", "01", "--mode", "full", "--util-src", str(util)])
    with pytest.raises(SystemExit) as e:
        cli_output.cmd_export(a)
    assert e.value.code == 0
    cmd = calls["cmd"]
    assert cmd[1:6] == ["-m", "book_text_util", "luatex", "gen", str(tmp_path)]
    assert cmd[cmd.index("-o") + 1] == "o"
    assert cmd[cmd.index("--pages") + 1] == "1-3"
    assert cmd[cmd.index("--chapter") + 1] == "01" and cmd[cmd.index("--mode") + 1] == "full"
    assert str(util) in calls["env"]["PYTHONPATH"]


def test_tex_check_uses_work_dir(tmp_path):
    import guji_manager.output.tex_export as tx
    cmd = tx.build_cmd("v", check=True, rest=["--modes", "full"], out="w", pages=None)
    assert cmd[3:5] == ["luatex", "check"] and "--work" in cmd and "-o" not in cmd


def test_tex_missing_generator_or_dir(tmp_path, monkeypatch, capsys):
    import guji_manager.output.tex_export as tx
    monkeypatch.delenv(tx.ENV_UTIL_SRC, raising=False)
    monkeypatch.setattr(tx, "find_util_src", lambda explicit=None: None)
    assert tx.main([str(tmp_path)]) == 2
    monkeypatch.setattr(tx, "find_util_src", lambda explicit=None: tmp_path)
    assert tx.main([str(tmp_path)]) == 2        # 缺 index.json
