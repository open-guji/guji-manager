from guji_manager.charnorm import CharNorm
from guji_manager.codepoint_canon import canon_release

N = CharNorm({"侶": "侣", "戶": "戸", "陰": "隂", "巿": "市"})
no = lambda a, b: False


def test_ai_normalized():
    for old, new in [("侶", "侣"), ("戶", "戸"), ("陰", "隂"), ("巿", "市")]:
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
    import pytest
    pytest.importorskip("open_guji_cv")
    from guji_manager.feedback.majority import build_event
    row = {"book": "035", "u": 1, "cell": "035:1:1:1", "group": "x"}
    e = build_event(row, "侶", {"侶": 3}, batch="b", seq=1, source_rev=None, release=True, norm=N)
    assert e.payload["shape"] == "侣"
    e = build_event(row, "侶", {"侶": 3}, batch="b", seq=1, source_rev=None, release=True)
    assert e.payload["shape"] == "侶"


def test_collect_ai_ruling_chars_canon(monkeypatch):
    import guji_manager.collect as C
    import guji_manager.codepoint_canon as K
    monkeypatch.setattr(K, "_cv_shape_exempt", no)
    monkeypatch.setattr(C, "_ai_ruling_chars_raw", lambda *a, **k: ({"1:1:1": ("侶", "AI文意/g"), "1:1:2": ("簡", "x")}, ["n"]))
    out, notes = C.ai_ruling_chars("r", "035", norm=N)
    assert out["1:1:1"] == ("侣", "AI文意/g") and out["1:1:2"] == ("簡", "x") and notes == ["n"]


def test_hold_list():
    from guji_manager.codepoint_canon import hold_pairs
    assert hold_pairs() == {("候", "𠋫")}
    n = CharNorm({"候": "𠋫", "迴": "𮞉", "侶": "侣"})
    assert canon_release("候", n, exempt=no) == "候" and canon_release("迴", n, exempt=no) == "𮞉"
    assert canon_release("侶", n, exempt=no) == "侣"


def test_real_cv_shape_groups():
    """真走 cv 的 SHAPE_GROUPS（没装 cv 时跳过，装了不许跳过替身）。"""
    import pytest
    pytest.importorskip("open_guji_cv.groups.registry")
    n = CharNorm({"變": "𠮓", "侶": "侣", "宮": "宫"})
    assert canon_release("變", n) == "變"          # bian 拆判组：豁免
    assert canon_release("侶", n) == "侣"          # 不在拆判组：归一
    assert canon_release("宮", n) == "宫"          # guan 同族：不算拆判，归一


def test_real_cv_hold_hou():
    import pytest
    pytest.importorskip("open_guji_cv.groups.registry")
    n = CharNorm({"候": "𠋫", "侶": "侣"})
    assert canon_release("候", n) == "候"         # 暂不归一清单（候→𠋫 在 cv 也不在 SHAPE_GROUPS，靠清单）


def test_no_cv_raises(monkeypatch):
    import importlib, pytest
    from guji_manager.codepoint_canon import CanonUnavailable
    real = importlib.import_module

    def fake(name, *a, **k):
        if str(name).startswith("open_guji_cv"):
            raise ImportError("no cv")
        return real(name, *a, **k)
    monkeypatch.setattr(importlib, "import_module", fake)
    with pytest.raises(CanonUnavailable):
        canon_release("侶", CharNorm({"侶": "侣"}))
    assert canon_release("侶", CharNorm({"侶": "侣"}), level="human") == "侶"    # 人裁不进豁免判定
    assert canon_release("簡", CharNorm({"侶": "侣"})) == "簡"                  # 表外不进


def test_force_pairs_override_shape_exempt():
    from guji_manager.codepoint_canon import force_pairs
    assert {("陰", "隂"), ("冑", "胄")} <= force_pairs() and ("嵗", "歲") in force_pairs()
    n = CharNorm({"陰": "隂", "冑": "胄", "變": "𠮓"})
    always = lambda a, b: True            # 字组豁免恒真：force 对仍归一，非 force 对不归一
    assert canon_release("陰", n, exempt=always) == "隂" and canon_release("冑", n, exempt=always) == "胄"
    assert canon_release("變", n, exempt=always) == "變"


def test_real_cv_yinv_forced():
    import pytest
    pytest.importorskip("open_guji_cv.groups.registry")
    n = CharNorm({"陰": "隂", "嵗": "歲", "候": "𠋫"})
    assert canon_release("陰", n) == "隂" and canon_release("嵗", n) == "歲" and canon_release("候", n) == "候"


def test_book_without_mapping_keeps_original():
    """史記这类码位表里没有 嵗→歲 的书：嵗 原样保留（canon 只处理本书表里有的映射）。"""
    shiji = CharNorm({"别": "別"})
    assert canon_release("嵗", shiji, exempt=no) == "嵗" and canon_release("陰", shiji, exempt=no) == "陰"
