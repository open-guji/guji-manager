"""存量补账：切分档本人点选的字当年只落成 seg_defect、没有 confirm（SJ 报，GM4 定，GM2 12-24）。

走和增量同一条路：把网站票（reader 级 ``_vote``）还原成票，交 ``land_web.event_rows(..., only_confirm=True)`` 出 confirm 行，
再 ``decisions_sync.submit_events`` 写库（同 id 幂等）。只补：
- 投票人是用户本人、pick_src 是 cand／alt／custom／symbol、切分档（cut／jiazhu／main）带一个字的票；
- 票字≠票时页面显示的字（票字＝显示字的不补，GM4 12-24 定）；
- 该格当年已有同字的 level=human seg_defect（从它取册名），票之后没有同字 human confirm、也没有不同字的 human confirm；
- 现行书文这格（号相同）的字就是票字（书文 0 变）；号变了、格没了、书文≠票字的不补，只列出。
用法：python -m guji_manager.seg_confirm_backfill <ws> --book-text <book-text 检出目录> [--write]（缺省干跑只出清单）。"""
from __future__ import annotations

import collections
import json
import subprocess
import sys
import time

LAND = ("cand", "alt", "custom", "symbol")
BATCH = "seg-confirm-backfill-1224"


def plan(reader_rows, human_rows, cur_cell, is_owner) -> tuple[list[dict], list[tuple]]:
    """纯函数。``cur_cell(book, a)`` → (现行字, 现行 u) 或 None。返回 (要补的票 dict 列表（带 ``_vol``）, 不补的 [(书, 格, 票字, 原因)])。"""
    def _bk(b):                      # 册名各种写法（30／030）按数值并成一个键，免得漏掉别的写法下的更晚裁定
        b = str(b)
        return str(int(b)) if b.isdigit() else b
    hum = collections.defaultdict(list)
    for r in human_rows:
        if r.get("u") is not None:
            hum[(_bk(r.get("book")), int(r["u"]))].append(r)
    todo, skip = [], []
    for r in reader_rows:
        v = (r.get("extra") or {}).get("_vote") or {}
        ch = v.get("char") or ""
        if v.get("choice") not in ("cut", "jiazhu", "main") or len(ch) != 1 or v.get("pick_src") not in LAND:
            continue
        if not is_owner(r.get("submittedBy") or r.get("submitted_by") or r.get("by")) or ch == (v.get("shown") or ""):
            continue
        u, a, vts = r.get("u"), v.get("a"), str(r.get("ts"))[:19]
        # 册名在人裁事件上（票上的册名可能是老写法）：按 u 找
        cands = [h for k, hs in hum.items() if k[1] == u and k[0] == _bk(r.get("book")) for h in hs]
        sdef = [h for h in cands if h.get("kind") == "seg_defect" and (h.get("value") == ch) and str(h.get("ts"))[:19] >= vts and h.get("level") == "human"]
        if not sdef:
            skip.append((r.get("book"), a, ch, "没找到当年落的同字 human seg_defect")); continue
        book = str(sdef[0].get("book"))
        later = [h for h in hum.get((_bk(book), u), []) if h.get("kind") == "confirm" and h.get("value") and str(h.get("ts"))[:19] >= vts]
        if any(h["value"] == ch for h in later):
            continue                                       # 已有同字 confirm
        if later:
            skip.append((book, a, ch, "之后有不同字的 human confirm")); continue
        cur = cur_cell(book, a)
        if cur is None:
            skip.append((book, a, ch, "格址现在没有（重切）")); continue
        if cur[1] != u:
            skip.append((book, a, ch, f"号已变（现 u{cur[1]}）")); continue
        if cur[0] != ch:
            skip.append((book, a, ch, f"书文≠票字（书文 {cur[0]}）")); continue
        todo.append({**v, "item": v.get("item") or r.get("item"), "ver": v.get("ver", 1), "voter": v.get("voter"), "u": u, "a": a, "_vol": book,
                     "ts": int(v.get("t") or v.get("ts") or 0) or int(time.mktime(time.strptime(vts, "%Y-%m-%dT%H:%M:%S")) * 1000), "choice": v["choice"]})
    return todo, skip


def git_cell_loader(book_text_dir: str, path: str):
    """从 book-text 的 origin/dev 读现行字：``cur_cell(book, a)``。册文件名按 N／0N／00N 试。"""
    cache: dict = {}

    def load(vol: str):
        if vol in cache:
            return cache[vol]
        for n in (f"{int(vol)}", f"{int(vol):02d}", f"{int(vol):03d}"):
            r = subprocess.run(["git", "-C", book_text_dir, "show", f"origin/dev:{path}/default/{n}.char.json"], capture_output=True, text=True)
            if r.returncode == 0:
                d = json.loads(r.stdout)
                cache[vol] = {ce.get("a"): (ce.get("c"), ce.get("u")) for pg in d["pages"] for c in pg["columns"] for ce in c["cells"]}
                return cache[vol]
        cache[vol] = None
        return None
    return lambda book, a: (load(book) or {}).get(a)


def owner_by(by) -> bool:
    """reader／human 行的提交人是不是用户本人（口径同 land_web.is_owner_vote 对 member／anon 的认法）。"""
    from . import owner_ids as O
    by = str(by or "")
    if by in O.owner_bys():
        return True
    h = by[5:] if by.startswith("anon:") else by
    if by.startswith("member:") and by[7:] in O.member_codes():
        return True
    return any(h and k and (h.startswith(k) or k.startswith(h)) for k in O.anon_ids())


def _pull(client, ws: str, level: str) -> list[dict]:
    out, cur = [], 0
    while True:
        rows, cur, more = client.rows_page(ws, since_seq=cur, level=level)
        out += rows
        if not more:
            return out
        time.sleep(0.4)


def main(argv=None) -> int:
    import argparse
    from . import decisions_sync
    from .decisions_client import DecisionsClient
    from .land_web import event_rows
    ap = argparse.ArgumentParser(description="切分档本人点选字存量补 confirm（缺省干跑）")
    ap.add_argument("ws")
    ap.add_argument("--book-text", required=True, help="book-text 检出目录（读 origin/dev 的 char.json）")
    ap.add_argument("--book-path", required=True, help="条目在 book-text 里的路径，如 Book/w/s/u/988g3f0wsu")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    dc = DecisionsClient()
    rd, hm = _pull(dc, a.ws, "reader"), (time.sleep(1) or _pull(dc, a.ws, "human"))
    todo, skip = plan(rd, hm, git_cell_loader(a.book_text, a.book_path), owner_by)
    evs = event_rows(todo, BATCH, "sheldon", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), only_confirm=True)
    print(f"{a.ws}：要补 {len(evs)} 条 confirm；不补 {len(skip)}：{collections.Counter(x[3].split('（')[0] for x in skip)}")
    for e in evs:
        print(" ", e["target"]["key"], e["payload"]["shape"], e["id"])
    if not a.write:
        print("（干跑，没写；加 --write 才写）")
        return 0
    res = decisions_sync.submit_events(a.ws, evs)
    print("写入：", res)
    time.sleep(2)
    bad = 0
    for e in evs:
        rows, _ = dc.list_page(a.ws, book=str(e["target"].get("book") or str(e["target"]["key"]).split(":")[0]), u=e["target"]["anchor"]["u"], limit=200)
        m = [r for r in rows if r.get("id") == e["id"]]
        if not (m and m[0].get("level") == "human" and m[0].get("kind") == "confirm" and m[0].get("value") == e["payload"]["shape"]):
            bad += 1
            print("读回不对：", e["target"]["key"])
    print("读回不对", bad, "条")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
