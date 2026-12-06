"""guji bench release-sample：分层抽样、可复跑、汇总口径（离线，注入假中心库）。"""
import collections
import json

import pytest

from guji_manager.bench import release_sample as R


def fake_q(sql, params=None):
    if "GROUP BY" in sql:
        return [["ws1", "machine", "match_ref", "未", 100], ["ws1", "ai", None, "己", 50],
                ["ws1", "machine", "rare_ref", "未", 3], ["ws1", "ai", None, "不在组", 9]]
    ch = "ref" if "match_ref" in sql else "ai" if "level='ai'" in sql else "rare"
    return [[f"b{i % 3}", i, f"b:{i}", "未", "machine", "match_ref", "bt"] for i in range(1, 40)] if ch == "ref" else \
           [[f"b{i % 3}", 1000 + i, f"b:{i}", "己", "ai", None, "bt"] for i in range(1, 40)]


TYPES = {"未": "near", "己": "wenyi"}


def test_frame_and_allocate():
    fc = R.frame_counts(TYPES, fake_q)
    st = R.strata_of(fc)
    assert st[("near", "ref")] == 100 and st[("wenyi", "ai")] == 50 and ("near", "rare") in st
    q = R.allocate(st, 10, min_stratum=5)
    assert ("near", "rare") not in q and sum(q.values()) == 10


def test_pick_deterministic_and_ledger():
    fc = R.frame_counts(TYPES, fake_q)
    a, _ = R.pick(fc, TYPES, "s1", 10, set(), q=fake_q)
    b, _ = R.pick(fc, TYPES, "s1", 10, set(), q=fake_q)
    assert a == b and len(a) == 10
    c, _ = R.pick(fc, TYPES, "s2", 10, set(), q=fake_q)
    assert c != a
    done = {(r[1], str(r[2]), str(r[3])) for r in a}
    d, _ = R.pick(fc, TYPES, "s1", 10, done, q=fake_q)
    assert not ({(r[1], str(r[2]), str(r[3])) for r in d} & done)


def test_summarize_rules():
    au = [{"stratum": "near/ref", "verdict": "ok", "level": "human"}] * 300
    au += [{"stratum": "near/ai", "verdict": "ok", "level": "human"}] * 10
    au += [{"stratum": "near/ai", "verdict": "wrong", "level": "human"}]
    au += [{"stratum": "near/ai", "verdict": "wrong", "level": "ai"}] * 5     # 银标不进
    au += [{"stratum": "near/ai", "verdict": "unclear", "level": "human"}]
    rows = {r["stratum"]: r for r in R.summarize(au)}
    assert rows["near/ref"]["status"] == "pass" and rows["near/ref"]["upper95"] == pytest.approx(0.01)
    assert rows["near/ai"]["n"] == 11 and rows["near/ai"]["wrong_char"] == 1
    assert rows["near/ai"]["unclear"] == 1 and rows["near/ai"]["status"] == "RED_wrong_admit"


def test_load_types(tmp_path):
    d = tmp_path / "config" / "near_groups"
    d.mkdir(parents=True)
    json.dump({"groups": {"g1": {"type": "variant", "chars": ["末"]}, "g2": {"type": "near", "chars": ["末", "未"]}}},
              open(d / "v2.json", "w"))
    json.dump({"groups": {"w": {"chars": ["未"]}}}, open(d / "wenyi.json", "w"))
    assert R.load_types(tmp_path) == {"末": "near", "未": "wenyi"}


def test_strict_holdout_assert():
    from guji_manager.bench.cli import strict_holdout_bad as f
    assert f(None) == [] and f({"metrics": {}}) == []                       # 旧 cv 无键：不判
    assert f({"metrics": {"lib": "current", "human_leak": 5}}) == []        # 非 heldout 口径：不判
    ok = {"lib": "heldout", "lib_holdout": {"removed": 2679, "pages": 114}, "human_leak": 0}
    assert f({"metrics": ok}) == []
    assert len(f({"metrics": {**ok, "lib_holdout": {"removed": 0}}})) == 1   # 没删到
    assert len(f({"metrics": {"lib": "heldout"}})) == 1                       # 没报 lib_holdout
    assert len(f({"metrics": {**ok, "human_leak": 3}})) == 1


def test_summarize_wrong_form_split():
    au = [{"stratum": "var/ref", "verdict": "ok"}] * 300 + [{"stratum": "var/ref", "verdict": "wrong_form"}] * 2
    r = {x["stratum"]: x for x in R.summarize(au)}["var/ref"]
    assert r["n"] == 302 and r["wrong_form"] == 2 and r["wrong_char"] == 0 and r["status"] == "pass_with_form_mismatch"
    r2 = {x["stratum"]: x for x in R.summarize(au, form_is_error=True)}["var/ref"]
    assert r2["status"] == "RED_wrong_admit" and r2["wrong"] == 2
    old = {x["stratum"]: x for x in R.summarize([{"stratum": "a", "verdict": "wrong"}])}["a"]
    assert old["wrong_char"] == 1 and old["status"] == "RED_wrong_admit"
