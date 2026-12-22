import json, subprocess, sys
from pathlib import Path
import pytest
pytest.importorskip("open_guji_cv", reason="需要 cv")
ROOT = Path(__file__).resolve().parents[1]


def test_recheck_classifies(tmp_path):
    (tmp_path / "l.tsv").write_text("册\tu\t格号\t放行字\n04\t1\t04:1:1:1\t户\n04\t2\t04:1:1:2\t榮\n04\t3\t04:1:1:3\t偏\n04\t9\t04:1:1:4\t偏\n", encoding="utf8")
    (tmp_path / "c.json").write_text(json.dumps({"004": {"cells": [
        {"u": 1, "cell": "04:1:1:1", "machine": "戸", "cands": {"list": ["户", "戸"]}},
        {"u": 2, "cell": "04:1:1:2", "machine": "末", "ref": "未"},
        {"u": 3, "cell": "04:1:1:3", "machine": "徧", "cands": {"list": ["徧", "偏"]}}]}}), encoding="utf8")
    r = subprocess.run([sys.executable, str(ROOT / "tools/dianjiao/release_recheck.py"), "--list", str(tmp_path / "l.tsv"), "--cards", str(tmp_path / "c.json")],
                       capture_output=True, text=True, cwd=ROOT)
    lines = [l.split("\t") for l in r.stdout.strip().splitlines()[1:]]
    assert [(x[1], x[7], x[8]) for x in lines] == [("1", "被拦", "刻形字对或异体"), ("2", "被拦", "不在候选"), ("3", "被拦", "须看图字对"), ("9", "对不上", "")]


def test_ws_filter_alt_union_and_items_dir(tmp_path):
    (tmp_path / "l.tsv").write_text("ws\t册\tu\t格号\t放行字\nA\t04\t1\t04:1:1:1\t刺\nB\t04\t1\t04:1:1:1\t刺\nA\t04\t2\t04:1:1:2\t刺\n", encoding="utf8")
    d = tmp_path / "pend" / "bk"; d.mkdir(parents=True)
    (d / "04.items.jsonl").write_text(
        json.dumps({"u": 1, "ver": 1, "cell": "1:1:1", "doc": {"lib_top": [{"c": "剌"}], "ref": {"c": "刺"}}}, ensure_ascii=False) + "\n" +
        json.dumps({"u": 1, "ver": 2, "cell": "1:1:1", "doc": {"alt": ["剌", "刺", "刾", "㓨"]}}, ensure_ascii=False) + "\n", encoding="utf8")
    r = subprocess.run([sys.executable, str(ROOT / "tools/dianjiao/release_recheck.py"), "--list", str(tmp_path / "l.tsv"), "--items-dir", str(tmp_path / "pend"), "--ws", "A"],
                       capture_output=True, text=True, cwd=ROOT)
    lines = [l.split("\t") for l in r.stdout.strip().splitlines()[1:]]
    assert [(x[1], x[7]) for x in lines] == [("1", "过"), ("2", "对不上")], r.stdout + r.stderr   # B 行被 --ws 滤掉；长候选里的㓨不误拦；u=2 没卡
