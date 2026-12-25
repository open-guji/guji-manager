

def test_drop_undone_pair_votes():
    from guji_manager.feedback.web_votes import drop_undone_pair_votes as d
    pair = {"item": "pi_1", "voter": "A", "ts": 5, "via": "pair", "choice": "char", "char": "達"}
    undo = {"item": "pi_1", "voter": "A", "ts": 5, "via": "pair_undo", "choice": "unsure"}
    single = {"item": "pi_1", "voter": "A", "ts": 4, "choice": "char", "char": "逹"}       # 同格单格票不碰
    other = {"item": "pi_1", "voter": "B", "ts": 5, "via": "pair", "choice": "char", "char": "達"}   # 别人的 pair 不碰
    again = {"item": "pi_1", "voter": "A", "ts": 9, "via": "pair", "choice": "char", "char": "達"}   # 撤销之后又点的保留
    assert d([pair, undo, single, other, again]) == [single, other, again]
    assert d([pair]) == [pair]


def test_pair_hold_only_for_pair_votes_and_triage_skips_held(monkeypatch):
    import time
    from guji_manager.feedback import web_votes as W
    monkeypatch.delenv("GUJI_PAIR_HOLD_MIN", raising=False)
    now = int(time.time() * 1000)
    fresh = {"item": "i", "voter": "A", "ts": now - 10 * 60000, "via": "pair"}
    old = {"item": "i", "voter": "A", "ts": now - 61 * 60000, "via": "pair"}
    single = {"item": "i", "voter": "A", "ts": now - 1000}
    assert W.pair_hold_due_ms(fresh) == fresh["ts"] + 3600000
    assert W.pair_hold_due_ms(old) is None and W.pair_hold_due_ms(single) is None
    monkeypatch.setenv("GUJI_PAIR_HOLD_MIN", "0")
    assert W.pair_hold_due_ms(fresh) is None
