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


def test_skeleton_template_with_varying_quotes_stops():
    """脚本把前后文片段插进固定句式：引文每条不同、对得上，挖空后句式一样，整批停。"""
    from guji_manager.wenyi_reason_check import skeleton, skeleton_problem
    sk = [skeleton(f"「片段{i}已片段」，已作已经义", "己已巳", "已") for i in range(12)]
    assert skeleton_problem(sk)
    real = [skeleton(w, "己已巳", "已") for w in ["「即位已来」，已来", "「大雨六十餘日」，记天数", "「師古曰」引出「五家為伍」"] * 4 + [f"「论{i}」，别的说法{i}" for i in range(12)]]
    assert skeleton_problem(real) is None


def test_sides_problem():
    from guji_manager.wenyi_reason_check import sides_problem
    L, R = "天地玄黄宇宙洪荒", "日月盈昃辰宿列张"
    assert sides_problem("「宇宙洪荒？日月盈昃」", L, R, "己已巳", "已") is None
    assert "左" in sides_problem("「天地玄黄宇宙」", L, R, "己已巳", "已")
    assert sides_problem("「甲」", "天", "地", "己已巳", "已") is None      # 一边不足 4 字不要求


def test_sample_and_review(tmp_path):
    from guji_manager.wenyi_reason_check import review_problem, write_sample
    rows = [{"cell": f"1:1:1:{i}", "ai": "已", "ctx_full": {"L": "甲乙丙丁", "R": "戊己庚辛"}, "a": {"why": "「甲乙」"}, "b": {"why": "「庚辛」"}} for i in range(50)]
    write_sample(tmp_path, rows, "x")
    assert len((tmp_path / "sample.tsv").read_text().splitlines()) == 41       # 表头＋40
    assert "没做" in review_problem(tmp_path)
    lines = (tmp_path / "sample.tsv").read_text().splitlines()
    (tmp_path / "sample_review.tsv").write_text("\n".join([lines[0]] + [x + "\t通过\t" if False else "\t".join(x.split("\t")[:6] + ["通过", ""]) for x in lines[1:]]) + "\n")
    assert review_problem(tmp_path) is None
    (tmp_path / "sample_review.tsv").write_text("\n".join([lines[0]] + ["\t".join(x.split("\t")[:6] + ["问题", ""]) for x in lines[1:2]] + ["\t".join(x.split("\t")[:6] + ["通过", ""]) for x in lines[2:]]) + "\n")
    assert "问题" in review_problem(tmp_path)
    small = tmp_path / "s"; small.mkdir(); write_sample(small, rows[:8], "x")
    assert len((small / "sample.tsv").read_text().splitlines()) == 9          # ≤10 全看
