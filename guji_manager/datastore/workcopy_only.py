"""路径限定的 pull／push／sync（``guji db pull|push|sync --only <路径>``，换包按条目对账，GM4 11-24）。

只碰 ``--only`` 给的路径：以 ``/`` 结尾的是目录（其下所有文件），否则是单个文件。范围外的文件库里不动、本机不动、
基准记录原样留着；不扫整个数据目录、不读整张 ``source_files``、不导出也不重建 glyph.db。

新鲜度按路径记：状态文件里 ``only_revs``＝{路径: rev}，表示「这条路径下的文件与库里 rev 时一致」。一个文件的
基准 rev＝全局 ``rev`` 与覆盖它的 ``only_revs`` 中较大的那个。推的时候只要这些路径在各自基准 rev 之后库里没人改过
就能推，不要求整个工作区最新；库里自全局 rev 后只有这次推的改动时，全局 rev 跟着前进。

字形库（``output/glyph_store/``）和已发布的语料库／字形库清单不许用 ``--only``（要全量比、要重建 glyph.db）。
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
import time
from pathlib import Path

from .scope import BLOB_TABLES, EVENT_TABLES, GS, classify, known_event_ids, scan_files, sha256
from .workcopy import (
    APPEND_ONLY,
    STATE,
    WS_YAML,
    FileDeleteRefused,
    StaleBase,
    SyncConflict,
    _diff,
    _local,
    _merge_append,
    _merge_items,
    _merge_events,
    _partial_guard,
    data_dir,
    dup_key_problems,
    incremental_ok,
    pending_pull_guard,
    read_state,
    state_diff,
    write_state,
)
from .. import waive as _waive

#: 推送撞上整库版本守卫（``d1conn.Stale``）时重读重试几次、每次等多久（秒，乘次数并加随机）
STALE_TRIES = int(os.environ.get("GUJI_DB_STALE_TRIES") or 5)
STALE_WAIT_S = float(os.environ.get("GUJI_DB_STALE_WAIT_S") or 2)

#: 不许 ``--only`` 的前缀：字形库（行在文件间挪、要重建 glyph.db）、已发布版本清单（推时要核不可改）
ONLY_DENY = (GS, "config/glyph-pack/", "config/corpus-pack/")
#: 钉子账目录例外：``--only`` 可推，但推前核「只追加新行、旧行逐字不变」（`pins_append_only`）；已发布版本清单仍不许
PINS_PREFIX = "config/corpus-pack/pins/"
SCOPE = ("books/", "feedback/", "review/", "config/", "corpus/")
#: 字形库里唯一准 ``--only`` 的文件（只认这个完整路径，不认目录）：字格永久编号旁车（cv glyph_db 读写，一行
#: ``{instance_id, u}``，12-29 CV0）。整文件进 files 表、不挪行、不碰刻例图，推它不需要带全部刻例图的完整副本。
U_SIDECAR = GS + "instance_u.jsonl"


def norm_only(only) -> tuple[str, ...]:
    out: set[str] = set()
    for x in only or ():
        x = str(x).strip()
        while x.startswith("./"):
            x = x[2:]
        if not x or x.startswith("/") or ".." in x.split("/") or x == WS_YAML:
            raise SystemExit(f"--only 不能是 {x!r}（要数据目录里的相对路径，目录以 / 结尾）")
        if x == U_SIDECAR:
            out.add(x)
            continue
        if x.startswith(PINS_PREFIX):
            pass
        elif x.startswith(ONLY_DENY) or any(d.startswith(x) for d in ONLY_DENY):
            raise SystemExit(f"--only {x!r} 覆盖了字形库或已发布的语料库／字形库清单，这些要整体 sync")
        if not x.startswith(SCOPE):
            raise SystemExit(f"--only {x!r} 不在中心库管的目录里（{'、'.join(SCOPE)}）")
        if not x.endswith("/") and classify(x) is None:
            raise SystemExit(f"--only {x!r} 不是中心库管的文件（目录请以 / 结尾）")
        out.add(x)
    if not out:
        raise SystemExit("--only 至少给一个路径")
    return tuple(sorted(out))


def covers(x: str, path: str) -> bool:
    return path == x or (x.endswith("/") and path.startswith(x))


def in_only(path: str, only) -> bool:
    return any(covers(x, path) for x in only)


def base_rev_of(st: dict, path: str) -> int:
    """这条路径的基准 rev：全局 rev 与覆盖它的 only_revs 取大。"""
    return max([int(st.get("rev") or 0)]
               + [int(r) for x, r in (st.get("only_revs") or {}).items() if covers(x, path)])


def _local_under(data: Path, only) -> dict[str, str]:
    out: dict[str, str] = {}
    for x in only:
        p = data / x
        if x.endswith("/"):
            if not p.is_dir():
                continue
            for dirpath, _, names in os.walk(p):
                rel_dir = os.path.relpath(dirpath, data).replace(os.sep, "/")
                for n in names:
                    rel = f"{rel_dir}/{n}"
                    k = classify(rel)
                    if k is not None and k != "patch":
                        out[rel] = sha256((Path(dirpath) / n).read_bytes())
        elif p.is_file():
            out[x] = sha256(p.read_bytes())
    return out


def _rows_under(src, tbl: str, ws: str, cols, x: str) -> list[dict]:
    """``tbl`` 里路径在 ``x`` 下的行。单个文件按 src_path 等值查；目录用 Worker 的 ``prefix``（走主键区间），
    旧 Worker／简易数据源不认就整表读再筛。表不存在当空。"""
    from .._cv import CentralError
    try:
        if not x.endswith("/"):
            return list(src.rows(tbl, ws, cols=cols, src_path=[x]))
        try:
            return list(src.rows(tbl, ws, cols=cols, prefix=x))
        except (TypeError, ValueError, CentralError) as e:
            if isinstance(e, CentralError) and e.code == "no_table":
                raise
            return [r for r in src.rows(tbl, ws, cols=cols) if str(r["src_path"]).startswith(x)]
    except CentralError as e:
        if e.code == "no_table":
            return []
        raise


def _remote_under(src, ws: str, only) -> tuple[dict[str, dict], dict[str, tuple[str, str]]]:
    """库里范围内的文本文件（source_files 行）与 R2 文件（路径 → (表, sha)）。"""
    files: dict[str, dict] = {}
    blobs: dict[str, tuple[str, str]] = {}
    for x in only:
        for r in _rows_under(src, "source_files", ws, None, x):
            files[r["src_path"]] = r
        for tbl in BLOB_TABLES:
            for r in _rows_under(src, tbl, ws, ("src_path", "sha256"), x):
                blobs[r["src_path"]] = (tbl, r["sha256"])
    return files, blobs


def _touched_since(src, ws: str, rev: int, only, st: dict | None = None) -> list[str]:
    """库里 ``rev`` 之后改过的范围内路径（给了 ``st`` 就再按各路径自己的基准 rev 筛）。整批导入记不清路径的算全碰了。"""
    tbls = ["source_files", *BLOB_TABLES]
    if hasattr(src, "conn"):
        cur = src.conn.cursor()
        cur.execute("SELECT tbl, pk, rev FROM changes WHERE ws = %s AND rev > %s", (ws, int(rev)))
        rows = [{"tbl": t, "pk": k, "rev": r} for t, k, r in cur.fetchall()]
    else:
        rows = list(src.rows("changes", ws, cols=("tbl", "pk", "rev"), tbl=tbls, since_rev=int(rev)))
    out: list[str] = []
    for r in rows:
        if r["tbl"] not in tbls:
            continue
        pk = r["pk"]
        if isinstance(pk, str):
            pk = json.loads(pk)
        if not isinstance(pk, list) or not pk:
            return ["<整批导入>"]
        p = str(pk[0])
        if in_only(p, only) and (st is None or int(r["rev"]) > base_rev_of(st, p)):
            out.append(p)
    return sorted(set(out))


def _fetch(src, ws: str, ws_dir: Path, data: Path, files: dict, blobs: dict, want: set[str], cache, bucket):
    """``want`` 里的路径在库里的字节（文本走 _texts，R2 文件走缓存）。"""
    from .materialize import _texts
    texts, reused, fetched, _ = _texts(src, ws, {p: files[p] for p in want if p in files}, _local(ws_dir, data))
    imgs = {p: blobs[p] for p in want if p in blobs}
    if imgs:
        if cache is None:
            from .._cv import BlobCache
            cache = BlobCache()
        by_ext: dict[str, set[str]] = {}
        for tbl, sha in imgs.values():
            by_ext.setdefault(BLOB_TABLES[tbl], set()).add(sha)
        missing: set[str] = set()
        for ext, shas in sorted(by_ext.items()):
            missing.update(cache.ensure(src, shas, bucket=bucket, ext=ext).get("missing", ()))
        for p, (_, sha) in imgs.items():
            if sha in missing:
                raise SystemExit(f"{p} 的文件在 R2 里取不到（sha {sha[:12]}）")
            texts[p] = Path(cache.path(sha)).read_bytes()
    return texts, {"reused": reused, "fetched": fetched, "blobs": len(imgs)}


def _write(data: Path, rel: str, b: bytes | None) -> None:
    p = data / rel
    if b is None:
        p.unlink(missing_ok=True)
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".only.tmp")
    tmp.write_bytes(b)
    os.replace(tmp, p)


def _save(data: Path, st: dict, only, remote_in: dict[str, str], rev: int, *, advance: bool = False) -> None:
    """范围内的基准换成 ``remote_in``、范围内路径记 only_revs=rev；``advance`` 时全局 rev 也到 rev。"""
    base = {k: v for k, v in (st.get("base") or {}).items() if not in_only(k, only)}
    base.update(remote_in)
    revs = dict(st.get("only_revs") or {})
    for x in only:
        revs[x] = int(rev)
    g = int(rev) if advance else int(st.get("rev") or 0)
    revs = {x: r for x, r in revs.items() if int(r) > g}
    kw = {k: v for k, v in st.items() if k not in ("at", "base", "rev", "only_revs")}
    write_state(data, **kw, base=base, rev=g, **({"only_revs": revs} if revs else {}))


def _only_dirty(st: dict, base_in: dict, local: dict) -> list[str]:
    """范围内相对基准的本地改动；认待生效基准（见 workcopy.PENDING_PULL）。"""
    ch = (st.get("pending_pull") or {}).get("changed") or {}
    return [k for k in _diff(base_in, local) if not (k in ch and local.get(k) == ch[k])]


def _partial_only_guard(st: dict, only, what: str) -> None:
    """部分副本（``pull --exclude``）也能 ``--only`` 推／同步，只要范围和没拉的前缀不相交：范围内本机就是全的，
    guard 也只按范围比（2026-11-25：执行机按 ``run`` 排除拉的副本上补身份账推不上去）。相交才拒。"""
    ex = [str(x) for x in (st.get("exclude") or [])]
    hit = [x for x in only for e in ex if x.startswith(e) or e.startswith(x)]
    if hit:
        _partial_guard(st, f"{what} --only {hit[0]}（和没拉的前缀相交）")


#: 只拉部分文件的新副本的「没拉」标记：state 里 exclude 非空，整体 push／sync 会拒绝（见 ``_partial_guard``），不会把没拉的当成本机删了
PARTIAL_ONLY = "(only-pull)"


def _bootstrap(ws_dir: Path) -> dict | None:
    """全新的工作区（只有 workspace.yaml，没整库拉过）第一次 ``pull --only``（12-06 sheldon 同意只读读单个文件）：
    补 .central.json（从 workspace.yaml 的 id，分支缺省 main）和一个空基准的状态；之后整体 ``db pull`` 照常。"""
    import json
    from .._cv import CENTRAL_MARKER, central_marker
    ws_dir = Path(ws_dir)
    if not central_marker(ws_dir):
        y = ws_dir / WS_YAML
        wid = ""
        if y.is_file():
            import yaml
            wid = str((yaml.safe_load(y.read_text(encoding="utf-8")) or {}).get("id") or "")
        if not wid:
            return None
        (ws_dir / CENTRAL_MARKER).write_text(json.dumps({"ws": wid, "branch": os.environ.get("GUJI_DATA_BRANCH") or "main"},
                                                        ensure_ascii=False) + "\n", encoding="utf-8")
    data = data_dir(ws_dir)
    data.mkdir(parents=True, exist_ok=True)
    m = central_marker(ws_dir)
    write_state(data, ws=str(m["ws"]), branch=str(m.get("branch") or "main"), rev=0, base={}, glyph_db_fp=None,
                exclude=[PARTIAL_ONLY])
    return read_state(data)


def _state(ws_dir: Path, *, bootstrap: bool = False) -> tuple[Path, dict]:
    from .._cv import central_marker
    st = None
    if central_marker(Path(ws_dir)):
        data = data_dir(Path(ws_dir))
        st = read_state(data)
    if st is None and bootstrap:
        st = _bootstrap(ws_dir)
    if st is None:
        data = data_dir(Path(ws_dir))             # 没标记时这里报「还没迁到中心库」
        raise SystemExit(f"数据目录 {data} 没有 {STATE}：先整体 guji db pull -w {ws_dir}")
    return data_dir(Path(ws_dir)), st


def _fast_corpus(src, ws: str, only, local: dict[str, str]):
    """整理本单个文件走 Worker 的只读接口 ``GET /v1/files?ws=&src_path=corpus/…``（read 令牌，返回 {text, sha256, bytes, rev}），
    不用先列 corpus_files 再取签名下载。只在 ``only`` 全是 corpus/ 下的具体文件时用；旧 Worker（没这接口）、413（超过 30 MB）、
    任何错误都返回 None，由调用方走原来的路。"""
    if not hasattr(src, "_call") or not only or not all(x.startswith("corpus/") and not x.endswith("/") for x in only):
        return None
    got: dict[str, tuple[bytes, str, int]] = {}
    for x in only:
        try:
            r = src._call("GET", "/v1/files", query={"ws": ws, "src_path": x})
        except Exception:  # noqa: BLE001 —— 404／413／旧 Worker 的 4xx：回落
            return None
        if not isinstance(r, dict) or "text" not in r or "sha256" not in r:
            return None
        b = str(r["text"]).encode("utf-8")
        if sha256(b) != r["sha256"]:
            raise SystemExit(f"{x}：取回的文本 sha256 与接口给的不符，不写")
        got[x] = (b, r["sha256"], int(r.get("rev") or 0))
    return got


def pull_only(src, ws_dir: Path, only, *, cache=None, bucket: str = "main", force: bool = False,
              retries: int = 3) -> dict:
    """库里范围内的文件换到本机。范围内本机有没推的改动就拒绝（``force`` 丢掉）；范围外一概不动。"""
    ws_dir = Path(ws_dir)
    only = norm_only(only)
    data, st = _state(ws_dir, bootstrap=True)
    ws = str(st["ws"])
    base_in = {k: v for k, v in (st.get("base") or {}).items() if in_only(k, only)}
    local = _local_under(data, only)
    dirty = _only_dirty(st, base_in, local)
    if dirty and not force:
        raise SystemExit(f"范围内本地有 {len(dirty)} 个文件改了还没推（如 {dirty[:3]}）；"
                         f"先 guji db push --only，或 sync --only，或加 --force 丢掉")
    fast = _fast_corpus(src, ws, only, local)
    if fast is not None:
        for x, (b, sha, _rev) in fast.items():
            if local.get(x) != sha:
                _write(data, x, b)
        rev = max((v[2] for v in fast.values()), default=int(st.get("rev") or 0))
        _save(data, st, only, {x: v[1] for x, v in fast.items()}, rev)
        return {"ws": ws, "only": list(only), "rev": rev, "files": len(fast), "written": sum(1 for x, v in fast.items() if local.get(x) != v[1]),
                "removed": 0, "via": "GET /v1/files"}
    for _ in range(retries):
        r0 = src.status()
        files, blobs = _remote_under(src, ws, only)
        remote_in = {**{p: r["sha256"] for p, r in files.items()}, **{p: s for p, (_, s) in blobs.items()}}
        want = {p for p, s in remote_in.items() if local.get(p) != s}
        texts, stats = _fetch(src, ws, ws_dir, data, files, blobs, want, cache, bucket)
        if not _touched_since(src, ws, r0, only):
            break
    else:
        raise SystemExit("拉的过程中范围内一直有新写入，稍后再拉")
    for p in sorted(want):
        _write(data, p, texts[p])
    gone = sorted(set(local) - set(remote_in))
    for p in gone:
        _write(data, p, None)
    _save(data, st, only, remote_in, r0)
    return {"ws": ws, "only": list(only), "rev": r0, "files": len(remote_in), "written": len(want),
            "removed": len(gone), **stats}


#: 按册命名（文件名或目录名＝册号）的数据目录前缀；事件、裁定、消费台账按批名存，不分册，``--vol`` 不拉（要的用 ``--only`` 另加）
VOL_FILE_DIRS = ("books", "feedback/uid", "feedback/notes", "feedback/anchors", "feedback/wenyi")
VOL_FILE_EXT = {"books": ".yaml"}
VOL_NESTED = (("feedback/lists/pending/", ".items.jsonl"), ("feedback/lists/proofing/", ".pending.json"))
VOL_DIRS = ("feedback/anchor_patches",)


def vol_paths(src, ws: str, vols) -> tuple[str, ...]:
    """``--vol <册>…`` 展开成 ``--only`` 路径：按册命名的文件（册 yaml、uid／notes／anchors／wenyi、各书的待审条目与整张待审单）
    与锚图目录。只列库里 ``source_files`` 里有的文件（每个目录一次前缀查询，行数是文件数不是数据量）。一个册都没找到就报错。"""
    vols = [str(v).strip() for v in vols or () if str(v).strip()]
    if not vols or any("/" in v or ".." in v or v.startswith(".") for v in vols):
        raise SystemExit("--vol 要册号（如 vol03），不含路径")
    out: set[str] = set()
    found: set[str] = set()
    cols = ("src_path",)
    for d in VOL_FILE_DIRS:
        ext = VOL_FILE_EXT.get(d, ".jsonl")
        have = {r["src_path"] for r in _rows_under(src, "source_files", ws, cols, d + "/")}
        for v in vols:
            if f"{d}/{v}{ext}" in have:
                out.add(f"{d}/{v}{ext}")
                found.add(v)
    for d, suf in VOL_NESTED:
        have = [r["src_path"] for r in _rows_under(src, "source_files", ws, cols, d)]
        for p in have:
            for v in vols:
                if p.startswith(d) and p.count("/") == d.count("/") + 1 and p.endswith("/" + v + suf):
                    out.add(p)
                    found.add(v)
    if not found:
        raise SystemExit(f"库里找不到册 {vols} 的任何文件（册号按 books/<册>.yaml 的名字，如 vol03）")
    for v in vols:
        if v not in found:
            print(f"! 册 {v}：库里没有它的文件，跳过", file=sys.stderr)
    for v in sorted(found):
        for d in VOL_DIRS:
            out.add(f"{d}/{v}/")
    return tuple(sorted(out))


def pull_vol(src, ws_dir: Path, vols, only=(), **kw) -> dict:
    """只拉这几册的数据（``guji db pull --vol <册>``）：``vol_paths`` 展开后走 ``pull_only``，``only`` 里的路径一并拉。"""
    _data, st = _state(Path(ws_dir), bootstrap=True)
    paths = vol_paths(src, str(st["ws"]), vols)
    res = pull_only(src, ws_dir, [*paths, *(only or ())], **kw)
    res["vols"] = list(vols)
    return res


def corpus_pin_gaps(cur, ws: str, data: Path, changed: list[str]) -> list[str]:
    """单推册 yaml（books/<册>.yaml）时：它写的 ``corpus: N``（没写 corpus_dev）在语料钉子账（config/corpus-pack/pins/<册>.json）里没有 n==N 的行就报缺。
    账取这次一起推的本地文件，否则取中心库现行；账里没有任何行（老做法，N 即书库版本）不查。0.8.115，脉经 3–6 册 corpus 7 漏推钉子账致 db sync 失败。"""
    import yaml
    out: list[str] = []
    for rel in changed:
        m = re.fullmatch(r"books/([^/]+)\.yaml", rel)
        p = data / rel
        if not m or not p.is_file():
            continue
        try:
            y = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            n = int(y.get("corpus"))
        except (OSError, ValueError, TypeError, yaml.YAMLError, AttributeError):
            continue
        if y.get("corpus_dev"):
            continue
        vol = m.group(1)
        pins = f"config/corpus-pack/pins/{vol}.json"
        raw = None
        if pins in changed and (data / pins).is_file():
            raw = (data / pins).read_text(encoding="utf-8")
        else:
            raw, _why = central_file_text(cur, ws, pins)
        try:
            rows = (json.loads(raw) or {}).get("rows") or [] if raw else []
        except ValueError:
            rows = []
        if rows and not any(str(r.get("n")) == str(n) for r in rows):
            out.append(f"books/{vol}.yaml 写 corpus: {n}，钉子账 {pins} 里没有这一行（有 {[r.get('n') for r in rows]}）：先把钉子账推上去（guji corpus pin --vol {vol} …，再 db push --only {pins}），或和 yaml 一起推")
    return out


def central_file_text(cur, ws: str, rel: str) -> tuple[str | None, str]:
    """库里这个文件现行的**正文**。→ (正文, 原因)；库里没有这个文件 → (None, "")；取不到或 sha 对不上 → (None, 原因)，调用方要拒推，不放行。

    ``source_files.raw`` 存的是整文件 sha256 指纹，不是正文（12-24 纳兰词 01 册钉子账推不上去：``json.loads`` 读指纹失败）。
    正文在 ``source_files.tbl`` 指的表里：``files``＝一行整文件（``body_r2`` 时原文在 R2，按 sha 取），``file_chunks``＝按块号拼；
    别的表（逐行表、R2 大文件表）这里不取。取回后核整文件 sha256 与 ``source_files.sha256``，不符就报错，不用。"""
    import hashlib
    cur.execute("SELECT tbl, sha256 FROM source_files WHERE ws = %s AND src_path = %s", (ws, rel))
    r = cur.fetchone()
    if not r:
        return None, ""
    tbl, sha = r[0], r[1]
    if tbl == "files":
        cur.execute("SELECT raw, body_r2 FROM files WHERE ws = %s AND src_path = %s ORDER BY src_line", (ws, rel))
        got = cur.fetchall()
        if not got:
            return None, f"{rel} 在 source_files 里登记了，files 表里没有正文"
        parts = []
        for raw, r2 in got:
            if r2:
                try:
                    raw = cur.conn.backend.get_body(sha)
                except Exception as e:           # noqa: BLE001
                    return None, f"{rel} 的正文在 R2，取不到（{type(e).__name__}）"
            parts.append(raw)
        text = "".join(parts)
    elif tbl == "file_chunks":
        cur.execute("SELECT raw FROM file_chunks WHERE ws = %s AND src_path = %s ORDER BY src_line", (ws, rel))
        text = "".join(x[0] for x in cur.fetchall())
    else:
        return None, f"{rel} 在库里存成 {tbl} 表，这里不会取正文"
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != sha:
        return None, f"{rel} 取回的正文 sha256 与库里登记的不符，不用"
    return text, ""


def pins_append_only(cur, ws: str, data: Path, changed: list[str]) -> list[str]:
    """推钉子账（config/corpus-pack/pins/<册>.json）前：库里现行的每一行必须在本地文件里逐字不变（同位置），本地只许在后面多出新行。
    库里没有这个文件（新册账）放行。返回问题清单。"""
    out: list[str] = []
    for rel in changed:
        if not rel.startswith(PINS_PREFIX) or not (data / rel).is_file():
            continue
        text, why = central_file_text(cur, ws, rel)
        if text is None and not why:
            continue                                   # 库里没有这个文件（新册账）
        if text is None:
            out.append(f"{rel}：读不到库里现行的钉子账正文，不能核「只许追加」，拒推（{why}）")
            continue
        try:
            old = (json.loads(text) or {}).get("rows") or []
            new = (json.loads((data / rel).read_text(encoding="utf-8")) or {}).get("rows") or []
        except ValueError:
            out.append(f"{rel} 读不出 JSON")
            continue
        if len(new) < len(old) or any(json.dumps(a, sort_keys=True, ensure_ascii=False) != json.dumps(b, sort_keys=True, ensure_ascii=False)
                                      for a, b in zip(old, new)):
            out.append(f"{rel}：旧行有改动或少了行（库里 {len(old)} 行，本地 {len(new)} 行）；钉子账单推只许在后面追加新行，改旧行要整体 sync")
    return out


def push_only(conn, ws_dir: Path, only, *, actor: str | None, dry_run: bool = False, allow_delete: bool = False,
              uploader=None) -> dict:
    """本机范围内改了的文件推进库。要求这些路径在各自基准 rev 之后库里没人改过（否则先 sync --only）。"""
    from .importer import import_scans
    ws_dir = Path(ws_dir)
    only = norm_only(only)
    data, st = _state(ws_dir)
    _partial_only_guard(st, only, "push")
    pending_pull_guard(st, "push")
    ws = str(st["ws"])
    base_in = {k: v for k, v in (st.get("base") or {}).items() if in_only(k, only)}
    local = _local_under(data, only)
    changed = sorted(_diff(base_in, local))
    if not changed:
        return {"ws": ws, "only": list(only), "action": "nothing"}
    if not incremental_ok([c for c in changed if c != U_SIDECAR]):
        raise SystemExit(f"范围内有要全量比的表的文件（如 {changed[:3]}），不能 --only，请整体 push")
    deleted = [c for c in changed if c not in local]
    if deleted and not allow_delete:
        raise FileDeleteRefused(f"范围内本地少了 {len(deleted)} 个库里有的文件（如 {deleted[:3]}）；"
                                f"确认要删再加 --allow-delete")
    items = [(WS_YAML, (lambda: (ws_dir / WS_YAML).read_bytes()))]
    items += [(rel, (lambda p=data / rel: p.read_bytes())) for rel in changed if rel in local]
    sc = scan_files(items, ws_dir.name)
    if sc.ws != ws:
        raise SystemExit(f"数据目录记的工作区是 {ws}，workspace.yaml 写的是 {sc.ws}")
    dup = dup_key_problems(sc.problems, set(changed))
    if dup and os.environ.get("GUJI_DB_ALLOW_DUP_KEYS") != "1":
        raise SystemExit(f"要推的文件里有同主键重复行：{'；'.join(dup[:4])}。先去重再推")
    from .._cv import RevGate
    rgate = RevGate(books_dir=data / "books")
    stale_ev = {r.key[1]: r.src_path for r in sc.rows
                if r.tbl in EVENT_TABLES and not rgate.admits(r.cols.get("kind"), r.cols.get("target") or {})}
    from ..retired_env import reject as _reject_env
    from ..u_stamp import no_u_message, no_u_rows
    _reject_env("GUJI_DB_ALLOW_NO_U", "先 `guji uid stamp <文件> --write` 补 u 再推")
    no_u = no_u_rows(sc.rows, data)   # 册有账却没带 u 的新事件拒收
    if any(c.startswith(("books/", "corpus/", "config/")) for c in changed):
        from .._cv import push_problems
        problems = push_problems(ws_dir)
        if problems:
            raise SystemExit(problems[0])
    g = int(st.get("rev") or 0)
    floor = min(base_rev_of(st, x) for x in only)
    others = {"any": True}

    def guard(cur):
        cur.execute("SELECT tbl, pk, rev FROM changes WHERE ws = %s AND rev > %s", (ws, floor))
        stale = []
        for tbl, pk, rev in cur.fetchall():
            if tbl != "source_files" and tbl not in BLOB_TABLES:
                continue
            pk = json.loads(pk) if isinstance(pk, str) else pk
            if not isinstance(pk, list) or not pk:
                raise StaleBase(f"工作区 {ws} 在 rev {floor} 之后有整批导入；先整体 guji db sync")
            p = str(pk[0])
            if in_only(p, only) and int(rev) > base_rev_of(st, p):
                stale.append(p)
        if stale:
            raise StaleBase(f"范围内这些文件库里有人改过（如 {sorted(set(stale))[:3]}）；先 guji db sync --only")
        cur.execute("SELECT 1 FROM changes WHERE ws = %s AND rev > %s LIMIT 1", (ws, g))
        others["any"] = cur.fetchone() is not None
        pbad = pins_append_only(cur, ws, data, changed)
        if pbad:
            raise SystemExit("；".join(pbad))
        gaps = corpus_pin_gaps(cur, ws, data, changed) if not _waive.on("pin_gap_ok") else []
        if gaps:
            raise SystemExit("；".join(gaps))
        if no_u:                                               # 库里已有的照留（存量走 uid migrate-plan），只拦这次新推的
            new_nu = sorted(set(no_u) - known_event_ids(cur, ws, no_u))
            if new_nu:
                raise SystemExit(no_u_message(new_nu, no_u))
        if stale_ev:
            new = sorted(set(stale_ev) - known_event_ids(cur, ws, stale_ev))
            if new:
                raise SystemExit(f"{len(new)} 条新事件指向已换图源的册、页表 rev 不符，中心库拒收（如 {new[:3]}）")

    images: dict[str, dict[str, Path]] = {}
    for r in sc.rows:
        if r.tbl in BLOB_TABLES:
            images.setdefault(BLOB_TABLES[r.tbl], {})[r.cols["sha256"]] = data / r.src_path
    up = None
    if images and uploader is not None and not dry_run:
        with conn.cursor() as cur:
            for t, ext in BLOB_TABLES.items():
                want = sorted(images.get(ext, {}))
                if want:
                    cur.execute(f"SELECT sha256 FROM {t} WHERE ws = %s AND sha256 = ANY(%s)", (ws, want))
                    known = {r[0] for r in cur.fetchall()}
                    images[ext] = {s: p for s, p in images[ext].items() if s not in known}
        conn.commit()
        images = {e: g_ for e, g_ in images.items() if g_}
        if images:
            up = {ext: (uploader(g_) if ext == "png" else uploader(g_, ext=ext)) for ext, g_ in sorted(images.items())}
    for i in range(STALE_TRIES):
        try:
            rep = import_scans(conn, [sc], label=f"push-only:{ws}@{floor}", actor=actor, dry_run=dry_run,
                               source="push", guard=guard, allow_delete=allow_delete, only_paths=set(changed))
            break
        except Exception as e:  # noqa: BLE001
            # 提交时库版本变了（d1conn.Stale：守卫看的是整库 max(rev)，别的工作区、别的文件写入也会撞）：整批没写，
            # 重读再推是安全的——guard 每次重新核范围内有没有人改（真改了抛 StaleBase，不重试），差分写本身幂等。
            # 11-25 全唐文 uid 自检单多机同推 995ejelvk0，#17374 等一次撞上就失败（A30）
            if type(e).__name__ != "Stale" or i == STALE_TRIES - 1:
                raise
            time.sleep(STALE_WAIT_S * (i + 1) * (1 + random.random()))
    out = rep.as_dict()
    out.update(only=list(only), pushed=changed, images=up, base_rev=floor)
    if not dry_run:
        remote_in = {**base_in, **{p: local[p] for p in changed if p in local}}
        for p in deleted:
            remote_in.pop(p, None)
        # 推完时范围内库里＝本机（guard 查过别人没碰）；库里自全局 rev 后只有这次的改动，全局 rev 也前进
        _save(data, read_state(data) or st, only, remote_in, rep.rev_to, advance=not others["any"])
    return out


def sync_only(src, conn, ws_dir: Path, only, *, actor: str | None, cache=None, bucket: str = "main",
              uploader=None, dry_run: bool = False, retries: int = 3) -> dict:
    """范围内的拉 → 合并 → 推。合并规矩同整体 sync：库里改了本地没改取库里；两边都改了的只追加台账按追加合，
    事件撞号要重编时停下（重编会改到范围外的引用，请整体 sync），别的两边都改了的整次停下。"""
    ws_dir = Path(ws_dir)
    only = norm_only(only)
    data, st = _state(ws_dir)
    _partial_only_guard(st, only, "sync")
    pending_pull_guard(st, "sync")
    ws = str(st["ws"])
    base_in = {k: v for k, v in (st.get("base") or {}).items() if in_only(k, only)}
    local = _local_under(data, only)
    mine = set(_diff(base_in, local))
    out: dict = {"ws": ws, "only": list(only), "local_changes": sorted(mine)}
    for _ in range(retries):
        r0 = src.status()
        files, blobs = _remote_under(src, ws, only)
        remote_in = {**{p: r["sha256"] for p, r in files.items()}, **{p: s for p, (_, s) in blobs.items()}}
        theirs = set(_diff(base_in, remote_in))
        texts, stats = _fetch(src, ws, ws_dir, data, files, blobs,
                              {p for p in theirs if p in remote_in and local.get(p) != remote_in[p]}, cache, bucket)
        if not _touched_since(src, ws, r0, only):
            break
    else:
        raise SystemExit("拉的过程中范围内一直有新写入，稍后再 sync")
    out["remote_changes"] = sorted(theirs)
    merged: dict[str, bytes | None] = {}
    conflicts: list[str] = []
    for rel in sorted(mine & theirs):
        if local.get(rel) == remote_in.get(rel):
            continue
        lp = data / rel
        if rel not in texts or not lp.exists():
            conflicts.append(rel)
            continue
        if classify(rel) in EVENT_TABLES:
            b, ren = _merge_events(lp.read_bytes(), texts[rel])
            if ren:
                raise SyncConflict(f"{rel} 两边新事件撞号要重编（{list(ren)[:3]}），重编会改到范围外的引用；请整体 guji db sync")
            merged[rel] = b
            continue
        if classify(rel) in APPEND_ONLY or rel.endswith(".items.jsonl"):
            m = (_merge_items if rel.endswith(".items.jsonl") else _merge_append)(lp.read_bytes(), texts[rel])
            if m is not None:
                merged[rel] = m
                continue
        conflicts.append(rel)
    if conflicts:
        raise SyncConflict(f"这些文件本地和库里都改了，合不了（如 {conflicts[:5]}）；"
                           f"要库里的：guji db pull --only … --force；要本地的：手工合进去再推")
    out["merged"] = sorted(merged)
    if dry_run:
        return {**out, "action": "merge (dry-run)" if theirs else ("push (dry-run)" if mine else "nothing")}
    for rel in sorted(theirs - mine):
        if rel not in remote_in:
            _write(data, rel, None)
        elif rel in texts:                                 # 不在 texts 的是本机已与库里相同
            _write(data, rel, texts[rel])
    for rel, b in merged.items():
        _write(data, rel, b)
    _save(data, st, only, remote_in, r0)
    out["pull"] = {"rev": r0, **stats} if theirs else None
    if not _diff(remote_in, _local_under(data, only)):
        return {**out, "action": "pulled" if theirs else "nothing"}
    res = push_only(conn, ws_dir, only, actor=actor, uploader=uploader)
    return {**out, "action": "merged+push" if theirs else "push", "push": res}
