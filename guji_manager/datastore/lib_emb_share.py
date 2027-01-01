"""整库嵌入缓存跨执行机共用（CV0 2027-01-01，方案 Doc「整库嵌入缓存跨执行机共用：方案」）。

cv `clustering.lib_emb_cache` 的逐行缓存文件（``<tag>.npz``；tag 已含权重、嵌入代码、torch、CPU 指令集、批大小）
在执行机之间共用：本机没有时经中心库 Worker ``GET /v1/cache/lib_emb/<ws>/<tag>`` 取，新算的行超过 1% 时 ``PUT`` 回去。
存在私有桶 guji-cache-private（Worker 绑定 CACHE_PRIV），没有删除口；清理用 ``guji cache lib-emb ls`` 只列不删。

**缺省关**：设 ``GUJI_LIB_EMB_SHARE=1`` 才注册（建桶、部署 Worker、两机逐位比对都过了再改缺省）。
取不到、推不上一律不挡，cv 照常现算；键相同即内容相同，取不取只影响快慢，不影响产物。
"""
from __future__ import annotations

import hashlib
import os
import re
import urllib.parse
from pathlib import Path

ENV = "GUJI_LIB_EMB_SHARE"
_NAME_RE = re.compile(r"^([0-9a-f]{12,64})\.npz$")
STATS = {"get": 0, "hit": 0, "put": 0, "error": 0}


def enabled() -> bool:
    return os.environ.get(ENV, "0") in ("1", "true", "yes", "on")


def _tag(name: str) -> str | None:
    m = _NAME_RE.match(name)
    return m.group(1) if m else None


def _src():
    from .._cv import WorkerSource
    return WorkerSource(branch="main")


def _ws() -> str:
    from .packs import _ws_name
    return _ws_name()


def _path(ws: str, tag: str) -> str:
    return f"/v1/cache/lib_emb/{urllib.parse.quote(ws)}/{tag}"


def remote_get(name: str, dest: Path, *, src=None, ws: str | None = None) -> bool:
    tag = _tag(name)
    if tag is None:
        return False
    STATS["get"] += 1
    try:
        data = (src or _src())._call("GET", _path(ws or _ws(), tag), raw=True)
    except Exception as e:  # noqa: BLE001 —— 404（还没人存）、503（桶没绑）、网络错：都照常现算
        if "404" not in str(e):
            STATS["error"] += 1
        return False
    Path(dest).write_bytes(data)
    STATS["hit"] += 1
    return True


def remote_put(name: str, path: Path, rows: int, *, src=None, ws: str | None = None) -> None:
    tag = _tag(name)
    if tag is None:
        return
    data = Path(path).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    try:
        (src or _src())._call("PUT", _path(ws or _ws(), tag), query={"sha256": sha, "rows": str(int(rows))}, data=data)
        STATS["put"] += 1
    except Exception:  # noqa: BLE001 —— 推不上只是下次别的机器再算
        STATS["error"] += 1


def install() -> bool:
    """设了 ``GUJI_LIB_EMB_SHARE=1`` 且 cv 有挂钩时注册；返回是否注册了。"""
    if not enabled():
        return False
    try:
        from .._cv import clustering_lib_emb_cache as L
    except Exception:  # noqa: BLE001 —— cv 太旧（没有这个模块）
        return False
    if not hasattr(L, "REMOTE_GET"):
        return False
    try:
        ws = _ws()
    except BaseException:  # noqa: BLE001 —— 认不出工作区就不共用
        return False
    L.REMOTE_GET = lambda name, dest: remote_get(name, dest, ws=ws)
    L.REMOTE_PUT = lambda name, path, rows: remote_put(name, path, rows, ws=ws)
    return True


def list_remote(prefix: str = "", *, src=None) -> list[dict]:
    """``guji cache lib-emb ls``：列出（只读）。"""
    q = {"prefix": prefix} if prefix else None
    return list(((src or _src())._call("GET", "/v1/cache/lib_emb", query=q) or {}).get("items") or [])


def stale(items: list[dict], *, now, keep: int = 2, days: int = 30) -> list[dict]:
    """清理候选（只列不删）：每个工作区按上传时间留最近 ``keep`` 份，其余里超过 ``days`` 天没推过的。"""
    from datetime import datetime, timedelta
    by: dict[str, list[dict]] = {}
    for it in items:
        by.setdefault(str(it.get("key", "")).split("/", 1)[0], []).append(it)
    out = []
    cut = now - timedelta(days=days)
    for _ws_, xs in by.items():
        xs = sorted(xs, key=lambda x: str(x.get("uploaded") or ""), reverse=True)
        for it in xs[keep:]:
            try:
                t = datetime.fromisoformat(str(it.get("uploaded")).replace("Z", "+00:00"))
            except ValueError:
                continue
            if t < cut:
                out.append(it)
    return out
