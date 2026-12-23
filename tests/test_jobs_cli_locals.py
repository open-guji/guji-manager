"""jobs/cli.py 的守卫（12-23，0.8.101～0.8.103 `guji job submit` 全崩）：

`cmd_job` 里 `from . import spec as SP` 让 SP 成了整个函数的局部名，submit 分支一碰 SP.DEFAULT_WS_GLOB 就 UnboundLocalError，
而测试没有走到。两道防线：①函数里 import／赋值的名字不许盖住同名的模块级名字（静态）；②用真 argparse 解析走 submit --dry-run 与 set-min 两个分支（动态）。"""
from __future__ import annotations

import ast
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / "guji_manager" / "jobs" / "cli.py"


def _module_names(tree: ast.Module) -> set[str]:
    out: set[str] = set()
    for n in tree.body:
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            out |= {(a.asname or a.name).split(".")[0] for a in n.names}
        elif isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            out.add(n.name)
        elif isinstance(n, ast.Assign):
            out |= {t.id for t in n.targets if isinstance(t, ast.Name)}
    return out


def _parents(tree):
    par = {}
    for n in ast.walk(tree):
        for c in ast.iter_child_nodes(n):
            par[c] = n
    return par


def test_function_imports_do_not_shadow_module_names():
    """函数里的 import 盖住同名模块级名字时，只有在它「之前」或「所在分支之外」还用这个名字才是 bug（UnboundLocalError）。"""
    tree = ast.parse(CLI.read_text(encoding="utf-8"))
    mod = _module_names(tree)
    par = _parents(tree)
    bad = []
    for fn in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
        loads = [(n.id, n.lineno) for n in ast.walk(fn) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)]
        for n in ast.walk(fn):
            if not isinstance(n, (ast.Import, ast.ImportFrom)):
                continue
            blk = par[n]                                   # 含这条 import 的语句块（函数体或某个 if／try 分支）
            if blk is fn:
                lo, hi = n.lineno, fn.end_lineno
            else:
                lo, hi = n.lineno, getattr(blk, "end_lineno", fn.end_lineno)
            for a in n.names:
                name = (a.asname or a.name).split(".")[0]
                if name not in mod:
                    continue
                outside = [ln for (nm, ln) in loads if nm == name and not (lo <= ln <= hi)]
                if outside:
                    bad.append(f"{fn.name}: 局部 import 盖住了模块级 {name}（第 {n.lineno} 行），在别处还用它：行 {outside[:3]}")
    assert not bad, "\n".join(bad)


def test_submit_dry_run_and_set_min_branches_run(monkeypatch, capsys):
    from guji_manager.jobs import cli

    p = cli.argparse.ArgumentParser() if hasattr(cli, "argparse") else None
    assert p is not None
    sub = p.add_subparsers(dest="cmd")
    cli.add_parser(sub)
    a = p.parse_args(["job", "submit", "--dry-run", "--kind", "rerun", "--book", "01", "--why", "测试"])
    monkeypatch.setenv("GUJI_JOBS_WHO", "GM2")
    try:
        cli.cmd_job(a)
    except SystemExit:
        pass
    except Exception as e:      # 业务上的拒绝（缺参数、读不到库）可以，但不许是局部名未赋值
        assert not isinstance(e, UnboundLocalError), e
    out = capsys.readouterr()
    assert "UnboundLocalError" not in out.out + out.err

    a = p.parse_args(["job", "set-min", "1", "0.8.0"])
    called = {}
    monkeypatch.setattr(cli, "_actor", lambda: "GM2")
    monkeypatch.setattr(cli.S, "DB", lambda: (lambda fn, *args: called.setdefault("args", args) and True))
    cli.cmd_job(a)
    assert called["args"][1] == "0.8.0"
