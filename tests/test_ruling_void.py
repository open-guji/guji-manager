"""按 key／u 单条作废文意裁定（`datastore.ruling_void`，12-01 CV0 要）。"""
import json

import pytest

from guji_manager.datastore import ruling_void as R


def _ev(i, key, char="已", u=None, **kw):
    p = {"char": char, "cell": key, "model": kw.pop("model", "claude-x"), "group": "O"}
    if u is not None:
        p["u"] = u
    p.update(kw.pop("payload", {}))
    return json.dumps({"id": i, "kind": "ctx_ruling", "actor": kw.pop("actor", "model"), "batch": kw.pop("batch", "b"),
                       "payload": p, "target": {"key": key}, **kw}, ensure_ascii=False)


def _files():
    a = "\n".join([_ev("e1", "04:121:1:7b"), _ev("e2", "06:4:2:4b"), _ev("e3", "04:1:1:1", char="己")]) + "\n"
    b = "\n".join([_ev("e1~u", "04:121:1:7b", u=25860), _ev("e2~u", "06:4:2:4b", u=479)]) + "\n"
    return {"feedback/rulings/b.jsonl": a.encode(), "feedback/rulings/b~u.jsonl": b.encode(),
            "feedback/lists/u_void/04.jsonl": b'{"kind": "u_void", "book": "04"}\n'}


def test_by_u_takes_sibling_and_keeps_others():
    p = R.plan(_files(), us=[("04", 25860)], char="已")
    assert sorted(r["id"] for r in p["drop"]) == ["e1", "e1~u"]
    assert p["unmatched"] == [] and not any(r["human"] for r in p["drop"])
    a = p["changed"]["feedback/rulings/b.jsonl"].decode()
    assert '"e1"' not in a and '"e2"' in a and '"e3"' in a and a.endswith("\n")
    assert '"e2~u"' in p["changed"]["feedback/rulings/b~u.jsonl"].decode()


def test_u_needs_matching_volume_and_char_guard():
    assert R.plan(_files(), us=[("05", 25860)])["drop"] == []
    assert R.plan(_files(), us=[("05", 25860)])["unmatched"] == ["05:25860"]
    p = R.plan(_files(), keys=["04:1:1:1"], char="已")
    assert p["drop"] == [] and p["wrong_char"][0]["id"] == "e3"


def test_by_key_and_audit_appends():
    f = _files()
    p = R.plan(f, keys=["06:4:2:4b"])
    assert sorted(r["id"] for r in p["drop"]) == ["e2", "e2~u"]
    aud = R.audit_files(f, p["drop"], by="CV4", reason="r", at="T")
    lines = aud["feedback/lists/u_void/06.jsonl"].decode().splitlines()
    assert len(lines) == 2 and all(json.loads(x)["stream"] == "rulings" for x in lines)
    assert json.loads(lines[0])["event"]["payload"]["char"] == "已"           # 原事件留档，可恢复
    p4 = R.plan(f, keys=["04:121:1:7b"])
    a4 = R.audit_files(f, p4["drop"], by="CV4", reason="r", at="T")["feedback/lists/u_void/04.jsonl"].decode()
    assert a4.splitlines()[0] == '{"kind": "u_void", "book": "04"}' and len(a4.splitlines()) == 3   # 原内容不动


@pytest.mark.parametrize("kw", [{"actor": "user"}, {"payload": {"level": "human"}}, {"model": "user-quick-page"},
                                {"batch": "wang-sheldon-20261127"}])
def test_human_rulings_flagged_with_fingerprint(kw):
    f = {"feedback/rulings/h.jsonl": (_ev("h1", "04:2:2:2", **kw) + "\n").encode()}
    p = R.plan(f, keys=["04:2:2:2"])
    assert [r["human"] for r in p["drop"]] == [True]
    fp = R.fingerprint("ws", [r for r in p["drop"] if r["human"]])
    assert len(fp) == 16 and fp != R.fingerprint("ws2", p["drop"])


def test_check_import():
    ok = {"per_table": {"events": {"delete": 4, "moved": 9}, "list_rows": {"insert": 4},
                        "source_files": {"update": 4}, "glyph_instances": {}}}
    R.check_import(ok, 4, 4)
    for bad in ({"events": {"delete": 3}, "list_rows": {"insert": 4}},
                {"events": {"delete": 4, "update": 1}, "list_rows": {"insert": 4}},
                {"events": {"delete": 4}, "list_rows": {"insert": 4}, "glyph_exemplars": {"delete": 1}},
                {"events": {"delete": 4}}):
        with pytest.raises(SystemExit):
            R.check_import({"per_table": bad}, 4, 4)
    with pytest.raises(SystemExit):
        R.parse_u("04-25860")
