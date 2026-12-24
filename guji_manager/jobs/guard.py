"""执行方守护：执行方没在跑就起一个（自动恢复），会话醒着时才领新单（CV0 12-17，EXE2 报 cc-C 频繁失联）。

云端执行会话（cc-<账号>-N）一轮对话结束后约 3 分钟整机冻结，后台执行方跟着停：心跳断、租约过期、单退回排队，
下一台再从准备段从头来（12-16 后汉书 #27871 失联 7 次后记失败，#27891/#27902/#27904 取消）。
领单后中位约 5 分钟就断，多是「刚被唤醒→领单→本轮结束→冻结」。这里补三件：

1. ``ensure``：本机没有执行方（``~/.guji-jobs/worker.lock`` 没人持有）就按常驻参数起一个（setsid、脱离会话、日志接
   ``worker.log``）；有就不动。会话被唤醒后跑一次即可恢复，不用人记启动命令。
2. ``guard``：前台守着（缺省 9.5 分钟，留在单次命令 10 分钟上限内），每 20 秒刷新 ``guard.stamp``、每分钟查一次执行方，
   死了就重起，并把 worker.log 新增的要紧行打出来。会话每轮唤醒都跑它，等于「本轮不结束、机器不冻结」。
3. 「有人守才领新单」：本机用过 ``guard``（``guard.stamp`` 在）以后，执行方只在 stamp 新鲜（缺省 120 秒内）时领新单。
   本轮守护结束 → stamp 变旧 → 不再领新单，免得领了就被冻结；手上的单照跑（冻结醒来续跑见 runner ``Job._try_resume``）。
   没用过 guard 的机器不受影响。不想要了：删 ``~/.guji-jobs/guard.stamp``，或设 ``GUJI_JOBS_REQUIRE_GUARD=0``。

命令：``guji_jobs guard [--minutes 9.5] [--idle 1440]``；``guji_jobs guard --ensure-only``（只起不守，立即返回）。
"""
from __future__ import annotations

import fcntl
import os
import subprocess
import sys
import time
from pathlib import Path

#: guard.stamp 多久以内算「有人守着」
GUARD_FRESH_S = int(os.environ.get("GUJI_JOBS_GUARD_FRESH_S") or 120)
STAMP_EVERY_S = 20
CHECK_EVERY_S = 60
#: worker.log 里这些字样的新行在守护时打出来（领单、结果、失联、续跑、不领单原因）
_KEYS = ("领到 #", " → ", "续跑", "不领", "上线", "退出", "失联", "收回", "暂停", "出错", "Traceback")


def home() -> Path:
    return Path(os.environ.get("GUJI_JOBS_HOME", str(Path.home() / ".guji-jobs")))


def stamp_path() -> Path:
    return home() / "guard.stamp"


def touch_stamp() -> None:
    p = stamp_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"{time.time():.0f} pid {os.getpid()}\n", encoding="utf-8")
    except OSError:
        pass


def expire_stamp() -> None:
    """本轮守护收工：立刻把 stamp 改成「已过期」（不删：删了等于没用过 guard，反而放开领单）。
    12-22 #31036：stamp 收工后还有 120 秒有效期，机器在这段里又领了单，会话已收工、容器被回收，单失联。"""
    p = stamp_path()
    try:
        old = time.time() - GUARD_FRESH_S - 60
        if p.exists():
            os.utime(p, (old, old))
    except OSError:
        pass


#: 缺省不要求 stamp（改执行机领单行为，用户还没答复，12-24 GM2 改成缺省关）。要开：GUJI_JOBS_REQUIRE_STAMP='^cc-C-\d+$'（EXE2 12-24 核：cc-C 自领机 16 台都用 guji_jobs guard；派单机用 run-one，不进领单循环的 guard 检查）
DEFAULT_REQUIRE_STAMP = ""


def must_have_stamp(worker: str | None) -> bool:
    """这台机器没有 stamp 也要拦吗：``GUJI_JOBS_REQUIRE_STAMP`` 是匹配执行方名的正则（如 ``^cc-C-\\d+$``，只管 cc-C 会话守着的自领机；
    派单机 cc-B、常驻服务器 srv- 不受影响）；没设或空串＝关（缺省关，用户答复前不改）。
    12-23 EXE2：cc-C-4 前台守用自己写的 sleep 循环、从没用过 guard，没 stamp 就放开领单，守约收工后照样领单被回收（#31036、#31077）。"""
    pat = os.environ.get("GUJI_JOBS_REQUIRE_STAMP")
    pat = DEFAULT_REQUIRE_STAMP if pat is None else pat.strip()      # 12-24：缺省只管 cc-C 自领机；显式设成空串才关
    if not pat or not worker:
        return False
    import re
    try:
        return re.search(pat, worker) is not None
    except re.error:
        return False


def stamp_pid_alive(text: str) -> bool:
    """stamp 里写着守护进程的 pid（``<秒> pid <N>``）：该进程还在才算有人守着。SIGKILL 接不到、stamp 又没过期时用它兜底
    （13:18Z cc-C-14：guard 被杀后 stamp 还新鲜约 120 秒，期间领了 #31773）。读不出 pid 的旧格式按「在」处理。
    pid 被别的进程复用的概率很小，不再看命令行。"""
    import re
    m = re.search(r"\bpid\s+(\d+)", text or "")
    if not m:
        return True
    pid = int(m.group(1))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True            # PermissionError：进程在，只是不是我们的
    return True


def guard_ok(now: float | None = None, worker: str | None = None) -> tuple[bool, str]:
    """能不能领新单：没用过 guard（没有 stamp）或关了要求 → 能（``GUJI_JOBS_REQUIRE_STAMP`` 命中本执行方名时没有 stamp 也不能）；
    stamp 新鲜 → 能；否则不能，带原因。"""
    if (os.environ.get("GUJI_JOBS_REQUIRE_GUARD") or "").strip().lower() in ("0", "false", "no", "off"):
        return True, ""
    p = stamp_path()
    try:
        age = (now or time.time()) - p.stat().st_mtime
    except FileNotFoundError:
        if must_have_stamp(worker):
            return False, (f"没有 guard.stamp：本机（{worker}）是会话守着的自领机，没人用 guji_jobs guard 守着就不领新单，"
                           f"免得守约收工后领了单被回收；会话里跑 guji_jobs guard 即恢复（不要这条规矩：unset GUJI_JOBS_REQUIRE_STAMP）")
        return True, ""
    except OSError:
        return True, ""
    if age <= GUARD_FRESH_S:
        try:
            txt = p.read_text(encoding="utf-8")
        except OSError:
            txt = ""
        if not stamp_pid_alive(txt):
            return False, ("guard 进程已不在（stamp 还新鲜但守护被杀），不领新单；"
                           "会话醒来跑 guji_jobs guard 即恢复")
        return True, ""
    return False, (f"会话没在守着（guard 已停 {age / 60:.0f} 分钟），不领新单，免得领了就被冻结；"
                   f"会话醒来跑 guji_jobs guard 即恢复（不要这条规矩：删 {p}）")


def worker_alive() -> bool:
    """本机有没有执行方：worker.lock 被别的进程持有＝有。"""
    lock = home() / "worker.lock"
    if not lock.exists():
        return False
    try:
        with lock.open("a") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return True
            fcntl.flock(f, fcntl.LOCK_UN)
            return False
    except OSError:
        return False


def worker_argv(idle_minutes: float) -> list[str]:
    return [sys.executable, "-m", "guji_manager.jobs", "work", "--idle", f"{idle_minutes:g}"]


def ensure(idle_minutes: float = 1440, say=print) -> str:
    """没有执行方就起一个，返回 started／running。环境（令牌、GUJI_JOBS_WHO）沿用调用方的。"""
    if worker_alive():
        return "running"
    if not os.environ.get("GUJI_JOBS_WHO"):
        raise SystemExit("缺 GUJI_JOBS_WHO（执行方名字，如 cc-C-7）：先按执行机手册载入环境再起")
    h = home()
    h.mkdir(parents=True, exist_ok=True)
    log = (h / "worker.log").open("a", encoding="utf-8")
    log.write(f"[guard] {time.strftime('%Y-%m-%d %H:%M:%S %Z')} 本机没有执行方，自动起一个：{' '.join(worker_argv(idle_minutes))}\n")
    log.flush()
    subprocess.Popen(worker_argv(idle_minutes), stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                     cwd=str(Path.home()), start_new_session=True, close_fds=True)
    log.close()
    for _ in range(30):                     # 等它拿到锁（导入要几秒）
        time.sleep(1)
        if worker_alive():
            break
    say("执行方没在跑，已自动起一个" + ("" if worker_alive() else "（30 秒内还没拿到锁，看 worker.log）"))
    return "started"


def _tail_new(path: Path, pos: int) -> tuple[list[str], int]:
    try:
        with path.open("rb") as f:
            f.seek(0, 2)
            end = f.tell()
            if end < pos:                   # 被截断（日志轮转）
                pos = 0
            f.seek(pos)
            data = f.read(min(end - pos, 2_000_000))
            return data.decode("utf-8", "replace").splitlines(), pos + len(data)
    except OSError:
        return [], pos


def guard(minutes: float = 9.5, idle_minutes: float = 1440, say=print) -> int:
    """前台守护 ``minutes`` 分钟：刷新 stamp、执行方死了就重起、打出 worker.log 要紧的新行。返回重起次数。
    收到 SIGTERM／SIGINT 也走收工（stamp 立刻过期）：外层超时用 SIGTERM 杀 guard 时 finally 本来不跑（12-24 cc-C-14）。"""
    import signal
    import threading
    old_handlers = {}

    def _stop(signum, _frame):
        expire_stamp()
        raise SystemExit(128 + signum)

    if threading.current_thread() is threading.main_thread():
        for sg in (signal.SIGTERM, signal.SIGINT):
            try:
                old_handlers[sg] = signal.signal(sg, _stop)
            except (ValueError, OSError):
                pass
    try:
        touch_stamp()
        restarts = 1 if ensure(idle_minutes, say) == "started" else 0
        log = home() / "worker.log"
        try:
            pos = log.stat().st_size
        except OSError:
            pos = 0
        end = time.time() + minutes * 60
        last_check = time.time()
        while time.time() < end:
            time.sleep(min(STAMP_EVERY_S, max(0.0, end - time.time())))
            touch_stamp()
            lines, pos = _tail_new(log, pos)
            for ln in lines:
                if any(k in ln for k in _KEYS):
                    say(ln[:300])
            if time.time() - last_check >= CHECK_EVERY_S:
                last_check = time.time()
                if not worker_alive():
                    say("执行方没了，重起")
                    if ensure(idle_minutes, say) == "started":
                        restarts += 1
    finally:
        expire_stamp()                  # 正常收工、异常、被打断都立刻让 stamp 失效，不留 120 秒空档
        for sg, h in old_handlers.items():
            try:
                signal.signal(sg, h)
            except (ValueError, OSError):
                pass
    say(f"守护 {minutes:g} 分钟结束（执行方{'在' if worker_alive() else '不在'}，重起 {restarts} 次）；"
        f"下一轮唤醒再跑 guji_jobs guard")
    return restarts
