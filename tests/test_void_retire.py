"""撤裁定时处理来源库的人裁刻例（void_retire）：改挂、退样本、超限只列单、整行备份可恢复。"""
import json

from guji_manager.ops import void_retire as V
from guji_manager.ops.sample_retire import restore, verify


def _w(p, rows):
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def _mk(tmp_path, n=3, support=("v2:03:1:1:1",)):
    st = tmp_path / "store"; st.mkdir()
    data = tmp_path / "data" / "feedback" / "decisions"; data.mkdir(parents=True)
    iids = [f"v2:03:1:1:{i + 1}" for i in range(n)]
    _w(st / "admissions.jsonl", [{"instance_id": i, "char": "不", "provenance": "human", "evidence": {"event": f"evt_a_{k}~u"}} for k, i in enumerate(iids)])
    _w(st / "exemplars.jsonl", [{"instance_id": i, "char": "不", "edition_tag": "t"} for i in iids])
    _w(st / "glyphs.jsonl", [{"char": "不", "edition_tag": "t", "n_confirmed": n}])
    _w(st / "evictions.jsonl", [])
    rows = [{"id": "evt_b_1", "cell_key": s[3:], "value": "不", "level": "human", "kind": "confirm"} for s in support]
    _w(data / "03.jsonl", rows)
    return st, tmp_path / "data", iids


def test_reattach_and_retire(tmp_path):
    st, data, iids = _mk(tmp_path)
    ids = [f"evt_a_{k}" for k in range(3)]
    p = V.plan_local(st, data, ids)
    assert [r["instance_id"] for r in p["reattach"]] == [iids[0]] and len(p["retire"]) == 2 and not p["over_limit"]
    out = V.apply_local(st, data, ids, "void-x", tmp_path / "bak")
    assert out["applied"] and out["retired"]["exemplars_removed"] == 2
    adm = {json.loads(l)["instance_id"]: json.loads(l) for l in (st / "admissions.jsonl").read_text().splitlines()}
    assert adm[iids[0]]["evidence"]["event"] == "evt_b_1" and adm[iids[0]]["evidence"]["reattached_from"] == "evt_a_0~u"
    assert adm[iids[0]]["provenance"] == "human" and adm[iids[1]]["provenance"].startswith("human_revoked_")
    ev = [json.loads(l) for l in (st / "evictions.jsonl").read_text().splitlines()]
    assert len(ev) == 2 and all(e["char"] and "void-x" in e["reason"] for e in ev)      # 撤例行带字和批号，无空行
    # 可恢复
    restore(st, {iids[1], iids[2]}, tmp_path / "bak", "void-x")
    assert verify(st, {iids[1], iids[2]}, "void-x")["no_audit"]  # 审计行已按批名还原删除
    adm2 = [json.loads(l) for l in (st / "admissions.jsonl").read_text().splitlines()]
    assert all(a["provenance"] == "human" for a in adm2)


def test_over_limit_lists_only(tmp_path):
    st, data, iids = _mk(tmp_path, n=V.LIMIT + 2, support=())
    ids = [f"evt_a_{k}" for k in range(len(iids))]
    out = V.apply_local(st, data, ids, "void-y", tmp_path / "bak")
    assert out["applied"] is False and out["over_limit"] and len(out["retire"]) == V.LIMIT + 2
    assert all(json.loads(l)["provenance"] == "human" for l in (st / "admissions.jsonl").read_text().splitlines())


def test_not_voided_untouched(tmp_path):
    st, data, iids = _mk(tmp_path)
    p = V.plan_local(st, data, ["evt_zzz"])
    assert not p["reattach"] and not p["retire"]


def test_confirmed_reader_ballot_supports(tmp_path):                # 已确认的读者票（三位册段文件）也算有效人裁
    st, data, iids = _mk(tmp_path, n=1, support=())
    d = data / "feedback" / "decisions"
    _w(d / "003.jsonl", [{"id": "evt_web_1", "cell_key": "03:1:1:1", "value": "不", "level": "reader", "confirmed": 1, "kind": "confirm"},
                         {"id": "evt_web_2", "cell_key": "03:1:1:1", "value": "不", "level": "reader", "confirmed": 0, "kind": "confirm"}])
    p = V.plan_local(st, data, ["evt_a_0"])
    assert [r["to"] for r in p["reattach"]] == ["evt_web_1"] and not p["retire"]
    _w(d / "003.jsonl", [{"id": "evt_web_2", "cell_key": "03:1:1:1", "value": "不", "level": "reader", "confirmed": 0, "kind": "confirm"}])
    assert not V.plan_local(st, data, ["evt_a_0"])["reattach"]       # 未确认的不算
