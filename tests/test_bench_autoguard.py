"""cv 发版护栏自动化：判定逻辑（autoguard）与编排脚本的纯函数部分。"""
import importlib.util
import json
from pathlib import Path

from guji_manager.bench import autoguard as AG

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "cv_guard_auto.py"
_spec = importlib.util.spec_from_file_location("cv_guard_auto", _SCRIPT)
CGA = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CGA)


def _d(v=0.95, lost=2, status="ok", **kw):
    d = {"bench": "cut-2d", "book": "bk", "status": status, "primary": {"name": "col_exact", "value": v},
         "guards": [{"metric": "col_exact", "dir": "min", "limit": 0.9, "value": v, "status": "ok"},
                    {"metric": "lost_cols", "dir": "max", "limit": 9, "value": lost, "status": "ok"}],
         "env": {"cv": "0.10.15.dev1+gabc"}}
    d.update(kw)
    return d


BASE = {"run_id": "r1", "cv": "0.10.14", "primary_value": 0.95, "metrics": {"col_exact": 0.95, "lost_cols": 2},
        "score_rev": None}
SAME = {"gold_changed": False}


def test_hold_flat_or_better_promotes():
    assert AG.hold_reason(_d(), BASE, SAME) is None
    assert AG.hold_reason(_d(v=0.97, lost=1), BASE, SAME) is None


def test_hold_worse_within_threshold():
    why = AG.hold_reason(_d(v=0.94), BASE, SAME)
    assert why and "变差" in why and "col_exact" in why
    assert "lost_cols" in AG.hold_reason(_d(lost=3), BASE, SAME)


def test_hold_gold_drift_score_trust():
    assert "金标变化" in AG.hold_reason(_d(), BASE, {"gold_changed": True})
    assert "核不了" in AG.hold_reason(_d(), BASE, {"gold_changed": None})
    assert "换钉" in AG.hold_reason(_d(), BASE, SAME, drift="01:cut")
    assert "口径" in AG.hold_reason(_d(score_rev=2), BASE, SAME)
    assert "可信门" in AG.hold_reason(_d(trust={"ok": False, "reason": "缺页"}), BASE, SAME)
    assert AG.hold_reason(_d(status="regressed"), BASE, SAME)


def test_hold_first_baseline_and_unguarded_primary():
    assert AG.hold_reason(_d(), None, None) is None
    d = _d()
    d["primary"] = {"name": "f1", "value": 0.8}
    assert AG.hold_reason(d, {**BASE, "primary_value": 0.8}, SAME) is None
    assert "没登记方向" in AG.hold_reason(d, {**BASE, "primary_value": 0.81}, SAME)


def _row(bench, book, status="regressed", cls="regressed", bad=True, rcls="", id_="#1"):
    return {"id": id_, "bench": bench, "book": book, "status": status, "cls": cls, "bad": bad, "rcls": rcls}


def test_verdict_known_needs_same_status_and_class():
    prev = [_row("cut-2d", "mj"), _row("decide", "mj", status="no_gold", cls="no_gold／金标变化")]
    known = AG.known_keys(prev, [{"bench": "page-survey", "book": "qtw", "status": "regressed", "cls": "regressed",
                                  "rcls": "已知项·缺省变化", "why": "false_alarm=1", "owner": "CV1", "until": "修好后"}])
    rows = [_row("cut-2d", "mj"),                                   # 同前
            _row("decide", "mj", status="failed", cls="failed·跑崩"),  # 原因类变了：不放过
            _row("page-survey", "qtw"),                             # 已知清单
            _row("cut-2d", "sj"),                                   # 新
            _row("read", "sj", status="ok", cls="ok", bad=False)]
    v = AG.verdict(rows, known)
    assert [(r["bench"], r["book"]) for r in v["new_bad"]] == [("decide", "mj"), ("cut-2d", "sj")]
    assert len(v["known_bad"]) == 2 and v["ok"] == 1 and v["total"] == 5
    lab = dict((r["bench"], w) for r, w in v["known_bad"])["page-survey"]
    assert "已知项·缺省变化" in lab and "CV1" in lab and "修好后" in lab


def test_parse_ls_remote_peeled_tags():
    text = "\n".join(["a1\trefs/heads/rc/v0.10.14", "b2\trefs/heads/rc-fix-x", "c3\trefs/tags/v0.10.13",
                      "d4\trefs/tags/v0.10.13^{}", "e5\trefs/tags/v0.10.12", "f6\trefs/heads/rc/v0.3.4"])
    rc, tags = CGA.parse_ls_remote(text)
    assert rc == {"0.10.14": "a1", "0.3.4": "f6"}
    assert tags == {"0.10.13": "d4", "0.10.12": "e5"}


def test_suite_counts(tmp_path):
    x = tmp_path / "r.xml"
    x.write_text('<testsuites><testsuite tests="5" failures="1" errors="0" skipped="1">'
                 '<testcase classname="t" name="a"><failure/></testcase><testcase classname="t" name="b"/>'
                 '</testsuite></testsuites>', encoding="utf-8")
    c = CGA.suite_counts(x)
    assert (c["passed"], c["failed"], c["skipped"]) == (3, 1, 1) and c["failed_names"] == ["t::a"]
    assert CGA.suite_counts(tmp_path / "none.xml")["errors"] == 1


def test_finish_verdict_uses_prev_round(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(CGA, "notify", lambda to, msg, dry: sent.append((to, msg)))
    st = CGA.State(tmp_path)
    d14 = st.rdir("0.10.14")
    (d14 / "m-判定.json").write_text(json.dumps([_row("cut-2d", "mj")]), encoding="utf-8")
    st.d["rounds"]["0.10.14"] = {"head": "x", "verdict": {"at": "t"}, "judged": "rounds/0.10.14/m-判定.json"}
    d15 = st.rdir("0.10.15")
    table, judged = d15 / "m-总表初稿.md", d15 / "m-判定.json"
    table.write_text("# t\n", encoding="utf-8")
    judged.write_text("[]", encoding="utf-8")
    r = {"head": "abcdef0123", "suite": {"passed": 10, "failed": 0, "errors": 0}}
    a = type("A", (), {"dry_run": False})()
    CGA.finish_verdict(st, "0.10.15", r, [_row("cut-2d", "mj"), _row("ok", "bk", "ok", "ok", False)], table, judged, a)
    assert r["verdict"]["new_bad"] == [] and r["verdict"]["known_bad"] == 1
    assert sent and sent[0][0] == "CV0" and "无新回归" in sent[0][1]
    assert "自动判定" in table.read_text(encoding="utf-8")
    r2 = {"head": "abcdef0123", "suite": {"passed": 10, "failed": 1, "errors": 0, "failed_names": ["t::x"]}}
    CGA.finish_verdict(st, "0.10.15", r2, [_row("cut-2d", "sj")], table, judged, a)
    assert "下一个 PATCH" in sent[-1][1] and "t::x" in sent[-1][1]


def test_stale_known_listed():
    extra = [{"bench": "a", "book": "x", "status": "regressed", "cls": "regressed", "owner": "CV1"},
             {"bench": "b", "book": "y", "status": "no_gold", "cls": "no_gold／金标变化"}]
    rows = [_row("a", "x", id_="#5"), _row("b", "y", status="ok", cls="ok", bad=False, id_="#6")]
    st = AG.stale_known(rows, extra)
    assert [e["bench"] for e, _ in st] == ["b"] and "#6 ok" in st[0][1]


def test_tick_guard_only_on_minor(tmp_path, monkeypatch):
    """用户 12-01 定：只有 X.Y.0 发版后跑护栏；PATCH tag 不交单，rc 全套照跑。"""
    subs, suites = [], []
    monkeypatch.setattr(CGA, "remote", lambda: ({"0.11.2": "r2"}, {"0.11.0": "t0", "0.11.1": "t1"}))
    monkeypatch.setattr(CGA, "cv_checkout", lambda *a: None)
    monkeypatch.setattr(CGA, "submit", lambda st, ver, r, a: subs.append(ver))
    monkeypatch.setattr(CGA, "suite_on_rc", lambda st, ver, head, a: suites.append(ver))
    a = type("A", (), {"state": str(tmp_path), "since": "0.11.0", "dry_run": False, "cv": str(tmp_path)})()
    assert CGA.tick(a) == 0
    assert subs == ["0.11.0"] and suites == ["0.11.2"]
    assert "0.11.1" not in CGA.State(tmp_path).d["rounds"]


def test_promote_hold_list_and_unpromoted_table(tmp_path):
    """CV0 12-01：no_promote 全部、known 里 regressed／金标变化／bench 缺陷的不自动升；没升的列进总表。"""
    st = CGA.State(tmp_path)
    (tmp_path / "no_promote.json").write_text(json.dumps([{"bench": "seal-box", "book": "z", "why": "人核框"}]), encoding="utf-8")
    (tmp_path / "known.json").write_text(json.dumps([
        {"bench": "a", "book": "x", "status": "regressed", "cls": "regressed"},
        {"bench": "b", "book": "y", "status": "no_gold", "cls": "no_gold／金标变化", "rcls": "金标变化"},
        {"bench": "c", "book": "y", "status": "failed", "cls": "failed·不可信", "rcls": "bench 缺陷"},
        {"bench": "d", "book": "y", "status": "failed", "cls": "failed·跑崩", "rcls": "书层换钉·需重冻"}]), encoding="utf-8")
    h = CGA.promote_hold_list(st)
    assert [(e["bench"], e["book"]) for e in h] == [("seal-box", "z"), ("a", "x"), ("b", "y"), ("c", "y")]
    assert "人核框" in h[0]["why"] and "bench 缺陷" in h[3]["why"]
    t = tmp_path / "t.md"
    t.write_text("# t\n", encoding="utf-8")
    CGA.append_unpromoted(t, {"promoted": [1], "held": [{"id": 7, "bench": "a", "book": "x", "why": "已知 regressed"}],
                              "skipped": ["#8 b · y：no_gold，不升"]})
    s = t.read_text(encoding="utf-8")
    assert "没升基线的单" in s and "#7 a·x" in s and "#8 b · y" in s
