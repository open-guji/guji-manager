"""`guji ref-accuracy` / `guji_manager.ref_accuracy` 单元测试与真实案例回归测试集。"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from guji_manager import cli as gm_cli
from guji_manager import commands, steps
from guji_manager.ref_accuracy import (
    CJK_RE,
    build_variant_graph,
    classify_substitution,
    detect_skipped_slot,
    load_book_default,
    load_ref_txt,
    ngram_consensus_check,
    render_markdown,
    run_comparison,
)
from guji_manager.ref_accuracy.cli import main as ref_acc_main

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "ref_accuracy" / "cases.json"
FIXTURES = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def _write_char_json(book_dir: Path, vol: str, page: int, col: int, cells: list[tuple[str, str]]) -> Path:
    book_dir.mkdir(parents=True, exist_ok=True)
    p = book_dir / f"{vol}.char.json"
    data = {
        "volume": int(vol),
        "pages": [
            {
                "page": page,
                "columns": [
                    {
                        "col": col,
                        "cells": [{"a": a, "u": i + 1, "c": ch} for i, (a, ch) in enumerate(cells)],
                    }
                ],
            }
        ],
    }
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def _write_ref_md(ref_dir: Path, vol: str, text: str) -> Path:
    ref_dir.mkdir(parents=True, exist_ok=True)
    p = ref_dir / f"{vol.zfill(3)}.md"
    p.write_text(f"## 卷{int(vol)}\n{text}\n", encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# 1. 命令注册与路由
# ---------------------------------------------------------------------------

def test_command_registered_in_guji_and_guji_manager():
    assert "ref-accuracy" in steps.PASSTHROUGH
    assert "ref-accuracy" in commands.COMMANDS
    assert steps.STEP_OF["ref-accuracy"] == "feedback"
    assert steps.route(["feedback", "ref-accuracy", "--help"]) == ["ref-accuracy", "--help"]


def test_guji_manager_dispatches_ref_accuracy(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    bdir = tmp_path / "default"
    rdir = tmp_path / "ref1"
    _write_char_json(bdir, "27", 137, 3, [("137:3:4", "堯"), ("137:3:5", "舜"), ("137:3:7", "代")])
    _write_ref_md(rdir, "27", "堯舜二代")
    out_json = tmp_path / "out.json"
    out_md = tmp_path / "out.md"

    rc = gm_cli.main([
        "ref-accuracy",
        "--book-title", "四库测试",
        "--book-dir", str(bdir),
        "--ref", f"迪志={rdir}",
        "--out-json", str(out_json),
        "--out-md", str(out_md),
    ])
    assert rc == 0
    assert out_json.exists() and out_md.exists()
    assert "OK: 1 refs compared" in capsys.readouterr().out
    md = out_md.read_text(encoding="utf-8")
    assert "{{" not in md and "}}" not in md


# ---------------------------------------------------------------------------
# 2. 正则覆盖（含 CJK Ext-J 与三占位符）
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ch", ["字", "𩔖", "𡬶", "𤰞", "𲯁", "𲝳", "𲛨", "𲨹", "\ue001", "□", "▣", "〓"])
def test_cjk_re_preserves_ext_j_pua_and_placeholders(ch: str):
    assert CJK_RE.fullmatch(ch), f"CJK_RE missed {ch!r} U+{ord(ch):04X}"


@pytest.mark.parametrize("ch", ["，", "。", " ", "\n", "a", "1", "｜"])
def test_cjk_re_excludes_punctuation_and_ascii(ch: str):
    assert not CJK_RE.fullmatch(ch)


# ---------------------------------------------------------------------------
# 3. 逐对四分类回归（50+ 真实字对，含 gm 内置非异体与补充异体表）
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("case", FIXTURES["substitution_cases"], ids=lambda c: c["id"])
def test_substitution_classification_cases(case: dict):
    adj, non_vars = build_variant_graph(use_gm_dicts=True)
    got = classify_substitution(case["a"], case["b"], adj, non_vars, ccs=[])
    assert got == case["expected"], f"{case['id']} ({case['note']}): got {got}, expected {case['expected']}"


def test_no_gm_dicts_flag_isolates_graph():
    adj_with, non_with = build_variant_graph(use_gm_dicts=True)
    adj_no, non_no = build_variant_graph(use_gm_dicts=False)
    assert frozenset(("刻", "克")) in non_with
    assert frozenset(("刻", "克")) not in non_no
    assert "鐡" in adj_with.get("鐵", set())
    assert "鐡" not in adj_no.get("鐵", set())


def test_unihan_and_ledger_and_custom_json(tmp_path: Path):
    unihan = tmp_path / "Unihan_Variants.txt"
    unihan.write_text(
        "# comment\n"
        "U+4E00\tkSemanticVariant\tU+58F9<kMatthews\n"
        "U+5165\tkSemanticVariant\tU+4EBA\n",  # 入/人 必须被 non_vars 拦截
        encoding="utf-8",
    )
    ledger = tmp_path / "ledger.json"
    ledger.write_text(json.dumps({"groups": {"g1": {"members": ["甲", "乙"]}}}, ensure_ascii=False), encoding="utf-8")
    non_var = tmp_path / "non_var.json"
    non_var.write_text(json.dumps({"pairs": [{"pair": "甲乙"}]}, ensure_ascii=False), encoding="utf-8")
    extra_var = tmp_path / "extra_var.json"
    extra_var.write_text(json.dumps([["丙", "丁"]], ensure_ascii=False), encoding="utf-8")

    adj, non_vars = build_variant_graph(unihan, ledger, non_var, extra_var, use_gm_dicts=False)
    assert classify_substitution("一", "壹", adj, non_vars, []) == "VARIANT"
    assert classify_substitution("入", "人", adj, non_vars, []) == "TYPO_OR_TEXT_DIFF"
    assert classify_substitution("甲", "乙", adj, non_vars, []) == "TYPO_OR_TEXT_DIFF"
    assert classify_substitution("丙", "丁", adj, non_vars, []) == "VARIANT"


# ---------------------------------------------------------------------------
# 4. 跳空槽位检测边界
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("prev_a,next_a,expected", [
    ("27:137:3:5", "27:137:3:7", "27:137:3:6"),
    ("48:228:8:11", "48:228:8:13", "48:228:8:12"),
    ("10:1:1:10", "10:1:1:13", "10:1:1:11..12"),
    ("10:1:1:5", "10:1:1:6", ""),
    ("10:1:1:21", "10:1:2:1", ""),        # 换列不算跳空
    ("10:1:21:21", "10:2:1:1", ""),       # 换页不算跳空
    ("19:158:3:17a", "19:158:3:17b", ""), # 同格双行小注不算跳空
    ("19:158:3:18a", "19:158:3:17b", ""), # 逆序小注不算跳空
    ("", "27:137:3:7", ""),
    ("27:137:3:5", "", ""),
])
def test_detect_skipped_slot(prev_a: str, next_a: str, expected: str):
    assert detect_skipped_slot(prev_a, next_a) == expected


# ---------------------------------------------------------------------------
# 5. 短文本真实案例端到端回归（fixture 驱动）
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("sc", FIXTURES["snippet_scenarios"], ids=lambda s: s["id"])
def test_snippet_scenarios(tmp_path: Path, sc: dict):
    bdir = tmp_path / "default"
    _write_char_json(bdir, sc["vol"], sc["page"], sc["col"], [tuple(x) for x in sc["cells"]])

    refs: list[tuple[str, Path]] = []
    for i, (rname, rtext) in enumerate(sc["refs"].items()):
        rdir = tmp_path / f"ref_{i}"
        _write_ref_md(rdir, sc["vol"], rtext)
        refs.append((rname, rdir))

    res, def_vols = run_comparison(sc["id"], bdir, refs, ngram_check=True)
    exp = sc["expect"]
    r0 = res["reports"][0]
    r1 = res["reports"][1] if len(res["reports"]) > 1 else None
    ic = res["indel_consensus"]

    if "ins_1_exact_consensus_total" in exp:
        assert ic["ins_1"]["exact_consensus_total"] == exp["ins_1_exact_consensus_total"]
    if "ins_1_same_pos_diff_text_total" in exp:
        assert ic["ins_1"]["same_pos_diff_text_total"] == exp["ins_1_same_pos_diff_text_total"]
    if "ins_1_skipped_slot_single_total" in exp:
        assert ic["ins_1"]["skipped_slot_single_total"] == exp["ins_1_skipped_slot_single_total"]
    if "ins_1_skipped_slot" in exp:
        items = ic["ins_1"]["exact_consensus_items"] + ic["ins_1"]["skipped_slot_single_items"]
        assert items, "expected ins_1 item"
        assert items[0]["skipped_slot"] == exp["ins_1_skipped_slot"]
    if "ins_1_char" in exp:
        items = ic["ins_1"]["exact_consensus_items"] + ic["ins_1"]["skipped_slot_single_items"]
        assert exp["ins_1_char"] in items[0]["ref_texts"].values()
    if "del_1_exact_consensus_total" in exp:
        assert ic["del_1"]["exact_consensus_total"] == exp["del_1_exact_consensus_total"]
    if "del_1_char" in exp:
        assert ic["del_1"]["exact_consensus_items"][0]["def_text"] == exp["del_1_char"]
    if "del_1_addr" in exp:
        assert ic["del_1"]["exact_consensus_items"][0]["addr"] == exp["del_1_addr"]
    if "multi_rep_exact_consensus_total" in exp:
        assert ic["multi_rep"]["exact_consensus_total"] == exp["multi_rep_exact_consensus_total"]

    if "dz_ins_1" in exp:
        assert r0["ins_1"] == exp["dz_ins_1"]
    if "ws_ins_1" in exp and r1:
        assert r1["ins_1"] == exp["ws_ins_1"]
    if "dz_typo" in exp:
        assert r0["categories"].get("TYPO_OR_TEXT_DIFF", 0) == exp["dz_typo"]
    if "dz_jys" in exp:
        assert r0["categories"].get("JI_YI_SI", 0) == exp["dz_jys"]
    if "dz_variant" in exp:
        assert r0["categories"].get("VARIANT", 0) == exp["dz_variant"]
    if "dz_unicode_missing" in exp:
        assert r0["categories"].get("UNICODE_MISSING", 0) == exp["dz_unicode_missing"]
    if "ws_exact_match_rate" in exp and r1:
        assert r1["exact_match_rate"] == pytest.approx(exp["ws_exact_match_rate"])

    # 报告渲染无残留模板占位符
    md = render_markdown(sc["id"], def_vols, res["reports"], res["ngram_check"], ic)
    assert not re.search(r"\{\{[A-Z0-9_]+\}\}", md)
    if exp.get("ins_1_skipped_slot"):
        assert exp["ins_1_skipped_slot"] in md
        assert "高（跳空" in md


# ---------------------------------------------------------------------------
# 6. 多册单文件 .txt 切分、--vol 过滤、对称 4-gram 检验
# ---------------------------------------------------------------------------

def test_load_ref_txt_and_vol_filter(tmp_path: Path):
    bdir = tmp_path / "default"
    v1 = "欽定四庫全書總目卷一經部易類序言文字足長用作錨點" + "易傳乾坤屯蒙需訟師比小畜履泰否同人大有謙豫隨蠱臨觀"
    v2 = "欽定四庫全書總目卷二經部書類序言文字足長用作錨點" + "堯典舜典大禹謨臯陶謨益稷禹貢甘誓五子之歌胤征湯誓"
    v3 = "欽定四庫全書總目卷三經部詩類序言文字足長用作錨點" + "關雎葛覃卷耳樛木螽斯桃夭兔罝芣苢漢廣汝墳麟之趾"
    for vol, txt in [("01", v1), ("02", v2), ("03", v3)]:
        _write_char_json(bdir, vol, 1, 1, [(f"1:1:{i+1}", ch) for i, ch in enumerate(txt)])

    ref_txt = tmp_path / "whole.txt"
    ref_txt.write_text(f"前言雜訊\n{v1}\n{v2.replace('堯典', '堯𩔖')}\n{v3}\n", encoding="utf-8")

    # --vol 过滤（load_book_default）
    vols, _ = load_book_default(bdir, vol_filter={1, 2})
    assert list(vols.keys()) == ["01", "02"]

    # 单文件多册切分（全 3 册对齐，𩔖 为 類 的异体）
    all_vols, _ = load_book_default(bdir)
    rvols = load_ref_txt(ref_txt, all_vols)
    assert rvols["01"] == v1
    assert "堯𩔖" in rvols["02"]

    # CLI 端到端单文件对比（将 典→𩔖 改为真实 類→𩔖 异体验证分类）
    ref_txt2 = tmp_path / "whole2.txt"
    ref_txt2.write_text(f"前言雜訊\n{v1}\n{v2.replace('書類', '書𩔖')}\n{v3}\n", encoding="utf-8")
    out_json = tmp_path / "r.json"
    out_md = tmp_path / "r.md"
    assert ref_acc_main([
        "--book-title", "三册测试",
        "--book-dir", str(bdir),
        "--ref", f"单文件本={ref_txt2}",
        "--out-json", str(out_json),
        "--out-md", str(out_md),
    ]) == 0
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["vols"] == 3
    assert data["reports"][0]["categories"]["VARIANT"] == 1

    # CLI --vol 过滤（分册目录模式）
    rdir = tmp_path / "refdir"
    _write_ref_md(rdir, "01", v1)
    _write_ref_md(rdir, "02", v2.replace("書類", "書𩔖"))
    _write_ref_md(rdir, "03", v3)
    out_j2 = tmp_path / "r2.json"
    out_m2 = tmp_path / "r2.md"
    assert ref_acc_main([
        "--book-title", "两册过滤测试",
        "--book-dir", str(bdir),
        "--vol", "1,2",
        "--ref", f"分册本={rdir}",
        "--out-json", str(out_j2),
        "--out-md", str(out_m2),
    ]) == 0
    data2 = json.loads(out_j2.read_text(encoding="utf-8"))
    assert data2["vols"] == 2
    assert data2["reports"][0]["categories"]["VARIANT"] == 1


def test_symmetric_ngram_consensus_check():
    # 构造「韋昭曰注」高频出现 10 次，而本版错印 1 处「常昭曰注」
    good = "韋昭曰注"
    bad = "常昭曰注"
    def_vols = {"01": good * 10 + bad}
    idx_bad = len(good) * 10
    dm1 = {("01", idx_bad): ("常", "韋", "常昭曰")}
    dm2 = {("01", idx_bad): ("常", "韋", "常昭曰")}
    ng = ngram_consensus_check(def_vols, [dm1, dm2])
    assert ng["consensus_total"] == 1
    assert ng["strict_def_suspect"] == 1
    assert ng["strict_ref_suspect"] == 0

    # 镜像：本版正确「韋昭曰注」出现 10 次（取中间位保证 4 个 4-gram 覆盖），两家参校错印成「常昭曰注」
    def_vols_ok = {"01": good * 10}
    idx_mid = len(good) * 4
    dm_ref1 = {("01", idx_mid): ("韋", "常", "韋昭曰")}
    dm_ref2 = {("01", idx_mid): ("韋", "常", "韋昭曰")}
    ng_ok = ngram_consensus_check(def_vols_ok, [dm_ref1, dm_ref2])
    assert ng_ok["strict_def_suspect"] == 0
    assert ng_ok["strict_ref_suspect"] == 1
