"""自动重算 W1 认页（triggers）、W2 配方回取与出单（recipe、plan）（GM2 12-04）。

数据全是本文件现造的：中心库用 sqlite 冒充（只建用到的几列），任务库、产物包用假对象。
真书回放（全唐文 12-02 批 5–9）不进测试，结果记在 ai-team ``domain/GM/GM2/`` 的回放报告里。"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

import pytest

from guji_manager.recompute import plan as P
from guji_manager.recompute import recipe as R
from guji_manager.recompute import triggers as T
from guji_manager.recompute.model import Recipe, Trigger

WS = "bk00000001"
PIN = "feedback/verdicts/char-segmentation/manual-cells/items.jsonl"


class _Cur:
    def __init__(self, c):
        self.c, self.description, self._r = c, None, []

    def execute(self, sql, params=()):
        cur = self.c.execute(sql.replace("%s", "?"), tuple(params or ()))
        self.description = cur.description
        self._r = cur.fetchall()
        return self

    def fetchall(self):
        return self._r

    def fetchone(self):
        return self._r[0] if self._r else None


class _Conn:
    """d1conn 的形状（%s 占位、cursor），底下是 sqlite。"""

    def __init__(self):
        self.c = sqlite3.connect(":memory:")
        self.c.executescript("""
            CREATE TABLE changes (rev INTEGER PRIMARY KEY, at TEXT, tbl TEXT, op TEXT, ws TEXT, pk TEXT);
            CREATE TABLE events (ws TEXT, src_path TEXT, id TEXT, stream TEXT, kind TEXT, book TEXT, u INTEGER,
                                 rev INTEGER, raw TEXT);
            CREATE TABLE ctx_ruling (ws TEXT, src_path TEXT, id TEXT, book TEXT, u INTEGER, rev INTEGER, raw TEXT);
            CREATE TABLE books (ws TEXT, book TEXT, raw TEXT, rev INTEGER);
            CREATE TABLE files (ws TEXT, src_path TEXT, raw TEXT);
            CREATE TABLE corpus_files (ws TEXT, src_path TEXT, sha256 TEXT);
            CREATE TABLE glyph_evictions (ws TEXT, instance_id TEXT, char TEXT, at TEXT);
            CREATE TABLE pending_current (ws TEXT, vol TEXT, cell TEXT, state TEXT, raw TEXT);
        """)

    def cursor(self):
        return _Cur(self.c)

    def change(self, rev, tbl, pk, op="insert", ws=WS, at="2026-12-02T12:00:00.000Z"):
        self.c.execute("INSERT INTO changes VALUES (?,?,?,?,?,?)", (rev, at, tbl, op, ws, json.dumps(pk)))

    def event(self, rev, stream, raw, *, book="001", kind=None, u=None, id_=None):
        self.c.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?)",
                       (WS, "feedback/x.jsonl", id_ or f"e{rev}", stream, kind, book, u, rev, json.dumps(raw)))


# ---------------------------------------------------------------- triggers


def test_pin_hit_parses_page_and_ignores_other_verdicts():
    h = T.pin_hit(5, [PIN, "029:133:1"])
    assert (h.book, h.page, h.step, h.kind, h.ref) == ("029", 133, "row_segment", "manual_cells", "029:133:1")
    assert T.pin_hit(5, json.dumps([PIN, "029:133:1"])).page == 133           # pk 是 JSON 文本也认
    assert T.pin_hit(5, ["feedback/verdicts/other/items.jsonl", "029:133:1"]) is None
    assert T.pin_hit(5, [PIN, "bad"]) is None


def test_hit_to_trigger_contract():
    t = T.pin_hit(7, [PIN, "001:74:5"]).trigger(WS)
    assert t == Trigger(book=WS, vol="001", page=74, step="row_segment", kind="manual_cells", rev=7,
                        event_id="001:74:5", force=True)


def test_event_hit_pin_state_needs_ledger():
    raw = {"target": {"book": "017"}, "payload": {"u": 19653, "v": "removed"}}
    row = {"id": "p1", "stream": "pin_state", "book": "017", "rev": 9, "raw": raw}
    assert isinstance(T.event_hit(row), LookupError)                      # 没给身份账：进余项
    h = T.event_hit(row, u_page=lambda b, u: 42 if (b, u) == ("017", 19653) else None)
    assert (h.page, h.step, h.kind) == (42, "char_decide", "pin_state")
    assert h.trigger(WS).force


def test_event_hit_rulings():
    row = {"id": "r1", "stream": "events", "book": "055", "kind": "confirm", "rev": 3, "u": None,
           "raw": {"target": {"unit": "cell", "key": "055:10:2:18"}, "payload": {"v": "confirm"}}}
    h = T.event_hit(row)
    assert (h.book, h.page, h.step, h.kind) == ("055", 10, "char_decide", "ruling")
    # 有 u 且给了身份账：按账（格号可能已换）
    row2 = {**row, "u": 1811}
    assert T.event_hit(row2, u_page=lambda b, u: 11).page == 11
    # 文意裁定
    row3 = {**row, "raw": {"target": {"unit": "cell", "key": "055:10:2:18", "step": "context_decide"}}}
    assert T.event_hit(row3).kind == "ctx_ruling" and T.event_hit(row3).step == "context_decide"
    # 待审提示、身份账流：不相干
    assert T.event_hit({**row, "kind": "needs_review"}) is None
    assert T.event_hit({**row, "stream": "uid"}) is None
    # 认不出页
    assert isinstance(T.event_hit({**row, "raw": {"target": {}, "payload": {}}}), LookupError)


def test_yaml_page_diff_only_page_keys_trigger():
    old = {"corpus": 82, "params": {"seal_detect": {"overrides": {92: [1], 7: [2]}},
                                    "char_decide": {"x": 1}}, "vline_overrides": {"3": "a"}}
    new = {"corpus": 83, "params": {"seal_detect": {"overrides": {92: [9], 7: [2], 99: [3]}},
                                    "char_decide": {"x": 2}}, "vline_overrides": {"3": "a", "5": "b"}}
    pages, other = T.yaml_page_diff(old, new)
    assert pages == {5: "border_detect", 92: "seal_detect", 99: "seal_detect"}
    assert set(other) == {"corpus", "params.char_decide.x"}
    assert T.yaml_page_diff(old, old) == ({}, [])


def test_earliest_and_merge():
    assert T.earliest(["char_decide", "row_segment", "seed_admit"]) == "row_segment"
    assert T.earliest(["context_decide", "seed_admit"]) == "context_decide"
    assert T.earliest(["unknown_step", "row_segment"]) == "unknown_step"       # 不认识的当最早（多跑不漏）


@pytest.fixture
def db():
    c = _Conn()
    c.change(100, "verdicts", [PIN, "001:74:5"])
    c.change(101, "verdicts", [PIN, "001:161:3"], op="update")
    c.change(102, "verdicts", [PIN, "004:47:2"], op="delete")
    c.change(103, "verdicts", [PIN, "026:9:1"])                               # 排除名单里的册
    c.change(104, "verdicts", [PIN, "009:1:1"], ws="other")                    # 别的书
    c.change(105, "source_files", [PIN])
    c.event(106, "events", {"target": {"unit": "cell", "key": "001:5:1:1"}}, kind="confirm")
    c.event(107, "pin_state", {"target": {"book": "001"}, "payload": {"u": 7, "v": "removed"}})
    c.change(108, "verdicts", [PIN, "001:300:1"])                              # 区间外
    return c


def test_scan_pins_exclude_and_kinds(db):
    sc = T.scan(db, WS, 99, 107, exclude={"026": "改 yaml 待升钉"}, u_page=lambda b, u: 8)
    assert sc.pages() == {"001": {8: "char_decide", 74: "row_segment", 161: "row_segment"},
                          "004": {47: "row_segment"}}
    assert sc.skipped == {"026": "改 yaml 待升钉"}
    assert [t.kind for t in sc.triggers if t.vol == "001"].count("manual_cells") == 2
    assert sc.rev_to == 107
    # 人裁／AI 裁定缺省不进；显式开了才进
    sc2 = T.scan(db, WS, 99, 107, kinds=T.ALL_KINDS, u_page=lambda b, u: 8)
    assert 5 in sc2.pages()["001"]
    # 排除名单读不到：保守按排除
    def boom(_):
        raise RuntimeError("x")
    sc3 = T.scan(db, WS, 99, 107, exclude=boom, kinds={T.KIND_PIN})
    assert sc3.hits == [] and set(sc3.skipped) == {"001", "004", "026"}


def _item(vol, cell, alt=(), cands=(), ai=None, state="open", ws=WS):
    doc = {"alt": [{"c": c, "p": c} for c in alt], "cands": {"list": [{"c": c} for c in cands]}}
    if ai:
        doc["ai"] = {"c": ai}
    return (ws, vol, cell, state, json.dumps({"cell": cell, "doc": doc}, ensure_ascii=False))


def test_scan_glyph_lib_pending_pages():
    c = _Conn()
    c.change(200, "glyph_exemplars", [WS, "巾", "v2:059:153:4:20"], op="delete")
    c.change(201, "glyph_evictions", ["v2:035:92:9:22", "2026-12-05T08:38:47+00:00"])
    c.c.execute("INSERT INTO glyph_evictions VALUES (?,?,?,?)", (WS, "v2:035:92:9:22", "場", "t"))
    c.change(202, "glyph_exemplars", ["other", "也", "v2:001:1:1:1"], ws="other")  # 别的书：不认
    c.c.executemany("INSERT INTO pending_current VALUES (?,?,?,?,?)", [
        _item("057", "101:1:6", alt=["也"], cands=["巾"]),                       # 候选含巾 → 101 页
        _item("058", "28:1:22", ai="巾"),                                        # ai 字也算
        _item("059", "183:2:5", alt=["場", "塲"]),                               # 撤库的場
        _item("059", "10:1:1", alt=["也"]),                                     # 候选里没有动过的字
        _item("026", "5:1:1", alt=["巾"]),                                      # 排除名单
        _item("057", "9:1:1", alt=["巾"], state="resolved"),                    # 已结案（视图里 state 不是 open）
    ])
    sc = T.scan(c, WS, 199, 202, exclude={"026": "x"})
    assert sc.pages() == {"057": {101: "glyph_match"}, "058": {28: "glyph_match"}, "059": {183: "glyph_match"}}
    assert all(t.force and t.kind == T.KIND_GLYPH for t in sc.triggers)
    assert sc.skipped == {"026": "x"}
    t183 = next(t for t in sc.triggers if t.vol == "059")
    assert t183.rev == 201 and "場" in t183.event_id
    # 不开这一类就不认；区间外不认
    assert T.scan(c, WS, 199, 202, kinds={T.KIND_PIN}).hits == []
    assert T.scan(c, WS, 201, 202).hits == []


def test_scan_pin_state_without_ledger_goes_to_leftovers(db):
    sc = T.scan(db, WS, 106, 107)
    assert sc.hits == [] and len(sc.leftovers) == 1 and "u7" in sc.leftovers[0]


def test_scan_yaml(db):
    db.change(110, "books", ["001"], op="update")
    y = "corpus: 83\nparams:\n  seal_detect:\n    overrides:\n      12: [a]\n"
    db.c.execute("INSERT INTO books VALUES (?,?,?,?)", (WS, "001", y, 110))
    sc = T.scan(db, WS, 109, 110, prev_yaml=lambda b: {"corpus": 82})
    assert sc.pages() == {"001": {12: "seal_detect"}}
    assert any("corpus" in n for n in sc.notes)
    sc2 = T.scan(db, WS, 109, 110)                                   # 没有上一版：不触发，只记
    assert sc2.hits == [] and "不能按页 diff" in sc2.notes[0]


def test_since_returns_triggers(db):
    ts = T.since(WS, 99, 102, conn=db, exclude=None)
    assert {(t.vol, t.page) for t in ts} == {("001", 74), ("001", 161), ("004", 47)}
    assert all(t.book == WS and t.force for t in ts)


def test_rev_times(db):
    assert T.rev_times(db, WS, [100, 101]) == {100: "2026-12-02T12:00:00.000Z", 101: "2026-12-02T12:00:00.000Z"}


def test_cross_check():
    d = T.cross_check({"001": {74, 161}}, {"001": {161, 9}, "002": {3}})
    assert d == {"001": {"only_events": [74], "only_stale": [9]}, "002": {"only_stale": [3]}}


# ---------------------------------------------------------------- recipe

CV = "6a6e4084bc6bf11e1c23405b6b1617e038317c25"
REV = "33f4bb8ffe4b2bb532f54467e20ebd26c26629a0"
PARAMS = {"seed_admit": {"group_flow_ref_alias": {"間": "閒"}}}


def _man(**v):
    return {"versions": {"cv": "0.7.104", "cv_commit": CV, "corpus": 84, "glyph_pin": None, "code": 11, **v}}


def _job(spec=None, id_=17129, status="succeeded"):
    s = {"kind": "rerun", "cv": CV, "pipeline": "keben_body_v2", "params": PARAMS, "book_overrides": {}, "env": {}}
    s.update(spec or {})
    return {"id": id_, "status": status, "spec": s}


def test_from_job_fills_pins_from_manifest():
    r = R.from_job("001", "L1", _man(), [_job()])
    assert r.source_job == 17129 and r.cv == CV and r.pipeline == "keben_body_v2" and r.params == PARAMS
    assert r.override == {"cv_version": "0.7.104", "corpus": 84, "code": 11}
    assert r.book_code == "k11" and r.manager_min == R.MANAGER_FLOOR and not r.problems
    assert any("@alt" in n for n in r.notes)                          # cv 0.7.104 < 0.10.26 提示


def test_from_job_prefers_job_book_code_over_manifest():
    j = _job({"book_code": {"k": 11, "rev": REV}, "book_overrides": {"code": 11, "corpus": 87, "cv_version": "0.7.104"},
              "manager_min": "0.7.90"})
    r = R.from_job("001", "L2", _man(corpus=87, code=13), [j])
    assert r.book_code == f"k11@{REV}" and r.override["code"] == 11 and r.manager_min == "0.7.90"
    assert not r.problems and any("照单子" in n for n in r.notes)


def test_from_job_problems():
    assert any("找不到" in p for p in R.from_job("001", "L", _man(), []).problems)
    r = R.from_job("001", "L", _man(), [_job({"book_overrides": {"corpus": 99}})])
    assert any("corpus" in p for p in r.problems)
    r = R.from_job("001", "L", _man(), [_job({"env": {"GUJI_CODE_DRIFT": "warn"}})])
    assert any("放过开关" in p for p in r.problems)
    r = R.from_job("001", "L", _man(cv_commit="f" * 40), [_job()])
    assert any("cv 提交" in p for p in r.problems)
    r = R.from_job("001", "L", _man(), [_job(id_=1), _job(id_=2)])
    assert any("2 张" in p for p in r.problems)


def test_params_vs_book():
    layers = [["基础配置", {"seed_admit": {"a": 1}}], ["册 yaml", {"char_decide": {"b": [1]}}], ["运行覆盖", {"x": {"c": 1}}]]
    assert R.params_vs_book({"char_decide": {"a": 1, "b": [1]}}, layers) == {}
    miss = R.params_vs_book({"seed_admit": {"a": 2, "c": 1}, "x": {"c": 1}}, layers)
    assert set(miss) == {"seed_admit", "x"} and any("书层没写" in m for m in miss["seed_admit"])


def test_corpus_problem_drift():
    led = {"rows": [{"n": 82}, {"n": 83}]}
    assert "配方漂移" in R.corpus_problem("010", 82, led) and "main=82 账=83" in R.corpus_problem("010", 82, led)
    assert "账领先 main" in R.corpus_problem("010", 82, led)          # 账 83 > main 82
    assert "账落后 main" in R.corpus_problem("010", 84, {"rows": [{"n": 84}, {"n": 83}]})   # 账末行 83 < main 84（回钉过）
    assert R.corpus_problem("010", 83, led) is None
    assert "没有总号" in R.corpus_problem("010", 70, led)
    assert R.corpus_problem("010", None, led) is None


def test_precheck():
    r = R.from_job("001", "L", _man(), [_job()])
    led = {"rows": [{"n": 84}]}
    layers = [["册 yaml", PARAMS]]
    probs = R.precheck(r, layers=layers, corpus_ledger=led)
    assert len(probs) == 1 and "k11" in probs[0]                          # 书级代码没定到提交
    r.book_code = f"k11@{REV}"
    assert R.precheck(r, layers=layers, corpus_ledger=led) == []
    assert R.precheck(r, layers=None, corpus_ledger=led)                    # 读不到书层：不猜
    assert R.precheck(r, layers=layers, corpus_ledger=led, corpus_verify=lambda b, n: "改了")
    assert R.precheck(r, layers=layers, corpus_ledger=led, manager_version="0.7.80")


def test_corpus_verify_db():
    c = _Conn()
    c.c.execute("INSERT INTO files VALUES (?,?,?)", (WS, "config/corpus-pack/pins/001.json",
                                                       json.dumps({"rows": [{"n": 84, "global": 32, "book": 89, "vol": None}]})))
    man = {"items": [{"root": "ws", "path": "corpus/a.txt", "sha256": "aaa"},
                     {"root": "repo", "path": "x", "sha256": "zzz"}]}
    c.c.execute("INSERT INTO files VALUES (?,?,?)", (WS, "config/corpus-pack/v89/manifest.json", json.dumps(man)))
    c.c.execute("INSERT INTO corpus_files VALUES (?,?,?)", (WS, "corpus/a.txt", "aaa"))
    v = R.corpus_verify_db(c, WS)
    assert v("001", 84) is None
    assert "没有总号" in v("001", 85)
    c.c.execute("UPDATE corpus_files SET sha256 = 'bbb'")
    assert "已改" in R.corpus_verify_db(c, WS)("001", 84)


def test_book_layers_db():
    c = _Conn()
    c.c.execute("INSERT INTO books VALUES (?,?,?,?)", (WS, "001", "params:\n  seed_admit:\n    a: 1\n", 1))
    c.c.execute("INSERT INTO files VALUES (?,?,?)", (WS, "config/book_defaults.yaml", "params:\n  row_segment:\n    b: 2\n"))
    assert R.book_layers_db(c, WS, "001") == [["基础配置", {"row_segment": {"b": 2}}], ["册 yaml", {"seed_admit": {"a": 1}}]]
    assert R.book_layers_db(c, WS, "002") is None


def test_ptr_time_and_main_at():
    assert R.ptr_time("2026-12-02 16:45:07.5+00:00") == "20261202T164507Z"
    assert R.ptr_time(dt.datetime(2026, 12, 2, 8, 45, 7, tzinfo=dt.timezone(dt.timedelta(hours=-8)))) == "20261202T164507Z"
    assert R.ptr_time("20261202T164507Z") == "20261202T164507Z"
    h = [("20261202T133100Z", "fin4"), ("20261202T140519Z", "fin6")]
    assert R.main_at(h, "2026-12-02T13:38:00Z") == h[0]
    assert R.main_at(h) == h[1]
    assert R.main_at(h, "2026-12-01T00:00:00Z") is None


def test_code_str_roundtrip():
    assert R.code_str({"k": 11, "rev": REV}) == f"k11@{REV}" and R.code_parts(f"k11@{REV}") == (11, REV)
    assert R.code_str({"k": 13, "rev": None}) == "k13" and R.code_parts("k13") == (13, None)


# ---------------------------------------------------------------- plan


def _rc(vol, **kw):
    r = Recipe(vol=vol, main_label=f"main-{vol}", source_job=1, cv=CV, override={"corpus": 80}, params=PARAMS,
               book_code=f"k13@{REV}", manager_min="0.7.86", pipeline="keben_body_v2")
    for k, v in kw.items():
        setattr(r, k, v)
    return r


def _t(vol, page, step="row_segment", rev=10, kind="manual_cells", force=True):
    return Trigger(book=WS, vol=vol, page=page, step=step, kind=kind, rev=rev, event_id=f"{vol}:{page}", force=force)


def test_group_merges_per_vol_and_takes_earliest_step():
    ts = [_t("001", 161, rev=11), _t("001", 74, rev=12), _t("001", 74, step="char_decide", kind="ruling", force=False),
          _t("004", 47, step="char_decide", kind="ruling", force=False)]
    jobs = P.group(ts, recipe_of=lambda b, v: _rc(v))
    assert [(j.vol, j.pages, j.step_from, j.force) for j in jobs] == \
        [("001", [74, 161], "row_segment", True), ("004", [47], "char_decide", False)]
    assert jobs[0].rev_to == 12 and jobs[0].ok()


def test_group_busy_and_quiet_window():
    ts = [_t("001", 1, rev=10), _t("002", 2, rev=20)]
    held = {}
    now = dt.datetime(2026, 12, 2, 13, 0, tzinfo=dt.timezone.utc)
    jobs = P.group(ts, recipe_of=lambda b, v: _rc(v), busy=lambda b, v: v == "001", now=now,
                   rev_at={10: "2026-12-02T12:00:00Z", 20: "2026-12-02T12:45:00Z"}, held=held)
    assert jobs == [] and set(held) == {(WS, "001"), (WS, "002")} and "静默" in held[(WS, "002")]
    jobs = P.group(ts, recipe_of=lambda b, v: _rc(v), now=now + dt.timedelta(minutes=20),
                   rev_at={10: "2026-12-02T12:00:00Z", 20: "2026-12-02T12:45:00Z"})
    assert [j.vol for j in jobs] == ["001", "002"]
    held = {}
    assert P.group(ts, recipe_of=lambda b, v: _rc(v), now=now, rev_at={}, held=held) == [] and len(held) == 2


def test_submit_argv_and_spec():
    j = P.group([_t("058", 124), _t("058", 28)], recipe_of=lambda b, v: _rc(v), rev_from=5, rev_to=9)[0]
    a = P.submit_argv(j)
    assert a[:3] == ["guji", "job", "submit"]
    kv = {a[i]: a[i + 1] for i in range(3, len(a) - 1) if a[i].startswith("--")}
    assert kv["--book-id"] == WS and kv["--book"] == "058" and kv["--pages"] == "28,124" and kv["--from"] == "row_segment"
    assert kv["--base"] == "main-058" and kv["--book-code"] == f"k13@{REV}" and kv["--manager-min"] == "0.7.86"
    assert json.loads(kv["--override"]) == {"corpus": 80} and json.loads(kv["--params"]) == PARAMS
    assert "--no-force" not in a and not any("DRIFT" in x or "no-base-check" in x or x.startswith("--allow") for x in a)
    assert kv["--change"] == "rc058-9"
    s = P.spec(j)
    assert s["book_code"] == {"k": 13, "rev": REV} and s["pages"] == "28,124" and s["base"] == "main-058"
    j.recipe.problems.append("x")
    assert not j.ok()


def test_compare():
    auto = {"book": "001", "pages": "74,161", "steps": {"from": "row_segment"}, "force": True,
            "book_overrides": {"cv_version": "0.7.104", "corpus": 84}}
    hand = {"book": "001", "pages": "161,74", "steps": {"from": "row_segment"},
            "book_overrides": {"corpus": 87, "cv_version": "v0.7.104"}}
    assert P.compare(auto, hand) == [("book_overrides", {"cv_version": "0.7.104", "corpus": 84},
                                      {"corpus": 87, "cv_version": "0.7.104"})]
    assert P.compare({"pages": "3-5"}, {"pages": "3,4,5"}, fields=("pages",)) == []


# ---------------------------------------------------------------- text_decision（12-12 起单字人裁不在 events）


class _FakeDC:
    def __init__(self, rows):
        self.rows, self.since = rows, None

    def iter_since_ingested(self, ws, since, **kw):
        self.since = since
        yield from self.rows


def test_scan_text_decision_hits(db):
    dc = _FakeDC([{"id": "d1", "book": "001", "cellKey": "001:12:3:4"},
                  {"id": "d2", "book": "001", "cellKey": "20:2:1"},           # 缺册号的键：册取行里的 book
                  {"id": "d3", "book": "026", "cellKey": "026:9:1:1"},        # 排除名单里的册
                  {"id": "d4", "book": "001"},                                 # 没 cellKey：进余项
                  {"id": "d5", "book": "001", "cellKey": "001:99:1:1"}])      # 账里见过的：跳过
    sc = T.scan(db, WS, 99, 107, exclude={"026": "x"}, kinds={T.KIND_RULING}, decision_since="2026-12-02T12:00:00Z",
                decision_seen=frozenset({"dec:d5"}), decision_client=dc)
    assert dc.since == "2026-12-02T06:00:00.000Z"                            # 往前退 6 小时
    dec = [t for t in sc.triggers if str(t.event_id).startswith("dec:")]          # fixture 里 events 的 e106 另算
    assert {(t.vol, t.page) for t in dec} == {("001", 12), ("001", 20)}
    assert {t.event_id for t in dec} == {"dec:d1", "dec:d2"} and {t.rev for t in dec} == {107} and all(t.step == "char_decide" for t in dec)
    assert len(sc.leftovers) == 1 and "dec:d4" in sc.leftovers[0] and "026" in sc.skipped


def test_scan_text_decision_only_when_ruling_kind_and_since(db):
    dc = _FakeDC([{"id": "d1", "book": "001", "cellKey": "001:12:3:4"}])
    T.scan(db, WS, 99, 107, kinds=set(T.DEFAULT_KINDS), decision_since="2026-12-02T12:00:00Z", decision_client=dc)
    assert dc.since is None                                                       # 缺省 kinds 不含人裁：不读
    T.scan(db, WS, 99, 107, kinds={T.KIND_RULING}, decision_client=dc)
    assert dc.since is None                                                       # 不给 since 不读


def test_drift_gate():
    ahead = R.corpus_problem("010", 82, {"rows": [{"n": 82}, {"n": 83}]})
    behind = R.corpus_problem("010", 84, {"rows": [{"n": 84}, {"n": 83}]})
    assert R.drift_gate([ahead]) == "recipe_ledger_ahead"
    assert R.drift_gate(["x", behind]) == "recipe_ledger_behind"
    assert R.drift_gate(["配方漂移"]) == "recipe" and R.drift_gate([]) == "recipe"
