import json, subprocess, sys
from pathlib import Path
import pytest
pytest.importorskip("open_guji_cv", reason="需要 cv")
ROOT = Path(__file__).resolve().parents[1]


def test_recheck_classifies(tmp_path):
    (tmp_path / "l.tsv").write_text("册\tu\t格号\t放行字\n04\t1\t04:1:1:1\t户\n04\t2\t04:1:1:2\t榮\n04\t3\t04:1:1:3\t大\n04\t9\t04:1:1:4\t大\n", encoding="utf8")
    (tmp_path / "c.json").write_text(json.dumps({"004": {"cells": [
        {"u": 1, "cell": "04:1:1:1", "machine": "戸", "cands": {"list": ["户", "戸"]}},
        {"u": 2, "cell": "04:1:1:2", "machine": "末", "ref": "未"},
        {"u": 3, "cell": "04:1:1:3", "machine": "太", "cands": {"list": ["太", "大"]}}]}}), encoding="utf8")
    r = subprocess.run([sys.executable, str(ROOT / "tools/dianjiao/release_recheck.py"), "--list", str(tmp_path / "l.tsv"), "--cards", str(tmp_path / "c.json")],
                       capture_output=True, text=True, cwd=ROOT)
    lines = [l.split("\t") for l in r.stdout.strip().splitlines()[1:]]
    assert [(x[1], x[7], x[8]) for x in lines] == [("1", "被拦", "刻形字对或异体"), ("2", "被拦", "不在候选"), ("3", "被拦", "须看图字对"), ("9", "对不上", "")]
