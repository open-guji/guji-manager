"""tools/dianjiao 下的名单、表和小模块怎么取（叶子模块，不导入 manager 其他模块）。

背景（12-25，SGW 查出）：安装包（wheel）和旧 seed 检出里没有 tools/dianjiao，读不到就当空表＝拦截等于没开。
做法同 land_stop：
- 缺省（``auto``）：读哪个文件就取 manager dev 上的最新版（逐个文件，5 分钟内复用）；dev 上没有这个文件（404）＝本来就没有，用本机的或当没有；
  联网失败用本机检出里的；本机也没有 tools/dianjiao 这个目录＝**拒**（抛 ``TablesUnavailable``，不当空表）。名单随 dev 走，加一行不用发版。
- ``GUJI_AI_HOLD_TABLES=local``：只用本机检出里的（测试、没网的开发机；本机没有目录仍然拒）。
- ``GUJI_AI_HOLD_TABLES=off``：不管名单在不在（仅测试／明确关；读不到当空）。
调用方：``ai_hold_dir.read_text(常量路径)`` 或 ``ai_hold_dir.resolve(路径)``；路径不在 tools/dianjiao 下（测试里换过的）原样用。
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

REPO = "open-guji/guji-manager"
REF = "dev"
TOOLS = Path(__file__).resolve().parent.parent / "tools" / "dianjiao"
LOCAL = TOOLS / "ai_hold"
TTL = 300
_cache: dict = {}
_ABSENT = object()


class TablesUnavailable(RuntimeError):
    """名单读不到（安装包／旧 seed 里没有，联网也取不到）：不当空表，调用方一律不落、不入库、不放行。"""


def mode() -> str:
    v = os.environ.get("GUJI_AI_HOLD_TABLES", "").strip().lower()
    return v if v in ("local", "off") else "auto"


def _cache_dir() -> Path:
    return Path(os.environ.get("GUJI_AI_HOLD_CACHE") or Path(tempfile.gettempdir()) / "guji-aihold-cache")


def _fetch(rel: str):
    """取 dev 上 tools/dianjiao/<rel>。→ 本地缓存路径 / _ABSENT（dev 上没有）/ None（取不到）。"""
    now = time.time()
    c = _cache.get(rel)
    if c and now - c[0] < TTL:
        return c[1]
    dst = _cache_dir() / rel
    try:
        r = subprocess.run(["gh", "api", f"repos/{REPO}/contents/tools/dianjiao/{quote(rel)}?ref={REF}",
                            "-H", "Accept: application/vnd.github.raw"], capture_output=True, timeout=60)
    except Exception:  # noqa: BLE001
        return None
    if r.returncode:
        err = r.stderr.decode("utf-8", "replace")
        out = _ABSENT if ("404" in err or "Not Found" in err) else None
        if out is _ABSENT:
            _cache[rel] = (now, out)
        return out
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f"{dst.name}.{os.getpid()}.part")
    tmp.write_bytes(r.stdout)
    tmp.replace(dst)
    _cache[rel] = (now, dst)
    return dst


def resolve(path: Path, fetch: bool = True) -> Path:
    """tools/dianjiao 下的路径 → 现行版本的路径；不在其下（测试替换过）原样返回。
    拿不到又没有本机目录抛 TablesUnavailable。文件本来就没有＝返回一个不存在的路径（读时 OSError，调用方原有的「没有这张表」处理）。"""
    p = Path(path)
    try:
        rel = p.relative_to(TOOLS).as_posix()
    except ValueError:
        return p
    m = mode()
    if m == "off":
        return p
    if m == "auto" and fetch and not rel.endswith(".py"):     # .py 小模块读自己旁边的数据目录，不能只取一个文件：只认本机检出的
        got = _fetch(rel)
        if got is not None and got is not _ABSENT:
            return got
        if got is _ABSENT:
            return p
    if TOOLS.is_dir():
        return p
    raise TablesUnavailable(f"取不到 tools/dianjiao/{rel}（本机没有 tools/dianjiao、联网也取不到 dev 的）：不当空表，这一步不做")


def read_text(path: Path, encoding: str = "utf-8") -> str:
    return resolve(path).read_text(encoding=encoding)


def require() -> None:
    """入口处先问一句：拿不到名单就抛 TablesUnavailable。"""
    resolve(LOCAL / "暂不落AI批次.tsv")


def table_dir() -> Path | None:
    """ai_hold 名单目录（删行闸用）；拿不到＝None。auto 下取暂不落AI批次.tsv 后以缓存目录为准。"""
    e = os.environ.get("GUJI_AI_HOLD_DIR")
    if e:
        return Path(e)
    try:
        q = resolve(LOCAL / "暂不落AI批次.tsv")
    except TablesUnavailable:
        return None
    return q.parent if q.exists() else (LOCAL if TOOLS.is_dir() else None)
