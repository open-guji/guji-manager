"""切点判官结果缓存随册存 R2（2026-12-08，CV0；用户 12-08 决策卡选「放 R2 共用」）。

cv `seg/cut_select.py` 把 U-Net 判官对每个窗口的结果按**窗口内容**存在 `<缓存根>/_judge/<权重指纹目录>/<xx>/<哈希>.npz`
（cv #1173），命中与现算逐字节相同。原来只在同一台机器上命中；执行机每单新容器，近 7 天 row_segment 跑过的页
约 76% 是同册重跑，判官又是 row_segment 九成的时间。这里把一册用到的判官结果打成一个 tar 存 R2，
下一单开跑前整册取回。键按内容算，取到旧的、别册的都只是多几个不命中，不会让产物不同。

键 ``judge/<ws>/<册>/<权重指纹目录>/<UTC 时刻>``（经 ``packs.push_file`` 按 64 MB 分段，``manifest.json`` 记各段 sha256），
一册每个权重指纹只留最新一份：存新的之后删同目录下更早的。

取（``pull_book``，``guji cache pull-judge``）：只取本单这一册；本段不含 row_segment 不取（CLI ``--range``）。
每个权重指纹目录一次 LIST 找最新一份；本机上次取过同一份且文件都在就不再 GET，否则取（manifest＋若干 64 MB 段，
一册一单通常 2–10 次 GET；R2 读次数见 A30 12-08 提醒与 12-07 blob 771 万次 GET 事故），核 sha256 后解进缓存
（已有的文件不动），在 ``_judge/.pull-<ws>-<册>.json`` 记下取回时刻、取回的文件名与那份的时刻键。

存（``push_book``，``guji cache push-judge``）：本单新算出的窗口（取回清单里没有、且修改时刻不早于取回时刻）
有一个以上才存；存的内容＝取回的 ∪ 本单碰过的（命中会 ``os.utime``，新算的是新写的）。别册留在同一缓存根里的不带。
"""
from __future__ import annotations

import io
import json
import os
import re
import tarfile
import tempfile
import time
from pathlib import Path

PREFIX = "judge"
_FP_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")
_NAME_OK = re.compile(r"^[0-9a-f]{2}/[0-9a-f]{32}\.npz$")
_STAMP_RE = re.compile(r"^\d{8}T\d{6}Z$")


def judge_root() -> Path:
    from .._cv import cache_root
    return cache_root() / "_judge"


def _marker(root: Path, ws: str, book: str) -> Path:
    return root / f".pull-{ws}-{book}.json"


def _files(d: Path) -> dict[str, Path]:
    """`<权重指纹目录>` 下的缓存文件：相对名 → 路径（只认 `<xx>/<32 位十六进制>.npz`，临时文件不算）。"""
    out = {}
    if not d.is_dir():
        return out
    for sub in d.iterdir():
        if not sub.is_dir() or len(sub.name) != 2:
            continue
        for f in sub.iterdir():
            rel = f"{sub.name}/{f.name}"
            if _NAME_OK.match(rel) and f.is_file():
                out[rel] = f
    return out


def _latest(src, ws: str, book: str) -> dict[str, list[str]]:
    """{权重指纹目录: [时刻…]（新到旧）}：R2 上这册已有的判官包。"""
    from .packs import _bucket
    pre = f"{PREFIX}/{ws}/{book}/"
    rows = src._call("GET", "/v1/packs", query={"bucket": _bucket(src), "prefix": pre})["packs"]
    got: dict[str, set] = {}
    for r in rows:
        parts = r["key"][len(pre):].split("/")
        if len(parts) == 3 and parts[2] == "manifest.json" and _FP_OK.match(parts[0]) and _STAMP_RE.match(parts[1]):
            got.setdefault(parts[0], set()).add(parts[1])
    return {fp: sorted(v, reverse=True) for fp, v in got.items()}


def build_tar(files: dict[str, Path], dest: Path) -> int:
    """按名字排好写一个不压缩的 tar（npz 本身已压），返回文件数。"""
    with tarfile.open(dest, mode="w", format=tarfile.PAX_FORMAT) as tf:
        for rel in sorted(files):
            data = files[rel].read_bytes()
            ti = tarfile.TarInfo(rel)
            ti.size, ti.mtime, ti.mode = len(data), 0, 0o644
            tf.addfile(ti, io.BytesIO(data))
    return len(files)


def unpack(tar_path: Path, d: Path) -> tuple[list[str], int]:
    """解进 `d`：名字不合规、非普通文件就整包不认（抛）；已有的文件不覆盖。返回 (包里的名字, 新写的个数)。"""
    with tarfile.open(tar_path, mode="r:") as tf:
        members = tf.getmembers()
        for m in members:
            if not m.isfile() or not _NAME_OK.match(m.name):
                raise ValueError(f"判官包里有不合规的项：{m.name}")
        names, wrote = [], 0
        for m in members:
            names.append(m.name)
            p = d / m.name
            if p.exists():
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(f".{p.stem}.{os.getpid()}.tmp.npz")
            tmp.write_bytes(tf.extractfile(m).read())
            os.replace(tmp, p)
            wrote += 1
    return names, wrote


def pull_book(ws: str, book: str, src=None, root: Path | None = None) -> dict:
    from .packs import _client, fetch_file
    src = src or _client()
    root = Path(root) if root else judge_root()
    root.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    res = {"packs": 0, "files": 0, "new": 0, "bytes": 0, "skipped": 0}
    pulled: dict[str, list[str]] = {}
    keys: dict[str, str] = {}
    mk = _marker(root, ws, book)
    prev = json.loads(mk.read_text(encoding="utf-8")) if mk.exists() else {}
    for fp, stamps in sorted(_latest(src, ws, book).items()):
        key = f"{PREFIX}/{ws}/{book}/{fp}/{stamps[0]}"
        keys[fp] = stamps[0]
        have = (prev.get("pulled") or {}).get(fp)
        if (prev.get("keys") or {}).get(fp) == stamps[0] and have and set(have) <= set(_files(root / fp)):
            pulled[fp] = have                               # 本机已取过这一份且都还在：不再 GET（R2 读次数，A30 12-08）
            res["skipped"] += 1
            continue
        with tempfile.TemporaryDirectory(dir=root) as td:
            tar = Path(td) / "judge.tar"
            res["bytes"] += fetch_file(key, tar, src=src)
            names, wrote = unpack(tar, root / fp)
        pulled[fp] = names
        res["packs"] += 1
        res["files"] += len(names)
        res["new"] += wrote
    mk.write_text(json.dumps({"t0": t0, "pulled": pulled, "keys": keys}), encoding="utf-8")
    return res


def plan_push(root: Path, ws: str, book: str) -> dict[str, dict]:
    """{权重指纹目录: {"keep": {名: 路径}, "new": 个数}}：要存的内容与本单新算的个数（见模块头）。"""
    mk = _marker(root, ws, book)
    if not mk.exists():
        raise SystemExit(f"没有取回记录 {mk.name}：先 guji cache pull-judge（它记下本单开始的时刻）")
    m = json.loads(mk.read_text(encoding="utf-8"))
    t0, pulled = float(m["t0"]), {k: set(v) for k, v in (m.get("pulled") or {}).items()}
    out = {}
    for d in sorted(p for p in root.iterdir() if p.is_dir() and _FP_OK.match(p.name)):
        files = _files(d)
        old = pulled.get(d.name, set())
        touched = {n for n, p in files.items() if p.stat().st_mtime >= t0 - 1}
        new = touched - old
        if new:
            keep = {n: files[n] for n in (old & set(files)) | touched}
            out[d.name] = {"keep": keep, "new": len(new)}
    return out


def push_book(ws: str, book: str, src=None, root: Path | None = None, dry_run: bool = False) -> dict:
    from .packs import _call, _client, push_file
    root = Path(root) if root else judge_root()
    res = {"packs": 0, "files": 0, "new": 0, "bytes": 0, "dropped": 0}
    plan = plan_push(root, ws, book) if root.is_dir() else {}
    if not plan:
        return res
    src = src or _client()
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    have = {} if dry_run else _latest(src, ws, book)
    for fp, p in plan.items():
        res["packs"] += 1
        res["files"] += len(p["keep"])
        res["new"] += p["new"]
        with tempfile.TemporaryDirectory(dir=root) as td:
            tar = Path(td) / "judge.tar"
            build_tar(p["keep"], tar)
            res["bytes"] += tar.stat().st_size
            if dry_run:
                continue
            key = f"{PREFIX}/{ws}/{book}/{fp}/{stamp}"
            push_file(key, tar, src=src)
        for old in have.get(fp, []):                       # 只留最新一份
            if old >= stamp:
                continue
            okey = f"{PREFIX}/{ws}/{book}/{fp}/{old}"
            try:
                m, _ = _read_parts(src, okey)
                for part in m.get("parts") or []:
                    _call(src, "DELETE", f"{okey}/{part['name']}")
                _call(src, "DELETE", f"{okey}/manifest.json")
                res["dropped"] += 1
            except Exception:  # noqa: BLE001 —— 删不掉只是多占点地方，下次再删
                pass
    return res


def _read_parts(src, key: str):
    from .packs import _read_manifest
    return _read_manifest(src, key)
