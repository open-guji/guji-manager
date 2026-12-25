"""书仓取法（跑批准备与 bench 取资源共用一处，2026-11-29 GM2）。

起因：漢書 #18431 执行机上没有书仓、手动克隆被权限系统拦；史記 #18425 本机书仓 `git fetch origin main` 退出码 0
却停在旧提交（k27），当成最新。两处各自取仓、各自出错，收成这里一套：

- 缺书仓 → 浅克隆 GitHub 上的 main（只用执行机本来就有的凭据，`GIT_TERMINAL_PROMPT=0` 不弹输入）；
- 已有 → 按显式引用 `+refs/heads/main:refs/remotes/origin/main` 取远端 main（不靠仓里配的 fetch 规则）；
- 取完用 `ls-remote` 再问一次远端 main：本地跟踪引用还落后就报错，不拿旧检出冒充最新；问不到（没网）不判；
- 读不了时分清「缺凭据」（私有仓、没权限）与「网络」，报错原样带上 git 的话。

只做 git 取仓，不 reset、不动工作区里的 cache/、products/（reset 仍由准备脚本做）。
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

STALE_TRIES = 3
STALE_WAIT_S = 5
MAIN_REFSPEC = "+refs/heads/main:refs/remotes/origin/main"

#: git 报这些＝读不了这个仓（私有仓没凭据、或没这个仓），换会话重试也一样
_AUTH_ERR = re.compile(r"could not read Username|terminal prompts disabled|Authentication failed|"
                       r"Repository not found|returned error: 40[134]|Permission denied|"
                       r"Invalid username or (password|token)", re.I)


class RepoError(Exception):
    """取书仓失败。`kind`：`auth`（缺凭据／没这个仓）、`net`（网络）、`stale`（取完仍落后远端 main）。"""

    def __init__(self, kind: str, msg: str):
        super().__init__(msg)
        self.kind = kind


def _env() -> dict:
    return {**os.environ, "GIT_TERMINAL_PROMPT": "0"}


def _run(argv: list[str], cwd: Path | None = None, timeout: int = 600) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, env=_env(), timeout=timeout)
    except subprocess.TimeoutExpired as e:
        return subprocess.CompletedProcess(argv, 124, "", f"超时 {timeout}s：{e}")
    except OSError as e:                          # gh／git 没装、不在 PATH（FileNotFoundError）、权限等：当命令失败，不崩调用方
        return subprocess.CompletedProcess(argv, 127, "", f"{argv[0]} 起不来：{e}")


def kind_of(err: str) -> str:
    return "auth" if _AUTH_ERR.search(err or "") else "net"


def url_of(ws_repo: str) -> str:
    return f"https://github.com/{ws_repo}"


def home_dir(ws_repo: str) -> Path:
    """准备脚本用的书仓位置 `~/<仓名>`（同 cv `scripts/rerun_prep.sh` 的 GW1）。"""
    return Path.home() / ws_repo.rsplit("/", 1)[-1]


def remote_main(url: str) -> str | None:
    """远端 main 现在的提交（ls-remote，不下载）。问不到返回 None。"""
    r = _run(["git", "ls-remote", url, "refs/heads/main"], timeout=60)
    out = r.stdout.split()
    return out[0] if r.returncode == 0 and out else None


#: 陈旧锁的最小年龄（秒）：太新的锁可能是刚起的 git，不动
STALE_LOCK_AGE = 120
_LOCK_NAMES = ("shallow.lock", "index.lock", "HEAD.lock", "config.lock", "packed-refs.lock")


def _git_busy(d: Path) -> bool:
    """本机有没有 git 进程在这个仓里干活（扫 /proc，cwd 在仓内或命令行带仓路径）。读不了 /proc 按「在忙」算，不删锁。"""
    root = os.fspath(d.resolve())
    proc = Path("/proc")
    if not proc.is_dir():
        return True
    for p in proc.iterdir():
        if not p.name.isdigit():
            continue
        try:
            comm = (p / "comm").read_text().strip()
            if not comm.startswith("git"):
                continue
            cwd = os.readlink(p / "cwd")
            cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if cwd == root or cwd.startswith(root + os.sep) or root in cmd:
            return True
    return False


def clear_stale_locks(d: Path, min_age: float = STALE_LOCK_AGE) -> list[str]:
    """清 `.git` 下陈旧的锁文件（上次 git 被杀留下的 shallow.lock／index.lock 等，12-20 cc-C-29 前漢書自 12-16 起每单
    「File exists」）：没有 git 进程在这个仓里、锁又老于 ``min_age`` 秒才删。返回删掉的锁文件名。"""
    g = d / ".git"
    locks = [g / n for n in _LOCK_NAMES if (g / n).exists()]
    if not locks or _git_busy(d):
        return []
    import time
    gone = []
    for f in locks:
        try:
            if time.time() - f.stat().st_mtime >= min_age:
                f.unlink()
                gone.append(f.name)
        except OSError:
            continue
    return gone


#: 最近一次 `git fetch` 的命令、退出码和原始输出（只 stderr／stdout 尾部，不含凭据：远端地址里的 token 先遮掉）。
#: 「fetch 成功但 origin/main 仍落后」时写进错误，原来只说「fetch 没拿到新提交」，看不出 git 到底说了什么（EXE1 12-24 #31888）。
LAST_FETCH: list[str] = [""]


def fetch_main(d: Path) -> str:
    """按显式引用取 `d` 的远端 main，返回 `refs/remotes/origin/main` 的提交；取不到抛 RepoError。
    浅克隆的仓照样浅取（`--depth 1`），不把整段历史拉下来。"""
    shallow = (d / ".git" / "shallow").exists()
    argv = ["git", "fetch", "-q"] + (["--depth", "1"] if shallow else []) + ["origin", MAIN_REFSPEC]
    err = ""
    clear_stale_locks(d)
    for _ in range(3):                                   # 网络抖动重试（同准备脚本 ws_fetch）；缺凭据不重试
        r = _run(argv, d)
        raw = re.sub(r"://[^/@\s]+@", "://***@", (r.stderr or r.stdout or "").strip())
        LAST_FETCH[0] = f"git {' '.join(argv[1:])} → 退出码 {r.returncode}，输出：{raw[-300:] or '（空）'}"
        if r.returncode == 0:
            err = ""
            break
        err = (r.stderr or r.stdout).strip()
        if re.search(r"\.lock'?: File exists", err) and clear_stale_locks(d, min_age=0):
            continue                                     # 陈旧锁清掉后立刻重试
        if kind_of(err) == "auth":
            break
    if err:
        k = kind_of(err)
        what = "缺凭据：执行机读不了书仓" if k == "auth" else "网络问题"
        raise RepoError(k, f"取 {d} 的远端 main 失败，{what}：{err[-300:]}")
    return _run(["git", "rev-parse", "refs/remotes/origin/main"], d).stdout.strip()


def check_fresh(d: Path, want: str) -> None:
    """本地跟踪引用 `want` 与远端 main 对一次；落后就抛 RepoError(stale)。问不到远端不判。"""
    url = _run(["git", "remote", "get-url", "origin"], d).stdout.strip()
    # 不只认 https://：云会话执行方的 origin 是会话 git 代理（http://…@127.0.0.1:…/git/<owner>/<仓>），一样能 ls-remote
    # （11-29 #18436 只认 https 时这步被跳过）。本机路径（从别的检出克隆的）不问
    remote = remote_main(url) if "://" in url and not url.startswith("file://") else None
    if remote and want != remote:
        raise RepoError("stale", f"书仓 {d} 的 origin/main {want[:10]} 落后远端 main {remote[:10]}"
                                 f"（fetch 没拿到新提交，查执行机网络／凭据）；最近一次 {LAST_FETCH[0]}")


#: 每次 ensure 成功后刷新的「最近使用」戳（在 .git 里，不进工作树）。runner 空间紧时按它的时间从旧往新清长期不用的书仓检出。
USED_STAMP = "guji-last-used"


def touch_used(d: Path) -> None:
    try:
        (d / ".git" / USED_STAMP).touch()
    except OSError:
        pass


def last_used(d: Path) -> float:
    """书仓最近被用到的时间（戳；没有戳时退回 FETCH_HEAD／index 的修改时间；都没有返回 0）。"""
    for p in (d / ".git" / USED_STAMP, d / ".git" / "FETCH_HEAD", d / ".git" / "index"):
        try:
            return p.stat().st_mtime
        except OSError:
            continue
    return 0.0


def ensure(ws_repo: str, d: Path | None = None) -> tuple[Path, str]:
    """书仓 `ws_repo`（如 `guji-workspace/988g89tszv-han-shu-wen-yuan-ge`）在本机 `d`（缺省 `~/<仓名>`）就位、
    origin/main 是远端最新。返回 (目录, 是 'cloned' 还是 'fetched')。失败抛 RepoError。"""
    d = d or home_dir(ws_repo)
    if (d / ".git").exists():
        # fetch 返回成功但 origin/main 仍落后远端（12-21 cc-B-53 #30146 取汉书书仓一次性出现，手动再 fetch 即好）：
        # 隔几秒重取再对一次，最多 3 轮；网络／凭据错照旧在 fetch_main 里抛，不在这里重试
        for i in range(STALE_TRIES):
            want = fetch_main(d)
            try:
                check_fresh(d, want)
                break
            except RepoError as e:
                if e.kind != "stale" or i == STALE_TRIES - 1:
                    raise
                time.sleep(STALE_WAIT_S * (i + 1))
        touch_used(d)
        return d, "fetched"
    if d.exists() and any(d.iterdir()):
        raise RepoError("net", f"{d} 已存在但不是 git 仓，不覆盖；请执行方看一下这个目录")
    r = _run(["git", "clone", "-q", "--depth", "1", "--branch", "main", url_of(ws_repo), str(d)])
    if r.returncode:
        err = (r.stderr or r.stdout).strip()
        if d.exists() and not any(d.iterdir()):
            d.rmdir()
        k = kind_of(err)
        what = ("缺凭据：执行机读不了书仓（私有仓没给这台机读权限，或仓名不对）" if k == "auth" else "网络问题")
        raise RepoError(k, f"克隆书仓 {ws_repo} 失败，{what}：{err[-300:]}")
    touch_used(d)
    return d, "cloned"


_GH_REPO = re.compile(r"github\.com[:/]+(guji-workspace/[^/\s]+?)(?:\.git)?/?$")


class AmbiguousRepo(Exception):
    """按书 ID 找到不止一个书仓。`names` 是候选（`guji-workspace/<仓名>`）。"""

    def __init__(self, book_id: str, names: list[str]):
        super().__init__(f"书 {book_id} 找到多个候选：{'、'.join(names)}")
        self.names = names


def discover(book_id: str, home: Path | None = None) -> str | None:
    """按书 ID 找书仓 `guji-workspace/<仓名>`，给 `job submit` 在 `WS_REPOS` 没登记时补 `ws_repo` 用（GM1 12-06）。

    起因：`WS_REPOS` 手工登记，16 天内补登 5 次（全唐文、汉书、朱楓林集、脉经、两部迁出），老总仓兜底去掉后漏登记＝找不到仓。
    顺序：①本机 `~/<书ID>-*` 里已有的书仓，读它的 origin；②`gh` 在 guji-workspace 组织下按书 ID 搜仓名。
    唯一命中返回仓名；没有返回 None；有多个抛 `AmbiguousRepo`（带候选名）。gh 没装、问不到当没有。"""
    home = home or Path.home()
    hit = []
    for d in sorted(home.glob(f"{book_id}-*")):
        if not (d / ".git").exists():
            continue
        r = _run(["git", "remote", "get-url", "origin"], cwd=d, timeout=20)
        m = _GH_REPO.search((r.stdout or "").strip()) if r.returncode == 0 else None
        if m and m.group(1).split("/", 1)[1].startswith(f"{book_id}-"):
            hit.append(m.group(1))
    hit = sorted(set(hit))
    if len(hit) == 1:
        return hit[0]
    if hit:
        raise AmbiguousRepo(book_id, hit)
    r = _run(["gh", "api", f"search/repositories?q=org:guji-workspace+{book_id}+in:name", "-q", ".items[].name"], timeout=60)
    names = sorted({f"guji-workspace/{n}" for n in (r.stdout or "").split()
                    if r.returncode == 0 and (n == book_id or n.startswith(f"{book_id}-"))})
    if len(names) > 1:
        raise AmbiguousRepo(book_id, names)
    return names[0] if names else None
