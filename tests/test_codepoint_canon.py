from guji_manager.charnorm import CharNorm
from guji_manager.codepoint_canon import canon_release

N = CharNorm({"侶": "侣", "戶": "戸", "陰": "隂", "巿": "市", "迴": "𮞉"})
no = lambda a, b: False


def test_ai_normalized():
    for old, new in [("侶", "侣"), ("戶", "戸"), ("陰", "隂"), ("巿", "市"), ("迴", "𮞉")]:
        assert canon_release(old, N, level="ai", exempt=no) == new
        assert canon_release(new, N, level="ai", exempt=no) == new


def test_human_untouched():
    assert canon_release("戶", N, level="human", exempt=no) == "戶"
    assert canon_release("戶", N, level="reader", exempt=no) == "戶"


def test_not_in_table_untouched():
    assert canon_release("簡", N, exempt=no) == "簡" and canon_release(None, N, exempt=no) is None
    assert canon_release("戶", CharNorm({}), exempt=no) == "戶"


def test_shape_group_exempt():
    assert canon_release("侶", N, exempt=lambda a, b: (a, b) == ("侶", "侣")) == "侶"
