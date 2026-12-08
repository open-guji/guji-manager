"""切点判官（row_segment U-Net）结果缓存整册存 R2，各执行机共用（2026-12-08，CV0 要、GM2 做）。

cv 已把判官结果按窗口内容落盘：``<缓存根>/_judge/<权重指纹>/<hh>/<hash>.npz``（cv `seg/cut_select.py`，
``GUJI_JUDGE_CACHE=0`` 关）。键是窗口内容＋阈值＋权重指纹的哈希，命中与现算逐字节相同。本模块不动 cv，只在 manager
这一层把「一册用到的窗口」打成包存取，所以取到与否只影响快慢，产物不变。

键 ``judge/<ws>/<册>/<权重指纹>/<UTC>.<序>of<总>.tar``（正式桶，经 guji-data Worker `/v1/packs`）：

- 一次存包是一组段（每段约 64 MB，整文件不拆），同一 UTC 的 ``n`` 段齐了才算一份；每册每指纹只留最新一份（存成后删旧的）。
- 权重指纹目录名与 cv 本地一致（``:``→``_``）。只拉与本机判官权重同源（前 12 位）的指纹，别的权重的不碰。

读（``pull``，``guji cache pull-judge --book B``，执行机 run 前）：
  1. 一次 LIST 看这册这些指纹最新一份的键；与本机记录（``_judge/_share/<ws>/<册>.json``）一样就**不拉**（零 GET）；
  2. 不同才 GET 各段，核名字合规后写进 ``_judge``（已有的文件不覆盖），只拉本册、不碰别的册；
  3. 记下此刻本机这些指纹目录里已有的文件名（``*.pre``）和时刻，供存时判「本单新算」。
写（``push``，``guji cache push-judge --book B``，run 后）：
  - 本单新算的窗口（现有文件名减 pre）为空就不存（首次种子例外：R2 上这册这个指纹还没有任何包、本单用到了窗口，存一次）；
  - 存之前再 LIST 一次，若别的机器已存了更新的一份，先拉来并进本机再存（不丢对方的窗口）；
  - 册的窗口集＝本机记录的 ∪ 本单用到的（mtime ≥ pull 时刻，命中也会刷新 mtime）。
``GUJI_JUDGE_SHARE=0`` 整个关（pull/push 都直接返回）。无令牌、网络错、坏段一律只提示、不抛、不挡单。
"""
from __future__ import annotations

import io
import json
import os
import re
import tarfile
import time
from pathlib import Path

PREFIX = "judge"
SEG_BYTES = 64 * 1024 * 1024
KEY_RE = re.compile(r"^judge/(?P<ws>[^/]+)/(?P<book>[^/]+)/(?P<fp>[^/]+)/(?P<utc>\d{8}T\d{6}Z)\.(?P<i>\d{3})of(?P<n>\d{3})\.tar$")
_NAME_OK = re.compile(r"^[0-9a-f]{2}/[0-9a-f]{32}\.npz$")


def enabled() -> bool:
    return os.environ.get("GUJI_JUDGE_SHARE", "1").strip().lower() not in ("0", "false", "no", "off")


# ── 本机 ─────────────────────────────────────────────────────────────

def _root() -> Path:
    try:
        from open_guji_cv.products.cache import default_cache_root
    except Exception:  # noqa: BLE001
        from .._cv import default_cache_root  # type: ignore
    return default_cache_root() / "_judge"


def _weights_prefix() -> str:
    """本机判官权重指纹（前 12 位）；没装 torch／没权重＝空串（判官不可用，不共享）。"""
    try:
        from open_guji_cv.seg.cut_select import ckpt_fingerprint
        return ckpt_fingerprint() or ""
    except Exception:  # noqa: BLE001
        return ""


def _names(d: Path) -> set[str]:
    return {f"{p.parent.name}/{p.name}" for p in d.glob("??/*.npz")} if d.is_dir() else set()


def _state_path(ws: str, book: str) -> Path:
    return _root() / "_share" / ws / f"{book}.json"


def _load_state(ws: str, book: str) -> dict:
    try:
        return json.loads(_state_path(ws, book).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"fps": {}}


def _save_state(ws: str, book: str, st: dict) -> None:
    p = _state_path(ws, book)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


# ── R2 ───────────────────────────────────────────────────────────────

def _ctx(write: bool):
    from . import packs
    from .patch_packs import _src
    src = _src(write=write)
    if src is None:
        return None
    return src, packs


def _list(src, ws: str, book: str) -> dict[str, dict[str, dict]]:
    """→ {指纹目录: {UTC: {"n": 总段数, "segs": {序: (键, 字节)}}}}，只留段齐了的。"""
    rows = src._call("GET", "/v1/packs", query={"bucket": "main", "prefix": f"{PREFIX}/{ws}/{book}/"})["packs"]
    out: dict[str, dict[str, dict]] = {}
    for r in rows:
        m = KEY_RE.match(r["key"])
        if not m:
            continue
        s = out.setdefault(m["fp"], {}).setdefault(m["utc"], {"n": int(m["n"]), "segs": {}})
        s["segs"][int(m["i"])] = (r["key"], int(r.get("bytes", 0)))
    for fp in list(out):
        out[fp] = {u: s for u, s in out[fp].items() if len(s["segs"]) == s["n"]}
        if not out[fp]:
            del out[fp]
    return out


def _latest(sets: dict[str, dict]) -> tuple[str, dict]:
    u = max(sets)
    return u, sets[u]


def _get_seg(src, packs, key: str) -> bytes:
    return packs._call(src, "GET", key, bucket="main", raw=True)


def _unpack(data: bytes, dest: Path) -> list[str]:
    """把一段写进 dest（已有的不覆盖），返回包里的名字。名字不合规的整段拒收。"""
    got: list[str] = []
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tf:
        members = [m for m in tf.getmembers()]
        for m in members:
            if not m.isfile() or not _NAME_OK.match(m.name):
                raise ValueError(f"判官包里有不合规的项：{m.name}")
        for m in members:
            got.append(m.name)
            p = dest / m.name
            if p.exists():
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(f".{p.stem}.{os.getpid()}.tmp.npz")
            tmp.write_bytes(tf.extractfile(m).read())
            os.replace(tmp, p)
    return got


def _pull_set(src, packs, ws: str, book: str, fp: str, utc: str, s: dict, log) -> list[str]:
    names: list[str] = []
    for i in sorted(s["segs"]):
        key = s["segs"][i][0]
        names += _unpack(_get_seg(src, packs, key), _root() / fp)
    return names


def _local_fps(wp: str) -> set[str]:
    r = _root()
    return set(_relevant([p.name for p in r.iterdir() if p.is_dir() and not p.name.startswith("_")], wp)) if r.is_dir() else set()


def _relevant(fps, wp: str) -> list[str]:
    return sorted(f for f in fps if f.startswith(wp + "_") or f == wp)


# ── 取 ───────────────────────────────────────────────────────────────

def pull(book: str, log=print) -> dict:
    """run 前：取回这册的判官窗口包（本机记录与 R2 最新一致就不拉）。永不抛。"""
    res = {"skipped": "", "pulled": 0, "files": 0, "bytes": 0, "up_to_date": 0}
    if not enabled():
        res["skipped"] = "GUJI_JUDGE_SHARE=0"
        return res
    if os.environ.get("GUJI_JUDGE_CACHE", "1") == "0":
        res["skipped"] = "GUJI_JUDGE_CACHE=0"
        return res
    wp = _weights_prefix()
    if not wp:
        res["skipped"] = "本机没有判官权重（或没装 torch）"
        return res
    try:
        c = _ctx(write=False)
        if c is None:
            res["skipped"] = "没有读令牌"
            return res
        src, packs = c
        from .packs import _ws_name
        ws = _ws_name()
        remote = _list(src, ws, book)
        st = _load_state(ws, book)
        t0 = time.time()
        for fp in _relevant(remote, wp):
            utc, s = _latest(remote[fp])
            have = st["fps"].get(fp, {})
            if have.get("utc") == utc:
                res["up_to_date"] += 1
                continue
            names = _pull_set(src, packs, ws, book, fp, utc, s, log)
            st["fps"][fp] = {"utc": utc, "names": sorted(set(have.get("names", [])) | set(names))}
            res["pulled"] += 1
            res["files"] += len(names)
            res["bytes"] += sum(b for _k, b in s["segs"].values())
        # 此刻本机已有的文件名：存时减掉它们才是「本单新算」
        pre = {fp: sorted(_names(_root() / fp)) for fp in _local_fps(wp) | set(st["fps"])}
        st["pre"], st["t0"] = pre, t0
        _save_state(ws, book, st)
    except Exception as e:  # noqa: BLE001 —— 缓存只是提速
        res["skipped"] = f"{type(e).__name__}: {str(e)[:200]}"
    return res


# ── 存 ───────────────────────────────────────────────────────────────

def _bundle(d: Path, names: list[str]) -> list[tuple[bytes, int]]:
    """按 SEG_BYTES 分段打 tar（整文件不拆）→ [(字节, 文件数)]。"""
    segs: list[tuple[bytes, int]] = []
    buf, tf, size, cnt = None, None, 0, 0

    def close():
        nonlocal buf, tf, size, cnt
        if tf is not None:
            tf.close()
            segs.append((buf.getvalue(), cnt))
        buf, tf, size, cnt = None, None, 0, 0

    for n in sorted(names):
        p = d / n
        try:
            data = p.read_bytes()
        except OSError:
            continue
        if tf is None:
            buf = io.BytesIO()
            tf = tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT)
        ti = tarfile.TarInfo(n)
        ti.size, ti.mtime, ti.mode = len(data), 0, 0o644
        tf.addfile(ti, io.BytesIO(data))
        size += len(data)
        cnt += 1
        if size >= SEG_BYTES:
            close()
    close()
    return segs


def push(book: str, log=print, dry_run: bool = False) -> dict:
    """run 后：本单有新算窗口才存。永不抛。"""
    res = {"skipped": "", "new": 0, "files": 0, "segs": 0, "bytes": 0, "deleted": 0}
    if not enabled():
        res["skipped"] = "GUJI_JUDGE_SHARE=0"
        return res
    wp = _weights_prefix()
    if not wp:
        res["skipped"] = "本机没有判官权重"
        return res
    try:
        from .packs import _ws_name
        ws = _ws_name()
        st = _load_state(ws, book)
        if "pre" not in st:
            res["skipped"] = "本册没跑过 pull-judge，不知哪些是新算的"
            return res
        t0 = float(st.get("t0", 0))
        todo: dict[str, tuple[list[str], list[str]]] = {}
        for fp in sorted(set(st["pre"]) | _local_fps(wp)):
            d = _root() / fp
            now = _names(d)
            new = sorted(now - set(st["pre"].get(fp, [])))
            used = [n for n in now if _mtime(d / n) >= t0 - 1]
            todo[fp] = (new, used)
        if not any(new or used for new, used in todo.values()):
            res["skipped"] = "本单没有用到判官窗口"
            return res
        c = _ctx(write=not dry_run)
        if c is None:
            res["skipped"] = "没有令牌（存要 GUJI_DATA_TOKEN_PROD）"
            return res
        src, packs = c
        remote = _list(src, ws, book)
        for fp, (new, used) in todo.items():
            have = st["fps"].get(fp, {})
            seed = not remote.get(fp) and bool(used)       # 首次种子：R2 上这册这个指纹还没有，本单用到了窗口
            if not new and not seed:
                continue
            if remote.get(fp):
                utc, s = _latest(remote[fp])
                if utc != have.get("utc"):                  # 别的机器存过更新的：并进本机再存，不丢对方的窗口
                    names = _pull_set(src, packs, ws, book, fp, utc, s, log)
                    have = {"utc": utc, "names": sorted(set(have.get("names", [])) | set(names))}
            d = _root() / fp
            names = sorted((set(have.get("names", [])) | set(used) | set(new)) & _names(d))
            segs = _bundle(d, names)
            if not segs:
                continue
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            n = len(segs)
            res["new"] += len(new)
            if not dry_run:
                for i, (data, _c) in enumerate(segs):
                    packs._call(src, "PUT", f"{PREFIX}/{ws}/{book}/{fp}/{stamp}.{i:03d}of{n:03d}.tar", bucket="main",
                                data=data, content_type="application/x-tar", tries=3)
                for u, s in remote.get(fp, {}).items():          # 新的存齐了才删旧的
                    for key, _b in s["segs"].values():
                        packs._call(src, "DELETE", key, bucket="main")
                        res["deleted"] += 1
                st["fps"][fp] = {"utc": stamp, "names": names}
            res["files"] += len(names)
            res["segs"] += n
            res["bytes"] += sum(len(d_) for d_, _c in segs)
        if not dry_run:
            _save_state(ws, book, st)
    except Exception as e:  # noqa: BLE001
        res["skipped"] = f"{type(e).__name__}: {str(e)[:200]}"
    return res


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0
