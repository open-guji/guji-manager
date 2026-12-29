"""换包前漏标检查（GM2 12-28，汉书 14 的教训）：同 book-text check_punct_coverage 口径；带得过来就带，带不过来记待补不拦。"""
import json
import shutil
import os
from pathlib import Path

import pytest

from guji_manager.swap.booktext import punct_cover_check

SCRIPT = Path("/root/land-web/book-text/scripts/check_punct_coverage.py")
pytestmark = pytest.mark.skipif(not os.access(SCRIPT, os.R_OK), reason="本机没有 book-text 检查脚本")   # CI 上 /root 读不了，exists() 会抛 PermissionError


def _char(pages, start_u=1):
    u = start_u
    out = []
    for p, n in pages:
        cells = []
        for i in range(1, n + 1):
            cells.append({"a": f"{p}:1:{i}", "c": "字", "u": u})
            u += 1
        out.append({"page": p, "columns": [{"cells": cells}]})
    return {"pages": out}


def _wt(tmp_path, new_char, punct):
    v = tmp_path / "Book" / "x" / "default"
    v.mkdir(parents=True)
    (tmp_path / "scripts").mkdir()
    shutil.copy(SCRIPT, tmp_path / "scripts" / SCRIPT.name)
    (v / "14.char.json").write_text(json.dumps(new_char), encoding="utf-8")
    (v / "14.punct.json").write_text(json.dumps({"punctuations": punct}), encoding="utf-8")
    (v / "14.entity.json").write_text(json.dumps({"entities": []}), encoding="utf-8")
    return v


def _marks(us):
    return [{"mark": "。", "kind": "end", "pos": "after", "anchor": f"1:1:{u}", "u": u} for u in us]


def test_unmarked_long_run_is_reported_and_recorded_as_pending(tmp_path):
    new = _char([(1, 30), (2, 130), (3, 30)])
    v = _wt(tmp_path, new, _marks([5]))
    r = punct_cover_check(tmp_path, v, "14", new, {"punctuations": _marks([5])})
    assert r["runs"] and 2 in r["pending"] and 3 in r["pending"]            # 连续 ≥120 字没标点
    t = (tmp_path / "scripts" / "punct_pending.tsv").read_text(encoding="utf-8")
    assert "default/14\t2\t" in t
    r2 = punct_cover_check(tmp_path, v, "14", new, None)                  # 再跑：待补页已登记，检查把它们当已标，不再报、不重复记
    assert r2["runs"] == [] and (tmp_path / "scripts" / "punct_pending.tsv").read_text(encoding="utf-8") == t


def test_marks_carried_over_from_old_text_by_char_alignment(tmp_path):
    new = _char([(1, 260)], start_u=1000)                     # 新书文：u 全换了
    old = _char([(1, 260)], start_u=1)
    old_p = {"punctuations": [{"mark": "。", "kind": "end", "pos": "after", "anchor": f"1:1:{i}", "u": i} for i in (60, 130, 200)]}
    v = _wt(tmp_path, new, [])
    r = punct_cover_check(tmp_path, v, "14", old, old_p)
    assert r["carried"] == 3 and r["runs"] == [] and r["pending"] == []
    got = json.loads((v / "14.punct.json").read_text(encoding="utf-8"))["punctuations"]
    assert {m["u"] for m in got} == {1059, 1129, 1199}


def test_normal_volume_reports_nothing(tmp_path):
    new = _char([(1, 40)])
    v = _wt(tmp_path, new, _marks([10]))
    assert punct_cover_check(tmp_path, v, "14", new, None) == {"runs": [], "carried": 0, "pending": [], "note": ""}
    assert not (tmp_path / "scripts" / "punct_pending.tsv").exists()


def test_no_check_script_is_silent(tmp_path):
    new = _char([(1, 400)])
    v = _wt(tmp_path, new, [])
    (tmp_path / "scripts" / SCRIPT.name).unlink()
    assert punct_cover_check(tmp_path, v, "14", new, None)["runs"] == []
