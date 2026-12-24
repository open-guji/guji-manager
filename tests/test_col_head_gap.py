from guji_manager.ops import col_head_gap as C

REF = "甲乙丙丁戊己庚辛壬癸聖子曰學而時習之不亦說乎有朋自遠方來"


def test_reports_missing_head_char():
    cols = [("1:1", "甲乙丙丁戊己庚辛壬癸"), ("1:2", "子曰學而時習之不亦說乎")]       # 「聖」漏在第二列首
    (r,) = C.find_head_gaps(cols, REF)
    assert r["缺字"] == "聖" and r["列"] == "1:2"


def test_no_report_when_contiguous_or_placeholder():
    assert C.find_head_gaps([("1:1", "甲乙丙丁戊己庚辛壬癸"), ("1:2", "聖子曰學而時習之不亦說乎")], REF) == []
    assert C.find_head_gaps([("1:1", "甲乙丙丁戊己庚辛壬癸"), ("1:2", "□子曰學而時習之")], REF) == []


def test_short_previous_column_borrows_earlier_text():
    cols = [("1:1", "甲乙丙丁"), ("1:2", "戊己庚辛壬癸"), ("1:3", "子曰學而時習之")]      # 第二列够长；第三列前缺「聖」
    assert [r["缺字"] for r in C.find_head_gaps(cols, REF)] == ["聖"]
    cols = [("1:1", "甲乙丙丁戊己庚"), ("1:2", "辛壬癸"), ("1:3", "子曰學而時習之")]       # 上一列只有 3 字，往前借
    assert [r["缺字"] for r in C.find_head_gaps(cols, REF)] == ["聖"]
