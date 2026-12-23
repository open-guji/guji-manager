"""本机资源密采样日志：整机重启前最后几分钟的内存／盘／压力数字落盘，重启后读回并报给任务库。

背景（12-22 #30966，cc-B-13）：心跳每 60 秒才采一次、只进任务库；重启前约 2 分钟没有数字，分不清是内存冲高还是平台回收。
这里另开守护线程每 ``RES_LOG_S``（缺省 20）秒采一次，追加一行 JSON 写到 ``HOME/res-log.jsonl`` 并 fsync；
下一次开机后第一张单读出「上一次开机」的最后几行（开机号不同才算）连同内核 OOM 计数、开机原因线索一起记进事件。
日志只留最近 ``KEEP_LINES`` 行。读不到的项一律省略，采样失败不影响跑单。
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path

RES_LOG_S = float(os.environ.get("GUJI_JOBS_RES_LOG_S") or 20)
KEEP_LINES = 3000


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def boot_id() -> str | None:
    return _read("/proc/sys/kernel/random/boot_id")


def _cg_events() -> dict:
    """cgroup 内存事件计数（oom、oom_kill、high、max）；v1 读不到就空。"""
    out: dict = {}
    for base in ("/sys/fs/cgroup/memory.events", "/sys/fs/cgroup/memory/memory.oom_control"):
        raw = _read(base)
        if raw:
            for ln in raw.splitlines():
                p = ln.split()
                if len(p) == 2 and p[1].isdigit() and p[0] in ("oom", "oom_kill", "high", "max", "under_oom"):
                    out[p[0]] = int(p[1])
            break
    return out


def _psi() -> dict:
    """内存压力（PSI some/full avg10）；没有就空。"""
    out: dict = {}
    raw = _read("/proc/pressure/memory")
    for ln in (raw or "").splitlines():
        p = ln.split()
        if p and p[0] in ("some", "full"):
            for kv in p[1:]:
                if kv.startswith("avg10="):
                    out[p[0]] = float(kv[6:])
    return out


def _top_rss(n: int = 3) -> list:
    """本机 RSS 最大的 n 个进程（MB、名字）；扫 /proc，失败的进程跳过。"""
    rows = []
    try:
        for d in os.scandir("/proc"):
            if not d.name.isdigit():
                continue
            try:
                st = Path(d.path, "status").read_text()
            except OSError:
                continue
            name = rss = None
            for ln in st.splitlines():
                if ln.startswith("Name:"):
                    name = ln.split(None, 1)[1].strip()
                elif ln.startswith("VmRSS:"):
                    rss = int(ln.split()[1]) // 1024
            if name and rss:
                rows.append((rss, name, int(d.name)))
    except OSError:
        return []
    rows.sort(reverse=True)
    return [{"mb": r, "name": nm, "pid": pid} for r, nm, pid in rows[:n]]


def sample(resources: dict, job: int | None = None, stage: str | None = None) -> dict:
    rec = {"t": round(time.time(), 1), "boot": boot_id(), "job": job, "stage": stage, **resources}
    la = _read("/proc/loadavg")
    if la:
        rec["load1"] = float(la.split()[0])
    for k, v in (("cg", _cg_events()), ("psi", _psi()), ("top", _top_rss())):
        if v:
            rec[k] = v
    return rec


def append(path: Path, rec: dict) -> None:
    """追加一行并 fsync（整机掉电／重启时已写的行要在盘上）；行数过多时留尾部。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())
    try:
        if path.stat().st_size > KEEP_LINES * 400:
            lines = path.read_text(encoding="utf-8").splitlines()[-KEEP_LINES:]
            tmp = path.with_suffix(".tmp")
            tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
            os.replace(tmp, path)
    except OSError:
        pass


class Sampler:
    """跑单期间的密采样线程（守护）。``read`` 取资源 dict，``info`` 取 (job, stage)。"""

    def __init__(self, path: Path, read, info=lambda: (None, None), every: float | None = None):
        self.path, self.read, self.info = Path(path), read, info
        self.every = every if every is not None else RES_LOG_S
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> "Sampler":
        self._t.start()
        return self

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while True:
            try:
                job, stage = self.info()
                append(self.path, sample(self.read(), job, stage))
            except Exception:  # noqa: BLE001 —— 只是观测
                pass
            if self._stop.wait(self.every):
                return


def last_boot_tail(path: Path, n: int = 8, cur_boot: str | None = None) -> dict | None:
    """日志里不属于本次开机的最后 n 行（开机号不同才算上一次开机）；没有／读不到 → None。"""
    try:
        recs = [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines()[-400:] if x.strip()]
    except (OSError, ValueError):
        return None
    cur = cur_boot if cur_boot is not None else boot_id()
    prev = [r for r in recs if r.get("boot") and r.get("boot") != cur]
    if not prev:
        return None
    b = prev[-1]["boot"]
    run = [r for r in prev if r["boot"] == b]
    return {"boot": b, "n": len(run), "first_t": run[0]["t"], "last_t": run[-1]["t"], "tail": run[-n:]}


def kernel_hint(timeout: int = 8) -> str | None:
    """上次开机的内核日志里与内存／关机有关的几行（journalctl -b -1，没有就 None）；机上读不到的由 Ops 看平台事件。"""
    try:
        r = subprocess.run(["journalctl", "-k", "-b", "-1", "--no-pager", "-n", "400"], capture_output=True,
                           text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    keys = ("out of memory", "oom", "killed process", "shutdown", "reboot", "panic", "hung task", "watchdog")
    hit = [ln[-200:] for ln in r.stdout.splitlines() if any(k in ln.lower() for k in keys)]
    return "\n".join(hit[-6:]) or "（内核日志里没有 OOM／关机相关行）"


def wait_gap_text(wait_log: Path, tail: dict) -> str:
    """上次开机最后一次 run-one-wait 的开始／返回离最后采样多久；落在两次 wait 之间（最后一条是 end）还是正在 wait 里（最后一条是 start）。"""
    try:
        recs = [json.loads(x) for x in Path(wait_log).read_text(encoding="utf-8").splitlines()[-200:] if x.strip()]
    except (OSError, ValueError):
        return "无 wait 记录"
    prev = [r for r in recs if r.get("boot") == tail["boot"]]
    if not prev:
        return "无 wait 记录"
    last = prev[-1]
    d = round(tail["last_t"] - last["t"])
    gaps = [r["gap_s"] for r in prev if r.get("gap_s") is not None]
    where = "两次 wait 之间（会话空档）" if last["what"] == "end" else "正在 wait 里"
    starts = [r for r in prev if r["what"] == "start"]
    since = f"，距最近一次发起 {round(tail['last_t'] - starts[-1]['t'])} 秒" if starts else ""
    return f"最后采样时{where}（最后一条 wait {last['what']} 在采样前 {d} 秒{since}）；该次开机内 wait 间隔 最长 {max(gaps, default='-')} 秒、共 {len(gaps)} 次"


def summarize(tail: dict) -> str:
    last = tail["tail"][-1]
    ago = ""
    gap = time.time() - tail["last_t"]
    if gap > 0:
        ago = f"，距现在 {int(gap // 60)} 分钟"
    low = min((r.get("mem_avail_mb") for r in tail["tail"] if r.get("mem_avail_mb") is not None), default=None)
    hi = max((r.get("cg_mem_mb") for r in tail["tail"] if r.get("cg_mem_mb") is not None), default=None)
    t = time.strftime("%m-%d %H:%M:%S", time.gmtime(tail["last_t"]))
    return (f"上次开机最后采样 {t}Z（共 {tail['n']} 行{ago}）：单 #{last.get('job')} 阶段 {last.get('stage')}，"
            f"可用内存 {last.get('mem_avail_mb')} MB（末 {len(tail['tail'])} 行最低 {low}），cgroup {last.get('cg_mem_mb')} MB（最高 {hi}），"
            f"盘余 {last.get('disk_free_gb')} GB，load {last.get('load1')}，cg 事件 {last.get('cg')}，内存压力 {last.get('psi')}，"
            f"最大进程 {last.get('top')}")
