# -*- coding: utf-8 -*-
"""共享刻例库（``glyphlib-*``）的停用名单：来源书撤掉或改标的刻例，借的时候也不给（2027-01-01，CV3）。

共享库每版只写一次，来源书后来退样本、停参照、改标都进不来：2027-01-01 查，``glyphlib-wenyuange-v2`` 里有 110 多例来源书
早已停用、11 例已改标的刻例还在借给别的书（「太」标着「大」的一例带错近 300 格首位）。本模块管一张名单
``config/glyphlib_retired.tsv``，``datastore.workcopy.borrow_stores`` 拉完共享库副本后照名单剔掉，借库签名带名单摘要，
名单一变 glyph.db 自动重建。中心库里的共享库本身不动；钉了快照号的借法（``pin``）照旧读那一版，不剔。

- 名单的键是共享库里的实例号 ``<来源工作区>:<来源实例号>``，不分哪一版，同一例在各版里都剔。
- 该不该进名单（``classify``）：来源书 ``evictions`` 里最后一条是退样本／停参照／撤回的，或来源书范本的字与共享库不同的。
  只是换了格号（rekey、park、来源里找不到但没有撤的记录）**不算错**，图和字还对，不进。

命令（只读来源书仓与共享库的文本，缺省只报，``--write`` 才写名单）::

    python -m guji_manager.ops.glyphlib_retired --lib <共享库 glyph_store> --src <工作区>=<来源 glyph_store> [--src …] [--write]

有新增时退出码 1，可当常规检查用。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path

LIST = Path(__file__).resolve().parents[1] / "config" / "glyphlib_retired.tsv"
COLS = ("instance_id", "char", "reason", "batch", "date")
MARK = ".retired-applied.json"
#: 来源书 evictions.reason 里表示「这一例不该再当参照」的写法；rekey／park 是换格号，不在内
STOP_RE = re.compile(r"^(只退样本|withdrawn:|rebind-audit:)|停参照|^cv3-pause")


def is_shared_lib(name: str) -> bool:
    return str(name).startswith("glyphlib-")


def load(path: Path | None = None) -> dict[str, dict]:
    """名单 → {实例号: 行}。文件不在就是空；表头或列数不对直接报错（少剔比报错更难发现）。"""
    p = Path(path or LIST)
    if not p.exists():
        return {}
    lines = [x for x in p.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]
    if not lines:
        return {}
    if tuple(lines[0].split("\t")) != COLS:
        raise ValueError(f"{p.name} 表头应是 {COLS}，实际 {lines[0]!r}")
    out = {}
    for n, x in enumerate(lines[1:], 2):
        v = x.split("\t")
        if len(v) != len(COLS) or ":" not in v[0]:
            raise ValueError(f"{p.name} 第 {n} 行不合格：{x!r}")
        out[v[0]] = dict(zip(COLS, v))
    return out


def digest(ids) -> str:
    """名单摘要（只看实例号，改说明文字不触发重建）；空名单是空串。"""
    ids = sorted(ids)
    return hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()[:10] if ids else ""


def _rewrite(p: Path, drop) -> int:
    """删 ``instance_id`` 在 ``drop`` 里的行，返回删的行数；没命中不动文件。"""
    if not p.exists():
        return 0
    keep, n = [], 0
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip() and json.loads(line).get("instance_id") in drop:
            n += 1
        else:
            keep.append(line)
    if n:
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text("".join(x + "\n" for x in keep), encoding="utf-8")
        os.replace(tmp, p)
    return n


def applied(store: Path) -> str:
    """这份副本剔过的名单摘要；没剔过是空串。"""
    try:
        return str(json.loads((Path(store) / MARK).read_text(encoding="utf-8"))["digest"])
    except (OSError, ValueError, KeyError):
        return ""


def apply(store: Path, retired: dict | None = None) -> dict:
    """把名单里的刻例从共享库的**本机副本**剔掉（范本、实例、准入三处的行；图不删）。重复做结果相同。"""
    store = Path(store)
    ids = set(load() if retired is None else retired)
    d = digest(ids)
    if applied(store) == d:
        return {"digest": d, "removed": 0, "skipped": True}
    n = _rewrite(store / "exemplars.jsonl", ids) if ids else 0
    if ids:
        for f in sorted((store / "instances").glob("*.jsonl")):
            _rewrite(f, ids)
        _rewrite(store / "admissions.jsonl", ids)
    (store / MARK).write_text(json.dumps({"digest": d, "removed": n}) + "\n", encoding="utf-8")
    return {"digest": d, "removed": n, "skipped": False}


def _rows(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def classify(lib_char: str, src_char: str | None, last_reason: str | None) -> str | None:
    """共享库里一例该不该停用 → 原因；不该停返回 None。"""
    if src_char is not None:
        return f"来源书已改标为「{src_char}」" if src_char != lib_char else None
    if last_reason and STOP_RE.search(last_reason):
        return f"来源书已停用：{last_reason}"
    return None


def collect(lib_store: Path, sources: dict[str, Path]) -> list[dict]:
    """对一份共享库和它的来源书，列出该停用的刻例（不看名单里有没有）。"""
    lib = {r["instance_id"]: r["char"] for r in _rows(Path(lib_store) / "exemplars.jsonl")}
    out = []
    for ws, st in sources.items():
        st = Path(st)
        if not (st / "exemplars.jsonl").exists():
            raise FileNotFoundError(f"来源书 {ws} 没有字形库：{st}")
        shape = {r["instance_id"]: r["char"] for r in _rows(st / "exemplars.jsonl")}
        last = {r["instance_id"]: str(r.get("reason") or "") for r in _rows(st / "evictions.jsonl")}
        for k, ch in sorted(lib.items()):
            head, _, iid = k.partition(":")
            if head != ws:
                continue
            why = classify(ch, shape.get(iid), last.get(iid))
            if why:
                out.append({"instance_id": k, "char": ch, "reason": " ".join(why.split())})
    return out


def write(rows: list[dict], *, batch: str, date: str, path: Path | None = None) -> int:
    """新行并进名单（已有的不改），按实例号排序。返回新增行数。"""
    p = Path(path or LIST)
    have = load(p)
    new = {r["instance_id"]: {**r, "batch": batch, "date": date} for r in rows if r["instance_id"] not in have}
    if new:
        allr = {**have, **new}
        body = "\n".join("\t".join(str(allr[k][c]) for c in COLS) for k in sorted(allr))
        p.write_text("\t".join(COLS) + "\n" + body + "\n", encoding="utf-8")
    return len(new)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lib", action="append", required=True, help="共享库的 output/glyph_store 目录，可写多个")
    ap.add_argument("--src", action="append", required=True, help="<来源工作区>=<它的 output/glyph_store 目录>，可写多个")
    ap.add_argument("--batch", default="")
    ap.add_argument("--date", default="")
    ap.add_argument("--write", action="store_true", help="把新增的写进名单（缺省只报）")
    a = ap.parse_args(argv)
    src = {k: Path(v) for k, _, v in (x.partition("=") for x in a.src)}
    have = load()
    rows = {r["instance_id"]: r for d in a.lib for r in collect(Path(d), src)}
    new = [r for k, r in sorted(rows.items()) if k not in have]
    print(f"该停用 {len(rows)} 例，名单已有 {len(rows) - len(new)}，新增 {len(new)}")
    for r in new[:20]:
        print(f"  {r['instance_id']} {r['char']} {r['reason']}")
    if a.write and new:
        if not (a.batch and a.date):
            ap.error("--write 要同时给 --batch 和 --date")
        print(f"已写 {write(new, batch=a.batch, date=a.date)} 行 → {LIST}")
        return 0
    return 1 if new else 0


if __name__ == "__main__":
    raise SystemExit(main())
