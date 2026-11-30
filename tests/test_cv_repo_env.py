# -*- coding: utf-8 -*-
"""`_cv.cv_repo()` 先认 GUJI_CV_ROOT（与 cv `cv_root.py` 同口径，cv #2263），没设或为空退回 cv 包上一级。"""
from __future__ import annotations

from pathlib import Path

import open_guji_cv

from guji_manager import _cv


def test_env_wins(monkeypatch, tmp_path):
    monkeypatch.setenv("GUJI_CV_ROOT", str(tmp_path))
    assert _cv.cv_repo() == tmp_path


def test_unset_or_blank_falls_back(monkeypatch):
    want = Path(open_guji_cv.__file__).resolve().parents[1]
    monkeypatch.delenv("GUJI_CV_ROOT", raising=False)
    assert _cv.cv_repo() == want
    monkeypatch.setenv("GUJI_CV_ROOT", "  ")
    assert _cv.cv_repo() == want
