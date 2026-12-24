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


# ---------------------------------------------------------------- 取最新密钥并重新导出（12-24，方案 A 第一步）

def _classify_git_err(err: str) -> str:
    e = (err or "").lower()
    if any(k in e for k in ("could not resolve", "connection", "timed out", "network is unreachable", "unable to access")):
        return "没网或连不上 GitHub"
    if any(k in e for k in ("authentication", "403", "401", "denied", "terminal prompts disabled", "repository not found")):
        return "没权限读密钥仓"
    if "couldn't find remote ref" in e or "invalid refspec" in e:
        return "远端没有 main 分支"
    return "fetch 失败（原因不明）"


def refresh_env(repo: Path | None = None) -> dict:
    """领单前取一次密钥仓最新 origin/main，解密后把环境变量导进**本进程**（子进程继承）；不改密钥仓的工作分支、不推任何东西，
    全程不打印值、不回传值。返回 {"ok", "sha", "owner", "why"}：``owner`` 是 GUJI_OWNER_IDS 现在有没有。
    取不到时 ``why`` 写清是没网、没权限、分支问题还是解密失败。第一版只告警不拒单（调用方负责）。"""
    import shutil
    import tempfile

    def owner() -> bool:
        return bool(os.environ.get("GUJI_OWNER_IDS", "").strip())

    repo = repo or find_repo()
    if repo is None:
        return {"ok": False, "sha": None, "owner": owner(), "why": "本机没有密钥仓克隆"}
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        r = subprocess.run(["git", "-C", str(repo), "fetch", "-q", "origin", "main"], capture_output=True, text=True, timeout=60, env=env)
    except (OSError, subprocess.SubprocessError) as e:
        return {"ok": False, "sha": None, "owner": owner(), "why": f"fetch 没跑成（{type(e).__name__}）"}
    why_fetch = "" if r.returncode == 0 else _classify_git_err(r.stderr)
    rc, sha = _git(repo, "rev-parse", "refs/remotes/origin/main")
    if rc or not sha:
        return {"ok": False, "sha": None, "owner": owner(), "why": why_fetch or "本地没有 origin/main"}
    tmp = tempfile.mkdtemp(prefix="guji-secret-")
    try:
        a = subprocess.Popen(["git", "-C", str(repo), "archive", "refs/remotes/origin/main"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        t = subprocess.run(["tar", "-x", "-C", tmp], stdin=a.stdout, capture_output=True, timeout=60)
        a.stdout.close()
        a.wait(timeout=60)
        if a.returncode or t.returncode:
            return {"ok": False, "sha": sha[:7], "owner": owner(), "why": "解出 origin/main 失败"}
        try:
            out = subprocess.run(["python3", str(Path(tmp) / "gsecrets.py"), "export", "--format", "env"],
                                 capture_output=True, text=True, timeout=120, env=os.environ.copy())
        except (OSError, subprocess.SubprocessError) as e:
            return {"ok": False, "sha": sha[:7], "owner": owner(), "why": f"解密没跑成（{type(e).__name__}）"}
        if out.returncode:
            return {"ok": False, "sha": sha[:7], "owner": owner(), "why": "解密失败（私钥不对或缺 age）"}
        n = 0
        for line in out.stdout.splitlines():
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if k and k.replace("_", "").isalnum():
                    os.environ[k] = v
                    n += 1
        try:                                  # 本进程里读过名单的缓存作废，下一次用到按新环境读
            from .. import owner_ids as _o
            _o._load.cache_clear()
        except Exception:  # noqa: BLE001
            pass
        return {"ok": True, "sha": sha[:7], "owner": owner(), "why": why_fetch, "n": n}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def refresh_note(res: dict) -> str:
    """心跳用的一句话（不含值）：密钥仓提交号、名单有无；失败写原因。"""
    ow = "有" if res.get("owner") else "无"
    if res.get("ok"):
        return f"密钥{res.get('sha')} 名单{ow}" + (f"（fetch 有问题：{res['why']}）" if res.get("why") else "")
    return f"密钥刷新失败：{res.get('why')}；名单{ow}" + (f"（本地 {res['sha']}）" if res.get("sha") else "")
