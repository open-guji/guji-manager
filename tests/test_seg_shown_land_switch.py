from guji_manager.feedback import seg_shown as S


def test_default_blocks_and_switch_releases_except_hold(monkeypatch):
    monkeypatch.delenv("GUJI_SEG_SHOWN_LAND", raising=False)
    assert S.blocked("78", 14502, "士")
    assert S.blocked("43", 127, "以")
    monkeypatch.setenv("GUJI_SEG_SHOWN_LAND", "1")
    assert S.blocked("78", 14502, "士") == ""
    assert S.blocked("43", 127, "以")      # hold 行仍拦
    assert S.blocked("30", 70, "第")
