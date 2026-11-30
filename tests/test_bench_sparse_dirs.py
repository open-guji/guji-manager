"""bench 自动取测试集仓：金标登记成单个文件时稀疏检出取所在目录（#18598 bottom-border）。"""
import subprocess
from pathlib import Path

from guji_manager.bench import resources as R


def test_sparse_dirs_file_gold_uses_parent():
    assert R._sparse_dirs(["border-detection/bottom-offset/frozen_current.jsonl"]) == \
        ["border-detection/bottom-offset", "guards"]


def test_sparse_dirs_dirs_unchanged_and_dedup():
    assert R._sparse_dirs(["cut-bench/shiji/", "cut-bench/shiji", "", "a/b.json"]) == ["a", "cut-bench/shiji", "guards"]


def test_sparse_dirs_top_level_file_dropped():
    assert R._sparse_dirs(["top.jsonl"]) == ["guards"]


def test_sparse_checkout_accepts_file_gold(tmp_path, monkeypatch):
    """真 git：本地造一个测试集仓，金标是文件，稀疏克隆不再报 not a directory。"""
    src = tmp_path / "src"
    f = src / "border-detection" / "bottom-offset" / "frozen_current.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text("{}\n")
    (src / "guards").mkdir()
    (src / "guards" / "g.yaml").write_text("a: 1\n")
    (src / "other").mkdir()
    (src / "other" / "x.txt").write_text("x")
    g = lambda *a: subprocess.run(["git", *a], cwd=src, check=True, capture_output=True)
    g("init", "-q", "-b", "main")
    g("add", ".")
    g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i")
    monkeypatch.setattr(R, "DATASET_REPO", src.as_uri())
    d = R._sparse_dataset(tmp_path / "cache", ["border-detection/bottom-offset/frozen_current.jsonl"])
    assert (d / "border-detection/bottom-offset/frozen_current.jsonl").exists()
    assert (d / "guards/g.yaml").exists()
    assert not (d / "other").exists()
    # 再取一次（已有缓存走 add 分支）不报错
    R._sparse_dataset(tmp_path / "cache", ["border-detection/bottom-offset/frozen_current.jsonl", "other/x.txt"])
    assert (d / "other/x.txt").exists()
