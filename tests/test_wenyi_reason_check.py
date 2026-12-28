from guji_manager.wenyi_reason_check import batch_problem, quote_problem


def test_quote_found():
    assert quote_problem("「即位已来父虧」，已来即以来", "事地子養黎民即位", "来父虧明母震動", "己已巳", "已") is None


def test_quote_not_in_ctx():
    assert quote_problem("「完全无关的话」", "事地子養黎民即位", "来父虧明母震動", "己已巳", "已")


def test_no_quote_or_only_candidate_char():
    assert quote_problem("依上下文文意判为已", "甲乙丙", "丁戊己", "己已巳", "已")
    assert quote_problem("判为「已」", "甲乙丙", "丁戊己", "己已巳", "已")


def test_batch_template_stops():
    assert batch_problem(["同一句话"] * 12)
    assert batch_problem([f"「理由{i}」" for i in range(12)]) is None
    assert batch_problem(["x"] * 5) is None      # 太小的批不判
