"""`guji <步> <命令> …` 步骤前缀（steps.py，用户 2026-11-22 定）。"""
from __future__ import annotations

import pytest

from guji_manager import steps
from guji_manager.commands import COMMANDS


def test_route_strips_prefix_for_member():
    assert steps.route(["start", "source", "pull", "vol01", "-w", "ws"]) == ["source", "pull", "vol01", "-w", "ws"]
    assert steps.route(["feedback", "pending", "--json"]) == ["pending", "--json"]


def test_route_leaves_non_step_and_real_pipeline_alone():
    assert steps.route(["db", "sync"]) is None
    assert steps.route([]) is None
    assert steps.route(["pipeline", "keben_body_v2", "vol01", "-w", "ws"]) is None   # 跑管线
    assert steps.route(["pipeline", "-h"]) is None                                   # cv 的帮助
    assert steps.route(["pipeline", "seg", "check"]) == ["seg", "check"]


def test_route_rejects_command_of_other_step(capsys):
    with pytest.raises(SystemExit) as e:
        steps.route(["text", "source", "pull"])
    assert e.value.code == 2 and "guji start source" in capsys.readouterr().err


def test_route_lists_step_commands(capsys):
    with pytest.raises(SystemExit) as e:
        steps.route(["text", "commands"])
    assert e.value.code == 0 and "final-review" in capsys.readouterr().out


def test_every_member_belongs_to_one_step_and_deleted_ones_are_gone():
    members = [c for _, _, cs in steps.STEPS.values() for c in cs]
    assert len(members) == len(set(members))
    for gone in ("deploy", "release", "batch", "label-batch", "cards", "store"):
        assert gone not in COMMANDS and gone not in steps.STEP_OF
    manager_only = set(COMMANDS) - set(steps.STEPS) - set(steps.PUBLIC)
    assert manager_only <= set(steps.STEP_OF), sorted(manager_only - set(steps.STEP_OF))
    assert not set(steps.PUBLIC) & set(steps.STEP_OF)          # 公共命令不挂在哪一步


def test_pipeline_with_text_id_lands_by_default():
    out = steps.route(["pipeline", "p", "vol01", "-w", "ws", "--text-id", "t"])
    assert out[0] == "land" and "--apply" in out
    plan = steps.route(["pipeline", "p", "vol01", "-w", "ws", "--text-id", "t", "--land"])
    assert plan[0] == "land" and "--apply" not in plan


def test_pipeline_no_land_goes_to_cv():
    out = steps.route(["pipeline", "p", "vol01", "-w", "ws", "--text-id", "t", "--no-land"])
    assert out == ["pipeline", "p", "vol01", "-w", "ws"]


def test_public_commands_have_no_step_prefix(capsys):
    """sheldon 12-03 17:35：uid／review-pages／events／bench／评测类归公共，pending-stats 挂第四步；旧前缀兼容层已去掉，写旧前缀直接报错并指路。"""
    for c in ("uid", "review-pages", "events", "bench", "eval", "exp", "perf", "check", "gold"):
        assert c in steps.PUBLIC and c not in steps.STEP_OF
    assert steps.STEP_OF["pending-stats"] == "feedback"
    assert steps.route(["feedback", "pending-stats", "--prev", "x"]) == ["pending-stats", "--prev", "x"]
    assert capsys.readouterr().err == ""
    with pytest.raises(SystemExit):
        steps.route(["pipeline", "uid", "check-u", "042"])     # 旧前缀不再放行
    assert "直接 `guji uid`" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        steps.route(["pipeline", "pending-stats"])
    assert "guji feedback pending-stats" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        steps.route(["text", "uid", "show"])                   # 别的步前缀照旧拒
    assert "直接 `guji uid`" in capsys.readouterr().err
