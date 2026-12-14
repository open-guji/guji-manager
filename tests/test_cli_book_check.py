# -*- coding: utf-8 -*-
"""guji start book-check：体检单与三处记录自检。"""
import argparse

from guji_manager import cli_book_check as bc, cli_new

FULL = """# 体检单

## 一、原图与页表
12 册 4000 页

## 二、参校本与页表对位
无整理本。机检：M3 偏离 0.4%，逐列看图未解释偏离 0；M2 ≥0.9 看图真错 0。

## 三、页型与版式
小注 2%

## 四、国内书影
待测

## 五、先行册建议与首跑
待测（要先行册试跑）

## 六、待测与目标
待测
"""


def _ws(tmp_path):
    cli_new.cmd_new(argparse.Namespace(book_id="98y6h42f41", title="朱楓林集", workspace=str(tmp_path),
                                       work_id="w", ws_repo="guji-workspace/x", project="p", force=False, dry_run=False))
    return tmp_path


def test_fresh_repo_without_checkup_only_notes(tmp_path):
    ws = _ws(tmp_path)
    missing, notes = bc.run_check(ws)
    assert not missing
    assert any("还没有体检单" in n for n in notes) and any("vols" in n for n in notes)


def test_checkup_but_template_records_fail(tmp_path):
    ws = _ws(tmp_path)
    (ws / "体检单-2026-12-05.md").write_text(FULL, encoding="utf-8")
    missing, _ = bc.run_check(ws)
    assert any("vols" in m for m in missing)
    assert any("空模板" in m for m in missing)
    assert bc.cmd_book_check(argparse.Namespace(workspace=str(ws))) == 1


def test_all_filled_passes(tmp_path):
    ws = _ws(tmp_path)
    (ws / "体检单-2026-12-05.md").write_text(FULL, encoding="utf-8")
    p = ws / "开书进度.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace(
        'vols: {total: null, registered: "", pages: null}', 'vols: {total: 12, registered: "01", pages: 4000}'), encoding="utf-8")
    (ws / "经验" / "开书经验.md").write_text("# 开书经验\n\n## 1a 元数据\n12-05 · 1a · 12 册\n", encoding="utf-8")
    missing, _ = bc.run_check(ws)
    assert not missing
    assert bc.cmd_book_check(argparse.Namespace(workspace=str(ws))) == 0


def test_checkup_missing_and_empty_section(tmp_path):
    ws = _ws(tmp_path)
    (ws / "体检单-x.md").write_text("## 一、原图与页表\n\n## 二、参校本与页表对位\n无整理本\n", encoding="utf-8")
    missing = bc.check_checkup(ws / "体检单-x.md")
    assert any("原图" in m and "空" in m for m in missing)
    assert any("缺" in m and "页型" in m for m in missing)


def test_registered_as_start_member():
    from guji_manager import steps
    assert "book-check" in steps.STEPS["start"][2]


def test_bad_progress_yaml_does_not_crash(tmp_path):
    ws = _ws(tmp_path)
    p = ws / "开书进度.yaml"
    p.write_text("- 1\n- 2\n", encoding="utf-8")
    missing, _ = bc.run_check(ws)
    assert any("顶层" in m for m in missing)
    p.write_text("book_id: x\nvols: 12\nws_repo: a/b\n", encoding="utf-8")
    missing, _ = bc.run_check(ws)
    assert any("vols 不是" in m for m in missing)


def test_checkup_under_experience_dir_and_old_headings(tmp_path):
    """二十四史体检单在 经验/实验记录/，章名是「书与册」「先行册与页闸」「待用户定」等老写法（GM1 12-06）。"""
    ws = _ws(tmp_path)
    d = ws / "经验" / "实验记录"
    d.mkdir(parents=True, exist_ok=True)
    (d / "2026-12-04-开书体检单.md").write_text(
        "## 一、书与册\n31 册\n\n## 二、参校本（daizhige jsonl）\n36871 列\n\n## 三、页型与版式\n小注 12.7%\n\n"
        "## 四、国内书影\n未做\n\n## 四、先行册试跑\n01 放行\n\n## 五、判断与待用户定\n目标 0.3%\n", encoding="utf-8")
    assert bc.find_checkups(ws)
    assert not bc.check_checkup(bc.find_checkups(ws)[0])


def test_vols_pilot_counts_as_filled(tmp_path):
    ws = _ws(tmp_path)
    (ws / "体检单-1.md").write_text(FULL, encoding="utf-8")
    p = ws / "开书进度.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace(
        'vols: {total: null, registered: "", pages: null}', 'vols: {total: 6, registered: "", pilot: "01,03", pages: 293}'), encoding="utf-8")
    missing, _ = bc.run_check(ws)
    assert not any("vols" in m for m in missing)


def test_sec5_not_satisfied_by_page_gate_heading(tmp_path):
    ws = _ws(tmp_path)
    (ws / "体检单-5.md").write_text(FULL.replace("## 五、先行册建议与首跑\n待测（要先行册试跑）", "").replace("## 一、原图与页表", "## 一、先行册与页闸"), encoding="utf-8")
    assert any("五、先行册" in m for m in bc.check_checkup(ws / "体检单-5.md"))


def test_page_edges_gate(tmp_path):
    import yaml
    ws = _ws(tmp_path)
    p = ws / "开书进度.yaml"
    prog = yaml.safe_load(p.read_text(encoding="utf-8"))
    d1 = prog["steps"]["1d"]
    assert d1["page_edges"]["status"] == "pending"          # 新书模板自带这一项
    d1["corpus_pins"]["status"] = "done"
    p.write_text(yaml.safe_dump(prog, allow_unicode=True), encoding="utf-8")
    missing, _ = bc.run_check(ws)
    assert any("折口闸" in m for m in missing)
    d1["page_edges"]["status"] = "done"
    p.write_text(yaml.safe_dump(prog, allow_unicode=True), encoding="utf-8")
    missing, _ = bc.run_check(ws)
    assert not any("折口闸" in m for m in missing)
    del d1["page_edges"]                                     # 老进度表：只提示
    p.write_text(yaml.safe_dump(prog, allow_unicode=True), encoding="utf-8")
    missing, notes = bc.run_check(ws)
    assert not any("折口闸" in m for m in missing) and any("折口闸" in n for n in notes)


def test_no_reference_book_needs_m2_m3(tmp_path):
    """第二节写了「无整理本」：体检单里没有 M2／M3 结论就报缺项；写全了过；有整理本的册不查。"""
    f = tmp_path / "体检单-x.md"
    f.write_text("## 二、参校本与页表对位\n无整理本\n", encoding="utf-8")
    miss = bc._no_reference_exit(f, bc._split_sections(f.read_text(encoding="utf-8")))
    assert len(miss) == 2 and any("M3" in m for m in miss) and any("M2" in m for m in miss)
    f.write_text("## 二、参校本与页表对位\n无整理本\n## 机检\nM3 偏离 0.4%，逐列看图未解释偏离 0。M2 ≥0.9 18 格看图真错 0。\n", encoding="utf-8")
    assert bc._no_reference_exit(f, bc._split_sections(f.read_text(encoding="utf-8"))) == []
    f.write_text("## 二、参校本与页表对位\n整理本 12 万字\n", encoding="utf-8")
    assert bc._no_reference_exit(f, bc._split_sections(f.read_text(encoding="utf-8"))) == []


def test_page_edges_coverage_notes(tmp_path):
    ws = _ws(tmp_path)
    p = ws / "开书进度.yaml"
    t = p.read_text(encoding="utf-8")
    base = t.replace("corpus_pins: {status: pending", "corpus_pins: {status: done") if "corpus_pins: {status: pending" in t else t
    for cov, want in ((None, "没写 coverage"), (0.5, "覆盖不足")):
        txt = base.replace("page_edges: {status: pending, coverage: null", f"page_edges: {{status: done, coverage: {'null' if cov is None else cov}")
        p.write_text(txt, encoding="utf-8")
        _, notes = bc.run_check(ws)
        assert any(want in n for n in notes), (cov, notes)
