"""用户点名同意连单一起关的 AI 批（账校准登记表机制 batch_close_ok）：只放这一批，逐格核。"""
from guji_manager.review import settle_sync as S

ROWS = {"B1": "2026-12-29T04:00:00Z"}


def _it(**k):
    return {"id": "a", "u": 1, "cell": "1:1:1", "state": "open", "at": "2026-12-28T00:00:00Z", "src": "script:blank-open", "doc": {}, **k}


def _ev(**k):
    return {"id": "e1", "u": 1, "key": "01:1:1:1", "ts": "2026-12-29T03:00:00Z", "v": "confirm", "lv": "ai", "batch": "B1", "shape": "甲", **k}


def _run(it=None, evs=None, text="甲", rows=ROWS, **k):
    it = it or _it()
    return S.batch_close_ids([it], evs or [_ev()], "01", {}, {"a": [it]}, rows, text_chars={1: text}, **k)


def test_named_batch_closes():
    assert _run()["a"]["id"] == "e1"


def test_other_batch_or_prefix_not():
    assert _run(evs=[_ev(batch="B1x")]) == {} and _run(evs=[_ev(batch="B")]) == {} and _run(rows={}) == {}


def test_text_must_match():
    assert _run(text="乙") == {} and _run(text="□") == {}
    assert S.batch_close_ids([_it()], [_ev()], "01", {}, {}, ROWS, text_chars=None) == {}


def test_any_non_ai_opinion_or_later_ruling_blocks():
    assert _run(evs=[_ev(), _ev(id="h", lv="human", shape="乙", ts="2026-12-01T00:00:00Z")]) == {}
    assert _run(evs=[_ev(), _ev(id="s", lv="reader", v="seg_defect", shape=None)]) == {}
    assert _run(evs=[_ev(), _ev(id="z", batch="B2", shape="乙", ts="2026-12-29T03:30:00Z")]) == {}


def test_card_opened_after_approval_stays():
    assert _run(it=_it(at="2026-12-29T05:00:00Z")) == {}


def test_stopped_held_or_marked_stay():
    assert _run(stopped={"a"}) == {} and _run(held_batches=frozenset({"B1"})) == {}
    assert _run(it=_it(doc={S.HOLD_FIELD: "unrec"})) == {}


def test_registry_exact_rows_and_expiry(tmp_path):
    from guji_manager import account_registry as AR
    def row(key, ws, obj, exp="2027-01-31", st="豁免"):
        d = {h: "" for h in AR.HEADER}
        d.update({"书": "甲书", "ws": ws, "粒度": "机制", "键": key, "状态": st, "类型": "豁免", "机制": "batch_close_ok", "覆盖对象": obj, "到期": exp})
        return "\t".join(d[h] for h in AR.HEADER)
    f = tmp_path / "t.tsv"
    f.write_text("\n".join(["\t".join(AR.HEADER), row("EX-1", "w1,w3", "B1 2026-12-29T04:00:00Z"), row("EX-2", "w1", "缺时刻"),
                            row("EX-3", "w1", "B3 2026-12-29T04:00:00Z", st="暂停")]) + "\n", encoding="utf-8")
    assert S.batch_close_rows("w1", f, today="2027-01-01") == {"B1": "2026-12-29T04:00:00Z"} and S.batch_close_rows("w2", f, today="2027-01-01") == {}
    assert S.batch_close_rows("w1", f, today="2027-02-01") == {}                        # 到期＝例外关闭
    assert S.batch_close_rows("w1", tmp_path / "none") == {}


def test_registered_batch_covers_the_six_books():
    for ws in ("988g14m9dw", "988g89tszv", "988g44mdch", "988g25ri0x", "995ejelvk0", "988g3f0wsu"):
        assert S.batch_close_rows(ws, today="2027-01-01") .get("R-near-pairclf-1228") == "2026-12-29T03:59:43Z"


def test_id_list_limits_batch(tmp_path):
    from guji_manager import account_registry as AR
    assert _run(only={"B1": frozenset({"a"})})["a"]["id"] == "e1" and _run(only={"B2": frozenset()})["a"]["id"] == "e1"
    assert _run(only={"B1": frozenset({"b"})}) == {} and _run(only={"B1": frozenset()}) == {}
    (tmp_path / S.BATCH_CLOSE_IDS).mkdir()
    (tmp_path / S.BATCH_CLOSE_IDS / "l.txt").write_text("# 注\na\n", encoding="utf-8")
    rows = ["\t".join(AR.HEADER)]
    for i, obj in enumerate(("B1 T 清单=l.txt", "B2 T 清单=没这个.txt", "B3 T", "B4 T 别的")):
        d = {h: "" for h in AR.HEADER}
        d.update({"书": "甲书", "ws": "w1", "粒度": "机制", "键": f"EX-{i}", "状态": "豁免", "类型": "豁免", "机制": "batch_close_ok", "覆盖对象": obj, "到期": "2027-01-31"})
        rows.append("\t".join(d[h] for h in AR.HEADER))
    f = tmp_path / "t.tsv"
    f.write_text("\n".join(rows) + "\n", encoding="utf-8")
    assert S.batch_close_only("w1", f, today="2027-01-01") == {"B1": frozenset({"a"}), "B2": frozenset()}
    assert set(S.batch_close_rows("w1", f, today="2027-01-01")) == {"B1", "B2", "B3"}


def test_partial_batch_is_registered_with_its_list():
    """wyg-shape-clf-common-1228 用户只确认了一部分格：登记必须带清单，不许变成整批。"""
    for ws in ("988g89tszv", "988g14m9dw"):
        assert len(S.batch_close_only(ws, today="2027-01-01")["wyg-shape-clf-common-1228"]) == 837
