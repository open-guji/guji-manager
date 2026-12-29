from guji_manager import intake_check as I


def test_numbering():
    cells = [("1:1:1", "甲", 1), ("1:1:2", "乙", 2), ("1:1:3", "丙", 2), ("1:1:4", "丁", None), ("1:1:5", "戊", 9)]
    out = " ".join(I.check_numbering(cells, 5))
    assert "没有 u" in out and "重复" in out and "超过" in out
    assert I.check_numbering([("a", "甲", 1), ("b", "乙", 2)], 2) == []


def test_lost():
    base = [("a", "甲", 1), ("b", "乙", 2), ("c", "丙", 3)]
    now = [("a", "甲", 1), ("b", "□", 2)]
    out = " ".join(I.check_lost(base, now))
    assert "没了" in out and "有字变空" in out
    assert I.check_lost(base, base) == []
    assert I.check_lost([("a", "□", 1)], [("a", "字", 1)]) == []      # 空→有字不算丢


def test_blank_cards():
    cells = [("a", "□", 1), ("b", "〓", 2), ("c", "字", 3)]
    assert I.check_blank_cards(cells, {1, 2}) == []
    assert "没有开着的卡 1" in I.check_blank_cards(cells, {1})[0]


def test_open_card_us_normalizes_vol():
    def read(sql, params):
        return ["vol", "u", "state"], [("06", 1, "open"), ("6", 2, "resolved"), ("07", 3, "open"), ("006", 4, "open")]
    assert I.open_card_us(read, "ws", "06") == {1, 4}
