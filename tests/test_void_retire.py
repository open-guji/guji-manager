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


def test_stale_reason_not_retired_and_u_mismatch(tmp_path):         # 页表 rev 不符这类不是真撤：不退、列 stale_cell；同格键 u 不同不算撑着
    st, data, iids = _mk(tmp_path, n=2, support=())
    ul = data / "feedback" / "lists" / "u_void"; ul.mkdir(parents=True)
    _w(ul / "03.jsonl", [{"kind": "u_void", "id": "evt_a_0~u", "reason": "页表 rev 不符", "by": "u-migrate"},
                         {"kind": "u_void", "id": "evt_a_1", "reason": "用户点了不同字，旧 AI 裁定作废", "by": "GM2"}])
    p = V.plan_local(st, data, ["evt_a_0", "evt_a_1"])
    assert [r["instance_id"] for r in p["stale_cell"]] == [iids[0]] and [r["instance_id"] for r in p["retire"]] == [iids[1]]
    out = V.apply_local(st, data, ["evt_a_0", "evt_a_1"], "void-z", tmp_path / "bak")
    assert out["retired"]["exemplars_removed"] == 1                  # 只退真撤的那 1 个
    # u 不同：同格键、同字、但 u 不同 → 不算撑着
    d = data / "feedback" / "decisions"
    _w(d / "03.jsonl", [{"id": "evt_c", "cell_key": "03:1:1:1", "value": "不", "level": "human", "kind": "confirm", "u": 999}])
    assert V.supporters(data, "v2:03:1:1:1", "不", set(), u=5) is None
    assert V.supporters(data, "v2:03:1:1:1", "不", set(), u=999) == "evt_c"


def test_support_found_by_u_after_cell_renumbered(tmp_path):        # 殿本 4,627 条教训：旧格号失效，要按（册,u）找，不能只看格键
    st, data, iids = _mk(tmp_path, n=1, support=())
    d = data / "feedback" / "decisions"
    _w(d / "03.jsonl", [{"id": "evt_new", "cell_key": "03:9:9:9", "value": "不", "level": "human", "kind": "confirm", "u": 77}])
    # 身份账：旧格 03:1:1:1 ↔ u 77（现格 03:9:9:9）
    up = data / "feedback" / "uid"; up.mkdir(parents=True)
    _w(up / "03.jsonl", [{"ts": "2026-11-25T00:00:00Z", "map": {"03:1:1:1": 77}}])
    p = V.plan_local(st, data, ["evt_a_0"])
    assert [r["to"] for r in p["reattach"]] == ["evt_new"] and not p["retire"]
    # 没有身份账 u、也没有证据 u、格键不同：确实找不到 → 才算没人撑
    (up / "03.jsonl").unlink()
    assert V.supporters(data, "v2:03:1:1:1", "不", set()) is None
    # 跨册同 u 不串：册段不同的文件不读
    assert V.supporters(data, "v2:04:1:1:1", "不", set(), u=77) is None


def test_stale_marked_not_reported(tmp_path):
    st, data, iids = _mk(tmp_path)
    adm = [json.loads(l) for l in (st / "admissions.jsonl").read_text().splitlines()]
    adm[1]["evidence"]["stale"] = "2026-12-23"; adm[2]["evidence"]["stale"] = "2026-12-23"
    _w(st / "admissions.jsonl", adm)
    p = V.plan_local(st, data, [f"evt_a_{k}" for k in range(3)])
    assert [r["instance_id"] for r in p["reattach"]] == [iids[0]] and not p["retire"]


def _sub(tmp_path, n):
    d = tmp_path / n; d.mkdir(); return d


def _hung(tmp_path, reason):
    st, data, iids = _mk(tmp_path, n=1, support=())
    adm = [json.loads(l) for l in (st / "admissions.jsonl").read_text().splitlines()]
    adm[0]["evidence"] = {"event": "evt_a_0~q~r~u", "rebind_from": "evt_a_0"}
    _w(st / "admissions.jsonl", adm)
    _w(data / "feedback" / "decisions" / "03.jsonl", [{"id": "evt_a_0~q~r~u", "cell_key": "1:1:1", "value": "不", "level": "human"}])
    lst = data / "feedback" / "lists" / "u_void"; lst.mkdir(parents=True)
    _w(lst / "03.jsonl", [{"kind": "u_void", "stream": "events", "id": "evt_a_0", "reason": reason, "by": "x"}])
    return st, data


def test_rehung_copy_ok_when_stale_but_not_when_real(tmp_path):
    st, data = _hung(_sub(tmp_path, "s"), "页表 rev 不符（换图源前）")
    p = V.plan_local(st, data, ["evt_a_0"])
    assert not p["reattach"] and not p["retire"] and not p["stale_cell"]
    st, data = _hung(_sub(tmp_path, "r"), "用户判错，撤")
    p = V.plan_local(st, data, ["evt_a_0"])
    assert p["retire"] or p["reattach"] or p["stale_cell"]


def test_ai_fixed_marker_found_for_retire():
    """来路已改正为 auto 的 AI 批样本（evidence.prov_fix）撤事件时仍要能找出来（GM2 12-24）。"""
    from guji_manager.ops.void_retire import _ai_fixed
    assert _ai_fixed({"provenance": "auto", "evidence": '{"event": "e1", "level": "ai", "prov_fix": "GM2-1224"}'})
    assert not _ai_fixed({"provenance": "auto", "evidence": '{"event": "e1", "level": "ai"}'})
