"""`guji bench`（bench/cli.py、resources.py）：no_gold、缺资源报 skipped、跑完落统一结果、ab 翻转、不收 update。自造数据。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

pytest.importorskip("open_guji_cv.eval.bench")
from open_guji_cv.eval import bench as B  # noqa: E402

from guji_manager.bench import cli, legacy  # noqa: E402
from guji_manager.bench import resources as R  # noqa: E402


@pytest.fixture
def fake(tmp_path, monkeypatch):
    ds = tmp_path / "ds"
    (ds / "fake" / "bk").mkdir(parents=True)
    (ds / "fake" / "bk" / "items.json").write_text(json.dumps([{"id": 1, "ok": True}, {"id": 2, "ok": True}]))

    def run(ctx):
        return ctx.work

    def score(ctx, pred):
        items = json.loads((__import__("pathlib").Path(ctx.res["gold"]) / "items.json").read_text())
        if ctx.params:
            items[0]["ok"] = False
        acc = sum(x["ok"] for x in items) / len(items)
        return B.BenchResult("t-fake", ctx.book, ctx.vols, {"acc": acc, "bad": len(items) - acc * len(items)}, "acc",
                             items=items)
    spec = B.BenchSpec(id="t-fake", title="假", steps=("s",), owner="CV0", gold={"bk": "fake/bk"}, needs=("gold",),
                       primary="acc", run=run, score=score, guards=(B.Guard("bad", "max", 0),))
    B._load()
    monkeypatch.setitem(B._REGISTRY, "t-fake", spec)
    return spec, ds, tmp_path


def _args(ds, tmp, **kw):
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="command")
    cli.add_parser(sub)
    argv = ["bench", kw.pop("action", "run"), *kw.pop("bench", ["t-fake"]), "--dataset", str(ds),
            "--cache", str(tmp / "cache"), "--out", str(tmp / "out"), *kw.pop("extra", [])]
    return p.parse_args(argv)


def test_run_writes_result(fake):
    spec, ds, tmp = fake
    a = cli._fix(_args(ds, tmp, extra=["--book", "bk"]))
    r, out = cli.run_one(spec, "bk", a)
    assert r.status == "ok" and r.metrics["acc"] == 1.0
    d = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert d["schema"] == B.SCHEMA and d["primary"] == {"name": "acc", "value": 1.0} and d["env"]["book"] == "bk"
    assert (out / "items.jsonl").exists() and (out / "report.md").exists()
    r2, _ = cli.run_one(spec, "bk", a, against=out)
    assert r2.against["worse"] == 0 and r2.against["better"] == 0


def test_no_gold_and_missing(fake, monkeypatch):
    spec, ds, tmp = fake
    a = cli._fix(_args(ds, tmp, extra=["--book", "zz"]))
    r, _ = cli.run_one(spec, "zz", a)
    assert r.status == "no_gold"
    monkeypatch.setattr(R, "check_env", lambda needs: [R.Missing("torch", "没装 torch")])
    r, _ = cli.run_one(spec, "bk", a)
    assert r.status == "skipped" and "torch" in r.reason


def test_ab_flags_worse(fake):
    spec, ds, tmp = fake
    a = cli._fix(_args(ds, tmp, action="ab", extra=["--book", "bk", "--params", '{"x": 1}']))
    with pytest.raises(SystemExit) as e:
        cli.cmd_ab(a)
    assert e.value.code == 1
    runs = sorted((tmp / "out" / "t-fake" / "bk").glob("*-B"))
    d = json.loads((runs[-1] / "result.json").read_text(encoding="utf-8"))
    assert d["against"]["worse"] == 1 and d["status"] == "regressed"


def test_run_refuses_update(fake):
    _, ds, tmp = fake
    a = cli._fix(_args(ds, tmp, extra=["--book", "bk", "--arg", "update=1"]))
    with pytest.raises(SystemExit) as e:
        cli.cmd_run(a)
    assert "不写正式数据" in str(e.value.code)


def test_legacy_detection(fake):
    assert not legacy.is_legacy("t-fake")
    assert not legacy.is_legacy("no-such-thing")


def test_registered_as_public_command():
    from guji_manager import commands, steps
    assert "bench" in commands.COMMANDS and "bench" in steps.PUBLIC and "bench" not in steps.STEP_OF   # sheldon 12-03 17:35


def test_publish_to_sqlite(fake, monkeypatch):
    spec, ds, tmp = fake
    monkeypatch.setenv("GUJI_DATA_SQLITE", str(tmp / "c.db"))
    from guji_manager.bench import publish as P
    from guji_manager.datastore import d1conn
    a = cli._fix(_args(ds, tmp, extra=["--book", "bk"]))
    r, out = cli.run_one(spec, "bk", a)
    _set_cv(out, "0.10.8")
    conn = d1conn.connect()
    rid = P.publish(out, conn=conn, baseline=True, note="基线")
    assert P.publish(out, conn=conn) == rid                  # 同一次再发不重写
    h = P.history("t-fake", "bk", conn=conn)
    assert len(h) == 1 and h[0]["baseline"] == 1 and h[0]["primary_value"] == 1.0 and h[0]["status"] == "ok"


def test_guard_fails_on_unverified(fake, monkeypatch):
    spec, ds, tmp = fake
    import dataclasses
    s2 = dataclasses.replace(spec, guards=(B.Guard("not_there", "max", 0),))
    monkeypatch.setattr(B, "all_specs", lambda: [s2])
    a = cli._fix(_args(ds, tmp, action="guard", bench=[]))
    with pytest.raises(SystemExit) as e:
        cli.cmd_guard(a)
    assert e.value.code == 1


def _set_cv(out, cv, cv_git=None):
    f = out / "result.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["env"]["cv"] = cv
    if cv_git:
        d["env"]["cv_git"] = cv_git
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def test_baseline_kept_per_version_and_formal_only(fake, monkeypatch):
    """基线按 cv 版本留、不互相顶掉；只收正式版 cv（CV0 11-30 第三节）。"""
    spec, ds, tmp = fake
    monkeypatch.setenv("GUJI_DATA_SQLITE", str(tmp / "c2.db"))
    from guji_manager.bench import baseline as BL
    from guji_manager.bench import publish as P
    from guji_manager.datastore import d1conn
    a = cli._fix(_args(ds, tmp, extra=["--book", "bk"]))
    conn = d1conn.connect()
    _, o1 = cli.run_one(spec, "bk", a, tag="x")
    _, o2 = cli.run_one(spec, "bk", a, tag="y")
    _, o3 = cli.run_one(spec, "bk", a, tag="z")
    _set_cv(o1, "0.10.7")
    _set_cv(o2, "0.10.8")
    _set_cv(o3, "0.10.9.dev3+gabc")
    P.publish(o1, conn=conn, baseline=True)
    P.publish(o2, conn=conn, baseline=True)
    with pytest.raises(ValueError, match="正式版"):
        P.publish(o3, conn=conn, baseline=True)
    h = {x["run_id"].rsplit("-", 2)[1]: x["baseline"] for x in P.history("t-fake", "bk", conn=conn)}
    assert h == {"x": 1, "y": 1}
    assert BL.find("t-fake", "bk", "0.10.9.dev3+gabc", conn=conn)["cv"] == "0.10.8"
    assert BL.find("t-fake", "bk", "0.10.8.dev1+gabc", conn=conn)["cv"] == "0.10.7"
    assert BL.find("t-fake", "bk", "v0.10.8", conn=conn)["cv"] == "0.10.7"
    assert BL.find("t-fake", "bk", None, conn=conn)["cv"] == "0.10.8"
    assert BL.find("t-fake", "bk", "0.10.7", conn=conn) is None      # 比 0.10.7 低的没有、正式版有 → 不退过渡
    P.void([BL.find("t-fake", "bk", None, conn=conn)["run_id"]], "测", conn=conn)
    assert BL.find("t-fake", "bk", "0.10.9", conn=conn)["cv"] == "0.10.7"


def test_pick_transition_and_versions():
    from guji_manager.bench import baseline as BL
    rows = [{"run_id": "a", "cv": "dev+g1", "ran_at": "2026-11-29"}, {"run_id": "b", "cv": "0.9.17.dev1+g2", "ran_at": "2026-11-30"}]
    got = BL.pick(rows, "0.10.9.dev2+g3")
    assert got["run_id"] == "b" and got["kind"] == "transition"
    assert BL.pick([], "0.10.9") is None
    assert BL.ver_key("0.10.10") > BL.ver_key("0.10.9")              # 按数比，不按字符串
    assert BL.is_formal("0.10.9") and not BL.is_formal("0.10.9+dirty") and not BL.is_formal("v0.10.9")


def test_gold_changed_by_shard(tmp_path):
    """金标按分片的 tree 比：别的分片提交不算变；旧行没 gold_tree 按其 dataset 提交现算。"""
    import subprocess as sp
    from guji_manager.bench import baseline as BL
    ds = tmp_path / "ds"
    (ds / "g" / "bk").mkdir(parents=True)
    (ds / "other").mkdir()
    (ds / "g" / "bk" / "a.json").write_text("1")
    (ds / "other" / "x").write_text("1")

    def git(*a):
        return sp.run(["git", *a], cwd=ds, capture_output=True, text=True, check=True).stdout.strip()
    git("init", "-q")
    git("-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "1")
    c1 = git("rev-parse", "HEAD")
    t1 = BL.gold_tree(ds, ["g/bk/"])
    (ds / "other" / "x").write_text("2")
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "2")
    t2 = BL.gold_tree(ds, ["g/bk"])
    assert t1 == t2 and set(t1) == {"g/bk"}
    assert BL.gold_changed({"gold_tree": t2}, {"gold_tree": t1}) is False
    assert BL.gold_changed({"gold_tree": t2}, {"dataset": c1}, ds) is False
    (ds / "g" / "bk" / "a.json").write_text("2")
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "3")
    t3 = BL.gold_tree(ds, ["g/bk"])
    assert BL.gold_changed({"gold_tree": t3}, {"gold_tree": t1}) is True
    assert BL.gold_changed({"gold_tree": t3}, {"dataset": c1}, ds) is True
    assert BL.gold_changed({}, {"dataset": "x"}) is None


def test_classify_five_kinds():
    from guji_manager.bench import baseline as BL
    assert BL.classify({"status": "ok"}, {"gold_changed": True})[0] == BL.NOGOLD
    assert BL.classify({"status": "regressed"}, {"gold_changed": False})[0] == BL.REGRESSED
    assert BL.classify({"status": "failed", "reason": "FileNotFoundError: x"})[0] == BL.CRASHED
    assert BL.classify({"status": "failed", "reason": "缺样本率 30% > 5%"})[0] == BL.UNTRUSTED
    assert BL.classify({"status": "no_gold"})[0] == BL.NOGOLD
    assert BL.classify(None)[0] == BL.CRASHED


def test_guard_skip_list():
    assert cli.guard_skip("seal-box", "99k3i35yww")
    assert cli.guard_skip("cut-2e-denoise", "99k3i35yww")
    assert cli.guard_skip("context-guard", "1")   # A/B 工具不进护栏整轮（12-20）
    assert cli.guard_skip("read-final", "siku-zongmu")
    assert cli.guard_skip("seal-box", "siku-zongmu") is None
    assert cli.guard_skip("read-final", "96mid1ogzk") is None


def test_promote_rc_result(fake, monkeypatch):
    spec, ds, tmp = fake
    monkeypatch.setenv("GUJI_DATA_SQLITE", str(tmp / "c3.db"))
    from guji_manager.bench import baseline as BL
    from guji_manager.bench import publish as P
    from guji_manager.datastore import d1conn
    conn = d1conn.connect()
    a = cli._fix(_args(ds, tmp, extra=["--book", "bk"]))
    _, o = cli.run_one(spec, "bk", a)
    _set_cv(o, "0.10.10.dev5+gabc", "abc123")
    P.publish(o, conn=conn)                                      # rc 护栏带 --publish 写过一行
    d = json.loads((o / "result.json").read_text(encoding="utf-8"))
    rid, how = P.promote(d, "0.10.10", job=7, conn=conn)
    assert how == "改"
    got = BL.find("t-fake", "bk", "0.10.11.dev1+g1", conn=conn)
    assert got["run_id"] == rid and got["cv"] == "0.10.10" and got["kind"] == "formal"
    d2 = {**d, "env": {**d["env"], "cv_git": "def456"}}
    rid2, how2 = P.promote(d2, "0.10.10", job=8, conn=conn)       # 没发布过：新写一行
    assert how2 == "新写" and rid2.startswith("t-fake/bk/job8-")
    with pytest.raises(ValueError):
        P.promote({**d, "status": "regressed"}, "0.10.10", job=9, conn=conn)


def test_job_baseline_needs_tag(fake):
    _, ds, tmp = fake
    a = cli._fix(_args(ds, tmp, extra=["--book", "bk", "--job", "--publish", "--baseline", "--cv", "abc123"]))
    with pytest.raises(SystemExit, match="vX.Y.Z"):
        cli.job_specs(a)
    a = cli._fix(_args(ds, tmp, extra=["--book", "bk", "--job", "--publish", "--baseline", "--cv", "v0.10.9"]))
    assert cli.job_specs(a)[0]["cv"] == "v0.10.9"


# ── 取资源层（GM2 审 #1269 后改） ──────────────────────────────────────
def test_publish_run_id_suffix_utc_and_history_filter(fake, monkeypatch):
    spec, ds, tmp = fake
    monkeypatch.setenv("GUJI_DATA_SQLITE", str(tmp / "c2.db"))
    from guji_manager.bench import publish as P
    from guji_manager.datastore import d1conn
    a = cli._fix(_args(ds, tmp, extra=["--book", "bk"]))
    _, out = cli.run_one(spec, "bk", a)
    row = P.row_of(out)
    assert row["run_id"].startswith(f"t-fake/bk/{out.name}-") and len(row["run_id"].rsplit("-", 1)[1]) == 8
    assert row["ran_at"].endswith("Z") and "T" in row["ran_at"]
    conn = d1conn.connect()
    P.publish(out, conn=conn)
    r2, out2 = cli.run_one(spec, "nobook", a)                # 没金标 → no_gold：没有结论，不发（CV0 11-29）
    assert r2.status == "no_gold"
    with pytest.raises(ValueError, match="不发布"):
        P.publish(out2, conn=conn)
    assert P.history("t-fake", "nobook", conn=conn, all_status=True) == []


def test_maybe_publish_skips_unconcluded(fake, monkeypatch, capsys):
    """--publish 遇 skipped／no_gold 不写 bench_runs，只打一行说明（CV1 误发过 skipped 行，CV0 11-29）。"""
    spec, ds, tmp = fake
    from guji_manager.bench import publish as P
    called = []
    monkeypatch.setattr(P, "publish", lambda *x, **k: called.append(1) or "rid")
    a = cli._fix(_args(ds, tmp, extra=["--book", "nobook", "--publish"]))
    r, out = cli.run_one(spec, "nobook", a)
    cli._maybe_publish(a, r, out)
    assert not called and "不写中心库" in capsys.readouterr().out


def test_lock_serializes(tmp_path):
    import threading
    import time as _t
    seen = []

    def hold(tag):
        with R.lock(tmp_path, "bk"):
            seen.append(f"{tag}+")
            _t.sleep(0.3)
            seen.append(f"{tag}-")
    ts = [threading.Thread(target=hold, args=(i,)) for i in "ab"]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert seen[0][0] == seen[1][0] and seen[2][0] == seen[3][0]   # 一个放了另一个才进


def test_book_ws_pull_failure_is_missing(tmp_path, monkeypatch):
    p = tmp_path / "books" / "bk"
    (p / ".git").mkdir(parents=True)                         # 假仓：git pull 一定失败
    with pytest.raises(R.Missing) as e:
        R.book_ws("bk", tmp_path, None, update=True)
    assert e.value.kind == "code"
    assert R.book_ws("bk", tmp_path, None, update=False) == p   # --offline 明说用缓存




def _git_repo(d):
    import subprocess as sp
    d.mkdir(parents=True)
    (d / "workspace.yaml").write_text("id: x\n", encoding="utf-8")
    for c in (["init", "-q", "-b", "main"], ["remote", "add", "origin", "https://github.com/x/y"], ["add", "."], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "i"]):
        sp.run(["git", *c], cwd=d, check=True)
    return d


def test_book_ws_uses_home_clone_like_prep(tmp_path, monkeypatch):
    """跑批准备用的 ~/<书仓名>（会话挂上的）在，就从它克隆，不去 GitHub 要凭据（#18365 第 2 次）。"""
    import guji_manager.jobs.spec as SP
    import subprocess as sp
    home = tmp_path / "home"
    home.mkdir()
    up = _git_repo(tmp_path / "upstream")                                # 本机书仓的远端用本地仓冒充（克隆后会取一次远端 main）
    sp.run(["git", "clone", "-q", str(up), str(home / "zz-book")], check=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setitem(SP.WS_REPOS, "zz", "guji-workspace/zz-book")
    monkeypatch.setattr(R, "_find_repo", lambda b: (_ for _ in ()).throw(AssertionError("不该去 GitHub 找")))
    p = R.book_ws("zz", tmp_path / "cache", None)
    assert (p / "workspace.yaml").exists() and p == tmp_path / "cache" / "books" / "zz"


def test_book_ws_clone_failure_asks_add_repo(tmp_path, monkeypatch):
    """书仓克隆不了（没凭据）报缺资源并提示 add_repo；老总仓已下线，不再有退回路径（2026-12-05）。"""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(R, "_find_repo", lambda b: "nope-repo")
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")              # https 克隆直接失败，不碰网络
    with pytest.raises(R.Missing) as e:
        R.book_ws("zz", tmp_path / "cache", None)
    assert "add_repo" in e.value.how
    assert not (tmp_path / "cache" / "books" / "zz").exists()      # 失败的克隆不留半截目录


def test_drift_blocks_code_warns_cv(monkeypatch, tmp_path):
    import guji_manager.jobs.precheck as PC
    monkeypatch.setattr(PC, "code_problems", lambda n, ws: [f"k{n} 有 drift"] if n == 3 else [])
    pv = {"v1": {"code": [3, "基础配置"], "cv_version": ["0.9.1", "基础配置"]},
          "v2": {"code": [3, "基础配置"], "cv_version": ["0.9.1", "基础配置"]}}
    bad, warn = R.drift(tmp_path, tmp_path, pv, "0.9.16")
    assert bad == ["k3 有 drift"] and warn and "0.9.16" in warn[0]
    bad, warn = R.drift(tmp_path, tmp_path, {"v1": {"code": [None, ""], "cv_version": ["0.9.16", "x"]}}, "0.9.16")
    assert bad == [] and warn == []


def test_central_rebuilds_glyph_db(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr("guji_manager._cv.central_marker", lambda ws: {"ws": "w1", "branch": "main"}, raising=False)

    class _R:
        returncode = 0
        stdout = stderr = ""
    monkeypatch.setattr(R.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or _R())
    R.central(tmp_path, tmp_path / "dh", glyph=True)
    R.central(tmp_path, tmp_path / "dh", glyph=False)
    assert "--no-rebuild" not in calls[0] and "--no-glyph" not in calls[0]
    assert "--no-rebuild" in calls[1] and "--no-glyph" in calls[1]


def test_products_fetch_via_tmp(monkeypatch, tmp_path):
    from guji_manager.datastore import packs as P

    def fetch(vol, root, label=None):
        (root / vol).mkdir(parents=True)
        (root / vol / "x.json").write_text("{}")
    monkeypatch.setattr(P, "main_label", lambda vol: "L1")
    monkeypatch.setattr(P, "fetch_products", fetch)
    root, lab = R.products(tmp_path, "bk", "v1", tmp_path)
    assert lab == "L1" and (root / "v1" / "x.json").exists()
    assert not list(root.parent.glob(".tmp-*"))

    def broken(vol, root, label=None):
        (root / vol).mkdir(parents=True)
        raise OSError("断了")
    monkeypatch.setattr(P, "fetch_products", broken)
    with pytest.raises(OSError):
        R.products(tmp_path, "bk", "v2", tmp_path)
    assert not (root / "v2").exists() and not list(root.parent.glob(".tmp-*"))


def test_versions_use_cv_own_describe(monkeypatch):
    """cv 版本走 cv 自己的 describe，不读 importlib.metadata（可编辑安装下是旧号，CV0 11-28）。"""
    import importlib.metadata as md
    from guji_manager import _cv
    monkeypatch.setattr(md, "version", lambda d: "0.0.0-stale")
    monkeypatch.setattr(_cv.core_cv_version, "describe", lambda repo=None: ("9.9.9", "c" * 40))
    v = cli._versions()
    assert v["cv"] == "9.9.9" and v["manager"] != "0.0.0-stale"


def test_dataset_auto_sparse_clone(tmp_path, monkeypatch):
    """没有测试集仓又给了缓存：自动稀疏克隆，只检出要的分片与 guards/、testsets/；钉了提交就检出那一版。"""
    import subprocess as sp
    src = tmp_path / "src"
    for rel in ("a/bk/x.json", "b/y.json", "guards/g.yaml", "testsets/bk/pages.yaml"):
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_text("1")
    g = ["git", "-c", "user.email=t@t", "-c", "user.name=t", "-C", str(src)]
    sp.run(["git", "init", "-q", str(src)], check=True)
    sp.run([*g, "add", "-A"], check=True)
    sp.run([*g, "commit", "-qm", "1"], check=True)
    c1 = sp.run([*g, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    (src / "a" / "bk" / "x.json").write_text("2")
    sp.run([*g, "commit", "-qam", "2"], check=True)
    sp.run([*g, "config", "uploadpack.allowFilter", "true"], check=True)
    sp.run([*g, "config", "uploadpack.allowAnySHA1InWant", "true"], check=True)
    monkeypatch.setattr(R, "DATASET_REPO", f"file://{src}")
    monkeypatch.setenv("GUJI_DATASET_DIR", str(tmp_path / "nope"))
    d = R.dataset_root(None, cache=tmp_path / "cache", rels=["a/bk"])
    assert (d / "a" / "bk" / "x.json").read_text() == "2" and (d / "guards" / "g.yaml").exists()
    assert (d / "testsets" / "bk" / "pages.yaml").exists()      # 共用测试页集总要检出（cv #2316）
    assert not (d / "b").exists()
    d = R.dataset_root(None, cache=tmp_path / "cache", rels=["b"], ref=c1)
    assert (d / "a" / "bk" / "x.json").read_text() == "1" and (d / "b" / "y.json").exists()
    with pytest.raises(R.Missing):
        R.dataset_root(None, rels=["a/bk"])                    # 不给缓存：照旧报缺


def test_bench5b_missing(monkeypatch, tmp_path):
    from guji_manager.eval import bench_bundle as BB
    monkeypatch.setattr(BB, "ensure_bench", lambda *a, **k: (False, "冻结包不在 /x"))
    with pytest.raises(R.Missing) as e:
        R.bench5b()
    assert e.value.kind == "bench5b" and "冻结包不在" in str(e.value)


def test_guard_convention_gold_books_from_dataset(fake, monkeypatch):
    """约定式分片：guard 看测试集仓里有哪些书目录；有金标却 skipped 按不过算。"""
    spec, ds, tmp = fake
    import dataclasses
    (ds / "conv" / "bk1").mkdir(parents=True)
    s2 = dataclasses.replace(spec, id="t-conv", gold="conv", needs=("gold", "torch"))
    monkeypatch.setattr(B, "all_specs", lambda: [s2])
    monkeypatch.setattr(R, "check_env", lambda needs: [R.Missing("torch", "没装 torch")])
    assert cli._gold_books(s2, cli._fix(_args(ds, tmp, action="guard", bench=[]))) == ["bk1"]
    a = cli._fix(_args(ds, tmp, action="guard", bench=[]))
    with pytest.raises(SystemExit) as e:
        cli.cmd_guard(a)
    assert e.value.code == 1


def test_corpus_resource(monkeypatch, tmp_path):
    from guji_manager import _cv
    from guji_manager.ops import corpus_pack as CP
    (tmp_path / "corpus").mkdir()
    (tmp_path / "corpus" / "bk.txt").write_text("書")
    (tmp_path / "ext.txt").write_text("通")
    man = {"items": [{"group": "reference", "root": "ws", "path": "corpus/bk.txt", "sha256": "a"},
                     {"group": "reference", "root": "repo", "path": "ext.txt", "sha256": "b"},
                     {"group": "freq", "root": "ws", "path": "corpus/bk.txt", "sha256": "a"}]}
    monkeypatch.setattr(CP, "fetch_blobs", lambda ws, n, v: {"not_in_r2": [], "differ_not_overwritten": []})
    monkeypatch.setattr(_cv, "core_corpus_pin_load_manifest", lambda ws, n, v: man, raising=False)
    monkeypatch.setattr(_cv, "_base", lambda root, path, ws: tmp_path, raising=False)
    monkeypatch.setattr(_cv, "_not_corpus", lambda root, path: False, raising=False)
    res, env = R.corpus(tmp_path, tmp_path, ["01"], {"01": {"corpus": [7, "基础配置"]}})
    assert res["pin"] == [7] and res["book_corpus"] == [str(tmp_path / "corpus/bk.txt")]
    assert res["general_corpus"] == [str(tmp_path / "ext.txt")] and env["01"]["pin"] == 7 and env["01"]["items"] == 3
    with pytest.raises(R.Missing, match="没钉 corpus"):
        R.corpus(tmp_path, tmp_path, ["02"], {"02": {"corpus": [None, ""]}})
    monkeypatch.setattr(CP, "fetch_blobs", lambda ws, n, v: {"not_in_r2": ["x.txt"], "differ_not_overwritten": []})
    with pytest.raises(R.Missing, match="R2 缺 1"):
        R.corpus(tmp_path, tmp_path, ["01"], {"01": {"corpus": [7, "册 yaml"]}})


def test_corpus_pinned_version_not_workspace(monkeypatch, tmp_path):
    """册钉 v82、工作区已是更新版（sha 不符）：用清单 sha 对应的 R2 blob（评测私有目录），不读也不改工作区文件；repo 根文件不符仍报缺。"""
    import hashlib
    from guji_manager import _cv
    from guji_manager.ops import corpus_pack as CP
    ws, dh = tmp_path / "ws", tmp_path / "dh"
    (ws / "corpus").mkdir(parents=True)
    (ws / "corpus" / "bk.txt").write_text("新版")
    old = "舊版".encode()
    sha = hashlib.sha256(old).hexdigest()
    cache = _cv.BlobCache(tmp_path / "blobs")
    cache.put(sha, old)
    monkeypatch.setattr(_cv, "BlobCache", lambda *a, **k: cache)
    monkeypatch.setattr(_cv, "WorkerSource", lambda *a, **k: object(), raising=False)
    man = {"items": [{"group": "reference", "root": "ws", "path": "corpus/bk.txt", "sha256": sha, "store": "r2"}]}
    monkeypatch.setattr(CP, "fetch_blobs", lambda ws_, n, v: {"not_in_r2": [], "differ_not_overwritten": ["corpus/bk.txt"]})
    monkeypatch.setattr(_cv, "core_corpus_pin_load_manifest", lambda ws_, n, v: man, raising=False)
    monkeypatch.setattr(_cv, "_base", lambda root, path, w: ws, raising=False)
    monkeypatch.setattr(_cv, "_not_corpus", lambda root, path: False, raising=False)
    res, _ = R.corpus(ws, dh, ["004"], {"004": {"corpus": [82, "册 yaml"]}})
    (p,) = res["book_corpus"]
    assert p != str(ws / "corpus/bk.txt") and Path(p).name == "bk.txt" and Path(p).read_bytes() == old
    assert (ws / "corpus" / "bk.txt").read_text() == "新版"           # 工作区文件不动
    man["items"][0]["root"] = "repo"                                  # 引擎仓文件不符：照旧报
    with pytest.raises(R.Missing, match="本机内容与清单不符 1"):
        R.corpus(ws, dh, ["004"], {"004": {"corpus": [82, "册 yaml"]}})


def test_guard_picks_dataset_guards_and_cost_per_book(fake, monkeypatch):
    """没在框架里登记护栏、只在 dataset guards/ 有的 bench 也进发版护栏；cost 按书写时只跳 heavy 的那本（CV3 提议，11-28）。"""
    spec, ds, tmp = fake
    import dataclasses
    (ds / "fake" / "bk2").mkdir(parents=True)
    (ds / "guards").mkdir(exist_ok=True)                   # 完整检出的测试集仓有 guards/
    s2 = dataclasses.replace(spec, guards=(), gold={"bk": "fake/bk", "bk2": "fake/bk2"})
    object.__setattr__(s2, "cost", {"bk2": "heavy", "default": "light"})
    monkeypatch.setattr(type(s2), "cost_of", lambda self, b=None: self.cost.get(b, "light"), raising=False)
    monkeypatch.setattr(B, "all_specs", lambda: [s2])
    monkeypatch.setattr(B, "dataset_guards", lambda bid, book, d: [{"metric": "bad"}] if book in ("bk", "bk2") else [],
                        raising=False)
    ran = []
    monkeypatch.setattr(cli, "run_one", lambda sp, book, a, **k: _ran(ran, sp, book, a))
    a = cli._fix(_args(ds, tmp, action="guard", bench=[]))
    with pytest.raises(SystemExit):
        cli.cmd_guard(a)
    assert ran == ["bk"]                                     # bk2 是 heavy，不带 --heavy 跳过
    monkeypatch.setattr(B, "dataset_guards", lambda bid, book, d: [], raising=False)
    ran.clear()
    with pytest.raises(SystemExit):
        cli.cmd_guard(a)
    assert ran == []                                         # 哪里都没护栏：不跑


def _ran(ran, sp, book, a):
    ran.append(book)
    r = B.BenchResult(sp.id, book, [], {"bad": 0}, "bad")
    return r, None


def test_void_keeps_row_hides_from_history(fake, monkeypatch):
    spec, ds, tmp = fake
    monkeypatch.setenv("GUJI_DATA_SQLITE", str(tmp / "cv.db"))
    monkeypatch.setenv("GUJI_ACTOR", "CV0")
    from guji_manager.bench import publish as P
    from guji_manager.datastore import d1conn
    a = cli._fix(_args(ds, tmp, extra=["--book", "bk"]))
    _, out = cli.run_one(spec, "bk", a)
    _set_cv(out, "0.10.8")
    conn = d1conn.connect()
    rid = P.publish(out, conn=conn, baseline=True)
    assert P.void([rid, "nope"], "带人裁跑了", conn=conn) == 1
    assert P.history("t-fake", "bk", conn=conn) == []
    h = P.history("t-fake", "bk", conn=conn, all_status=True)
    assert h[0]["status"] == "void" and h[0]["baseline"] == 0
    with pytest.raises(ValueError):
        P.void([rid], "", conn=conn)


def test_book_ws_update_goes_through_home_clone(tmp_path, monkeypatch):
    """缓存书仓更新也走 ~/<书仓名>：fetch 它的 origin，再从它快进（不直接找 GitHub 要凭据）。"""
    import subprocess as sp
    import guji_manager.jobs.spec as SP
    up = _git_repo(tmp_path / "upstream")
    home = tmp_path / "home"
    home.mkdir()
    sp.run(["git", "clone", "-q", str(up), str(home / "zz-book")], check=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setitem(SP.WS_REPOS, "zz", "guji-workspace/zz-book")
    p = R.book_ws("zz", tmp_path / "cache", None)
    sp.run(["git", "remote", "set-url", "origin", "https://invalid.example/none"], cwd=p, check=True)
    (up / "new.txt").write_text("1", encoding="utf-8")
    sp.run(["git", "add", "."], cwd=up, check=True)
    sp.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "n"], cwd=up, check=True)
    assert R.book_ws("zz", tmp_path / "cache", None) == p
    assert (p / "new.txt").exists()


def test_gold_extra_goes_into_dataset_rels(fake, monkeypatch):
    """bench 登记的 `gold_extra`（兄弟分片）随金标一起交给测试集仓取（干净会话里稀疏克隆要一并检出）；旧 cv 没这个字段照旧。"""
    spec, ds, tmp = fake
    seen = {}
    real = R.dataset_root

    def spy(opt=None, *, cache=None, rels=None, ref=None):
        seen["rels"] = list(rels or [])
        return real(opt, cache=cache, rels=rels, ref=ref)
    monkeypatch.setattr(R, "dataset_root", spy)
    a = cli._fix(_args(ds, tmp, extra=["--book", "bk"]))
    if "gold_extra" in B.BenchSpec.__dataclass_fields__:
        import dataclasses
        spec2 = dataclasses.replace(spec, gold_extra=("char-segmentation/band-ink",))
        monkeypatch.setitem(B._REGISTRY, "t-fake", spec2)
        cli.run_one(spec2, "bk", a)
        assert seen["rels"] == ["fake/bk", "char-segmentation/band-ink"]
    cli.run_one(spec, "bk", a)
    assert seen["rels"] == ["fake/bk"]


def test_models_fetch(monkeypatch):
    class _R:
        returncode = 0
        stderr = ""
        stdout = 'x\n{"kind": "model", "registry": 106, "missing": 30, "placed": 30, "not_in_r2": []}'
    calls = []
    monkeypatch.setattr(R.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or _R())
    assert R.models() == {"registry": 106, "missing": 30, "placed": 30}
    assert calls[0][1:] == ["model", "fetch", "--json"]
    _R.stdout = '{"registry": 1, "missing": 1, "placed": 0, "not_in_r2": ["models/x.pt"]}'
    with pytest.raises(R.Missing):
        R.models()
    _R.returncode, _R.stderr = 1, "boom"
    with pytest.raises(R.Missing):
        R.models()


def test_canon_vols(tmp_path):
    (tmp_path / "books").mkdir()
    for v in ("1", "2", "053"):
        (tmp_path / "books" / f"{v}.yaml").write_text("{}")
    plan, ren = R.canon_vols(tmp_path, {"01": [5, 6], "053": None, "9": [1]})
    assert plan == {"1": [5, 6], "053": None, "9": [1]} and ren == {"01": "1"}


def test_canon_vols_by_alias(tmp_path):
    """殿本金标写 vol01，中心库 11-27 起改名 01、册 yaml 留 aliases: [vol01]：按别名认（11-30 CV0 guard 殿本全 skipped）。"""
    (tmp_path / "books").mkdir()
    (tmp_path / "books" / "01.yaml").write_text('aliases: ["vol01"]\n', encoding="utf-8")
    (tmp_path / "books" / "02.yaml").write_text("{}", encoding="utf-8")
    plan, ren = R.canon_vols(tmp_path, {"vol01": [1], "vol02": None})
    assert plan == {"01": [1], "vol02": None} and ren == {"vol01": "01"}


def test_same_vol_and_pull_stats():
    assert R.same_vol("vol01", "01") and R.same_vol("1", "01") and R.same_vol("001", "vol1")
    assert not R.same_vol("vol01", "02") and not R.same_vol("bxgb", "1") and not R.same_vol("a1", "1")
    out = 'noise\n{\n "scan": "full", "reused": 3, "fetched": 2, "image_cache": {"have": 5, "seeded": 5}, "x": 1}\n'
    assert R._pull_stats(out) == {"scan": "full", "reused": 3, "fetched": 2, "image_cache": {"have": 5, "seeded": 5}}
    assert R._pull_stats("not json") == {}


def test_central_passes_reuse_home(tmp_path, monkeypatch):
    """bench 拉自己的 datahome 时把本机常用数据根交给 guji db pull 复用（11-30）；两者同一处时不给。"""
    import subprocess as sp
    from guji_manager.datastore.workcopy import REUSE_HOME_ENV
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / ".central.json").write_text('{"ws": "w1", "branch": "main"}', encoding="utf-8")
    home = tmp_path / "home"
    monkeypatch.setattr("guji_manager._cv.data_home", lambda: home, raising=False)
    seen = []
    monkeypatch.setattr(sp, "run", lambda cmd, env=None, **k: seen.append(env) or sp.CompletedProcess(cmd, 0, "", ""))
    R.central(ws, tmp_path / "bench" / "datahome", glyph=True)
    R.central(ws, home, glyph=True)
    assert seen[0].get(REUSE_HOME_ENV) == str(home) and REUSE_HOME_ENV not in seen[1]
    assert seen[0].get("GUJI_DATA_SNAPSHOT") != "0"                # 本机没有这部书的副本：快照照用
    (home / "main" / "w1").mkdir(parents=True)
    info: dict = {}
    R.central(ws, tmp_path / "bench" / "datahome", glyph=True, info=info)
    assert seen[2].get("GUJI_DATA_SNAPSHOT") == "0"
    assert info["home_copy"] == str(home / "main" / "w1") and info["bench_copy"] is False
    assert seen[2]["GUJI_CACHE_DIR"].endswith("guji-bench-pull") or "GUJI_BENCH_PULL_CACHE" in seen[2]


def test_pull_cache_keeps_recent(tmp_path, monkeypatch):
    import os
    import time as _t
    monkeypatch.setenv("GUJI_BENCH_PULL_CACHE", str(tmp_path))
    g = tmp_path / "glyph-derived"
    g.mkdir()
    for i, k in enumerate(["a", "b", "c"]):
        (g / f"{k}.sqlite").write_text("x")
        os.utime(g / f"{k}.sqlite", (_t.time() - 100 + i, _t.time() - 100 + i))
    assert R._pull_cache_dir() == tmp_path
    assert sorted(p.name for p in g.iterdir()) == ["b.sqlite", "c.sqlite"]


def test_evict_lru_skips_keep_and_locked(tmp_path, monkeypatch):
    """盘剩余不够时按最近使用淘汰别的书的缓存；不动本书、不动正拿着锁的书（#18391）。"""
    import os
    import shutil as sh
    import time as _t
    c = tmp_path / "bench-cache"
    for i, b in enumerate(["old", "mid", "keep", "busy"]):
        for sub in ("books", "products"):
            (c / sub / b).mkdir(parents=True)
        if b == "old":
            (c / "books" / "old" / ".central.json").write_text('{"ws": "ws-old"}', encoding="utf-8")
        for sub in ("books", "products"):
            os.utime(c / sub / b, (_t.time() - 1000 + i, _t.time() - 1000 + i))
    (c / "datahome" / "main" / "ws-old").mkdir(parents=True)
    state = {"free": 1.0}
    monkeypatch.setattr(sh, "disk_usage", lambda p: type("U", (), {"free": state["free"] * 2**30, "total": 200 * 2**30})())
    real_rmtree = sh.rmtree

    def rm(p, **k):
        real_rmtree(p, **k)
        state["free"] += 5                                  # 删一批就够了
    monkeypatch.setattr(sh, "rmtree", rm)
    import fcntl
    (c / "locks").mkdir()
    fh = open(c / "locks" / "busy.lock", "w")
    fcntl.flock(fh, fcntl.LOCK_EX)
    try:
        n = R.evict(c, "keep", min_free_gb=10, say=lambda m: None)
    finally:
        fh.close()
    assert n == 3 and not (c / "books" / "old").exists() and not (c / "datahome" / "main" / "ws-old").exists()
    assert (c / "books" / "mid").exists() and (c / "books" / "keep").exists() and (c / "books" / "busy").exists()
    state["free"] = 100
    assert R.evict(c, "keep", min_free_gb=10, max_gb=1000) == 0


def test_prune_work_keeps_latest(tmp_path):
    d = tmp_path / "work" / "decide" / "bk"
    for n in ("20261128-010000", "20261128-020000", "20261128-030000", "fetch"):
        (d / n).mkdir(parents=True)
    assert R.prune_work(d, keep=1) == 2
    assert sorted(p.name for p in d.iterdir()) == ["20261128-030000", "fetch"]


def test_book_ws_update_when_home_clone_tracking_ref_stale(tmp_path, monkeypatch):
    """~/<书仓名> 的 origin/main 没跟着 `fetch origin main` 更新（浅克隆／按提交取过）时，也要取到远端最新 main（11-29 #18425）。"""
    import subprocess as sp
    import guji_manager.jobs.spec as SP
    up = _git_repo(tmp_path / "upstream")
    home = tmp_path / "home"
    home.mkdir()
    sp.run(["git", "clone", "-q", str(up), str(home / "zz-book")], check=True)
    sp.run(["git", "config", "--unset-all", "remote.origin.fetch"], cwd=home / "zz-book", check=True)   # 没有跟踪规则
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setitem(SP.WS_REPOS, "zz", "guji-workspace/zz-book")
    p = R.book_ws("zz", tmp_path / "cache", None)
    (up / "k28.json").write_text("1", encoding="utf-8")
    sp.run(["git", "add", "."], cwd=up, check=True)
    sp.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "k28"], cwd=up, check=True)
    assert R.book_ws("zz", tmp_path / "cache", None) == p
    assert (p / "k28.json").exists()


def test_book_ws_update_checks_remote_main(tmp_path, monkeypatch):
    """fetch 退出 0 却没拿到新提交（本地两份互相对得上但都旧）：问远端 main，落后就报缺资源（11-29 worker-34）。"""
    import guji_manager.jobs.spec as SP
    import guji_manager.jobs.book_repo as BR
    up = _git_repo(tmp_path / "upstream")
    home = tmp_path / "home"
    home.mkdir()
    import subprocess as sp
    sp.run(["git", "clone", "-q", str(up), str(home / "zz-book")], check=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setitem(SP.WS_REPOS, "zz", "guji-workspace/zz-book")
    p = R.book_ws("zz", tmp_path / "cache", None)
    sp.run(["git", "remote", "set-url", "origin", "https://example.invalid/zz-book"], cwd=home / "zz-book", check=True)
    monkeypatch.setattr(BR, "remote_main", lambda url: "f" * 40)
    monkeypatch.setattr(R.subprocess, "run", _fake_fetch_ok(R.subprocess.run))
    with pytest.raises(R.Missing, match="落后远端 main"):
        R.book_ws("zz", tmp_path / "cache", None)
    monkeypatch.setattr(BR, "remote_main", lambda url: None)        # 问不到远端：不判
    assert R.book_ws("zz", tmp_path / "cache", None) == p


def _fake_fetch_ok(real):
    """`git fetch … origin` 一律当成功、什么也不取（模拟执行机上 fetch 退出 0 却没拿到新提交）。"""
    def run(argv, *a, **k):
        if argv[:2] == ["git", "fetch"] and "origin" in argv:
            import subprocess as sp
            return sp.CompletedProcess(argv, 0, "", "")
        return real(argv, *a, **k)
    return run


def test_book_ws_fresh_clone_from_stale_home_clone_gets_remote_main(tmp_path, monkeypatch):
    """bench-cache 被清后重克隆：从停旧的 ~/<书仓> 克隆完也要取到远端 main（11-29 #18436 worker-34 缓存重建自停在 k27 的本机书仓）。"""
    import subprocess as sp
    import guji_manager.jobs.spec as SP
    up = _git_repo(tmp_path / "upstream")
    home = tmp_path / "home"
    home.mkdir()
    sp.run(["git", "clone", "-q", str(up), str(home / "zz-book")], check=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setitem(SP.WS_REPOS, "zz", "guji-workspace/zz-book")
    (up / "k28.json").write_text("1", encoding="utf-8")                   # 本机书仓克隆之后远端出了 k28
    sp.run(["git", "add", "."], cwd=up, check=True)
    sp.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "k28"], cwd=up, check=True)
    p = R.book_ws("zz", tmp_path / "cache", None)                         # 缓存不存在：从本机书仓克隆
    assert (p / "k28.json").exists()


def test_book_ws_home_clone_with_local_commit_still_lands_on_remote_main(tmp_path, monkeypatch):
    """本机书仓 HEAD 带本地提交（在远端 main 之上）：缓存要落在远端 main，不报「HEAD 不是远端 main」（11-29 #18437 worker-7）。"""
    import subprocess as sp
    import guji_manager.jobs.spec as SP
    up = _git_repo(tmp_path / "upstream")
    home = tmp_path / "home"
    home.mkdir()
    sp.run(["git", "clone", "-q", str(up), str(home / "zz-book")], check=True)
    (home / "zz-book" / "local.txt").write_text("1", encoding="utf-8")       # 执行机本地提交
    sp.run(["git", "add", "."], cwd=home / "zz-book", check=True)
    sp.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "local"], cwd=home / "zz-book", check=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setitem(SP.WS_REPOS, "zz", "guji-workspace/zz-book")
    p = R.book_ws("zz", tmp_path / "cache", None)
    want = sp.run(["git", "rev-parse", "HEAD"], cwd=up, capture_output=True, text=True).stdout.strip()
    assert sp.run(["git", "rev-parse", "HEAD"], cwd=p, capture_output=True, text=True).stdout.strip() == want
    assert not (p / "local.txt").exists()


def test_loose_gold_runs_but_not_published(fake, monkeypatch, capsys):
    """金标不是测试集仓已提交版本（这里 ds 不是 git 仓）：照跑、env 记 dataset_loose，--publish 不写中心库（用户 11-29）。"""
    spec, ds, tmp = fake
    a = cli._fix(_args(ds, tmp, extra=["--book", "bk", "--publish"]))
    r, out = cli.run_one(spec, "bk", a)
    assert r.status == "ok" and r.env.get("dataset_loose")
    from guji_manager.bench import publish as P
    monkeypatch.setattr(P, "publish", lambda *x, **k: pytest.fail("不该发布"))
    cli._maybe_publish(a, r, out)
    assert "不写中心库" in capsys.readouterr().out


def test_evict_small_disk_cap_and_work(tmp_path, monkeypatch):
    """14G 小盘：盘剩余门槛按盘的比例；自己占的超上限也淘汰；别的书的 work/ 一起删，在跑（.use 共享锁）的书不动（GM2 11-30）。"""
    import os
    import shutil as sh
    import time as _t
    c = tmp_path / "bench-cache"
    for i, b in enumerate(["old", "run", "keep"]):
        (c / "books" / b).mkdir(parents=True)
        (c / "work" / "cut-2d" / b / "20261130-000000").mkdir(parents=True)
        (c / "work" / "cut-2d" / b / "20261130-000000" / "big.bin").write_bytes(b"x" * 300_000)
        os.utime(c / "books" / b, (_t.time() - 1000 + i, _t.time() - 1000 + i))
    monkeypatch.setattr(sh, "disk_usage", lambda p: type("U", (), {"free": 10 * 2**30, "total": 14 * 2**30})())
    with R.in_use(c, "run"):
        n = R.evict(c, "keep", say=lambda m: None, max_gb=0.0001)     # 盘剩 10G ≥ 14×0.35：只因超上限淘汰
    assert n == 2 and not (c / "books" / "old").exists() and not (c / "work" / "cut-2d" / "old").exists()
    assert (c / "work" / "cut-2d" / "run").exists() and (c / "work" / "cut-2d" / "keep").exists()
    assert R.evict(c, "keep", say=lambda m: None, max_gb=100) == 0    # 没超上限、盘够：不动


def test_own_bytes_skips_hardlinks(tmp_path):
    (tmp_path / "a").write_bytes(b"x" * 100_000)
    os_link = __import__("os").link
    (tmp_path / "d").mkdir()
    os_link(tmp_path / "a", tmp_path / "d" / "a")
    (tmp_path / "d" / "b").write_bytes(b"y" * 100_000)
    assert 100_000 <= R._own_bytes(tmp_path / "d") < 200_000


def test_run_drop_work(fake):
    spec, ds, tmp = fake
    a = cli._fix(_args(ds, tmp, extra=["--book", "bk", "--drop-work"]))
    r, out = cli.run_one(spec, "bk", a)
    assert r.status == "ok" and (out / "result.json").exists()
    assert not any((tmp / "cache" / "work" / "t-fake" / "bk").iterdir())


class _FakeJobs:
    def __init__(self):
        self.jobs, self.res = {}, {}

    def submit(self, conn, spec, h, **k):
        for jid, j in self.jobs.items():
            if j["hash"] == h:
                return {"id": 900 + jid, "status": "duplicate", "duplicate_of": jid, "dup_status": j["status"]}
        jid = len(self.jobs) + 1
        self.jobs[jid] = {"id": jid, "status": "queued", "hash": h, "spec": spec}
        return {"id": jid, "status": "queued"}

    def get(self, conn, jid):
        return self.jobs.get(jid)

    def results(self, conn, jid, kind=None):
        return self.res.get(jid, [])


def _guard_job_env(fake, monkeypatch):
    spec, ds, tmp = fake
    import dataclasses
    from guji_manager.jobs import spec as SP
    from guji_manager.jobs import store as S
    (ds / "fake" / "bk2").mkdir(parents=True)
    s2 = dataclasses.replace(spec, gold={"bk": "fake/bk", "bk2": "fake/bk2"})
    monkeypatch.setattr(B, "all_specs", lambda: [s2])
    monkeypatch.setattr(SP, "resolve_cv", lambda ref, *a, **k: "c" * 40)
    fj = _FakeJobs()
    monkeypatch.setattr(S, "DB", lambda *a, **k: (lambda fn, *x, **kw: fn(None, *x, **kw)))
    for n in ("submit", "get", "results"):
        monkeypatch.setattr(S, n, getattr(fj, n))
    monkeypatch.setenv("GUJI_ACTOR", "GM2")
    monkeypatch.setattr(R, "dataset_head", lambda *a, **k: "d" * 40)
    return fj, ds, tmp


def test_guard_job_splits_per_book_and_collects(fake, monkeypatch, capsys):
    """guard --job：每个 bench×书 一张单、写清单；--collect 按护栏口径判（有金标没跑成、regressed、没结果都算不过）。"""
    fj, ds, tmp = _guard_job_env(fake, monkeypatch)
    a = cli._fix(_args(ds, tmp, action="guard", bench=[], extra=["--job", "--cv", "dev"]))
    cli.cmd_guard(a)
    assert sorted(j["spec"]["bench"]["book"] for j in fj.jobs.values()) == ["bk", "bk2"]
    assert all(j["spec"]["kind"] == "bench" and j["spec"]["bench"]["id"] == "t-fake" for j in fj.jobs.values())
    man = next((tmp / "out" / "guard-jobs").glob("*.json"))
    c = cli._fix(_args(ds, tmp, action="guard", bench=[], extra=["--collect", str(man)]))
    assert cli.collect_guard(c) == 2                                    # 都还在排队
    ok = {"status": "ok", "guards": [{"metric": "bad", "status": "ok"}], "primary": {"name": "acc", "value": 1}}
    for jid in fj.jobs:
        fj.jobs[jid]["status"] = "succeeded"
        fj.res[jid] = [{"name": f"bench t-fake · bk{jid}", "data": {"result": ok}}]
    assert cli.collect_guard(c) == 0
    fj.jobs[2]["status"] = "blocked"
    fj.res[2] = [{"name": "bench t-fake · bk2", "data": {"result": {"status": "skipped", "reason": "缺 raw"}}}]
    assert cli.collect_guard(c) == 1
    fj.res[2] = []
    assert cli.collect_guard(c) == 1
    assert "没有 bench 结果" in capsys.readouterr().out
    cli.cmd_guard(a)                                                     # 同配置再交：指向原单，不另跑
    assert len(fj.jobs) == 2


def test_guard_job_dry_run_and_rejects_legacy(fake, monkeypatch, capsys):
    fj, ds, tmp = _guard_job_env(fake, monkeypatch)
    cli.cmd_guard(cli._fix(_args(ds, tmp, action="guard", bench=[], extra=["--job", "--cv", "dev", "--dry-run"])))
    assert "共 2 张" in capsys.readouterr().out and not fj.jobs
    with pytest.raises(SystemExit, match="--legacy"):
        cli.cmd_guard(cli._fix(_args(ds, tmp, action="guard", bench=[], extra=["--job", "--cv", "dev", "--legacy"])))


def test_guard_collect_compares_baseline_and_writes_table(fake, monkeypatch, capsys):
    """--collect 取比 rc 低的最新正式版基线、金标分片变了判「金标变化·待重标」不拦，写五类总表初稿（CV0 11-30）。"""
    fj, ds, tmp = _guard_job_env(fake, monkeypatch)
    monkeypatch.setenv("GUJI_DATA_SQLITE", str(tmp / "g.db"))
    from guji_manager.bench import baseline as BL
    from guji_manager.bench import publish as P
    from guji_manager.datastore import d1conn
    conn = d1conn.connect()
    for book, gt in (("bk", {"fake/bk": "a" * 40}), ("bk2", {"fake/bk2": "b" * 40})):
        d = {"bench": "t-fake", "book": book, "status": "ok", "primary": {"name": "acc", "value": 1.0},
             "env": {"cv": "0.10.8", "cv_git": "x", "gold_tree": gt}}
        P.insert(P.row_of_dict(d, "base", json.dumps(d).encode(), "2026-11-30T00:00:00Z", baseline=True), conn)
    cli.cmd_guard(cli._fix(_args(ds, tmp, action="guard", bench=[], extra=["--job", "--cv", "dev"])))
    man = next((tmp / "out" / "guard-jobs").glob("*.json"))
    for jid, job in fj.jobs.items():
        book = job["spec"]["bench"]["book"]
        gt = {"fake/bk": "a" * 40} if book == "bk" else {"fake/bk2": "c" * 40}
        fj.jobs[jid]["status"] = "succeeded"
        fj.res[jid] = [{"name": f"bench t-fake · {book}", "data": {"result": {
            "bench": "t-fake", "book": book, "status": "regressed" if book == "bk2" else "ok",
            "guards": [{"metric": "bad", "status": "ok"}], "primary": {"name": "acc", "value": 0.5},
            "env": {"cv": "0.10.9.dev2+gabc", "gold_tree": gt}}}}]
    c = cli._fix(_args(ds, tmp, action="guard", bench=[], extra=["--collect", str(man)]))
    assert cli.collect_guard(c) == 0                         # bk2 regressed 但金标变了：不拦
    out = capsys.readouterr().out
    assert BL.NOGOLD in out and "cv=0.10.8" in out and "差=50.0%" in out
    t = man.with_name(man.stem + "-总表初稿.md").read_text(encoding="utf-8")
    assert "## no_gold／金标变化（1）" in t and "## 数值变了但 ok（1）" in t


def test_guard_job_pins_dataset_head(fake, monkeypatch):
    """guard --job 缺省把交单时测试集仓 HEAD 钉进每张单，--dataset-ref 优先（CV0 12-01，规范三·附第 5 条）。"""
    fj, ds, tmp = _guard_job_env(fake, monkeypatch)
    cli.cmd_guard(cli._fix(_args(ds, tmp, action="guard", bench=[], extra=["--job", "--cv", "dev"])))
    assert {j["spec"]["bench"]["dataset"] for j in fj.jobs.values()} == {"d" * 40}
    man = json.loads(next((tmp / "out" / "guard-jobs").glob("*.json")).read_text(encoding="utf-8"))
    assert man["dataset"] == "d" * 40
    fj.jobs.clear()
    cli.cmd_guard(cli._fix(_args(ds, tmp, action="guard", bench=[],
                                 extra=["--job", "--cv", "dev", "--dataset-ref", "e" * 40, "--again"])))
    assert {j["spec"]["bench"]["dataset"] for j in fj.jobs.values()} == {"e" * 40}


def test_guard_job_no_dataset_head_exits(fake, monkeypatch):
    fj, ds, tmp = _guard_job_env(fake, monkeypatch)

    def boom(*a, **k):
        raise R.Missing("dataset", "网络不通")
    monkeypatch.setattr(R, "dataset_head", boom)
    with pytest.raises(SystemExit, match="--dataset-ref"):
        cli.cmd_guard(cli._fix(_args(ds, tmp, action="guard", bench=[], extra=["--job", "--cv", "dev"])))
    assert not fj.jobs


def test_dataset_head_parses_ls_remote(monkeypatch):
    import subprocess as sp
    monkeypatch.setattr(R.subprocess, "run", lambda *a, **k: sp.CompletedProcess(a, 0, "a" * 40 + "\tHEAD\n", ""))
    assert R.dataset_head() == "a" * 40
    monkeypatch.setattr(R.subprocess, "run", lambda *a, **k: sp.CompletedProcess(a, 0, "", ""))
    with pytest.raises(R.Missing):
        R.dataset_head()


def test_models_fetched_for_config_benches(monkeypatch):
    """要读册配置／跑步骤的 bench 也补模型（cv 校验参数就读模型文件，v0.10.12 #20468）；顺带补的取不到不拦。"""
    assert cli.models_wanted({"gold", "config"}) and cli.models_wanted({"models"})
    assert not cli.models_wanted({"gold"})

    def boom():
        raise R.Missing("models", "取不到")
    monkeypatch.setattr(R, "models", boom)
    env = {}
    cli.fetch_models({"gold", "config", "code"}, env)
    assert "取不到" in env["models_error"]
    with pytest.raises(R.Missing):
        cli.fetch_models({"models"}, {})
    monkeypatch.setattr(R, "models", lambda: {"placed": 1})
    env = {}
    cli.fetch_models({"config"}, env)
    assert env["models"] == {"placed": 1}


def test_dataset_guards_refuses_without_guards_dir(tmp_path, monkeypatch):
    """测试集仓没有 guards/（没检出的克隆）时不静默当没登记（v0.10.14 漏了 read-3a-nearform）。"""
    class _B:
        @staticmethod
        def dataset_guards(bench, book, ds):
            return [{"metric": "x"}]
    spec = type("S", (), {"id": "t"})()
    a = argparse.Namespace(dataset=str(tmp_path), cache=str(tmp_path / "c"))
    monkeypatch.setattr(R, "dataset_root", lambda *x, **k: tmp_path)
    with pytest.raises(SystemExit):
        cli._dataset_guards(_B, spec, "bk", a)
    (tmp_path / "guards").mkdir()
    assert cli._dataset_guards(_B, spec, "bk", a) == [{"metric": "x"}]


def test_compare_score_rev_changed():
    """计分口径换代（score_rev 变）时 compare 标出，总表归「口径变化」，不当 rc 变化追。"""
    from guji_manager.bench import baseline as BL
    base = {"primary_value": 1, "score_rev": None, "gold_tree": {}}
    d = {"primary": {"name": "any_recall", "value": 0.2}, "env": {"score_rev": 2}}
    assert BL.compare(d, base, None)["score_rev"] == (1, 2)
    assert BL.compare({"primary": {"value": 1}, "env": {}}, base, None)["score_rev"] is None


def test_classify_score_rev_change_not_ok():
    """score_rev 换代的结果不与旧基线直比：归「金标变化／待重标」类，不算 ok 也不算 regressed。"""
    from guji_manager.bench import baseline as BL
    d = {"status": "ok", "primary": {"value": 0.2}}
    cls, why = BL.classify(d, {"gold_changed": False, "score_rev": (1, 2)})
    assert cls == BL.NOGOLD and "score_rev 1→2" in why
    assert BL.classify(d, {"gold_changed": False, "score_rev": None})[0] == BL.OK


def test_baseline_patch_line_not_used_as_others_baseline_and_uses_its_base():
    from guji_manager.bench import baseline as BL
    """补丁线标记表（CV0 12-22）：v0.12.13 从 v0.12.3 分出，不含 0.12.4–0.12.12。"""
    rows = [{"cv": c, "ran_at": f"2026-12-{i + 1:02d}"} for i, c in
            enumerate(["0.12.3", "0.12.10", "0.12.12", "0.12.13"])]
    assert BL.pick(rows, "v0.12.15")["cv"] == "0.12.12"        # 补丁线 tag 不当别的版本的对照（主线下一版是 0.12.15）
    assert BL.pick(rows, "v0.12.14")["cv"] == "0.12.3"         # 0.12.14＝三史补丁线（12-22 CV0），也从 0.12.3 分出
    assert BL.pick(rows)["cv"] == "0.12.12"                    # 缺省取最新正式版也跳过补丁线
    assert BL.pick(rows, "0.12.13")["cv"] == "0.12.3"          # 补丁线自己的对照取分出点
    assert BL.pick(rows, "0.12.13.dev2+gabc")["cv"] == "0.12.3"
    old = [{"cv": c, "ran_at": f"2026-12-{i + 1:02d}"} for i, c in enumerate(["0.10.36", "0.10.50", "0.10.55"])]
    assert BL.pick(old, "0.10.55")["cv"] == "0.10.36" and BL.pick(old, "0.10.60")["cv"] == "0.10.50"


def test_whole_vol_check_rejects_heavy_books_without_pages():
    from guji_manager.bench import cli as C
    r = [{"bench": {"id": "cut-2d", "book": "99k3i35yww", "vols": [], "args": {}}},
         {"bench": {"id": "cut-2d", "book": "99k3i35yww", "vols": ["1"], "args": {"pages": "1-65"}}},
         {"bench": {"id": "cut-2d", "book": "96mid1ogzk", "vols": [], "args": {}}},
         {"bench": {"id": "decide", "book": "988g25ri0x", "vols": [], "args": {}}}]
    assert C.whole_vol_check(r) == ["cut-2d 99k3i35yww"]
    assert C.whole_vol_check(r, allow=True) == []


def test_whole_vol_heavy_from_registry_and_fail_closed(monkeypatch):
    """P3：整册重型书不再写死在代码里，由账校准登记表 whole_vol_bench_hold 给出（脉经、后汉书）；登记表读不出＝全部整册都拒。"""
    from guji_manager import account_registry as AR
    from guji_manager.bench import cli as C
    assert C.whole_vol_heavy_books() == frozenset({"99k3i35yww", "988g25ri0x"})
    r = [{"bench": {"id": "cut-2d", "book": "96mid1ogzk", "vols": [], "args": {}}}]
    assert C.whole_vol_check(r) == []

    def boom(*a, **k):
        raise AR.RegistryUnreadable("坏了")
    monkeypatch.setattr(AR, "holds", boom)
    assert C.whole_vol_heavy_books() is None and C.whole_vol_check(r) == ["cut-2d 96mid1ogzk"]
