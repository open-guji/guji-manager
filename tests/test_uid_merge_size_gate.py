from guji_manager.uid.match import Cell, match_page


def _run(prev_cells, new_cells):
    prev_u = {c.id: i + 1 for i, c in enumerate(prev_cells)}
    cnt = iter(range(100, 200))
    return match_page(prev_cells, prev_u, new_cells, lambda: next(cnt))


def test_big_new_cell_over_two_text_cells_is_not_merged():
    # 汉书 28:2:1：两个有字的旧格（高 100）被并进一个高 220 的新格 → 不记 into，记 gone 并报出
    prev = [Cell("1", (0, 0, 100, 100), "欽"), Cell("2", (0, 100, 100, 200), "定")]
    new = [Cell("a", (0, 0, 100, 220), "欽")]
    m = _run(prev, new)
    assert not any("into" in x for x in m.lineage)
    assert any(x.get("gone") for x in m.lineage) and m.merge_conflicts


def test_blank_old_cells_still_merge():
    prev = [Cell("1", (0, 0, 100, 100), "欽"), Cell("2", (0, 100, 100, 200), "")]
    new = [Cell("a", (0, 0, 100, 220), "欽")]
    m = _run(prev, new)
    assert any(x.get("into") == 1 for x in m.lineage)


def test_same_size_merge_unchanged():
    prev = [Cell("1", (0, 0, 100, 60), "一"), Cell("2", (0, 55, 100, 115), "一")]
    new = [Cell("a", (0, 0, 100, 115), "一")]
    m = _run(prev, new)
    assert any(x.get("into") == 1 for x in m.lineage) and not m.merge_conflicts


def test_survivor_ruling_differs_is_reported_not_blocked():
    # 闸 B：并号时幸存号有裁定、新格字不同 → 只报进 merge_notes，不改结果
    prev = [Cell("1", (0, 0, 100, 100), "欽", "全"), Cell("2", (0, 100, 100, 200), "")]
    new = [Cell("a", (0, 0, 100, 220), "書")]
    m = _run(prev, new)
    assert any("into" in x for x in m.lineage)
    assert m.merge_notes and m.merge_notes[0]["u"] == 1 and m.merge_notes[0]["ruling"] == "全"


def test_ring_two_chars_one_cell_not_blocked():
    # 康熙「一圈两字」：圈里笔画数「十三」一圈一格，旧账两格（十、三）并进一个大格；新格字取其中一个字时不拦、记 into（康熙 03:58 回放 12-22 13:47：并号 24313→16269，0 个被拦）
    prev = [Cell("1", (0, 0, 100, 100), "十"), Cell("2", (0, 100, 100, 200), "三")]
    new = [Cell("a", (0, 0, 100, 220), "三")]
    m = _run(prev, new)
    assert any("into" in x for x in m.lineage) and not m.merge_conflicts
