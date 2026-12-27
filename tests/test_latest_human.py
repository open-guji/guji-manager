from guji_manager.charnorm import CharNorm
from guji_manager.review.latest_human import effective_value, same_as_text


def test_reading_beats_shape_for_ji_yi_si():
    # 12-27：旧裁刻形「巳」、文意「已」；书文「已」本来就一致
    assert effective_value("巳", {"reading": "已"}) == "已"
    assert effective_value("巳", '{"reading": "已", "shape": "巳"}') == "已"
    n = CharNorm({})
    assert same_as_text("已", "巳", {"reading": "已"}, n)
    assert same_as_text("己", "巳", {"reading": "己"}, n)
    assert not same_as_text("已", "巳", None, n)          # 没有文意栏时刻形「巳」≠书文「已」，不能偷偷放过


def test_empty_or_bad_extra_falls_back_to_value():
    assert effective_value("說", None) == "說"
    assert effective_value("說", "not json") == "說"
    assert effective_value("說", {"reading": " "}) == "說"


def test_registered_normalization_not_a_difference():
    n = CharNorm({"刪": "删"})
    assert same_as_text("删", "刪", None, n)
    assert not same_as_text("刪", "巳", None, n)
