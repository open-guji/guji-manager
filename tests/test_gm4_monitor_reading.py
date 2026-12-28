"""日检「书文≠最新人裁」「SUPERSEDED_ORPHAN」取文意栏（12-27 殿本己／已／巳 30 格误报）。"""
import importlib.util
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location("gm4_monitor_t", ROOT / "tools" / "gm4_monitor.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules["gm4_monitor_t"] = m
    spec.loader.exec_module(m)
    return m


def _out(capsys):
    return [json.loads(l) for l in capsys.readouterr().out.splitlines() if l.startswith("{")]


_CARDS = []


def _fake_q(rows_td, rows_ev=()):
    def q(sql):
        if "from pending_live" in sql:
            return list(_CARDS)
        if sql.startswith("select distinct book"):
            return [{"book": "01"}]
        if "from events" in sql:
            return list(rows_ev)
        return list(rows_td)
    return q


class _Norm:
    def __init__(self, m):
        self.map = m

    def same(self, a, b):
        return self.map.get(a, a) == self.map.get(b, b)


def _norm(monkeypatch, m):
    import guji_manager.review.latest_human as LH
    monkeypatch.setattr(LH, "norm_for", lambda *a, **k: _Norm(m))


def test_text_vs_latest_uses_reading(monkeypatch, capsys):
    g = _load()
    _norm(monkeypatch, {"删": "刪"})
    td = [{"u": 1, "value": "巳", "ts": "2026-09-06T00:00:00Z", "consumed": 1, "sb": "x", "extra": {"reading": "已"}},
          {"u": 2, "value": "巳", "ts": "2026-09-06T00:00:00Z", "consumed": 1, "sb": "x", "extra": None}]
    monkeypatch.setattr(g, "q", _fake_q(td))
    monkeypatch.setattr(g, "_bt_chars", lambda bt, ws, vol: {1: "已", 2: "已"})
    g.text_vs_latest_human("/nonexistent", ["96mid1ogzk"])
    row = [r for r in _out(capsys) if r["tag"].endswith("TEXT_VS_LATEST_HUMAN_CELLS")][0]
    assert row["value"] == 1          # u1 有文意栏「已」＝书文，不算；u2 没有文意栏，刻形巳≠已，算 1


def test_superseded_orphan_reading_and_winner_by_u(monkeypatch, capsys):
    g = _load()
    _norm(monkeypatch, {"删": "刪"})
    td = [{"id": "a", "u": 1, "value": "巳", "ts": "T1", "cv": "superseded", "kind": "confirm", "extra": {"reading": "已"}},
          {"id": "b", "u": 2, "value": "巳", "ts": "T1", "cv": "superseded", "kind": "confirm", "extra": None},
          {"id": "c", "u": 3, "value": "巳", "ts": "T1", "cv": "superseded", "kind": "confirm", "extra": None},
          {"id": "d", "u": 3, "value": "已", "ts": "T2", "cv": "1.0", "kind": "confirm", "extra": None}]   # u3 有更新的赢家
    monkeypatch.setattr(g, "q", _fake_q(td))
    monkeypatch.setattr(g, "_bt_chars", lambda bt, ws, vol: {1: "已", 2: "已", 3: "已"})
    g.superseded_orphans("/nonexistent", ["96mid1ogzk"])
    row = [r for r in _out(capsys) if r["tag"].endswith("SUPERSEDED_ORPHAN")][0]
    assert row["detail"]["orphan_total"] == 2       # u1、u2 无赢家；u3 有
    assert row["detail"]["text_already_equal"] == 1  # u1 文意栏「已」＝书文
    assert row["value"] == 1                         # u2 刻形巳≠已


def test_empty_norm_table_reports_missing_not_diff(monkeypatch, capsys):
    """归一表读空（0 条）＝没读到数据：报 MISSING，不当「这书没有归一」去报真差异（12-28 殿本删→刪、全唐文內→内误报）。"""
    g = _load()
    _norm(monkeypatch, {})
    td = [{"u": 1, "value": "删", "ts": "T", "consumed": 1, "sb": "x", "extra": None}]
    monkeypatch.setattr(g, "q", _fake_q(td))
    monkeypatch.setattr(g, "_bt_chars", lambda bt, ws, vol: {1: "刪"})
    g.text_vs_latest_human("/nonexistent", ["96mid1ogzk"])
    g.superseded_orphans("/nonexistent", ["96mid1ogzk"])
    rows = _out(capsys)
    for suffix in ("TEXT_VS_LATEST_HUMAN_CELLS", "SUPERSEDED_ORPHAN"):
        r = [x for x in rows if x["tag"].endswith(suffix)]
        assert len(r) == 1 and r[0]["value"] is None and r[0]["quality"] == "MISSING", rows


def test_text_vs_latest_accepts_carved_form_and_skips_empty_latest(monkeypatch, capsys):
    """书文等于票上的刻形字也算对得上（殿本厯／歷：文意栏歷、书文跟刻形厯）；最新裁定是空字（无法识别）＝没有要落的字，不比。"""
    g = _load()
    _norm(monkeypatch, {"x": "y"})
    td = [{"u": 1, "value": "厯", "ts": "2026-12-01T00:00:00Z", "consumed": 1, "sb": "x", "extra": {"reading": "歷"}},          # 书文厯＝刻形，对得上
          {"u": 2, "value": "丼", "ts": "2026-12-01T00:00:00Z", "consumed": 1, "sb": "x", "extra": None},
          {"u": 2, "value": "", "ts": "2026-12-02T00:00:00Z", "consumed": 1, "sb": "x", "extra": None},                          # 之后用户判无字：不比
          {"u": 3, "value": "錯", "ts": "2026-12-01T00:00:00Z", "consumed": 1, "sb": "x", "extra": None}]                         # 书文鍇，两个字都不是：算 1
    monkeypatch.setattr(g, "q", _fake_q(td))
    monkeypatch.setattr(g, "_bt_chars", lambda bt, ws, vol: {1: "厯", 2: "□", 3: "鍇"})
    g.text_vs_latest_human("/nonexistent", ["995ejelvk0"])
    row = [r for r in _out(capsys) if r["tag"].endswith("TEXT_VS_LATEST_HUMAN_CELLS")][0]
    assert row["value"] == 1 and row["n"] == 2


def test_text_vs_latest_recent_vote_is_pending_not_diff(monkeypatch, capsys):
    """人裁晚于书文快照（不到 2 小时）＝待落，单列；超过才算漏落（12-28 殿本 8 格 04:30Z 票被 04:48Z 快照当成差异）。"""
    import datetime as dt
    g = _load()
    _norm(monkeypatch, {"x": "y"})
    monkeypatch.setattr(g, "_bt_snapshot_time", lambda bt: dt.datetime(2026, 12, 28, 5, 0, tzinfo=dt.timezone.utc))
    td = [{"u": 1, "value": "烱", "ts": "2026-12-28T04:30:00Z", "consumed": 1, "sb": "x", "extra": None},     # 快照前 30 分钟：待落
          {"u": 2, "value": "烱", "ts": "2026-12-28T01:00:00Z", "consumed": 1, "sb": "x", "extra": None}]     # 快照前 4 小时：漏落
    monkeypatch.setattr(g, "q", _fake_q(td))
    monkeypatch.setattr(g, "_bt_chars", lambda bt, ws, vol: {1: "燗", 2: "燗"})
    g.text_vs_latest_human("/nonexistent", ["96mid1ogzk"])
    row = [r for r in _out(capsys) if r["tag"].endswith("TEXT_VS_LATEST_HUMAN_CELLS")][0]
    assert row["value"] == 1 and row["detail"]["pending_new_cells"] == 1


def test_text_vs_latest_open_card_is_not_missed_landing(monkeypatch, capsys):
    """网站上开着待审卡的格＝已挂待审，不当漏落（12-28 ZM：殿本 02 u1302、42 u7973）。"""
    g = _load()
    _norm(monkeypatch, {"x": "y"})
    td = [{"u": 1, "value": "歷", "ts": "2026-12-01T00:00:00Z", "consumed": 1, "sb": "x", "extra": None},
          {"u": 2, "value": "歷", "ts": "2026-12-01T00:00:00Z", "consumed": 1, "sb": "x", "extra": None}]
    monkeypatch.setattr(g, "q", _fake_q(td))
    _CARDS[:] = [{"u": 1}]
    try:
        monkeypatch.setattr(g, "_bt_chars", lambda bt, ws, vol: {1: "厯", 2: "厯"})
        g.text_vs_latest_human("/nonexistent", ["96mid1ogzk"])
    finally:
        _CARDS[:] = []
    row = [r for r in _out(capsys) if r["tag"].endswith("TEXT_VS_LATEST_HUMAN_CELLS")][0]
    assert row["value"] == 1 and row["detail"]["on_open_card_cells"] == 1


def test_write_registry_gate_reports_zero_and_nonzero(monkeypatch, capsys):
    m = _load()
    m.OUT.clear() if hasattr(m, "OUT") else None

    def fake(sql):
        if "FROM changes" in sql:
            return [{"n": 2}]
        if "JOIN" not in sql and "FROM books" in sql:
            return [{"n": 1365}]
        return [{"ws": "w1", "n": 3}]
    monkeypatch.setattr(m, "q", fake)
    m.write_registry_gate()
    out = _out(capsys)
    byt = {o["tag"]: o for o in out}
    assert any("CHANGES_WS_NULL" in t and o["value"] == 2 for t, o in byt.items())
    assert any("BOOKS_UNREGISTERED" in t and o["value"] == 3 for t, o in byt.items())
    monkeypatch.setattr(m, "q", lambda sql: [{"n": 0}] if "FROM changes" in sql or "count(*)" in sql and "JOIN" not in sql else [])
    m.write_registry_gate()
    out = _out(capsys)
    assert any("BOOKS_UNREGISTERED" in o["tag"] and o["value"] == 0 for o in out)
def test_held_human_diff(monkeypatch, capsys):
    g = _load()
    _norm(monkeypatch, {"删": "刪"})
    # u1 有文意栏＝书文（一致）；u2 裁定字≠书文，没卡；u3 同 u2 但有开卡；u4 同 u2 但已核；u5 不在停落名单
    td = [{"u": u, "value": "巳", "ts": "2026-09-06T00:00:00Z", "consumed": 1, "sb": "x", "extra": {"reading": rd}}
          for u, rd in ((1, "已"), (2, "己"), (3, "己"), (4, "己"), (5, "己"))]
    monkeypatch.setattr(g, "q", _fake_q(td))
    _CARDS[:] = [{"u": 3}]
    monkeypatch.setattr(g, "_bt_chars", lambda bt, ws, vol: {u: "已" for u in range(1, 6)})
    monkeypatch.setattr(g, "_bt_pages", lambda bt, ws, vol: {})
    monkeypatch.setattr(g, "_held_lists", lambda ws: {"1": ({1, 2, 3, 4}, set())})
    monkeypatch.setattr(g, "_held_reviewed", lambda ws, path=None: {} if path else {("1", 4): "2026-12-01T00:00:00Z"})
    g.text_vs_latest_human("/nonexistent", ["96mid1ogzk"])
    _CARDS[:] = []
    row = [r for r in _out(capsys) if r["tag"].endswith("HELD_HUMAN_DIFF_N")][0]
    assert row["value"] == 1                       # 只有 u2
    assert row["detail"]["on_open_card_cells"] == 1 and row["detail"]["reviewed_cells"] == 1


def test_hold_batch_excluded_from_latest(monkeypatch, capsys):
    g = _load()
    _norm(monkeypatch, {"删": "刪"})
    seen = []

    def q(sql):
        seen.append(sql)
        if "from pending_live" in sql:
            return []
        if sql.startswith("select distinct book"):
            return [{"book": "01"}]
        if "from events" in sql:
            return []
        if "batch in (" in sql:
            return [{"u": 1}]
        return [{"u": 1, "value": "甲", "ts": "2026-12-01T00:00:00Z", "consumed": 1, "sb": "x", "extra": None}]
    monkeypatch.setattr(g, "q", q)
    monkeypatch.setattr(g, "_hold_batches", lambda ws: {"HB"})
    monkeypatch.setattr(g, "_bt_chars", lambda bt, ws, vol: {1: "乙"})
    g.text_vs_latest_human("/nonexistent", ["w"])
    assert any("batch<>'HB'" in s for s in seen)
    row = [r for r in _out(capsys) if r["tag"].endswith("TEXT_VS_LATEST_HUMAN_CELLS")][0]
    assert row["value"] == 1 and row["detail"]["waiting_user_hold_batch_cells"] == 1


def test_every_emitted_metric_is_registered_in_tags():
    """脚本里 emit 的每个指标名都必须在 TAGS 里（12-28 human_origin_* 漏登记，当天跑才发现 KeyError）。"""
    import ast
    g = _load()
    tree = ast.parse((ROOT / "tools" / "gm4_monitor.py").read_text(encoding="utf-8"))
    names = {n.args[0].value for n in ast.walk(tree)
             if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "emit" and n.args
             and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)}
    assert names, "没扫到 emit 调用"
    assert not (names - set(g.TAGS)), f"emit 了但没登记 TAGS：{sorted(names - set(g.TAGS))}"


def test_one_step_failing_does_not_stop_others_but_marks_red(monkeypatch, capsys):
    g = _load()
    g.FAILED.clear()
    ran = []

    def bad():
        raise KeyError("boom")

    def good():
        ran.append(1)
    g._step(bad)
    g._step(good)
    assert ran == [1] and len(g.FAILED) == 1
    rows = _out(capsys)
    assert any(r["tag"].endswith("MONITOR_STEP_FAILED") and r["value"] == 1 for r in rows)
    g.FAILED.clear()


def test_known_diff_baseline_and_superseded_rows_still_count(monkeypatch, capsys):
    """基线里已登记的差异不进 diff_n（裁定没变）；裁定变新就重报；consumed_ver=superseded 的行照样算最新人裁（CV0 344 格）。"""
    g = _load()
    _norm(monkeypatch, {"删": "刪"})
    td = [{"u": 1, "value": "變", "ts": "2026-11-16T00:19:41Z", "consumed": 1, "cv": "superseded", "sb": "x", "extra": None},
          {"u": 2, "value": "變", "ts": "2026-12-20T00:00:00Z", "consumed": 1, "cv": "superseded", "sb": "x", "extra": None}]
    monkeypatch.setattr(g, "q", _fake_q(td))
    monkeypatch.setattr(g, "_bt_chars", lambda bt, ws, vol: {1: "𬽠", 2: "𬽠"})
    monkeypatch.setattr(g, "_held_reviewed", lambda ws, path=None: {("1", 1): "2026-11-16T00:19:41Z", ("1", 2): "2026-11-16T00:19:41Z"} if path else {})
    g.text_vs_latest_human("/nonexistent", ["995ejelvk0"])
    row = [r for r in _out(capsys) if r["tag"].endswith("TEXT_VS_LATEST_HUMAN_CELLS")][0]
    assert row["value"] == 1 and row["detail"]["known_baseline_cells"] == 1      # u1 基线；u2 裁定比基线新→重报


def test_q_retries_connection_reset_then_gives_up_and_deadline(monkeypatch):
    g = _load()
    monkeypatch.setenv("GUJI_DATA_TOKEN_READ", "x")
    monkeypatch.setattr(g.time, "sleep", lambda s: None)
    calls = []

    class R:
        def read(self):
            return b'{"columns":["a"],"rows":[[1]]}'

    def flaky(req, timeout=None):
        calls.append(timeout)
        if len(calls) < 3:
            raise ConnectionResetError("reset")
        return R()
    monkeypatch.setattr(g.urllib.request, "urlopen", flaky)
    assert g.q("select 1") == [{"a": 1}] and len(calls) == 3 and calls[0] == g.Q_TIMEOUT_S
    calls.clear()
    monkeypatch.setattr(g.urllib.request, "urlopen", lambda req, timeout=None: (_ for _ in ()).throw(ConnectionResetError("x")))
    import pytest
    with pytest.raises(ConnectionResetError):
        g.q("select 1")
    monkeypatch.setattr(g, "T0", 0)                      # 总时限已过
    with pytest.raises(g.MonitorDeadline):
        g.q("select 1")


def test_ghost_reopen_cards_batches_previous_row_lookup(monkeypatch, capsys):
    g = _load()
    monkeypatch.setattr(g, "WS_ALL", ["w1"])
    sqls = []
    cand = [{"src_path": "s1", "item_id": f"i{n}", "ver": 1, "actor": "a"} for n in range(100)]

    def q(sql):
        sqls.append(sql)
        if "from pending_live" in sql:
            return cand
        # i3 上一行已结、最后一行是改内容 → 命中；其余上一行 open
        out = []
        for c in cand:
            if f"'{c['item_id']}'" in sql:
                out.append({"item_id": c["item_id"], "state": "open", "src_line": 2})
                out.append({"item_id": c["item_id"], "state": "resolved" if c["item_id"] == "i3" else "open", "src_line": 1})
        return out
    monkeypatch.setattr(g, "q", q)
    g.ghost_reopen_cards()
    row = [r for r in _out(capsys) if r["tag"].endswith("GHOST_REOPEN")][0]
    assert row["value"] == 1
    assert len([s for s in sqls if "from pending_items" in s]) == 2          # 100 张候选 → 2 次批查，不是 100 次


def test_reopen_reason_split_and_user_batch_consent(monkeypatch, capsys):
    import json as _j
    g = _load()
    monkeypatch.setattr(g, "WS_ALL", ["w1"])
    reason = _j.dumps({"doc": {"reopen_prior": {"reason": "用户 cmsg_x 令重问"}}})
    noreason = _j.dumps({"doc": {"cands": {}}})

    def q(sql):
        if "recheck=1" in sql:
            return [{"u": 1, "vol": "01", "actor": "a", "rs": "2026-12-28T00:00:00Z", "raw": reason},
                    {"u": 2, "vol": "01", "actor": "a", "rs": "2026-12-28T00:00:00Z", "raw": noreason}]
        return []
    monkeypatch.setattr(g, "q", q)
    import guji_manager.review.answers as A
    monkeypatch.setattr(A, "answers_by_u", lambda ws, vol, us, run: {u: {"first_ts": "2026-12-01T00:00:00Z"} for u in us})
    g.reopen_on_human_cells()
    rows = {r["tag"].split(".")[-1]: r for r in _out(capsys)}
    assert rows["REOPEN_ON_HUMAN_CELLS"]["value"] == 1 and rows["REOPEN_ON_HUMAN_CELLS_WITH_REASON"]["value"] == 1

    cons = _j.dumps({"basis": "user_rule", "basis_note": "用户 cmsg_abc 原话"})

    def q2(sql):
        if "op='resolve'" in sql:
            return [{"item_id": "p1", "u": 5, "vol": "01", "actor": "x"}, {"item_id": "p2", "u": 6, "vol": "01", "actor": "x"}]
        if "kind='unrec'" in sql:
            return []
        if "from text_decision" in sql:
            return [{"u": 5, "value": "甲", "extra": cons, "ts": "t", "consumed_ver": None},
                    {"u": 6, "value": "乙", "extra": cons, "ts": "t", "consumed_ver": None}]      # u6 值≠书文
        return []
    monkeypatch.setattr(g, "q", q2)
    monkeypatch.setattr(A, "answers_by_u", lambda ws, vol, us, run: {})
    monkeypatch.setattr(g, "_bt_chars", lambda bt, ws, vol: {5: "甲", 6: "丙"})
    g.closed_without_decision(bt="/x")
    rows = {r["tag"].split(".")[-1]: r for r in _out(capsys)}
    assert rows["CLOSED_WITHOUT_DECISION"]["value"] == 1 and rows["CLOSED_BY_USER_BATCH_CONSENT"]["value"] == 1


def test_two_unrec_closed_cards_listed_separately(monkeypatch, capsys):
    g = _load()
    monkeypatch.setattr(g, "WS_ALL", ["w1"])

    def q(sql):
        if "op='resolve'" in sql:
            return [{"item_id": "p1", "u": 7, "vol": "01", "actor": "x"}, {"item_id": "p2", "u": 8, "vol": "01", "actor": "x"}]
        if "kind='unrec'" in sql:
            return [{"id": "a", "u": 7, "extra": "{}"}, {"id": "b", "u": 7, "extra": "{}"},      # u7 两张不同的票
                    {"id": "c", "u": 8, "extra": "{}"}, {"id": "d", "u": 8, "extra": '{"overrides": "cr:i:w:pi:m~1"}'},
                    {"id": "e", "u": 8, "extra": '{"overrides": "cr:i:w:pi:m~1"}'}]    # u8：d、e 是同一原票的转存，只算一次 → 共 2 票，应算两次
        return []
    monkeypatch.setattr(g, "q", q)
    import guji_manager.review.answers as A
    monkeypatch.setattr(A, "answers_by_u", lambda ws, vol, us, run: {})
    g.closed_without_decision(bt=None)
    rows = {r["tag"].split(".")[-1]: r for r in _out(capsys)}
    assert rows["CLOSED_TWO_UNREC"]["value"] == 2 and rows["CLOSED_WITHOUT_DECISION"]["value"] == 0


def test_two_unrec_same_original_vote_counts_once(monkeypatch):
    g = _load()
    monkeypatch.setattr(g, "q", lambda sql: [{"id": "x1", "u": 9, "extra": '{"overrides": "cr:i:w:pi:m~1"}'},
                                             {"id": "x2", "u": 9, "extra": '{"overrides": "cr:i:w:pi:m~1"}'}])
    assert g._two_unrec("w1", "01", [9]) == set()          # 全唐文 12-23 转存事件反例：一张票不是两次


def test_real_write_versions_counts_nontag_and_unreported(monkeypatch, capsys):
    import json as _j
    g = _load()
    now = g.NOW.strftime("%Y-%m-%dT%H:%M:%S")

    def q(sql):
        if "max(import_id)" in sql:
            return [{"m": 100}]
        mk = lambda i, a, m: {"import_id": i, "actor": a, "source": "push", "started_at": now, "m": m}   # noqa: E731
        return [mk(1, "ZM", _j.dumps({"src": "git", "is_tag": True, "dirty": False, "cmd": "db push", "dry": False})),
                mk(2, "QTW", _j.dumps({"src": "git", "is_tag": False, "dirty": False, "cmd": "db push", "dry": False})),
                mk(3, "MJ", _j.dumps({"src": "git", "is_tag": True, "dirty": True, "cmd": "db sync", "dry": False})),
                mk(4, "KX", None),                                                      # 旧版本不自报
                mk(5, "GM2", _j.dumps({"src": "git", "is_tag": False, "dry": True}))]     # 干跑不计
    monkeypatch.setattr(g, "q", q)
    g.real_write_versions()
    rows = {r["tag"].split(".")[-1]: r for r in _out(capsys)}
    assert rows["NONTAG_REAL_WRITES_24H"]["value"] == 2 and rows["UNREPORTED_REAL_WRITES_24H"]["value"] == 1
