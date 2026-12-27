from guji_manager.review import answers as A


def test_sql_has_ws_book_spellings_and_all_kinds():
    sql = A._sql("96mid1ogzk", "41", [9793, 9906])
    assert "ws='96mid1ogzk'" in sql and "'41'" in sql and "'041'" in sql and "'04'" not in sql.replace("'041'", "")
    for k in ("unrec", "damaged", "nochar_ack", "not_a_char", "seg_defect", "figure", "confirm"):
        assert f"'{k}'" in sql


def test_other_book_same_u_not_mixed_and_kinds_recognised():
    """库里 04 册 u=7 有人裁，41 册 u=7 没有：按册查只拿到本册的；用户本人的读者票 unrec 也算答过。"""
    db = [(7, "confirm", "human", "帝", "2026-11-01T00:00:00Z", "sheldon", 1, "04"),
          (9793, "unrec", "reader", "", "2026-12-24T07:27:19Z", "owner_acct", 1, "041"),
          (9793, "unrec", "reader", "", "2026-12-24T08:00:00Z", "anon:ffff", 0, "041")]

    def run(sql):
        books = sql.split("book IN (")[1].split(")")[0]
        return [r[:7] for r in db if f"'{r[7]}'" in books and f"{r[0]}" in sql.split("u IN (")[1]]
    assert A.answers_by_u("96mid1ogzk", "41", [7], run) == {}
    r = A.answers_by_u("96mid1ogzk", "04", [7], run)
    assert A.answered(r[7])["value"] == "帝"
    r = A.answers_by_u("96mid1ogzk", "41", [9793], run, owners=frozenset({"owner_acct"}))
    assert A.answered(r[9793])["kind"] == "unrec" and r[9793]["n"] == 1      # 匿名读者票不算


def test_book_required():
    import pytest
    with pytest.raises(ValueError):
        A._sql("ws", "", [1])


def test_ai_settled_us_sql_and_result():
    from guji_manager.review.answers import ai_settled_us
    seen = []

    def run(sql):
        seen.append(sql)
        return [(5,), (7,)]
    assert ai_settled_us("wsx", "21", [5, 7, 9], run) == {5, 7}
    assert "level='ai'" in seen[0] and "u IN (5,7,9)" in seen[0] and "wsx" in seen[0]
