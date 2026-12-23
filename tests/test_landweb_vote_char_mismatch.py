

def test_vote_char_seg_choice_differs_from_shown_is_not_a_char():
    """12-23：切分档（cut／jiazhu／main）票带的字与页面现字（shown）不同＝默认候选，不当定字；相同或 char 档照旧。"""
    from guji_manager.feedback.web_votes import vote_char
    assert vote_char({"choice": "cut", "char": "㗋", "shown": "疾", "pick_src": "cand"}) == ""
    assert vote_char({"choice": "cut", "char": "疾", "shown": "疾", "pick_src": "cand"}) == "疾"
    assert vote_char({"choice": "char", "char": "㗋", "shown": "疾", "pick_src": "cand"}) == "㗋"
    assert vote_char({"choice": "cut", "char": "㗋", "pick_src": "cand"}) == "㗋"       # 没有 shown 的老票保持旧口径


def test_vote_char_two_known_cells_do_not_land():
    """12-23：脉经 1 的 48:8:13（疾→㗋）、脉经 3 的 41:4:11（変→變）：切分档票带的字与页面现字不同，不算定字。"""
    from guji_manager.feedback.web_votes import vote_char
    assert vote_char({"choice": "cut", "char": "㗋", "shown": "疾"}) == ""
    assert vote_char({"choice": "main", "char": "變", "shown": "変"}) == ""
    assert vote_char({"choice": "cut", "char": "疾", "shown": "疾"}) == "疾"      # 字同照旧
    assert vote_char({"choice": "cand", "char": "㗋", "shown": "疾"}) == "㗋"      # 非切分档照旧
