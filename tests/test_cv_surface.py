"""守卫：本包只经 `open_guji_cv.api` 或 `guji_manager._cv`（转 cv 的 `manager_api`）用 cv。

拆分过渡期 manager 能用 cv 内部，但要登记在册：cv 改名时 cv 的测试当场红，而不是这里运行时才炸。
`tools/` 下的一次性脚本不在此列。"""

from __future__ import annotations

import ast
import importlib
import re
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


def test_cell_detectors_geom_exports_resolve_via_facade():
    """CV4 阶段1：tall_box_defects 与 SCRATCH_FLAG 经 _cv 走 manager_api 解析并指向 cell_detectors.geom。"""
    api = pytest.importorskip("open_guji_cv.manager_api")
    geom = pytest.importorskip("open_guji_cv.steps.cell_detectors.geom")
    from guji_manager import _cv
    assert "tall_box_defects" in api.__all__ and "SCRATCH_FLAG" in api.__all__
    assert _cv.tall_box_defects is geom.tall_box_defects
    assert _cv.tall_box_defects.__module__ == "open_guji_cv.steps.cell_detectors.geom"
    assert _cv.SCRATCH_FLAG == geom.SCRATCH_FLAG == "scratch_suspect"


def test_local_names_point_to_local_modules():
    """_LOCAL 里的名字必须是本包已有的模块（登记错表＝运行时才报「没有 guji_manager.xxx」，如 11-05 的 feedback.rulings）。"""
    from guji_manager import _cv
    bad = [f"{n} → guji_manager.{m}" for n, (m, _a) in _cv._LOCAL.items()
           if not ((PKG / m.replace(".", "/")).with_suffix(".py").exists() or (PKG / m.replace(".", "/") / "__init__.py").exists())]
    assert not bad, "登记进了 _LOCAL 却没有对应本包模块（该进 _FALLBACK？）：\n  " + "\n  ".join(bad)


# ---- 静态 import 以外的三条旁路（12-07 深度清理二期）：import_module、`python -c` 代码串、_FALLBACK 里的私有名 ----
# 下面两张白名单是 12-07 的存量，只许删不许加：新代码一律走 `from ._cv import X`（名字先登记进 cv 的 manager_api）。
# 子进程代码串要在「不 import 本包」的进程里跑（执行机上的旧 cv、另一个 venv），走不了门面，所以存量留着；新加的先找评审点头。

#: (文件, cv 模块) —— 经 importlib.import_module／__import__ 取的
DYNAMIC_IMPORT_SITES = {
    ("u_stamp.py", "open_guji_cv.manager_api"),
    ("ops/glyph_export.py", "open_guji_cv.manager_api"),
    ("ops/glyph_export.py", "open_guji_cv.clustering.glyph_db"),
    ("swap/__init__.py", "open_guji_cv.core.book"),
}

#: (文件, cv 模块) —— 写在字符串里、交给 `python -c` 子进程跑的
CODE_STRING_SITES = {
    ("jobs/runner.py", "open_guji_cv.core.decide_names"),
    ("jobs/submit_gate.py", "open_guji_cv.core.decide_names"),    # 探针子进程里取 fold_admit_params（老 cv 没有就不折叠；CV4 b290fcc2）
    ("jobs/runner.py", "open_guji_cv.core.cv_version"),
    ("jobs/runner.py", "open_guji_cv.core.workspace"),
    ("jobs/runner.py", "open_guji_cv.feedback.lookup"),
    # 12-22 CV0 定的判法：执行机自检在管线 venv 子进程里真构造文意 L2 编码器，官方权重读不了就取 R2 分片（旧 cv 没有该模块就跳过）
    ("jobs/runner.py", "open_guji_cv.groups"),
    ("jobs/runner.py", "open_guji_cv.clustering"),
    ("jobs/params_note.py", "open_guji_cv.core.book"),          # 取的是私有 _book_yaml_path
    ("jobs/params_note.py", "open_guji_cv.core.book_config"),
    ("swap/doctor.py", "open_guji_cv.core"),                    # from open_guji_cv.core import model_pack
    ("swap/doctor.py", "open_guji_cv.ops.model_blobs"),
    ("online_lists.py", "open_guji_cv.cli_v2"),
    # 12-15 CV0 审：交单对版预检要用**目标 cv 提交**的代码构造参数（本机装的 cv 是另一版），只能在指向目标工作树的子进程里跑
    ("jobs/submit_gate.py", "open_guji_cv"),
    ("jobs/submit_gate.py", "open_guji_cv.core.book_config"),
    ("jobs/submit_gate.py", "open_guji_cv.core.pipeline"),
    ("jobs/submit_gate.py", "open_guji_cv.core.step"),
    ("jobs/submit_gate.py", "open_guji_cv.eval"),                 # bench 单预检：子进程在单子钉的 cv 工作树里读 bench 登记表（GM2 12-24）
}

#: _cv._FALLBACK 里指向 cv 私有名（模块或属性以 `_` 开头）的目标，"模块:属性"。cv 改名不会经 manager_api 的测试报出来
PRIVATE_FALLBACK_TARGETS = {
    "cli_v2:_add_override", "cli_v2:_engine",
    "feedback.anchor:_resolved",   # 12-07 #2091 接手 cv 模块时登记（anchor_resolved），宜请 cv 公开
    "cli_v2:_guard_cv_version", "cli_v2:_out",
    "clustering.font_candidates:_index_dir", "clustering.font_candidates:_index_key",
    "clustering.glyph_db:_safe", "clustering.glyph_db:_unpng",
    "clustering.match:_cell_parts", "clustering.normalize:_drop_stray_components",   # 12-08 第三批接手 glyph_selfcheck 时登记，宜请 cv 公开
    "clustering.match:_PARTNER", "clustering.match:_SHAPE_PAIR_OF",
    "clustering.rare_panel:_book_norm_stroke", "clustering.rare_panel:_rare_charsets",
    "core.book:_book_yaml_path", "core.book:_expand_pages",
    "core.corpus_pin:_base", "core.corpus_pin:_not_corpus", "core.corpus_pin:_sha256",
    "core.runlock:_try_lock", "core.workspace:_CENTRAL_NAME", "eval.rulers:_col_profile",
    "feedback.bindings:_cell_index", "feedback.bindings:_cells_versions", "feedback.bindings:_iou",
    "feedback.keys:_BOOK", "feedback.keys:_ID_PATTERNS", "ops.model_blobs:_place",
    "steps._warpmap:ColumnMapper", "steps.align_ref:_corpus_index", "steps.align_ref:_corpus_text",
    "steps.glyph_match:_FontTier", "steps.glyph_match:_borrow_name", "steps.glyph_match:_keben_subset",
    "steps.glyph_match:_patch", "steps.glyph_match:_rec_chars",
    "steps.row_segment:_geom_vline", "steps.row_segment:_remap_manual_spec",
    "steps.seed_admit:_approx_fingerprint", "steps.seed_admit:_clf_ctx", "steps.seed_admit:_override_ok",
    "steps.seed_admit:_shadow_model_path",
}

_CODE_RE = re.compile(r"\bfrom\s+(open_guji_cv(?:\.\w+)*)\s+import\s+[\w(]"
                      r"|\bimport\s+(open_guji_cv(?:\.\w+)*)\s*(?:$|[;,\n]|as\b)", re.MULTILINE)


def _docstring_nodes(tree: ast.AST) -> set[int]:
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out.add(id(first.value))
    return out


def _bypasses(src: str) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """(动态 import, 代码串) 各自的 [(行号, cv 模块)]。f-string 只认开头的常量段（`f"open_guji_cv.{x}"` 记成 `open_guji_cv.{…}`）。"""
    tree = ast.parse(src)
    dyn, code = [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and node.args:
            fn = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)
            if fn in ("import_module", "__import__"):
                a = node.args[0]
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    name = a.value
                elif isinstance(a, ast.JoinedStr) and a.values and isinstance(a.values[0], ast.Constant):
                    name = str(a.values[0].value) + ("{…}" if len(a.values) > 1 else "")
                else:
                    continue
                if name == "open_guji_cv" or name.startswith("open_guji_cv."):
                    dyn.append((node.lineno, name))
    docs = _docstring_nodes(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
            for m in _CODE_RE.finditer(node.value):
                code.append((node.lineno, m.group(1) or m.group(2)))
    return dyn, code


def _scan() -> tuple[set, set, list[str]]:
    dyn_seen, code_seen, bad = set(), set(), []
    for p in PKG.rglob("*.py"):
        if p.name == "_cv.py":
            continue
        rel = p.relative_to(PKG).as_posix()
        dyn, code = _bypasses(p.read_text(encoding="utf-8"))
        for n, m in dyn:
            if m in ALLOWED:
                continue
            dyn_seen.add((rel, m))
            if (rel, m) not in DYNAMIC_IMPORT_SITES:
                bad.append(f"{rel}:{n} import_module({m!r})")
        for n, m in code:
            if m in ALLOWED:
                continue
            code_seen.add((rel, m))
            if (rel, m) not in CODE_STRING_SITES:
                bad.append(f"{rel}:{n} 代码串里 import {m}")
    return dyn_seen, code_seen, bad


def test_no_new_dynamic_or_code_string_cv_imports():
    _, _, bad = _scan()
    assert not bad, ("本包绕过门面用了 cv 内部（import_module 或 `python -c` 代码串）：能进程内取的改走 `from ._cv import X`；"
                     "确实只能在子进程里跑的，评审同意后登记进本文件白名单：\n  " + "\n  ".join(bad))


def test_bypass_allowlists_have_no_stale_entries():
    """白名单只许缩：调用处删掉了就把白名单那行也删，免得留着的空位以后被悄悄用上。"""
    dyn, code, _ = _scan()
    stale = sorted((DYNAMIC_IMPORT_SITES - dyn) | (CODE_STRING_SITES - code))
    assert not stale, f"白名单里这些调用处已经没了，从白名单删掉：{stale}"


def test_scanner_catches_bypass_forms():
    src = ('"""docstring: from open_guji_cv.x import y"""\n'
           'import importlib\n'
           'a = importlib.import_module("open_guji_cv.core.book")\n'
           'b = importlib.import_module(f"open_guji_cv.{mod}")\n'
           'c = __import__("open_guji_cv.feedback")\n'
           'd = "import sys; from open_guji_cv.cli_v2 import main; main()"\n'
           'e = ("try:\\n import open_guji_cv.core as c\\nexcept ImportError: pass")\n'
           'f = f"import open_guji_cv 失败（{err}）"\n'
           'g = importlib.import_module("open_guji_cv.api")\n')
    dyn, code = _bypasses(src)
    assert [m for _, m in dyn] == ["open_guji_cv.core.book", "open_guji_cv.{…}", "open_guji_cv.feedback", "open_guji_cv.api"]
    assert sorted(m for _, m in code) == ["open_guji_cv.cli_v2", "open_guji_cv.core"]


def test_private_fallback_targets_frozen():
    from guji_manager import _cv
    private = {f"{m}:{a}" if a else m for m, a in _cv._FALLBACK.values()
               if any(p.startswith("_") for p in m.split(".")) or (a or "").startswith("_")}
    new = sorted(private - PRIVATE_FALLBACK_TARGETS)
    assert not new, ("_cv._FALLBACK 新登记了 cv 的私有名（cv 改名时没有测试兜着）：先请 cv 公开成正式名字、进 manager_api，"
                     f"不行再评审后加进本文件白名单：{new}")
