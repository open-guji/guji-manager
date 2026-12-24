from guji_manager import seg_confirm_backfill as B


def reader(**kw):
    v = {"choice": "cut", "char": "第", "shown": "盱", "pick_src": "cand", "a": "2:7:10", "u": 70, "item": "pi_a", "voter": "me", "ver": 1}
    v.update(kw.pop("v", {}))
    return {"book": "030", "u": 70, "ts": "2026-11-30T10:19:00Z", "submittedBy": "me", "extra": {"_vote": v}, **kw}


def human(kind="seg_defect", value="第", ts="2026-12-05T04:51:41Z", **kw):
    return {"book": "30", "u": 70, "kind": kind, "value": value, "level": "human", "ts": ts, **kw}


def run(rd, hm, cur=("第", 70)):
    return B.plan(rd, hm, lambda b, a: cur, lambda by: by == "me")


def test_plans_clean_case_with_book_name_from_human_event():
    todo, skip = run([reader()], [human()])
    assert len(todo) == 1 and todo[0]["_vol"] == "30" and todo[0]["u"] == 70 and not skip


def test_skips():
    assert run([reader(v={"char": "盱"})], [human(value="盱")])[0] == []                  # 票字＝显示字不补
    assert run([reader(v={"pick_src": "machine"})], [human()])[0] == []
    assert run([reader(submittedBy="x")], [human()])[0] == []
    assert run([reader()], [human(), human("confirm", "第", "2026-12-06T00:00:00Z")]) == ([], [])    # 已有同字 confirm
    t, s = run([reader()], [human(), human("confirm", "十", "2026-12-20T00:00:00Z")])
    assert t == [] and "不同字" in s[0][3]
    t, s = run([reader()], [human()], cur=("第", 71))
    assert t == [] and "号已变" in s[0][3]
    t, s = run([reader()], [human()], cur=("十", 70))
    assert t == [] and "书文≠票字" in s[0][3]
    t, s = run([reader()], [human()], cur=None)
    assert t == [] and "重切" in s[0][3]
