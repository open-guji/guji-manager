"""ops/decision_fill：补 u 抄写法（原行不动，追加 id~u 抄件）。两本书的形状各测一遍（康熙 03 册、史記）。"""
import json

from guji_manager.ops import decision_fill as F


def _row(ws, book, ident, key, ch, u=None, level="ai", ts="2026-12-10T12:00:00Z", batch="kx-aipj-03-20261210"):
    return {"ws": ws, "id": ident, "book": book, "unit": "cell", "u": u, "u2": None, "cell_key": key, "sub": None, "kind": "confirm", "value": ch,
            "item": None, "item_ver": None, "level": level, "submitted_by": "KX", "source": "llm", "batch": batch, "ts": ts, "note": "n",
            "extra": json.dumps({"basis": "x", "_ev": {"actor": "model", "target": {"key": key, "anchor": {"source_rev": 1}}, "p": {"v": "confirm"}}}),
            "confirmed": 1, "confirmed_by": "auto"}


META = dict(by="GM2", at="2026-12-25T05:00:00Z", table_name="t.tsv", table_sha="abc")
CASES = [("988mhdsvsz", "03", "03:41:6:1a", "不", 10361), ("988g3f0wsu", "03", "03:5:2:3", "曰", 777)]


def _plan(ws, book, key, ch, u, **kw):
    ident = "evt_x_000001"
    o = _row(ws, book, ident, key, ch)
    rows = [{"id": ident, "u": u, "char": ch, "key": key}]
    cell = {"a": key.split(":", 1)[1], "c": kw.pop("text_c", ch), "u": kw.pop("text_u", u)}
    return F.plan(rows, {ident: o}, kw.pop("copies", {}), lambda _o: cell, **kw, **META), o


def test_copy_keeps_everything_but_u_id_batch_extra():
    for ws, book, key, ch, u in CASES:
        pl, o = _plan(ws, book, key, ch, u)
        assert not pl["reject"] and len(pl["todo"]) == 1
        d = pl["todo"][0]
        assert d["id"] == o["id"] + "~u" and d["batch"] == o["batch"] + "~u" and d["u"] == u
        assert d["ts"] == o["ts"] and d["level"] == "ai" and d["value"] == ch and d["cellKey"] == key and d["by"] == "KX" and d["confirmedBy"] == "auto"
        assert d["extra"]["_ev"]["target"]["anchor"]["u"] == u and d["extra"]["u_fill"]["from"] == o["id"] and d["extra"]["basis"] == "x"


def test_reject_when_already_has_other_u_or_char_differs_or_text_mismatch():
    ws, book, key, ch, u = CASES[0]
    o = _row(ws, book, "e1", key, ch, u=5)
    assert F.plan([{"id": "e1", "u": u, "char": ch, "key": key}], {"e1": o}, {}, None, **META)["reject"]               # 原行已有不同 u
    o = _row(ws, book, "e1", key, "上")
    assert F.plan([{"id": "e1", "u": u, "char": ch, "key": key}], {"e1": o}, {}, None, **META)["reject"]               # 事件字≠表
    assert _plan(ws, book, key, ch, u, text_u=999)[0]["reject"]                                                         # 书文该格 u 不是
    assert _plan(ws, book, key, ch, u, text_c="丄")[0]["reject"]                                                        # 书文现字≠事件字：可能落字
    assert not _plan(ws, book, key, ch, u, text_c="丄", allow_landable=True)[0]["reject"]
    assert F.plan([{"id": "nope", "u": u, "char": ch, "key": key}], {}, {}, None, **META)["reject"]                     # 库里没有


def test_idempotent_skip_and_conflicting_copy_rejected():
    ws, book, key, ch, u = CASES[1]
    cp = {"evt_x_000001~u": {"u": u}}
    pl, _ = _plan(ws, book, key, ch, u, copies=cp)
    assert pl["skip"] and not pl["todo"] and not pl["reject"]
    pl, _ = _plan(ws, book, key, ch, u, copies={"evt_x_000001~u": {"u": u + 1}})
    assert pl["reject"]


def test_verify_readback_detects_changes():
    ws, book, key, ch, u = CASES[0]
    pl, o = _plan(ws, book, key, ch, u)
    d = pl["todo"][0]
    good = {**o, "id": d["id"], "u": u, "batch": o["batch"] + "~u"}
    assert F.verify({o["id"]: o}, {d["id"]: good}, pl["todo"]) == []
    assert F.verify({o["id"]: o}, {d["id"]: {**good, "level": "human"}}, pl["todo"])
    assert F.verify({o["id"]: o}, {d["id"]: {**good, "ts": "2026-12-11T00:00:00Z"}}, pl["todo"])
    assert F.verify({o["id"]: o}, {}, pl["todo"])


def test_read_table_only_ok_rows(tmp_path):
    t = tmp_path / "t.tsv"
    t.write_text("事件\t格键\t事件字\t书文现字\t书文u\t框IoU\t三样对得上\ne1\t03:1:1:1\t不\t不\t10\t1.0\t是\ne2\t03:1:1:2\t上\t丄\t11\t1.0\t否（字不同，不补）\n", encoding="utf-8")
    assert [r["id"] for r in F.read_table(str(t))] == ["e1"]


def test_swap_ok_false_rejects():
    ws, book, key, ch, u = CASES[0]
    pl, _ = _plan(ws, book, key, ch, u, swap_ok=lambda o, uu: False)
    assert pl["reject"] and not pl["todo"]
    pl, _ = _plan(ws, book, key, ch, u, swap_ok=lambda o, uu: True)
    assert pl["todo"]


def test_approved_recorded_in_copy_and_read_approved(tmp_path):
    ws, book, key, ch, u = CASES[0]
    ident = "evt_x_000001"
    o = _row(ws, book, ident, key, ch)
    ap = {ident: {"by": "CV0", "basis": "link"}}
    pl = F.plan([{"id": ident, "u": u, "char": ch, "key": key}], {ident: o}, {}, None, approved=ap, **META)
    assert pl["todo"][0]["extra"]["u_fill"]["page_stamp_waived"] == ap[ident]
    pl = F.plan([{"id": ident, "u": u, "char": ch, "key": key}], {ident: o}, {}, None, **META)
    assert "page_stamp_waived" not in pl["todo"][0]["extra"]["u_fill"]
    t = tmp_path / "a.tsv"
    t.write_text("事件\t点头人\t依据\ne1\tCV0\tlink\n", encoding="utf-8")
    assert F.read_approved(str(t)) == {"e1": {"by": "CV0", "basis": "link"}}
    t.write_text("事件\t点头人\t依据\ne1\tCV0\t\n", encoding="utf-8")
    import pytest
    with pytest.raises(SystemExit):
        F.read_approved(str(t))
