"""gm3_metrics：用 12-22 的真错例回测（057 榮／末写串、刻形字对、AI 行 consumed=NULL、漏落、撤回、基准年龄）。"""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "dianjiao"))
import gm3_metrics as M  # noqa: E402

NOW = datetime(2026, 12, 22, 7, 0, tzinfo=timezone.utc)
TS = "2026-12-22T07:00:00Z"


def ev(u, val, batch="B1", level="ai", consumed=None, ts="2026-12-15T10:00:00Z", **ex):
    return {"kind": "confirm", "level": level, "u": u, "cell_key": f"057:{u}", "vol": "057", "value": val, "ts": ts,
            "consumed": consumed, "extra": {"batch": batch, **ex}}


def pick(rows, tag_suffix, window):
    return [r for r in rows if r["tag"].endswith(tag_suffix) and r["window"] == window]


def test_out_of_cand_catches_057_write_string():
    # 057:u17020 判末，放行字却是榮（不在本格 cand/machine/ref 里）
    rows = [ev(17020, "榮", cand=["末"], machine="末", ref="末")] + [ev(i, "大", cand=["大", "太"], machine="太") for i in range(1, 30)]
    out = M.release_quality("995ejelvk0", rows, set(), TS)
    r = pick(out, "RELEASE_OUT_OF_CAND_RATE", "batch:B1")[0]
    assert r["n"] == 30 and abs(r["value"] - 1 / 30) < 1e-4 and r["detail"]["out_cells"][0][1] == 17020 and r["quality"] == "GOOD"


def test_out_of_cand_skips_rows_without_ctx_and_small_n_uncertain():
    rows = [ev(1, "而", cand=["面", "丽"]), ev(2, "x")]          # 康熙 03:16:8:11b：放行字不在候选但是对的——只给线索
    r = pick(M.release_quality("w", rows, set(), TS), "RELEASE_OUT_OF_CAND_RATE", "batch:B1")[0]
    assert r["n"] == 1 and r["value"] == 1.0 and r["quality"] == "UNCERTAIN" and r["detail"]["no_ctx"] == 1


def test_carve_hit_and_missing_table_status():
    rows = [ev(1, "户", cand=["户", "戸"], machine="戸")]
    out = M.release_quality("988mhdsvsz", rows, {frozenset("户戸")}, TS)
    assert pick(out, "CARVE_PAIR_HIT_RATE", "batch:B1")[0]["value"] == 1.0
    miss = M.release_quality("w", rows, None, TS)                  # 刻形表读不到：不出刻形行，状态行=-1，不能当空表
    assert not pick(miss, "CARVE_PAIR_HIT_RATE", "batch:B1")
    assert [r for r in miss if r["tag"].endswith("CARVE_TABLE_ROWS")][0]["value"] is None


def test_human_cell_excluded_from_ai():
    rows = [ev(1, "榮", cand=["末"]), ev(1, "末", level="human")]
    assert M.ai_confirms(rows) == []


def test_consumed_null_grace():
    rows = [ev(1, "a", consumed=None), ev(2, "a", consumed=0), ev(3, "a", consumed=None, ts="2026-12-22T06:30:00Z")]
    r = M.consumed_null("w", rows, NOW, TS)[0]
    assert r["value"] == 1 and r["n"] == 3        # 第 3 行入库不到 1 小时，不算


def test_land_gap_and_hold():
    rows = [ev(i, "已", batch="R-sgz") for i in range(1, 5)] + [ev(9, "己", batch="R-ok")]
    landed = {"057|1": "□", "057|2": "□", "057|3": "已", "057|4": "已", "057|9": "己"}
    out = M.land_gap("w", rows, landed, TS)
    assert pick(out, "LAND_GAP_RATE", "batch:R-sgz")[0]["value"] == 0.5
    held = M.land_gap("w", rows, landed, TS, {"R-sgz"})
    assert not pick(held, "LAND_GAP_RATE", "batch:R-sgz")


def test_withdraw_rate_and_ai_gap_adapter():
    rows = [ev(i, "a", batch="Q") for i in range(1, 7)]
    arc = [{"level": "ai", "kind": "confirm", "extra": {"batch": "Q"}}] * 70
    r = M.withdraw_rate("w", rows, arc, TS)[0]
    assert r["n"] == 76 and round(r["value"], 3) == round(70 / 76, 3)
    gap = {"88": {"vols": {"1": {"gaps": [{"batch": "B", "late": False, "ts": "2026-12-10T00:00:00Z"}] * 3, "landed_ids": ["evt_B_000001", "evt_B_000002"]}}}}
    a = M.ai_gap_adapter(gap, TS, NOW)
    assert a[0]["value"] == 0.6 and a[0]["window"] == "batch:B"


def test_pending_vs_real_gap_and_hold():
    gaps = [{"batch": "K", "late": True, "ts": "2026-12-21T12:00:00Z"}] * 6 + [{"batch": "K", "late": True, "ts": "2026-12-10T12:00:00Z"}] * 2 + [{"batch": "K", "late": False, "ts": "2026-12-10T12:00:00Z"}]
    d = {"988mhdsvsz": {"vols": {"4": {"gaps": gaps, "landed_ids": ["evt_K_000001"] * 1}}}}
    out = M.ai_gap_adapter(d, TS, NOW)
    tag = lambda sfx: [r for r in out if r["tag"].endswith(sfx) and r["window"] == "all"][0]
    assert tag("LAND_GAP_RATE")["detail"]["real_gap"] == 1 and tag("LAND_GAP_RATE")["value"] == 0.1      # 1/10：待落 8 不算漏
    assert tag("LAND_PENDING_COUNT")["value"] == 8 and tag("LAND_PENDING_STALE")["value"] == 2      # 超 3 天的 2 格
    held = M.ai_gap_adapter(d, TS, NOW, hold_ws={"988mhdsvsz"})
    assert not [r for r in held if r["tag"].endswith(".LAND_GAP_RATE")] and [r for r in held if r["tag"].endswith("LAND_GAP_RATE_HELD")]


def test_bench_age_mixed_formats_and_missing_book():
    gates = {"results": [{"book_id": "A", "bench": "read-3a-vol", "ran_at": "2026-12-02T10:00:00Z", "cv_version": "0.10.14"},
                         {"book_id": "A", "bench": "read-3a-e2e", "ran_at": "20261128-111115", "cv_version": "0.10.14"}]}
    out = M.bench_age(gates, NOW, TS, {"A", "B"})
    a = [r for r in out if r["tag"].endswith("READ3A_GATE_AGE_D")][0]
    assert 19 < a["value"] < 21                      # 取最新的 ISO 那条，紧凑格式也能解析而不是被字符串排序排到最前
    assert not [r for r in out if ".BENCH." in r["tag"]]   # BENCH.* 归 CV0 一处推


def test_hold_file_glob_and_overdue(tmp_path):
    f = tmp_path / "h.txt"
    f.write_text("# 注释\nR-hs-yiyi-1215\nllm-ai-confirm-2026121*-HS1-*\n", encoding="utf-8")
    pats = M.load_hold_file(str(f))
    assert pats == ["R-hs-yiyi-1215", "llm-ai-confirm-2026121*-HS1-*"]
    assert M.is_held("llm-ai-confirm-20261213-HS1-3a-v11-20", pats) and not M.is_held("R-hs-near-majority-1219", pats)
    d = {"988g89tszv": {"vols": {"1": {"gaps": [{"batch": "R-hs-yiyi-1215", "late": False, "ts": "2026-12-15T00:00:00Z"},
                                                {"batch": "R-hs-near-majority-1219", "late": False, "ts": "2026-12-19T00:00:00Z"}], "landed_ids": []}}}}
    out = M.ai_gap_adapter(d, TS, NOW, hold_batches=pats)
    assert any(r["tag"].endswith("LAND_GAP_RATE_HELD") and r["window"] == "batch:R-hs-yiyi-1215" for r in out)
    assert any(r["tag"].endswith("LAND_GAP_RATE") and r["window"] == "batch:R-hs-near-majority-1219" for r in out)   # 清单外的批照报
    assert M.hold_age("2026-12-21", NOW, TS)[0]["detail"]["overdue"] is False
    assert M.hold_age("2026-12-10", NOW, TS)[0]["detail"]["overdue"] is True


# ── 每晚入口 ──
def test_nightly_status_row_and_failure(tmp_path):
    import json, gm3_metrics_nightly as nt
    import argparse
    ev = tmp_path / "state" / "w1.jsonl"
    ev.parent.mkdir()
    ev.write_text(json.dumps({"seq": 1, "kind": "confirm", "level": "ai", "consumed": None, "extra": {"batch": "b"}, "choice": "甲", "book": "x", "cellKey": "01:1:1:1", "u": 1, "ingestedAt": "2026-12-20T00:00:00Z"}) + "\n")
    a = argparse.Namespace(ws=["w1", "w2"], state_dir=str(tmp_path / "state"), out_dir=str(tmp_path / "out"), carve_tsv=[],
                           void_archive=None, gates=None, active=None, snapshot=None, book_config=False, sleep=0, no_pull=True, now="2026-12-22T09:00:00Z")
    assert nt.run(a) == 1  # w2 没事件文件 → 失败，但仍写文件
    rows = [json.loads(x) for x in (tmp_path / "out" / "2026-12-22.jsonl").read_text().splitlines()]
    assert rows[0]["tag"].endswith("RUN_STATUS") and rows[0]["value"] == 0 and rows[0]["quality"] == "BAD"
    assert "w2" in rows[0]["detail"]["failed"]
    a.ws = ["w1"]
    assert nt.run(a) == 0
    rows = [json.loads(x) for x in (tmp_path / "out" / "2026-12-22.jsonl").read_text().splitlines()]
    assert rows[0]["value"] == 1 and len(rows) > 1


def test_pull_incremental(tmp_path):
    import gm3_metrics_nightly as nt
    class C:
        def __init__(s): s.calls = []
        def rows_page(s, ws, since_seq=0, level=None, **k):
            s.calls.append(since_seq)
            return ([{"seq": since_seq + 1}], since_seq + 1, since_seq < 1)
    c = C()
    n, seq = nt.pull_ws(c, "w", tmp_path, 0)
    assert (n, seq) == (2, 2) and c.calls == [0, 1]
    n, seq = nt.pull_ws(c, "w", tmp_path, 0)  # 第二次从 2 开始
    assert c.calls[-1] == 2


def test_out_of_cand_ignores_simplified_machine():
    rows = [{"kind": "confirm", "level": "ai", "u": i, "cell_key": f"02:{i}:1:1", "value": v, "extra": {"batch": "b", "machine": m, "ref": m}}
            for i, (v, m) in enumerate([("單", "单")] * 25 + [("揚", "祇")] * 5)]
    out = M.release_quality("w", rows, set(), "2026-12-22T00:00:00Z")
    r = [x for x in out if x["tag"].endswith("RELEASE_OUT_OF_CAND_RATE") and x["window"] == "batch:b"][0]
    assert r["detail"]["out_cells"] and len(r["detail"]["out_cells"]) == 5  # 单→單 不算，揚 vs 祇 算


def test_carve_table_only_for_its_book():
    import gm3_metrics_nightly as nt
    assert nt.carve_for(["a.tsv"], "995ejelvk0") == "a.tsv"
    assert nt.carve_for(["a.tsv"], "988g3f0wsu") is None      # 别的书不借全唐文的表
    assert nt.carve_for(["988g3f0wsu=b.tsv", "a.tsv"], "988g3f0wsu") == "b.tsv"
    # 没有表 → 无数据（-1），不出命中率行
    rows = [{"kind": "confirm", "level": "ai", "u": i, "cell_key": f"1:{i}:1:1", "value": "甲", "extra": {"batch": "b", "machine": "乙"}} for i in range(25)]
    out = M.release_quality("w", rows, None, "2026-12-22T00:00:00Z")
    assert not [r for r in out if r["tag"].endswith("CARVE_PAIR_HIT_RATE")]
    assert [r for r in out if r["tag"].endswith("CARVE_TABLE_ROWS")][0]["value"] is None


def test_failed_rerun_does_not_overwrite_good_file(tmp_path):
    import json, argparse, gm3_metrics_nightly as nt
    ev = tmp_path / "state" / "w1.jsonl"
    ev.parent.mkdir()
    ev.write_text(json.dumps({"seq": 1, "kind": "confirm", "level": "ai", "consumed": None, "extra": {"batch": "b"}, "value": "甲", "cell_key": "01:1:1:1", "u": 1}) + "\n")
    a = argparse.Namespace(ws=["w1"], state_dir=str(tmp_path / "state"), out_dir=str(tmp_path / "out"), carve_tsv=[], void_archive=None,
                           gates=None, active=None, snapshot=None, book_config=False, sleep=0, no_pull=True, now="2026-12-22T10:30:00Z")
    assert nt.run(a) == 0
    good = (tmp_path / "out" / "2026-12-22.jsonl").read_text()
    a.ws = ["w1", "nope"]
    assert nt.run(a) == 1
    assert (tmp_path / "out" / "2026-12-22.jsonl").read_text() == good
    assert (tmp_path / "out" / "2026-12-22.failed.jsonl").exists()


def test_carve_from_book_config_same_source_as_gate(tmp_path):
    d = tmp_path / "ws"
    (d / "config").mkdir(parents=True)
    (d / "config" / "book_defaults.yaml").write_text("params:\n  char_decide:\n    ref_carved_pairs: '嵗歲>嵗'\n", encoding="utf-8")
    c = M.carve_from_config("某书", str(d))
    assert frozenset(("嵗", "歲")) in c            # 书层的刻形对，史記型
    assert M.carve_from_config("某书", str(tmp_path / "没有")) is None   # 读不到书层配置、又没书名 TSV → 无表，不是 0


def test_out_of_cand_uses_book_codepoint_norm():
    from guji_manager.charnorm import CharNorm
    cn = CharNorm({"别": "別"})  # 三国志：书级码位归一，别→別
    rows = [{"kind": "confirm", "level": "ai", "u": i, "cell_key": f"1:{i}:1:1", "value": "別", "extra": {"batch": "b", "machine": "别"}} for i in range(25)]
    raw = M.release_quality("w", rows, set(), "2026-12-22T00:00:00Z")
    nrm = M.release_quality("w", rows, set(), "2026-12-22T00:00:00Z", cn.canon)
    f = lambda o: [r for r in o if r["tag"].endswith("RELEASE_OUT_OF_CAND_RATE") and r["window"] == "all"][0]["value"]
    assert f(nrm) == 0.0


def test_http_400_stops_not_zero(tmp_path):
    """中心库返回 400（如 /v1/sql 缺 x-guji-src）：必须报错停下、RUN_STATUS=0，不能当成「0 行」继续出指标（协调者 12-23）。"""
    import json, argparse, gm3_metrics_nightly as nt
    class Bad:
        def rows_page(self, *a, **k):
            raise RuntimeError("HTTP 400 缺 x-guji-src")
    a = argparse.Namespace(ws=["w1"], state_dir=str(tmp_path / "s"), out_dir=str(tmp_path / "o"), carve_tsv=[], void_archive=None, gates=None,
                           active=None, snapshot=None, book_config=False, sleep=0, no_pull=False, now="2026-12-23T10:30:00Z")
    assert nt.run(a, client=Bad()) == 1
    r = [json.loads(x) for x in (tmp_path / "o" / "2026-12-23.jsonl").read_text().splitlines()]
    assert r[0]["value"] == 0 and "400" in r[0]["detail"]["failed"]["w1"] and len(r) == 1


def test_event_ctx_missing_rate():
    rows = [{"kind": "confirm", "level": "ai", "u": i, "ts": "2026-12-28T01:00:00Z", "cell_key": f"1:{i}:1:1", "value": "甲", "extra": {"batch": "b", **({"machine": "甲"} if i < 5 else {})}} for i in range(25)]
    out = M.release_quality("w", rows, set(), "2026-12-23T00:00:00Z")
    r = [x for x in out if x["tag"].endswith("RELEASE_CAND_MISSING_RATE") and x["window"] == "all"][0]
    assert r["value"] == 0.8 and r["n"] == 25 and r["quality"] == "GOOD"


def test_cand_string_is_split_into_chars():
    rows = [ev(1, "千", cand="干千于平手")]
    out = M.release_quality("w", rows, None, TS)
    oc = [r for r in out if r["tag"].endswith("RELEASE_OUT_OF_CAND_RATE") and r["window"] == "all"]
    assert oc and oc[0]["value"] == 0.0


def test_wenyi_evidence():
    import gm3_metrics as g
    def ev(u, ex, v="木"):
        return {"kind": "confirm", "level": "ai", "u": u, "value": v, "ts": "2026-12-27T00:00:00Z", "extra": ex}
    rows = [ev(1, {"basis": "wenyi_2lu"}), ev(2, {"basis": "wenyi_majority", "votes": {"木": 3}}),
            ev(3, {"basis": "wenyi_majority", "votes": {"木": 2, "本": 1}}),
            ev(4, {"basis": "wenyi_2lu", "routes": [{"char": "木", "conf": "high"}, {"char": "木", "conf": "mid"}]}),
            ev(5, {"basis": "wenyi_mixed"}), ev(6, {"basis": "wenyi_majority", "votes": {"木": 3}, "model": "m"})]
    out = {r["tag"].split(".")[-1]: r["value"] for r in g.wenyi_evidence("w", rows, "t")}
    assert out == {"WENYI_EVIDENCE_MISSING_N": 1, "WENYI_COUNTER_N": 2, "WENYI_VOTES_NO_MODEL_N": 1}


def test_cand_missing_rate_only_new_releases_stock_listed_apart():
    mk = lambda i, ts, has: {"kind": "confirm", "level": "ai", "u": i, "ts": ts, "cell_key": f"1:{i}:1:1", "value": "甲", "extra": {"batch": "b", **({"machine": "甲"} if has else {})}}
    rows = [mk(i, "2026-12-25T00:00:00Z", False) for i in range(10)] + [mk(100 + i, "2026-12-28T05:00:00Z", i < 3) for i in range(4)]
    out = M.release_quality("w", rows, set(), "2026-12-28T06:00:00Z")
    rate = [x for x in out if x["tag"].endswith("RELEASE_CAND_MISSING_RATE") and x["window"] == "all"][0]
    stock = [x for x in out if x["tag"].endswith("RELEASE_CAND_MISSING_STOCK")][0]
    assert rate["n"] == 4 and rate["value"] == 0.25          # 只算 12-28 起的新放行：4 条缺 1
    assert stock["value"] == 10 and stock["n"] == 10          # 存量 10 条全缺，单列出数


def test_supplement_events_not_counted_as_new_releases():
    """补依据／补记事件（extra.supplement_of）是给老放行再记一条，不算新放行，不进缺失率分子分母（12-28 殿本 91 条）。"""
    base = {"kind": "confirm", "level": "ai", "ts": "2026-12-28T08:00:00Z", "value": "甲"}
    rows = [dict(base, u=1, cell_key="1:1:1:1", extra={"batch": "b", "machine": "甲"}),
            dict(base, u=2, cell_key="1:2:1:1", extra={"batch": "b~basis", "supplement_of": "evt_x"}),
            dict(base, u=3, cell_key="1:3:1:1", extra={"batch": "b~basis", "supplement_of": "evt_y"})]
    out = M.release_quality("w", rows, set(), "2026-12-28T09:00:00Z")
    rate = [x for x in out if x["tag"].endswith("RELEASE_CAND_MISSING_RATE") and x["window"] == "all"][0]
    assert rate["n"] == 1 and rate["value"] == 0.0


def test_unregistered_basis_class_counted_for_new_releases():
    mk = lambda i, bc: {"kind": "confirm", "level": "ai", "u": i, "ts": "2026-12-28T08:00:00Z", "cell_key": f"1:{i}:1:1", "value": "甲", "extra": {"batch": "b", "basis_class": bc}}
    out = M.release_quality("w", [mk(1, "文意"), mk(2, "多數共識"), mk(3, "字形一致"), mk(4, None)], set(), "2026-12-28T09:00:00Z")
    x = [o for o in out if o["tag"].endswith("AI_BASIS_UNREGISTERED")][0]
    assert x["value"] == 3 and x["detail"]["by_class"]["多數共識"] == 1


def test_land_timeout_row_is_missing_not_zero():
    import importlib.util, pathlib
    sp = importlib.util.spec_from_file_location("nn", pathlib.Path(M.__file__).with_name("gm3_metrics_nightly.py"))
    N = importlib.util.module_from_spec(sp); sp.loader.exec_module(N)
    r = N._land_missing_row("w", "2026-12-28T00:00:00Z", "超时 2400s")
    assert r["tag"].endswith("LAND_GAP_RATE") and r["value"] is None and r["quality"] == "MISSING"
