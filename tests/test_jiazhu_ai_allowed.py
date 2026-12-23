from guji_manager.ai_hold import jiazhu_ai_allowed as A

CTX = {"L": "管蔡相武庚", "R": "商及旦攝政"}


def test_ok_with_ref_and_ctx():
    assert A("舊", {"ctx": CTX, "ref": "舊", "machine": "售"}, variants=frozenset())[0]


def test_ok_machine_only_not_easy_pair():
    assert A("舊", {"ctx": CTX, "machine": "舊", "ref": "", "cand": "舊售"}, variants=frozenset())[0]


def test_machine_only_easy_pair_not_second_evidence():
    ok, why = A("九", {"ctx": CTX, "machine": "九", "ref": "", "cand": "九丸"}, variants=frozenset())
    assert not ok and "易混" in why
    assert A("九", {"ctx": CTX, "machine": "丸", "ref": "九", "cand": "九丸"}, variants=frozenset())[0]       # 整理本字＝AI 字：易混对也放


def test_no_ctx_or_short_ctx_not_allowed():
    assert not A("舊", {"ref": "舊"}, variants=frozenset())[0]                         # 老事件没有 ctx
    assert not A("舊", {"ctx": {"L": "武", "R": "商"}, "ref": "舊"}, variants=frozenset())[0]
    assert not A("舊", {"ctx": {"L": "□□□", "R": "〓〓"}, "ref": "舊"}, variants=frozenset())[0]


def test_flags_and_variant_pairs_block():
    assert not A("舊", {"ctx": CTX, "ref": "舊", "hold_flag": "variant_tie"}, variants=frozenset())[0]
    assert not A("舊", {"ctx": CTX, "ref": "舊", "pending_reason": "diff_hold"}, variants=frozenset())[0]
    assert not A("户", {"ctx": CTX, "ref": "户", "machine": "戸"}, variants=frozenset({frozenset("户戸")}))[0]


def test_no_second_evidence():
    assert not A("甲", {"ctx": CTX, "ref": "乙", "machine": "丙"}, variants=frozenset())[0]


def test_jiazhu_batch_open_listed():
    from guji_manager.ai_hold import jiazhu_batch_open
    assert jiazhu_batch_open("kx-cong-1223") and jiazhu_batch_open("kx-cong85-1223~2")
    assert not jiazhu_batch_open("R-other") and not jiazhu_batch_open(None)
