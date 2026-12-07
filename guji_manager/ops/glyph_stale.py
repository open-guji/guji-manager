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
from contextlib import closing
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

IOU = 0.9
_IID = re.compile(r"^v2:(?P<book>[^:]+):(?P<page>-?\d+):(?P<col>-?\d+):(?P<slot>-?\d+[a-z]*)$")
#: 旧键（12-04 殿本 1.5 万例）：撤例改键前缀 ``qiefen-*-evicted:v2:…``、siku-qiefen-v2 之前的 ``vol01:页:列:格``、
#: 改键遗留 ``v1~r2~vol01~页~列~格``／``bare~r3~…``。解析成 v2 格号再按账核；解析不了的记 ``old_key_unparsed``。
_OLD = (re.compile(r"^[a-z][a-z0-9-]*-evicted:v2:(?P<book>[^:]+):(?P<page>-?\d+):(?P<col>-?\d+):(?P<slot>-?\d+[a-z]*)$"),
        re.compile(r"^(?P<book>vol\d+):(?P<page>-?\d+):(?P<col>-?\d+):(?P<slot>-?\d+[a-z]*)$"),
        re.compile(r"^(?:v\d+|bare)~r\d+~(?P<book>[^~]+)~(?P<page>-?\d+)~(?P<col>-?\d+)~(?P<slot>-?\d+[a-z]*)$"))


def old_key_v2(iid: str) -> str | None:
    """旧键 → ``v2:<册>:页:列:格``（册段原样，之后照常过 ``renamed_iid``）；认不出 → None。"""
    for rx in _OLD:
        m = rx.match(iid)
        if m:
            return f"v2:{m['book']}:{int(m['page'])}:{int(m['col'])}:{m['slot']}"
    return None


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
    icols = {r[1] for r in conn.execute("PRAGMA table_info(instances)")}
    wh = "i.width, i.height" if {"width", "height"} <= icols else "NULL, NULL"
    q = (f"SELECT i.instance_id, COALESCE(a.char, i.label), a.admitted_at, {wh} FROM instances i "
         "LEFT JOIN admissions a USING(instance_id)")
    if has_b:
        q += " WHERE i.instance_id NOT IN (SELECT instance_id FROM borrowed)"
    cache: dict[str, _Book | None] = {}
    out, stat = [], Counter()
    for iid, ch, t, pw, ph in conn.execute(q):
        m = _IID.match(renamed_iid(iid, amap) if amap else iid)
        key = "v2"
        if not m:
            # 不是现行 v2 格号（殿本 siku-qiefen-v2 之前的 `vol01:…`、改键留下的 `v1~r…`、撤例前缀等）：解析成格号后照常核，
            # 核下来框没动的记 old_key（只差改键）；认不出的记 old_key_unparsed（12-04 殿本 1.5 万例）
            v2 = old_key_v2(iid)
            m = _IID.match(renamed_iid(v2, amap) if (v2 and amap) else (v2 or ""))
            key = "old"
            if not m:
                if books:                 # 按册查时认不出的旧键分不清是哪册，不报
                    continue
                stat["old_key_unparsed"] += 1
                out.append({"instance_id": iid, "char": ch or "", "admitted_at": t or "", "cell_then": "",
                            "u": "", "cell_now": "", "iou": "", "reason": "old_key_unparsed", "key": key})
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
               "u": "", "cell_now": "", "iou": "", "reason": "", "key": key, "_wh": (pw, ph)}
        if bk is None:
            row["reason"] = "no_ledger"
        else:
            u, box0, note = bk.at(int(m["page"]), cell, str(t or ""))
            row["_box0"], row["_page"], row["_book"] = box0, int(m["page"]), book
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
        if key == "old" and not row["reason"]:
            row["reason"] = "old_key"     # 框没动，只差改键
        stat[row["reason"] or "ok"] += 1
        if row["reason"]:
            out.append(row)
    if out:
        _rekey_targets(out, cache, thr)
    return out, stat


def _rekey_targets(rows: list[dict], cache: dict, thr: float) -> None:
    """建账框（入库时那份账上这一格的框）对该页现行各格算 IoU：≥ 门槛的恰好一格 → ``rekey``（目标 u／格）；
    没有 → ``none``；多于一格 → ``multi``；没有建账框（账里没这格） → ``no_box``。只读，就地写进行的
    ``target_u``／``target_cell``／``target_iou``／``rekey``（CV0 12-04：唯一对上的列 rekey 清单，对不上的只打标记）。
    之后 ``check_text`` 再按目标格现行字筛一遍。"""
    cur: dict[tuple[str, int], dict] = {}
    for r in rows:
        r.update(target_u="", target_cell="", target_iou="", rekey="no_box", size_diff="", target_char="")
        box0, bk = r.get("_box0"), cache.get(r.get("_book"))
        if not box0 or bk is None:
            continue
        k = (r["_book"], r["_page"])
        if k not in cur:
            mains = [d for d in bk.pages.get(r["_page"]) or [] if not d.get("view")]
            cur[k] = mains[-1] if mains else {}
        d = cur[k]
        hits = sorted(((iou(box0, bx), c) for c, bx in (d.get("boxes") or {}).items() if bx), reverse=True)
        ok = [(s, c) for s, c in hits if s >= thr]
        if len(ok) == 1:
            s, c = ok[0]
            r.update(target_u=int(d["map"][c]), target_cell=c, target_iou=round(s, 3), rekey="rekey")
            pw, ph = r.get("_wh") or (None, None)
            bx = d["boxes"][c]
            if pw and ph and bx[2] and bx[3]:     # 库图尺寸对目标框的偏差（看图优先看大的；建账框不一定是入库时的框）
                r["size_diff"] = round(max(abs(pw / bx[2] - 1), abs(ph / bx[3] - 1)), 3)
        else:
            r["rekey"] = "multi" if ok else "none"
            if hits:
                r["target_iou"] = round(hits[0][0], 3)


COLS = ["instance_id", "char", "admitted_at", "cell_then", "u", "cell_now", "iou", "reason", "key"]
REKEY_COLS = ["instance_id", "char", "key", "reason", "cell_then", "u", "target_u", "target_cell", "target_char", "target_iou", "size_diff", "rekey"]


def write_tsv(rows: list[dict], path: str | Path, cols: list[str] | None = None) -> None:
    cols = cols or COLS
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, cols, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def check_text(rows: list[dict], chars_of) -> Counter:
    """rekey 硬条件（ZM 12-04 抽 20 条 9 条不对：7 条目标格空白、2 条异字）：目标格**现行有字且与库图字一致**才留
    ``rekey``；目标格没字 → ``target_blank``，字不同 → ``char_diff``，这册取不到现行文本 → ``no_text``，都只打标记。
    现行字取 book-text 现行 char.json（按 u），``chars_of(册) → {u: 字} | None``。"""
    cache: dict[str, dict | None] = {}
    st: Counter = Counter()
    for r in rows:
        if r.get("rekey") != "rekey":
            continue
        book = str(r["target_cell"]).split(":")[0]
        if book not in cache:
            cache[book] = chars_of(book)
        m = cache[book]
        if m is None:
            r["rekey"] = "no_text"
        else:
            tc = m.get(int(r["target_u"]))
            r["target_char"] = tc or ""
            if not tc or tc in ("□", "〼"):
                r["rekey"] = "target_blank"
            elif tc != r.get("char"):
                r["rekey"] = "char_diff"
        st[r["rekey"]] += 1
    return st


def _bt_chars(book_text: str | None, ws: str | None):
    def f(book: str) -> dict | None:
        from ..uid import booktext as BT
        st = BT.load(book, ws, book_text)
        if st is None:
            return None
        return {u: c for cs in st.cells.values() for u, _b, c in cs}
    return f


def run(books: str | None, *, thr: float = IOU, report: str | None = None, rekey: str | None = None,
        book_text: str | None = None, chars_of=None, log=print) -> dict:
    from .._cv import glyph_db_path
    dbp = Path(glyph_db_path())
    want = {b.strip() for b in books.split(",") if b.strip()} if books else None
    with closing(sqlite3.connect(f"file:{dbp}?mode=ro", uri=True)) as c:
        rows, stat = scan(c, want, thr=thr)
    out = report or "glyph-stale.tsv"
    write_tsv(rows, out)
    by_book = Counter(((r["cell_then"] or "?").split(":")[0], r["reason"]) for r in rows)
    log(f"库 {dbp}：本书刻例 {sum(v for k, v in stat.items() if k != 'before_ledger')} 例；"
        + "，".join(f"{k} {v}" for k, v in stat.most_common()))
    log(f"过期清单 {len(rows)} 行 → {out}")
    if rekey:
        import os
        check_text(rows, chars_of or _bt_chars(book_text, os.environ.get("GUJI_WORKSPACE")))
    rk = Counter(r.get("rekey") for r in rows)
    if rekey:
        # rekey 清单：只读，交总管出卡、用户批准后才批量改键（不改字、不动人裁事件；CV0 12-04）
        write_tsv([r for r in rows if r.get("rekey") == "rekey"], rekey, REKEY_COLS)
        write_tsv([r for r in rows if r.get("rekey") != "rekey"], str(rekey) + ".unmatched.tsv", REKEY_COLS)
        log(f"rekey 清单 → {rekey}（对不上的 → {rekey}.unmatched.tsv）；" + "，".join(f"{k} {v}" for k, v in rk.most_common()))
    return {"db": str(dbp), "stat": dict(stat), "rows": len(rows), "report": out, "rekey": dict(rk),
            "by_book": {f"{b}:{r}": n for (b, r), n in sorted(by_book.items())}}
