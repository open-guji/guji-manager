"""3b/3c 抽样验收：按种子可复跑、总体口径、Wilson 上界判定、记 review（不连库、不读真书）。"""
from __future__ import annotations

import json

import pytest

from guji_manager import text_sample as T


def _book(tmp_path, n=400):
    cells = []
    for i in range(n):
        c = {"a": f"1:1:{i}", "u": i + 1, "c": "天地人书"[i % 4]}
        if i % 10 == 0:
            c["lane"] = "a"
        cells.append(c)
    char = {"pages": [{"columns": [{"cells": cells}]}]}
    marks = "，。、；《》「」"
    pun = [{"mark": marks[i % 8], "kind": "point", "pos": "after", "u": i + 1} for i in range(0, n, 2)]
    pun.append({"mark": "\n\n", "kind": "break", "pos": "after", "u": 1})
    types = ["people", "place", "book"]
    ents = [{"id": f"e{i}", "type": types[i % 3], "text": "天地", "u_start": 4 * i + 1, "u_end": 4 * i + 2,
             "target": {"status": "matched" if i % 2 else "new_candidate", **({"entity_id": "x"} if i % 2 else {})}}
            for i in range(60)]
    (tmp_path / "index.json").write_text(json.dumps({"chapters": [{"file": "001"}]}))
    (tmp_path / "001.char.json").write_text(json.dumps(char))
    (tmp_path / "001.punct.json").write_text(json.dumps({"punctuations": pun}))
    (tmp_path / "001.entity.json").write_text(json.dumps({"entities": ents}))
    return char, {"punctuations": pun}, {"entities": ents}


def test_punct_sample_reproducible_and_main_size(tmp_path):
    char, pd, _ = _book(tmp_path)
    a = T.sample_punct(char, pd, 7, n=50)
    b = T.sample_punct(char, pd, 7, n=50)
    assert [r["k"] for r in a] == [r["k"] for r in b]
    assert sum(1 for r in a if not r["extra"]) == 50
    assert all(r["mark"] != "\n\n" for r in a)
    assert [r["k"] for r in a] != [r["k"] for r in T.sample_punct(char, pd, 8, n=50)]
    assert "⟦" in a[0]["ctx"]


def test_stratum_topup_is_extra(tmp_path):
    char, pd, _ = _book(tmp_path)
    rows = T.sample_punct(char, pd, 1, n=5, min_stratum=8)
    for st in T.STRATA:
        assert sum(1 for r in rows if r["stratum"] == st) >= 8
    assert sum(1 for r in rows if not r["extra"]) == 5


def test_entity_per_type(tmp_path):
    char, pd, ed = _book(tmp_path)
    rows = T.sample_entity(char, pd, ed, 3, per_type=10)
    assert {r["type"] for r in rows} == {"people", "place", "book"}
    assert all(sum(1 for r in rows if r["type"] == t) == 10 for t in ("people", "place", "book"))
    only = T.sample_entity(char, pd, ed, 3, per_type=100, status="matched")
    assert all(r["status"] == "matched" for r in only) and all(r["short"] for r in only)


def test_judge_punct_wilson_line():
    rows = [{"序号": i, "层": "句读", "补抽": "0", "结果": "对"} for i in range(200)]
    assert T.judge_punct(rows)["passed"] is True          # 0/200 上界约 1.9%
    rows[0]["结果"] = "错"
    rows[1]["结果"] = "不可接受"
    r = T.judge_punct(rows)
    assert r["err"] == 2 and r["passed"] is True          # 2/200 上界约 3.6%
    for i in range(2, 12):
        rows[i]["结果"] = "错"
    assert T.judge_punct(rows)["passed"] is False         # 12/200 上界 > 5%
    rows[5]["结果"] = ""
    assert T.judge_punct(rows)["pending"] == 1


def test_judge_entity_relaxed_needs_cause():
    def mk(t, k, cause):
        return [{"序号": i, "类型": t, "结果": "错" if i < k else "对", "错因": cause if i < k else "", "不足": "0"}
                for i in range(30)]
    ok = T.judge_entity(mk("people", 1, ""), per_type=30)["types"]["people"]   # 1/30 上界约 16%
    assert ok["passed"] is False
    assert T.judge_entity(mk("place", 3, "同名异地"), per_type=30)["types"]["place"]["passed"] is False
    r = T.judge_entity(mk("people", 0, ""), per_type=30)["types"]["people"]
    assert r["upper95"] < 0.12 and r["passed"] is False       # 0/30 上界 11.4%：30 条不够过 10% 线
    assert T.judge_entity(mk("place", 0, ""), per_type=30)["types"]["place"]["passed"] is True


def test_cli_roundtrip_writes_review(tmp_path):
    _book(tmp_path)
    lst = tmp_path / "l.tsv"
    assert T.cmd("punct", ["sample", str(tmp_path), "001", "--seed", "5", "-n", "40", "-o", str(lst)]) == 0
    meta, rows = T.read_list(lst)
    assert meta["seed"] == "5" and len(rows) >= 40
    for r in rows:
        r["结果"] = "对"
    with open(lst, encoding="utf-8") as f:
        head = [ln for ln in f if ln.startswith("#")]
    import csv
    with open(lst, "w", encoding="utf-8", newline="") as f:
        f.writelines(head)
        w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    assert T.cmd("punct", ["record", str(tmp_path), "001", "--list", str(lst), "--signed-by", "t"]) == 0
    rv = json.loads((tmp_path / "001.punct.json").read_text())["review"]
    assert rv["sample"]["seed"] == "5" and rv["complete"] and rv["result"]["err"] == 0
    assert T.cmd("punct", ["check", str(tmp_path), "001"]) in (0, 1)
    with pytest.raises(SystemExit):
        T.cmd("entity", ["record", str(tmp_path), "001", "--list", str(lst), "--signed-by", "t"])
