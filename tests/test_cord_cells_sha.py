from guji_manager.formats import guji_char_cord as cc
import inspect


def test_signature_and_default_unchanged():
    assert "cells_sha" in inspect.signature(cc.from_pages_json).parameters
    assert inspect.signature(cc.from_pages_json).parameters["cells_sha"].default is None
