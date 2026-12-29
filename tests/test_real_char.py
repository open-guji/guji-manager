"""「是不是真字」统一：私用区造字（全唐文 007 u12862，U+10C000 类）是真字；占位 □〓▣ 空白不是；各读口同口径。"""
import pytest

from guji_manager import real_char as RC
from guji_manager.feedback import figures as F
from guji_manager.swap import booktext as B, excluded_check as X

PUA = ["\U0010C000", "\ue000", "\uf8ff", "\U000f0000"]


@pytest.mark.parametrize("c", PUA + ["版", "𠀀", "〇"])
def test_real(c):
    assert RC.is_real_char(c)
    assert F._real_shape(c)
    assert c not in B._NOT_TEXT and c not in X._NOT_TEXT


@pytest.mark.parametrize("c", ["", None, "□", "〓", "▣", " ", "\u3000", "\t", "□□"])
def test_placeholder(c):
    assert not RC.is_real_char(c)
    assert not F._real_shape(c)


def test_circle_only_placeholder_for_export_reader():
    assert RC.is_real_char("○") and not RC.is_real_char("○", circle_is_placeholder=True) and not F._real_shape("○")


def test_pua_old_char_to_blank_is_listed():
    """私用区造字被换成 □ 必须被「有字变空」挡下，不能当占位放过（全唐文 007 u12862）。"""
    old = {"pages": [{"page": 7, "columns": [{"col": 1, "cells": [{"a": "7:1:1", "c": "\U0010C000", "u": 12862}]}]}]}
    new = {"pages": [{"page": 7, "columns": [{"col": 1, "cells": [{"a": "7:1:1", "c": "□", "u": 12862}]}]}]}
    assert B.char_to_blank([{"old": "7:1:1", "new": "7:1:1", "kind": "同"}], old, new) == ["7:1:1「\U0010C000」→7:1:1「□」"]
