"""GM3 只读工具（text_crops、frame_char_check、ops/pack_vs_booktext）的本机缓存：总量上限＋磁盘余量保护（12-25，QTW 容器 /tmp/gm3_cache 涨到 12G 写满盘）。

缓存里只有能从中心库重新拉的产物包副本（prod/<库>/<册>/）和页图（pages/*.png），没有未推的结果。
- 缺省缓存目录 ``GM3_CACHE`` 或 /tmp/gm3_cache。
- ``GM3_CACHE_MAX_GB``（缺省 4）：写新东西前，缓存总量超了就先删最久没用的（按目录／文件的最近访问或修改时间），手上这一册（``keep``）不删。
  只留手上这一册：一趟跑很多册时，前面用过的照样能清掉，要用再拉（12-28：整书一趟 keep 住每一册，缓存涨到 23G 写满根盘）。
- ``GM3_CACHE_TTL_DAYS``（缺省 3，0＝不按时间清）：超过这些天没用过的单元，下次写缓存前删掉。
- 缓存目录只放能重拉的东西；不要把 ``GUJI_PRODUCTS_DIR`` 指进来存重算结果，会被清掉。
- ``GM3_CACHE_MIN_FREE_GB``（缺省 3）：缓存所在盘剩余低于它（清完缓存也不够）就不再写缓存，打一行提示、``room()`` 返回 False，调用方当「取不到」处理。
"""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

DEFAULT_ROOT = "/tmp/gm3_cache"
_GB = 1024 ** 3


def cache_root() -> Path:
    return Path(os.environ.get("GM3_CACHE", DEFAULT_ROOT))


def _gb(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    n = 0
    for r, _d, fs in os.walk(p):
        for f in fs:
            try:
                n += os.path.getsize(os.path.join(r, f))
            except OSError:
                pass
    return n


def _units(root: Path) -> list[Path]:
    """可整体删的单元：prod/<库>/<册> 目录、pages 下每个文件。"""
    out: list[Path] = []
    prod = root / "prod"
    if prod.is_dir():
        for ws in prod.iterdir():
            if ws.is_dir():
                out += [d for d in ws.iterdir()]
    pages = root / "pages"
    if pages.is_dir():
        out += [f for f in pages.iterdir() if f.is_file()]
    return out


def _used_at(p: Path) -> float:
    try:
        return p.stat().st_mtime      # 不看 atime：量大小时列一遍目录就会把它刷新；用到时靠 touch 记
    except OSError:
        return 0.0


def trim(root: Path | None = None, *, keep: set | frozenset = frozenset(), max_gb: float | None = None, ttl_days: float | None = None) -> int:
    """过期的、以及总量超上限时最久没用的，先后删掉，``keep`` 里的路径（含其内）不删；返回删掉的字节数。"""
    root = Path(root) if root else cache_root()
    cap = int((max_gb if max_gb is not None else _gb("GM3_CACHE_MAX_GB", 4)) * _GB)
    keep_s = {str(Path(k).resolve()) for k in keep}
    units = [(u, _size(u)) for u in _units(root)]
    total = sum(s for _, s in units)
    freed = 0
    ttl = (ttl_days if ttl_days is not None else _gb("GM3_CACHE_TTL_DAYS", 3)) * 86400
    now = time.time()
    for u, s in sorted(units, key=lambda x: _used_at(x[0])):
        if total <= cap and not (ttl > 0 and now - _used_at(u) > ttl):
            break
        if str(u.resolve()) in keep_s or any(str(u.resolve()).startswith(k + os.sep) or k.startswith(str(u.resolve()) + os.sep) for k in keep_s):
            continue
        try:
            shutil.rmtree(u) if u.is_dir() else u.unlink()
        except OSError:
            continue
        total -= s
        freed += s
    return freed


def touch(p: Path) -> None:
    """用到一个缓存单元时记一下时间（读里面的文件不会更新目录时间，不记会被当成过期）。"""
    try:
        os.utime(p)
    except OSError:
        pass


def require_room(root: Path | None = None, *, keep: set | frozenset = frozenset(), need_gb: float = 0.0) -> None:
    """要拉整册包前调：盘不够就停下报错，不当成「取不到」接着跑。"""
    if not room(root, keep=keep, need_gb=need_gb):
        raise SystemExit("磁盘剩余太少，停下（见上面 [gm3_cache] 提示）；清盘或设 GM3_CACHE 指到有空间的盘")


def room(root: Path | None = None, *, keep: set | frozenset = frozenset(), need_gb: float = 0.0) -> bool:
    """写缓存前调：先按上限清，再看盘余量；余量不够（<MIN_FREE＋need）返回 False 并提示。"""
    root = Path(root) if root else cache_root()
    try:
        root.mkdir(parents=True, exist_ok=True)
        trim(root, keep=keep)
        free = shutil.disk_usage(root).free / _GB
    except OSError:
        return True            # 量不出来不拦（不因为保护代码坏了让工具跑不动）
    if free < _gb("GM3_CACHE_MIN_FREE_GB", 3) + need_gb:
        print(f"[gm3_cache] 磁盘剩余 {free:.1f}G 太少（<{_gb('GM3_CACHE_MIN_FREE_GB', 3)}G），不再写缓存 {root}；清盘或设 GM3_CACHE 指到有空间的盘", file=sys.stderr)
        return False
    return True
