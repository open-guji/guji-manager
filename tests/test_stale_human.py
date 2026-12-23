"""人裁晚于该页定字产物且没体现在包里（ops/stale_human）：该拦的拦、字相同的只提示、没记时间按内容比、存包不拦标 main 拦。"""
import json

from guji_manager.ops import pack_pages as PG
from guji_manager.ops import stale_human as SH

T0 = 1_800_000_000.0           # 产物时间（秒）


def _pack(tmp_path, pages):
    """pages：{页: (产物时间或 None, [(格号, 字, 放行)])}"""
    d = tmp_path / "bk" / "char_decide"
    d.mkdir(parents=True)
    mf = []
    for pg, (ts, cells) in pages.items():
        cols = {}
        for key, ch, adm in cells:
            col = int(key.split(":")[2])
            cols.setdefault(col, []).append({"id": key, "char": ch, "admit": adm, "provenance": "human" if adm else None, "slot": int(key.split(":")[3]), "sub": None})
        (d / f"p{pg:04d}.json").write_text(json.dumps({"seed_admit": {"columns": [{"col": c, "chars": v} for c, v in cols.items()]}}), encoding="utf-8")
        if ts is not None:
            mf.append({"key": f"p{pg:04d}", "ts": ts, "status": "ok"})
    (d / "_manifest.jsonl").write_text("".join(json.dumps(r) + "\n" for r in mf), encoding="utf-8")
    return tmp_path


def _ev(key, val, off, level="human"):
    import datetime
    t = datetime.datetime.fromtimestamp(T0 + off, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"level": level, "unit": "cell", "kind": "confirm", "cell_key": key, "value": val, "ts": t, "batch": "B"}


def test_late_human_not_reflected_blocks_same_char_only_noted(tmp_path):
    root = _pack(tmp_path, {107: (T0, [("001:107:2:17", "𡨥", False)]), 154: (T0, [("001:154:8:23", "算", True)]),
                            9: (T0, [("001:9:1:1", "甲", True)])})
    rows = [_ev("001:107:2:17", "寇", 3600), _ev("001:154:8:23", "算", 3600), _ev("001:9:1:1", "乙", -3600)]    # 9 页的人裁早于产物：不拦
    r = SH.scan(root, "bk", rows)
    assert r["pages"] == [107] and r["same"] == 1 and r["blocked"][0]["pack"] == "𡨥"
    assert "107" in SH.summary(r)


def test_not_admitted_same_char_still_blocks_and_later_override_wins(tmp_path):
    root = _pack(tmp_path, {5: (T0, [("001:5:1:1", "寇", False)])})
    assert SH.scan(root, "bk", [_ev("001:5:1:1", "寇", 3600)])["pages"] == [5]               # 字同但没放行：不算体现
    rows = [_ev("001:5:1:1", "壯", 3600), _ev("001:5:1:1", "寇", 7200)]                       # 同格取最新一条
    assert SH.latest_human(rows)["001:5:1:1"]["value"] == "寇"
    assert SH.scan(root, "bk", [_ev("001:5:1:1", "寇", 3600, level="ai")])["pages"] == []    # 非用户人裁不管


def test_no_manifest_ts_compares_by_content(tmp_path):
    root = _pack(tmp_path, {7: (None, [("001:7:1:1", "甲", True), ("001:7:1:2", "乙", True)])})
    r = SH.scan(root, "bk", [_ev("001:7:1:1", "甲", -999999), _ev("001:7:1:2", "丙", -999999)])
    assert r["pages"] == [7] and r["same"] == 1 and r["no_ts_pages"] == [7]


def test_check_records_but_push_not_blocked_promote_blocked(tmp_path):
    root = _pack(tmp_path, {107: (T0, [("001:107:2:17", "𡨥", False)])})
    pc = PG.check(root, "bk", ws="w", human_rows=[_ev("001:107:2:17", "寇", 3600)], blank={})
    assert pc["stale_human"]["pages"] == [107]
    assert not [b for b in PG.blocks(pc, for_push=True) if "人裁晚于" in b]
    assert [b for b in PG.blocks(pc) if "人裁晚于" in b and "--from char_decide" in b]
    ok = PG.blocks(pc, {107}, "看过图，人裁另行落")                                          # 写明理由可放行
    assert not [b for b in ok if "人裁晚于" in b]


def test_submit_note_for_partial_run_lists_unselected_stale_pages():
    from guji_manager.jobs import submit_light as SL
    man = {"page_check": {"stale_human": {"pages": [107, 133, 170]}}}
    n = SL.stale_human_note({"pages": "107,160"}, man)
    assert n and "133" in n[0] and "170" in n[0] and "107、" not in n[0].split("没选中（")[1].split("）")[0]
    assert SL.stale_human_note({"pages": "all"}, man) == []
    assert SL.stale_human_note({"pages": "107,133,170"}, man) == []
    assert SL.stale_human_note({"pages": "5"}, {"page_check": {}}) == []
