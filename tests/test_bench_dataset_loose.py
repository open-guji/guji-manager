"""bench 只认 open-guji-dataset 里冻结（已提交）的金标：本机没提交的改动、未跟踪文件、不是 git 仓都算「不冻结」（用户 11-29）。"""
from __future__ import annotations

import subprocess
from pathlib import Path

from guji_manager.bench import resources as R


def _git(d: Path, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=d, check=True, capture_output=True)


def test_dataset_loose(tmp_path):
    ds = tmp_path / "ds"
    assert R.dataset_loose(tmp_path) and "不是 git 仓" in R.dataset_loose(tmp_path)[0]
    (ds / "a" / "bk").mkdir(parents=True)
    (ds / "b").mkdir()
    (ds / "a" / "bk" / "items.jsonl").write_text("{}\n")
    (ds / "b" / "x.jsonl").write_text("{}\n")
    _git(ds, "init", "-q")
    _git(ds, "add", "-A")
    _git(ds, "commit", "-qm", "init")
    assert R.dataset_loose(ds, ["a/bk"]) == []
    (ds / "b" / "x.jsonl").write_text("{1}\n")              # 别的分片改了：不影响这次要的
    assert R.dataset_loose(ds, ["a/bk"]) == []
    (ds / "a" / "bk" / "items.jsonl").write_text("{2}\n")   # 已跟踪文件改了（首行开头是空格状态位）
    (ds / "a" / "bk" / "new.jsonl").write_text("{}\n")      # 本机临时文件
    assert R.dataset_loose(ds, ["a/bk"]) == ["a/bk/items.jsonl", "a/bk/new.jsonl"]
    assert "b/x.jsonl" in R.dataset_loose(ds, [])           # 没给分片：整仓查
