"""字格身份账压缩（12-14，Sheldon 定「统一压缩归档方案」）：同一页多次入账、map 几乎不变的重复行折叠掉。

账是「每页每次切分一行」，同一页切分没变、只是字块戳（cells_sha）变了也会多一行；全库约 14.5 万行只对应约 6.1 万页。
读者只要「每页最后一行」（cv 按 (页, cells_sha) 取 map、manager 对照底、``current()``）和别名行，
老行真正要留的只有两样：**作废号**（into／gone，永不复用）和 **u_max**。压缩后：

- 每页（page>0、非 view）只留**最后一行**；
- 别名行（view）只留 ``for_sha`` 指向该页保留行的；
- 所有被删行（含原来的册级 page=0 记号）并成**一行册级汇总**（page=0、map 空、放在最后）：
  ``u_max``、作废号（lineage 的 into／gone，取折叠后的最终结果）、``ts``＝原账最晚一行的 ts（自检 ``audit.ledger_state`` 取 max(ts)，
  不能变早）、``src: compact``、``src_init``（原账有从 book-text 建的页行，``booktext.required`` 认它）、``compacted`` 统计。
- 幂等：再压一次只会把汇总并进新汇总。

不动的：保留行原样（含 boxes、chars、lineage、via），所以 cv 读口、对照、导出、verify 都不用改。
丢掉的：同页更早的版本（``page_pair`` 的「上一份」变成 None、``by_sha`` 找不到老切分、``history(u)`` 只剩现行）。
"""
from __future__ import annotations

import hashlib
import json

from .ledger import KIND, VERSION, Ledger, is_view

SRC = "compact"


def _summary(book: str, lines: list[dict], kept: list[dict]) -> dict:
    full = Ledger(book, None, lines)            # type: ignore[arg-type]
    ret = full.retired()
    umax = full.u_max()
    ts = max((d.get("ts") or "" for d in lines), default="")
    lineage = [dict(v) for _, v in sorted(ret.items())]
    # 保留行的 lineage 里仍记着、但最终已复活（不在最终作废表里）的 into／gone：补一条 revived，免得汇总之后又被它们盖回去
    live_marks = set()
    for d in kept:
        for x in d.get("lineage") or []:
            if ("into" in x or x.get("gone")) and int(x["u"]) not in ret:
                live_marks.add(int(x["u"]))
    lineage += [{"u": u, "revived": True} for u in sorted(live_marks)]
    h = hashlib.sha256(json.dumps([umax, lineage], sort_keys=True).encode()).hexdigest()[:10]
    d = {"id": f"uid-{book}-p0000-c{h}", "kind": KIND, "v": VERSION, "ts": ts, "src": SRC, "by": "compact",
         "book": book, "page": 0, "target": {"book": book}, "cells_sha": None, "map": {}, "u_max": umax,
         "lineage": lineage,
         "compacted": {"rows_before": len(lines), "rows_after": len(kept) + 1}}
    # 删掉的行里各页有过哪些切分：退回到它时认得出、挡住（不然静默发新号，CV0 12-28 复核）
    kept_ids = {id(x) for x in kept}
    seen: dict[str, set[str]] = {}
    partial = False
    for x in lines:
        if x.get("src") == SRC:
            partial = partial or "seen" not in x or bool(x.get("seen_partial"))     # 旧式汇总没记：有些切分已经认不出
            for pg, v in (x.get("seen") or {}).items():
                seen.setdefault(pg, set()).update(v)
        elif int(x.get("page") or 0) > 0 and not is_view(x) and id(x) not in kept_ids and x.get("cells_sha"):
            seen.setdefault(str(int(x["page"])), set()).add(x["cells_sha"].split("+", 1)[0])
    d["seen"] = {pg: sorted(v) for pg, v in sorted(seen.items())}
    if partial:
        d["seen_partial"] = True
    if any(x.get("src_init") or (x.get("src") == "init" and int(x.get("page") or 0) > 0) for x in lines):
        d["src_init"] = True
    return d


def compact_lines(book: str, lines: list[dict], *, slim: bool = False) -> tuple[list[dict], dict]:
    """→ (压缩后的账行, 报告)。不改入参。``slim``：保留行再去掉 ``chars``（约 18%）与 ``lineage``（拆并来历，``lineage`` 留空列表；
    作废号已先并进册级汇总）。代价：下次重切对照时旧格没有字，第 2 档「中心距」按「同格号」才配，配不上的发新号会多一些。"""
    last: dict[int, int] = {}                  # 页 → 最后一个主行的下标
    for i, d in enumerate(lines):
        if int(d.get("page") or 0) > 0 and not is_view(d):
            last[int(d["page"])] = i
    keep_idx = set(last.values())
    for i, d in enumerate(lines):
        if is_view(d) and int(d.get("page") or 0) > 0:
            j = last.get(int(d["page"]))
            if j is not None and d.get("for_sha") and d["for_sha"] == lines[j].get("cells_sha"):
                keep_idx.add(i)
    kept = [lines[i] for i in sorted(keep_idx)]
    summ = _summary(book, lines, kept)
    if slim:
        kept = [{k: ([] if k == "lineage" else v) for k, v in d.items() if k != "chars"} for d in kept]
    out = kept + [summ]
    return out, {"rows": [len(lines), len(out)], "pages": len(last), "views_kept": sum(1 for d in kept if is_view(d)),
                 "u_max": out[-1]["u_max"], "retired": len(out[-1]["lineage"])}


def compact(led: Ledger, *, slim: bool = False) -> dict:
    """就地压缩 ``led.lines``；返回报告（含前后字节数）。"""
    before = sum(len(json.dumps(d, ensure_ascii=False, separators=(",", ":"))) + 1 for d in led.lines)
    new, rep = compact_lines(led.book, led.lines, slim=slim)
    led.lines = new
    rep["bytes"] = [before, sum(len(json.dumps(d, ensure_ascii=False, separators=(",", ":"))) + 1 for d in new)]
    return rep


def check_equivalent(old: Ledger, new: Ledger) -> list[str]:
    """压缩前后读者看到的东西必须一样：u_max、作废号、每页现行行、每个保留的 (页, cells_sha) 的 map。返回差异（空＝一致）。"""
    errs: list[str] = []
    if old.u_max() != new.u_max():
        errs.append(f"u_max {old.u_max()} → {new.u_max()}")
    if old.retired() != new.retired():
        a, b = old.retired(), new.retired()
        errs.append(f"作废号不一致：只在旧 {sorted(set(a) - set(b))[:5]}，只在新 {sorted(set(b) - set(a))[:5]}，值不同 "
                    f"{sorted(u for u in set(a) & set(b) if a[u] != b[u])[:5]}")
    ol, nl = old.latest(), new.latest()
    ol0 = {p: d for p, d in ol.items() if p > 0}
    nl0 = {p: d for p, d in nl.items() if p > 0}
    if set(ol0) != set(nl0):
        errs.append(f"页集合不同：{sorted(set(ol0) ^ set(nl0))[:5]}")
    for p, d in ol0.items():
        n = nl0.get(p)
        if n is not None and (n["id"] != d["id"] or n["map"] != d["map"] or n.get("cells_sha") != d.get("cells_sha")):
            errs.append(f"第 {p} 页现行行不同")
    if old.current() != new.current():
        errs.append("current() 不同")
    # cv 读口：(页, cells_sha) → map，新账里每个键的 map 必须等于旧账里同键最后一行的 map，且旧账里现行与别名行都在
    def key_map(led: Ledger) -> dict:
        out = {}
        for d in led.lines:
            if d.get("cells_sha") and int(d.get("page") or 0) > 0:
                out[(int(d["page"]), d["cells_sha"])] = d["map"]
        return out
    ok, nk = key_map(old), key_map(new)
    for k, m in nk.items():
        if ok.get(k) != m:
            errs.append(f"(页 {k[0]}, {k[1][:12]}…) 的 map 与旧账不同")
    need = {(int(d["page"]), d["cells_sha"]) for d in old.lines if d.get("cells_sha") and int(d.get("page") or 0) > 0
            and (not is_view(d) and old.latest().get(int(d["page"])) is d
                 or is_view(d) and d.get("for_sha") == (old.latest().get(int(d["page"])) or {}).get("cells_sha"))}
    miss = need - set(nk)
    if miss:
        errs.append(f"现行切分／别名行丢了 {len(miss)} 个键，如 {sorted(miss)[:2]}")
    return errs
