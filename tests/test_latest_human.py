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


def test_reading_only_for_mixed_group_not_for_variants():
    # 殿本 12-28 实测：卽／即、厯／歷、𨽾／隸 的 reading 栏，书文都跟 value（刻形）；拼音首字母之类的杂值更不能取
    assert effective_value("卽", {"reading": "即"}) == "卽"
    assert effective_value("厯", {"reading": "歷"}) == "厯"
    assert effective_value("麗", {"reading": "l"}) == "麗"
    assert effective_value("巳", {"reading": "己"}) == "己"
    n = CharNorm({})
    assert same_as_text("卽", "卽", {"reading": "即"}, n)
    assert not same_as_text("即", "卽", {"reading": "即"}, n)


def test_land_web_human_prior_takes_reading_in_mixed_group(monkeypatch):
    """12-28 殿本 30 格：刻形「巳」文意「已」，书文「已」是对的；落字这边取人裁字要先取文意栏，否则按「人裁＝巳」会改错、或保护错字。
    非混用字组（卽／即）的 reading 不取；没有文意栏照旧。"""
    from guji_manager import land_web as L
    rows = [{"id": "a", "u": 5, "ts": "2026-01-01T00:00:00Z", "book": "03", "k": "03:1:1:1", "shape": "巳", "reading": "已", "v": "confirm"},
            {"id": "b", "u": 6, "ts": "2026-01-01T00:00:00Z", "book": "03", "k": "03:1:1:2", "shape": "卽", "reading": "即", "v": "confirm"},
            {"id": "c", "u": 7, "ts": "2026-01-01T00:00:00Z", "book": "03", "k": "03:1:1:3", "shape": "說", "v": "confirm"}]
    monkeypatch.setattr(L, "q", lambda db, sql, params=(): [dict(r) for r in rows])
    monkeypatch.setattr(L, "book_names", lambda db, ws: ["03"])
    out = L.human_by_book_u(None, "ws")
    assert out[("03", 5)]["shape"] == "已" and out[("03", 5)]["raw_shape"] == "巳"
    assert out[("03", 6)]["shape"] == "卽" and out[("03", 7)]["shape"] == "說"
