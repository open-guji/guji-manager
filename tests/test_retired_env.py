"""已删的绕行环境变量（GM4 清开关 12-27）：设着就报错并指出新用法，不悄悄失效。"""
import pytest

from guji_manager.retired_env import reject


def test_reject_only_when_set(monkeypatch):
    monkeypatch.delenv("GUJI_X_RETIRED", raising=False)
    reject("GUJI_X_RETIRED", "新用法")                      # 没设：不动
    monkeypatch.setenv("GUJI_X_RETIRED", " ")
    reject("GUJI_X_RETIRED", "新用法")                      # 空白：当没设
    monkeypatch.setenv("GUJI_X_RETIRED", "1")
    with pytest.raises(SystemExit) as e:
        reject("GUJI_X_RETIRED", "命令行 --x")
    assert "GUJI_X_RETIRED" in str(e.value) and "--x" in str(e.value)


@pytest.mark.parametrize("name,call", [
    ("GUJI_SETTLE_SKIP_FILE", lambda: __import__("guji_manager.review.settle_sync", fromlist=["x"]).skip_items()),
])
def test_retired_vars_raise(monkeypatch, name, call):
    monkeypatch.setenv(name, "1")
    with pytest.raises(SystemExit) as e:
        call()
    assert name in str(e.value)


def test_retired_names_appear_only_in_reject_calls():
    """已退役的变量名（tests/data/env_registry.json 的 retired）在代码里只许出现在「拒绝处」（并入 GM3 的 test_no_new_env_switches，12-27）。
    拒绝处＝名字作首参传给名含 reject／no_env_override 的函数，或前后 4 行内有 raise／SystemExit／reject／退役 字样（读到就报错的写法）。"""
    import ast
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    retired = set(json.loads((root / "tests" / "data" / "env_registry.json").read_text(encoding="utf-8")).get("retired") or [])
    assert retired
    marks = ("raise", "SystemExit", "reject", "退役", "no_env_override", "sys.exit")
    bad = []
    for d in ("guji_manager", "scripts", "tools"):
        for p in (root / d).rglob("*.py"):
            if p.name == "retired_env.py":                  # 清单本身（启动扫描用）
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            lines = text.splitlines()
            for n in ast.walk(tree):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in retired:
                    ctx = "\n".join(lines[max(0, n.lineno - 5): n.lineno + 4])
                    if not any(m in ctx for m in marks):
                        bad.append(f"{p.relative_to(root)}:{n.lineno} {n.value}")
    assert not bad, "已退役变量出现在拒绝处以外的地方：" + "；".join(bad)
