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


def _cf(i, key, batch="confirm-qiangan-ai-1202", **kw):
    p = {"v": "confirm", "shape": "千", "level": kw.pop("level", "ai"), "by": "claude-x", "channel": "llm"}
    return json.dumps({"id": i, "kind": "confirm", "actor": kw.pop("actor", "model"), "batch": batch,
                       "payload": p, "target": {"unit": "cell", "key": key}}, ensure_ascii=False)


def test_confirm_kind_only_batch_and_ai_level():
    f = {"feedback/events/confirm-qiangan-ai-1202.jsonl": ("\n".join([_cf("c1", "026:78:7:5"), _cf("c2", "026:86:4:11")]) + "\n").encode(),
         "feedback/events/other.jsonl": (_cf("c3", "026:78:7:5", batch="other") + "\n").encode(),
         "feedback/rulings/r.jsonl": (_ev("r1", "026:78:7:5") + "\n").encode()}
    p = R.plan(f, keys=["026:78:7:5"], kind="confirm", batch="confirm-qiangan-ai-1202")
    assert [r["id"] for r in p["drop"]] == ["c1"] and not any(r["human"] for r in p["drop"])     # 别批、ctx_ruling 不动
    assert b"c2" in p["changed"]["feedback/events/confirm-qiangan-ai-1202.jsonl"]
    assert len(R.plan(f, keys=["026:78:7:5"], kind="confirm")["drop"]) == 2                      # 不给批次：两批都命中
    assert [r["id"] for r in R.plan(f, keys=["026:78:7:5"])["drop"]] == ["r1"]                   # 缺省仍只管 ctx_ruling
    aud = R.audit_files(f, p["drop"], by="GM4", reason="r", at="T", stream="events")
    assert json.loads(aud["feedback/lists/u_void/026.jsonl"].splitlines()[0])["stream"] == "events"


def test_confirm_human_level_flagged():
    f = {"feedback/events/h.jsonl": (_cf("h1", "026:1:1:1", batch="h", level="human", actor="user") + "\n").encode()}
    assert [r["human"] for r in R.plan(f, keys=["026:1:1:1"], kind="confirm")["drop"]] == [True]


def test_confirm_char_guard_uses_shape():
    f = {"feedback/events/b.jsonl": (_cf("c1", "026:1:1:1", batch="b") + "\n").encode()}
    assert [r["id"] for r in R.plan(f, keys=["026:1:1:1"], kind="confirm", char="千")["drop"]] == ["c1"]
    q = R.plan(f, keys=["026:1:1:1"], kind="confirm", char="干")
    assert q["drop"] == [] and q["wrong_char"][0]["char"] == "千"


def test_confirm_machine_not_human():
    """actor=model、source=auto（库里 level=machine）的自动回填放行：不是人裁，可直接撤；actor=user 的照旧算人裁。"""
    from guji_manager.datastore.ruling_void import is_human
    base = {"kind": "confirm", "target": {"unit": "cell", "key": "02:129:6:6a"}}
    assert not is_human({**base, "actor": "model", "batch": "SJ-backfill-r79", "payload": {"v": "confirm", "source": "auto"}})
    assert not is_human({**base, "actor": "model", "payload": {"v": "confirm", "level": "machine"}})
    assert not is_human({**base, "actor": "model", "payload": {"v": "confirm", "level": "ai"}})
    assert is_human({**base, "actor": "model", "payload": {"v": "confirm"}})    # 12-11 去兜底：没写 level 的来路不明，宁严勿松
    assert is_human({**base, "actor": "user", "payload": {"v": "confirm", "source": "auto"}})  # 人写的不放
    assert is_human({**base, "actor": "user", "payload": {"v": "confirm", "level": "human"}})


def test_bulk_needs_token():
    from guji_manager.datastore.ruling_void import BULK_CELLS, bulk_refusal, bulk_token
    small = [{"id": f"e{i}", "key": f"01:1:1:{i}"} for i in range(BULK_CELLS)]
    assert bulk_refusal("w", small, None) is None
    big = small + [{"id": "x", "key": "01:2:1:1"}]
    assert bulk_refusal("w", big, None)
    tok = bulk_token("w", big)
    assert tok.startswith(f"{BULK_CELLS + 1}-")
    assert bulk_refusal("w", big, tok) is None
    assert bulk_refusal("w", big + [{"id": "y", "key": "01:2:1:2"}], tok)      # 清单变了令牌失效


def test_check_import_audit_more_than_events_drop():
    """撤 confirm：text_decision 里的行不在 events，留档行数可多于 events 删行数；events 没动时也不要求差分里有 events。"""
    from guji_manager.datastore.ruling_void import check_import
    check_import({"per_table": {"events": {"delete": 2}, "list_rows": {"insert": 5}, "source_files": {"update": 2}}}, 2, 3, 5)
    check_import({"per_table": {"list_rows": {"insert": 3}, "source_files": {"update": 1}}}, 0, 1, 3)
    import pytest
    with pytest.raises(SystemExit):
        check_import({"per_table": {"events": {"delete": 2}, "list_rows": {"insert": 2}}}, 2, 3, 5)


class _FakeDC:
    def __init__(self, pages):
        self.pages = pages

    def rows_page(self, ws, since_seq=0, book=None, **kw):
        return self.pages[since_seq]


def _row(i, key, u, shape="於", level="ai", batch="bX"):
    return {"id": i, "ws": "w", "book": "02", "unit": "cell", "u": u, "cell_key": key, "kind": "confirm", "value": shape,
            "level": level, "submitted_by": "claude-x", "source": "llm", "batch": batch, "ts": "2026-12-12T00:00:00Z", "note": "", "extra": {}}


def test_decision_only_rows_counted_in_plan():
    """只在 text_decision 里有的行：decision_files 还原成事件后 plan 能命中、计入 drop。"""
    from guji_manager.datastore.ruling_void import decision_files, plan
    dc = _FakeDC({0: ([_row("e1", "02:1:1:1a", 11), _row("e2", "02:1:1:2a", 12)], 2, False)})
    files = decision_files("w", ["02"], dc=dc)
    p = plan(files, ["02:1:1:1a"], [], None, "confirm", "bX")
    assert [r["id"] for r in p["drop"]] == ["e1"] and not p["drop"][0]["human"]


def test_decision_files_paging_stuck_raises():
    import pytest
    from guji_manager.datastore.ruling_void import decision_files
    dc = _FakeDC({0: ([_row("e1", "02:1:1:1a", 11)], 0, True)})
    with pytest.raises(SystemExit):
        decision_files("w", ["02"], dc=dc)


def test_plan_exact_ids_keeps_later_same_cell():
    """按 id 精确撤：同格更晚的人裁、~u 同源件都不连带。"""
    import json
    from guji_manager.datastore.ruling_void import plan

    def ev(i, key, shape):
        return {"id": i, "kind": "confirm", "batch": "bA", "target": {"key": key, "unit": "cell"},
                "payload": {"v": "confirm", "shape": shape, "level": "human", "by": "u1"}}
    f = {"feedback/events/bA.jsonl": ("\n".join(json.dumps(e) for e in [ev("e1", "02:1:1:1a", "甲"), ev("e1~u", "02:1:1:1a", "甲"),
                                                                       ev("e2", "02:1:1:1a", "乙")]) + "\n").encode()}
    p = plan(f, kind="confirm", ids={"e1", "nope"})
    assert [r["id"] for r in p["drop"]] == ["e1"] and p["unmatched"] == ["nope"]
    left = [json.loads(x)["id"] for x in p["changed"]["feedback/events/bA.jsonl"].decode().split("\n") if x.strip()]
    assert left == ["e1~u", "e2"]


def test_u_matches_anchor_u_when_payload_lacks_it():
    """text_decision 还原的 confirm 行 u 只在 target.anchor.u：--u 要能撤中（12-15 史記）。"""
    import json
    from guji_manager.datastore.ruling_void import plan
    ev = {"id": "evt_x_1", "kind": "confirm", "batch": "B", "payload": {"shape": "先", "v": "confirm", "level": "ai"},
          "target": {"key": "37:120:8:21", "anchor": {"u": 24197}}}
    files = {"feedback/events/B.jsonl": (json.dumps(ev, ensure_ascii=False) + "\n").encode()}
    p = plan(files, us=[("37", 24197)], char="先", kind="confirm", batch="B")
    assert [r["id"] for r in p["drop"]] == ["evt_x_1"] and p["unmatched"] == []
