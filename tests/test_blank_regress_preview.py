

def test_preview_lists_regressed_without_card():
    from guji_manager.ops import blank_regress as BR
    mk = lambda c: {"pages": [{"page": 2, "columns": [{"cells": [{"u": 71, "c": c, "a": "2:7:10"}]}]}]}
    got = BR.preview("w", "2", mk("十"), mk("□"), no_card_fn=lambda ws, found: [{"册": "2", **r} for rs in found.values() for r in rs])
    assert [r["u"] for r in got] == [71]
    assert BR.preview("w", "2", mk("十"), mk("十"), no_card_fn=lambda *a: 1 / 0) == []
    assert BR.preview("w", "2", mk("十"), mk("□"), no_card_fn=lambda *a: 1 / 0) == []       # 读不到库：只是预告，不报
