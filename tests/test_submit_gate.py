"""交单前对版预检（jobs/submit_gate.py，CV0 12-15）：语料钉 × 目标 cv、配置引用文件、用目标 cv 解析参数。"""
from __future__ import annotations
from guji_manager import waive as _waive

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import types
from pathlib import Path

import pytest

import guji_manager._cv as CV
from guji_manager.jobs import submit_gate as G

WS = "988g25ri0x"


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def cv_repo(tmp_path, monkeypatch):
    """假 cv 仓：提交 A（老）只有 glyph_sim 登记；提交 B 改了异体文件、登记 pair_clf_wyg，还带一份极简 open_guji_cv（探针用）。"""
    repo = tmp_path / "cv"
    (repo / "config" / "dicts").mkdir(parents=True)
    (repo / "config" / "dicts" / "variants.tsv").write_bytes(b"a\tb\n")
    reg = {"items": [{"kind": "glyph_sim_wyg", "path": "models/glyph_sim_wyg/model.pt", "sha256": "0" * 64}]}
    (repo / "config" / "model-registry.json").write_text(json.dumps(reg))
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "A")
    a = _git(repo, "rev-parse", "HEAD")
    (repo / "config" / "dicts" / "variants.tsv").write_bytes(b"a\tb\nc\td\n")
    reg["items"].append({"kind": "pair_clf_wyg", "path": "models/pair_clf_wyg/pair_clf.json", "sha256": "1" * 64})
    (repo / "config" / "model-registry.json").write_text(json.dumps(reg))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "B")
    b = _git(repo, "rev-parse", "HEAD")
    monkeypatch.setattr(CV, "core_corpus_pin_REPO_ROOT", repo, raising=False)
    return types.SimpleNamespace(repo=repo, a=a, b=b)


@pytest.fixture
def db():
    c = sqlite3.connect(":memory:")
    c.executescript("""
        CREATE TABLE files (ws TEXT, src_path TEXT, raw TEXT);
        CREATE TABLE corpus_files (ws TEXT, src_path TEXT, sha256 TEXT);
        CREATE TABLE source_files (ws TEXT, src_path TEXT, sha256 TEXT);
        CREATE TABLE books (ws TEXT, book TEXT, raw TEXT);
        CREATE TABLE workspaces (ws TEXT, dir TEXT);
    """)
    put = lambda ws, p, raw: c.execute("INSERT INTO files VALUES (?,?,?)", (ws, p, raw if isinstance(raw, str) else json.dumps(raw)))  # noqa: E731
    c.execute("INSERT INTO workspaces VALUES (?, ?)", (WS, f"{WS}-hou-han-shu"))
    put(WS, "config/book_defaults.yaml", "groups: {config: wenyuange@19}\nparams:\n  row_segment: {layout_prior: corpus/daizhige/layout_slots.jsonl}\n")
    put("group-wenyuange", "config/group/v19.yaml",
        "params:\n  glyph_match:\n    sim_model: {path: models/glyph_sim_wyg/model.pt}\n"
        "    stages: {pair: {model: models/pair_clf_wyg/pair_clf.json, final: true}}\n")
    c.execute("INSERT INTO books VALUES (?,?,?)", (WS, "01", "id: '01'\ncorpus: 4\n"))
    c.execute("INSERT INTO books VALUES (?,?,?)", (WS, "05", "id: '05'\ncorpus: 5\n"))
    for v in ("01", "05"):
        put(WS, f"config/corpus-pack/pins/{v}.json", {"rows": [{"n": 4, "global": 40, "book": 1, "vol": None},
                                                             {"n": 5, "global": 41, "book": 1, "vol": None}]})
    put(WS, "config/corpus-pack/v1/manifest.json", {"items": [{"root": "ws", "path": "corpus/hhs.txt", "sha256": _sha(b"t")}]})
    c.execute("INSERT INTO corpus_files VALUES (?,?,?)", (WS, "corpus/hhs.txt", _sha(b"t")))
    c.execute("INSERT INTO corpus_files VALUES (?,?,?)", (WS, "corpus/daizhige/layout_slots.jsonl", "x"))
    put("corpus-base", "config/corpus-base/b40/manifest.json",
        {"items": [{"root": "repo", "path": "config/dicts/variants.tsv", "sha256": _sha(b"a\tb\n")}]})
    put("corpus-base", "config/corpus-base/b41/manifest.json",
        {"items": [{"root": "repo", "path": "config/dicts/variants.tsv", "sha256": _sha(b"a\tb\nc\td\n")}]})
    return c


def _spec(vol, commit, **kw):
    return {"kind": "rerun", "book": vol, "cv": commit, "cv_ref": "vX", "ws_glob": f"{WS}-*", **kw}


def test_old_cv_group_model_missing(cv_repo, db):
    """@19 引 pair_clf_wyg，老 cv（A）的仓内与登记表都没有 → 拒；b41 的异体文件也比 A 新 → CorpusDrift 拒。"""
    r = G.check(_spec("05", cv_repo.a), conn=db, probe=False)
    txt = "\n".join(r.problems)
    assert "models/pair_clf_wyg/pair_clf.json" in txt and "组 wenyuange@19" in txt
    assert "底库 b41" in txt and "config/dicts/variants.tsv" in txt and "CorpusDrift" in txt
    assert not any("glyph_sim_wyg" in p for p in r.problems)          # 登记了的模型不算


def test_new_cv_stale_corpus_pin(cv_repo, db):
    """后汉书 01 钉 corpus 4（b40）配新 cv（B）：异体文件改了 → 拒；05 钉 b41 → 过。"""
    r = G.check(_spec("01", cv_repo.b), conn=db, probe=False)
    assert len(r.problems) == 1 and "底库 b40" in r.problems[0] and "改了 1" in r.problems[0]
    r = G.check(_spec("05", cv_repo.b), conn=db, probe=False)
    assert r.problems == [] and any("语料 corpus 5" in c for c in r.checked)


def test_override_corpus_wins(cv_repo, db):
    r = G.check(_spec("01", cv_repo.b, book_overrides={"corpus": 5}), conn=db, probe=False)
    assert r.problems == [] and any("单子 override" in c for c in r.checked)


def test_pin_missing_in_ledger(cv_repo, db):
    r = G.check(_spec("01", cv_repo.b, book_overrides={"corpus": 9}), conn=db, probe=False)
    assert any("钉子账里没有总号 9" in p for p in r.problems)


def test_ws_corpus_changed(cv_repo, db):
    db.execute("UPDATE corpus_files SET sha256 = 'zz' WHERE src_path = 'corpus/hhs.txt'")
    r = G.check(_spec("05", cv_repo.b), conn=db, probe=False)
    assert any("corpus/hhs.txt 已改" in p for p in r.problems)


def test_corpus_dev_skipped(cv_repo, db):
    db.execute("UPDATE books SET raw = ? WHERE book = '01'", ("id: '01'\ncorpus: 4\ncorpus_dev: true\n",))
    r = G.check(_spec("01", cv_repo.b), conn=db, probe=False)
    assert r.problems == [] and any("corpus_dev" in w for w in r.warnings)


def test_book_file_not_found_only_warns(cv_repo, db):
    """config/、corpus/ 找不到只提示（可能在书仓 git 里）；models/ 才拒。"""
    db.execute("DELETE FROM corpus_files WHERE src_path = 'corpus/daizhige/layout_slots.jsonl'")
    r = G.check(_spec("05", cv_repo.b), conn=db, probe=False)
    assert r.problems == [] and any("layout_slots.jsonl" in w for w in r.warnings)


def test_spec_params_model_checked(cv_repo, db):
    r = G.check(_spec("05", cv_repo.b, params={"glyph_match": {"sim_model": {"path": "models/nope/m.pt"}}}), conn=db, probe=False)
    assert any("单子 params" in p and "models/nope/m.pt" in p for p in r.problems)


def test_volume_yaml_groups_refused_only_when_cv_rejects(cv_repo, db):
    """册 yaml 写 groups:：老 cv 静默忽略、不拦；带这条检查的 cv（0.12.55 起）执行机拉库即停，交单就拒。"""
    db.execute("UPDATE books SET raw = ? WHERE book = '05'", ("id: '05'\ncorpus: 5\ngroups: {config: wenyuange@19}\n",))
    assert not any("groups:" in p for p in G.check(_spec("05", cv_repo.b), conn=db, probe=False).problems)
    f = cv_repo.repo / "open_guji_cv" / "core" / "book_config.py"
    f.parent.mkdir(parents=True)
    f.write_text('raise ValueError(f"{p} 里不许写 groups:：归哪个组是书的事")\n', encoding="utf-8")
    _git(cv_repo.repo, "add", "-A")
    _git(cv_repo.repo, "commit", "-qm", "C")
    c = _git(cv_repo.repo, "rev-parse", "HEAD")
    r = G.check(_spec("05", c), conn=db, probe=False)
    assert any("books/05.yaml 里写了 groups:" in p for p in r.problems)
    assert not any("groups:" in p for p in G.check(_spec("01", c), conn=db, probe=False).problems)


def test_skips_other_kinds_and_unresolved(cv_repo, db):
    assert G.check({**_spec("01", cv_repo.b), "kind": "bench"}, conn=db).problems == []
    assert G.check(_spec("01", "dev"), conn=db).problems == []


def test_unknown_commit_warns(cv_repo, db, monkeypatch):
    G.ensure_commit.cache_clear()
    r = G.check(_spec("01", "f" * 40), conn=db, probe=False)
    assert r.problems == [] and any("取不到目标提交" in w for w in r.warnings)
    G.ensure_commit.cache_clear()


def test_iter_paths():
    got = dict(G.iter_paths({"a": {"b": "models/x/y.pt", "c": ["config/z.json", "不是路径", "models x"]}, "d": 3}))
    assert got == {"a.b": "models/x/y.pt", "a.c[0]": "config/z.json"}


def test_probe_classifies(tmp_path, monkeypatch):
    """探针：构造报错算问题；报的是已核到登记的文件只提示；不认识的键只提示。"""
    td = tmp_path / "tree"
    td.mkdir()
    monkeypatch.setattr(G, "run_probe", lambda d, ly, ov: {
        "cv_file": str(td / "open_guji_cv" / "__init__.py"), "n": 2,
        "errors": {"glyph_match": "ValidationError: glyph_match.stages.pair.model 找不到：models/pair_clf_wyg/pair_clf.json",
                   "cut_gate": "ValidationError: x [type=value_error, input_value={}]"},
        "unknown_keys": {"cell_shrink": ["new_key"]}, "unknown_steps": ["future_step"]})
    res = G.GateResult()
    G.probe_check(td, "01", [("组 x@1", {"params": {}})], {}, {"models/pair_clf_wyg/pair_clf.json": "cv 登记表（执行机从 R2 取回）"}, res, "v1")
    assert len(res.problems) == 1 and "cut_gate" in res.problems[0] and "type=" not in res.problems[0]
    assert any("pair_clf.json" in w for w in res.warnings)
    assert any("new_key" in w for w in res.warnings) and any("future_step" in w for w in res.warnings)


def test_probe_real_tree(tmp_path):
    """真跑一次探针子进程：极简 open_guji_cv（merge／rehome_params／STEPS），坏值报错、好值过。"""
    td = tmp_path / "tree"
    pkg = td / "open_guji_cv"
    (pkg / "core").mkdir(parents=True)
    (pkg / "steps").mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "steps" / "__init__.py").write_text("")
    (pkg / "core" / "__init__.py").write_text("")
    (pkg / "core" / "book_config.py").write_text(
        "def merge(b, o, _in_params=False):\n"
        "    out = dict(b)\n"
        "    for k, v in o.items():\n"
        "        if isinstance(v, dict) and isinstance(out.get(k), dict):\n"
        "            out[k] = merge(out[k], v, True)\n"
        "        elif v is None and _in_params: out.pop(k, None)\n"
        "        else: out[k] = v\n"
        "    return out\n")
    (pkg / "core" / "pipeline.py").write_text("def rehome_params(x):\n    return {k: dict(v) for k, v in x.items()}\n")
    (pkg / "core" / "step.py").write_text(
        "from pydantic import BaseModel\n"
        "class P(BaseModel):\n    knn_k: int = 15\n"
        "class S:\n    class spec:\n        params = P\n"
        "STEPS = {'glyph_match': S}\n")
    G._PROBE_CACHE.clear()
    out = G.run_probe(td, [["组", {"glyph_match": {"knn_k": "x", "zz": 1}}], ["册", {"other": {}}]], {})
    assert out["cv_file"].startswith(str(td)), out
    assert "glyph_match" in out["errors"] and out["unknown_keys"] == {"glyph_match": ["zz"]} and out["unknown_steps"] == ["other"]
    G._PROBE_CACHE.clear()
    out = G.run_probe(td, [["组", {"glyph_match": {"knn_k": 3}}]], {"glyph_match": {"knn_k": None}})
    assert out["errors"] == {} and out["n"] == 1


def test_seg_fix_floor(cv_repo, db, monkeypatch):
    """文渊阁组从 row_segment 起重跑：目标 cv 不含已知切分修复 → 拒；含 → 过；起步在 row_segment 之后 → 不核。"""
    monkeypatch.setattr(G, "SEG_FIXES", [(cv_repo.b, "测试修复", "wenyuange")])
    r = G.check(_spec("05", cv_repo.a), conn=db, probe=False)
    assert any("不含 wenyuange 组已知的切分修复" in p and "测试修复" in p for p in r.problems)
    r = G.check(_spec("05", cv_repo.b), conn=db, probe=False)
    assert not any("切分修复" in p for p in r.problems) and "切分修复齐" in r.checked
    r = G.check(_spec("05", cv_repo.a, steps={"from": "glyph_match", "to": None}), conn=db, probe=False)
    assert not any("切分修复" in p for p in r.problems)
    r = G.check(_spec("05", cv_repo.a, steps={"from": "row_segment", "to": None}), conn=db, probe=False)
    assert any("切分修复" in p for p in r.problems)


def test_seg_fix_unknown_commit_only_warns(cv_repo, db, monkeypatch):
    monkeypatch.setattr(G, "SEG_FIXES", [("deadbee", "不存在", "wenyuange")])
    r = G.check(_spec("05", cv_repo.b), conn=db, probe=False)
    assert not any("切分修复" in p for p in r.problems)
    assert any("deadbee" in w for w in r.warnings)


def test_seg_fix_waive(cv_repo, db, monkeypatch):
    monkeypatch.setattr(G, "SEG_FIXES", [(cv_repo.b, "测试修复", "wenyuange")])
    monkeypatch.setenv("GUJI_SEG_FIX_WAIVE", "1")
    r = G.check(_spec("05", cv_repo.a), conn=db, probe=False)
    assert not any("切分修复" in p for p in r.problems)
    assert any("已豁免" in w for w in r.warnings)


def test_seg_fix_min_tag_covers_cherry_pick(cv_repo, db, monkeypatch):
    """修复发版时是 cherry-pick（哈希不同）：目标 cv 含最早含修复的版本 tag 就算齐（12-16 v0.11.16 误报）。"""
    _git(cv_repo.repo, "tag", "v0.11.15", cv_repo.a)
    monkeypatch.setattr(G, "SEG_FIXES", [("deadbee", "cherry-pick 前的哈希", "wenyuange")])
    monkeypatch.setattr(G, "SEG_MIN_TAG", {"wenyuange": "v0.11.15"})
    r = G.check(_spec("05", cv_repo.b), conn=db, probe=False)          # b 在 v0.11.15（=a）之后
    assert not any("切分修复" in p for p in r.problems) and not any("deadbee" in w for w in r.warnings)
    _git(cv_repo.repo, "tag", "-f", "v0.11.15", cv_repo.b)
    r = G.check(_spec("05", cv_repo.a), conn=db, probe=False)          # a 在 tag 之前
    assert any("切分修复" in w for w in r.warnings) or any("切分修复" in p for p in r.problems)


def test_seg_fix_target_fetched_with_history(cv_repo, db, monkeypatch, tmp_path):
    """本机 cv 仓没有目标提交、要现取：须连祖先一起取，不能 --depth 1 把仓变浅，否则修复明明是祖先也判「不含」
    （12-17 三国志线交 v0.11.26 被拒，CV0）。"""
    _git(cv_repo.repo, "config", "uploadpack.allowAnySHA1InWant", "true")
    local = tmp_path / "local"
    _git(tmp_path, "clone", "-q", str(cv_repo.repo), str(local))
    (cv_repo.repo / "c.txt").write_text("c")
    _git(cv_repo.repo, "add", "-A")
    _git(cv_repo.repo, "commit", "-qm", "C")
    c = _git(cv_repo.repo, "rev-parse", "HEAD")
    _git(cv_repo.repo, "checkout", "-q", "--detach", cv_repo.b)
    _git(cv_repo.repo, "branch", "-qf", "side", c)
    monkeypatch.setattr(CV, "core_corpus_pin_REPO_ROOT", local, raising=False)
    monkeypatch.setattr(G, "SEG_FIXES", [(cv_repo.a[:7], "测试修复", "wenyuange")])
    monkeypatch.setattr(G, "SEG_MIN_TAG", {})
    G.ensure_commit.cache_clear()
    r = G.check(_spec("05", c), conn=db, probe=False)
    G.ensure_commit.cache_clear()
    assert not any("切分修复" in p for p in r.problems), r.problems
    assert "切分修复齐" in r.checked, (r.checked, r.warnings)
    assert _git(local, "rev-parse", "--is-shallow-repository") == "false"


def test_probe_folds_admit_keys_per_layer(tmp_path):
    """基础层写旧键 seed_admit、册层写新键 char_decide：探针每层先折叠再叠，不报「同时写了」（QTW 全唐文 063，2026-12-17）。
    同一层两个键都写仍报错。"""
    td = tmp_path / "tree"
    pkg = td / "open_guji_cv"
    (pkg / "core").mkdir(parents=True)
    (pkg / "steps").mkdir()
    for f in (pkg / "__init__.py", pkg / "steps" / "__init__.py", pkg / "core" / "__init__.py"):
        f.write_text("")
    (pkg / "core" / "book_config.py").write_text(
        "def merge(b, o, _in_params=False):\n"
        "    out = dict(b)\n"
        "    for k, v in o.items():\n"
        "        if isinstance(v, dict) and isinstance(out.get(k), dict):\n"
        "            out[k] = merge(out[k], v, True)\n"
        "        else: out[k] = v\n"
        "    return out\n")
    (pkg / "core" / "decide_names.py").write_text(
        "def fold_admit_params(p):\n"
        "    if 'seed_admit' in p and 'char_decide' in p: raise ValueError('同时写了')\n"
        "    return {('char_decide' if k == 'seed_admit' else k): v for k, v in p.items()}\n")
    (pkg / "core" / "pipeline.py").write_text(
        "def rehome_params(x):\n"
        "    if 'seed_admit' in x and 'char_decide' in x: raise ValueError('同时写了')\n"
        "    return {k: dict(v) for k, v in x.items()}\n")
    (pkg / "core" / "step.py").write_text(
        "from pydantic import BaseModel\n"
        "class P(BaseModel):\n    a: int = 1\n    b: int = 1\n"
        "class S:\n    class spec:\n        params = P\n"
        "STEPS = {'char_decide': S}\n")
    G._PROBE_CACHE.clear()
    out = G.run_probe(td, [["基础配置", {"seed_admit": {"a": 2}}], ["册 yaml", {"char_decide": {"b": 3}}]], {})
    assert out["errors"] == {} and out["n"] == 1, out
    G._PROBE_CACHE.clear()
    out = G.run_probe(td, [["册 yaml", {"seed_admit": {"a": 2}, "char_decide": {"b": 3}}]], {})
    assert "(合层)" in out["errors"], out


def test_config_paths_lists_central_config_and_models(db):
    """探针报「找不到」的文件若配置里没写、是 cv 代码缺省引用（pair_clf.json），中心库有就算已核到（QTW 063，2026-12-17）。"""
    c = db.cursor()
    c.execute("INSERT INTO files VALUES (?,?,?)", (WS, "config/groups/pair_clf.json", "{}"))
    c.execute("INSERT INTO files VALUES (?,?,?)", (WS, "feedback/x.json", "{}"))
    v = G.CentralView(c, WS)
    got = v.config_paths(WS)
    assert "config/groups/pair_clf.json" in got and "config/book_defaults.yaml" in got and "feedback/x.json" not in got


def _tree_with(blob):
    return types.SimpleNamespace(blob=lambda path: blob)


def test_has_rev_anchor_by_content_not_sha():
    """rc 分支摘来的补锚提交 sha 不同：按内容（函数标志）认；真没有的旧版（v0.12.15、#30776 那版 v0.12.11）仍判不含。"""
    has = G.has_rev_anchor
    assert has(_tree_with(b"def _stamp_web_rev(e):\n"), "7c1dab96703301fc17fa392d3b525c41e93cf1be", "7c1dab9")[0] is True   # 摘来的 rc 提交
    assert has(_tree_with(b"def other():\n"), "v0.12.15", None)[0] is False                                                   # 旧版有文件、没标志
    assert has(_tree_with(b"def other():\n"), "v0.12.11", None)[0] is False
    assert has(_tree_with(b"def other():\n"), "v0.12.16", None)[0] is True                                                   # 函数改名但版本够
    assert has(_tree_with(None), "v0.12.16", None)[0] is True                                                                 # 读不到文件，版本够
    assert has(_tree_with(None), "v0.12.11", None)[0] is False                                                                # 读不到，版本低
    assert has(None, "7c1dab9", None)[0] is None                                                                              # 没文件没版本：认不出


def test_rev_anchor_check_gate(monkeypatch):
    view = types.SimpleNamespace(ws="988mhdsvsz")
    cnt = {"n": 7}
    monkeypatch.setattr(G, "central_no_rev_n", lambda ws, vol: cnt["n"])

    def run(blob, ref, vy=None, **kw):
        res = G.GateResult()
        spec = {"kind": "rerun", "book": "03", "steps": {"from": "border_detect", "to": None}, **kw}
        G.rev_anchor_check(_tree_with(blob), "c" * 40, ref, "03", spec, res, view, {"source_rev": 1} if vy is None else vy)
        return res
    assert any("补锚修复" in p and "7 条" in p for p in run(b"x", "v0.12.15").problems)      # 旧版：拦
    assert not run(b"def _stamp_web_rev", "rc-sha").problems                                  # 摘来的 rc：过
    assert not run(b"x", "v0.12.15", vy={}).problems                                          # 册没写 source_rev
    assert not run(b"x", "v0.12.15", steps={"from": "border_detect", "to": "column_end"}).problems
    cnt["n"] = 0
    assert not run(b"x", "v0.12.15").problems
    cnt["n"] = None
    r = run(b"x", "v0.12.15")
    assert not r.problems and any("没核" in w for w in r.warnings)
    cnt["n"] = 7
    _waive.grant(monkeypatch, "rev_anchor_waive")
    r = run(b"x", "v0.12.15")
    assert not r.problems and any("已豁免" in w for w in r.warnings)


def test_seg_fix_by_content_marker(cv_repo, db, monkeypatch):
    """rc 摘来的切分修复 sha 不同：目标 cv 里有标志就算带；没有标志又不含 sha 才拒。"""
    monkeypatch.setattr(G, "SEG_FIXES", [(cv_repo.b, "摘来的修复", "wenyuange")])
    monkeypatch.setattr(G, "SEG_MARKERS", {cv_repo.b: ("config/dicts/variants.tsv", b"c\td")})   # 提交 B 的文件里有这行
    monkeypatch.setattr(G, "_is_ancestor", lambda *a, **k: False)                                 # 当成「sha 不是祖先」（rc 摘来的）
    r = G.check(_spec("05", cv_repo.b), conn=db, probe=False)
    assert not any("切分修复" in p for p in r.problems)
    r = G.check(_spec("05", cv_repo.a), conn=db, probe=False)                                    # 提交 A 没有标志、也没有 sha
    assert any("不含 wenyuange 组已知的切分修复" in p for p in r.problems)


def test_base_check_bug_gate():
    """cv 带 base_check 却没带切片修复、从 border_detect_gate 之后起跑：交单就拦（12-23 #31403／#31414）；已带修复、没有 base_check、从 border_detect 起都过。"""
    def run(blob, frm="glyph_match"):
        res = G.GateResult()
        G.base_check_bug_check(_tree_with(blob), "v0.12.19", {"steps": {"from": frm, "to": None}}, "01", res)
        return res
    assert any("底包预检" in p and "border_detect" in p for p in run(b"def stale_upstream(): ...").problems)
    assert not run(b"order_all = list(pl.steps)").problems          # 28bf789d 之后
    assert not run(b"def slice_steps(): ...").problems              # 57084d51 之后
    assert not run(None).problems                                   # 这个 cv 没有 base_check
    assert not run(b"def stale_upstream(): ...", frm="border_detect").problems
    assert not run(b"def stale_upstream(): ...", frm=None).problems


def _bench_gate(monkeypatch, tmp_path, probe_out, params):
    """bench_params_check：把本机 cv 仓、工作树、探针子进程都换成假的，只看对探针结果的判断。"""
    import json as _j
    import subprocess as _sp
    from guji_manager.jobs import submit_gate as SG
    monkeypatch.setattr(SG, "local_cv_repo", lambda: tmp_path)
    monkeypatch.setattr(SG, "ensure_commit", lambda *a, **k: True)
    monkeypatch.setattr(SG, "worktree", lambda repo, commit: tmp_path)

    class R:
        returncode = 0
        stderr = ""
        stdout = "@@BENCH@@" + _j.dumps(probe_out, ensure_ascii=False)
    monkeypatch.setattr(_sp, "run", lambda *a, **k: R())
    return SG.bench_params_check({"kind": "bench", "cv": "a" * 40, "bench": {"id": "x", "params": params}})


def test_bench_params_refuse_and_bad_key(monkeypatch, tmp_path):
    r = _bench_gate(monkeypatch, tmp_path, {"specs": [{"id": "read-final", "mode": "refuse", "why": "w"}]}, {"glyph_analyzer": {}})
    assert r.problems and "不吃 --params" in r.problems[0]
    r = _bench_gate(monkeypatch, tmp_path, {"specs": [{"id": "read-3b-near", "mode": "keys", "keys": ["near_knn_pick"], "why": "w"}]},
                    {"glyph_near": {}})
    assert r.problems and "near_knn_pick" in r.problems[0] and "glyph_near" in r.problems[0]
    r = _bench_gate(monkeypatch, tmp_path, {"specs": [{"id": "read-3b-near", "mode": "keys", "keys": ["near_knn_pick"], "why": "w"}]},
                    {"near_knn_pick": "vote"})
    assert not r.problems and not r.warnings


def test_bench_params_unknown_only_warns(monkeypatch, tmp_path):
    r = _bench_gate(monkeypatch, tmp_path, {"specs": [{"id": "cut-2d", "mode": "unknown"}]}, {"column_band": {}})
    assert not r.problems and r.warnings and "未核" in r.warnings[0]
    r = _bench_gate(monkeypatch, tmp_path, {"fatal": "ImportError: x"}, {"a": 1})
    assert not r.problems and "未核" in r.warnings[0]


def test_reuse_warn_only_when_force_false():
    from guji_manager.jobs import cli
    assert cli._reuse_warn({"force": False})
    assert cli._reuse_warn({"force": True, "no_reuse": False})
    assert cli._reuse_warn({"force": True, "no_reuse": True}) is None
    assert cli._reuse_warn({}) is None


def _to_git_mode(db, with_manifest_registered=True):
    """把 WS 改成 git 模式：D1 的 files 行迁走（清单不在 files 表），只剩 source_files 的 sha 登记；册 07 钉 corpus 1（无钉子账）。"""
    db.execute("CREATE TABLE IF NOT EXISTS db_meta (key TEXT, value TEXT)")
    db.execute("INSERT INTO db_meta VALUES (?, '1')", (f"git_ws:{WS}",))
    db.execute("INSERT INTO books VALUES (?,?,?)", (WS, "07", "id: '07'\ncorpus: 1\n"))
    db.execute("DELETE FROM files WHERE ws = ? AND src_path LIKE 'config/corpus-pack/%'", (WS,))
    if with_manifest_registered:
        db.execute("INSERT INTO source_files VALUES (?,?,?)", (WS, "config/corpus-pack/v1/manifest.json", "s"))


def test_git_mode_no_repo_warns_not_misblocks(cv_repo, db, monkeypatch):
    """git 模式、本机没有书仓、单子也没 ws_repo：钉子账在书仓里读不到，只提示没核，不退回「总号＝书库版本」的旧做法（晋书 12、宋书 15，01-01）。"""
    monkeypatch.delenv("GUJI_WORKSPACE", raising=False)
    _to_git_mode(db)
    r = G.check(_spec("07", cv_repo.b), conn=db, probe=False)
    assert r.problems == [], r.problems
    assert any("git 模式" in w and "钉子账读不到" in w for w in r.warnings)


def test_git_mode_reads_local_repo(cv_repo, db, monkeypatch, tmp_path):
    """本机有书仓检出：清单与语料文件按书仓现行内容核，书仓里改了的文件照样拦。"""
    repo = tmp_path / "ws-repo"
    (repo / "config" / "corpus-pack" / "v1").mkdir(parents=True)
    (repo / "corpus").mkdir()
    (repo / "workspace.yaml").write_text(f"id: {WS}\nstorage: git\n")
    (repo / "corpus" / "hhs.txt").write_bytes(b"t")
    (repo / "config" / "corpus-pack" / "v1" / "manifest.json").write_text(
        json.dumps({"items": [{"root": "ws", "path": "corpus/hhs.txt", "sha256": _sha(b"t")}]}))
    monkeypatch.setenv("GUJI_WORKSPACE", str(repo))
    _to_git_mode(db)
    r = G.check(_spec("07", cv_repo.b), conn=db, probe=False)
    assert not any("读不到" in p or "已改" in p for p in r.problems), r.problems
    (repo / "corpus" / "hhs.txt").write_bytes(b"changed")
    r = G.check(_spec("07", cv_repo.b), conn=db, probe=False)
    assert any("corpus/hhs.txt 已改" in p for p in r.problems)


def test_git_mode_local_repo_missing_manifest_blocks_despite_registration(cv_repo, db, monkeypatch, tmp_path):
    """有书仓检出时：书仓里没有的清单直接拦，source_files 里的旧登记不算数。"""
    repo = tmp_path / "ws-repo"
    (repo / "corpus").mkdir(parents=True)
    (repo / "workspace.yaml").write_text(f"id: {WS}\nstorage: git\n")
    monkeypatch.setenv("GUJI_WORKSPACE", str(repo))
    _to_git_mode(db)                                   # source_files 里登记着 v1 清单，书仓里没有
    r = G.check(_spec("07", cv_repo.b), conn=db, probe=False)
    assert any("读不到 config/corpus-pack/v1/manifest.json" in p for p in r.problems), r.problems


def _ws_remote(tmp_path, with_manifest=True):
    """本地 git 仓当书仓远端（ws_repo 写路径）：带钉子账 n=2→book=1 与书库清单 v1。"""
    src = tmp_path / "ws-remote"
    (src / "config" / "corpus-pack" / "v1").mkdir(parents=True)
    (src / "config" / "corpus-pack" / "pins").mkdir()
    (src / "corpus").mkdir()
    (src / "corpus" / "hhs.txt").write_bytes(b"t")
    (src / "config" / "corpus-pack" / "pins" / "07.json").write_text(json.dumps({"rows": [{"n": 1, "global": 41, "book": 1, "vol": None}]}))
    if with_manifest:
        (src / "config" / "corpus-pack" / "v1" / "manifest.json").write_text(
            json.dumps({"items": [{"root": "ws", "path": "corpus/hhs.txt", "sha256": _sha(b"t")}]}))
    _git(src, "init", "-q")
    _git(src, "add", "-A")
    _git(src, "commit", "-qm", "x")
    return src


def test_git_mode_fetches_ws_repo_when_no_local_checkout(cv_repo, db, monkeypatch, tmp_path):
    """没有本机书仓：按单子 ws_repo 浅取 config／books 来核（语料文件按需取单个 blob）；取得到就真核，书仓里缺清单仍拦。"""
    monkeypatch.delenv("GUJI_WORKSPACE", raising=False)
    _to_git_mode(db)
    r = G.check(_spec("07", cv_repo.b, ws_repo=str(_ws_remote(tmp_path))), conn=db, probe=False)
    assert r.problems == [] and any("语料 corpus 1" in c for c in r.checked), (r.problems, r.checked)
    r = G.check(_spec("07", cv_repo.b, ws_repo=str(_ws_remote(tmp_path / "b", with_manifest=False))), conn=db, probe=False)
    assert any("读不到 config/corpus-pack/v1/manifest.json" in p for p in r.problems), r.problems


def test_git_mode_no_repo_blocks_on_executor_prep_only(cv_repo, db, monkeypatch):
    """取不到书仓：交单端只警告；执行机准备段（only_pins）拦下，不跑后面各步。"""
    monkeypatch.delenv("GUJI_WORKSPACE", raising=False)
    _to_git_mode(db)
    r = G.check(_spec("07", cv_repo.b), conn=db, probe=False)
    assert r.problems == []
    r = G.check(_spec("07", cv_repo.b), conn=db, probe=False, only_pins=True)
    assert any("取不到书仓" in p for p in r.problems)


def test_fetch_ws_config_token_via_env_and_retry_without(tmp_path, monkeypatch):
    """令牌走 GIT_CONFIG_* 环境变量（不进命令行、不覆盖环境里已有的条目）；带令牌克隆失败再去掉令牌试一次。"""
    calls = []
    for k in list(os.environ):
        if k.startswith("GIT_CONFIG"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "x.y")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "z")

    def fake_run(cmd, **kw):
        calls.append((list(cmd), dict(kw.get("env") or {})))
        return subprocess.CompletedProcess(cmd, 1 if "clone" in cmd and len(calls) == 1 else 0, "", "")

    monkeypatch.setattr(G.subprocess, "run", fake_run)
    monkeypatch.setenv("GH_TOKEN", "tok123")
    out = G.fetch_ws_config("guji-workspace/x", tmp_path / "d")
    assert out == tmp_path / "d"
    assert not any("tok123" in " ".join(c) or "Authorization" in " ".join(c) for c, _ in calls)      # 命令行里没有令牌
    first, second = calls[0][1], calls[1][1]
    assert first["GIT_CONFIG_COUNT"] == "2" and first["GIT_CONFIG_KEY_0"] == "x.y" and first["GIT_CONFIG_KEY_1"] == "http.extraheader"
    assert first["GIT_CONFIG_VALUE_1"].startswith("Authorization: Basic ")
    assert second.get("GIT_CONFIG_COUNT") == "1" and "GIT_CONFIG_VALUE_1" not in second            # 第二次去掉令牌


def test_retired_check_reads_page_switches_from_book_repo_in_git_mode(db, tmp_path, monkeypatch):
    """git 模式书的 corpus/page_switches.jsonl 在书仓里、D1 取不到：有书仓检出就读书仓，页开关里的退役键照核（不再只告警）。"""
    import json as _json
    from guji_manager.jobs import retired_check as RC
    repo = tmp_path / "repo"
    (repo / "corpus").mkdir(parents=True)
    (repo / "corpus" / "ps.jsonl").write_text(_json.dumps({"book": "2", "step": "cell_shrink", "pages": [1],
                                                           "set": {"manual_fit_clamp": True}}) + "\n")
    table = {"cell_shrink.manual_fit_clamp": (False, "0.12.46")}
    layers = [("册 yaml", {"page_switches": "ps.jsonl"})]
    monkeypatch.setattr(RC, "fetch_corpus_text", lambda ws, rel, client=None: None)      # D1 取不到（已迁走）
    view = G.CentralView(db.cursor(), WS, git_dir=repo, git_mode=True)
    res = G.GateResult()
    hits = RC.check(res, table=table, vol="2", ref="v0.12.47", layers=layers, ov={}, extra=[], ws=WS, gws=None,
                    fetch=G.corpus_fetch(view))
    assert len(hits) == 1 and not res.warnings
    # 没有书仓检出：退回中心库读法，取不到就只告警（老行为）
    view2 = G.CentralView(db.cursor(), WS, git_dir=None, git_mode=True)
    res2 = G.GateResult()
    assert RC.check(res2, table=table, vol="2", ref="v0.12.47", layers=layers, ov={}, extra=[], ws=WS, gws=None,
                    fetch=G.corpus_fetch(view2)) == []
    assert res2.warnings
