# -*- coding: utf-8 -*-
"""共享刻例库停用名单：来源书撤掉／改标的刻例不再借出（2027-01-01）。不连网，数据自己造。"""
import json

import pytest

from guji_manager.datastore import workcopy as wc
from guji_manager.ops import glyphlib_retired as gr


def _dump(p, rows):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def _store(d, chars, evictions=()):
    _dump(d / "exemplars.jsonl", [{"instance_id": i, "char": c} for i, c in chars.items()])
    _dump(d / "admissions.jsonl", [{"instance_id": i, "provenance": "human"} for i in chars])
    _dump(d / "instances" / "a.jsonl", [{"instance_id": i} for i in chars])
    _dump(d / "evictions.jsonl", [{"instance_id": i, "reason": r} for i, r in evictions])
    return d


def _ids(p):
    return [json.loads(x)["instance_id"] for x in p.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("src, reason, stop", [
    ("太", None, False),                                   # 来源还在、字没变
    ("大", None, True),                                    # 改标
    (None, "只退样本 批甲", True),
    (None, "只退样本 批乙 停参照", True),
    (None, "cv3-pause-sj8-1225 史記8停参照", True),
    (None, "withdrawn:evt_x", True),
    (None, "rekey:r:by-admission:rekey->v2:13:82:3:7a", False),   # 只换格号，图和字还对
    (None, "park: 05:161 swap", False),
    (None, None, False),                                   # 找不到但没有撤的记录
])
def test_classify(src, reason, stop):
    assert bool(gr.classify("太", src, reason)) is stop


def test_collect_takes_last_eviction_and_own_source_only(tmp_path):
    lib = _store(tmp_path / "lib", {"A:v2:1": "太", "A:v2:2": "木", "B:v2:1": "王"})
    a = _store(tmp_path / "a", {}, [("v2:1", "rekey:x"), ("v2:1", "只退样本 甲"), ("v2:2", "只退样本 甲"), ("v2:2", "rekey:x")])
    assert [r["instance_id"] for r in gr.collect(lib, {"A": a})] == ["A:v2:1"]
    with pytest.raises(FileNotFoundError):
        gr.collect(lib, {"B": tmp_path / "没有"})


def test_apply_removes_rows_and_is_idempotent(tmp_path):
    lib = _store(tmp_path / "lib", {"A:v2:1": "太", "A:v2:2": "木"})
    one = gr.apply(lib, {"A:v2:1": {}})
    assert one["removed"] == 1 and gr.applied(lib) == one["digest"] != ""
    for f in ("exemplars.jsonl", "admissions.jsonl", "instances/a.jsonl"):
        assert _ids(lib / f) == ["A:v2:2"]
    assert gr.apply(lib, {"A:v2:1": {}})["skipped"]


def test_write_load_roundtrip_and_bad_list(tmp_path):
    p = tmp_path / "l.tsv"
    assert gr.load(p) == {}
    rows = [{"instance_id": "A:v2:2", "char": "木", "reason": "r"}, {"instance_id": "A:v2:1", "char": "太", "reason": "r"}]
    assert gr.write(rows, batch="b", date="2027-01-01", path=p) == 2 and gr.write(rows, batch="c", date="x", path=p) == 0
    assert list(gr.load(p)) == ["A:v2:1", "A:v2:2"] and gr.load(p)["A:v2:1"]["batch"] == "b"
    p.write_text("坏表头\n", encoding="utf-8")
    with pytest.raises(ValueError):
        gr.load(p)


def test_shipped_list_is_valid():
    """随包的名单读得进、不含只换格号的原因。"""
    rows = gr.load()
    assert rows and not [r for r in rows.values() if "rekey" in r["reason"] or "park:" in r["reason"]]


def test_borrow_stores_applies_list_and_signature_follows(tmp_path, monkeypatch):
    """借共享库：副本剔掉名单里的；名单变（含删行）→ 签名变、整份重拉后按新名单剔。"""
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path / "home"))
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "workspace.yaml").write_text("glyph_lib:\n  borrow: [{from: glyphlib-t-v1}]\n", encoding="utf-8")
    (ws / ".central.json").write_text(json.dumps({"ws": "own", "branch": "main"}), encoding="utf-8")
    root = wc.borrowed_root("glyphlib-t-v1", "main")
    pulls = []

    def fake(src, name, branch, prefixes, *, cache=None, bucket="main"):
        st = root / wc.BORROW_STATE
        if not st.exists():
            pulls.append(name)
            import shutil
            shutil.rmtree(root, ignore_errors=True)
            _store(root / wc.GS, {"A:v2:1": "太", "A:v2:2": "木"})
            st.write_text("{}", encoding="utf-8")
        return 7, True

    monkeypatch.setattr(wc, "readonly_copy", fake)
    retired = {}
    monkeypatch.setattr(gr, "load", lambda path=None: retired)
    ex = root / wc.GS / "exemplars.jsonl"
    assert wc.borrow_stores(None, ws)[1] == ["glyphlib-t-v1@7"] and len(_ids(ex)) == 2     # 空名单：签名与以前相同
    retired["A:v2:1"] = {}
    sig = wc.borrow_stores(None, ws)[1]
    assert sig[0].startswith("glyphlib-t-v1@7~r") and _ids(ex) == ["A:v2:2"] and len(pulls) == 1
    assert wc.borrow_stores(None, ws)[1] == sig and len(pulls) == 1
    retired.clear()
    retired["A:v2:2"] = {}
    assert wc.borrow_stores(None, ws)[1] != sig and _ids(ex) == ["A:v2:1"] and len(pulls) == 2
