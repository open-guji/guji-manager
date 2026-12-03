"""单子钉书仓书级代码 `code/` 的旧版（spec `book_code`，2026-12-02 GM2，CV0 定）。

## 为什么

执行方每张单的准备段都把书仓 reset 到 origin/main，`code/` 一定是 main 上的最新 k<N>；册 yaml 钉的
`code: 11` 只决定 cv 起跑前拿哪份清单（`code/releases/k11.json`）来比，比不上就报代码漂移拒跑。
老 main 包（如全唐文 001–009：cv 0.7.104＋k11）要按原配置补几页，书仓 code/ 已升 k13（要 cv ≥0.9.2），
又不能带 `GUJI_CODE_DRIFT=warn` 硬跑。

## 做法

* 交单（`guji job submit --book-code k11[@<书仓提交>]`）：没写提交时，在本机书仓里沿 `code/` 的提交历史从新往旧找
  第一个与 k11 清单逐文件一致的提交（`resolve_rev`），写进 spec `book_code: {"k": 11, "rev": <40 位>}`（进指纹）。
* 执行方（`runner`）：准备段之后 `swap` —— 取那个提交（浅克隆按提交号浅取），只把 `code/` 整个目录换成那个提交里的样子
  （多出来的删掉，`git restore --source`），再按 k<N> 清单逐文件核一遍（同 cv `core/book_code.drift`，*.md 不算），
  不一致不跑。单子收尾（成功、失败都）`restore` 回 HEAD，不把旧 code 留在执行机工作区；下一张单的准备段本来也会 reset。
  只换 `code/`，册 yaml、原图等其余文件仍取 main。
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

CODE_DIR = "code"
RELEASES = "releases"
DOC_SUFFIX = ".md"
_HEX40 = re.compile(r"^[0-9a-f]{40}$")


class PinError(RuntimeError):
    pass


def parse(v: str) -> tuple[int, str | None]:
    """`k11`／`11`／`k11@<提交>` → (11, 提交或 None)。"""
    m = re.fullmatch(r"\s*k?(\d+)(?:@([0-9a-fA-F]{7,40}))?\s*", str(v or ""))
    if not m or int(m.group(1)) < 1:
        raise PinError(f"--book-code 写成 k<N> 或 k<N>@<书仓提交>（现在是 {v!r}）")
    return int(m.group(1)), (m.group(2).lower() if m.group(2) else None)


def _git(repo: Path, *args: str, check: bool = True, text: bool = True, inp=None, timeout: int = 600):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=text, input=inp, timeout=timeout)
    if check and r.returncode:
        err = r.stderr if text else r.stderr.decode("utf-8", "replace")
        raise PinError(f"git {' '.join(args[:3])} 失败：{err.strip()[-300:]}")
    return r


def _counted(rel: str) -> bool:
    """进清单比对的文件（相对 code/）：去掉 releases/、隐藏文件、__pycache__、*.pyc/*.pyo，再去掉说明文档 *.md（同 cv drift）。"""
    parts = rel.split("/")
    if parts[0] == RELEASES or any(s.startswith(".") or s == "__pycache__" for s in parts):
        return False
    return not rel.endswith((".pyc", ".pyo", DOC_SUFFIX))


def want_table(release: dict) -> dict[str, str]:
    return {k: v for k, v in (release.get("files") or {}).items() if not k.endswith(DOC_SUFFIX)}


def dir_table(root: Path) -> dict[str, str]:
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            if _counted(rel):
                out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def drift(root: Path, n: int) -> list[str]:
    """工作副本 `root`（＝code/）与 k<N> 清单的差异，空＝一致。"""
    p = root / RELEASES / f"k{n}.json"
    if not p.is_file():
        return [f"没有清单 {RELEASES}/k{n}.json"]
    want, have = want_table(json.loads(p.read_text(encoding="utf-8"))), dir_table(root)
    out = [f"改了 {k}" for k in sorted(want) if k in have and have[k] != want[k]]
    out += [f"少了 {k}" for k in sorted(want) if k not in have]
    out += [f"多了 {k}" for k in sorted(have) if k not in want]
    return out


def _toplevel_rel(ws: Path) -> tuple[Path, str]:
    """(仓根, code/ 相对仓根的路径)。工作区可能就是仓根（各书自己一个仓），也可能是旧总仓里的子目录。"""
    top = Path(_git(ws, "rev-parse", "--show-toplevel").stdout.strip())
    rel = (Path(ws).resolve() / CODE_DIR).relative_to(top.resolve()).as_posix()
    return top, rel


def _tree_table(top: Path, commit: str, rel: str) -> dict[str, str]:
    """提交 `commit` 里 `rel`（code/）下各文件的 sha256（按清单口径过滤）。"""
    ls = _git(top, "ls-tree", "-r", commit, "--", rel + "/").stdout
    ents = []
    for line in ls.splitlines():
        meta, path = line.split("\t", 1)
        _mode, typ, oid = meta.split()
        sub = path[len(rel) + 1:]
        if typ == "blob" and _counted(sub):
            ents.append((sub, oid))
    if not ents:
        return {}
    out = _git(top, "cat-file", "--batch", text=False, inp="".join(f"{o}\n" for _s, o in ents).encode()).stdout
    table, i = {}, 0
    for sub, _oid in ents:
        j = out.index(b"\n", i)
        size = int(out[i:j].split()[2])
        body = out[j + 1:j + 1 + size]
        table[sub] = hashlib.sha256(body).hexdigest()
        i = j + 1 + size + 1
    return table


def resolve_rev(ws: Path, n: int) -> str:
    """本机书仓里 `code/` 与 k<N> 清单逐文件一致的最新提交（40 位）。浅克隆、找不到都抛 PinError。"""
    top, rel = _toplevel_rel(ws)
    if (top / ".git" / "shallow").exists():
        raise PinError(f"本机书仓 {top} 是浅克隆，找不到 k{n} 时的提交：先 git -C {top} fetch --unshallow，"
                       f"或直接写 --book-code k{n}@<书仓提交>")
    r = _git(top, "show", f"HEAD:{rel}/{RELEASES}/k{n}.json", check=False)
    if r.returncode:
        raise PinError(f"本机书仓 {top} 的 HEAD 没有 {rel}/{RELEASES}/k{n}.json（先 git pull，或核 k 号）")
    want = want_table(json.loads(r.stdout))
    for c in _git(top, "log", "--format=%H", "HEAD", "--", rel).stdout.split():
        if _tree_table(top, c, rel) == want:
            return c
    raise PinError(f"本机书仓 {top} 的 {rel}/ 历史里没有哪个提交与 k{n} 清单一致；请直接写 --book-code k{n}@<书仓提交>")


def full_rev(ws: Path, rev: str) -> str:
    """短提交号在本机书仓里展开成 40 位；本身 40 位直接用。"""
    if _HEX40.match(rev):
        return rev
    top, _rel = _toplevel_rel(ws)
    r = _git(top, "rev-parse", "--verify", "-q", f"{rev}^{{commit}}", check=False)
    if r.returncode or not _HEX40.match(r.stdout.strip()):
        raise PinError(f"本机书仓 {top} 认不出提交 {rev}：写 40 位提交号")
    return r.stdout.strip()


def swap(ws: Path, rev: str, n: int) -> str:
    """执行方：把工作区 `code/` 换成书仓提交 `rev` 里的样子，并核与 k<N> 清单一致。返回一句说明；不一致抛 PinError（已还原）。"""
    top, rel = _toplevel_rel(ws)
    if _git(top, "cat-file", "-e", f"{rev}^{{commit}}", check=False).returncode:
        shallow = (top / ".git" / "shallow").exists()
        r = _git(top, "fetch", "-q", *(["--depth", "1"] if shallow else []), "origin", rev, check=False)
        if r.returncode and shallow:            # 远端不收按提交号取（代理／旧服务端）：退回把 main 历史补全
            _git(top, "fetch", "-q", "--unshallow", "origin", "+refs/heads/main:refs/remotes/origin/main")
        elif r.returncode:
            raise PinError(f"取书仓提交 {rev[:10]} 失败：{r.stderr.strip()[-300:]}")
        if _git(top, "cat-file", "-e", f"{rev}^{{commit}}", check=False).returncode:
            raise PinError(f"书仓里没有提交 {rev[:10]}（不在 main 历史上？）")
    _git(top, "restore", f"--source={rev}", "--staged", "--worktree", "--", rel)
    bad = drift(Path(ws) / CODE_DIR, n)
    if bad:
        restore(ws)
        raise PinError(f"code/ 换成书仓提交 {rev[:10]} 后与 k{n} 清单不一致：{'；'.join(bad[:5])}{' …' if len(bad) > 5 else ''}")
    return f"书级代码 code/ 已换成书仓提交 {rev[:10]}（与 k{n} 清单一致）"


def restore(ws: Path) -> None:
    """把 `code/` 还原成 HEAD（不动工作区其余文件）。"""
    top, rel = _toplevel_rel(ws)
    _git(top, "restore", "--source=HEAD", "--staged", "--worktree", "--", rel)
