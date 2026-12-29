"""形近字配置解析器（形近字线 12-28）：层叠出处、写入路试算、系列共用文件比对、命令行。中心库用假查询，不联网。"""
import io
import json
import os
from types import SimpleNamespace

import pytest

from guji_manager import cli_policy, near_policy as NP

WS = "9testbook0"
DEFAULTS = """
groups: {config: demo@3}
params:
  char_decide: {group_flow_exclude: [xjz]}
  glyph_match: {stages: {pair: {model: config/groups/pair_clf.json, final: true}}}
"""
GROUP = """
params:
  char_decide: {group_flow_exclude: [ry]}
"""
CLF = {"pairs": {"己已": {"tier": 1}, "日曰": {"tier": 3}}, "context": []}


def _fake(files, vols, groups=None):
    """中心库假查询：files＝{路径: 正文}，vols＝{册: yaml}，groups＝{(组空间, 路径): 正文}。"""
    calls = []

    def q(sql, params):
        calls.append((sql, params))
        assert sql.lower().startswith("select"), "解析器只许读中心库"
        if sql.startswith("select src_path, bytes"):
            return [(p, len(t), None) for p, t in files.items()]
        if sql.startswith("select raw from files"):
            t = files.get(params[1]) if params[0] == WS else (groups or {}).get(tuple(params))
            return [(t,)] if t is not None else []
        if sql.startswith("select book from books"):
            return [(v,) for v in sorted(vols)][:1]
        if sql.startswith("select raw from books"):
            return [(vols[params[1]],)] if params[1] in vols else []
        raise AssertionError(sql)
    q.calls = calls
    return q


@pytest.fixture
def book(tmp_path):
    q = _fake({"config/book_defaults.yaml": DEFAULTS, "config/groups/pair_clf.json": json.dumps(CLF, ensure_ascii=False)},
              {"01": "params: {}\n", "02": "params: {char_decide: {group_flow_exclude: [jys]}}\n"},
              {("group-demo", "config/group/v3.yaml"): GROUP})
    vol = NP.central_snapshot(WS, tmp_path, query=q)
    with NP.book_env(tmp_path, WS):
        yield NP.BookView(WS, vol)


# ---------------------------------------------------------------- 出处

L = lambda **kw: [(n, p) for n, p in kw.items()]  # noqa: E731


def test_origin_top_layer_wins_and_keeps_what_it_covered():
    ly = [("系列", {"s": {"k": [1, 2]}}), ("书", {"s": {"k": [1]}}), ("册", {"s": {"other": 9}})]
    assert NP.origin(ly, "s", "k") == ([1], "书", [("系列", [1, 2])])
    assert NP.origin(ly, "s", "other") == (9, "册", [])
    assert NP.lost_by_override(ly, "s", "k") == ["s.k：系列 写了 2，被 书 整个盖掉"]


def test_origin_list_delta_adds_on_lower_layer_and_loses_nothing():
    ly = [("系列", {"s": {"k": ["shi", "ry"]}}), ("书", {"s": {"k": {"+": ["rr", "ry"]}}}), ("册", {"s": {"k": {"-": ["shi"]}}})]
    assert NP.origin(ly, "s", "k") == (["ry", "rr"], "系列＋书＋册", [])
    assert NP.lost_by_override(ly, "s", "k") == []
    # 加减写法叠在整份抄之上：抄漏的那层照样报
    ly = [("系列", {"s": {"k": ["shi", "ry"]}}), ("书", {"s": {"k": ["shi"]}}), ("册", {"s": {"k": {"+": ["rr"]}}})]
    assert NP.origin(ly, "s", "k") == (["shi", "rr"], "书＋册", [("系列", ["shi", "ry"])])
    assert NP.lost_by_override(ly, "s", "k") == ["s.k：系列 写了 ry，被 书＋册 整个盖掉"]


def test_list_delta_same_as_cv_merge():
    from guji_manager._cv import book_config_mod as BC
    if not hasattr(BC, "apply_list_delta"):
        pytest.skip("本机 cv 还没有列表加减写法")
    below, d = ["a", "b", "c"], {"+": ["d", "a"], "-": ["b"]}
    assert NP.is_list_delta(d) and BC.is_list_delta(d)
    assert NP.origin([("系列", {"s": {"k": below}}), ("书", {"s": {"k": d}})], "s", "k")[0] == BC.merge({"params": {"s": {"k": below}}}, {"params": {"s": {"k": d}}})["params"]["s"]["k"]


def test_snapshot_pulls_named_group_models_only(tmp_path):
    """书点了名才从组里取共用模型；没点名连查都不查。"""
    from guji_manager._cv import book_config_mod as BC
    if not hasattr(BC, "group_model_refs"):
        pytest.skip("本机 cv 还没有组共用模型")
    rel = "config/group/models/v2/config/groups/l2model/jys.json"

    def run(defaults, home, group=GROUP):
        base = _fake({"config/book_defaults.yaml": defaults}, {"01": "params: {}\n"},
                     {("group-demo", "config/group/v3.yaml"): group, ("group-demo", rel): '{"a": 1}'})
        asked = []

        def q(sql, params):
            if "src_path like ?" in sql:
                asked.append(params)
                return [(rel, 8, None)]
            return base(sql, params)
        NP.central_snapshot(WS, home, query=q)
        return asked, home / "main" / ".borrowed" / "group-demo" / rel
    asked, f = run(DEFAULTS, tmp_path / "a")
    assert not asked and not f.exists()
    asked, f = run(DEFAULTS.replace("{config: demo@3}", "{config: demo@3, model: [demo@2]}"), tmp_path / "b")
    assert asked == [["group-demo", "config/group/models/v2/%"]] and f.read_text(encoding="utf-8") == '{"a": 1}'
    with NP.book_env(tmp_path / "b", WS):
        assert NP.find_file("config/groups/l2model/jys.json") == ("系列", str(f))
    if not hasattr(BC, "SHARED_MODELS_KEY"):
        return
    asked, f = run(DEFAULTS, tmp_path / "c", GROUP + "\nshared_models: 2\n")          # 组配置自带：书不用点名
    assert asked == [["group-demo", "config/group/models/v2/%"]] and f.is_file()
    with NP.book_env(tmp_path / "c", WS):
        assert NP.find_file("config/groups/l2model/jys.json") == ("系列", str(f))


def test_origin_null_deletes_lower_layer_and_missing_is_unset():
    ly = [("系列", {"s": {"k": 1}}), ("书", {"s": {"k": None}})]
    val, src, under = NP.origin(ly, "s", "k")
    assert val is NP._UNSET and src is None and under == [("系列", 1)]
    assert NP.origin(ly, "s", "nope")[1] is None


def test_origin_set_defaults_field_is_replaced_whole():
    """套书缺省那层不逐键叠：上层写了同名字段，下层整个字段都不算；系列层则逐键叠。"""
    up = ("书", {"s": {"f": {"b": 2}}})
    assert NP.origin([(NP.SET_LAYER, {"s": {"f": {"a": 1}}}), up], "s", "f", "a")[1] is None
    assert NP.origin([("系列", {"s": {"f": {"a": 1}}}), up], "s", "f", "a")[:2] == (1, "系列")


# ---------------------------------------------------------------- 快照与一本书

def test_snapshot_layers_and_env_restored(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_WORKSPACE", "before")
    monkeypatch.delenv("GUJI_DATA_HOME", raising=False)
    q = _fake({"config/book_defaults.yaml": DEFAULTS}, {"01": "params: {}\n"}, {("group-demo", "config/group/v3.yaml"): GROUP})
    assert NP.central_snapshot(WS, tmp_path, query=q) == "01"
    with NP.book_env(tmp_path, WS):
        names = [n for n, _ in NP.param_layers(tmp_path / "main" / WS / "books" / "01.yaml")[0]]
        assert names[0] == "系列 demo@3" and names[1] == "书"
    assert os.environ["GUJI_WORKSPACE"] == "before" and "GUJI_DATA_HOME" not in os.environ
    with pytest.raises(KeyError):
        NP.central_snapshot(WS, tmp_path, "99", query=q)


def test_big_or_r2_file_is_placeholder(tmp_path):
    def q(sql, params):
        if sql.startswith("select src_path, bytes"):
            return [("config/groups/l2model/ry.json", NP.BIG + 1, None), ("config/groups/ids/rr.json", 5, "r2key")]
        if sql.startswith("select raw from books"):
            return [("params: {}\n",)]
        raise AssertionError("大文件不该下载：" + sql)
    NP.central_snapshot(WS, tmp_path, "01", query=q)
    d = tmp_path / "main" / WS / "config" / "groups"
    assert (d / "l2model" / "ry.json").read_text() == (d / "ids" / "rr.json").read_text() == "{}"


def test_resolved_values_equal_real_admit_params(book):
    """出处推出的值必须等于收尾跑批那个类算出来的值。"""
    val, src, _ = NP.origin(book.layers, NP.ADMIT, "group_flow_exclude")
    assert src == "书" and list(book.admit.group_flow_exclude) == list(val) == ["xjz"]
    assert "ry" in book.admit.group_flow and "xjz" not in book.admit.group_flow
    r = NP.resolve(book, "日", "曰")
    assert r["by_group"]["ry"]["group_flow"]["value"] is True
    assert "char_decide.group_flow_exclude：系列 demo@3 写了 ry，被 书 整个盖掉" in r["warnings"]


def test_volume_layer_overrides_book(tmp_path):
    q = _fake({"config/book_defaults.yaml": DEFAULTS}, {"02": "params: {char_decide: {group_flow_exclude: [jys]}}\n"},
              {("group-demo", "config/group/v3.yaml"): GROUP})
    NP.central_snapshot(WS, tmp_path, "02", query=q)
    with NP.book_env(tmp_path, WS):
        bv = NP.BookView(WS, "02")
        assert "jys" not in bv.admit.group_flow
        r = NP.resolve(bv, "己", "已")
    assert r["by_group"]["jys"]["group_flow"] == {"value": False, "from": bv.layers[-1][0]}


def test_probe_does_not_print_or_write(book, capsys):
    before = {p: p.stat().st_mtime_ns for p in book_files()}
    NP.resolve(book, "日", "曰")
    assert capsys.readouterr().err == ""
    assert {p: p.stat().st_mtime_ns for p in book_files()} == before


def book_files():
    from pathlib import Path
    return [p for p in Path(os.environ["GUJI_DATA_HOME"]).rglob("*") if p.is_file()]


def test_resolve_rejects_bad_pair(book):
    with pytest.raises(ValueError):
        NP.resolve(book, "日", "日")


# ---------------------------------------------------------------- 按对分类器与一句话判法

def _clf(pairs, context=(), final=True, final_pairs=()):
    return {"pairs": pairs, "context": set(context), "final": final, "final_pairs": set(final_pairs)}


def test_clf_power():
    assert NP.clf_power(_clf({"甲乙": 3}), "甲乙", "甲") == "改"
    assert NP.clf_power(_clf({"甲乙": 3, "丙甲": 3}), "甲乙", "甲") == "认"          # 首位还牵着别的对
    assert NP.clf_power(_clf({"甲乙": 3, "丙甲": 1}), "甲乙", "甲") == ""            # 牵着刻例不够的对
    assert NP.clf_power(_clf({"甲乙": 3}, context=["丙甲"]), "甲乙", "甲") == ""     # 牵着归文意的对
    assert NP.clf_power(_clf({"甲乙": 2}), "甲乙", "甲") == ""
    assert NP.clf_power(_clf({"甲乙": 3}, final=False), "甲乙", "甲") == ""
    assert NP.clf_power(_clf({"甲乙": 3}, final_pairs=["丙丁"]), "甲乙", "甲") == ""


def _cells(*free):
    one = {k: (None if k in free else "拦") for k in NP.RELEASE_CASES}
    return {"甲": dict(one), "乙": dict(one)}


def test_when_wording():
    assert NP._when(_cells(*NP.RELEASE_CASES)) == "文意判出就放"
    assert NP._when(_cells()) == ""
    assert NP._when(_cells("整理本同", "两者都同")) == "文意判的字与整理本相同才放"
    assert NP._when(_cells("整理本同", "两者都同", "整理本空")) == "文意判的字与整理本不冲突才放"
    assert NP._when(_cells("机器首选同", "两者都同")) == "文意判的字与机器首选相同才放"
    assert NP._when(_cells("两者都同")) == "文意判的字与整理本、机器首选都相同才放"


# ---------------------------------------------------------------- 系列共用文件

M, I = "config/groups/l2model/ry.json", "config/groups/ids/rr.json"


def test_shared_drift():
    own = {"config/groups/book_prompt.json": "x"}
    ok = {"a": {M: "1", I: "2", **own}, "b": {M: "1", I: "2", "config/groups/book_prompt.json": "y"}}
    assert NP.shared_drift(ok) == {"diff": {}, "absent": {}, "same": [I, M]}          # 各书自己的文件不比
    bad = NP.shared_drift({"a": {M: "1", I: "2"}, "b": {M: "9"}})
    assert bad["diff"] == {M: {"1": ["a"], "9": ["b"]}} and bad["absent"] == {I: ["b"]} and bad["same"] == []
    assert NP.shared_drift({"a": {M: "1"}}, ["a", "b"])["absent"] == {M: ["b"]}       # 一个文件都没有的书也报


# ---------------------------------------------------------------- 命令行

def _args(**kw):
    return SimpleNamespace(**{**dict(action="near", who=None, pairs=[], all=False, json=False, scan_code=False, vol=None, workspace=None, out=None), **kw})


def test_cli_near_reads_workspace(tmp_path, monkeypatch):
    q = _fake({"config/book_defaults.yaml": DEFAULTS}, {"01": "params: {}\n"}, {("group-demo", "config/group/v3.yaml"): GROUP})
    NP.central_snapshot(WS, tmp_path, query=q)
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path))
    monkeypatch.setenv("GUJI_DATA_BRANCH", "main")
    monkeypatch.delenv("GUJI_WORKSPACE", raising=False)
    monkeypatch.delenv("GUJI_BOOK_CONFIG_DIR", raising=False)
    out = io.StringIO()
    assert cli_policy.run(_args(who=WS, pairs=["日曰"], workspace=str(tmp_path / "ws" / WS)), out) == 0
    assert "「日」「曰」：" in out.getvalue() and "册 01" in out.getvalue()
    assert "GUJI_WORKSPACE" not in os.environ


def test_cli_near_usage_errors():
    assert cli_policy.run(_args(who="没有这本书", pairs=["日曰"]), io.StringIO()) == 2
    assert cli_policy.run(_args(who=WS), io.StringIO()) == 2
    assert cli_policy.run(_args(who=WS, pairs=["日"]), io.StringIO()) == 2


def test_shared_books_registered():
    from guji_manager import book_policy
    nm = book_policy.names()
    assert {k: set(v) for k, v in NP.shared_books().items()} == {"文渊阁三史": {nm["汉书"], nm["后汉书"], nm["三国志"]}}


def test_cli_near_share_exit_code(monkeypatch):
    books = [b for bs in NP.shared_books().values() for b in bs]
    monkeypatch.setattr(NP, "central_shas", lambda bs, query=None: {b: {M: "1"} for b in bs})
    assert cli_policy.run(_args(action="near-share"), io.StringIO()) == 0
    monkeypatch.setattr(NP, "central_shas", lambda bs, query=None: {b: {M: "1" if b != books[0] else "2"} for b in bs})
    out = io.StringIO()
    assert cli_policy.run(_args(action="near-share"), out) == 1 and "不一致" in out.getvalue()


def test_total_entry_does_not_force_workspace():
    """总入口见到 book 参数就强制 -w；本命令不用工作区，参数名不能叫 book。"""
    import argparse
    ap = argparse.ArgumentParser()
    cli_policy.add_parser(ap.add_subparsers())
    p = ap._subparsers._group_actions[0].choices["policy"]
    assert not any(a.dest == "book" for a in p._actions)


def test_provisional_expiry_shown_and_only_overdue_warns(book, monkeypatch):
    for due, late in (("2999-01-01", False), ("2020-01-01", True), (None, False)):
        monkeypatch.setattr(NP, "provisional_expiry", lambda due=due: {"ji": {"expires": due, "by": "某人", "basis": "某依据"}} if due else {})
        r = NP.resolve(book, "即", "卽")
        pv = r["by_group"]["ji"]["provisional"]
        assert pv["active"] and pv["expires"] == due and pv["overdue"] is late
        assert any("到期" in w for w in r["warnings"]) is late
        text = "\n".join(cli_policy.near_text(r))
        assert (f"{due} 到期" if due else "没登记到期日") in text


def test_provisional_expiry_missing_file_is_empty(tmp_path, monkeypatch):
    from guji_manager._cv import near_registry_mod
    monkeypatch.setattr(near_registry_mod, "REPO", tmp_path)
    assert NP.provisional_expiry() == {}
