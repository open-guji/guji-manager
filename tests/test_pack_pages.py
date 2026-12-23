import json

import pytest

from guji_manager.ops import pack_pages as PG


def _book(root, book="bk", pages=None, failed=(), blank=(), nodecide=False):
    base = root / book
    (base / "row_segment").mkdir(parents=True)
    with open(base / "row_segment" / "_manifest.jsonl", "w", encoding="utf-8") as f:
        for p in range(1, 6):
            st = "failed" if p in failed else "ok"
            f.write(json.dumps({"key": f"p{p:04d}", "status": st}) + "\n")
    if nodecide:
        return
    (base / "char_decide").mkdir()
    (base / "border_detect_gate").mkdir()
    for p in range(1, 6):
        chars = [] if p in (pages or ()) else ["字"]
        (base / "char_decide" / f"p{p:04d}.json").write_text(json.dumps({"char_decide": {"columns": [{"col": 1, "chars": chars}]}}), encoding="utf-8")
        ptype = "blank" if p in blank else "body"
        (base / "border_detect_gate" / f"p{p:04d}.json").write_text(json.dumps({"border_detect_gate_manifest": {"page_type": ptype}}), encoding="utf-8")


def test_clean_pack_passes(tmp_path):
    _book(tmp_path)
    pc = PG.check(tmp_path, "bk")
    assert pc["zero_computed"] and PG.blocks(pc) == []


def test_failed_and_zero_text_block_and_allow(tmp_path):
    _book(tmp_path, pages=(2,), failed=(4,))
    pc = PG.check(tmp_path, "bk")
    assert pc["failed"] == {"row_segment": [4]} and pc["zero_text"] == [2]
    assert len(PG.blocks(pc)) == 2
    assert len(PG.blocks(pc, {2, 4})) == 2                 # 没写理由不放行
    assert PG.blocks(pc, {2, 4}, "看图确认是空白页／整页是图") == []
    assert PG.blocks(pc, {2}, "理由") != []


def test_registered_blank_and_nonbody_exempt(tmp_path):
    _book(tmp_path, pages=(1, 2, 3), blank=(1,))
    pc = PG.check(tmp_path, "bk", {"2": "cover"})
    assert pc["zero_text"] == [3]


def test_no_decide_layer_is_not_computed_not_zero(tmp_path):
    _book(tmp_path, nodecide=True, failed=(2,))
    pc = PG.check(tmp_path, "bk")
    assert pc["zero_computed"] is False and pc["zero_text"] == [] and "没算" in PG.note(pc)
    assert pc["failed"] == {"row_segment": [2]}             # 失败页照查


def test_manifest_page_check_blocks_promote_same_function():
    pc = {"failed": {"row_segment": [4]}, "zero_text": [], "allowed": [4], "allow_why": ""}
    assert PG.blocks(pc)                                     # 记了放行页但没理由：仍拦
    pc["allow_why"] = "看过图"
    assert PG.blocks(pc) == []
    assert PG.blocks(None) == [] and PG.blocks({}) == []     # 旧包没记：不查


def test_promote_refuses(monkeypatch):
    from guji_manager.datastore import packs as P
    man = {"cv_version": "0.12.17", "page_check": {"failed": {"row_segment": [4]}, "zero_text": []}}
    monkeypatch.setattr(P, "_client", lambda: object())
    monkeypatch.setattr(P, "_call", lambda *a, **k: json.dumps(man).encode())
    monkeypatch.setattr(P, "_bucket", lambda s: "exp")
    monkeypatch.setattr(P, "_ws_name", lambda: "ws")
    with pytest.raises(ValueError, match="失败页"):
        P.promote("bk", "lbl")
