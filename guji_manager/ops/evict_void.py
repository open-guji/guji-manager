"""撤例作废：按单恢复被误停的刻例（GM2 12-25，CV0 13:11Z；今天误停 5 条刻例想恢复时被「撤例防重推」闸拦住）。

不用 ``GUJI_ALLOW_EVICTED_REPUSH=1``（它放开整次推库）。做法：**不删原撤例行**，在 ``evictions.jsonl`` 末尾给每条单上的刻例追加一行
「撤例作废」记录（``reason`` 里带 ``restored|void_of=<原撤例 at>|by=<操作人>|why=<理由>``，``at`` 取现在、晚于原撤例）。
推库闸 ``_evicted_repush`` 看到某实例**最晚一条**撤例行是这种作废记录、且 ``void_of`` 指的那条撤例行确实存在，就放行这一个；
单外的撤例照旧拦。``restored`` 字样同时让「现在撤没撤」的统一判法（``glyph_evicted.evicted_now``）把它算成在库。

单（TSV，带表头）：``ws  instance_id  orig_at  why  by``——按刻例号逐条，写明原停用记录（orig_at）、作废理由、操作人，五列都必填；
任何一行缺字段、ws 与 ``--ws`` 不同、找不到那条原撤例行、已经作废过——**整批拒，一行都不写**。缺省干跑；``--apply`` 才写：
写前整份备份 ``evictions.jsonl``，写后读回核对（原行一字不变、新增行与计划一致）。只写本机文件，推库由别的线走 ``guji db push --with-glyph``。**同时写 glyph.db 的 evictions 表**（push 按 glyph.db 重导 store，只写 jsonl 会被冲掉）并对账。

CLI：``python -m guji_manager.ops.evict_void --store <glyph_store 目录> --ws <ws> --sheet <单.tsv> [--apply] [--backup-dir <目录>]``
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
import time
from pathlib import Path

MARK = "restored|void_of="
FIELDS = ("ws", "instance_id", "orig_at", "why", "by")


class VoidSheetRefused(ValueError):
    """单有问题：整批拒，一行都不写。"""


def _digits(v) -> str:
    return "".join(c for c in str(v or "") if c.isdigit())[:14]


def void_of(reason) -> str:
    """作废记录的 ``void_of`` 值（原撤例 at 的数字串）；不是作废记录返回 ""。"""
    s = str(reason or "")
    i = s.find(MARK)
    if i < 0:
        return ""
    return _digits(s[i + len(MARK):].split("|", 1)[0])


def make_reason(orig_at: str, by: str, why: str) -> str:
    clean = lambda x: str(x).replace("|", "／").replace("\n", " ").strip()  # noqa: E731
    return f"{MARK}{orig_at}|by={clean(by)}|why={clean(why)}"


def voided_instances(rows) -> set[str]:
    """``rows``＝同一工作区的撤例行 ``(instance_id, at, reason)``（at 先用数字串归一）：
    返回「最晚一条撤例行是作废记录、且它的 void_of 指向的那条撤例行存在」的实例号。ws 由调用方分开传，不跨书。"""
    by_id: dict[str, list[tuple[str, str]]] = {}
    for iid, at, reason in rows:
        by_id.setdefault(iid, []).append((_digits(at), str(reason or "")))
    out = set()
    for iid, lst in by_id.items():
        lst.sort(key=lambda x: x[0])
        at, reason = lst[-1]
        tgt = void_of(reason)
        if tgt and tgt != at and any(a == tgt and not void_of(r_) for a, r_ in lst[:-1]):      # 目标必须是真撤例行，不能指向另一条作废记录（GM2 12-25 复审）
            out.add(iid)
    return out


def read_sheet(path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        miss = [c for c in FIELDS if c not in (rd.fieldnames or [])]
        if miss:
            raise VoidSheetRefused(f"单缺列：{miss}（要 {list(FIELDS)}）")
        rows = [{k: (v or "").strip() for k, v in r.items()} for r in rd if any((v or "").strip() for v in r.values())]
    if not rows:
        raise VoidSheetRefused("单是空的")
    return rows


def read_evictions(path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def read_db_evictions(db_path) -> list[dict]:
    """本机 glyph.db 的 evictions 表（``guji db push --with-glyph`` 按它重导 store，只写 jsonl 会被冲掉，GM2 12-25 实测）。"""
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)) as c:
        return [{"instance_id": a, "char": b, "reason": r, "at": t}
                for a, b, r, t in c.execute("SELECT instance_id, char, reason, at FROM evictions ORDER BY at")]


def merge_evictions(jsonl_rows: list[dict], db_rows: list[dict]) -> list[dict]:
    """两边撤例行并集（按 实例号＋at 数字串去重）：规划按并集看，写时两边都写。"""
    seen, out = set(), []
    for e in list(jsonl_rows) + list(db_rows):
        k = (e.get("instance_id"), _digits(e.get("at")))
        if k not in seen:
            seen.add(k)
            out.append(e)
    return out


def apply_db(db_path, adds: list[dict]) -> dict:
    """把作废行也写进 glyph.db 的 evictions 表（``INSERT OR IGNORE``，主键 instance_id+at），写后读回核对。"""
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(str(db_path))) as c:
        c.executemany("INSERT OR IGNORE INTO evictions (instance_id, char, reason, at) VALUES (?,?,?,?)",
                      [(a["instance_id"], a.get("char"), a["reason"], a["at"]) for a in adds])
        c.commit()
    got = {(e["instance_id"], _digits(e["at"]), e["reason"]) for e in read_db_evictions(db_path)}
    miss = [a["instance_id"] for a in adds if (a["instance_id"], _digits(a["at"]), a["reason"]) not in got]
    if miss:
        raise RuntimeError(f"读回核对不过：glyph.db evictions 里缺 {miss[:5]}")
    return {"written_db": len(adds)}


def reconcile(store_dir, db_path) -> list[str]:
    """对账：jsonl 与 glyph.db 的作废记录必须一一对应；返回不一致的实例号清单（空＝一致）。"""
    j = {(e["instance_id"], _digits(e.get("at"))) for e in read_evictions(Path(store_dir) / "evictions.jsonl") if void_of(e.get("reason"))}
    d = {(e["instance_id"], _digits(e.get("at"))) for e in read_db_evictions(db_path) if void_of(e.get("reason"))}
    return sorted({i for i, _ in j ^ d})


def plan(rows: list[dict], evictions: list[dict], ws: str, *, now: str | None = None) -> list[dict]:
    """逐条核对单；任何一条不对整批抛 ``VoidSheetRefused``。返回要追加的撤例行（instance_id／char／reason／at）。"""
    bad: list[str] = []
    seen: set[str] = set()
    adds: list[dict] = []
    now = now or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for n, r in enumerate(rows, 2):
        tag = f"第 {n} 行 {r.get('instance_id') or '?'}"
        empty = [c for c in FIELDS if not r.get(c)]
        if empty:
            bad.append(f"{tag}：缺 {empty}")
            continue
        if r["ws"] != ws:
            bad.append(f"{tag}：单上的 ws 与本次 --ws 不同（不同书的同号刻例不串）")
            continue
        if r["instance_id"] in seen:
            bad.append(f"{tag}：单上重复")
            continue
        seen.add(r["instance_id"])
        mine = [e for e in evictions if e.get("instance_id") == r["instance_id"]]
        hit = [e for e in mine if _digits(e.get("at")) == _digits(r["orig_at"]) and not void_of(e.get("reason"))]
        if not hit:
            bad.append(f"{tag}：找不到 at={r['orig_at']} 的原撤例行")
            continue
        if r["instance_id"] in voided_instances([(e["instance_id"], e.get("at"), e.get("reason")) for e in mine]):
            bad.append(f"{tag}：已经作废过")
            continue
        if any(_digits(e.get("at")) > _digits(r["orig_at"]) for e in mine):
            bad.append(f"{tag}：原撤例行之后还有更晚的撤例行，不是最后一次撤例，不作废")
            continue
        if _digits(now) <= max(_digits(e.get("at")) for e in mine):
            bad.append(f"{tag}：现在的时间不晚于已有撤例行，作废记录会排不到最后")
            continue
        adds.append({"instance_id": r["instance_id"], "char": hit[0].get("char"),
                     "reason": make_reason(r["orig_at"], r["by"], r["why"]), "at": now})
    if bad:
        raise VoidSheetRefused("整批拒（一行都不写）：\n" + "\n".join(bad))
    return adds


def apply(store_dir, adds: list[dict], backup_dir) -> dict:
    """写前整份备份、追加、读回核对。原行一字不变。"""
    p = Path(store_dir) / "evictions.jsonl"
    before = p.read_text(encoding="utf-8") if p.exists() else ""
    bd = Path(backup_dir)
    bd.mkdir(parents=True, exist_ok=True)
    bak = bd / f"evictions.jsonl.{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.bak"
    bak.write_text(before, encoding="utf-8")
    if before and not before.endswith("\n"):
        before += "\n"
    p.write_text(before + "".join(json.dumps(a, ensure_ascii=False) + "\n" for a in adds), encoding="utf-8")
    after = read_evictions(p)
    old = [json.loads(x) for x in before.splitlines() if x.strip()]
    ok = after[:len(old)] == old and after[len(old):] == adds
    if not ok:
        p.write_text(bak.read_text(encoding="utf-8"), encoding="utf-8")
        raise RuntimeError("读回核对不过，已用备份还原 evictions.jsonl")
    return {"written": len(adds), "backup": str(bak)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--store", required=True, help="glyph_store 目录（里面有 evictions.jsonl）")
    ap.add_argument("--ws", required=True)
    ap.add_argument("--sheet", required=True)
    ap.add_argument("--apply", action="store_true", help="缺省干跑")
    ap.add_argument("--backup-dir", default=None)
    ap.add_argument("--db", default=None, help="本机 glyph.db（缺省取 store 上一级的 glyph.db，有就两边都写；push 按它重导 store）")
    a = ap.parse_args(argv)
    db = Path(a.db) if a.db else (Path(a.store).parent / "glyph.db")
    use_db = db.exists()
    try:
        ev = read_evictions(Path(a.store) / "evictions.jsonl")
        if use_db:
            ev = merge_evictions(ev, read_db_evictions(db))
        adds = plan(read_sheet(a.sheet), ev, a.ws)
    except VoidSheetRefused as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    for x in adds:
        print(f"  作废撤例 {x['instance_id']}（{x['char']}）：{x['reason']}")
    if not a.apply:
        print(f"（干跑，没写；单上 {len(adds)} 条都对得上）")
        return 0
    res = apply(a.store, adds, a.backup_dir or Path(a.store) / "evict_void_backup")
    if use_db:
        shutil.copy2(db, Path(res["backup"]).with_name(f"glyph.db.{Path(res['backup']).suffixes[-2].lstrip('.')}.bak"))
        apply_db(db, adds)
        bad = reconcile(a.store, db)
        if bad:
            print(f"✗ jsonl 与 glyph.db 作废记录对不上：{bad[:5]}", file=sys.stderr)
            return 3
    else:
        print("（没找到 glyph.db：只写了 jsonl，push 会按 glyph.db 重导 store 冲掉它，请用 --db 指定）", file=sys.stderr)
    print(f"已写 {res['written']} 行（jsonl{'＋glyph.db' if use_db else ''}），备份 {res['backup']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
