"""换图页人裁出账（12-22，WYG 三史重拆前置：三国志 74 开、后汉书 5 开、汉书 13/52 等）。

换图源（页表出新 rev，crop 变了）后，换了图的页上每条人裁都要有去处：迁到新格、回待审、或明说作废；
三者合计必须等于原条数，对不上或有条目没去处就停（exit 1）。纯函数；CLI 是 `guji cellvotes ledger`。

只管事件里的人裁（level=human）；整列手钉（manual-cells）、AI 钉按列号／格键绑，另列在报告里提醒、不计入出账数。
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

#: pending.tsv 里理由含这些字的算「作废」（明说不要了），其余没迁的算「回待审」
VOID_WORDS = ("作废", "void", "已撤")


def changed_pages(old: dict, new: dict) -> dict[int, dict]:
    """两版页表里图变了的页：页号 → {old_crop, new_crop, kind}。按每页 sha256 比；只在一边有的页也算（kind 增／删）。"""
    def idx(t: dict) -> dict[int, dict]:
        return {int(p["page"]): p for p in t.get("pages", []) if p.get("page") is not None}
    a, b = idx(old), idx(new)

    def crop(p):
        for op in (p or {}).get("ops") or []:
            if "crop" in op:
                return op["crop"]
        return None
    out: dict[int, dict] = {}
    for pg in sorted(set(a) | set(b)):
        pa, pb = a.get(pg), b.get(pg)
        if pa is None or pb is None:
            out[pg] = {"old_crop": crop(pa), "new_crop": crop(pb), "kind": "新增" if pa is None else "删除"}
        elif pa.get("sha256") != pb.get("sha256"):
            out[pg] = {"old_crop": crop(pa), "new_crop": crop(pb), "kind": "换图"}
    return out


def _page_of(e: dict) -> int | None:
    tg = e.get("target") or {}
    if tg.get("page") is not None:
        try:
            return int(tg["page"])
        except (TypeError, ValueError):
            return None
    parts = str(tg.get("key") or "").removeprefix("v2:").split(":")
    return int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else None


def human_on_changed(events: list[dict], book: str, changed: dict[int, dict]) -> list[dict]:
    """换图页上的人裁事件（level=human，本册）。"""
    out = []
    for e in events:
        tg = e.get("target") or {}
        key = str(tg.get("key") or "").removeprefix("v2:")
        if str(tg.get("book") or key.split(":")[0]) != str(book):
            continue
        if (e.get("payload") or {}).get("level") != "human":
            continue
        if _page_of(e) in changed:
            out.append(e)
    return out


def others_on_changed(events: list[dict], book: str, changed: dict[int, dict]) -> dict[str, int]:
    """换图页上非人裁事件（AI 钉等）按 level 的条数；只单列、不计入出账（它们按 u 或格键绑，错格风险同人裁）。"""
    out: dict[str, int] = {}
    for e in events:
        tg = e.get("target") or {}
        key = str(tg.get("key") or "").removeprefix("v2:")
        lv = (e.get("payload") or {}).get("level")
        if str(tg.get("book") or key.split(":")[0]) == str(book) and lv != "human" and _page_of(e) in changed:
            out[str(lv)] = out.get(str(lv), 0) + 1
    return out


def pins_on_changed(items: list[dict], changed: dict[int, dict]) -> int:
    """整列手钉（manual-cells items.jsonl 的行）落在换图页上的条数；按列号绑，换图后列号变了会拒切（汉书 23 p6）。"""
    n = 0
    for it in items:
        an = it.get("anchor") or {}
        pg = an.get("page", it.get("page"))
        try:
            n += int(pg) in changed
        except (TypeError, ValueError):
            continue
    return n


def read_report(report_dir: Path) -> tuple[set[str], dict[str, str]]:
    """`guji cellvotes migrate --out` 的输出 → (迁出的旧事件 id 集, {没迁的旧格键: 理由})。"""
    d = Path(report_dir)
    moved: set[str] = set()
    f = d / "id_map.tsv"
    if f.is_file():
        for r in csv.reader(f.open(encoding="utf-8"), delimiter="\t"):
            if r and r[0] != "旧事件id":
                moved.add(r[0])
    pend: dict[str, str] = {}
    f = d / "pending.tsv"
    if f.is_file():
        for r in csv.reader(f.open(encoding="utf-8"), delimiter="\t"):
            if len(r) >= 3 and r[0] == "人裁":
                pend[r[1]] = r[2]
    return moved, pend


def account(events: list[dict], moved: set[str] | None, pend: dict[str, str] | None) -> dict:
    """出账：每条人裁事件 → 迁到／回待审／作废／无去处。moved=None 表示还没跑迁移（全算无去处）。

    迁移按「每格最新一条」迁、同格较早的并进它（cell_migrate 的「合并」），所以事件 id 不在 id_map 里、
    但同一旧格键有别的事件迁了，算「合并」，归入迁到。"""
    moved, pend = moved or set(), pend or {}
    key_moved = {str((e.get("target") or {}).get("key") or "") for e in events if e.get("id") in moved}
    rows, cnt = [], Counter()
    for e in events:
        tg = e.get("target") or {}
        key = str(tg.get("key") or "")
        an = tg.get("anchor") or {}
        feat = ("u" if an.get("u") is not None else "") + ("框" if (an.get("quad") or an.get("bbox") or an.get("box")) else "") \
            + ("指纹" if (an.get("fp") or (an.get("evidence") or {}).get("fp")) else "")
        if e.get("id") in moved:
            dest = "迁到"
        elif key in key_moved:
            dest = "迁到"          # 同格较早事件并进最新一条
        elif key in pend:
            dest = "作废" if any(w in pend[key] for w in VOID_WORDS) else "回待审"
        else:
            dest = "无去处"
        cnt[dest] += 1
        rows.append({"id": e.get("id"), "key": key, "page": _page_of(e), "dest": dest, "锚特征": feat or "只有格键",
                     "理由": pend.get(key, "")})
    n = len(events)
    ok = n == cnt["迁到"] + cnt["回待审"] + cnt["作废"] and cnt["无去处"] == 0
    return {"total": n, "迁到": cnt["迁到"], "回待审": cnt["回待审"], "作废": cnt["作废"], "无去处": cnt["无去处"],
            "key_only": sum(1 for r in rows if r["锚特征"] == "只有格键"), "ok": ok, "rows": rows}


def message(book: str, changed: dict, led: dict, have_report: bool) -> str:
    head = f"{book}：换图页 {len(changed)} 页，其上人裁 {led['total']} 条"
    if not led["total"]:
        return head + "，无需出账"
    if not have_report:
        return head + "：还没跑迁移（guji cellvotes migrate），一条都没出账，停"
    s = f"{head}：迁到 {led['迁到']}、回待审 {led['回待审']}、作废 {led['作废']}、无去处 {led['无去处']}"
    if led["key_only"]:
        s += f"；其中只有格键、锚里没 u／框／指纹的 {led['key_only']} 条（页号或列号变了会落错格，重点核）"
    return s + ("（合计对上）" if led["ok"] else "：对不上，停")
