

def test_vote_char_seg_choice_differs_from_shown_is_not_a_char():
    """12-23：切分档（cut／jiazhu／main）票带的字与页面现字（shown）不同＝默认候选，不当定字；相同或 char 档照旧。"""
    from guji_manager.feedback.web_votes import vote_char
    assert vote_char({"choice": "cut", "char": "㗋", "shown": "疾", "pick_src": "cand"}) == ""
    assert vote_char({"choice": "cut", "char": "疾", "shown": "疾", "pick_src": "cand"}) == "疾"
    assert vote_char({"choice": "char", "char": "㗋", "shown": "疾", "pick_src": "cand"}) == "㗋"
    assert vote_char({"choice": "cut", "char": "㗋", "pick_src": "cand"}) == "㗋"       # 没有 shown 的老票保持旧口径
