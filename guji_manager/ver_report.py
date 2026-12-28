# -*- coding: utf-8 -*-
"""真写自报版本（GM4 12-28，GM2/GM3 定）：每次导入中心库时，把「用的是哪一版 manager」跟着原有那次 imports 收尾写（stats.mgr）带走，
不多打一次库。只记事实、不拦（拦不拦一周后看数）。

约束：自报失败一律只记日志、返回「未知」，**绝不挡住写库**；进程内缓存一次；不带人名、会员号、账号、路径里的用户名和邮箱，
未提交改动只记有无；wheel 或没有 .git 时用已装包版本加 direct_url 认 tag／提交，再认不出记「未知」（算未自报）。
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys

_log = logging.getLogger("guji.ver_report")
_TAG = re.compile(r"^v\d+\.\d+\.\d+$")
_CACHE: dict | None = None


def _git(root: str, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _from_git(root: str) -> dict | None:
    if not os.path.exists(os.path.join(root, ".git")):
        return None
    commit = _git(root, "rev-parse", "--short=10", "HEAD")
    if not commit:
        return None
    tag = _git(root, "describe", "--exact-match", "--tags", "HEAD")
    br = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    st = _git(root, "status", "--porcelain", "--untracked-files=no")
    return {"src": "git", "tag": tag if tag and _TAG.match(tag) else None, "is_tag": bool(tag and _TAG.match(tag)),
            "commit": commit, "branch": None if br in (None, "HEAD") else br, "dirty": None if st is None else bool(st)}


def _from_dist() -> dict | None:
    """pip 装的：已装包版本＋direct_url（vcs 的 commit／requested_revision）。不带 url 里的用户名、邮箱、路径。"""
    try:
        from importlib import metadata
        d = metadata.distribution("guji-manager")
    except Exception:  # noqa: BLE001
        return None
    out = {"src": "dist", "version": d.version, "is_tag": False, "tag": None, "commit": None, "branch": None, "dirty": None}
    try:
        raw = d.read_text("direct_url.json")
        du = json.loads(raw) if raw else {}
    except Exception:  # noqa: BLE001
        du = {}
    vcs = du.get("vcs_info") or {}
    if vcs.get("commit_id"):
        out["commit"] = str(vcs["commit_id"])[:10]
    rev = str(vcs.get("requested_revision") or "")
    if _TAG.match(rev):
        out["tag"], out["is_tag"] = rev, True
    elif rev:
        out["branch"] = rev
    if not du and _TAG.match("v" + d.version):          # 普通 wheel（PyPI／发布件）：版本号就是发布版
        out["tag"], out["is_tag"] = "v" + d.version, True
    if du.get("dir_info", {}).get("editable"):
        out["src"] = "editable-no-git"
    if not (out["is_tag"] or out["commit"] or out["branch"]):
        return None
    return out


def _command_table() -> tuple[set[str], dict[str, set[str]]]:
    """(顶层子命令名, {命令: 它确有的子命令名})。只来自本包的命令注册表（COMMANDS／PASSTHROUGH／EXTRA）和各命令自己的 argparse，
    不是用户输入；取不到就是空表（命令名记「?」）。"""
    import argparse
    tops: set[str] = set()
    subs: dict[str, set[str]] = {}
    try:
        import importlib          # 动态导入：自报模块在导入层最底，不能在静态依赖图上反向依赖命令层（import 环检查）
        pkg = __package__ or "guji_manager"
        commands = importlib.import_module(pkg + ".commands")
        cli = importlib.import_module(pkg + ".cli")
        PASSTHROUGH = importlib.import_module(pkg + ".steps").PASSTHROUGH
        tops |= set(commands.COMMANDS) | set(PASSTHROUGH) | set(cli.EXTRA) | {"version", "check"}
        ap = argparse.ArgumentParser(prog="guji", add_help=False)
        sp = ap.add_subparsers(dest="command")
        seen = set()
        for add_parser, _ in commands.COMMANDS.values():
            if add_parser not in seen:
                try:
                    add_parser(sp)
                except Exception:  # noqa: BLE001
                    pass
                seen.add(add_parser)
        for name, parser in sp.choices.items():
            for act in getattr(parser, "_actions", []):
                if isinstance(act, argparse._SubParsersAction):
                    subs.setdefault(name, set()).update(act.choices)
                elif not act.option_strings and act.choices:         # 第一个带 choices 的位置参数（如 db 的 action：push／pull…）
                    subs.setdefault(name, set()).update(str(c) for c in act.choices)
    except Exception as e:  # noqa: BLE001
        _log.warning("ver_report 命令表取不到（只记日志）：%s", type(e).__name__)
    return tops, subs


def command_name(argv: list[str], table: tuple[set[str], dict[str, set[str]]] | None = None) -> str:
    """命令名白名单：第一个词只认 guji 顶层子命令，第二个词只在该命令确有这个子命令时才记；认不出记第一个词或「?」，参数值一律不记。"""
    tops, subs = table if table is not None else _command_table()
    words = [a for a in argv if not a.startswith("-")]
    if not words or words[0] not in tops:
        return "?"
    if len(words) > 1 and words[1] in subs.get(words[0], set()):
        return f"{words[0]} {words[1]}"
    return words[0]


def _cmd_words() -> str:
    return command_name(sys.argv[1:])


def info(cmd: str | None = None, dry: bool | None = None) -> dict:
    """本次进程的自报信息（缓存）。出任何错都返回 {"src": "未知"}，不抛。"""
    global _CACHE
    if _CACHE is None:
        try:
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            base = _from_git(root) or _from_dist() or {"src": "未知", "is_tag": False}
        except Exception as e:  # noqa: BLE001
            _log.warning("ver_report 失败（只记日志，不挡写库）：%s", type(e).__name__)
            base = {"src": "未知", "is_tag": False}
        _CACHE = base
    out = dict(_CACHE)
    try:
        from . import dryguard
        out["dry"] = bool(dryguard.active()) if dry is None else bool(dry)
    except Exception:  # noqa: BLE001
        out["dry"] = bool(dry)
    out["cmd"] = cmd or _cmd_words()
    return out


def safe_info() -> dict:
    try:
        return info()
    except Exception as e:  # noqa: BLE001
        _log.warning("ver_report 失败（只记日志，不挡写库）：%s", type(e).__name__)
        return {"src": "未知", "is_tag": False}
