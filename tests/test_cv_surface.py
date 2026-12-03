"""守卫：本包只经 `open_guji_cv.api` 或 `guji_manager._cv`（转 cv 的 `manager_api`）用 cv。

拆分过渡期 manager 能用 cv 内部，但要登记在册：cv 改名时 cv 的测试当场红，而不是这里运行时才炸。
`tools/` 下的一次性脚本不在此列。"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / "guji_manager"
ALLOWED = {"open_guji_cv.api"}


def _cv_imports(path: Path) -> list[tuple[int, str]]:
    out = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out += [(node.lineno, a.name) for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            out.append((node.lineno, node.module))
    return [(n, m) for n, m in out if m == "open_guji_cv" or m.startswith("open_guji_cv.")]


def test_package_uses_cv_only_through_facade():
    bad = [f"{p.relative_to(PKG)}:{n} {m}" for p in PKG.rglob("*.py") if p.name != "_cv.py"
           for n, m in _cv_imports(p) if m not in ALLOWED]
    assert not bad, "本包直接 import 了 cv 内部（改走 `from ._cv import X`，名字先登记进 cv 的 manager_api）：\n  " + "\n  ".join(bad)


def test_fallback_matches_cv_facade():
    try:
        api = importlib.import_module("open_guji_cv.manager_api")
    except ImportError:
        pytest.skip("装的 cv 没有 manager_api（旧版），只靠兜底表")
    from guji_manager import _cv
    # 搬迁当天 manager 先合、cv 后合：兜底表可以比 cv 门面多（多出来的走兜底直取），两边都有的必须是同一个东西
    missing = set(api.__all__) - set(_cv._FALLBACK) - set(_cv._LOCAL)   # _LOCAL：已搬进本包，cv 门面旧名还在也不管
    assert not missing, f"cv manager_api 有、本包 _FALLBACK 没登记：{sorted(missing)}"
    for name in set(_cv._FALLBACK) - set(_cv._LOCAL):   # _LOCAL 盖过兜底（如 EventLog／RulingLog 换成盖 u 的子类）
        if name not in api.__all__:
            # 装的 cv 门面还没有这个名字（如 patch 线 cv 不带 dev 新加的模块，11-30 rc/v0.10.8 缺 groups.wenyi）：
            # 兜底直取允许取不到，调用处自己降级；跟 cv dev 跑时照常能取到
            try:
                getattr(_cv, name)
            except (ImportError, AttributeError):
                pass
            continue
        assert getattr(_cv, name) is getattr(api, name), name


def test_local_names_point_to_local_modules():
    """_LOCAL 里的名字必须是本包已有的模块（登记错表＝运行时才报「没有 guji_manager.xxx」，如 11-05 的 feedback.rulings）。"""
    from guji_manager import _cv
    bad = [f"{n} → guji_manager.{m}" for n, (m, _a) in _cv._LOCAL.items()
           if not ((PKG / m.replace(".", "/")).with_suffix(".py").exists() or (PKG / m.replace(".", "/") / "__init__.py").exists())]
    assert not bad, "登记进了 _LOCAL 却没有对应本包模块（该进 _FALLBACK？）：\n  " + "\n  ".join(bad)
