from guji_manager.ops import cell_add_gate as G


def test_ok_and_each_reason(monkeypatch):
    monkeypatch.delenv("GUJI_CELL_ADD_GATE", raising=False)
    assert G.check([100, 500, 150, 160], 0.3, 2800) is None
    assert "没有这格" in G.check(None, 0.3)
    assert "没有这格" in G.check([1, 2, 3, 4], 0.3, in_pack=False)
    assert "太小" in G.check([100, 500, 10, 160], 0.3, 2800)
    assert "页边线" in G.check([500, 2620, 180, 15], 0.8, 2800)
    assert "页边线" in G.check([500, 100, 180, 14], 0.8, 2800)
    assert "没墨" in G.check([100, 500, 150, 160], 0.02, 2800)


def test_flat_char_midpage_ok_and_switch_off(monkeypatch):
    assert G.check([100, 1200, 180, 20], 0.5, 2800) is None          # 页中的「一」不挡
    monkeypatch.setenv("GUJI_CELL_ADD_GATE", "0")
    assert G.check(None, 0.0) is None
