"""收轮检查（`guji round-check`、任务库单型 roundcheck；A31 2026-11-20）。"""
from __future__ import annotations

import argparse
import json
from collections import Counter

import pytest

from guji_manager import round_check as RC
from guji_manager.jobs import spec as SP

C1 = "a" * 40


def norm(**kw):
    return SP.normalize(kw, resolve=lambda ref: C1)


# ── 单型 ──
def test_roundcheck_spec_normalizes():
    s = norm(kind="roundcheck", book="046", cv="v0.7.80", ws_glob="995ejelvk0-*",
             roundcheck={"pack": "046-r12", "ledger": "根因号\t书\nR1\t全唐文\n", "ledger_book": "全唐文"})
    assert s["roundcheck"] == {"pack": "046-r12", "main": "main", "ledger_book": "全唐文",
                               "ledger": "根因号\t书\nR1\t全唐文\n", "ledger_src": None, "allow": None}
    assert s["base"] is None and s["output"]["pack"] is False and s["run"] is None
    assert "收轮检查 046-r12 对 main 台账 全唐文" in SP.summary(s)


@pytest.mark.parametrize("rc,msg", [
    ({}, "roundcheck.pack"),
    ({"pack": "main"}, "不能是 main"),
    ({"pack": "x", "ledger": "a"}, "ledger_book"),
    ({"pack": "x", "foo": 1}, "只收"),
])
def test_roundcheck_spec_rejects(rc, msg):
    with pytest.raises(SP.SpecError, match=msg):
        norm(kind="roundcheck", book="046", cv="v0.7.80", roundcheck=rc)


def test_roundcheck_needs_book_and_no_base():
    with pytest.raises(SP.SpecError, match="book"):
        norm(kind="roundcheck", cv="v0.7.80", roundcheck={"pack": "x"})
    with pytest.raises(SP.SpecError, match="只读"):
        norm(kind="roundcheck", book="046", cv="v0.7.80", base="main", roundcheck={"pack": "x"})


def test_old_kinds_unchanged():
    """不是 roundcheck 的单不出 roundcheck 键：老任务的指纹不变；rerun 带 roundcheck 拒收。"""
    s = norm(kind="rerun", book="vol10", cv="v0.5.16")
    assert "roundcheck" not in s
    with pytest.raises(SP.SpecError, match="kind=roundcheck"):
        norm(kind="rerun", book="vol10", cv="v0.5.16", roundcheck={"pack": "x"})


def test_ledger_in_hash():
    a = norm(kind="roundcheck", book="046", cv="v", roundcheck={"pack": "p", "ledger": "h\n", "ledger_book": "全唐文"})
    b = norm(kind="roundcheck", book="046", cv="v", roundcheck={"pack": "p", "ledger": "h\nR\n", "ledger_book": "全唐文"})
    assert SP.spec_hash(a) != SP.spec_hash(b)


def test_submit_args_carry_local_ledger_and_allow(tmp_path):
    from guji_manager.jobs.cli import _spec_from_args, fill
    led = tmp_path / "台账.tsv"
    led.write_text("根因号\t书\t层\nR1\t史記\tx\nR2\t全唐文\ty\nR3\t*\tz\n", encoding="utf-8")
    allow = tmp_path / "allow.tsv"
    allow.write_text("046\t3\t*\n", encoding="utf-8")
    p = argparse.ArgumentParser()
    fill(p)
    a = p.parse_args(["submit", "--book", "046", "--book-id", "995ejelvk0", "--cv", "v0.7.80", "--rc-pack", "046-r12",
                      "--rc-ledger-book", "全唐文", "--rc-ledger", str(led), "--rc-allow", str(allow)])
    raw = _spec_from_args(a)
    assert raw["kind"] == "roundcheck"
    rc = raw["roundcheck"]
    assert rc["ledger"] == "根因号\t书\t层\nR2\t全唐文\ty\nR3\t*\tz\n"      # 只留本书和 * 的行
    assert rc["ledger_src"] == "file:台账.tsv" and rc["allow"] == "046\t3\t*\n"
    s = SP.normalize(raw, resolve=lambda r: C1)
    assert s["roundcheck"]["pack"] == "046-r12" and s["ws_glob"] == "995ejelvk0-*"


def test_submit_no_ledger():
    from guji_manager.jobs.cli import _spec_from_args, fill
    p = argparse.ArgumentParser()
    fill(p)
    a = p.parse_args(["submit", "--book", "046", "--cv", "v", "--rc-pack", "x", "--rc-ledger", "none"])
    assert "ledger" not in _spec_from_args(a)["roundcheck"]


# ── 四层（QTW cls36 口径）──
G, NF = frozenset("己已巳"), frozenset("日曰")


def fact(**kw):
    f = {"ref": "天", "top": "天", "cov": 0.95, "has_cands": True, "r5": [], "doubts": "", "channel": "lib"}
    f.update(kw)
    return f


LIB = Counter({"天": 9, "己": 9, "日": 9})


@pytest.mark.parametrize("f,want", [
    (fact(doubts="occluded"), "1 切分"),
    (fact(channel="seal"), "1 切分"),
    (fact(cov=0.85), "1 切分"),
    (fact(cov=0.0, has_cands=False), "2 库缺样本"),          # 无候选不算切分，算库缺
    (fact(ref="己", cov=0.85), "1 切分"),                    # 判序 切分 先于 形近
    (fact(ref="己"), "3 形近字组"),
    (fact(ref="日"), "3 形近字组"),
    (fact(doubts="near_form"), "3 形近字组"),
    (fact(ref="地"), "2 库缺样本"),
    (fact(r5=["地"]), "2 库缺样本"),
    (fact(), "4 其余"),
])
def test_classify_default_order(f, want):
    assert RC.classify(f, RC.LayerConfig(), G, NF, LIB) == want


def test_layer_config_from_ws(tmp_path):
    (tmp_path / "workspace.yaml").write_text("id: x\nround_check:\n  order: [group, seg, lib]\n  cov_min: 0.8\n"
                                             "  lib_min: 3\n  seg_defect: true\n", encoding="utf-8")
    c = RC.LayerConfig.from_ws(tmp_path)
    assert c.as_dict() == {"order": ["group", "seg", "lib"], "cov_min": 0.8, "lib_min": 3, "seg_defect": True}
    assert RC.classify(fact(ref="己", cov=0.85), c, G, NF, LIB) == "3 形近字组"
    assert RC.classify(fact(cov=0.85), c, G, NF, LIB) == "4 其余"
    assert RC.LayerConfig.from_ws(tmp_path / "none").as_dict() == RC.LayerConfig().as_dict()


def _page(root, step, body):
    d = root / step
    d.mkdir(parents=True, exist_ok=True)
    (d / "p0001.json").write_text(json.dumps({step: body}, ensure_ascii=False), encoding="utf-8")


def test_pending_facts_and_rows(tmp_path):
    root = tmp_path / "046"
    _page(root, "seed_admit", {"columns": [{"chars": [
        {"id": "046:1:1:1", "char": "天", "admit": True},
        {"id": "046:1:1:2", "char": "己", "admit": False, "doubts": ["near_form"]},
        {"id": "046:1:1:3", "char": "地", "admit": False, "channel": "excluded"},
        {"id": "046:1:1:4", "char": "人", "admit": False, "doubts": ["occluded"]}]}]})
    _page(root, "glyph_match", {"columns": [{"chars": [
        {"id": "046:1:1:2", "candidates": [["已", 0.97]]}, {"id": "046:1:1:4", "candidates": []}]}]})
    _page(root, "rare_candidates", {"columns": [{"chars": [{"id": "046:1:1:2", "candidates": [{"char": "已"}, {"char": "巳"}]}]}]})
    _page(root, "align_ref", {"chars": [{"id": "046:1:1:2", "align_char": "己"}]})
    n, facts = RC.pending_facts(tmp_path, "046")
    assert n == 3 and set(facts) == {"046:1:1:2", "046:1:1:4"}
    assert facts["046:1:1:2"] == {"ref": "己", "top": "已", "cov": 0.97, "has_cands": True, "r5": ["已", "巳"],
                                  "doubts": "near_form", "channel": None}
    rows = {r["cell"]: r for r in RC.layer_rows(facts, RC.LayerConfig(), Counter(), sets=(G, NF))}
    assert rows["046:1:1:2"]["层"] == "3 形近字组" and rows["046:1:1:4"]["层"] == "1 切分"


def test_pending_facts_reads_alt_columns(tmp_path):
    """收尾改用备选切法的列：库候选取 `alt_columns`，不取主切法同号的邻格（CV3 2027-01-01）。"""
    root = tmp_path / "046"
    _page(root, "seed_admit", {"alt_cols": [1], "columns": [{"col": 1, "chars": [
        {"id": "046:1:1:2", "char": "己", "admit": False, "doubts": []}]}]})
    _page(root, "glyph_match", {
        "columns": [{"col": 1, "chars": [{"id": "046:1:1:2", "candidates": [["鄰", 0.99]]}]}],
        "alt_columns": [{"col": 1, "chars": [{"id": "046:1:1:2", "candidates": [["己", 0.96]]}]}]})
    _n, facts = RC.pending_facts(tmp_path, "046")
    assert (facts["046:1:1:2"]["top"], facts["046:1:1:2"]["cov"]) == ("己", 0.96)


def test_lib_counter(tmp_path):
    p = tmp_path / "exemplars.jsonl"
    p.write_text('{"char":"天"}\n{"char":"天"}\n\n{"char":"地"}\n', encoding="utf-8")
    lib, meta = RC.lib_counter(p)
    assert lib == Counter({"天": 2, "地": 1}) and meta["rows"] == 3 and len(meta["sha"]) == 12
    assert RC.lib_counter(None)[1]["sha"] is None


def test_cv_sets_available():
    g, nf = RC._cv_sets()
    assert g and nf


# ── 收一批 ──
def _summary(blocked=False, hits=0):
    return {"book": "046", "pack_got": "046-r12", "main": "046-r11", "pass": not blocked and not hits,
            "gate": {"blocked": blocked, "n_regress": int(blocked), "n_bad_pages": 0, "n_known": 2, "n_unregistered": 1},
            "premain": {"hits": hits, "cols": hits, "pass": not hits},
            "pending": {"cells": 1000, "total": 7, "by_layer": {"1 切分": 2, "4 其余": 5},
                        "by_reason": [{"码": "S04", "pending_reason": "seg_defect", "格数": 2}]},
            "diff": {"review_main": 9, "review_new": 7, "flips": {"放行字变": 1, "review→admit": 3}},
            "central_rev": 123, "glyph_lib": {"sha": "abc"}}


def test_verdict_line_and_collect(tmp_path):
    assert "通过" in RC.verdict_line(_summary()) and "不能标 main" in RC.verdict_line(_summary(blocked=True))
    jobs = {
        1: {"id": 1, "kind": "roundcheck", "book": "046", "status": "succeeded",
            "results": [{"name": "roundcheck", "data": {"summary": _summary()}},
                        {"name": "seg_gate", "data": json.dumps({"text": "# gate\n"})}]},
        2: {"id": 2, "kind": "roundcheck", "book": "047", "status": "succeeded",
            "results": [{"name": "roundcheck", "data": {"summary": {**_summary(hits=2), "book": "047"}}}]},
        3: {"id": 3, "kind": "roundcheck", "book": "048", "status": "failed", "results": []},
    }

    def db(fn, i):
        return jobs.get(i)
    code = RC.collect(db, [1, 2, 3, 4], tmp_path, say=lambda *_: None)
    assert code == 3
    rows = (tmp_path / "汇总.tsv").read_text(encoding="utf-8").splitlines()
    assert len(rows) == 4 and rows[1].split("\t")[5] == "通过" and rows[2].split("\t")[5] == "不能标main"
    assert (tmp_path / "046" / "gate.md").read_text(encoding="utf-8") == "# gate\n"
    assert "S04\tseg_defect\t4" in (tmp_path / "待审按原因-合计.tsv").read_text(encoding="utf-8")


def test_ids():
    assert RC._ids("12,20-22") == [12, 20, 21, 22]


def test_command_registered():
    from guji_manager.commands import COMMANDS
    assert "round-check" in COMMANDS


# ── 执行方 ──
def test_runner_roundcheck_writes_files_and_results(tmp_path):
    from guji_manager.jobs import runner as R
    j = object.__new__(R.Job)
    j.spec = {"book": "046", "pages": "all", "roundcheck": {"pack": "046-r12", "main": "main", "ledger_book": "全唐文",
                                                            "ledger": "根因号\t书\n", "ledger_src": "ai-team@abc", "allow": "x\n"}}
    j.dry, j.id, j.aid, j.ws, j.dir = False, 9, 1, "/ws", tmp_path
    j.evs, j.res, j.calls = [], [], []
    j.ev = lambda msg, **k: j.evs.append(msg)
    j.db = lambda fn, *a, **k: j.res.append((a[2], a[3], k.get("data")))

    def guji(*args, **kw):
        j.calls.append(args)
        out = tmp_path / "roundcheck"
        (out / "seg-gate").mkdir(parents=True)
        (out / "seg-gate" / "gate.md").write_text("# g\n", encoding="utf-8")
        (out / "summary.json").write_text(json.dumps(_summary()), encoding="utf-8")
        return ""
    j.guji = guji
    j.run_roundcheck()
    a = j.calls[0]
    assert a[:2] == ("round-check", "046") and "--job" in a and a[a.index("--ledger-book") + 1] == "全唐文"
    assert (tmp_path / "ledger.tsv").read_text(encoding="utf-8") == "根因号\t书\n"
    assert (tmp_path / "allow.tsv").read_text(encoding="utf-8") == "x\n"
    names = {(k, n): d for k, n, d in j.res}
    assert names[("check", "seg_gate")]["text"] == "# g\n" and names[("check", "seg_gate")]["blocked"] is False
    assert names[("output", "roundcheck")]["summary"]["ledger_src"] == "ai-team@abc"
    assert "通过" in j.evs[-1]


def test_roundcheck_book_id_fills_ws_repo():
    """QTW 11-20 首批 22 单：只给 --book-id、spec 里 ws_repo=null，新执行机没克隆就备不了工作区。"""
    from guji_manager.jobs.cli import _spec_from_args, fill
    p = argparse.ArgumentParser()
    fill(p)
    for bid, repo in (("995ejelvk0", "guji-workspace/995ejelvk0-quan-tang-wen"),
                      ("988g3f0wsu", "guji-workspace/988g3f0wsu-shi-ji-wen-yuan-ge"),
                      ("96mid1ogzk", "guji-workspace/96mid1ogzk-si-ku-zong-mu")):
        a = p.parse_args(["submit", "--book", "046", "--book-id", bid, "--cv", "v", "--rc-pack", "x", "--rc-ledger", "none"])
        assert SP.normalize(_spec_from_args(a), resolve=lambda r: C1)["ws_repo"] == repo
    a = p.parse_args(["submit", "--book", "046", "--book-id", "995ejelvk0", "--ws-repo", "o/r", "--cv", "v", "--rc-pack", "x",
                      "--rc-ledger", "none"])
    assert SP.normalize(_spec_from_args(a), resolve=lambda r: C1)["ws_repo"] == "o/r"


def test_config_override_spec_submit_and_runner(tmp_path):
    """史記 #5968（11-20）：书仓 workspace.yaml 开了 seg_defect，执行机 db pull 用中心库那份盖掉了，单子照缺省关。
    交单可带 --rc-set 覆盖，进指纹，执行方传 --set 给命令。"""
    from guji_manager.jobs.cli import _spec_from_args, fill
    p = argparse.ArgumentParser()
    fill(p)
    a = p.parse_args(["submit", "--book", "42", "--cv", "v", "--rc-pack", "x", "--rc-ledger", "none",
                      "--rc-set", "seg_defect=true", "--rc-set", "order=seg,group,lib"])
    raw = _spec_from_args(a)
    s = SP.normalize(raw, resolve=lambda r: C1)
    assert s["roundcheck"]["config"] == {"seg_defect": True, "order": ["seg", "group", "lib"]}
    assert "seg_defect=True" in SP.summary(s)
    plain = norm(kind="roundcheck", book="42", cv="v", roundcheck={"pack": "x"})
    assert "config" not in plain["roundcheck"]                            # 不给不出键，老指纹不变
    assert SP.spec_hash(s) != SP.spec_hash(plain)
    for bad in ({"nope": 1}, {"seg_defect": "maybe"}, {"order": ["seg", "x"]}, {"cov_min": 2}):
        with pytest.raises(SP.SpecError, match="config"):
            norm(kind="roundcheck", book="42", cv="v", roundcheck={"pack": "x", "config": bad})
    with pytest.raises(SP.SpecError):
        _spec_from_args(p.parse_args(["submit", "--book", "42", "--cv", "v", "--rc-pack", "x", "--rc-set", "seg_defect"]))

    from guji_manager.jobs import runner as R
    j = object.__new__(R.Job)
    j.spec = {"book": "42", "pages": "all", "roundcheck": {"pack": "x", "main": "main", "config": s["roundcheck"]["config"]}}
    j.dry, j.id, j.aid, j.ws, j.dir = True, 9, 1, "/ws", tmp_path
    j.calls = []
    j.guji = lambda *args, **kw: j.calls.append(args)
    j.run_roundcheck()
    a = list(j.calls[0])
    assert [a[i + 1] for i, x in enumerate(a) if x == "--set"] == ["seg_defect=true", "order=seg,group,lib"]


def test_layer_config_overrides_ws(tmp_path):
    (tmp_path / "workspace.yaml").write_text("id: x\nround_check:\n  lib_min: 3\n  seg_defect: false\n", encoding="utf-8")
    c = RC.LayerConfig.from_ws(tmp_path, RC.parse_sets(["seg_defect=on", "cov_min=0.85"]))
    assert c.as_dict() == {"order": ["seg", "group", "lib"], "cov_min": 0.85, "lib_min": 3, "seg_defect": True}
    (tmp_path / "workspace.yaml").write_text("round_check:\n  lib_min: x\n  seg_defect: true\n", encoding="utf-8")
    assert RC.LayerConfig.from_ws(tmp_path).as_dict()["seg_defect"] is True     # 坏键跳过，好键照用
    with pytest.raises(ValueError):
        RC.parse_sets(["seg_defect"])


def test_human_lost_and_admit_changed(tmp_path):
    """K5／K6（11-20，殿本 PUA 线）：候选包新掉的人裁、放行字变（旧字是人裁或＝参校本的标可疑）。"""
    m, c = tmp_path / "m" / "vol01", tmp_path / "c" / "vol01"
    _page(m, "seed_admit", {"columns": [{"chars": [
        {"id": "1:1:1", "char": "士", "admit": True, "channel": "match_solo"},
        {"id": "1:1:2", "char": "官", "admit": True, "channel": "human"},
        {"id": "1:1:3", "char": "二", "admit": True, "channel": "match_solo"},
        {"id": "1:1:4", "char": "栖", "admit": True, "channel": "human",
         "evidence": {"human_unbound": {"char": "栖", "status": "unanchored"}}}]}]})
    _page(c, "seed_admit", {"columns": [{"chars": [
        {"id": "1:1:1", "char": "十", "admit": True, "channel": "ref_lib"},
        {"id": "1:1:2", "char": "宫", "admit": True, "channel": "witness3"},
        {"id": "1:1:3", "char": "一", "admit": True, "channel": "match_solo"},
        {"id": "1:1:4", "char": "栖", "admit": False, "channel": "",
         "evidence": {"human_unbound": {"char": "栖", "status": "unanchored"}}},
        {"id": "1:1:5", "char": "有", "admit": False, "channel": "", "doubts": ["human_unbound"],
         "evidence": {"human_unbound": {"char": "有", "status": "unanchored"}}}]}]})
    _page(c, "align_ref", {"chars": [{"id": "1:1:1", "align_char": "士"}, {"id": "1:1:3", "align_char": "三"}]})
    lost, changed = RC.human_and_admit_changes(tmp_path / "m", tmp_path / "c", "vol01")
    assert [r["cell"] for r in lost] == ["1:1:5"]             # 1:1:4 main 里本来就掉了，不算新掉
    why = {r["cell"]: r["可疑"] for r in changed}
    assert why == {"1:1:1": "旧字＝参校本", "1:1:2": "旧字是人裁", "1:1:3": ""}


# ── 正文口径（--body，12-03 Book 定）──
def test_body_counts_drop_nonbody_pages(tmp_path):
    root = tmp_path / "046"
    d = root / "seed_admit"
    d.mkdir(parents=True)
    for pg, chars in {1: [("天", True), ("己", False), ("地", None)], 2: [("官", False), ("職", True)], 3: [("人", False)]}.items():
        cs = [{"id": f"046:{pg}:1:{i}", "char": ch, "admit": bool(a), **({"channel": "excluded"} if a is None else {})}
              for i, (ch, a) in enumerate(chars, 1)]
        (d / f"p{pg:04d}.json").write_text(json.dumps({"seed_admit": {"columns": [{"chars": cs}]}}, ensure_ascii=False),
                                          encoding="utf-8")
    n, facts = RC.pending_facts(tmp_path, "046")
    assert (n, len(facts)) == (5, 3)                            # 原口径不变：非 excluded 5 格、待审 3
    y = tmp_path / "046.yaml"
    y.write_text("page_kinds:\n  roster: [2]\n", encoding="utf-8")
    nb, src = RC.nonbody_pages("046", y)
    assert nb == {"2": "roster"} and src == str(y)
    b = RC.body_counts(tmp_path, "046", nb)
    assert b == {"cells": 3, "total": 2, "pass_rate": round(1 - 2 / 3, 6), "nonbody_cells": 2, "nonbody_pending": 1,
                 "nonbody_pages": ["2"]}
    assert RC.body_counts(tmp_path, "046", {})["cells"] == n    # 没有非正文页时与原口径一致


def test_summary_row_body_columns():
    s = _summary()
    assert RC.summary_row({"id": 1, "status": "done"}, s).get("正文格") is None
    s["pending_body"] = {"cells": 900, "total": 5}
    row = RC.summary_row({"id": 1, "status": "done"}, s)
    assert (row["正文格"], row["正文待审"]) == (900, 5) and row["全册格"] == 1000


def test_body_option_spec_submit_and_runner(tmp_path):
    """--rc-body：进单子（不给不出键，老指纹不变），执行方给命令加 --body。"""
    from guji_manager.jobs.cli import _spec_from_args, fill
    p = argparse.ArgumentParser()
    fill(p)
    a = p.parse_args(["submit", "--book", "42", "--cv", "v", "--rc-pack", "x", "--rc-ledger", "none", "--rc-body"])
    s = SP.normalize(_spec_from_args(a), resolve=lambda r: C1)
    assert s["roundcheck"]["body"] is True
    plain = norm(kind="roundcheck", book="42", cv="v", roundcheck={"pack": "x"})
    assert "body" not in plain["roundcheck"]
    assert SP.spec_hash(s) != SP.spec_hash(plain)

    from guji_manager.jobs import runner as R
    j = object.__new__(R.Job)
    j.spec = {"book": "42", "pages": "all", "roundcheck": s["roundcheck"]}
    j.dry, j.id, j.aid, j.ws, j.dir = True, 9, 1, "/ws", tmp_path
    j.calls = []
    j.guji = lambda *args, **kw: j.calls.append(args)
    j.run_roundcheck()
    assert "--body" in j.calls[0]


def test_cell_rows_match_pending_stats_columns():
    """G1（Book 12-04）：round-check 逐格 cells.tsv 与 pending-stats 同列，suggest --cells 能直接吃。"""
    from guji_manager import diagnose
    facts = {"046:1:1:2": {"ref": "己", "top": "已", "doubts": "near_form"},
             "046:3:2:5": {"ref": "", "top": "", "doubts": ""}}
    got = {"046:1:1:2": ("near_form_guard", "x"), "046:3:2:5": ("lib_missing", "")}
    rows = RC.cell_rows("046", facts, got, nonbody={"3": "roster"})
    assert [r["cell"] for r in rows] == ["1:1:2", "3:2:5"] and all(set(RC.CELL_COLS) <= set(r) for r in rows)
    assert [r["pending_reason"] for r in rows] == ["near_form_guard", "lib_missing"]
    assert rows[0]["ref"] == "己" and rows[0]["top"] == "已" and rows[0]["vol"] == "046"
    assert [r["kind"] for r in rows] == ["body", "roster"]
    diagnose.signals(rows, None)                               # suggest 用的同一入口能吃
    assert RC.cell_rows("046", facts, None)[0]["pending_reason"] == "unknown"   # 原因码没算成


def test_selfcheck_state_none_and_stale(monkeypatch, tmp_path):
    from guji_manager import round_check as rc
    import guji_manager._cv as _cvm
    from guji_manager.clustering import glyph_selfcheck as G
    db = tmp_path / "glyph.db"
    monkeypatch.setattr(_cvm, "glyph_db_path", lambda: str(db), raising=False)
    monkeypatch.setattr(G, "load_findings", lambda out=None: ({}, []))
    assert rc.selfcheck_state()["state"] == "none"
    db.write_bytes(b"")
    monkeypatch.setattr(G, "load_findings", lambda out=None: ({"db_fp": "k1:1:old", "created_at": "t"}, []))
    monkeypatch.setattr(G, "library_rows", lambda p: {})
    monkeypatch.setattr(G, "_fingerprint", lambda lib: "k1:0:new")
    assert rc.selfcheck_state()["state"] == "stale"
    monkeypatch.setattr(G, "_fingerprint", lambda lib: "k1:1:old")
    assert rc.selfcheck_state()["state"] == "fresh"


def test_preflight_lists_all_missing(tmp_path):
    ws, cv = tmp_path / "ws", tmp_path / "cv"
    (ws / "config").mkdir(parents=True)
    cv.mkdir()
    (ws / "config" / "b.yaml").write_text("sim: models/glyph_sim_qtw_v2/model.pt\n", encoding="utf-8")
    miss = RC.preflight(ws, cv)
    assert len(miss) == 4
    assert any("book_prompt" in m["缺"] for m in miss)
    assert any("pair_clf" in m["缺"] for m in miss) and any("glyph_sim_qtw_v2" in m["缺"] for m in miss)
    assert any("corpus" in m["缺"] for m in miss)
    (ws / "corpus").mkdir()
    (ws / "corpus" / "a.txt").write_text("x", encoding="utf-8")
    (ws / "config" / "groups").mkdir()
    (ws / "config" / "groups" / "pair_clf.json").write_text("{}", encoding="utf-8")
    (ws / "config" / "groups" / "book_prompt.json").write_text("{}", encoding="utf-8")
    (cv / "models" / "glyph_sim_qtw_v2").mkdir(parents=True)
    (cv / "models" / "glyph_sim_qtw_v2" / "model.pt").write_text("x", encoding="utf-8")
    (ws / "config" / "b.yaml").write_text("sim: models/glyph_sim_qtw_v2/model.pt\nstages:\n  pair: {model: config/groups/pair_clf.json}\n",
                                          encoding="utf-8")
    assert RC.preflight(ws, cv) == []


def test_preflight_group_files_named_by_config_and_pair_mount(tmp_path):
    """册配置点名的字组文件缺了、pair_clf 在却没挂 stages.pair：都要提醒（待办 #38／#39）。"""
    ws, cv = tmp_path / "ws", tmp_path / "cv"
    (ws / "config" / "groups").mkdir(parents=True)
    (ws / "corpus").mkdir()
    (ws / "corpus" / "a.txt").write_text("x", encoding="utf-8")
    cv.mkdir()
    for n in ("pair_clf.json", "book_prompt.json"):
        (ws / "config" / "groups" / n).write_text("{}", encoding="utf-8")
    (ws / "config" / "b.yaml").write_text("x: config/groups/l2model/jys.json\n", encoding="utf-8")
    miss = RC.preflight(ws, cv)
    assert any("l2model/jys.json" in m["缺"] for m in miss)
    assert any("stages.pair" in m["缺"] for m in miss)
    (ws / "config" / "groups" / "l2model").mkdir()
    (ws / "config" / "groups" / "l2model" / "jys.json").write_text("{}", encoding="utf-8")
    (ws / "config" / "b.yaml").write_text("x: config/groups/l2model/jys.json\nstages:\n  pair: {model: config/groups/pair_clf.json}\n", encoding="utf-8")
    assert RC.preflight(ws, cv) == []


def test_exit_4a_counts():
    rows = [{"码": "S04", "pending_reason": "seg_defect", "格数": 5},
            {"码": "C01", "pending_reason": "stage_missing", "格数": 3},
            {"码": "X99", "pending_reason": "unknown", "格数": 2}]
    x = RC.exit_4a(rows)
    assert (x["c01"], x["unknown"], x["pass"]) == (3, 2, False)
    assert RC.exit_4a(rows[:1])["pass"] is True
    assert RC.exit_4a(None) is None


def test_verdict_and_summary_show_4a_and_land_stale():
    s = _summary()
    s["exit_4a"] = {"c01": 3, "unknown": 0, "no_landing": 0, "no_landing_codes": [], "pass": False}
    s["pass_2d"] = False
    s["land_stale"] = {"landed": "046-r10", "main": "046-r11"}
    v = RC.verdict_line(s)
    assert "C01 3" in v and "2d 不算过" in v and "待审单落后" in v and "046-r10" in v
    row = RC.summary_row({"id": 1, "book": "046", "status": "succeeded"}, s)
    assert row["C01"] == 3 and row["2d"] == "不过" and row["待审单落后"] == "046-r10→046-r11"
    assert "待审单落后" not in RC.verdict_line(_summary())


def test_resourced_pages_from_raw_index(tmp_path):
    """两包 `_raw_index.json` 原图 sha 不同的页＝换图页（后汉书 21:56 重拆，12-14）；只一包有、缺表都不算。"""
    pm, pc = tmp_path / "m" / "21", tmp_path / "c" / "21"
    pm.mkdir(parents=True)
    pc.mkdir(parents=True)
    (pm / "_raw_index.json").write_text(json.dumps({"55.png": {"sha256": "a"}, "56.png": {"sha256": "b"},
                                                    "57.png": {"sha256": "c"}}), encoding="utf-8")
    (pc / "_raw_index.json").write_text(json.dumps({"55.png": {"sha256": "a"}, "56.png": {"sha256": "B"},
                                                    "58.png": {"sha256": "d"}}), encoding="utf-8")
    assert RC.resourced_pages(tmp_path / "m", tmp_path / "c", "21") == [56]
    assert RC.resourced_pages(tmp_path / "m", tmp_path / "x", "21") == []
    assert RC._ranges([1, 2, 3, 5, 7, 8]) == "1-3,5,7-8"


def test_warp_changed_pages_by_warped_size(tmp_path):
    """列几何变页（@25 head_extend 等换了 column_warp 尺寸）：对照包这些页列图再生对不上，按换图页处理（三国志 14／13，12-21）。"""
    import json
    for side, sizes in (("m", {1: [214, 2415], 2: [200, 2400]}), ("c", {1: [214, 2415], 2: [200, 2520]})):
        d = tmp_path / side / "13" / "column_warp"
        d.mkdir(parents=True)
        for p, wh in sizes.items():
            (d / f"p{p:04d}.json").write_text(json.dumps({"column_warp": {"columns": [{"col": 1, "warped_size": wh}]}}), encoding="utf-8")
    assert RC.warp_changed_pages(tmp_path / "m", tmp_path / "c", "13") == [2]
    assert RC.warp_changed_pages(tmp_path / "m", tmp_path / "nope", "13") == []


def test_cover_lost_reports_cover_page_with_admitted_cells_but_zero_in_candidate(tmp_path):
    def mk(root, pages):
        d = root / "046" / "seed_admit"
        d.mkdir(parents=True)
        for pg, chars in pages.items():
            cs = [{"id": f"046:{pg}:1:{i}", "char": ch, "admit": a} for i, (ch, a) in enumerate(chars, 1)]
            (d / f"p{pg:04d}.json").write_text(json.dumps({"seed_admit": {"columns": [{"chars": cs}]}}, ensure_ascii=False),
                                              encoding="utf-8")
    mk(tmp_path / "m", {1: [("書", True), ("衣", False)], 2: [("官", True)], 3: [("人", True)]})
    mk(tmp_path / "c", {2: [("官", True)], 3: [("人", True)]})
    nb = {"1": "cover", "2": "roster", "3": "cover"}
    got = RC.cover_lost(tmp_path / "m", tmp_path / "c", "046", nb)
    assert got == [{"页": 1, "main格": 2, "main放行": 1, "候选格": 0}]      # p3 候选有格不报；p2 是 roster 不看
    assert RC.cover_lost(tmp_path / "m", tmp_path / "c", "046", {"2": "roster"}) == []
    mk(tmp_path / "m2", {1: [("書", False)]})
    assert RC.cover_lost(tmp_path / "m2", tmp_path / "c", "046", {"1": "cover"}) == []   # main 没放行字不报
