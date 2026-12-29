from guji_manager.wenyi_batch import expand_to_group
from guji_manager.wenyi_reason_check import answer_quote_problem

G = ["己已巳", "日曰", "祇祗"]


def test_pair_inside_three_way_group_expands():
    assert expand_to_group("已巳", G) == "己已巳"
    assert expand_to_group("己已", G) == "己已巳"


def test_two_way_and_unregistered_unchanged():
    assert expand_to_group("日曰", G) == "日曰"
    assert expand_to_group("揚楊", G) == "揚楊"
    assert expand_to_group("", G) == ""


def test_ambiguous_or_large_group_not_expanded():
    assert expand_to_group("已巳", ["己已巳", "已巳庚"]) == "已巳"
    assert expand_to_group("甲乙", ["甲乙丙丁"]) == "甲乙"


def test_answer_contradicts_quote():
    assert answer_quote_problem("「占曰」白虹", "兩珥占", "白虹兵氣", "日曰", "日")
    assert answer_quote_problem("「占曰」白虹", "兩珥占", "白虹兵氣", "日曰", "曰") is None


def test_answer_quote_no_signal_passes():
    assert answer_quote_problem("上下文缺", "兩珥占", "白虹", "日曰", "日") is None
    assert answer_quote_problem("「九日」「日有」", "九", "有重暈", "日曰", "日") is None
