

def test_drop_undone_pair_votes():
    from guji_manager.feedback.web_votes import drop_undone_pair_votes as d
    pair = {"item": "pi_1", "voter": "A", "ts": 5, "via": "pair", "choice": "char", "char": "達"}
    undo = {"item": "pi_1", "voter": "A", "ts": 5, "via": "pair_undo", "choice": "unsure"}
    single = {"item": "pi_1", "voter": "A", "ts": 4, "choice": "char", "char": "逹"}       # 同格单格票不碰
    other = {"item": "pi_1", "voter": "B", "ts": 5, "via": "pair", "choice": "char", "char": "達"}   # 别人的 pair 不碰
    again = {"item": "pi_1", "voter": "A", "ts": 9, "via": "pair", "choice": "char", "char": "達"}   # 撤销之后又点的保留
    assert d([pair, undo, single, other, again]) == [single, other, again]
    assert d([pair]) == [pair]
