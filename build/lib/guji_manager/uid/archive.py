"""字格身份账归档：把本地账文件（gzip）存进 Worker 的私有 R2（``/v1/archive/uid/<书ID>/<文件名>``，只 main 令牌，只增不改）。

用途：①压缩（``guji uid compact``）之前把原账整本存一份，压缩后要找老行就从这里取；②册整理完以后的冷存。
按**书 ID** 分目录（不按库里的工作区名，siku-zongmu 记成 96mid1ogzk，同 ``audit.WS_BOOK_ID``）。
文件名 ``<册>.<UTC 时间>.<标签>.jsonl.gz``。恢复：``guji uid restore``。
"""
from __future__ import annotations

import gzip
import hashlib
import os
import time
from pathlib import Path

from .audit import book_id_of


def _src():
    from ..datastore.packs import _client
    return _client()


def ws_id() -> str:
    """当前工作区 id（GUJI_WORKSPACE 目录名或 workspace.yaml 的 id）。"""
    w = os.environ.get("GUJI_WORKSPACE")
    if not w:
        raise SystemExit("要给 -w <工作区>（或设 GUJI_WORKSPACE）")
    p = Path(w) / "workspace.yaml"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.startswith("id:"):
                return line.split(":", 1)[1].strip()
    return Path(w).name


def book_id(ws: str) -> str:
    b = book_id_of(ws)
    if not b:
        raise SystemExit(f"工作区 {ws!r} 认不出书 ID（audit.WS_BOOK_ID 里没有，也不是 10 位书 ID）")
    return b


def put(ws: str, book: str, path: Path, label: str = "pre-compact", *, src=None) -> dict:
    """本地账文件整本 gzip 后存档；返回 {key, bytes, sha256(gz), name, raw_sha256}。存完回读核 sha。"""
    raw = Path(path).read_bytes()
    gz = gzip.compress(raw, 6, mtime=0)
    name = f"{book}.{time.strftime('%Y%m%dT%H%MZ', time.gmtime())}.{label}.jsonl.gz"
    src = src or _src()
    bid = book_id(ws)
    r = src._call("PUT", f"/v1/archive/uid/{bid}/{name}", data=gz, content_type="application/gzip")
    want = hashlib.sha256(gz).hexdigest()
    if r.get("sha256") != want:
        raise RuntimeError(f"归档 {name} 的 sha 对不上：服务端 {r.get('sha256')} 本地 {want}")
    back = src._call("GET", f"/v1/archive/uid/{bid}/{name}", raw=True)
    if hashlib.sha256(back).hexdigest() != want:
        raise RuntimeError(f"归档 {name} 回读 sha 对不上")
    return {"key": r["key"], "name": name, "bytes": len(gz), "sha256": want, "raw_sha256": hashlib.sha256(raw).hexdigest()}


def listing(ws: str, *, src=None) -> list[str]:
    return (src or _src())._call("GET", f"/v1/archive/uid/{book_id(ws)}")["files"]


def get(ws: str, name: str, *, src=None) -> bytes:
    """取回并解压：原账字节。"""
    return gzip.decompress((src or _src())._call("GET", f"/v1/archive/uid/{book_id(ws)}/{name}", raw=True))
