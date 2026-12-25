# -*- coding: utf-8 -*-
"""Step 指纹覆盖守卫（薄壳）：检查逻辑与登记表都在 cv 仓，这里只读那份再跑一遍，不另存。

2026-12-21 起（CV2 根治：cv 加 Step import 后 manager 这条连红三次）：本测试原来的检查与登记表
（NOT_IN_FP／EXISTING_GAPS／PENDING_CV）搬回 cv `tests/guards/test_code_deps_coverage.py` 与
`tests/guards/code_deps_registry.py`，改 import 的人在 cv 推 dev 前就会先红。要登记新的 import，改 cv 那份，不要改这里。
配的 cv 检出里没有那份测试（如旧发布版 v0.12.5 及以前）时跳过——cv 自己的 guards 已查过。
"""
from __future__ import annotations

import importlib.util

import pytest

from cv_paths import CV_TESTS

_CV_TEST = CV_TESTS / "guards" / "test_code_deps_coverage.py"

if _CV_TEST.is_file():
    _spec = importlib.util.spec_from_file_location("cv_guards_test_code_deps_coverage", _CV_TEST)
    _mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    for _n in dir(_mod):
        if _n.startswith("test_"):
            globals()[_n] = getattr(_mod, _n)
else:
    def test_cv_has_no_code_deps_guard_yet():
        pytest.skip("配的 cv 检出里没有 tests/guards/test_code_deps_coverage.py（旧版），登记检查由 cv 自己的 guards 负责")
