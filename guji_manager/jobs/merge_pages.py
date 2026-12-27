"""同书零碎「几页」重跑单合并成一条多页单（Book 12-08 要，cv #2764 嵌入盘缓存之外的调度侧）。

交单（`guji job submit`）时：新单是 rerun／ab、pages 是具体页号，任务库里同册已有一条**还在排队、没领过、除 pages 外配置全同**
的单，就把新页并进那条单（pages 取并集、指纹重算），新单照常记成 duplicate 指向它——提交人看到的仍是自己的单号，
`guji job wait/show` 跟着走到合并后的那条。已在跑的单不动（读不到页号变化）；不同 cv／步骤／钉／params 的单不合。
关：`guji job submit --no-merge-pages`。
"""
from __future__ import annotations

import json
import os
import re

from .._cv import jobs_spec as SP

_NUM = re.compile(r"^[0-9][0-9,\-]*$")
MERGEABLE_KINDS = ("rerun", "ab")
#: 判「除页号外同配置」时不比的键：页号本身；db_rev 每次交单都可能变（合并后取较新的）
_SKIP = ("pages", "db_rev", "why")   # why 是人写的说明，每次交单都不同（QTW 的补跑 why 逐条写页号），不算配置差异


def parse_pages(s: str) -> set[int]:
    out: set[int] = set()
    for part in s.split(","):
        if not part:
            continue
        if "-" in part:
            a, _, b = part.partition("-")
            lo, hi = int(a), int(b)
            if hi < lo:
                lo, hi = hi, lo
            out.update(range(lo, hi + 1))
        else:
            out.add(int(part))
    return out


def format_pages(ps) -> str:
    xs = sorted(ps)
    runs: list[list[int]] = []
    for x in xs:
        if runs and x == runs[-1][1] + 1:
            runs[-1][1] = x
        else:
            runs.append([x, x])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


def _numeric(spec: dict) -> bool:
    p = spec.get("pages")
    return isinstance(p, str) and bool(_NUM.match(p))


def sibling_key(spec: dict) -> str:
    """除页号（和 db_rev）外的配置指纹：同 key 的单才合并。"""
    return SP.spec_hash({**spec, "pages": "*", "db_rev": None, "why": None})


def eligible(spec: dict) -> bool:
    return spec.get("kind") in MERGEABLE_KINDS and bool(spec.get("book")) and _numeric(spec)


def find_sibling(rows: list[dict], spec: dict) -> dict | None:
    """rows 是同册排队单（list_jobs 行）；挑最早的、没领过没依赖没延迟的同配置单。"""
    key = sibling_key(spec)
    for r in sorted(rows, key=lambda r: r["id"]):
        s = r["spec"] if isinstance(r["spec"], dict) else json.loads(r["spec"])
        deps = r.get("depends_on") or []
        if isinstance(deps, str):
            deps = json.loads(deps)
        if (r["status"] == "queued" and not deps and not r.get("attempts") and not r.get("run_after")
                and eligible(s) and sibling_key(s) == key):
            return {**r, "spec": s}
    return None


def merge_into_queued(db, S, spec: dict, *, by: str) -> tuple[dict, dict | None]:
    """返回（交单要用的 spec, 合并信息）。没合并成就原样返回 (spec, None)。
    合并信息：{"id", "old_pages", "new_pages"}。已含这些页的不改库（新单自然记成 duplicate）。"""
    from ..retired_env import reject as _reject_env
    _reject_env("GUJI_NO_MERGE_PAGES", "命令行 guji job submit --no-merge-pages")
    if not eligible(spec):
        return spec, None
    rows = db(S.list_jobs, status=["queued"], book=spec["book"], book_id=SP.book_id(spec), limit=200)
    sib = find_sibling(rows, spec)
    if sib is None:
        return spec, None
    old = sib["spec"]
    union = parse_pages(old["pages"]) | parse_pages(spec["pages"])
    new_pages = format_pages(union)
    merged = {**old, "pages": new_pages}
    if spec.get("db_rev") is not None and (old.get("db_rev") or -1) < spec["db_rev"]:
        merged["db_rev"] = spec["db_rev"]
    info = {"id": sib["id"], "old_pages": old["pages"], "new_pages": new_pages}
    if merged == old:
        return merged, {**info, "changed": False}
    h_old, h_new = SP.spec_hash(old), SP.spec_hash(merged)
    ok = db(S.merge_pages, sib["id"], h_old, merged, h_new, by,
            f"{by} 并入第 {spec['pages']} 页：页号 {old['pages']} → {new_pages}")
    if not ok:                                 # 刚好被领走或改了：不合，照常另交
        return spec, None
    return merged, {**info, "changed": True}
