"""`guji glyph-db stale`：重切后刻例图过期清单（CV0 12-04 转总管；评估见 ai-team domain/GM/GM2/评估-重切后刻例图按u刷新-2026-12-04.md）。

刻例图是入库那一刻按当时切分裁的；后来这一页重切、标 main 入了身份账，库里的图就可能是旧框。本命令**只读**：
对本书库每例（借来的不算），按格号在身份账里找

- 入库时（``admissions.admitted_at``）该格的 u 和框：该页入账时间 ≤ 入库时间的最后一份含这一格的账行（含备选切法 view 行）；
  入库早于第一份账的，取第一份含这一格的账行（``before_ledger``）；
- 现在这个 u 的格和框：该页最新含这个 u 的账行。

两份框（cord 空间 [x, y, w, h]）IoU < 门槛记 ``box_moved``；u 作废记 ``gone``／``into``；账里找不到这一格记
``no_ledger``（册没有账、或格号对不上）；实例号不是现行 v2 格号的（殿本旧切分 ``vol01:…``、改键遗留）记 ``old_key``。框没动只是格号变了的不算过期。输出 tsv，不改库、不进指纹；以后要挂
「图已过期」角标或按 u 刷图（refresh_instance_patch）都从这张表出清单。
"""
from __future__ import annotations

import csv
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

IOU = 0.9
_IID = re.compile(r"^v2:(?P<book>[^:]+):(?P<page>-?\d+):(?P<col>-?\d+):(?P<slot>-?\d+[a-z]*)$")


def iou(a, b) -> float:
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    ix = max(0.0, min(ax0 + aw, bx0 + bw) - max(ax0, bx0))
    iy = max(0.0, min(ay0 + ah, by0 + bh) - max(ay0, by0))
    inter = ix * iy
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


class _Book:
    """一册身份账按页索引（含 view 行，按时间排）。"""

    def __init__(self, led):
        self.led = led
        self.pages: dict[int, list[dict]] = defaultdict(list)
        for d in led.lines:
            if int(d.get("page") or 0) > 0:
                self.pages[int(d["page"])].append(d)
        for v in self.pages.values():
            v.sort(key=lambda d: str(d.get("ts") or ""))
        self.retired = led.retired()

    def at(self, page: int, cell: str, t: str) -> tuple[int | None, list | None, str]:
        lines = self.pages.get(page) or []
        hit = [d for d in lines if cell in (d.get("map") or {})]
        if not hit:
            return None, None, "no_ledger"
        before = [d for d in hit if str(d.get("ts") or "") <= t]
        d = before[-1] if before else hit[0]
        return int(d["map"][cell]), (d.get("boxes") or {}).get(cell), "" if before else "before_ledger"

    def now(self, page: int, u: int) -> tuple[str | None, list | None]:
        for d in reversed(self.pages.get(page) or []):
            for k, v in (d.get("map") or {}).items():
                if int(v) == u:
                    return k, (d.get("boxes") or {}).get(k)
        return None, None


def scan(conn, books: set[str] | None = None, *, thr: float = IOU, ledger_root=None, amap=None) -> tuple[list[dict], Counter]:
    from ..feedback.glyph_audit import book_aliases, renamed_iid
    from ..uid.ledger import Ledger
    amap = book_aliases() if amap is None else amap
    has_b = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='borrowed'").fetchone()
    q = ("SELECT i.instance_id, COALESCE(a.char, i.label), a.admitted_at FROM instances i "
         "LEFT JOIN admissions a USING(instance_id)")
    if has_b:
        q += " WHERE i.instance_id NOT IN (SELECT instance_id FROM borrowed)"
    cache: dict[str, _Book | None] = {}
    out, stat = [], Counter()
    for iid, ch, t in conn.execute(q):
        m = _IID.match(renamed_iid(iid, amap) if amap else iid)
        if not m:
            if books:                     # 按册查时旧键分不清是哪册，不报
                continue
            # 不是现行 v2 格号（殿本 siku-qiefen-v2 之前的 `vol01:…`、改键留下的 `v1~r…` 等）：格网已不是现行切分，
            # 图一定按旧框裁的，记 old_key（12-04 殿本试跑 1.5 万例，与 Book 12-03「殿本旧格号 14,919 例」同一批）
            stat["old_key"] += 1
            out.append({"instance_id": iid, "char": ch or "", "admitted_at": t or "", "cell_then": "",
                        "u": "", "cell_now": "", "iou": "", "reason": "old_key"})
            continue
        book = m["book"]
        if books and book not in books:
            continue
        if book not in cache:
            led = Ledger.load(book, ledger_root)
            cache[book] = _Book(led) if led.exists else None
        bk = cache[book]
        cell = f"{book}:{m['page']}:{m['col']}:{m['slot']}"
        row = {"instance_id": iid, "char": ch or "", "admitted_at": t or "", "cell_then": cell,
               "u": "", "cell_now": "", "iou": "", "reason": ""}
        if bk is None:
            row["reason"] = "no_ledger"
        else:
            u, box0, note = bk.at(int(m["page"]), cell, str(t or ""))
            if u is None:
                row["reason"] = "no_ledger"
            else:
                row["u"] = u
                r = bk.retired.get(u)
                if r is not None:
                    row["reason"] = "into" if "into" in r else "gone"
                    if "into" in r:
                        row["cell_now"] = bk.now(int(m["page"]), int(r["into"]))[0] or ""
                else:
                    cell_now, box1 = bk.now(int(m["page"]), u)
                    row["cell_now"] = cell_now or ""
                    if box0 and box1:
                        s = iou(box0, box1)
                        row["iou"] = round(s, 3)
                        if s < thr:
                            row["reason"] = "box_moved"
                    elif cell_now is None:
                        row["reason"] = "no_ledger"
                if not row["reason"] and note:
                    stat[note] += 1
        stat[row["reason"] or "ok"] += 1
        if row["reason"]:
            out.append(row)
    return out, stat


def write_tsv(rows: list[dict], path: str | Path) -> None:
    cols = ["instance_id", "char", "admitted_at", "cell_then", "u", "cell_now", "iou", "reason"]
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, cols, delimiter="\t")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def run(books: str | None, *, thr: float = IOU, report: str | None = None, log=print) -> dict:
    from .._cv import glyph_db_path
    dbp = Path(glyph_db_path())
    want = {b.strip() for b in books.split(",") if b.strip()} if books else None
    with sqlite3.connect(f"file:{dbp}?mode=ro", uri=True) as c:
        rows, stat = scan(c, want, thr=thr)
    out = report or "glyph-stale.tsv"
    write_tsv(rows, out)
    by_book = Counter(((r["cell_then"] or "?").split(":")[0], r["reason"]) for r in rows)
    log(f"库 {dbp}：本书刻例 {sum(v for k, v in stat.items() if k != 'before_ledger')} 例；"
        + "，".join(f"{k} {v}" for k, v in stat.most_common()))
    log(f"过期清单 {len(rows)} 行 → {out}")
    return {"db": str(dbp), "stat": dict(stat), "rows": len(rows), "report": out,
            "by_book": {f"{b}:{r}": n for (b, r), n in sorted(by_book.items())}}
