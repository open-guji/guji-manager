"""bench 取按步冻结包（cv #2379，CV2 12-01）：按 steps 推大步、按书找 testsets 目录、取包核 sha 解开、
partial_steps 缺步页记 skipped、护栏总表单列。自造数据，不连 R2。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("open_guji_cv.eval.bench")
F = pytest.importorskip("open_guji_cv.eval.frozen_pack")
from open_guji_cv.eval import bench as B  # noqa: E402

from guji_manager.bench import cli  # noqa: E402
from guji_manager.bench import resources as R  # noqa: E402


def _spec(steps, mode="run", **kw):
    return SimpleNamespace(steps=tuple(steps), mode=mode, **kw)


def test_stage_from_steps():
    assert R.frozen_stage(_spec(["row_segment", "cell_shrink"])) == "layout"      # 切字类：从第一大步之后起跑
    assert R.frozen_stage(_spec(["cut_gate"])) == "layout"                         # 出口闸按大步认
    assert R.frozen_stage(_spec(["glyph_match"])) == "cut"                         # 识字类：从切字之后
    assert R.frozen_stage(_spec(["char_decide"])) == "read"
    assert R.frozen_stage(_spec(["border_detect", "border_detect_gate"])) is None  # 第一大步从原图跑
    assert R.frozen_stage(_spec([])) is None
    assert R.frozen_stage(_spec(["glyph_match"], mode="read")) is None            # 只读现成产物的不用
    assert R.frozen_stage(_spec(["glyph_match"]), {"frozen": "none"}) is None      # --arg frozen=none 关
    assert R.frozen_stage(_spec(["glyph_match"]), {"frozen": "after-layout"}) == "layout"
    assert R.frozen_stage(_spec(["glyph_match"], frozen="layout")) == "layout"     # 登记表以后可以写死
    with pytest.raises(R.Missing):
        R.frozen_stage(_spec(["glyph_match"]), {"frozen": "decide"})


def _ds(tmp: Path, book_id: str = "988g3f0wsu", short: str = "shiji") -> Path:
    d = tmp / "ds" / "testsets" / short
    d.mkdir(parents=True)
    (d / "pages.yaml").write_text(f"book: 测\nbook_id: {book_id}\nversion: 1.0.0\npages: []\n", encoding="utf-8")
    return tmp / "ds"


def test_testset_dir_by_book_id_and_short_ws(tmp_path):
    ds = _ds(tmp_path, "96mid1ogzk", "dianben")
    assert R.testset_dir(ds, "96mid1ogzk") == ds / "testsets" / "dianben"
    assert R.testset_dir(ds, "siku-zongmu") == ds / "testsets" / "dianben"        # 殿本短工作区 id
    assert R.testset_dir(ds, "dianben") == ds / "testsets" / "dianben"
    assert R.testset_dir(ds, "nope") is None


def _pack(ds: Path, cache: Path, short="shiji", stage="cut", vol="42", partial=True):
    """造一份冻结包：两页，page 2 缺 column_band；包体放进本机 BlobCache（离线取）。"""
    members = [(f"products/{vol}/row_segment/p0001.json", b'{"a":1}'), (f"products/{vol}/row_segment/p0002.json", b'{"a":2}'),
               (f"products/{vol}/column_band/p0001.json", b'{"b":1}')]
    blob = F._tar_zst(members)
    sha = hashlib.sha256(blob).hexdigest()
    pages = [{"vol": vol, "page": 1, "page_image_sha256": "x1", "steps": {"row_segment": {}, "column_band": {}}},
             {"vol": vol, "page": 2, "page_image_sha256": "x2", "steps": {"row_segment": {}}}]
    man = {"schema": 1, "book": short, "stage": stage, "fingerprint": "abc123def456", "packed_by_cv": "0.10.11",
           "steps": {}, "partial_steps": {vol: {"column_band": 1}} if partial else {},
           "pack": {"sha256": sha, "bytes": len(blob), "ext": "txt", "format": "tar.zst"}, "pages": pages}
    d = ds / "testsets" / short / "frozen" / f"after-{stage}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "abc123def456.json").write_text(json.dumps(man), encoding="utf-8")
    from open_guji_cv.datastore.client import BlobCache
    p = Path(BlobCache().path(sha))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(blob)
    return d, blob


def test_fetch_unpack_and_skip(tmp_path, monkeypatch):
    pytest.importorskip("zstandard")
    monkeypatch.setenv("GUJI_DATA_CACHE", str(tmp_path / "blobs"))
    ds = _ds(tmp_path)
    idx, _ = _pack(ds, tmp_path)
    cache = tmp_path / "cache"
    assert R.frozen(ds, "988g3f0wsu", "layout", cache, offline=True) is None       # 没有这一大步的包：照旧
    got = R.frozen(ds, "988g3f0wsu", "cut", cache, offline=True)
    assert got[0] == idx
    root = got[1]
    assert (root / "products/42/row_segment/p0002.json").read_bytes() == b'{"a":2}' and (root / ".done").is_file()
    assert got[2]["stage"] == "cut" and got[2]["pages"] == 2 and got[2]["fingerprints"] == ["abc123def456"]
    assert R.frozen_skip(idx) == {"42": {"2": ["column_band"]}}
    again = R.frozen(ds, "988g3f0wsu", "cut", cache, offline=True)               # 解过就复用
    assert again[1] == root


def test_fetch_bad_sha_is_missing(tmp_path, monkeypatch):
    pytest.importorskip("zstandard")
    monkeypatch.setenv("GUJI_DATA_CACHE", str(tmp_path / "blobs"))
    ds = _ds(tmp_path)
    idx, blob = _pack(ds, tmp_path)
    from open_guji_cv.datastore.client import BlobCache
    sha = hashlib.sha256(blob).hexdigest()
    Path(BlobCache().path(sha)).write_bytes(blob + b"x")                         # 缓存里的包体被改过
    with pytest.raises(R.Missing):
        R.frozen(ds, "988g3f0wsu", "cut", tmp_path / "cache", offline=True)
    assert not list((tmp_path / "cache" / "frozen" / "988g3f0wsu").glob("*"))    # 半截不留


def test_offline_without_blob_is_missing(tmp_path, monkeypatch):
    pytest.importorskip("zstandard")
    monkeypatch.setenv("GUJI_DATA_CACHE", str(tmp_path / "blobs"))
    ds = _ds(tmp_path)
    _pack(ds, tmp_path)
    monkeypatch.setenv("GUJI_DATA_CACHE", str(tmp_path / "empty"))
    with pytest.raises(R.Missing, match="冻结包"):
        R.frozen(ds, "988g3f0wsu", "cut", tmp_path / "cache", offline=True)


def test_prepare_fills_res(tmp_path, monkeypatch):
    """prepare：识字类 bench 拿到 res['frozen']（索引目录）、frozen_root、frozen_skip，env 记摘要。"""
    pytest.importorskip("zstandard")
    monkeypatch.setenv("GUJI_DATA_CACHE", str(tmp_path / "blobs"))
    ds = _ds(tmp_path)
    (ds / "g" / "988g3f0wsu").mkdir(parents=True)
    idx, _ = _pack(ds, tmp_path)
    seen = {}

    def run(ctx):
        seen.update(ctx.res)
        return ctx.work

    def score(ctx, pred):
        return B.BenchResult("t-frz", ctx.book, ctx.vols, {"acc": 1.0, "skipped_pages": len(ctx.res["frozen_skip"]["42"])},
                             "acc", items=[{"id": 1, "ok": True}])
    spec = B.BenchSpec(id="t-frz", title="假", steps=("glyph_match",), owner="GM2", gold={"988g3f0wsu": "g/988g3f0wsu"},
                       needs=("gold",), primary="acc", run=run, score=score)
    p = argparse.ArgumentParser()
    cli.add_parser(p.add_subparsers(dest="command"))
    a = cli._fix(p.parse_args(["bench", "run", "t-frz", "--book", "988g3f0wsu", "--dataset", str(ds), "--offline",
                               "--cache", str(tmp_path / "cache"), "--out", str(tmp_path / "out")]))
    r, out = cli.run_one(spec, "988g3f0wsu", a)
    assert r.status == "ok", r.reason
    assert seen["frozen"] == str(idx) and Path(seen["frozen_root"], "products/42/row_segment/p0001.json").is_file()
    assert seen["frozen_skip"] == {"42": {"2": ["column_band"]}}
    d = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert d["env"]["frozen"]["partial_pages"] == 1 and d["env"]["frozen"]["stage"] == "cut"
    assert cli.skip_note(d) == "跳过页 1"


def test_skip_note_and_table(tmp_path):
    assert cli.skip_note({"metrics": {"skipped_pages": 3}}) == "跳过页 3"
    assert cli.skip_note({"metrics": {"skipped_pages": 2, "skipped_pages_list": ["42:3", "42:5"]}}) == "跳过页 2（42:3、42:5）"
    ten = [f"42:{i}" for i in range(10)]
    assert cli.skip_note({"metrics": {"skipped_pages": 10, "skipped_pages_list": ten}}).endswith("42:7 等）")
    assert "bench 未报" in cli.skip_note({"metrics": {}, "env": {"frozen": {"partial_pages": 40}}})
    assert cli.skip_note({"metrics": {"skipped_pages": 0}, "env": {}}) == ""
    assert cli.skip_note(None) == ""
    rows = [{"id": "#1", "bench": "read-3a-e2e", "book": "988g3f0wsu", "pv": "x", "cls": "ok", "reason": "", "cmp": None,
             "skip": "跳过页 40"},
            {"id": "#2", "bench": "cut-2d", "book": "995ejelvk0", "pv": "y", "cls": "ok", "reason": "", "cmp": None, "skip": ""}]
    f = tmp_path / "t.md"
    cli._write_table(f, rows, "总表")
    t = f.read_text(encoding="utf-8")
    assert "## 有跳过页（1）" in t and "| #1 | read-3a-e2e · 988g3f0wsu | ok | 跳过页 40 |" in t and "#2" not in t


def test_old_cv_without_frozen_pack(tmp_path, monkeypatch):
    """cv 早于 #2379：有索引也不取、不填 res（老框架不认按指纹分的索引目录，填了会把护栏误判 failed）。"""
    ds = _ds(tmp_path)
    d = ds / "testsets" / "shiji" / "frozen" / "after-cut"
    d.mkdir(parents=True)
    (d / "abc.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(R, "_frozen_mod", lambda: None)
    assert R.frozen(ds, "988g3f0wsu", "cut", tmp_path / "cache") is None
    assert R.frozen_skip(d) == {}


def test_cache_key_follows_pack_sha(tmp_path, monkeypatch):
    """页表加页后指纹不变、包体换了：要用新包，不能沿用按指纹解过的旧目录（12-01 CV2 报朱楓林集跳过 7 页）。"""
    pytest.importorskip("zstandard")
    monkeypatch.setenv("GUJI_DATA_CACHE", str(tmp_path / "blobs"))
    ds = _ds(tmp_path)
    _pack(ds, tmp_path)
    cache = tmp_path / "cache"
    old = R.frozen(ds, "988g3f0wsu", "cut", cache, offline=True)[1]
    # 同指纹、加了一页的新包
    members = [("products/42/row_segment/p0001.json", b'{"a":1}'), ("products/42/row_segment/p0003.json", b'{"a":3}')]
    blob = F._tar_zst(members)
    sha = hashlib.sha256(blob).hexdigest()
    f = ds / "testsets/shiji/frozen/after-cut/abc123def456.json"
    man = json.loads(f.read_text(encoding="utf-8"))
    man["pack"] = {**man["pack"], "sha256": sha, "bytes": len(blob)}
    f.write_text(json.dumps(man), encoding="utf-8")
    from open_guji_cv.datastore.client import BlobCache
    p = Path(BlobCache().path(sha))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(blob)
    new = R.frozen(ds, "988g3f0wsu", "cut", cache, offline=True)[1]
    assert new != old and (new / "products/42/row_segment/p0003.json").is_file()
    # 旧版留下的 .done（没记包体 sha）：同目录名也重解
    (new / ".done").write_text('{"fingerprints": ["abc123def456"]}', encoding="utf-8")
    (new / "products/42/row_segment/p0003.json").unlink()
    again = R.frozen(ds, "988g3f0wsu", "cut", cache, offline=True)[1]
    assert (again / "products/42/row_segment/p0003.json").is_file()


def _promote_args(tmp, man, allow=False):
    f = tmp / "guard.json"
    f.write_text(json.dumps(man), encoding="utf-8")
    return argparse.Namespace(promote="v0.10.11", from_manifest=str(f), dry_run=False, allow_skipped=allow, cv_repo=None)


def test_promote_blocks_skipped_pages(tmp_path, monkeypatch, capsys):
    """有跳过页（冻结包缺页）的结果缺省不升基线；--allow-skipped 才升。"""
    from guji_manager import _cv
    from guji_manager.bench import publish as P
    res = {1: {"status": "ok", "bench": "cut-2d", "book": "98y6h42f41", "metrics": {"skipped_pages": 7,
               "skipped_pages_list": ["03:5"]}, "env": {"cv_git": "abc"}},
           2: {"status": "ok", "bench": "cut-2d", "book": "988g3f0wsu", "metrics": {}, "env": {"cv_git": "abc"}}}
    monkeypatch.setattr(cli, "_job_result", lambda db, S, jid: ("succeeded", res[jid], jid))
    monkeypatch.setattr(cli, "_cv_repo", lambda a: tmp_path)
    monkeypatch.setattr(cli, "_tree", lambda repo, ref, fetch: "T")
    monkeypatch.setattr(_cv.jobs_store, "DB", lambda: None, raising=False)
    up = []
    monkeypatch.setattr(P, "promote_many", lambda items, ver, **k: [(up.append(j), (j, f"r{j}", "改"))[1] for _, j in items])
    man = {"jobs": [{"id": 1, "bench": "cut-2d", "book": "98y6h42f41"}, {"id": 2, "bench": "cut-2d", "book": "988g3f0wsu"}]}
    cli._promote(_promote_args(tmp_path, man))
    out = capsys.readouterr().out
    assert up == [2] and "跳过页 7" in out and "不升" in out
    up.clear()
    cli._promote(_promote_args(tmp_path, man, allow=True))
    assert up == [1, 2]


def test_promote_auto_holds_and_only_jobs(tmp_path, monkeypatch):
    """--auto：持平或变好的自动升，变差／已知不升清单里的留卡写进 --promote-out；--only-jobs 只升点名的。"""
    from guji_manager import _cv
    from guji_manager.bench import autoguard as AG
    from guji_manager.bench import baseline as BL
    from guji_manager.bench import publish as P

    def mk(v):
        return {"status": "ok", "bench": "cut-2d", "book": "bk", "primary": {"name": "col_exact", "value": v},
                "guards": [{"metric": "col_exact", "dir": "min", "limit": 0.5, "value": v, "status": "ok"}],
                "metrics": {"col_exact": v}, "env": {"cv_git": "abc", "cv": "0.10.11.dev1+gabc"}}
    res = {1: mk(0.9), 2: mk(0.8), 3: {**mk(0.9), "book": "b3"}}
    monkeypatch.setattr(cli, "_job_result", lambda db, S, jid: ("succeeded", res[jid], jid))
    monkeypatch.setattr(cli, "_cv_repo", lambda a: tmp_path)
    monkeypatch.setattr(cli, "_tree", lambda repo, ref, fetch: "T")
    monkeypatch.setattr(_cv.jobs_store, "DB", lambda: None, raising=False)
    base = {"run_id": "b", "cv": "0.10.10", "primary_value": 0.85, "metrics": {"col_exact": 0.85}, "gold_tree": {"g": "1"}}
    monkeypatch.setattr(BL, "find", lambda *a, **k: base)
    monkeypatch.setattr(BL, "compare", lambda d, b, ds=None: {"gold_changed": False})
    monkeypatch.setattr(cli._Baselines, "compare", lambda self, d: None)
    import guji_manager.datastore.d1conn as D
    monkeypatch.setattr(D, "connect", lambda: object())
    up = []
    monkeypatch.setattr(P, "promote_many", lambda items, ver, **k: [(up.append(j), (j, f"r{j}", "改"))[1] for _, j in items])
    hold = tmp_path / "np.json"
    hold.write_text(json.dumps([{"bench": "cut-2d", "book": "b3"}]), encoding="utf-8")
    man = {"jobs": [{"id": i, "bench": "cut-2d", "book": res[i]["book"]} for i in (1, 2, 3)]}
    a = _promote_args(tmp_path, man)
    a.auto, a.hold_list, a.promote_out, a.only_jobs, a.dataset, a.cache = True, str(hold), str(tmp_path / "o.json"), None, None, None
    cli._promote(a)
    o = json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))
    assert up == [1] and [h["id"] for h in o["held"]] == [2, 3]
    assert "变差" in o["held"][0]["why"] and "不升清单" in o["held"][1]["why"]
    up.clear()
    a.auto, a.only_jobs = False, ["#2"]
    cli._promote(a)
    assert up == [2]
    assert AG.hold_reason(res[1], base, {"gold_changed": False}) is None


def test_promote_accept_regressed_only_named(tmp_path, monkeypatch):
    """--accept-regressed：只配 --only-jobs，点名的 regressed 单照升；不带时 regressed 不升；配 --auto 拒跑。"""
    import pytest
    from guji_manager import _cv
    from guji_manager.bench import publish as P
    res = {1: {"status": "regressed", "bench": "decide", "book": "bk", "metrics": {}, "env": {"cv_git": "abc"}},
           2: {"status": "ok", "bench": "decide", "book": "bk2", "metrics": {}, "env": {"cv_git": "abc"}}}
    monkeypatch.setattr(cli, "_job_result", lambda db, S, jid: ("succeeded", res[jid], jid))
    monkeypatch.setattr(cli, "_cv_repo", lambda a: tmp_path)
    monkeypatch.setattr(cli, "_tree", lambda repo, ref, fetch: "T")
    monkeypatch.setattr(_cv.jobs_store, "DB", lambda: None, raising=False)
    up, flags = [], []
    monkeypatch.setattr(P, "promote_many", lambda items, ver, **k: (flags.append(k.get("accept_regressed")),
                        [(up.append(j), (j, f"r{j}", "改"))[1] for _, j in items])[1])
    man = {"jobs": [{"id": 1, "bench": "decide", "book": "bk"}, {"id": 2, "bench": "decide", "book": "bk2"}]}
    a = _promote_args(tmp_path, man)
    cli._promote(a)
    assert up == [2]
    up.clear()
    a.only_jobs, a.accept_regressed = ["1"], True
    cli._promote(a)
    assert up == [1] and flags[-1] is True
    a.only_jobs = None
    with pytest.raises(SystemExit):
        cli._promote(a)


def test_promote_stmts_regressed_needs_accept():
    from guji_manager.bench import publish as P

    class C:
        def cursor(self):
            return self

        def execute(self, *a):
            self.q = a

        def fetchall(self):
            return [("rid1",)]
    d = {"status": "regressed", "bench": "decide", "book": "bk", "env": {"cv_git": "abc", "cv": "0.10.19rc1"}}
    import pytest
    with pytest.raises(ValueError):
        P._promote_stmts(d, "0.10.19", 5, C())
    c = C()
    rid, how, stmts = P._promote_stmts(d, "0.10.19", 5, c, accept_regressed=True)
    assert rid == "rid1" and how == "改" and c.q[1][-1] == "regressed" and "用户点卡认可" in stmts[0][1][2]


def test_known_in_baseline_not_matched():
    from guji_manager.bench import autoguard as AG
    e = {"bench": "decide", "book": "bk", "status": "regressed", "cls": "regressed", "in_baseline": True, "cells": ["1:2:3:4"]}
    row = {"bench": "decide", "book": "bk", "status": "regressed", "cls": "regressed", "bad": True}
    assert AG.known_keys(None, [e]) == {}
    assert AG.verdict([row], AG.known_keys(None, [e]))["new_bad"] == [row]
    assert AG.stale_known([], [e]) == []


def test_promote_refuses_human_leak(tmp_path, monkeypatch):
    """human_leak>0 或 trust.ok=false 的单，带 --accept-regressed 也不升（CV0 12-02）。"""
    from guji_manager import _cv
    from guji_manager.bench import publish as P
    res = {1: {"status": "regressed", "bench": "decide", "book": "bk", "metrics": {"human_leak": 3}, "env": {"cv_git": "abc"}},
           2: {"status": "ok", "bench": "decide", "book": "bk2", "metrics": {}, "trust": {"ok": False, "why": ["x"]},
               "env": {"cv_git": "abc"}}}
    monkeypatch.setattr(cli, "_job_result", lambda db, S, jid: ("succeeded", res[jid], jid))
    monkeypatch.setattr(cli, "_cv_repo", lambda a: tmp_path)
    monkeypatch.setattr(cli, "_tree", lambda repo, ref, fetch: "T")
    monkeypatch.setattr(_cv.jobs_store, "DB", lambda: None, raising=False)
    up = []
    monkeypatch.setattr(P, "promote_many", lambda items, ver, **k: [(up.append(j), (j, f"r{j}", "改"))[1] for _, j in items])
    man = {"jobs": [{"id": 1, "bench": "decide", "book": "bk"}, {"id": 2, "bench": "decide", "book": "bk2"}]}
    a = _promote_args(tmp_path, man)
    a.only_jobs, a.accept_regressed = ["1", "2"], True
    cli._promote(a)
    assert up == []
    import pytest
    with pytest.raises(ValueError):
        P._promote_stmts(res[1], "0.10.19", 1, None, accept_regressed=True)
