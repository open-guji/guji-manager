"""测试里当场 ``git init`` 的小仓：跑 git、写文件并提交。"""
from __future__ import annotations

import subprocess
from pathlib import Path


def git(repo, *args: str) -> str:
    """在 ``repo`` 里跑 ``git *args``，返回去掉首尾空白的 stdout；失败抛 CalledProcessError（带 stderr）。"""
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, files: dict[str, bytes | str | None], msg: str) -> str:
    """把 ``files``（相对路径 → 内容；bytes 原样写、str 按 UTF-8 写、None 删文件）写进 ``repo`` 并提交，返回新 HEAD。"""
    repo = Path(repo)
    for rel, data in files.items():
        p = repo / rel
        if data is None:
            p.unlink(missing_ok=True)
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            p.write_text(data, encoding="utf-8")
        else:
            p.write_bytes(data)
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")
