#!/usr/bin/env python3
"""D1 → 书仓 单向同步（1-01 Sheldon「双写」：汉书仍以 D1 为准，书仓是副本）。只读 D1、只推书仓。

用法：d1_to_book_repo.py --ws <工作区> --repo <书仓克隆目录> [--push] [--report out.json]

1. 书仓必须是干净的 main，且自上次「D1→书仓 同步」提交以来没有别的提交（有就停下报错，不覆盖）；
2. 读一次 source_files（本书登记的路径＋sha），与书仓文件 sha 比，只取新增／变了的（D1 里没有的不删）；
3. 只拉这些路径（``guji db pull --only``），以 D1 为准覆盖书仓，提交、推送（不强推）。
没有变化就不拉文件、不提交。退出码：0 成功（含无变化），1 失败（workflow 失败＝看板可见），2 书仓有非同步提交。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SUBJECT = "D1→书仓 同步"
SKIP_PREFIXES = ("feedback/lists/proofing/", "feedback/decisions/")
SKIP_FILES = ("workspace.yaml", ".central.json", ".gitignore")
ATTR = ("Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>\n"
        "Claude-Session: https://claude.ai/code/session_01KMAhhA1z8wAktZn5613QA9")


def git(repo: Path, *a: str, check: bool = True) -> str:
    r = subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(f"✗ git {' '.join(a)}：{r.stderr.strip()[:300]}")
    return r.stdout.strip()


def foreign_commits(repo: Path) -> list[str]:
    """从 HEAD 往回数，到第一个「D1→书仓 同步」提交之前的提交（不是同步产生的）。"""
    out = git(repo, "log", "--format=%H%x09%s", "-n", "200").splitlines()
    res = []
    for line in out:
        h, _, s = line.partition("\t")
        if s.startswith(SUBJECT):
            return res
        res.append(f"{h[:8]} {s[:60]}")
    return res + ["（往回 200 个提交里没找到同步提交）"]


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def registry(ws: str, branch: str) -> dict[str, str]:
    from guji_manager.datastore.d1conn import connect
    conn = connect(branch)
    cur = conn.cursor()
    cur.execute("SELECT src_path, sha256 FROM source_files WHERE ws = ?", (ws,))
    return {p: s for p, s in cur.fetchall()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ws", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--report")
    a = ap.parse_args()
    repo = Path(a.repo).resolve()
    branch = os.environ.get("GUJI_DATA_BRANCH") or "main"
    rep: dict = {"ws": a.ws}

    git(repo, "fetch", "-q", "origin", "main")
    if git(repo, "rev-parse", "--abbrev-ref", "HEAD") != "main":
        git(repo, "checkout", "-q", "main")
    if git(repo, "status", "--porcelain"):
        raise SystemExit("✗ 书仓工作区不干净，停下")
    if git(repo, "rev-parse", "HEAD") != git(repo, "rev-parse", "origin/main"):
        raise SystemExit("✗ 书仓 HEAD 与 origin/main 不一致，停下")
    bad = foreign_commits(repo)
    if bad:
        rep["foreign_commits"] = bad
        print("✗ 书仓有不是同步产生的提交，停下不覆盖：", *bad, sep="\n  ")
        if a.report:
            Path(a.report).write_text(json.dumps(rep, ensure_ascii=False), encoding="utf-8")
        return 2

    reg = registry(a.ws, branch)
    todo = []
    for p, sha in reg.items():
        if p in SKIP_FILES or p.startswith(SKIP_PREFIXES):
            continue
        f = repo / p
        if not f.is_file() or sha_file(f) != sha:
            todo.append(p)
    rep.update(registered=len(reg), changed=len(todo))
    print(f"D1 登记 {len(reg)} 个文件，书仓待同步 {len(todo)} 个")
    if not todo:
        if a.report:
            Path(a.report).write_text(json.dumps(rep, ensure_ascii=False), encoding="utf-8")
        return 0

    home = Path(tempfile.mkdtemp(prefix="d1sync-"))
    os.environ["GUJI_DATA_HOME"] = str(home)
    skel = home / "_skel"
    skel.mkdir()
    y = (repo / "workspace.yaml").read_text(encoding="utf-8").splitlines()
    (skel / "workspace.yaml").write_text("\n".join(l for l in y if not l.startswith("storage:")) + "\n", encoding="utf-8")
    (skel / ".central.json").write_text(json.dumps({"ws": a.ws, "branch": branch}), encoding="utf-8")
    from guji_manager._cv import central_data_dir
    from guji_manager.cli_db import only_workspace
    only_workspace("pull", skel, todo, force=True)
    data = central_data_dir(a.ws, branch)
    done, missing = [], []
    for p in todo:
        src = data / p
        if not src.is_file() or sha_file(src) != reg[p]:
            missing.append(p)
            continue
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, repo / p)
        done.append(p)
    shutil.rmtree(home, ignore_errors=True)
    rep.update(copied=len(done), missing=missing)
    if missing:
        print(f"✗ {len(missing)} 个文件拉回后与 D1 登记的 sha 对不上（如 {missing[:3]}），不提交", file=sys.stderr)
        git(repo, "checkout", "-q", ".")
        git(repo, "clean", "-fdq")
        if a.report:
            Path(a.report).write_text(json.dumps(rep, ensure_ascii=False), encoding="utf-8")
        return 1
    git(repo, "add", "-A")
    if not git(repo, "status", "--porcelain"):
        return 0
    msg = f"{SUBJECT} {len(done)} 个文件\n\n" + "\n".join(done[:30]) + ("\n…" if len(done) > 30 else "") + "\n\n" + ATTR
    git(repo, "-c", "user.name=guji-d1-sync", "-c", "user.email=guji@open-guji.com", "commit", "-q", "-m", msg)
    rep["commit"] = git(repo, "rev-parse", "--short", "HEAD")
    if a.push:
        git(repo, "push", "-q", "origin", "HEAD:main")       # 不强推；被抢先就失败，下一趟再来
        rep["pushed"] = True
    print(json.dumps(rep, ensure_ascii=False))
    if a.report:
        Path(a.report).write_text(json.dumps(rep, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
