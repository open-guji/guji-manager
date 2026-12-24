"""任务库 result.kind 有 CHECK 约束（pack/diff/check/output/file）：runner 里每个 add_result 的 kind 必须在表约束之内。
0.8.128 #31547：「待核 0 字页」写了 kind=pending_zero，整批回滚、单子失败。"""
import ast
import re
from pathlib import Path

ALLOWED = {"pack", "diff", "check", "output", "file"}


def _schema_kinds() -> set[str]:
    root = Path(__file__).parent.parent / "guji_manager" / "jobs"
    out = set()
    for name in ("schema_d1.sql", "schema.sql"):
        m = re.search(r"kind\s+(?:TEXT|text) NOT NULL CHECK \(kind IN \(([^)]*)\)\)", (root / name).read_text(encoding="utf-8"))
        assert m, name
        out |= set(re.findall(r"'(\w+)'", m.group(1)))
    return out


def test_add_result_kinds_within_schema():
    assert _schema_kinds() == ALLOWED
    bad = []
    for p in (Path(__file__).parent.parent / "guji_manager").rglob("*.py"):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            f = n.func
            is_add = (isinstance(f, ast.Attribute) and f.attr == "add_result") or (isinstance(f, ast.Name) and f.id == "add_result")
            args = list(n.args)
            # self.db(S.add_result, jid, aid, kind, name, ...)：add_result 作第一个参数
            if (isinstance(f, ast.Attribute) and f.attr == "db" and args and isinstance(args[0], ast.Attribute) and args[0].attr == "add_result"):
                kind = args[3] if len(args) > 3 else None
            elif is_add:
                kind = args[2] if len(args) > 2 else None
            else:
                continue
            if isinstance(kind, ast.Constant) and kind.value not in ALLOWED:
                bad.append(f"{p.name}:{n.lineno} kind={kind.value!r}")
    assert not bad, bad
