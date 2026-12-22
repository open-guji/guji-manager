"""机器改字抽检表：分档、统计、渲染、从 git 取旧字。"""

import json
import subprocess

from guji_manager import machine_audit as ma


def test_tier():
    av = lambda a, b: {a, b} == {"隱", "隠"}
    assert ma.tier("□", "已", "已", av) is None            # F 同整理本
    assert ma.tier("□", "隱", "隠", av) is None            # E 异体
    assert ma.tier("□", "已", "巳", av) == "A"
    assert ma.tier("己", "日", "曰", av) == "A"
    assert ma.tier("□", "入", "人", av) == "B"
    assert ma.tier("□", "撰", "𢰅", av) == "C"
    assert ma.tier("□", "直", None, av) == "D"
    assert ma.tier("□", "直", "〓", av) == "D"             # 整理本也缺字
    assert ma.tier("字", "", "字", av) == "C"              # 改成空，留着看


def test_audit_cells_counts_and_skips():
    old = {"1:1:1": "", "1:1:2": "", "1:1:3": "", "1:1:4": "甲", "1:1:5": "乙"}
    new = {"1:1:1": "已", "1:1:2": "入", "1:1:3": "人", "1:1:4": "甲", "1:1:5": "丙"}
    sig = {"1:1:1": {"ref": "巳", "channel": "group_flow", "prov": "match"},
           "1:1:2": {"ref": "人", "channel": "x", "prov": "match"},
           "1:1:3": {"ref": "人", "channel": "match_ref", "prov": "match"},
           "1:1:5": {"ref": "丁", "channel": "ctx", "prov": "human"}}
    r = ma.audit_cells("vol20", old, new, sig, None, ai_pins=frozenset())
    assert [(x["cell"], x["tier"]) for x in r["rows"]] == [("1:1:1", "A"), ("1:1:2", "B")]
    assert (r["n_changed"], r["n_human"], r["n_same_ref"]) == (4, 1, 1)
    # 产物 prov=human 的 1:1:5 在 AI 钉名单里：不算人裁，按机器改字分档（ref 丁≠丙，进档）
    r2 = ma.audit_cells("vol20", old, new, sig, None, ai_pins=frozenset({"vol20:1:1:5"}))
    assert r2["n_human"] == 0 and r2["n_ai_pin"] == 1 and any(x["cell"] == "1:1:5" for x in r2["rows"])
    # 没拿到名单：不当人裁计，单列、不列档
    r3 = ma.audit_cells("vol20", old, new, sig, None)
    assert r3["n_human"] == 0 and r3["n_human_unsplit"] == 1 and not any(x["cell"] == "1:1:5" for x in r3["rows"])


def test_pack_signals_and_render(tmp_path):
    pk = tmp_path / "vol20"
    (pk / "seed_admit").mkdir(parents=True)
    (pk / "align_ref").mkdir()
    seed = {"seed_admit": {"columns": [{"chars": [{"id": "vol20:5:1:1", "char": "已", "admit": True,
                                                   "channel": "group_flow", "provenance": "match"}]}]}}
    align = {"align_ref": {"chars": [{"id": "vol20:5:1:1", "align_char": "巳", "align_op": "sub"}]}}
    (pk / "seed_admit" / "p0005.json").write_text(json.dumps(seed), encoding="utf-8")
    (pk / "align_ref" / "p0005.json").write_text(json.dumps(align), encoding="utf-8")
    sig = ma.pack_signals(tmp_path, "vol20")
    assert sig["5:1:1"] == {"ref": "巳", "char": "已", "channel": "group_flow", "prov": "match", "pin_level": None}
    res = {"vol20": ma.audit_cells("vol20", {"5:1:1": ""}, {"5:1:1": "已"}, sig, None)}
    md = ma.render(res)
    assert "| vol20 | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 0 |" in md and "## A 档" in md and "vol20:5:1:1" in md
    assert ma.render_tsv(res).splitlines()[1].split("\t")[:3] == ["vol20", "5:1:1", "A"]
    p = ma.write_report(tmp_path, res, "t")
    assert p.exists() and p.with_suffix(".tsv").exists()


def test_old_char_from_git(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                       capture_output=True)
    git("init", "-q")
    f = tmp_path / "Book" / "x.char.json"
    f.parent.mkdir()
    for v in ("a", "b"):
        f.write_text(json.dumps({"v": v}), encoding="utf-8")
        git("add", "-A")
        git("commit", "-qm", v)
    assert ma.old_char_from_git(tmp_path, f.relative_to(tmp_path)) == {"v": "a"}
    assert ma.old_char_from_git(tmp_path, "nope.json") is None


def test_ai_pin_not_counted_as_human_in_compare_and_lib_check():
    """产物把 AI 钉标 provenance=human；回查 text_decision 得到的 ai_pins 里的格不算人裁（CV4 12-22）。"""
    from guji_manager.exp.compare import cell_state
    from guji_manager.ops.lib_text_check import classify
    r = {"id": "03:12:1:13b", "provenance": "human", "admit": True, "char": "内"}
    assert cell_state(r) == "human"                                   # 没名单：分不出，照旧记 human（load_cells 另标 human_unsplit）
    assert cell_state(r, frozenset()) == "human"
    assert cell_state(r, frozenset({"03:12:1:13b"})) == "admit"       # 名单里是 AI 钉：按放行算，不排出错率
    lib = {"03:12:1:13b": {"label": "丙", "provenance": "machine", "at": "", "via": ""}}
    cells = {"03:12:1:13b": {"char": "内", "channel": "human", "admit": True, "provenance": "human"}}
    assert classify(lib, cells)[0]["cat"] == "follow_human" and classify(lib, cells)[0].get("human_unsplit")
    assert classify(lib, cells, ai_pins=frozenset())[0]["cat"] == "follow_human"
    assert classify(lib, cells, ai_pins=frozenset({"03:12:1:13b"}))[0]["cat"] == "machine"


def test_pin_level_evidence_wins_over_name_list():
    """产物自带 evidence.pin_level（cv 分支 claude/pin-level-evidence）优先，旧产物没有才查名单。"""
    from guji_manager.exp.compare import cell_state
    from guji_manager.pin_level import HUMAN_UNSPLIT, human_kind
    from guji_manager.ops.lib_text_check import classify
    r = {"id": "03:12:1:13b", "provenance": "human", "admit": True, "char": "内"}
    assert cell_state({**r, "evidence": {"pin_level": "ai"}}) == "admit"
    assert cell_state({**r, "evidence": {"pin_level": "human"}}, frozenset({"03:12:1:13b"})) == "human"   # 产物说人裁，不被名单盖
    assert cell_state({**r, "evidence": {"pin_level": "library"}}) == "human"                       # library＝级别未知，当没有字段
    assert cell_state({**r, "evidence": {"pin_level": "library"}}, frozenset({"03:12:1:13b"})) == "admit"   # 名单里是 AI 钉
    assert human_kind("x", True, None, "ai") == "ai" and human_kind("x", True, None, "human") == "human"
    assert human_kind("x", True, None, "library") == HUMAN_UNSPLIT                      # library＝未知：没名单分不出
    assert human_kind("x", True, frozenset({"x"}), "library") == "ai" and human_kind("x", True, frozenset(), "library") == "human"
    assert human_kind("x", True, None) == HUMAN_UNSPLIT and human_kind("x", True, frozenset({"x"})) == "ai"
    lib = {"03:12:1:13b": {"label": "丙", "provenance": "machine", "at": "", "via": ""}}
    cells = {"03:12:1:13b": {"char": "内", "channel": "human", "admit": True, "provenance": "human", "evidence": {"pin_level": "ai"}}}
    assert classify(lib, cells)[0]["cat"] == "machine"


def test_ai_pin_keys_merges_events_levels(monkeypatch):
    """事件日志里 level=ai 的钉并进名单，同格有人裁的去掉；事件读失败返回 None。"""
    from guji_manager import pin_level as PL

    class DC:
        def rows_page(self, ws, since_seq=0, level=None, book=None, limit=0):
            return ([{"kind": "confirm", "unit": "cell", "cell_key": "03:1:1:1", "book": "03", "u": 1}] if level == "ai" else []), 0, False
    recs = [({}, {"kind": "confirm", "payload": {"level": "ai"}, "target": {"unit": "cell", "key": "03:1:1:2"}}),
            ({}, {"kind": "confirm", "payload": {"level": "ai"}, "target": {"unit": "cell", "key": "03:1:1:3"}}),
            ({}, {"kind": "confirm", "payload": {"level": "human"}, "target": {"unit": "cell", "key": "03:1:1:3"}})]
    import guji_manager._cv as CV
    monkeypatch.setattr(CV, "iter_event_records", lambda d, gate=False: iter(recs), raising=False)
    assert PL.ai_pin_keys("ws", client=DC(), events_dir="/x") == frozenset({"03:1:1:1", "03:1:1:2"})
    monkeypatch.setattr(CV, "iter_event_records", lambda d, gate=False: (_ for _ in ()).throw(OSError("x")), raising=False)
    assert PL.ai_pin_keys("ws", client=DC(), events_dir="/x") is None


def test_load_cells_takes_ai_pins(tmp_path):
    """exp 的 load_cells（rough_bench／report／sample 共用）按名单把 AI 钉格记成 admit、不再是 human。"""
    import json
    from guji_manager.exp.compare import load_cells
    d = tmp_path / "03" / "char_decide"
    d.mkdir(parents=True)
    ch = [{"id": "03:12:1:13b", "provenance": "human", "channel": "human", "admit": True, "char": "内"},
          {"id": "03:12:1:14", "provenance": "human", "channel": "human", "admit": True, "char": "人"}]
    (d / "p0012.json").write_text(json.dumps({"char_decide": {"columns": [{"chars": ch}]}}), encoding="utf-8")
    c = load_cells(tmp_path, "03", None, frozenset({"03:12:1:13b"}))
    assert c["03:12:1:13b"]["state"] == "admit" and c["03:12:1:14"]["state"] == "human" and not c["03:12:1:14"]["human_unsplit"]
    c0 = load_cells(tmp_path, "03")
    assert c0["03:12:1:13b"]["state"] == "human" and c0["03:12:1:13b"]["human_unsplit"]
