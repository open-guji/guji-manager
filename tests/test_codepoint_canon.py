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


def test_majority_build_event_canon():
    from guji_manager.feedback.majority import build_event
    row = {"book": "035", "u": 1, "cell": "035:1:1:1", "group": "x"}
    e = build_event(row, "侶", {"侶": 3}, batch="b", seq=1, source_rev=None, release=True, norm=N)
    assert e.payload["shape"] == "侣"
    e = build_event(row, "侶", {"侶": 3}, batch="b", seq=1, source_rev=None, release=True)
    assert e.payload["shape"] == "侶"


def test_collect_ai_ruling_chars_canon(monkeypatch):
    import guji_manager.collect as C
    monkeypatch.setattr(C, "_ai_ruling_chars_raw", lambda *a, **k: ({"1:1:1": ("侶", "AI文意/g"), "1:1:2": ("簡", "x")}, ["n"]))
    out, notes = C.ai_ruling_chars("r", "035", norm=N)
    assert out["1:1:1"] == ("侣", "AI文意/g") and out["1:1:2"] == ("簡", "x") and notes == ["n"]
