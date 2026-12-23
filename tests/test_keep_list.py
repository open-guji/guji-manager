

def test_keep_human_unknown_value_stops_with_line_number(tmp_path):
    import pytest
    from guji_manager.keep_list import parse_keep_list
    f = tmp_path / "k.tsv"
    f.write_text("u\t新格键\t理由\tkeep_human\n1\t\t甲\t1\n2\t\t乙\t\n3\t\t丙\t0\n4\t\t丁\t保人裁\n", encoding="utf-8")
    with pytest.raises(ValueError) as e:
        parse_keep_list(f)
    assert "第 5 行 u=4" in str(e.value)
    f.write_text("u\t新格键\t理由\tkeep_human\n1\t\t甲\tkeep_human\n2\t\t乙\t\n3\t\t丙\t否\n", encoding="utf-8")
    rows, errs = parse_keep_list(f)
    assert [r.keep_human for r in rows] == [True, False, False] and not errs


def test_drop_new_needs_key_and_reason(tmp_path):
    from guji_manager.keep_list import parse_keep_list
    f = tmp_path / "k.tsv"
    f.write_text("u\t新格键\t理由\tkeep_human\taction\t依据\n9\t1:1:3\t假格\t\tdrop_new\t\n10\t\t缺键\t\tdrop_new\t\n11\t1:1:5\t\t\tdrop_new\t\n", encoding="utf-8")
    rows, errs = parse_keep_list(f)
    assert [r.action for r in rows] == ["drop_new", "keep_cur", "keep_cur"]
    assert len(errs) == 2
