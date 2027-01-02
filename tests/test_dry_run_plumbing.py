"""--dry-run 要真传下去（12-23 04:05Z `guji decision push --dry-run` 没把 dry_run 交给 push_pending，真推了 988g25ri0x 3 条）。

两条静态检查（全仓）＋ decision 子命令的行为检查：
1. 命令行里收了 `--dry-run` 的模块，源码里必须真用到 dry_run；
2. 一个函数里提到 dry_run（参数或 args.dry_run），却调用「全仓唯一一个带 dry_run 参数」的函数而不传它 → 失败。
   （重名多的通用名 run／publish／adopt 等不查，免得误报；有意不传的登记进 INTENTIONAL，写明理由。）
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / "guji_manager"
INTENTIONAL: dict[tuple[str, str, str], str] = {
    ("cli_glyph_db.py", "cmd_glyph_db", "replay_after_rebuild"): "rebuild 动作本身就是真做，--dry-run 在这个子命令里不收（用 --apply 控制别的动作）",
    ("datastore/workcopy_only.py", "sync_only", "push_only"): "前面 `if dry_run: return` 已早退",
    ("feedback/replay.py", "replay_admit_candidates", "glyphdb_admit"): "前面 `if dry_run or not todo: return` 已早退",
    ("feedback/replay.py", "replay_after_rebuild", "glyphdb_admit"): "条件里带 `not dry_run`",
    ("review_pages/char_review.py", "cmd_ingest", "route_and_consume"): "前面 `if a.dry_run: return` 已早退",
    ("uid/promote.py", "sync", "advance"): "实写那一句故意不带：前面已用 dry_run=True 预演过，sync 本身没有 dry-run 入口（recompute 账的同名 advance 删后才成了全仓唯一）",
    ("uid/promote.py", "_run", "advance"): "同上",
}     # (文件相对包路径, 外层函数, 被调函数) → 理由


def _files():
    for p in sorted(PKG.rglob("*.py")):
        src = p.read_text(encoding="utf-8")
        try:
            yield p, src, ast.parse(src)
        except SyntaxError:
            continue


def test_dry_run_flag_is_used():
    bad = []
    for p, src, t in _files():
        for n in ast.walk(t):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "add_argument" \
                    and any(isinstance(a, ast.Constant) and a.value == "--dry-run" for a in n.args):
                if not re.search(r"(\.|getattr\(\w+,\s*[\"'])dry_run\b", src):
                    bad.append(f"{p.relative_to(PKG)}:{n.lineno}")
    assert not bad, f"收了 --dry-run 却没用到 dry_run：{bad}"


def test_dry_run_passed_to_unique_callee():
    defs: dict[str, list[str]] = {}
    files = list(_files())
    for p, src, t in files:
        for n in ast.walk(t):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and "dry_run" in [a.arg for a in n.args.args + n.args.kwonlyargs]:
                defs.setdefault(n.name, []).append(str(p))
    all_defs: dict[str, int] = {}
    for p, src, t in files:
        for n in ast.walk(t):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                all_defs[n.name] = all_defs.get(n.name, 0) + 1
    unique = {k for k, v in defs.items() if len(v) == 1 and all_defs.get(k) == 1}
    bad = []
    for p, src, t in files:
        rel = str(p.relative_to(PKG))
        for fn in ast.walk(t):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if not re.search(r"\bdry_run\b", ast.get_source_segment(src, fn) or ""):
                continue
            for n in ast.walk(fn):
                if not isinstance(n, ast.Call):
                    continue
                f = n.func
                name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
                if name not in unique or name == fn.name:
                    continue
                given = {k.arg for k in n.keywords}
                pos = any((isinstance(a, ast.Name) and a.id == "dry_run") or (isinstance(a, ast.Attribute) and a.attr == "dry_run")
                          for a in n.args)
                if "dry_run" not in given and None not in given and not pos and (rel, fn.name, name) not in INTENTIONAL:
                    bad.append(f"{rel}:{n.lineno} {fn.name}() 调 {name}() 没传 dry_run")
    assert not bad, "\n".join(bad)


def _args(action):
    import argparse
    from guji_manager import cli_decision as CD
    sub = argparse.ArgumentParser().add_subparsers()
    CD.add_parser(sub)
    top = sub.choices["decision"]
    return top.parse_args([action, "ws1", "x", "--dry-run"])


def test_decision_push_passes_dry_run(monkeypatch):
    from guji_manager import cli_decision as CD, decisions_sync
    seen = {}
    monkeypatch.setattr(decisions_sync, "push_pending", lambda *a, **k: seen.update(k) or {"rows": 0})
    monkeypatch.setattr(CD, "DecisionsClient", lambda **k: object())
    assert CD.cmd_decision(_args("push")) == 0
    assert seen.get("dry_run") is True


@pytest.mark.parametrize("action", ["pull", "submit", "list", "count"])
def test_decision_rejects_dry_run_where_unsupported(action, monkeypatch):
    from guji_manager import cli_decision as CD
    monkeypatch.setattr(CD, "DecisionsClient", lambda **k: object())
    with pytest.raises(SystemExit) as e:
        CD.cmd_decision(_args(action))
    assert "不支持 --dry-run" in str(e.value)


def test_db_rejects_dry_run_on_pull_and_branch():
    src = (PKG / "cli_db.py").read_text(encoding="utf-8")
    assert 'args.action in ("pull", "branch")' in src and "不支持 --dry-run" in src
