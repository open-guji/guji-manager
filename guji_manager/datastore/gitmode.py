"""书仓为真源的存储模式（git 模式，12-31 Sheldon 定：书仓为真源，D1 只留网站与跨书索引）。

工作区 ``workspace.yaml`` 里有一行 ``storage: git`` 就是 git 模式：

- 数据（books／feedback／review／config／corpus／output/glyph_store）直接放在工作区仓里，**不建** ``.central.json``，
  走 core 的旧布局（路径函数见不到标记就指工作区根）；
- ``guji db pull`` ＝ ``git pull --rebase``；``db push`` ＝ 提交数据目录的改动再 ``git push``（失败重试，
  追加类文件各写入方写自己的分片文件，不会撞行）；``db sync`` ＝ 先 pull 再 push；
- 网站要读写的表（pending_live、text_decision 读者票、web_inbox 等）仍在 D1，由 collect／land-web 照旧读写；
- ``guji db to-git`` 把一个 D1 模式的工作区一次性迁成 git 模式（先拉全、逐文件核对字节、再改 yaml）。

回退：``workspace.yaml`` 去掉 ``storage: git`` 即回 D1 模式（D1 里的旧行迁出后保留只读期，见方案文档）。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .workcopy import SCOPE, WS_YAML

#: 进书仓的数据范围（同 workcopy.SCOPE，字形库账本在 GS 之内）
DATA_SCOPE = SCOPE
#: 单文件上限：GitHub 100MB 硬限，留余量；超了要拆分片
MAX_FILE_BYTES = 90 * 1024 * 1024
_STORAGE_RE = re.compile(r"^storage:\s*git\b", re.M)


class GitModeError(RuntimeError):
    pass


def is_git_mode(ws_dir: Path | str | None) -> bool:
    """``workspace.yaml`` 有 ``storage: git`` 一行（顶格）就是 git 模式。"""
    if ws_dir is None:
        return False
    f = Path(ws_dir) / WS_YAML
    try:
        return bool(_STORAGE_RE.search(f.read_text(encoding="utf-8")))
    except OSError:
        return False


def _git(ws_dir: Path, *args: str, check: bool = True, timeout: int = 900) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", "-C", str(ws_dir), *args], capture_output=True, text=True, timeout=timeout)
    if check and r.returncode != 0:
        raise GitModeError(f"git {' '.join(args[:3])} 失败：{(r.stderr or r.stdout).strip()[:400]}")
    return r


def _scope_args(ws_dir: Path) -> list[str]:
    out = []
    for p in DATA_SCOPE:
        rel = p.rstrip("/")
        if not (Path(ws_dir) / rel).exists():
            continue
        # 整条路径被 .gitignore 挡住的跳过（旧书仓的 .gitignore 有 `output/`），免得 git add 报错
        if subprocess.run(["git", "-C", str(ws_dir), "check-ignore", "-q", rel], capture_output=True).returncode == 0:
            continue
        out.append(rel)
    return out


def _oversize(ws_dir: Path) -> list[tuple[str, int]]:
    out = []
    for rel in _scope_args(ws_dir):
        base = Path(ws_dir) / rel
        files = [base] if base.is_file() else [p for p in base.rglob("*") if p.is_file()]
        for p in files:
            n = p.stat().st_size
            if n > MAX_FILE_BYTES:
                out.append((str(p.relative_to(ws_dir)), n))
    return out


def status(ws_dir: Path) -> dict:
    ws_dir = Path(ws_dir)
    dirty = [l for l in _git(ws_dir, "status", "--porcelain", "--", *(_scope_args(ws_dir) or ["."])).stdout.splitlines() if l.strip()]
    head = _git(ws_dir, "rev-parse", "--short", "HEAD", check=False).stdout.strip()
    return {"mode": "git", "head": head, "changed_files": len(dirty), "sample": dirty[:10]}


def pull(ws_dir: Path) -> dict:
    ws_dir = Path(ws_dir)
    before = _git(ws_dir, "rev-parse", "HEAD", check=False).stdout.strip()
    _git(ws_dir, "pull", "--rebase", "--autostash", "-q")
    after = _git(ws_dir, "rev-parse", "HEAD").stdout.strip()
    return {"mode": "git", "pulled": before != after, "head": after[:10]}


def push(ws_dir: Path, *, dry_run: bool = False, message: str | None = None, retries: int = 4) -> dict:
    ws_dir = Path(ws_dir)
    big = _oversize(ws_dir)
    if big:
        raise GitModeError("单文件超过 90MB，GitHub 推不上去，请按册拆成分片：" + "；".join(f"{p}（{n >> 20}MB）" for p, n in big[:5]))
    scope = _scope_args(ws_dir)
    if not scope:
        return {"mode": "git", "committed": False, "note": "没有数据目录"}
    dirty = _git(ws_dir, "status", "--porcelain", "--", *scope).stdout.splitlines()
    if dry_run:
        return {"mode": "git", "dry_run": True, "changed_files": len(dirty), "sample": dirty[:10]}
    committed = False
    if dirty:
        actor = os.environ.get("GUJI_ACTOR") or os.environ.get("USER") or "guji"
        _git(ws_dir, "add", "-A", "--", *scope)
        msg = message or f"db push（git 模式）：{len(dirty)} 个文件 · {actor} · {time.strftime('%Y-%m-%d %H:%M:%SZ', time.gmtime())}"
        _git(ws_dir, "-c", "user.name=guji-manager", "-c", "user.email=guji-manager@users.noreply.github.com", "commit", "-q", "-m", msg)
        committed = True
    ahead = _git(ws_dir, "rev-list", "--count", "@{u}..HEAD", check=False).stdout.strip()
    last = ""
    for i in range(retries):
        r = _git(ws_dir, "push", "-q", check=False)
        if r.returncode == 0:
            return {"mode": "git", "committed": committed, "pushed": True, "ahead_before": ahead, "head": _git(ws_dir, "rev-parse", "--short", "HEAD").stdout.strip()}
        last = (r.stderr or r.stdout).strip()[:300]
        # 被拒多半是别人先推了：变基后重推（追加类文件各写分片，变基不会冲突）
        rb = _git(ws_dir, "pull", "--rebase", "--autostash", "-q", check=False)
        if rb.returncode != 0:
            _git(ws_dir, "rebase", "--abort", check=False)
            raise GitModeError(f"变基冲突，请人工处理（同一文件被两边改了）：{(rb.stderr or rb.stdout).strip()[:300]}")
        time.sleep(min(2 ** i, 8))
    raise GitModeError(f"推送重试 {retries} 次仍失败：{last}")


def sync(ws_dir: Path, *, dry_run: bool = False) -> dict:
    res = {"pull": pull(ws_dir)}
    res["push"] = push(ws_dir, dry_run=dry_run)
    return res


def _sha(p: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def migrate_from_data_dir(ws_dir: Path, data_dir: Path, *, exclude: tuple[str, ...] = ("feedback/lists/proofing/",)) -> dict:
    """把已拉好的数据目录（D1 模式的本机副本）搬进工作区仓、逐文件核对字节，再在 workspace.yaml 写 ``storage: git``。

    调用方先 ``db pull`` 拉全（含 --exclude 同一组前缀）；这里只搬、核对、改 yaml、不提交不推送。"""
    ws_dir, data_dir = Path(ws_dir), Path(data_dir)
    if not data_dir.is_dir():
        raise GitModeError(f"数据目录不存在：{data_dir}")
    if is_git_mode(ws_dir):
        raise GitModeError("工作区已经是 git 模式")
    n = size = 0
    for top in DATA_SCOPE:
        src = data_dir / top.rstrip("/")
        if not src.exists():
            continue
        files = [src] if src.is_file() else [p for p in src.rglob("*") if p.is_file()]
        for p in files:
            rel = p.relative_to(data_dir).as_posix()
            if any(rel.startswith(x) for x in exclude):
                continue
            dst = ws_dir / rel
            if dst.exists() and _sha(dst) != _sha(p):
                raise GitModeError(f"工作区里已有同名且内容不同的文件，不覆盖：{rel}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
            if _sha(dst) != _sha(p):
                raise GitModeError(f"复制后核对不一致：{rel}")
            n += 1
            size += p.stat().st_size
    gi = ws_dir / ".gitignore"
    if gi.is_file():  # 旧书仓忽略整个 output/，字形库账本在 output/glyph_store/，要让它进 git
        t = gi.read_text(encoding="utf-8")
        if re.search(r"^output/\s*$", t, re.M):
            t = re.sub(r"^output/\s*$", "output/*\n!output/glyph_store/", t, flags=re.M)
            gi.write_text(t, encoding="utf-8")
    marker = ws_dir / ".central.json"
    if marker.exists():
        marker.unlink()
    y = ws_dir / WS_YAML
    text = y.read_text(encoding="utf-8")
    y.write_text(text.rstrip("\n") + "\nstorage: git   # 书仓为真源（12-31）；去掉这行回 D1 模式\n", encoding="utf-8")
    return {"mode": "git", "files": n, "bytes": size}
