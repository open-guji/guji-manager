import pytest
pytest.importorskip("open_guji_cv")

from guji_manager.feedback.levels import event_level
from guji_manager.feedback.source_rebase import GATE_EXEMPT_KINDS


def test_wenyi_glyph_kind_is_inert():
    """文意判字缓存：不算钉（level 给 None）、换图源闸不管。"""
    assert event_level({"kind": "wenyi_glyph", "actor": "user", "payload": {}}) is None
    assert "wenyi_glyph" in GATE_EXEMPT_KINDS
