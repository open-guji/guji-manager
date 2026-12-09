# -*- coding: utf-8 -*-
"""guji start pins-sample / pins-ingest：同种子重现、读回核对、判读口径。"""
import json

from guji_manager import cli_pins_sample as ps

N = 100


def _table():
    return {"rev": 2, "n_pages": N, "pages": [{"page": i, "sha256": f"{i:02x}" * 32} for i in range(1, N + 1)]}


def _pins():
    return {i: f"H{i:03d}" for i in range(1, N + 1) if i not in (7, 50)}


def _sample(**kw):
    blocks = {"H001": ["甲", "乙"]}
    return ps.build_sample("bk", "009", _table(), _pins(), blocks, seed="s1", **kw)


def _write(d, sample, verdicts=None, patch=None):
    patch = patch or {}
    verdicts = verdicts or {}
    for c in sample["cards"]:
        r = {"page": c["page"], "head": c["pin"]["head"], "sha": c["page_sha256"],
             "verdict": verdicts.get(c["page"], "ok")}
        r.update(patch.get(c["page"], {}))
        (d / f"p{c['page']}.json").write_text(json.dumps(r), encoding="utf-8")


def test_same_seed_same_sample_and_30_pages():
    a, b = _sample(), _sample()
    assert a == b and a["n_sample"] == 30 and a["schema"] == ps.SCHEMA
    assert a["pages_without_pin"] == [7, 50] and a["n_pinned_pages"] == 98
    assert all(c["page"] not in (7, 50) for c in a["cards"])
    assert ps.build_sample("bk", "009", _table(), _pins(), {}, seed="s2")["cards"] != a["cards"]
    c = next(c for c in a["cards"] if c["page"] == 1) if any(c["page"] == 1 for c in a["cards"]) else None
    assert c is None or c["ref_text"] == ["甲", "乙"]


def test_default_seed_contains_book_vol_date():
    import datetime
    assert ps.default_seed("bk", "009", datetime.date(2026, 12, 6)) == "gm1-pagepins-bk-009-20261206"


def test_load_pins_and_blocks(tmp_path):
    f = tmp_path / "page_pins.jsonl"
    f.write_text('{"book":"009","page":1,"head":"A"}\n{"book":"010","page":1,"head":"B"}\n{"book":9,"page":2,"head":"C"}\n')
    assert ps.load_pins(f, "009") == {1: "A", 2: "C"}  # 整数册号 9 也认作 009
    t = tmp_path / "t.txt"
    t.write_text("#@ A x\n甲\n\n乙\n#@ B\n丙\n", encoding="utf-8")
    assert ps.load_blocks(t) == {"A": ["甲", "乙"], "B": ["丙"]}


def test_ingest_clean_pass(tmp_path):
    s = _sample(); _write(tmp_path, s)
    rep = ps.ingest(s, ps.load_results(tmp_path))
    assert rep["problems"] == [] and rep["counts"]["ok"] == 30
    assert rep["judge"]["action"] == "通过" and rep["judge"]["upper95"] == 0.1


def test_ingest_bad_pages_need_full_review(tmp_path):
    s = _sample(); p = s["cards"][0]["page"]; q = s["cards"][1]["page"]
    _write(tmp_path, s, {p: "bad", q: "看不清"})
    rep = ps.ingest(s, ps.load_results(tmp_path))
    assert rep["problems"] == [] and rep["bad_pages"] == [p] and rep["counts"]["unclear"] == 1
    assert rep["judge"]["action"] == "整册全量复核" and rep["judge"]["k_estimate"] == round(98 / 60, 1)


def test_ingest_detects_mismatch_missing_extra(tmp_path):
    s = _sample(); a, b, c = (x["page"] for x in s["cards"][:3])
    _write(tmp_path, s, patch={a: {"sha": "00" * 32}, b: {"head": "ZZZ"}, c: {"verdict": "?"}})
    (tmp_path / f"p{c}.json").write_text(json.dumps({"page": c, "head": s["cards"][2]["pin"]["head"],
                                                     "sha": s["cards"][2]["page_sha256"], "verdict": "?"}))
    (tmp_path / f"p{s['cards'][3]['page']}.json").unlink()
    (tmp_path / "p999.json").write_text(json.dumps({"page": 999, "verdict": "ok"}))
    txt = "\n".join(ps.ingest(s, ps.load_results(tmp_path))["problems"])
    for want in ("sha 不一致", "head 不一致", "verdict 取值不认识", "样本有、读回缺", "多出"):
        assert want in txt


def test_cli_exit_codes(tmp_path, capsys):
    import argparse
    s = _sample(); sp = tmp_path / "s.json"; sp.write_text(json.dumps(s))
    rd = tmp_path / "r"; rd.mkdir(); _write(rd, s)
    args = argparse.Namespace(sample=str(sp), results=str(rd), json=False)
    assert ps.cmd_pins_ingest(args) == 0
    _write(rd, s, {s["cards"][0]["page"]: "错"})
    assert ps.cmd_pins_ingest(args) == 2
    (rd / f"p{s['cards'][1]['page']}.json").unlink()
    assert ps.cmd_pins_ingest(args) == 1
    assert "读回与样本不一致" in capsys.readouterr().out


def test_registered_in_start_step():
    from guji_manager.steps import STEPS
    assert {"pins-sample", "pins-ingest"} <= set(STEPS["start"][2])
    assert set(ps.COMMANDS) == {"pins-sample", "pins-ingest"}
