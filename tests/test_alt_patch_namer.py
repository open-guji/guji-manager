"""人看的图（码位定夺页、快审页、字符复核页）按收尾 alt_cols 认备选切法列；读不到产物就不出图。"""
import json
from pathlib import Path

import pytest

from guji_manager.alt_cut import AltUnknown, PatchNamer


def _alt_book(prod: Path, book: str, page: int, cols):
    d = prod / book / "char_decide"
    d.mkdir(parents=True)
    (d / f"p{page:04d}.json").write_text(json.dumps({"char_decide": {"columns": [], "alt_cols": {str(c): "a1" for c in cols}}}), encoding="utf-8")


def test_namer_requires_products(tmp_path):
    with pytest.raises(AltUnknown):
        PatchNamer(None).name("b:7:2:1")
    with pytest.raises(AltUnknown):
        PatchNamer(tmp_path).name("b:7:2:1")          # 没有这册的产物目录


def test_namer_non_alt_book_same_as_main(tmp_path):
    (tmp_path / "b").mkdir()
    n = PatchNamer(tmp_path)
    assert n.name("b:7:2:1") == "p0007c02s1.png"
    assert n.name("b:7:2:1a") == "p0007c02s1a.png"


def test_namer_alt_book_uses_alt_key(tmp_path):
    _alt_book(tmp_path, "m", 7, [2])
    n = PatchNamer(tmp_path)
    assert n.name("m:7:2:1") == "p0007c02s1alt.png"
    assert n.name("m:7:3:1") == "p0007c03s1.png"      # 非备选列照旧
    assert n.name("m:8:2:1") == "p0008c02s1.png"      # 别的页照旧


def test_triage_patch_path_alt(tmp_path):
    from guji_manager.review_triage.cells import namer_for, patch_path
    _alt_book(tmp_path / "products", "m", 7, [2])
    cache = tmp_path / "cache"
    nm = namer_for(cache, "cache")
    assert patch_path(cache, "m:7:2:1", "cache", nm).name == "p0007c02s1alt.png"
    with pytest.raises(AltUnknown):
        namer_for(cache, "flat")                      # 导出包没给 --products：不出图


def test_char_review_sheet_uses_alt_namer():
    """char_review.cmd_sheet 的图名一律过 PatchNamer（备选切法列带 alt 后缀），不再用格号直拼的 patch_name。"""
    import inspect
    from guji_manager.review_pages import char_review as cr
    src = inspect.getsource(cr.cmd_sheet)
    assert "PatchNamer" in src and "patch_name(" not in src
