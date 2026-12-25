

def test_held_sees_basis_and_u_copies(monkeypatch):
    from guji_manager import ai_hold as H
    monkeypatch.setattr(H, "hold_rules", lambda: [("ws1", "R-x-1", "来源不明"), ("ws1", "R-y-*", "通配")])
    for b in ("R-x-1", "R-x-1~basis", "R-x-1~u", "R-y-9~u", "R-y-9~basis"):
        assert H.held("ws1", b, "ai"), b
    assert not H.held("ws1", "R-z-1~u", "ai")
    assert not H.held("ws1", "R-x-1~u", "human")
