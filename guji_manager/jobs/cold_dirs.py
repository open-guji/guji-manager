"""冷启动单留下的 /tmp/guji-cold-* 缓存目录（单上 env 把 GUJI_CACHE_DIR 指过去）：单子成了就清，失败留 48 小时，盘紧时按最旧先清。

12-22：cc-C-3 上 /tmp 的 guji-cold-* 占二十几 G，把盘挤到领单线以下（EXE2 报）。里面是 glyph_pin／glyph_feats／glyph_embs／general_lm
这类能重建的派生缓存，外加几个 json／log。规矩：
- 只清能确认属于已结束单的目录：开跑时 runner 往目录里写 `.guji-job`（单号），清理按单号去任务库问状态；没标记的不碰。
- succeeded → 清；failed／blocked／cancelled → 结束满 48 小时再清（盘紧时不等）；queued／running／问不到 → 不碰。
- 删之前把顶层的 *.json／*.log（≤50 MB）拷到 ~/guji-cold-keep/<目录名>/，不随缓存一起丢。
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

MARK = ".guji-job"
PREFIX = "guji-cold-"
FAIL_KEEP_H = float(os.environ.get("GUJI_COLD_FAIL_KEEP_H") or 48)
#: 盘低于这个数（GiB）就不等 48 小时，也清失败单的目录
PRESSURE_GB = float(os.environ.get("GUJI_COLD_PRESSURE_GB") or 15)
KEEP_MAX_BYTES = 50 * 2**20


def roots() -> list[Path]:
    r = [Path(tempfile.gettempdir())]
    extra = os.environ.get("GUJI_COLD_ROOT")
    if extra:
        r.append(Path(extra))
    return r


def mark(cache_dir: str | os.PathLike, job_id: int, attempt: int | None = None) -> bool:
    """开跑时调：目录名是 guji-cold-* 才写标记（别的目录不归这里管）。"""
    p = Path(cache_dir)
    if not p.name.startswith(PREFIX):
        return False
    p.mkdir(parents=True, exist_ok=True)
    (p / MARK).write_text(json.dumps({"job": job_id, "attempt": attempt,
                                      "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}), encoding="utf-8")
    return True


def _du(p: Path) -> int:
    n = 0
    for root, _d, files in os.walk(p):
        for f in files:
            try:
                n += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return n


def _job_of(d: Path) -> int | None:
    try:
        return int(json.loads((d / MARK).read_text(encoding="utf-8"))["job"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _age_h(ts) -> float | None:
    if not ts:
        return None
    if not isinstance(ts, datetime):
        try:
            ts = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        except ValueError:
            return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - ts).total_seconds() / 3600


def deletable(job: dict | None, pressure: bool = False) -> str | None:
    """这条单的目录能不能清：返回理由（能清）或 None。"""
    if not job:
        return None
    st = job.get("status")
    if st == "succeeded":
        return "单已成功"
    if st in ("failed", "blocked", "cancelled"):
        h = _age_h(job.get("finished_at") or job.get("updated_at"))
        if pressure and h is not None:
            return f"单{st}，盘紧"
        if h is not None and h >= FAIL_KEEP_H:
            return f"单{st}已满 {FAIL_KEEP_H:g} 小时"
    return None


def _keep_logs(d: Path) -> int:
    keep = Path.home() / "guji-cold-keep" / d.name
    n = 0
    for f in d.iterdir():
        if f.is_file() and f.suffix in (".json", ".log") and f.stat().st_size <= KEEP_MAX_BYTES:
            keep.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, keep / f.name)
            n += 1
    return n


_checked: dict[str, float] = {}
CHECK_EVERY_S = 300


#: ~/guji-cold-keep（删冷缓存前拷出的 json／log）：超过这么多天或总量超过这么多 GB 就从最旧的清
KEEP_DAYS = float(os.environ.get("GUJI_COLD_KEEP_DAYS") or 14)
KEEP_MAX_GB = float(os.environ.get("GUJI_COLD_KEEP_MAX_GB") or 2)


def prune_keep(say=print, root: Path | None = None) -> int:
    """给 ~/guji-cold-keep 设上限：超 KEEP_DAYS 天的目录删；剩下的总量超 KEEP_MAX_GB 再从最旧的删。返回删了几个目录。"""
    root = root or (Path.home() / "guji-cold-keep")
    if not root.is_dir() or root.is_symlink():
        return 0
    ds = []
    for d in root.iterdir():
        try:
            if d.is_dir() and not d.is_symlink():
                ds.append((d.stat().st_mtime, d))
        except OSError:
            continue
    ds.sort()
    n, cut = 0, time.time() - KEEP_DAYS * 86400
    left = []
    for m, d in ds:
        if m < cut:
            shutil.rmtree(d, ignore_errors=True)
            n += 1
        else:
            left.append((m, d))
    total = sum(_du(d) for _, d in left)
    for m, d in left:
        if total <= KEEP_MAX_GB * 2**30:
            break
        total -= _du(d)
        shutil.rmtree(d, ignore_errors=True)
        n += 1
    if n:
        say(f"清 ~/guji-cold-keep 里 {n} 个旧目录（留 {KEEP_DAYS:g} 天、≤{KEEP_MAX_GB:g} GB）")
    return n


def drop_own(d: str | os.PathLike | None, job_id: int, say=print) -> int:
    """单子刚结束（不论结果）：删本单自己的冷启动缓存目录，返回释放的字节数（用户 12-22：跑完一张单大部分内容就该删）。
    只删目录名是 guji-cold-*、且 ``.guji-job`` 标的单号就是本单的；顶层 *.json／*.log 先拷到 ~/guji-cold-keep。
    结果和日志尾巴已落库，缓存是 glyph_pin／feats／embs／general_lm 这类可重建的派生物；失败的单再排队就是冷启动重建。"""
    if not d:
        return 0
    p = Path(d)
    if not p.name.startswith(PREFIX) or not p.is_dir() or p.is_symlink() or _job_of(p) != job_id:
        return 0
    try:
        sz = _du(p)
        kept = _keep_logs(p)
        shutil.rmtree(p, ignore_errors=True)
        say(f"单 #{job_id} 结束，清本单冷启动缓存 {p}（{sz / 2**20:.0f} MB" + (f"，json／log {kept} 个拷到 ~/guji-cold-keep/{p.name}" if kept else "") + "）")
        return sz
    except OSError as e:
        say(f"清 {p} 出错（忽略）：{e}")
        return 0


def clean(lookup, say=print, free_gb=None, only_dir=None) -> int:
    """扫 guji-cold-*，按规矩清；返回释放的字节数。lookup(job_id)->job 行 dict 或 None（问不到就不碰）。
    free_gb 给了且低于 PRESSURE_GB 才算盘紧；最旧的先清。"""
    pressure = free_gb is not None and free_gb < PRESSURE_GB
    cands = []
    for r in roots():
        try:
            for d in r.glob(PREFIX + "*"):
                if d.is_dir() and not d.is_symlink() and (only_dir is None or d == Path(only_dir)):
                    cands.append(d)
        except OSError:
            continue
    cands.sort(key=lambda d: d.stat().st_mtime)
    freed = 0
    for d in cands:
        jid = _job_of(d)
        if jid is None:
            continue
        if not pressure and time.time() - _checked.get(str(d), 0) < CHECK_EVERY_S:
            continue                                        # 空闲轮询每轮都过这里：同一目录 5 分钟内不重复问库
        _checked[str(d)] = time.time()
        try:
            why = deletable(lookup(jid), pressure)
        except Exception:  # noqa: BLE001 —— 问不到就不碰
            continue
        if not why:
            continue
        try:
            sz = _du(d)
            kept = _keep_logs(d)
            shutil.rmtree(d, ignore_errors=True)
            freed += sz
            say(f"清冷启动缓存 {d}（#{jid}：{why}，{sz / 2**20:.0f} MB" + (f"，json／log {kept} 个已拷到 ~/guji-cold-keep/{d.name}" if kept else "") + "）")
        except OSError as e:
            say(f"清 {d} 出错（忽略）：{e}")
        if pressure and free_gb is not None and (free_gb + freed / 2**30) >= PRESSURE_GB:
            break
    return freed
