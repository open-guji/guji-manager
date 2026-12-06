"""诊断建议→写册 yaml：建议内容、文本追加、拒绝覆盖、合并核对。"""
import json

import pytest
import yaml

from guji_manager import suggest


def _r(reason, i, **kw):
    return {"vol": "001", "cell": f"{i % 3 + 1}:1:{i}", "pending_reason": reason, "conc": "零散", **kw}


def test_suggest_symbol_patch_and_sample():
    rows = [_r("ref_gap", i, top="○") for i in range(10)] + [_r("ref_gap", i, top="之") for i in range(2)]
    rows += [_r("near_form_guard", i, ref="天", top="大") for i in range(40)]
    rows += [_r("hard_pair", i) for i in range(5)]
    sg = {d["sig"]: d for d in suggest.suggest(rows)}
    p = sg["整理本空位、图上是符号"]
    assert (p["kind"], p["step"], p["key"], p["value"], p["from_step"]) == ("patch", "seed_admit", "symbol_ref_blank", "○", "seed_admit")
    assert sg["异体／形近字对多"]["kind"] == "sample" and "天/大" in sg["异体／形近字对多"]["candidates"][0]
    assert all(d["tier"] != "C" for d in sg.values())
    assert sorted(d["id"] for d in sg.values()) == list(range(1, len(sg) + 1))


P = {"step": "seed_admit", "key": "symbol_ref_blank", "value": "○", "kind": "patch", "from_step": "seed_admit"}


@pytest.mark.parametrize("text", [
    "id: 01\nvolume: 1\n",
    "id: 01\nparams:\n  other:\n    a: 1\n",
    "id: 01\nparams:\n  seed_admit:\n    x: true\nfreeze:\n  at: 1\n",
])
def test_apply_text_keeps_rest_and_merges(text):
    after = suggest.apply_text(text, [P])
    suggest.verify_merge(text, after, [P])
    assert after.startswith(text.rstrip("\n").split("\n")[0])
    assert yaml.safe_load(after)["params"]["seed_admit"]["symbol_ref_blank"] == "○"


def test_apply_refuses_existing_key():
    with pytest.raises(ValueError):
        suggest.apply_text("params:\n  seed_admit:\n    symbol_ref_blank: \"●\"\n", [P])


def test_cli_roundtrip(tmp_path):
    cells = tmp_path / "cells.tsv"
    cols = ["vol", "cell", "pending_reason", "kind", "ref", "top", "tok"]
    rows = [_r("ref_gap", i, top="○", kind="body", ref="", tok="") for i in range(10)]
    cells.write_text("\n".join(["\t".join(cols)] + ["\t".join(str(r[c]) for c in cols) for r in rows]) + "\n", encoding="utf-8")
    assert suggest.main(["--cells", str(cells), "--out", str(tmp_path)]) == 0
    sug = json.loads((tmp_path / "suggestions.json").read_text(encoding="utf-8"))
    y = tmp_path / "b.yaml"
    y.write_text("id: 01\n", encoding="utf-8")
    assert suggest.main(["--suggestions", str(tmp_path / "suggestions.json"), "--apply", str(y), "--accept", str(sug[0]["id"])]) == 0
    assert yaml.safe_load(y.read_text(encoding="utf-8"))["params"]["seed_admit"]["symbol_ref_blank"] == "○"


def test_t7_extra_signals_cover_pending_bulk():
    body = [_r("ref_gap", i, ref="童", top="童") for i in range(9)] + [_r("hard_pair", i, ref="已", top="已") for i in range(3)]
    body += [_r("lib_missing", i, ref="傳", top="傅") for i in range(5)] + [_r("lib_sparse_dissent", i, ref="冀", top="志") for i in range(4)]
    body += [_r("seg_defect", i, ref="a", top="b") for i in range(60)]
    nb = [_r("lib_sparse_dissent", i, kind="roster", conc="整页", cell=f"53:1:{i}") for i in range(12)]
    sg = {d["sig"]: d for d in suggest.suggest(body, nonbody=nb)}
    assert sg["三者同字仍待审"]["n"] == 12 and sg["三者同字仍待审"]["by_reason"]["ref_gap"] == 9
    assert sg["刻例太少（缺样本）"]["n"] == 9 and sg["刻例太少（缺样本）"]["n_chars"] == 2
    assert sg["非正文页待审"]["pages"] == ["53"]
    assert all(d["kind"] == "action" for k, d in sg.items() if k in ("三者同字仍待审", "刻例太少（缺样本）", "非正文页待审"))
    assert "三者同字仍待审" not in {d["sig"] for d in suggest.suggest(body[:2])}


def test_cli_nonbody_rows_feed_nonbody_signal(tmp_path):
    cols = ["vol", "cell", "pending_reason", "kind", "ref", "top", "tok", "conc"]
    rows = [_r("lib_sparse_dissent", i, kind="roster", ref="冀", top="冀", tok="", conc="整页", cell=f"53:1:{i}") for i in range(11)]
    cells = tmp_path / "cells.tsv"
    cells.write_text("\n".join(["\t".join(cols)] + ["\t".join(str(r[c]) for c in cols) for r in rows]) + "\n", encoding="utf-8")
    assert suggest.main(["--cells", str(cells), "--out", str(tmp_path)]) == 0
    assert "非正文页待审" in (tmp_path / "suggestions.md").read_text(encoding="utf-8")
