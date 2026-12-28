"""备选切法列：glyph_match 的库首位／候选只能经 ``alt_cut.glyph_match_columns``（或 pick_columns）取，
不许直接读 ``["glyph_match"]["columns"]``／``.get("glyph_match")…get("columns")``（CV3 12-22：已在 4 处各犯一次）。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "guji_manager"
PAT = re.compile(r'\[\s*["\']glyph_match["\']\s*\]\s*\[\s*["\']columns["\']\s*\]|get\(\s*["\']glyph_match["\'][^)]*\)\s*\.get\(\s*["\']columns["\']')
ALLOW = {"alt_cut.py"}


def test_no_direct_glyph_match_columns():
    bad = []
    for f in ROOT.rglob("*.py"):
        if f.name in ALLOW:
            continue
        for i, ln in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if PAT.search(ln) and not ln.lstrip().startswith("#"):
                bad.append(f"{f.relative_to(ROOT)}:{i}")
    assert not bad, "直接读了 glyph_match 的 columns（备选切法列会取到别格）：改用 alt_cut.glyph_match_columns：" + "、".join(bad)


# 读 glyph_match 页文件的模块必须走统一取列（glyph_match_columns／pick_columns／alt_product），否则就是「直接读 columns」或递归扫整个文件，
# 备选切法列上会取到别格（CV3 12-22；collect 的递归读法同此）。cli_close 只列页码不读内容。
READ = re.compile(r'"glyph_match"\s*/|glyph_match/p\*|/ "glyph_match"')
USES = ("glyph_match_columns", "pick_columns", "alt_product")
READ_ALLOW = {"cli_close.py"}


def test_modules_reading_glyph_match_pages_use_alt_aware_columns():
    bad = []
    for f in ROOT.rglob("*.py"):
        if f.name in READ_ALLOW | ALLOW:
            continue
        t = f.read_text(encoding="utf-8")
        if READ.search(t) and not any(u in t for u in USES):
            bad.append(str(f.relative_to(ROOT)))
    assert not bad, "读 glyph_match 页文件却没走备选列取列：" + "、".join(bad)


# cell_shrink 的格（框、patch_key）同理：备选切法列（收尾 alt_cols）要读 `char_index.alt_columns` 那份（cv eval/read_stats.py 同一规则），
# 直接读 `columns` 在这些列上拿到的是主切法同号的邻格，字块图／框会错一格（脉经 3／5 册，MJ 12-24）。
# 读 cell_shrink 页文件的模块必须走统一取列（cell_shrink_columns／pick_columns／read_view…），除非在下表里写明「只看主切法」的理由。
CELL_READ = re.compile(
    r'(?:read|read_raw|_load|load|read_view|_read_view)\([^)\n]*["\']cell_shrink["\']|["\']cell_shrink["\']\s*/|/\s*["\']cell_shrink["\']'
    r'|cell_shrink/p\*|step_dir\([^)]*["\']cell_shrink["\']\)')
CELL_USES = re.compile(r'alt_cols|alt_view|read_view|pick_columns|alt_cut|alt_columns|alt_patch_key|resolve_patch_key|cell_shrink_columns|alt_product')
CELL_MAIN_ONLY = {
    "eval/round_check.py": "行距统计，只看主切法",
    "family_cmd.py": "只查有没有产物文件",
    "feedback/figures.py": "插图页按列字框的并取列的横向范围，主切法",
    "ops/cache_verify.py": "抽查字块缓存在不在，不按格号对字",
    "ops/ledger_vs_pack.py": "终包的格对账里现行格（终包主切法的格号集合，终包没有备选切法这一说；GM2 12-25）",
    "ops/pack_pages.py": "比切分与 cell_shrink 页文件的格数（漏格），主切法对主切法",
    "ops/products_diff.py": "两个包的主切法格逐列对比",
    "review/cell_shrink_rand.py": "旧版抽样（vol01／vol02）",
    "text_pack_gate.py": "书文跟没跟上现行 main 包：比主切法的格位置与切分文件指纹，书文本身只有主切法的格（GM2 12-28）",
    "swap/finish.py": "只对 cell_shrink/p*.json 文件内容取 sha256 作包指纹，不读格（GM2 12-25）",
    "seg_pin_recheck.py": "整列钉对主切法格的检查（钉打在主切法上）",
    "seg_premain.py": "主切法 SHORT／TALL 质检",
}


def test_modules_reading_cell_shrink_cells_use_alt_aware_columns():
    bad = []
    for f in ROOT.rglob("*.py"):
        rel = str(f.relative_to(ROOT))
        if f.name in ALLOW | {"_cv.py"} or rel in CELL_MAIN_ONLY:
            continue
        t = f.read_text(encoding="utf-8")
        if CELL_READ.search(t) and not CELL_USES.search(t):
            bad.append(rel)
    assert not bad, ("读 cell_shrink 页文件却没认备选切法列（改用 alt_cut.cell_shrink_columns／pick_columns，"
                     "或确属只看主切法就登记进 CELL_MAIN_ONLY 并写理由）：" + "、".join(bad))
