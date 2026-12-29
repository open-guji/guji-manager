"""GitHub 副本同步：用本机 bare 仓当远端，不联网。版本一个提交、跳过已有、失败不抛、队列记账。"""
import hashlib
import json
import subprocess

import pytest

from guji_manager.ops import github_mirror as gm


def _git(*a, cwd=None):
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def env(tmp_path, monkeypatch):
    base = tmp_path / "remote"
    for name in ("o/corpus", "o/models"):
        d = base / name
        d.mkdir(parents=True)
        _git("init", "-q", "--bare", "-b", "main", str(d))
        w = tmp_path / ("w_" + name.replace("/", "_"))
        _git("clone", "-q", str(d), str(w))
        (w / "versions.tsv").write_text("")
        (w / "sha-index.tsv").write_text("")
        _git("add", "-A", cwd=w)
        _git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init", cwd=w)
        _git("push", "-q", "origin", "HEAD:main", cwd=w)
    monkeypatch.setenv("GUJI_GITHUB_MIRROR_URL_BASE", str(base))
    monkeypatch.setenv("GUJI_GITHUB_MIRROR_REPOS", "o/corpus,o/models")
    monkeypatch.setenv("GUJI_GITHUB_MIRROR_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("GUJI_GITHUB_TOKEN", "tok")
    gm._READY.clear()
    files = {"corpus/a.txt": b"hello", "corpus/b.txt": b"world"}
    blob_dir = tmp_path / "blobs"
    blob_dir.mkdir()
    mp = {}
    for p, d in files.items():
        s = hashlib.sha256(d).hexdigest()
        (blob_dir / s).write_bytes(d)
        mp[s] = blob_dir / s
    monkeypatch.setattr(gm, "_blobs", lambda items: {it["sha256"]: mp[it["sha256"]] for it in items if it["sha256"] in mp})
    items = [{"path": p, "sha256": hashlib.sha256(d).hexdigest()} for p, d in files.items()]
    return base, items


def _clone(base, name, tmp):
    d = tmp / ("c_" + name.replace("/", "_"))
    _git("clone", "-q", str(base / name), str(d))
    return d


def test_book_versions_become_commits_and_skip(env, tmp_path):
    base, items = env
    assert gm.mirror_version("book", "w1", 1, {"note": "n1", "items": items[:1]}) == "pushed"
    assert gm.mirror_version("book", "w1", 2, {"note": "n2", "items": items}) == "pushed"
    gm._READY.clear()
    assert gm.mirror_version("book", "w1", 2, {"note": "n2", "items": items}) == "skip"
    c = _clone(base, "o/corpus", tmp_path)
    vs = (c / "versions.tsv").read_text().splitlines()
    assert [v.split("\t")[0] for v in vs] == ["w1-v1", "w1-v2"]
    log = subprocess.run(["git", "log", "--format=%s", "origin/book-w1"], cwd=c, capture_output=True, text=True).stdout.splitlines()
    assert log == ["book-w1 2: n2", "book-w1 1: n1"]
    idx = (c / "sha-index.tsv").read_text().splitlines()
    assert len(idx) == 2


def test_model_version_goes_to_models_main(env, tmp_path):
    base, items = env
    assert gm.mirror_version("model", "w1", 3, {"note": "m", "items": items}) == "pushed"
    c = _clone(base, "o/models", tmp_path)
    assert (c / "model-pack/w1/m3.manifest.json").exists() and (c / "model-pack/w1/files/corpus/a.txt").read_bytes() == b"hello"
    assert "w1-m3" in (c / "versions.tsv").read_text()


def test_failure_is_queued_not_raised(env, monkeypatch):
    out = {}
    monkeypatch.setattr(gm, "mirror_version", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    gm._try("book", "w1", 9, {"items": []}, out)
    assert out["w1-v9"].startswith("失败")
    assert "w1-v9" in gm._queue_load()


def test_disabled_without_token(monkeypatch):
    monkeypatch.delenv("GUJI_GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert gm.enabled() is False
    assert gm.after_push(".") == {}
