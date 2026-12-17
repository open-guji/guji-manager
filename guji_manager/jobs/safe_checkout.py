"""git checkout 遇「未跟踪文件会被覆盖」时自动让路（CV0 11-27 采纳的执行方建议）。

执行机的 cv 检出（/opt/guji-cv-seed）里常有未跟踪文件：比如 v0.7 起 models/、fonts/ 不进仓、从 R2 取回，
切到仍跟踪这些路径的版本（或新提交开始跟踪某个文件）时 checkout 报
「The following untracked working tree files would be overwritten by checkout」，整张单准备失败。

做法（三条，各有测试）：
1. 只处理 checkout 报出的那几个冲突文件：先按原样 checkout，失败时从报错里取文件清单；
   清单里每条都得是仓内、确实未跟踪、确实存在的路径，否则一个都不动、照原错失败。不整仓 clean。
2. 先带时间戳备份到工作区外（缺省 ~/.guji-jobs/checkout-bak/<UTC 时间>-<pid>/<仓名>/<原相对路径>），再从仓里移走，然后重试 checkout。
3. 日志里记下备份路径（返回值和 say 回调都带）。

runner 自更新（执行方 cv 检出 `merge --ff-only origin/dev`、退一步 `checkout --detach origin/dev`）也走 `run`，
同一套规则（11-27 worker-24 被未跟踪 config/groups/wu/rules.yaml 挡住自更新、每 10 分钟退出一次）。

命令行（准备脚本 rerun_prep.sh 也用同一套规则，见 cv scripts/rerun_prep.sh 的 safe_checkout）：
    python -m guji_manager.jobs.safe_checkout <仓目录> <ref>
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from ..util import vcs

#: git 的说法：文件挡路（overwritten）、目录里的未跟踪文件会被删（removed）；checkout 和 merge（runner 自更新的 ff）各一套
_HEADS = tuple(f"untracked working tree files would be {how} by {op}"
               for op in ("checkout", "merge") for how in ("overwritten", "removed"))
#: 已跟踪文件有本地改动挡路（12-17 EXE2：#27864 等 char_decide_reasons.py 冲突中断准备）。执行机检出里的改动多是
#: 上一次切版本被整机冻结／杀掉切到一半留下的，不是有人要留的东西：备份（文件＋diff）后还原成 HEAD 再切
_DIRTY_HEADS = tuple(f"your local changes to the following files would be overwritten by {op}"
                     for op in ("checkout", "merge"))


def backup_root() -> Path:
    """备份根目录：工作区外。可用 GUJI_CHECKOUT_BAK 改。"""
    env = os.environ.get("GUJI_CHECKOUT_BAK")
    if env:
        return Path(env)
    home = Path(os.environ.get("GUJI_JOBS_HOME", str(Path.home() / ".guji-jobs")))
    return home / "checkout-bak"


def conflict_paths(err: str, heads: tuple[str, ...] = _HEADS) -> list[str]:
    """从 checkout 报错里取「未跟踪文件会被覆盖／删除」那几条路径（git 用 tab 缩进逐行列出）。没有这类报错回空。"""
    out: list[str] = []
    grab = False
    for line in err.splitlines():
        low = line.lower()
        if any(h in low for h in heads):
            grab = True
            continue
        if grab:
            if line.startswith("\t"):
                p = line.strip()
                if p and p not in out:
                    out.append(p)
            else:
                grab = False
    return out


def _git(repo: Path, *args: str, timeout: int = 600) -> subprocess.CompletedProcess:
    return vcs.git(repo, *args, check=False, timeout=timeout)      # 加固（LC_ALL=C 等）就是 util.vcs 的缺省


def _is_tracked(repo: Path, rel: str) -> bool:
    return _git(repo, "ls-files", "--error-unmatch", "--", rel).returncode == 0


def _safe_rel(repo: Path, rel: str) -> bool:
    """仓内的相对路径（不带 ..、不是绝对路径、带引号的怪名字不认），且实际存在。"""
    if not rel or rel.startswith(("/", '"')) or ".." in Path(rel).parts or rel == ".git" or rel.startswith(".git/"):
        return False
    p = repo / rel
    try:
        p.resolve().relative_to(repo.resolve())
    except ValueError:
        return False
    return p.exists() or p.is_symlink()


class CheckoutError(RuntimeError):
    pass


def _bak_dir(repo: Path) -> Path:
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{os.getpid()}"
    d = backup_root() / stamp / repo.resolve().name
    if d.resolve().is_relative_to(repo.resolve()):
        raise CheckoutError(f"备份目录 {d} 在仓 {repo} 里面，不处理")
    return d


def _restore_dirty(repo: Path, rels: list[str], say=print) -> Path:
    """git 报出的那几个**已跟踪且有本地改动**的文件：复制原样＋整仓 diff 备份到工作区外，再把这几个还原成 HEAD。
    清单里有仓外、未跟踪或怪路径 → 一个都不动，抛错。返回备份目录。"""
    bad = [x for x in rels if not _safe_rel(repo, x) or not _is_tracked(repo, x)]
    if bad:
        raise CheckoutError(f"本地改动冲突里有不能自动处理的路径 {bad[:5]}，未动任何文件")
    dest = _bak_dir(repo)
    dest.mkdir(parents=True, exist_ok=True)
    diff = _git(repo, "diff", "HEAD", "--", *rels)
    (dest / "local-changes.diff").write_text(diff.stdout or "", encoding="utf-8")
    for rel in rels:
        dst = dest / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if (repo / rel).is_file():
            shutil.copy2(str(repo / rel), str(dst))
    r = _git(repo, "checkout", "-q", "HEAD", "--", *rels)
    if r.returncode != 0:
        raise CheckoutError(f"还原本地改动失败（备份在 {dest}）：" + ((r.stderr or "") + (r.stdout or "")).strip()[-400:])
    say(f"[safe_checkout] {repo} 有 {len(rels)} 个已跟踪文件带本地改动挡路（多是上次切版本被打断留下的），"
        f"已备份到 {dest}（含 local-changes.diff）并还原：" + "，".join(rels[:10]) + ("…" if len(rels) > 10 else ""))
    return dest


def clean_tracked(repo: str | Path, *, say=print) -> Path | None:
    """检出里已跟踪文件有任何本地改动（不含未跟踪文件）→ 备份后整体还原成 HEAD；干净回 None。
    切完版本再调一次：切到一半被打断留下的半新半旧文件，checkout 不一定报冲突（HEAD 已是目标、只是文件没写完）。"""
    repo = Path(repo)
    r = _git(repo, "diff", "--name-only", "HEAD")
    if r.returncode != 0:
        return None
    rels = [x for x in (r.stdout or "").splitlines() if x.strip()]
    if not rels:
        return None
    return _restore_dirty(repo, rels, say)


def run(repo: str | Path, args: list[str] | tuple[str, ...], *, label: str | None = None, say=print,
        timeout: int = 600) -> list[Path]:
    """git <args>（checkout 或 merge）；遇未跟踪文件冲突时备份、移走报出的那几个文件后重试一次。
    返回备份到的路径（没冲突回空）。最终失败抛 CheckoutError（带 git 原话）。"""
    repo = Path(repo)
    args = list(args)
    label = label or " ".join(a for a in args if a != "-q")
    r = _git(repo, *args, timeout=timeout)
    if r.returncode == 0:
        return []
    err = (r.stderr or "") + (r.stdout or "")
    dirty = conflict_paths(err, _DIRTY_HEADS)
    if dirty:
        _restore_dirty(repo, dirty, say)
        r = _git(repo, *args, timeout=timeout)
        if r.returncode == 0:
            return []
        err = (r.stderr or "") + (r.stdout or "")
    rels = conflict_paths(err)
    if not rels:
        raise CheckoutError(err.strip()[-800:])
    bad = [x for x in rels if not _safe_rel(repo, x) or _is_tracked(repo, x)]
    if bad:     # 清单里有说不清的路径：一个都不动，照原错失败
        raise CheckoutError(f"未跟踪文件冲突里有不能自动处理的路径 {bad[:5]}，未动任何文件：{err.strip()[-600:]}")
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{os.getpid()}"
    dest_root = backup_root() / stamp / repo.resolve().name
    if dest_root.resolve().is_relative_to(repo.resolve()):
        raise CheckoutError(f"备份目录 {dest_root} 在仓 {repo} 里面，不处理")
    moved: list[Path] = []
    for rel in rels:
        dst = dest_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(repo / rel), str(dst))      # 备份即移走：原文件留在工作区外，可原样放回
        moved.append(dst)
    say(f"[safe_checkout] {repo} {label} 遇 {len(rels)} 个未跟踪文件冲突，已备份到 {dest_root} 后移走："
        + "，".join(rels[:10]) + ("…" if len(rels) > 10 else ""))
    r = _git(repo, *args, timeout=timeout)
    if r.returncode != 0:
        raise CheckoutError(f"移走冲突文件（备份在 {dest_root}）后 {label} 仍失败："
                            + ((r.stderr or "") + (r.stdout or "")).strip()[-600:])
    return moved


def checkout(repo: str | Path, ref: str, *, extra: tuple[str, ...] = ("-q",), say=print, timeout: int = 600) -> list[Path]:
    """git checkout <extra> <ref>，未跟踪文件冲突自动让路（见 `run`）。"""
    return run(repo, ["checkout", *extra, ref], label=f"切 {ref}", say=say, timeout=timeout)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("用法：python -m guji_manager.jobs.safe_checkout <仓目录> <ref>", file=sys.stderr)
        return 2
    try:
        checkout(argv[0], argv[1], say=lambda m: print(m, file=sys.stderr))
    except CheckoutError as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
