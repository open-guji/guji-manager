from guji_manager.charnorm import CharNorm
from guji_manager.codepoint_canon import canon_release


def test_bie_force_pair_applies_to_all_levels_when_book_table_lists_it():
    n = CharNorm({"別": "别"})
    for lv in ("ai", "machine", "human", "reader"):
        assert canon_release("別", n, level=lv) == "别"
        assert canon_release("别", n, level=lv) == "别"


def test_bie_unchanged_for_books_with_reverse_table():
    n = CharNorm({"别": "別"})
    assert canon_release("别", n, level="ai") in ("别", "別")
    assert canon_release("别", n, level="human") == "别"


def test_human_other_pairs_still_verbatim():
    n = CharNorm({"晩": "晚"})
    assert canon_release("晩", n, level="human") == "晩"
