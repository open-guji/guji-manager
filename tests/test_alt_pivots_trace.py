from guji_manager.review.alt_cands import attach, pivots_of, pivots_traced


def test_traced_has_sources_and_pivots_of_unchanged():
    card = {"ref": {"char": "己"}, "ctx": {"char": "已"}, "db": {"candidates": [["巳", 0.9], ["己", 0.5]]}, "jys": "己"}
    t = pivots_traced(card, extra=["午"])
    assert t == [("己", "ref"), ("已", "ctx"), ("巳", "db"), ("午", "extra")]
    assert pivots_of(card, ["午"]) == ["己", "已", "巳", "午"]


def test_attach_writes_pivots_only_when_given_and_alt_present():
    cs = [{"id": "a"}, {"id": "b"}]
    assert attach(cs, {"a": [{"c": "x"}]}, {"a": [["己", "ref"]], "b": [["不", "extra"]]}) == 1
    assert cs[0]["alt_pivots"] == [["己", "ref"]] and "alt_pivots" not in cs[1]
    cs2 = [{"id": "a"}]
    assert attach(cs2, {"a": [{"c": "x"}]}) == 1 and "alt_pivots" not in cs2[0]
