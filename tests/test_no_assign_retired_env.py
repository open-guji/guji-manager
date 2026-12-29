"""代码里不许再给「已退役变量名单」里的名字赋值（12-28：cc-C-6 的 guji 子进程带着 GUJI_DECISIONS_STRICT，
是 manager 自己的 runner 设的，名字却已进停用名单，设了就停单）。扫 guji_manager／scripts／tools 下 .py 的赋值：
``环境表["GUJI_X"] = ...``、``setdefault("GUJI_X", ...)``、``dict(GUJI_X=...)``、``{"GUJI_X": ...}`` 里的 env 字典字面量不查（太宽），只查前两种。"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOW = {          # 允许赋值的点：(文件相对路径, 名字) —— 要加先问 GM2
    ("tools/dianjiao/ai_hold/用已发版代码读名单.py", "GUJI_LAND_STOP"),     # 赋的是 'list'，不是关闭值
}


def _names():
    from guji_manager import retired_env as R
    return set(R.RETIRED_ANY) | set(R.RETIRED_OFF) | set(R.RETIRED_ON)


def test_no_code_assigns_retired_env_names():
    names = _names()
    bad = []
    for sub in ("guji_manager", "scripts", "tools"):
        for p in (ROOT / sub).rglob("*.py"):
            rel = p.relative_to(ROOT).as_posix()
            if rel.endswith("guji_manager/retired_env.py"):
                continue
            try:
                tree = ast.parse(p.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError):
                continue
            for n in ast.walk(tree):
                key = None
                if isinstance(n, ast.Assign):
                    for t in n.targets:
                        if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and isinstance(t.slice.value, str):
                            key = t.slice.value
                elif isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "setdefault" and n.args \
                        and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                    key = n.args[0].value
                if key in names and (rel, key) not in ALLOW:
                    bad.append(f"{rel}:{getattr(n, 'lineno', 0)} {key}")
    assert not bad, "代码里给已退役变量赋值（设了就停单／被忽略）：\n  " + "\n  ".join(bad)
