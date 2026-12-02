"""spec book_code：执行方把书仓 code/ 换成钉的提交、核 k<N> 清单、收尾还原（全唐文 12-02，CV0 定）。"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from guji_manager.jobs import book_code_pin as BCP


def _git(d: Path, *a: str) -> str:
    return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True).stdout.strip()


def _release(code: Path, n: int) -> None:
    files = {p.relative_to(code).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(code.rglob("*")) if p.is_file() and p.relative_to(code).parts[0] != "releases"}
    (code / "releases").mkdir(exist_ok=True)
    (code / "releases" / f"k{n}.json").write_text(json.dumps({"k": n, "files": files}), encoding="utf-8")


@pytest.fixture
def repo(tmp_path):
    d = tmp_path / "book"
    code = d / "code"
    code.mkdir(parents=True)
    _git(d, "init", "-q", "-b", "main")
    _git(d, "config", "user.email", "t@t")
    _git(d, "config", "user.name", "t")
    (d / "workspace.yaml").write_text("id: x\n", encoding="utf-8")
    (code / "code.yaml").write_text("name: x\nbase: keben\n", encoding="utf-8")
    (code / "seg.py").write_text("A = 11\n", encoding="utf-8")
    (code / "old_only.py").write_text("X = 1\n", encoding="utf-8")
    _release(code, 11)
    _git(d, "add", "-A")
    _git(d, "commit", "-qm", "k11")
    k11 = _git(d, "rev-parse", "HEAD")
    (code / "README.md").write_text("说明\n", encoding="utf-8")          # 只改说明文档：仍算 k11
    _git(d, "add", "-A")
    _git(d, "commit", "-qm", "doc")
    k11doc = _git(d, "rev-parse", "HEAD")
    (code / "seg.py").write_text("A = 13\n", encoding="utf-8")
    (code / "old_only.py").unlink()
    (code / "new_only.py").write_text("Y = 1\n", encoding="utf-8")
    _release(code, 13)
    _git(d, "add", "-A")
    _git(d, "commit", "-qm", "k13")
    return d, k11, k11doc


def test_parse():
    assert BCP.parse("k11") == (11, None)
    assert BCP.parse("11@ABCDEF1") == (11, "abcdef1")
    with pytest.raises(BCP.PinError):
        BCP.parse("kx")


def test_resolve_swap_restore(repo):
    d, k11, k11doc = repo
    assert BCP.drift(d / "code", 11)                            # main 上是 k13：对 k11 有漂移
    assert BCP.resolve_rev(d, 11) == k11doc                     # 最新的一致提交（只改 README 不算变）
    assert BCP.full_rev(d, k11[:8]) == k11
    msg = BCP.swap(d, k11, 11)
    assert k11[:10] in msg and BCP.drift(d / "code", 11) == []
    assert (d / "code" / "old_only.py").is_file() and not (d / "code" / "new_only.py").exists()
    assert (d / "code" / "seg.py").read_text() == "A = 11\n" and (d / "workspace.yaml").is_file()
    BCP.restore(d)
    assert BCP.drift(d / "code", 13) == [] and not (d / "code" / "old_only.py").exists()
    assert _git(d, "status", "--porcelain") == ""               # 不留旧 code


def test_swap_mismatch_restores(repo):
    d, k11, _ = repo
    head = _git(d, "rev-parse", "HEAD")
    with pytest.raises(BCP.PinError):
        BCP.swap(d, head, 11)                                   # HEAD 是 k13，对不上 k11
    assert _git(d, "status", "--porcelain") == ""


def test_resolve_shallow_refuses(repo, tmp_path):
    d, _, _ = repo
    sh = tmp_path / "sh"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{d}", str(sh)], check=True)
    with pytest.raises(BCP.PinError, match="浅克隆"):
        BCP.resolve_rev(sh, 11)


def test_spec_and_cli(repo, monkeypatch):
    import argparse
    from guji_manager.jobs import cli, spec as SP
    d, k11, _ = repo
    p = argparse.ArgumentParser()
    cli.fill(p)
    a = p.parse_args(["submit", "--book", "001", "--cv", "v0.7.104", "--pages", "3", "--book-code", "k11",
                      "--book-repo", str(d)])
    raw = cli._spec_from_args(a)
    assert raw["book_code"]["k"] == 11 and len(raw["book_code"]["rev"]) == 40
    s = SP.normalize(raw, resolve=lambda r: "0" * 40)
    assert s["book_code"] == raw["book_code"] and "code=k11@" in SP.summary(s)
    h1 = SP.spec_hash(s)
    s2 = SP.normalize({k: v for k, v in raw.items() if k != "book_code"}, resolve=lambda r: "0" * 40)
    assert "book_code" not in s2 and SP.spec_hash(s2) != h1     # 进指纹；不给不出键
    with pytest.raises(SP.SpecError):
        SP.normalize({**raw, "book_code": {"k": 11, "rev": "abc"}}, resolve=lambda r: "0" * 40)
    with pytest.raises(SP.SpecError):
        SP.normalize({"kind": "command", "run": [["status"]], "cv": "v1", "book_code": raw["book_code"]},
                     resolve=lambda r: "0" * 40)


def test_runner_pin_then_unpin(repo):
    """执行方：code 段换成钉的提交、记结果；收尾还原（不留旧 code）。对不上清单报 failed 且已还原。"""
    from guji_manager.jobs import runner as R
    d, k11, _ = repo
    j = object.__new__(R.Job)
    j.dry, j.ws, j.id, j.aid = False, str(d), 1, 1
    j.spec = {"book_code": {"k": 11, "rev": k11}}
    j.evs, j.results, j.lines = [], [], []
    j.ev = lambda msg, **kw: j.evs.append(msg)
    j.db = lambda fn, *a, **kw: j.results.append((a, kw))
    j._w = lambda line: j.lines.append(line)
    j.pin_book_code()
    assert BCP.drift(d / "code", 11) == [] and j.results and k11[:10] in j.evs[0]
    j.unpin_book_code()
    assert _git(d, "status", "--porcelain") == "" and any("还原" in x for x in j.lines)
    j.spec = {"book_code": {"k": 11, "rev": _git(d, "rev-parse", "HEAD")}}
    with pytest.raises(R.StageError):
        j.pin_book_code()
    j.unpin_book_code()
    assert _git(d, "status", "--porcelain") == ""


def test_swap_on_shallow_clone(repo, tmp_path):
    """执行机书仓是浅克隆：按提交号取不到就补全 main 历史再换。"""
    d, k11, _ = repo
    sh = tmp_path / "sh2"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{d}", str(sh)], check=True)
    BCP.swap(sh, k11, 11)
    assert BCP.drift(sh / "code", 11) == []
    BCP.restore(sh)
    assert _git(sh, "status", "--porcelain") == ""
