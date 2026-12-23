import pytest
from guji_manager import ai_hold


def test_block_new_raises_on_any_read_failure(monkeypatch):
    monkeypatch.setattr(ai_hold, "retracted", lambda ws, b: {})
    monkeypatch.setattr(ai_hold, "hold_rules", lambda: [("W", "p", "r")])

    class C:
        def rows_page(self, *a, **k):
            raise TimeoutError("boom")
    with pytest.raises(RuntimeError):
        ai_hold.block_new("W", "1", client=C())
