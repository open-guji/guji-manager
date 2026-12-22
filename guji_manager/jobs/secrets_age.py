"""密钥仓（guji-dev-secret）在本机落后 origin/main 多久：领单前自检用，只报落后天数，不碰密文、不打印任何值。

背景（12-22 EXE1 抽测）：执行机的密钥仓克隆在会话分支、没设上游，``git pull --rebase`` 每次失败而报错被丢掉，
机器一直用旧密钥。这里不靠分支上游：直接 ``fetch origin main``，比 HEAD 与 origin/main 的提交时间。
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

WARN_DAYS = 1.0
_CANDIDATES = ("~/guji-dev-secret", "/home/user/guji-dev-secret")


def find_repo() -> Path | None:
    for c in _CANDIDATES:
        p = Path(c).expanduser()
        if (p / ".git").exists() and (p / "gsecrets.py").exists():
            return p
    return None


def _git(repo: Path, *args: str, timeout: int = 30) -> tuple[int, str]:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=timeout, env=env)
        return r.returncode, r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def behind_days(repo: Path | None = None) -> tuple[float | None, str]:
    """（落后天数, 说明）。天数 None＝判不了（没有仓、网络取不到 main、读不到提交时间）；0＝已含 origin/main 最新提交。"""
    repo = repo or find_repo()
    if repo is None:
        return None, "本机没有密钥仓克隆"
    rc, _ = _git(repo, "fetch", "-q", "origin", "main")
    fetched = rc == 0
    rc, tip = _git(repo, "log", "-1", "--format=%ct", "refs/remotes/origin/main")
    if rc or not tip.isdigit():
        return None, "读不到 origin/main（没取成）"
    rc, head = _git(repo, "rev-parse", "HEAD")
    rc2, tip_sha = _git(repo, "rev-parse", "refs/remotes/origin/main")
    if rc or rc2:
        return None, "读不到 HEAD"
    if head == tip_sha:
        return 0.0, "已是 origin/main 最新"
    rc, base = _git(repo, "merge-base", "HEAD", "refs/remotes/origin/main")
    if rc or not base:
        return None, "HEAD 与 origin/main 无共同祖先"
    # 落后 = origin/main 里 HEAD 没有的最早一条提交距现在多久（HEAD 比 main 新或分叉，也只看 main 上它没含的部分）
    rc, first = _git(repo, "log", "--format=%ct", f"{base}..refs/remotes/origin/main")
    times = [int(x) for x in first.split() if x.isdigit()]
    if not times:
        return 0.0, "main 上没有 HEAD 缺的提交"
    import time
    days = (time.time() - min(times)) / 86400
    note = "" if fetched else "（这次没取成，按上次取到的 origin/main 算，可能更落后）"
    return days, f"落后 origin/main {days:.1f} 天{note}"


def hook_warn() -> str | None:
    """/etc/guji_secrets.sh 更新失败时写的 ~/.guji_secrets.warn 最后一行（只有时间和原因，没有值）。"""
    try:
        lines = (Path("~/.guji_secrets.warn").expanduser().read_text(encoding="utf-8").strip().splitlines())
    except OSError:
        return None
    return lines[-1][:200] if lines else None


def warning(repo: Path | None = None) -> str | None:
    """要告警才返回一句话；没问题返回 None。判不了也告警（说明里写原因），因为「静默」正是出事的原因。"""
    days, why = behind_days(repo)
    hw = hook_warn()
    tail = f"；钩子上次警告：{hw}" if hw else ""
    if days is None:
        return f"密钥仓状态判不了：{why}{tail}"
    if days > WARN_DAYS:
        return f"密钥仓落后：{why}（执行机可能在用旧令牌）{tail}"
    return None
