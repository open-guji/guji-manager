"""卷号连续性检查（QTW 12-24；全唐文 1–120 回放：硬错 7 个全是 QTW 查出的，三史 0 硬错）。"""
from guji_manager import juanti_check as J


def _ch(*titles):
    """每个标题放一页第 1 列。"""
    return {"pages": [{"page": i + 1, "columns": [{"col": 1, "cells": [{"a": f"{i + 1}:1:{k + 1}", "c": c} for k, c in enumerate(t)]}]}
                      for i, t in enumerate(titles)]}


def test_parse_num():
    assert J.parse_num("一百十一") == 111 and J.parse_num("二十") == 20 and J.parse_num("十") == 10
    assert J.parse_num("一一一") == 111 and J.parse_num("四百七") == 407
    assert J.parse_num("一一白十二") is None and J.parse_num("四夏") is None and J.parse_num("") is None


def test_sequence_ok_and_unparsed_and_misread():
    ok = _ch("欽定全唐文卷一百", "欽定全唐文卷一百一", "欽定全唐文卷一百二", "欽定全唐文卷一百三")
    assert J.check([("001", ok)])["findings"] == []
    bad = _ch("欽定全唐文卷一百", "欽定全唐文卷一百一一", "欽定全唐文卷一百二", "欽定全唐文卷一百三")
    f = J.check([("001", bad)])["findings"]
    assert len(f) == 1 and f[0]["level"] == "hard" and f[0]["page"] == 2           # 只报读错那一题，后面连着的好题不跟着报
    unp = _ch("欽定全唐文卷一百", "欽定全唐文卷一百一", "欽定全唐文卷四夏", "欽定全唐文卷一百三")
    assert [x["why"] for x in J.check([("001", unp)])["findings"]] == ["卷号读不成数"]


def test_backward_hard_forward_soft_missing_allowed():
    t = _ch("尚書卷一", "尚書卷二", "尚書卷五", "尚書卷六")
    f = J.check([("1", t)])["findings"]
    assert len(f) == 1 and f[0]["level"] == "soft"                                 # 往前跳：提示级
    assert J.check([("1", t)], missing={3, 4})["findings"] == []                  # 缺卷放过
    back = _ch("尚書卷五", "尚書卷六", "尚書卷二", "尚書卷三")
    assert any(x["level"] == "hard" for x in J.check([("1", back)])["findings"])


def test_upper_lower_and_kaozheng_and_body_lines_ignored():
    t = _ch("前漢書卷一上", "前漢書卷一下", "前漢書卷二", "魏志卷五考證", "前漢書卷三")
    assert J.check([("1", t)])["findings"] == []                                   # 上下同卷不断；考證题分开排
    body = _ch("王元感質性温敏博聞強記手不釋卷老而彌篤", "欽定全唐文卷一", "欽定全唐文卷二", "欽定全唐文卷三")
    r = J.check([("1", body)])
    assert r["findings"] == [] and r["prefix"] == "欽定全唐文"                    # 正文里含「卷」的行前缀不同，不收


def test_book_without_titles_skipped():
    r = J.check([("1", _ch("天地玄黃", "宇宙洪荒"))])
    assert r["skipped"] and r["findings"] == []


def _pg(n, **cols):
    return {"page": n, "columns": [{"col": int(k[1:]), "cells": [{"a": f"{n}:{k[1:]}:{i + 1}", "c": c} for i, c in enumerate(v)]} for k, v in cols.items()]}


def test_tail_titles_same_num_ok_misread_flagged_and_list_pages_skipped():
    """卷末题在最左列（後漢書）：同号接得上；读错的和前后都对不上会被报；一页 ≥3 列卷题的总目页不收。"""
    good = {"pages": [_pg(1, c1="前漢書卷十七中之上", c8="前漢書卷十七中之上"), _pg(2, c1="前漢書卷十八", c8="前漢書卷十八"), _pg(3, c1="前漢書卷十九")]}
    assert J.check([("1", good)])["findings"] == []
    bad = {"pages": [_pg(1, c1="前漢書卷二十七", c8="前漢書卷二十七"), _pg(2, c1="前漢書卷十七中之上", c8="前漢書卷二十七中之上"),
                     _pg(3, c1="前漢書卷二十七中之下")]}
    f = J.check([("1", bad)])["findings"]
    assert f and f[0]["page"] == 2 and f[0]["level"] == "hard"                   # 卷首题漏了「二」，被卷末题校出
    listing = {"pages": [_pg(1, c1="後漢書卷五", c4="後漢書卷六", c7="後漢書卷七"), _pg(2, c1="後漢書卷十二")]}
    assert J.titles(listing)[0]["page"] == 2                                       # 总目页整页不收


def test_reset_to_first_volume_and_unread_digits_are_soft():
    t = _ch("尚書卷一", "尚書卷二", "尚書卷三", "尚書卷一上", "尚書卷一下", "尚書卷二")
    assert all(x["level"] == "soft" for x in J.check([("1", t)])["findings"])      # 总目后正文回到卷一：提示级
    u = _ch("尚書卷一", "尚書卷二", "尚書卷□", "尚書卷四")
    f = J.check([("1", u)])["findings"]
    assert f and all(x["level"] == "soft" for x in f)                              # 卷号里有 □：没识别出，提示级
