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


def _batch(tmp_path, n=50, writer="GM3-han"):
    import json
    from guji_manager.wenyi_reason_check import write_sample
    rows = [{"cell": f"1:1:1:{i}", "ai": "已", "same": True, "ctx_full": {"L": "甲乙丙丁", "R": "戊己庚辛"}, "a": {"why": "「甲乙」"}, "b": {"why": "「庚辛」"}} for i in range(n)]
    write_sample(tmp_path, rows, "x", writer=writer)
    (tmp_path / "gate.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return rows


def _review(tmp_path, who="GM3-形近线", res="通过", cells=None):
    lines = (tmp_path / "sample.tsv").read_text().splitlines()
    out = [lines[0]]
    for i, x in enumerate(lines[1:]):
        f = x.split("\t")[:6]
        if cells is not None:
            f[0] = cells[i]
        out.append("\t".join(f + [res, "", who]))
    (tmp_path / "sample_review.tsv").write_text("\n".join(out) + "\n")


def test_sample_and_review(tmp_path):
    from guji_manager.wenyi_reason_check import review_problem
    _batch(tmp_path)
    assert len((tmp_path / "sample.tsv").read_text().splitlines()) == 41       # 表头＋40
    assert "没做" in review_problem(tmp_path)
    _review(tmp_path)
    assert review_problem(tmp_path) is None
    small = tmp_path / "s"; small.mkdir(); _batch(small, 8)
    assert len((small / "sample.tsv").read_text().splitlines()) == 9          # ≤40 全看


def test_review_must_reject_bypasses(tmp_path):
    """GM4【1693】三种绕法：乱填格号、删 sample.tsv／改 sample.tsv、抽查人缺或＝写批人；老目录没有 sha 也拒。"""
    import json
    from guji_manager.wenyi_reason_check import review_problem
    _batch(tmp_path)
    _review(tmp_path, cells=[f"乱填{i}" for i in range(40)])
    assert "对不上" in review_problem(tmp_path)
    _review(tmp_path)
    assert review_problem(tmp_path) is None
    _review(tmp_path, who="")
    assert "抽查人" in review_problem(tmp_path)
    _review(tmp_path, who="GM3-han")
    assert "不能是写批" in review_problem(tmp_path)
    _review(tmp_path)
    sp = tmp_path / "sample.tsv"; txt = sp.read_text()
    sp.write_text(txt.replace("甲乙", "甲丙", 1)); assert "sha" in review_problem(tmp_path)      # 改了 sample.tsv
    sp.unlink(); assert "不见了" in review_problem(tmp_path)                                     # 删了 sample.tsv
    sp.write_text(txt)
    g = json.loads((tmp_path / "gate.json").read_text())
    for r in g:
        r.pop("sample_sha")
    (tmp_path / "gate.json").write_text(json.dumps(g)); assert "老目录" in review_problem(tmp_path)


def test_skeleton_rotation_stops():
    """句式轮换：三种句式各占约 1/3（单种 <50%），n≥20 时不同句式占比低于 20% 停；同量真批形态不停。"""
    from guji_manager.wenyi_reason_check import skeleton, skeleton_problem
    frames = ["「甲{}」，已作已经义", "「乙{}」，表示时间已过", "「丙{}」，已字作副词"]
    sk = [skeleton(frames[i % 3].format(i), "己已巳", "已") for i in range(30)]
    assert skeleton_problem(sk)
    varied = [skeleton(f"「引{i}」，说法{i}特别{'甲乙丙丁'[i % 4]}{i * 7}", "己已巳", "已") for i in range(30)]
    assert skeleton_problem(varied) is None


def test_fanqie_position_held():
    from guji_manager.wenyi_reason_check import fanqie_problem
    assert fanqie_problem("出反舍師古曰還其所居也")          # 27:108:6:19「拜為博士通？出反」
    assert fanqie_problem("反") and fanqie_problem("切音某")
    assert fanqie_problem("削月朘孟康曰") is None
    assert fanqie_problem("薨方進以三月丁酉") is None
