# -*- coding: utf-8 -*-
import importlib.util
from pathlib import Path

_p = Path(__file__).resolve().parent.parent / "scripts" / "changelog_collect.py"
_s = importlib.util.spec_from_file_location("changelog_collect", _p)
C = importlib.util.module_from_spec(_s)
_s.loader.exec_module(C)

BASE = "# Changelog\n\n## [未发版]\n\n- PATCH：旧行\n\n## [0.7.1] - 2026-12-01\n\n- PATCH：老版\n"


def test_merge_appends_inside_unreleased_only():
    out = C.merge(BASE, ["- PATCH：新A\n", "- PATCH：新B\n- PATCH：新C"])
    i, j = out.index("## [未发版]"), out.index("## [0.7.1]")
    sec = out[i:j]
    assert sec.count("新") == 3 and "旧行" in sec and sec.index("旧行") < sec.index("新A") < sec.index("新C")
    assert out.endswith("老版\n") and out.count("## [0.7.1]") == 1


def test_merge_empty_unreleased():
    out = C.merge("## [未发版]\n\n## [0.7.1] - x\n", ["- PATCH：新"])
    assert out.index("新") < out.index("## [0.7.1]")


def test_write_removes_fragments_keeps_readme(tmp_path):
    (tmp_path / "CHANGELOG.md").write_text(BASE, encoding="utf-8")
    d = tmp_path / "changelog.d"
    d.mkdir()
    (d / "README.md").write_text("说明", encoding="utf-8")
    (d / "1.md").write_text("- PATCH：一", encoding="utf-8")
    (d / "2.md").write_text("- PATCH：二", encoding="utf-8")
    assert C.main(["--root", str(tmp_path)]) == 0                      # 预览不改
    assert (d / "1.md").exists()
    assert C.main(["--write", "--root", str(tmp_path)]) == 0
    assert not (d / "1.md").exists() and (d / "README.md").exists()
    t = (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8")
    assert t.index("一") < t.index("二") < t.index("## [0.7.1]")
