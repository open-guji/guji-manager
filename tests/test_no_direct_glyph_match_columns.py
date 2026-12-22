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
